"""How git is run, and what the git and setup sources read from a clone (CS2 §4.2 to §4.5).

Every call to `git` is a list of arguments with no shell, with prompts turned off
(`GIT_TERMINAL_PROMPT=0`, ruling 9 of 2026-11-13), and with `--end-of-options` or `--` before any
ref, id, path or remote's name. Commit ids read from a log are handed to git on its standard
input only after they are checked to be full ids. Nothing git prints on its error stream is
kept: it is read and dropped, never copied into an exception, a log line or a record.

A watched ref's log is read from git's log file, or, in a clone whose refs git keeps in a
reftable (ruling B4 of 2026-11-14), from the reftable's own tables, as git's documentation of the
format describes them: no git command prints a log entry's earlier commit, which the source needs.

A failure is a `Failed` with one plain line of this module's own. It never holds a path, a URL,
a ref's name, a line of git's output or any content, and it is raised with nothing chained
beneath it (ruling 10 of 2026-11-13).
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from poisson_upstream import Rejected

from ._registry import Repo

MIN_GIT = (2, 24)
FULL_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
HEX = re.compile(r"[0-9a-f]+\Z")
#: Git finds no object by fewer characters than this.
SHORTEST = 4
_NULL = re.compile(r"0+\Z")
_VERSION = re.compile(rb"git version (\d+)\.(\d+)")

#: Variables that would point git at a repository other than the clone it is run in.
_ELSEWHERE = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


class Failed(Exception):
    """A call that cannot be answered. Its one line holds nothing but this module's own words."""


T = TypeVar("T")


def guarded(call: Callable[[], T]) -> T:
    """Run one of a source's calls so that what it raises is a fresh `Failed` with nothing
    chained beneath it: an exception from deeper down (a decoder's, the operating system's) can
    hold a path or a file's content, and a traceback would show it (ruling 10 of 2026-11-13)."""
    try:
        return call()
    except Rejected:
        line = ""
    except Failed as failed:
        line = str(failed)
    except Exception:  # noqa: BLE001 - whatever it was, its words are not repeated
        line = "the call failed in a way this source does not name"
    if not line:
        raise Rejected("the request failed verification")
    raise Failed(line)


def is_full_id(value: object) -> bool:
    """§3: 40 or 64 lowercase hexadecimal characters."""
    return isinstance(value, str) and FULL_ID.match(value) is not None


def environment(*, for_clone: str | None = None) -> dict[str, str]:
    """What git runs under: the process's own environment, prompts off, no lazy fetch of a
    missing object, no optional lock taken. For a registered clone, git looks for the
    repository at the clone's own path and never in a directory above it."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_NO_LAZY_FETCH"] = "1"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    if for_clone is not None:
        for name in _ELSEWHERE:
            env.pop(name, None)
        above = os.path.dirname(os.path.abspath(for_clone))
        ceiling = env.get("GIT_CEILING_DIRECTORIES")
        env["GIT_CEILING_DIRECTORIES"] = above if not ceiling else f"{above}{os.pathsep}{ceiling}"
    return env


def run(
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: str | None = None,
    data: bytes | None = None,
    failure: str,
) -> bytes:
    """Run git with the arguments and return what it wrote to its standard output. Any failure,
    the program missing included, raises `Failed` with the line given."""
    broke = False
    out = b""
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=dict(env),
            input=data if data is not None else b"",
            capture_output=True,
            check=False,
        )
        broke, out = done.returncode != 0, done.stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        broke = True
    if broke:
        raise Failed(failure)
    return out


def check_git(env: Mapping[str, str]) -> None:
    """§5.5: the `git` program is there and is 2.24 or later."""
    out = run(["version"], env=env, failure="the git program could not be run")
    found = _VERSION.match(out)
    if found is None or (int(found.group(1)), int(found.group(2))) < MIN_GIT:
        raise Failed("the git program is older than 2.24, or did not say its version")


# --- a movement (§4.3, §4.4) -------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One entry of a ref's log: the tip before (None when the entry created the ref), the tip
    after, and when this clone recorded it."""

    old: str | None
    new: str
    when: datetime


@dataclass(frozen=True)
class Movement:
    old: str
    new: str
    when: datetime
    id: str


