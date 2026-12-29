"""A commit, git's index and the files on disk, compared apart from the read under test.

The read of tracked changes asks git two questions: which paths differ between a commit and the
index, and which differ between the index and the files on disk. `differ` answers both a second
time, and a third question beside them (which tracked paths differ between the commit and the
files), from plain listings: `ls-tree` for the commit, `ls-files --stage` for the index, and
the directory itself for the files, whose bytes are hashed here as git hashes a blob. Both
listings read no file of the work tree, and they are run with the kit's own environment: no
user or system config, no hook and no monitor. No filter and no text conversion is applied to a
file's bytes, so the repositories this is used on declare neither.

`copied` makes the copy of a checkout that `cp -R` makes: every file is written anew, so every
time git recorded for a file has moved and no byte has. `times_moved` lists the tracked files
whose time is not the one the index recorded, from `ls-files --debug` and the directory.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path

from .repos import Repo, World

LINK, GITLINK = "120000", "160000"


def copied(repo: Repo, name: str | None = None) -> Path:
    """A copy of a built checkout, beside it, made as `cp -R` makes one. Every regular file of
    the copy has another time than its original: the builder dates the original's in the past."""
    target = repo.root.with_name(name or f"{repo.root.name}-copy")
    assert not target.exists(), f"{target} is already there"
    subprocess.run(["cp", "-R", str(repo.root), str(target)], check=True)
    for path in repo._work_files():
        if path.is_file() and not path.is_symlink():
            twin = target / path.relative_to(repo.root)
            assert os.lstat(twin).st_mtime_ns != os.lstat(path).st_mtime_ns, (
                f"the copy kept the time of {path.relative_to(repo.root)}"
            )
    return target


def times_moved(world: World, root: Path) -> set[str]:
    """The tracked regular files of one repository whose modification time on disk is not the
    one its index recorded. Git compares the bytes of such a file, and of no other whose size
    is as recorded. A git built without sub-second times records whole seconds only."""
    out: set[str] = set()
    path = ""
    for line in world.git(root, "ls-files", "--debug").splitlines():
        if not line.startswith(" "):
            path = line
            assert not path.startswith('"'), f"a path git quotes: {path}"
        elif line.strip().startswith("mtime:"):
            seconds, _, nanoseconds = line.split(":", 1)[1].strip().partition(":")
            try:
                info = os.lstat(root / path)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            there = divmod(info.st_mtime_ns, 1_000_000_000)
            if int(seconds) != there[0] or int(nanoseconds) not in (0, there[1]):
                out.add(path)
    return out


def blob_id(data: bytes, like: str) -> str:
    """The id git gives these bytes as a blob, in the hash the id `like` is written in."""
    algorithm = hashlib.sha1 if len(like) == 40 else hashlib.sha256
    return algorithm(b"blob %d\x00" % len(data) + data).hexdigest()


def at_commit(world: World, root: Path, commit: str) -> dict[str, tuple[str, str]]:
    """Every path of a commit's tree with its mode and object id, from `ls-tree -r`."""
    out: dict[str, tuple[str, str]] = {}
    for entry in world.git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split("\x00"):
        if entry:
            head, _, path = entry.partition("\t")
            mode, _kind, found = head.split()
            out[path] = (mode, found)
    return out


def in_index(world: World, root: Path) -> dict[str, tuple[str, str] | None]:
    """Every path of the index with its mode and object id, from `ls-files --stage`. A path that
    is not merged (it has no entry at stage 0) is given `None`."""
    out: dict[str, tuple[str, str] | None] = {}
    for entry in world.git(root, "ls-files", "--stage", "-z").split("\x00"):
        if entry:
            head, _, path = entry.partition("\t")
            mode, found, stage = head.split()
            out[path] = (mode, found) if stage == "0" else None
    return out


def on_disk(world: World, root: Path, path: str, like: str) -> tuple[str, str] | None:
    """What is on disk at a path, as the mode and object id git would record for it with no
    filter applied, or `None` where no file, link or checked-out repository is there. A folder
    that holds a repository is read as that repository's checked-out commit."""
    full = root / path
    try:
        info = os.lstat(full)
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode):
        return (LINK, blob_id(os.fsencode(os.readlink(full)), like))
    if stat.S_ISDIR(info.st_mode):
        if not os.path.lexists(full / ".git"):
            return None
        return (GITLINK, world.git(full, "rev-parse", "--verify", "--quiet", "HEAD", ok=False))
    if not stat.S_ISREG(info.st_mode):
        return None
    mode = "100755" if info.st_mode & 0o100 else "100644"
    return (mode, blob_id(full.read_bytes(), like))


def differ(world: World, root: Path, commit: str) -> tuple[set[str], set[str], set[str]]:
    """Three sets of tracked paths, each worked out from the listings and the directory:

    - those that differ between the commit and the index;
    - those that differ between the index and the files on disk;
    - those that differ between the commit and the files on disk, a path being tracked when
      the commit or the index holds it.

    A path differs when one side holds it and the other does not, or when its kind, its
    executable bit or its bytes differ. A submodule that is not checked out differs from
    nothing, as git reads it."""
    was, staged = at_commit(world, root, commit), in_index(world, root)

    def same(path: str, recorded: tuple[str, str] | None, found: tuple[str, str] | None) -> bool:
        if recorded is not None and recorded[0] == GITLINK and found is None:
            return os.path.isdir(root / path)
        return recorded == found

    commit_index: set[str] = set()
    index_files: set[str] = set()
    commit_files: set[str] = set()
    for path in sorted(set(was) | set(staged)):
        found = on_disk(world, root, path, commit)
        if path in staged:
            merged = staged[path]
            if merged is None or merged != was.get(path):
                commit_index.add(path)
            if merged is None or not same(path, merged, found):
                index_files.add(path)
        else:
            commit_index.add(path)
        if not same(path, was.get(path), found):
            commit_files.add(path)
    return commit_index, index_files, commit_files
