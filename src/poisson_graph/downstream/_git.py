"""How git is run, and what the working-tree and pull-request asks read with it.

This file is the whole of what this package may run: the commands G1 to G12, G5a and G5b below,
and no other. Every call is a list of arguments with no shell, with nothing on its standard input,
with the repo's root as its working folder, under the environment `_environment` builds, and
begins with the two guards. What git prints on its error stream is read and dropped.

The commands are chosen because they run no filter and no hook and change no content of any file.
Git may freshen the time of its own shared index file under `.git` when it reads one
(`core.splitIndex`), and no option of a call turns that off. One command runs a filter unless told
not to: `ls-files --modified` (G5b) compares the bytes of a file whose time moved,
or that git has just written, and can run the repo's clean filter on them first. So the folder's
filter drivers are listed before it (G5a), and G5b is given three settings for each that switch it
off for that one call. A driver whose name holds `=` cannot be switched off that way, and where one
is named neither G5 nor G5b is run. `diff-index --cached` (G5) compares a commit with git's index
and opens no file, so it needs no setting.

Git's index is never brought up to date, because that rewrites it. So where every file's
time moved, as in a copied checkout, git reads every tracked file again on each ask.

Nothing here opens a file of a checkout itself, writes anywhere, or opens a connection.
"""

from __future__ import annotations

import os
import re
import subprocess

from ._objects import RepoError

MIN_GIT = (2, 24)
#: `GIT_NO_LAZY_FETCH` is honoured from this version; before it a partial clone can fetch.
NO_LAZY_FETCH_FROM = (2, 44)
_VERSION = re.compile(rb"git version (\d+)\.(\d+)")
_FULL_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_SUBMODULE_MODE = b"160000"

_SET = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_LITERAL_PATHSPECS": "1",
}
#: Variables that would point git at a repository other than the one it is run in.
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
_GUARDS = ("-c", "core.fsmonitor=", "-c", f"core.hooksPath={os.devnull}")
_PARTIAL = r"^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$"
_FILTERS = r"^filter\..*\.(clean|process|required)$"


class NoAnswer(Exception):
    """Git gave no answer to one command. It carries nothing: what git printed is dropped."""


def path_of(raw: bytes) -> str:
    """A path git printed, as Python holds one: each byte that is not part of valid UTF-8 is half
    of a surrogate pair, so two paths are the same text only where they are the same path."""
    return raw.decode("utf-8", "surrogateescape")