def movement_id(name: str, ref: str, old: str, new: str, when: datetime, ordinal: int) -> str:
    """§4.4: `mv-` and 16 hexadecimal characters of the SHA-256 of the repo's name, the ref,
    the two tips, the time in whole seconds and the ordinal, each followed by a zero byte."""
    digest = hashlib.sha256()
    for part in (name, ref, old, new, str(int(when.timestamp())), str(ordinal)):
        digest.update(part.encode("utf-8") + b"\x00")
    return "mv-" + digest.hexdigest()[:16]


def movements(name: str, ref: str, entries: Iterable[Entry]) -> list[Movement]:
    """The entries that are movements, in the log's order. The entry that created the ref and
    one whose two tips are equal report nothing; the ordinal counts every entry with the same
    two tips and the same time, so two identical movements in one second are two events."""
    seen: Counter[tuple[str | None, str, datetime]] = Counter()
    found: list[Movement] = []
    for entry in entries:
        key = (entry.old, entry.new, entry.when)
        ordinal = seen[key]
        seen[key] += 1
        if entry.old is None or entry.old == entry.new:
            continue
        found.append(
            Movement(
                old=entry.old,
                new=entry.new,
                when=entry.when,
                id=movement_id(name, ref, entry.old, entry.new, entry.when, ordinal),
            )
        )
    return found


def reaches(entries: Sequence[Entry], since: datetime) -> bool:
    """Rulings 17, 18 and 21 of 2026-11-13: a log answers a poll that starts at `since` when it
    holds an entry, and either its oldest entry created the ref (or reads exactly as if it did),
    or the poll does not start before that entry."""
    if not entries:
        return False
    oldest = entries[0]
    return oldest.old is None or since >= oldest.when


def whole(entries: Sequence[Entry]) -> bool:
    """Ruling S31 of 2026-11-16: only a log's oldest entry may have no earlier commit. Read entry
    by entry, every other such entry would be a creation that reports nothing, and the poll
    would vouch for its interval: the false "nothing changed". It holds for the files format and
    a reftable alike, whatever the poll's interval."""
    return all(entry.old is not None for entry in entries[1:])


# --- a registered clone ------------------------------------------------------------------------


