"""Clones whose refs git keeps in a reftable, for the tests that the
branch source and the setup source read such a clone the same as one in git's files format.

How a reftable repository is made: by git itself, natively. While `reftable_git` is in force, every
repository the fixtures of `tests/own_git.py` make, and every clone, is made with
`GIT_DEFAULT_REF_FORMAT=reftable`, so the same hand-written histories and generated histories are
made in both formats with the same commits, the same movements and the same times. `git refs
migrate` is not used: in git 2.48.1 it writes every migrated log entry with no earlier commit
(shown by `test_reftable_git_s_own_migration_keeps_every_entry_and_may_lose_its_earlier_commit`), which would make each
entry read as the creation of the ref.

How a reftable log is read here, for the reference and for the fixtures' own checks: from the
tables themselves, as git's documentation of the format describes them (`Documentation/
technical/reftable.txt` in git's source: the file header, the log blocks compressed with
deflate, the records with their shared prefixes, the footer that says where the logs begin, and a
stack of tables where a newer table's record, or its deletion, hides an older one). This reader is
held to what git's own trace of the ref store prints for the same logs
(`test_reftable_the_fixture_s_reader_reads_what_git_s_own_trace_shows`). The adapter does not use it.
"""

from __future__ import annotations

import contextlib
import re
import struct
import subprocess
import zlib
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests import own_git as og


def is_reftable(path: Path) -> bool:
    done = subprocess.run(
        [og.REAL_GIT, "rev-parse", "--show-ref-format"],
        cwd=path,
        env=og.environment(),
        capture_output=True,
        check=False,
    )
    return done.returncode == 0 and done.stdout.decode().strip() == "reftable"


# --- reading a reftable stack -----------------------------------------------------------------------


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    byte = data[pos]
    pos += 1
    value = byte & 0x7F
    while byte & 0x80:
        byte = data[pos]
        pos += 1
        value = ((value + 1) << 7) | (byte & 0x7F)
    return value, pos


def _logs_of_table(raw: bytes) -> dict[tuple[str, int], tuple[str, str, int] | None]:
    """Every log record of one table: (ref, update index) to (old, new, seconds), or None for a
    deletion."""
    version = raw[4]
    header = 24 if version == 1 else 28
    hash_size = 20
    if version == 2:
        hash_size = 32 if raw[24:28] == b"s256" else 20
    footer = header + 44
    log_position = struct.unpack(
        ">Q", raw[len(raw) - footer + header + 24 : len(raw) - footer + header + 32]
    )[0]
    found: dict[tuple[str, int], tuple[str, str, int] | None] = {}
    if log_position == 0:  # no log blocks, or a table whose first block is a log block
        if raw[header : header + 1] != b"g":
            return found
        log_position = header
    pos = log_position
    end = len(raw) - footer
    while pos < end and raw[pos : pos + 1] == b"g":
        block_len = int.from_bytes(raw[pos + 1 : pos + 4], "big")
        inflater = zlib.decompressobj()
        data = inflater.decompress(raw[pos + 4 : end])
        consumed = len(raw[pos + 4 : end]) - len(inflater.unused_data)
        # The first block of a file counts the file's header in its length.
        assert len(data) == block_len - 4 - (header if pos == header else 0), (
            "a log block inflates to its stated length"
        )
        restarts = int.from_bytes(data[-2:], "big")
        stop = len(data) - 2 - 3 * restarts
        at = 0
        last = b""
        while at < stop:
            prefix, at = _varint(data, at)
            suffix_and_type, at = _varint(data, at)
            suffix, kind = suffix_and_type >> 3, suffix_and_type & 0x7
            key = last[:prefix] + data[at : at + suffix]
            at += suffix
            last = key
            name, _, index = key.partition(b"\x00")
            update = 0xFFFFFFFFFFFFFFFF - int.from_bytes(index, "big")
            if kind == 0:
                found[(name.decode(), update)] = None
                continue
            old = data[at : at + hash_size].hex()
            new = data[at + hash_size : at + 2 * hash_size].hex()
            at += 2 * hash_size
            for _ in range(2):  # the name and the email
                length, at = _varint(data, at)
                at += length
            seconds, at = _varint(data, at)
            at += 2  # the zone
            length, at = _varint(data, at)
            at += length
            found[(name.decode(), update)] = (old, new, seconds)
        pos += 4 + consumed
    return found


