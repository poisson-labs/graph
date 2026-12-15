"""Real git repositories for the tests of our own adapter, built in a temporary folder
by the test that needs them: commits, branches, force-pushes, rewinds, the ref's own log, shallow
clones and commits that can no longer be read. Nothing here opens a connection and nothing reads
this machine's own repositories or its git configuration.

How a history is made:

- Commits are written with `git fast-import`, each dated a year before anything moves
  (`OLD`), so a commit's own date is never the time of the movement that brought it (CS2.5).
- A movement of a watched ref is one `git update-ref` under a fixed committer date, which is what
  git writes into the ref's log for a fetch or a push; `Repo.fetch` makes the same entry with a
  real `git fetch` from a real `file://` remote, and the shallow clones are made that way.
- A commit that "can no longer be read" has its object file removed (`Repo.drop`). Git itself
  keeps an object that a ref's log still names, so a pruned tip cannot be made any other way.

The fixture always runs the real `git` by its full path, so a test that puts a scripted `git`
first on the search path (`scripted_git`) scripts only what the adapter runs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tests import helpers as h
from tests import own_reference as ref

WATCHED = "refs/remotes/origin/main"
STAGING = "refs/remotes/origin/staging"
#: Every fixture commit's own date, unless a test says otherwise: a year before anything moves.
OLD = h.T0 - timedelta(days=365)
REAL_GIT = shutil.which("git") or "git"

Content = bytes | str


def stamp(when: datetime) -> str:
    return f"{int(when.timestamp())} +0000"


def environment(when: datetime | None = None) -> dict[str, str]:
    """What the fixture's own git runs under: no configuration of this machine's, a fixed name."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        LC_ALL="C",
        GIT_AUTHOR_NAME="Fixture",
        GIT_AUTHOR_EMAIL="fixture@example.invalid",
        GIT_COMMITTER_NAME="Fixture",
        GIT_COMMITTER_EMAIL="fixture@example.invalid",
    )
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = stamp(when)
    return env


def as_bytes(content: Content) -> bytes:
    return content if isinstance(content, bytes) else content.encode("utf-8")


@dataclass(frozen=True)
class Spec:
    """One commit to write: the whole tree, the parent (an index into the same batch, a commit id,
    or None for a commit with no history), and what the commit says about itself."""

    files: Mapping[str, Content]
    parent: int | str | None = None
    message: str = "work"
    when: datetime = OLD
    author: str = "Dev One"
    email: str = "dev@example.invalid"