class Clone:
    """A registered repo's clone on this machine, read through git. Nothing here writes to it,
    but the fetch a repo asks for."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.env = environment(for_clone=repo.path)
        self._common: Path | None = None
        self._format: str | None = None

    def git(self, *args: str, data: bytes | None = None, failure: str) -> bytes:
        return run(args, env=self.env, cwd=self.repo.path, data=data, failure=failure)

    def fetch(self, remote: str) -> None:
        """§4.2: fetch the remote the repo names. A fetch that fails, for any reason, fails the
        poll. The remote's name comes after `--end-of-options`; the clone's hooks are not run."""
        self.git(
            "-c",
            f"core.hooksPath={os.devnull}",
            "-c",
            "gc.auto=0",
            "-c",
            "maintenance.auto=false",
            "fetch",
            "--quiet",
            "--no-recurse-submodules",
            "--end-of-options",
            remote,
            failure="a fetch of a registered repo's remote failed",
        )

    def common_dir(self) -> Path:
        if self._common is not None:
            return self._common
        out = self.git(
            "rev-parse",
            "--git-common-dir",
            failure="a registered clone is not there or is not a git repository",
        )
        found = Path(os.fsdecode(out.rstrip(b"\n")))
        self._common = found if found.is_absolute() else Path(self.repo.path) / found
        return self._common

    def ref_exists(self, ref: str) -> bool:
        out = self.git(
            "for-each-ref",
            "--format=%(refname)",
            "--",
            ref,
            failure="the refs of a registered clone could not be read",
        )
        return ref.encode("utf-8") in out.split(b"\n")

    def ref_format(self) -> str:
        """`reftable` when git keeps this clone's refs in a reftable, else `files`. A git older
        than 2.45 cannot read a reftable and does not know the question, so its clones are
        read as files."""
        if self._format is None:
            out = self.git(
                "rev-parse",
                "--show-ref-format",
                failure="a registered clone is not there or is not a git repository",
            )
            self._format = "reftable" if out.strip() == b"reftable" else "files"
        return self._format

    def log(self, ref: str) -> list[Entry] | None:
        """The clone's own log of the ref, oldest first, or None when it keeps none."""
        if self.ref_format() == "reftable":
            return reftable_log(self.common_dir() / "reftable", ref)
        path = self.common_dir() / "logs" / ref
        unreadable = False
        raw = b""
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError:
            unreadable = True
        if unreadable:
            raise Failed("the log of a watched ref could not be read")
        return parse_log(raw)

    def readable(self, shas: Iterable[str]) -> set[str]:
        """The commits among the full ids given that can be read in this clone."""
        wanted = sorted({sha for sha in shas if is_full_id(sha)})
        if not wanted:
            return set()
        out = self.git(
            "cat-file",
            "--batch-check",
            data="".join(f"{sha}\n" for sha in wanted).encode("ascii"),
            failure="the objects of a registered clone could not be read",
        )
        found: set[str] = set()
        for sha, line in zip(wanted, out.split(b"\n"), strict=False):
            parts = line.split(b" ")
            if len(parts) == 3 and parts[0] == sha.encode("ascii") and parts[1] == b"commit":
                found.add(sha)
        return found

    def changed_paths(self, old: str, new: str) -> list[str]:
        """Every file that differs between two commits, compared tree to tree."""
        out = self.git(
            "diff-tree",
            "-r",
            "-z",
            "--name-only",
            "--no-renames",
            "--no-commit-id",
            "--end-of-options",
            old,
            new,
            "--",
            failure="two commits of a registered clone could not be compared",
        )
        return [os.fsdecode(path) for path in out.split(b"\x00") if path]

    def files_at(self, commit: str) -> dict[str, str]:
        """Every file of the commit's tree as git stores it: its path, and its blob's id."""
        out = self.git(
            "ls-tree",
            "-r",
            "-z",
            "--full-tree",
            "--end-of-options",
            commit,
            failure="the files of a commit of a registered clone could not be listed",
        )
        files: dict[str, str] = {}
        for item in out.split(b"\x00"):
            if not item:
                continue
            head, _, path = item.partition(b"\t")
            parts = head.split(b" ")
            if len(parts) == 3 and parts[1] == b"blob":
                files[os.fsdecode(path)] = parts[2].decode("ascii")
        return files

    def blobs(self, oids: Iterable[str]) -> dict[str, bytes]:
        """The bytes of each blob exactly as git stores them: no filter, no line ending changed."""
        wanted = sorted(set(oids))
        if not wanted:
            return {}
        out = self.git(
            "cat-file",
            "--batch",
            data="".join(f"{oid}\n" for oid in wanted).encode("ascii"),
            failure="the files of a registered clone could not be read",
        )
        found: dict[str, bytes] = {}
        at = 0
        for oid in wanted:
            end = out.find(b"\n", at)
            parts = out[at:end].split(b" ") if end >= 0 else []
            if len(parts) != 3 or parts[0] != oid.encode("ascii") or parts[1] != b"blob":
                raise Failed("a file of a registered clone could not be read")
            size = int(parts[2])
            found[oid] = out[end + 1 : end + 1 + size]
            at = end + 1 + size + 1
        return found

    def resolve_short(self, short: str) -> str | None:
        """§6.5, CS2.18, ruling 5: the one commit a short id names in this clone, or None when it
        names none or several. The answer must begin with the short id: it is never a branch or
        a tag that happens to be named like one."""
        if not HEX.match(short) or len(short) < SHORTEST:
            return None
        try:
            out = self.git(
                "rev-list",
                "--no-walk",
                "--end-of-options",
                f"{short}^{{commit}}",
                "--",
                failure="a short id could not be resolved",
            )
        except Failed:
            return None
        found = out.decode("ascii", errors="replace").strip()
        return found if is_full_id(found) and found.startswith(short) else None


def parse_log(raw: bytes) -> list[Entry]:
    """A ref's log as git writes it: `<old> <new> <who> <seconds> <zone>\\t<message>`."""
    entries: list[Entry] = []
    for line in raw.split(b"\n"):
        if not line:
            continue
        head = line.split(b"\t", 1)[0].split(b" ")
        try:
            old, new = head[0].decode("ascii"), head[1].decode("ascii")
            seconds = int(head[-2])
        except (IndexError, ValueError, UnicodeDecodeError):
            seconds, old, new = 0, "", ""
        if not (is_full_id(new) and (is_full_id(old) or _NULL.match(old)) and len(head) >= 4):
            raise Failed("the log of a watched ref holds an entry that could not be read")
        entries.append(
            Entry(
                old=None if _NULL.match(old) else old,
                new=new,
                when=datetime.fromtimestamp(seconds, tz=UTC),
            )
        )
    return entries