def _environment(root: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(_SET)
    for name in _ELSEWHERE:
        env.pop(name, None)
    above = os.path.dirname(root)
    ceiling = env.get("GIT_CEILING_DIRECTORIES")
    env["GIT_CEILING_DIRECTORIES"] = above if not ceiling else f"{above}{os.pathsep}{ceiling}"
    return env


def _run(root: str, args: list[str], settings: tuple[str, ...] = ()) -> tuple[int, bytes]:
    """One call to git in a folder: its exit code and what it wrote to its standard output."""
    try:
        done = subprocess.run(
            ["git", *_GUARDS, *settings, *args],
            cwd=root,
            env=_environment(root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise NoAnswer from None
    return done.returncode, done.stdout


def _listed(out: bytes) -> list[bytes]:
    return [entry for entry in out.split(b"\x00") if entry]


def _answer(root: str, args: list[str], settings: tuple[str, ...] = ()) -> bytes:
    code, out = _run(root, args, settings)
    if code != 0:
        raise NoAnswer
    return out


class Git:
    """The git of one call to `downstream`. `start` runs G1 once; the rest read one folder."""

    def __init__(self) -> None:
        self.no_lazy_fetch = False

    # --- G1 to G4 ---------------------------------------------------------------------------

    def start(self, root: str) -> None:
        """G1: git is there and is 2.24 or later, and whether it is 2.44 or later."""
        try:
            code, out = _run(root, ["version"])
        except NoAnswer:
            raise RepoError("no_git", "the git program could not be run") from None
        found = _VERSION.match(out) if code == 0 else None
        if found is None:
            raise RepoError("no_git", "the git program did not say its version")
        version = (int(found.group(1)), int(found.group(2)))
        if version < MIN_GIT:
            raise RepoError("no_git", "the git program is older than 2.24")
        self.no_lazy_fetch = version >= NO_LAZY_FETCH_FROM

    def is_checkout(self, root: str) -> bool:
        """G2: whether this root is the top of a git work tree. A folder inside a larger
        repository is not: under the ceiling rule git finds no repository there."""
        if not os.path.lexists(os.path.join(root, ".git")):
            return False
        try:
            out = _answer(root, ["rev-parse", "--show-toplevel"])
        except NoAnswer:
            return False
        top = out[:-1] if out.endswith(b"\n") else out
        if not top:
            return False
        return os.path.realpath(os.fsdecode(top)) == root

    def is_partial(self, root: str) -> bool:
        """G3: whether this is a partial clone. Any name printed means yes."""
        code, out = _run(root, ["config", "--name-only", "-z", "--get-regexp", _PARTIAL])
        if code == 0 and out:
            return True
        if code == 1 and not out:
            return False
        raise NoAnswer

    def resolve(self, root: str, name: str) -> str | None:
        """G4: a commit's name to its full id, or `None` when it names no commit here."""
        code, out = _run(root, ["rev-parse", "--verify", "--quiet", name + "^{commit}"])
        if code == 1 and not out:
            return None
        found = out.decode("ascii", "replace").strip()
        if code != 0 or _FULL_ID.fullmatch(found) is None:
            raise NoAnswer
        return found

    # --- G5a to G8: the working tree ----------------------------------------------------------

    def drivers(self, root: str) -> list[str]:
        """G5a: the names of the folder's filter drivers, sorted, each once. Each name printed
        is `filter.<name>.<key>`, and `<name>` is everything between the first dot and the
        last."""
        code, out = _run(root, ["config", "--name-only", "-z", "--get-regexp", _FILTERS])
        if code == 1 and not out:
            return []
        if code != 0:
            raise NoAnswer
        names = set()
        for entry in _listed(out):
            printed = os.fsdecode(entry)
            first, last = printed.find("."), printed.rfind(".")
            if first < 0 or last <= first:
                raise NoAnswer
            names.add(printed[first + 1 : last])
        return sorted(names)

    def tracked(self, root: str, commit: str) -> list[bytes]:
        """G5a, G5 and G5b, each run only when the one before it answered: the tracked paths
        that differ between the commit and the index, then the rest of those that differ between
        the index and the files on disk. A file that is not as the commit holds it differs in one
        of the two, so no change is missed, but for an entry git was told not to look at
        (`skip-worktree`, `assume-unchanged`). A file whose time alone moved differs in neither,
        unless one of the folder's filters rewrites it.

        G5b is run with the folder's filters switched off. Where a driver's name holds `=`, git
        would cut the setting at the first `=` and the filter would still run, so neither G5 nor
        G5b is run there and that is git giving no answer."""
        names = self.drivers(root)
        if any("=" in name for name in names):
            raise NoAnswer
        settings: list[str] = []
        for name in names:
            settings += [
                "-c",
                f"filter.{name}.clean=",
                "-c",
                f"filter.{name}.process=",
                "-c",
                f"filter.{name}.required=false",
            ]
        staged = _answer(
            root,
            [
                "diff-index",
                "--cached",
                "--name-only",
                "-z",
                "--no-renames",
                "--ignore-submodules=dirty",
                commit,
                "--",
            ],
        )
        on_disk = _answer(root, ["ls-files", "--modified", "--deleted", "-z"], tuple(settings))
        # Git prints a deleted file twice, and an unmerged one once for each of its index entries.
        return list(dict.fromkeys(_listed(staged) + _listed(on_disk)))

    def in_index(self, root: str) -> list[bytes]:
        """G6: in a checkout with no commit, every path in the index."""
        return _listed(_answer(root, ["ls-files", "--cached", "-z"]))

    def untracked(self, root: str) -> list[bytes]:
        """G7: the files not tracked and not ignored. A worktree or a clone inside the checkout
        is one path, which git writes ending in `/`; that is removed."""
        out = _answer(root, ["ls-files", "--others", "--exclude-standard", "-z"])
        return [entry.rstrip(b"/") for entry in _listed(out) if entry.rstrip(b"/")]

    def submodules(self, root: str) -> list[bytes]:
        """G8: the paths that are submodules, the index entries of mode 160000."""
        found = []
        for entry in _listed(_answer(root, ["ls-files", "--stage", "-z"])):
            head, tab, path = entry.partition(b"\t")
            if tab and head.split(b" ", 1)[0] == _SUBMODULE_MODE and path not in found:
                found.append(path)
        return found

    def changed_inside(self, folder: str) -> bool:
        """Whether a checked-out submodule holds a tracked change or a file not tracked and not
        ignored, found with this module's own commands run inside it, down through its own
        submodules.
        One that cannot be looked into counts as changed and is not read further: the safe
        direction, and no failure of the call."""
        try:
            if self.is_partial(folder) and not self.no_lazy_fetch:
                return True
            head = self.resolve(folder, "HEAD")
            listed = self.in_index(folder) if head is None else self.tracked(folder, head)
            changed = bool(listed) or bool(self.untracked(folder))
            for path in self.submodules(folder):
                inner = os.path.join(folder, os.fsdecode(path))
                if os.path.lexists(os.path.join(inner, ".git")) and self.changed_inside(inner):
                    changed = True
            return changed
        except NoAnswer:
            return True

    def working_tree(self, root: str, commit: str | None) -> set[str]:
        """The changed paths of one checkout against a commit, or with no commit every path in
        its index: tracked changes, untracked files that are not ignored, and each checked-out
        submodule that holds a change of its own. Raises `NoAnswer`."""
        raw = set(self.in_index(root) if commit is None else self.tracked(root, commit))
        raw.update(self.untracked(root))
        for path in self.submodules(root):
            inner = os.path.join(root, os.fsdecode(path))
            if os.path.lexists(os.path.join(inner, ".git")) and self.changed_inside(inner):
                raw.add(path)
        return {path_of(path) for path in raw}

    # --- G9 to G12: commits ---------------------------------------------------------------------

    def merge_bases(self, root: str, base: str, head: str) -> list[str]:
        """G9: every merge base of two commits. An empty list means there is none."""
        code, out = _run(root, ["merge-base", "--all", base, head])
        if code == 1 and not out:
            return []
        found = out.decode("ascii", "replace").split()
        if code != 0 or not found or any(_FULL_ID.fullmatch(one) is None for one in found):
            raise NoAnswer
        return sorted(set(found))

    def between(self, root: str, older: str, newer: str) -> set[str]:
        """G10: the paths that differ between two commits. Two trees are compared; no file on
        disk is read."""
        out = _answer(
            root,
            [
                "diff-tree",
                "-r",
                "--name-only",
                "-z",
                "--no-renames",
                "--ignore-submodules=none",
                older,
                newer,
                "--",
            ],
        )
        return {path_of(path) for path in _listed(out)}

    def file_at(self, root: str, commit: str, path: str) -> bytes | None:
        """G11, then G12: a file's bytes at a commit, or `None` when the commit does not hold
        it as a file. `cat-file` applies no filter and no text conversion."""
        out = _answer(root, ["ls-tree", "-z", "--full-tree", commit, "--", path])
        entries = _listed(out)
        if not entries:
            return None
        fields = entries[0].partition(b"\t")[0].split()
        if len(fields) != 3 or fields[1] != b"blob":
            return None
        blob = fields[2].decode("ascii", "replace")
        if _FULL_ID.fullmatch(blob) is None:
            raise NoAnswer
        return _answer(root, ["cat-file", "blob", blob])