class Repo:
    def __init__(self, path: Path, *, init: bool = True) -> None:
        self.path = Path(path)
        self.trees: dict[str, dict[str, bytes]] = {}
        self._batch = 0
        if init:
            self.path.mkdir(parents=True, exist_ok=True)
            # `init -b` needs git 2.28; naming HEAD works on every git
            self.git("init", "-q", ".")
            self.git("symbolic-ref", "HEAD", "refs/heads/main")

    @property
    def dot_git(self) -> Path:
        return self.path / ".git"

    def git(
        self, *args: str, when: datetime | None = None, data: bytes | None = None, ok: bool = True
    ) -> str:
        done = subprocess.run(
            [REAL_GIT, *args],
            cwd=self.path,
            env=environment(when),
            input=data,
            capture_output=True,
            check=False,
        )
        if ok and done.returncode != 0:
            raise AssertionError(
                f"the fixture's own git {args[0]} failed: {done.stderr.decode(errors='replace')}"
            )
        return done.stdout.decode().strip()

    # --- commits ----------------------------------------------------------------------------

    def commits(self, specs: Sequence[Spec], *, loose: bool = True) -> list[str]:
        """Write the commits in one `git fast-import` and return their full ids, in order. They are
        written as loose objects, so one can be dropped, unless `loose` is false."""
        self._batch += 1
        stream: list[bytes] = []
        for number, spec in enumerate(specs, start=1):
            who = f"{spec.author} <{spec.email}> {stamp(spec.when)}".encode()
            message = spec.message.encode("utf-8")
            stream += [
                f"commit refs/scratch/b{self._batch}-{number}\n".encode(),
                f"mark :{number}\n".encode(),
                b"author " + who + b"\n",
                b"committer " + who + b"\n",
                f"data {len(message)}\n".encode(),
                message,
                b"\n",
            ]
            if isinstance(spec.parent, int):
                stream.append(f"from :{spec.parent + 1}\n".encode())
            elif isinstance(spec.parent, str):
                stream.append(f"from {spec.parent}\n".encode())
            stream.append(b"deleteall\n")
            for path, content in sorted(spec.files.items()):
                body = as_bytes(content)
                stream += [
                    b"M 100644 inline " + path.encode("utf-8") + b"\n",
                    f"data {len(body)}\n".encode(),
                    body,
                    b"\n",
                ]
            stream.append(b"\n")
        marks = self.dot_git / f"marks-{self._batch}"
        self.git(
            "-c",
            f"fastimport.unpackLimit={100000000 if loose else 1}",
            "fast-import",
            "--quiet",
            f"--export-marks={marks}",
            data=b"".join(stream),
        )
        by_mark = dict(line.split() for line in marks.read_text().splitlines())
        ids = [by_mark[f":{number}"] for number in range(1, len(specs) + 1)]
        for sha, spec in zip(ids, specs):
            self.trees[sha] = {path: as_bytes(content) for path, content in spec.files.items()}
        return ids

    def commit(self, files: Mapping[str, Content], **said: object) -> str:
        return self.commits([Spec(files=files, **said)])[0]  # type: ignore[arg-type]

    # --- the ref's log ----------------------------------------------------------------------

    def move(
        self, sha: str, when: datetime, *, ref: str = WATCHED, message: str = "fetch origin: moved"
    ) -> None:
        """Point the ref at the commit, as a fetch that brought it would, at that time. The first
        call for a ref creates it, which the log records as a creation."""
        self.git("update-ref", "--create-reflog", "-m", message, ref, sha, when=when)

    def log_path(self, ref: str = WATCHED) -> Path:
        return self.dot_git / "logs" / ref

    def raw_entry(self, old: str, new: str, when: datetime, *, ref: str = WATCHED) -> None:
        """Append one entry to the ref's log as git writes it. Used only for an entry whose two
        tips are equal, which `git update-ref` does not record."""
        line = f"{old} {new} Fixture <fixture@example.invalid> {stamp(when)}\tfetch origin: no change\n"
        with self.log_path(ref).open("a") as log:
            log.write(line)

    def entries(self, ref: str = WATCHED) -> list[ref_entry]:
        """The ref's log as the fixture reads it from the file, for the reference."""
        found: list[ref_entry] = []
        for line in self.log_path(ref).read_text().splitlines():
            head = line.split("\t", 1)[0].split(" ")
            old, new, seconds = head[0], head[1], int(head[-2])
            found.append(
                (None if set(old) == {"0"} else old, new, datetime.fromtimestamp(seconds, tz=UTC))
            )
        return found

    # --- a log that is no longer whole --------------------

    def forget(self, when: datetime, *, ref: str = WATCHED) -> None:
        """Take the one entry recorded at that time out of the ref's log with `git reflog delete`,
        as an entry that expired by itself: the entries either side of it are left as they were."""
        times = [entry_when for _, _, entry_when in self.entries(ref)]
        assert times.count(when) == 1, "exactly one entry of the log has that time"
        self.forget_entry(times.index(when), ref=ref)
        assert when not in [entry_when for _, _, entry_when in self.entries(ref)]

    def forget_entry(self, position: int, *, ref: str = WATCHED) -> None:
        """Take the entry at that position of the ref's log (0 is the oldest) out of it."""
        before = self.entries(ref)
        self.git("reflog", "delete", f"{ref}@{{{len(before) - 1 - position}}}")
        assert self.entries(ref) == before[:position] + before[position + 1 :], (
            "the other entries are as they were"
        )

    def expire(self, before: datetime, *, ref: str = WATCHED) -> None:
        """Expire every entry of the ref's log older than that time, as `git gc` does once an
        entry is older than `gc.reflogExpire` (90 days unless set): the entries that stay are
        left as they were, so the oldest keeps the earlier tip it was written with."""
        at = str(int(before.timestamp()))
        self.git("reflog", "expire", f"--expire={at}", f"--expire-unreachable={at}", ref)

    def empty(self, *, ref: str = WATCHED) -> None:
        """Expire every entry of the ref's log. The log is still there and holds none."""
        self.git("reflog", "expire", "--expire=all", "--expire-unreachable=all", ref)
        assert self.log_path(ref).exists() and self.entries(ref) == []

    # --- what can no longer be read -----------------------------------------------------------

    def drop(self, *shas: str) -> None:
        """Remove the commits' own objects, so the clone can no longer read them. The ref's log
        still names them. Objects a clone or a fetch left in a pack are unpacked first."""
        for sha in shas:
            loose = self.dot_git / "objects" / sha[:2] / sha[2:]
            if not loose.exists():
                self._unpack()
            loose.unlink()
            assert not self.readable(sha)

    def _unpack(self) -> None:
        packs = self.dot_git / "objects" / "pack"
        for pack in sorted(packs.glob("*.pack")):
            aside = self.dot_git / pack.name
            pack.rename(aside)
            for leftover in packs.glob(pack.stem + ".*"):
                leftover.unlink()
            self.git("unpack-objects", "-q", data=aside.read_bytes())
            aside.unlink()

    def ambiguous_prefix(self) -> str:
        """Four characters that begin the ids of two commits of this repo: 1,500 commits are
        written, which share no history with anything, and the first two that agree are taken."""
        seen: set[str] = set()
        for sha in self.commits([Spec({"n.txt": f"{n}\n"}) for n in range(1500)], loose=False):
            if sha[:4] in seen:
                assert self.git("rev-parse", "--verify", "--quiet", sha[:4], ok=False) == ""
                return sha[:4]
            seen.add(sha[:4])
        raise AssertionError("no two of 1,500 commits share their first four characters")

    def readable(self, sha: str) -> bool:
        done = subprocess.run(
            [REAL_GIT, "cat-file", "-e", f"{sha}^{{commit}}"],
            cwd=self.path,
            env=environment(),
            capture_output=True,
            check=False,
        )
        return done.returncode == 0

    def gone(self) -> frozenset[str]:
        return frozenset(sha for sha in self.trees if not self.readable(sha))

    # --- a real remote ------------------------------------------------------------------------

    def branch(self, sha: str, *, name: str = "main") -> None:
        """Point a local branch at the commit: what a push that the host accepted does, forced or not."""
        self.git("update-ref", f"refs/heads/{name}", sha)

    def fetch(self, when: datetime, *args: str, ok: bool = True) -> None:
        self.git("fetch", "-q", *args, "origin", when=when, ok=ok)

    # --- for the reference ------------------------------------------------------------------

    def model(
        self,
        name: str,
        *,
        services: Sequence[ref.Service] = (),
        declared: Sequence[ref.Declared] = (),
        watches: Sequence[tuple[str, str]] = ((WATCHED, "production"),),
        trees: Mapping[str, Mapping[str, bytes]] | None = None,
    ) -> ref.Model:
        known = dict(self.trees if trees is None else trees)
        return ref.Model(
            name=name,
            watches=tuple(watches),
            services=tuple(services),
            declared=tuple(declared),
            entries={r: self.entries(r) for r, _ in watches},
            trees=known,
            gone=frozenset(sha for sha in known if not self.readable(sha)),
        )