# --- a reftable's logs (ruling B4 of 2026-11-14) -------------------------------------------------

#: How often the stack is read again when a table it named was removed while it was being read:
#: git compacts a stack by writing a new table and then removing the old ones.
_REFTABLE_TRIES = 5
_MAGIC = b"REFT"


class _Torn(Exception):
    """A table the stack named was gone by the time it was read."""


def reftable_log(directory: Path, ref: str) -> list[Entry] | None:
    """The log of one ref in a reftable stack, oldest first, or None when the stack holds no log
    record of the ref.

    The stack is `tables.list`, oldest table first. A log record is keyed by the ref's name and
    an update index; a newer table's record, or its deletion, hides an older table's record of
    the same key. A record whose later commit is the null id is the placeholder git writes when
    every entry of a log has expired, so that the log is still there: it is not an entry."""
    for _ in range(_REFTABLE_TRIES):
        try:
            return _read_stack(directory, ref)
        except _Torn:
            continue
    raise Failed("the reftable of a registered clone kept changing while it was read")


def _read_stack(directory: Path, ref: str) -> list[Entry] | None:
    unreadable = False
    listed = b""
    try:
        listed = (directory / "tables.list").read_bytes()
    except OSError:
        unreadable = True
    if unreadable:
        raise Failed("the reftable of a registered clone could not be read")
    wanted = ref.encode("utf-8")
    merged: dict[int, tuple[str, str, int] | None] = {}
    seen = False
    for name in listed.split():
        if b"/" in name or name.startswith(b"."):
            raise Failed("the reftable of a registered clone names a table it may not")
        gone = False
        raw = b""
        try:
            raw = (directory / os.fsdecode(name)).read_bytes()
        except FileNotFoundError:
            gone = True
        except OSError:
            unreadable = True
        if gone:
            raise _Torn
        if unreadable:
            raise Failed("a table of the reftable of a registered clone could not be read")
        for (refname, update), record in _table_logs(raw).items():
            if refname == wanted:
                seen = True
                merged[update] = record
    if not seen:
        return None
    entries: list[Entry] = []
    for update in sorted(merged):
        record = merged[update]
        if record is None:
            continue  # deleted by a newer table
        old, new, seconds = record
        if _NULL.match(new):
            continue  # the placeholder of a log whose entries have all expired
        if not (is_full_id(new) and (is_full_id(old) or _NULL.match(old))):
            raise Failed("the log of a watched ref holds an entry that could not be read")
        entries.append(
            Entry(
                old=None if _NULL.match(old) else old,
                new=new,
                when=datetime.fromtimestamp(seconds, tz=UTC),
            )
        )
    return entries


def _varint(data: bytes, at: int) -> tuple[int, int]:
    """The reftable's variable-length number (git's offset varint)."""
    byte = data[at]
    at += 1
    value = byte & 0x7F
    while byte & 0x80:
        byte = data[at]
        at += 1
        value = ((value + 1) << 7) | (byte & 0x7F)
    return value, at


def _table_logs(raw: bytes) -> dict[tuple[bytes, int], tuple[str, str, int] | None]:
    """Every log record of one table: (ref's name, update index) to (earlier commit, later
    commit, seconds), or None for a deletion. A table that cannot be read as the format says
    fails the poll."""
    try:
        return _parse_table(raw)
    except Failed:
        raise
    except (IndexError, ValueError, struct.error, zlib.error, UnicodeDecodeError):
        pass
    raise Failed("a table of the reftable of a registered clone could not be read")


