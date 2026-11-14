"""How git is run, and what the git and setup sources read from a clone (CS2 §4.2 to §4.5).

Every call to `git` is a list of arguments with no shell, with prompts turned off
(`GIT_TERMINAL_PROMPT=0`, ruling 9 of 2026-11-13), and with `--end-of-options` or `--` before any
ref, id, path or remote's name. Commit ids read from a log are handed to git on its standard
input only after they are checked to be full ids. Nothing git prints on its error stream is
kept: it is read and dropped, never copied into an exception, a log line or a record.

A failure is a `Failed` with one plain line of this module's own. It never holds a path, a URL,
a ref's name, a line of git's output or any content, and it is raised with nothing chained
beneath it (ruling 10 of 2026-11-13).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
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


# --- a registered clone ------------------------------------------------------------------------


class Clone:
    """A registered repo's clone on this machine, read through git. Nothing here writes to it,
    but the fetch a repo asks for."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.env = environment(for_clone=repo.path)
        self._common: Path | None = None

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

    def log(self, ref: str) -> list[Entry] | None:
        """The clone's own log of the ref, oldest first, or None when it keeps none."""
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
        if not reaches(entries, since):
            raise Failed(
                "the poll starts before the oldest entry of a watched ref's log, which cannot vouch"
                " for that time"
            )
        logs[watch.ref] = entries
    return logs