ref_entry = tuple[str | None, str, datetime]


def clone(origin: Repo, to: Path, *, depth: int | None = None) -> Repo:
    """A real clone of a real repository on this disk, over `file://`, shallow when asked."""
    args = ["clone", "-q", "--no-checkout"] + (["--depth", str(depth)] if depth else [])
    done = subprocess.run(
        [REAL_GIT, *args, origin.path.as_uri(), str(to)],
        env=environment(),
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    made = Repo(to, init=False)
    made.trees = origin.trees
    return made


# --- a scripted git -----------------------------------------------------------------------------

SCRIPT = """#!/bin/sh
{{ printf 'CALL\\0PROMPT=%s\\0' "${{GIT_TERMINAL_PROMPT-unset}}"; for a in "$@"; do printf 'ARG=%s\\0' "$a"; done; }} >> '{log}'
for a in "$@"; do case "$a" in --version|version) {version} ;; esac; done
{then}
exec '{real}' "$@"
"""


def scripted_git(bin_dir: Path, *, log: Path, mode: str = "pass", marker: str = "") -> Path:
    """Write a `git` into `bin_dir` that records every call's arguments and then does what `mode`
    says: `pass` runs the real git; `noisy` writes a marked line to its error stream and runs the
    real git; `fail` writes a marked line to its error stream and exits 128; `old` answers a
    question about its version as git 2.23 would and otherwise runs the real git. A question
    about the version is always answered, so a build that asks first still reaches the failure.
    """
    version = "echo 'git version 2.23.0'; exit 0" if mode == "old" else f"exec '{REAL_GIT}' \"$@\""
    then = {
        "pass": ":",
        "old": ":",
        "noisy": f"echo 'warning: {marker}' >&2",
        "fail": f"echo 'fatal: {marker}' >&2; exit 128",
    }[mode]
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "git"
    script.write_text(SCRIPT.format(log=log, version=version, then=then, real=REAL_GIT))
    script.chmod(0o755)
    return bin_dir


def calls(log: Path) -> list[dict[str, object]]:
    """Every call the scripted git recorded: its arguments, and whether prompts were off."""
    if not log.exists():
        return []
    found: list[dict[str, object]] = []
    for chunk in log.read_bytes().split(b"CALL\x00")[1:]:
        parts = [p.decode("utf-8", errors="replace") for p in chunk.split(b"\x00") if p]
        found.append(
            {
                "prompt": next(
                    (p[len("PROMPT=") :] for p in parts if p.startswith("PROMPT=")), "unset"
                ),
                "args": [p[len("ARG=") :] for p in parts if p.startswith("ARG=")],
            }
        )
    return found