def _parse_table(raw: bytes) -> dict[tuple[bytes, int], tuple[str, str, int] | None]:
    if raw[:4] != _MAGIC or len(raw) < 24:
        raise Failed("a table of the reftable of a registered clone could not be read")
    version = raw[4]
    if version == 1:
        header, hash_size = 24, 20
    elif version == 2:
        header = 28
        hash_id = raw[24:28]
        if hash_id == b"sha1":
            hash_size = 20
        elif hash_id == b"s256":
            hash_size = 32
        else:
            raise Failed("a table of the reftable of a registered clone names a hash it may not")
    else:
        raise Failed("a table of the reftable of a registered clone is of a version not known")
    footer_size = header + 44
    if len(raw) < header + footer_size:
        raise Failed("a table of the reftable of a registered clone is cut short")
    footer = raw[len(raw) - footer_size :]
    if (
        footer[:header] != raw[:header]
        or zlib.crc32(footer[:-4]) != struct.unpack(">I", footer[-4:])[0]
    ):
        raise Failed("a table of the reftable of a registered clone is damaged")
    (log_position,) = struct.unpack(">Q", footer[header + 24 : header + 32])
    end = len(raw) - footer_size
    found: dict[tuple[bytes, int], tuple[str, str, int] | None] = {}
    # A table's first block holds the file's header; one whose first block is a log block has
    # its logs at position 0, which is also what a table with no log says.
    if log_position == 0:
        if raw[header : header + 1] != b"g":
            return found
        at = header
    else:
        at = log_position
    while at < end and raw[at : at + 1] == b"g":
        block_len = int.from_bytes(raw[at + 1 : at + 4], "big")
        inflater = zlib.decompressobj()
        data = inflater.decompress(raw[at + 4 : end])
        if not inflater.eof:
            raise Failed("a log block of a registered clone's reftable is cut short")
        consumed = len(raw[at + 4 : end]) - len(inflater.unused_data)
        if len(data) != block_len - 4 - (header if at == header else 0):
            raise Failed("a log block of a registered clone's reftable is not its stated size")
        _block_logs(data, hash_size, found)
        at += 4 + consumed
    return found


def _block_logs(
    data: bytes, hash_size: int, found: dict[tuple[bytes, int], tuple[str, str, int] | None]
) -> None:
    restarts = int.from_bytes(data[-2:], "big")
    stop = len(data) - 2 - 3 * restarts
    if stop < 0:
        raise Failed("a log block of a registered clone's reftable could not be read")
    at = 0
    last = b""
    while at < stop:
        prefix, at = _varint(data, at)
        suffix_and_type, at = _varint(data, at)
        suffix, kind = suffix_and_type >> 3, suffix_and_type & 0x7
        if prefix > len(last) or at + suffix > stop:
            raise Failed("a log record of a registered clone's reftable could not be read")
        key = last[:prefix] + data[at : at + suffix]
        at += suffix
        last = key
        name, nul, index = key.partition(b"\x00")
        if not nul or len(index) != 8:
            raise Failed("a log record of a registered clone's reftable could not be read")
        update = 0xFFFFFFFFFFFFFFFF - int.from_bytes(index, "big")
        if kind == 0:
            found[(name, update)] = None
            continue
        if kind != 1:
            raise Failed("a log record of a registered clone's reftable is of a type not known")
        old = data[at : at + hash_size].hex()
        new = data[at + hash_size : at + 2 * hash_size].hex()
        at += 2 * hash_size
        for _ in range(2):  # who: the name, then the email
            length, at = _varint(data, at)
            at += length
        seconds, at = _varint(data, at)
        at += 2  # the zone
        length, at = _varint(data, at)
        at += length  # the message
        if at > stop:
            raise Failed("a log record of a registered clone's reftable could not be read")
        found[(name, update)] = (old, new, seconds)


def watched_logs(clone: Clone, since: datetime) -> dict[str, list[Entry]]:
    """§4.2, §4.3, rulings 17 and 18: fetch when the repo names a remote, then read the log of
    each watched ref. A ref that is not there, a log that is not there or holds no entry, and a
    log that does not reach back to `since` each fail the poll."""
    if clone.repo.fetch is not None:
        clone.fetch(clone.repo.fetch)
    logs: dict[str, list[Entry]] = {}
    for watch in clone.repo.watch:
        if not clone.ref_exists(watch.ref):
            raise Failed("a watched ref is not in its clone")
        entries = clone.log(watch.ref)
        if entries is None:
            raise Failed("a watched ref has no log, so the clone cannot say when it moved")
        if not entries:
            raise Failed(
                "the log of a watched ref holds no entry, so the clone cannot say when it moved"
            )
        if not whole(entries):
            raise Failed(
                "the log of a watched ref holds an entry with no earlier commit that is not its"
                " oldest, so the clone cannot say what moved"
            )
        if not reaches(entries, since):
            raise Failed(
                "the poll starts before the oldest entry of a watched ref's log, which cannot vouch"
                " for that time"
            )
        logs[watch.ref] = entries
    return logs