def entries(git_dir: Path, ref: str) -> list[og.ref_entry]:
    """The log of one ref in a reftable repository, oldest first, as `tests/own_git.py`
    reads a log file: (earlier tip or None for a creation, later tip, time)."""
    stack = (git_dir / "reftable" / "tables.list").read_text().split()
    merged: dict[int, tuple[str, str, int] | None] = {}
    for table in stack:  # oldest table first; a newer record or deletion hides an older one
        for (name, update), record in _logs_of_table(
            (git_dir / "reftable" / table).read_bytes()
        ).items():
            if name == ref:
                merged[update] = record
    # A record whose later commit is the null id is the placeholder git writes when every entry
    # of a log has expired, so that the log is still there; it is not an entry.
    return [
        (None if set(old) == {"0"} else old, new, datetime.fromtimestamp(seconds, tz=UTC))
        for _, (old, new, seconds) in sorted((u, r) for u, r in merged.items() if r is not None)
        if set(new) != {"0"}
    ]


TRACED = re.compile(
    r"reflog_ent (?P<ref>\S+) \(ret \d+\): (?P<old>[0-9a-f]+) -> (?P<new>[0-9a-f]+), .* (?P<when>\d+) \""
)


def traced(path: Path, ref: str) -> list[og.ref_entry]:
    """The same log as git's own trace of its ref store prints it (`GIT_TRACE_REFS`), oldest first."""
    env = {**og.environment(), "GIT_TRACE_REFS": "1"}
    done = subprocess.run(
        [og.REAL_GIT, "reflog", "show", "--end-of-options", ref],
        cwd=path,
        env=env,
        capture_output=True,
        check=False,
    )
    found = []
    for line in done.stderr.decode(errors="replace").splitlines():
        m = TRACED.search(line)
        if m and m["ref"] == ref:
            old = m["old"]
            found.append(
                (
                    None if set(old) == {"0"} else old,
                    m["new"],
                    datetime.fromtimestamp(int(m["when"]), tz=UTC),
                )
            )
    return found


# --- making the fixtures of own_git in a reftable -------------------------------------------------


def _entries(self: og.Repo, ref: str = og.WATCHED) -> list[og.ref_entry]:
    if is_reftable(self.path):
        return entries(self.dot_git, ref)
    return _files_entries(self, ref)


_files_entries = og.Repo.entries


def _empty(self: og.Repo, *, ref: str = og.WATCHED) -> None:
    self.git("reflog", "expire", "--expire=all", "--expire-unreachable=all", ref)
    assert self.entries(ref) == [] and _exists(self, ref), "the log is still there and holds none"


def _exists(repo: og.Repo, ref: str) -> bool:
    done = subprocess.run(
        [og.REAL_GIT, "reflog", "exists", ref],
        cwd=repo.path,
        env=og.environment(),
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


@contextlib.contextmanager
def reftable_git(monkeypatch: pytest.MonkeyPatch, when: datetime | None = None) -> Iterator[None]:
    """While in force, every repository and clone the fixtures make keeps its refs in a reftable.
    `when` fixes the time a clone records for creating its remote branch, which git writes in a
    reftable clone and not in one of the files format."""
    needs_reftable_git()
    real = og.environment

    def environment(at: datetime | None = None) -> dict[str, str]:
        env = real(at if at is not None else when)
        env["GIT_DEFAULT_REF_FORMAT"] = "reftable"
        return env

    with monkeypatch.context() as patched:
        patched.setattr(og, "environment", environment)
        patched.setattr(og.Repo, "entries", _entries)
        patched.setattr(og.Repo, "empty", _empty)
        yield


def files_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every repository the fixtures make keeps its refs in git's files format, whatever this
    machine's git would choose by default."""
    real = og.environment

    def environment(at: datetime | None = None) -> dict[str, str]:
        env = real(at)
        env["GIT_DEFAULT_REF_FORMAT"] = "files"
        return env

    monkeypatch.setattr(og, "environment", environment)


REFTABLE_FROM = (2, 45)


def needs_reftable_git() -> None:
    """Skip the test on a git that cannot make a reftable repository. The sources read a
    reftable themselves, whatever git is installed; only the fixtures need git to write one."""
    version = git_version()
    if version < REFTABLE_FROM:
        pytest.skip(
            f"this machine's git ({'.'.join(map(str, version))}) cannot make a reftable repository; that needs git 2.45 or later"
        )


def git_version() -> tuple[int, ...]:
    done = subprocess.run(
        [og.REAL_GIT, "version"], capture_output=True, env=og.environment(), check=False
    )
    found = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", done.stdout.decode())
    assert found is not None
    return tuple(int(part or 0) for part in found.groups())


def makes_reftable(tmp: Path) -> bool:
    """Whether this machine's git can make a reftable repository (git 2.45 and later)."""
    done = subprocess.run(
        [og.REAL_GIT, "init", "-q", "--ref-format=reftable", str(tmp)],
        env=og.environment(),
        capture_output=True,
        check=False,
    )
    return done.returncode == 0 and is_reftable(tmp)
