"""Temporary git repositories built from recipes, and what is checked around them.

A `World` holds, in one temporary folder: the repositories a test builds; the programs planted in
them, each leaving a mark when run; and a stand-in `git` that writes down every call (arguments,
working folder, the `GIT_*` environment, what was on standard input) and then runs the real git.

The oracles here need no git. Every commit's files are written down by the builder as it makes
the commit, with the commit's parents, so the changed paths of a working tree are worked out by
comparing those files with the directory, and a pull request's by brute force over the parents.

**The index is never left "racily clean" unless a recipe asks.** Git re-reads, through the repo's
clean filter, any tracked file whose recorded time is not earlier than the second its index was
written. A just-built repository is in that state, so the builder dates every file it commits or
stages in the past. A world built with `racy=True` skips that.

**Rows G5a, G5 and G5b.** `Repo.unsettle` makes every index entry racily clean for certain,
whatever second the builder ran in. `World.drivers` asks the real git which filter drivers a
folder's config names. `which_row` names the row a call is; `which_command` answers "G5" for all
three calls of the read of tracked changes, for the tests that name twelve commands.
`filters_broken` holds a run's calls to the filter rule.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .build import FIX

NULL = os.devnull
OLD = 1_500_000_000  # 2017: every time the builder dates a file with is earlier than any index it writes
HOOKS = [
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "pre-push",
    "pre-receive",
    "update",
    "proc-receive",
    "post-receive",
    "post-update",
    "reference-transaction",
    "push-to-checkout",
    "pre-auto-gc",
    "post-rewrite",
    "sendemail-validate",
    "fsmonitor-watchman",
    "post-index-change",
]
ELSEWHERE = [
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
]
SET = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_LITERAL_PATHSPECS": "1",
}
PARTIAL_PATTERN = r"^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$"
FILTER_PATTERN = r"^filter\..*\.(clean|process|required)$"

SHIM = """#!{python}
import json, os, sys
args = sys.argv[1:]
data = sys.stdin.buffer.read()
with open({log!r}, "a") as log:
    log.write(json.dumps({{"args": args, "cwd": os.getcwd(), "stdin": len(data),
                           "env": {{k: v for k, v in os.environ.items() if k.startswith("GIT_")}}}}) + "\\n")
pretend = {pretend!r}
if args[-1:] == ["version"] and os.path.exists(pretend):
    sys.stdout.write(open(pretend).read())
    sys.exit(0)
os.execv({real!r}, [{real!r}] + args)
"""

#: A long-running filter process that works: git's filter protocol, version 2, with the content
#: passed through as it is. It leaves its mark the moment it is started.
PROCESS = """#!{python}
import sys
open({mark!r}, "a").write("started\\n")
i, o = sys.stdin.buffer, sys.stdout.buffer
def packet():
    head = i.read(4)
    if not head:
        sys.exit(0)
    size = int(head, 16)
    return None if size == 0 else i.read(size - 4)
def packets():
    out = []
    while True:
        one = packet()
        if one is None:
            return out
        out.append(one)
def write(data):
    o.write(b"%04x" % (len(data) + 4) + data)
def flush():
    o.write(b"0000")
    o.flush()
assert packet() == b"git-filter-client\\n"
packets()
write(b"git-filter-server\\n"); write(b"version=2\\n"); flush()
packets()
write(b"capability=clean\\n"); write(b"capability=smudge\\n"); flush()
while True:
    packets()
    data = b"".join(packets())
    write(b"status=success\\n"); flush()
    for at in range(0, len(data), 60000):
        write(data[at:at + 60000])
    flush(); flush()
"""


def real_git() -> str:
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(folder, "git")
        if (
            os.path.isfile(candidate)
            and os.access(candidate, os.X_OK)
            and "dwn1-shim" not in candidate
        ):
            return candidate
    raise AssertionError("this suite needs the git program")


def reads_partial_clones() -> bool:
    """Whether this machine's git can read a partial clone without fetching (git 2.44 and
    later). On an older git the package refuses every partial clone it would have to read."""
    said = subprocess.run([real_git(), "version"], capture_output=True, check=True).stdout.decode()
    found = re.search(r"(\d+)\.(\d+)", said)
    assert found is not None, said
    return (int(found[1]), int(found[2])) >= (2, 44)


def tree_state(top: Path) -> dict[str, tuple[str, int, int]]:
    """Every file, link and folder under a folder: its bytes' hash, its time and its size."""
    out: dict[str, tuple[str, int, int]] = {}
    for folder, dirs, names in os.walk(top):
        dirs.sort()
        for name in sorted(names) + dirs:
            path = Path(folder) / name
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                what = "link:" + os.readlink(path)
            elif stat.S_ISDIR(info.st_mode):
                out[str(path.relative_to(top)) + "/"] = ("dir", 0, 0)
                continue
            else:
                try:
                    what = hashlib.sha256(path.read_bytes()).hexdigest()
                except PermissionError:
                    what = "unreadable"
            out[str(path.relative_to(top))] = (what, info.st_mtime_ns, info.st_size)
    return out


def changed_between(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


#: The folders `more/solo.toml` gives its nodes, each with its node's id.
SOLO_NODES = {
    "agent": "agent:solo",
    "services/svc": "service:svc",
    "vendor/watched": "shared:vendored",
}


def covered(path: str, nodes: Mapping[str, str] = SOLO_NODES) -> str | None:
    """The node whose folder holds a path, or `None` for a path no node's folder holds."""
    for folder, node in nodes.items():
        if path == folder or path.startswith(folder + "/"):
            return node
    return None


def unmatched(got: Mapping[str, Any], repo: str) -> set[str]:
    """The paths an answer lists as unmatched under one repo's name."""
    return {
        p.split(":", 1)[1]
        for p in got["walk"]["input"]["unmatched_paths"]
        if p.split(":", 1)[0] == repo
    }


class Repo:
    """One built repository: where it is, its commits by label, and what the oracles need."""

    def __init__(self, world: World, name: str, root: Path, racy: bool) -> None:
        self.world, self.name, self.root, self.racy = world, name, root, racy
        self.commits: dict[str, str] = {}
        self.files: dict[str, dict[str, bytes]] = {}  # commit id -> path -> bytes
        self.parents: dict[str, tuple[str, ...]] = {}
        self.head: str | None = None
        self.touched: set[str] = set()  # written or staged since the commit
        self.ignored: set[str] = set()
        self.nested: set[str] = set()  # a worktree or a clone inside: one path
        self.subs: dict[str, Repo] = {}
        self.raw: dict[bytes, bytes] = {}  # index-only paths, by their bytes
        self.sub_changed: set[str] = set()
        self.count = 0

    # --- running git to build ---------------------------------------------------------------
    def git(self, *args: str, ok: bool = True, cwd: Path | None = None) -> str:
        return self.world.git(cwd or self.root, *args, ok=ok)

    def _age(self, paths: Iterable[Path]) -> None:
        if self.racy:
            return
        # A new past time on every pass: an edit that keeps a file's size, made in the second the
        # index was last written, would otherwise leave nothing for git to see.
        self.world.tick += 1
        stamp = OLD + self.world.tick
        for path in paths:
            if path.is_file() and not path.is_symlink():
                os.utime(path, (stamp, stamp))

    def _work_files(self) -> list[Path]:
        out = []
        for folder, dirs, names in os.walk(self.root):
            dirs[:] = [d for d in dirs if d != ".git"]
            out.extend(Path(folder) / n for n in names if n != ".git")
        return out

    def settle(self) -> None:
        """Date every file in the past and let git record it, so no entry is racily clean."""
        if self.racy:
            return
        self._age(self._work_files())
        tops = [self.root] + [self.root / n for n in sorted(self.nested)]
        for top in tops:
            self.world.git(top, "update-index", "-q", "--refresh", ok=False)
        for sub in self.subs.values():
            sub.settle()

    def unsettle(self) -> None:
        """Make every index entry racily clean for certain, here and in every submodule: date the
        index file earlier than any file. Git then reads each tracked file whose size has not
        changed, which is what it does in a checkout that was just written. No byte of the index
        changes."""
        index = Path(self.world.git(self.root, "rev-parse", "--absolute-git-dir")) / "index"
        if index.exists():
            os.utime(index, (OLD - 1, OLD - 1))
        for sub in self.subs.values():
            sub.unsettle()

    # --- the steps a recipe may take --------------------------------------------------------
    def write(self, path: str, text: str = "x\n") -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        self.touched.add(path)

    def setup(self, file: str, path: str = "poisson.toml") -> None:
        """Put one of the fixtures' setup files in the work tree."""
        self.write(path, (FIX / file).read_text())

    def index_raw(self, hexname: str, text: str = "x\n") -> None:
        """A tracked path whose name is given as hexadecimal bytes and is never on disk: how a
        name that is not UTF-8 is made on a disk that refuses one. It is in every commit made
        after this step, and the work tree lacks it, so git reads it as a deleted file."""
        self.raw[bytes.fromhex(hexname)] = text.encode("utf-8")

    def _add_raw(self) -> None:
        for name, content in self.raw.items():
            blob = (
                subprocess.run(
                    [self.world.real, "hash-object", "-w", "--stdin"],
                    cwd=self.root,
                    env=self.world.env(),
                    input=content,
                    capture_output=True,
                    check=True,
                )
                .stdout.decode()
                .strip()
            )
            subprocess.run(
                [
                    self.world.real,
                    "update-index",
                    "--add",
                    "--cacheinfo",
                    b"100644," + blob.encode() + b"," + name,
                ],
                cwd=self.root,
                env=self.world.env(),
                capture_output=True,
                check=True,
            )

    def orphan(self, name: str) -> None:
        """Start a branch with no history, and an empty tree."""
        self.git("checkout", "-q", "--orphan", name)
        self.git("rm", "-rqf", ".", ok=False)
        self.head = None

    def same(self, path: str) -> None:
        """Write a file again with the bytes it has, and move its time."""
        target = self.root / path
        target.write_bytes(target.read_bytes())
        self.world.tick += 1
        os.utime(target, (OLD + 50_000_000 + self.world.tick, OLD + 50_000_000 + self.world.tick))
        self.touched.add(path)

    def delete(self, path: str) -> None:
        (self.root / path).unlink()
        self.touched.add(path)

    def rename(self, old: str, new: str) -> None:
        (self.root / new).parent.mkdir(parents=True, exist_ok=True)
        (self.root / old).rename(self.root / new)
        self.touched.update((old, new))

    def ignore(self, pattern: str) -> None:
        with open(self.root / ".gitignore", "a") as handle:
            handle.write(pattern + "\n")
        self.touched.add(".gitignore")

    def ignored_file(self, path: str, text: str = "ignored\n") -> None:
        self.write(path, text)
        self.touched.discard(path)
        self.ignored.add(path)

    def config(self, key: str, value: str) -> None:
        self.git("config", key, value)

    def stage(self, path: str) -> None:
        self._age([self.root / path])
        self.git("add", "-A", "--", path)
        self.touched.add(path)

    def _snapshot(self) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        for path in self._work_files():
            rel = str(path.relative_to(self.root))
            if rel in self.ignored or any(
                rel == n or rel.startswith(n + "/") for n in list(self.nested) + list(self.subs)
            ):
                continue
            out[rel] = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
        for sub_path, sub in self.subs.items():
            if (self.root / sub_path).exists():
                out[sub_path] = b"gitlink:" + (sub.head or "").encode()
        return out

    def _committed(self) -> dict[str, bytes]:
        out = self._snapshot()
        out.update({name.decode("utf-8", "replace"): content for name, content in self.raw.items()})
        return out

    def commit(self, label: str, *, parents: tuple[str, ...] | None = None) -> str:
        self._age(self._work_files())
        self.git("add", "-A")
        self._add_raw()
        self.count += 1
        when = f"2026-01-01T00:{self.count // 60:02d}:{self.count % 60:02d}Z"
        self.world.git(self.root, "commit", "-q", "--allow-empty", "-m", label, date=when)
        new = self.git("rev-parse", "HEAD")
        self.parents[new] = (
            parents if parents is not None else (() if self.head is None else (self.head,))
        )
        self.commits[label], self.files[new], self.head = new, self._committed(), new
        self.touched = set()
        self.sub_changed = set()
        return new

    def branch(self, name: str) -> None:
        self.git("branch", name)

    def checkout(self, name: str) -> None:
        self.git("checkout", "-q", name)
        self.head = self.git("rev-parse", "HEAD")
        self.touched = set()
        self.settle()

    def merge(self, other: str, label: str) -> str:
        other = self.commits.get(other, other)  # a commit's label, or any name git knows
        theirs = self.git("rev-parse", other)
        mine = self.head
        assert mine is not None
        self.git("merge", "-q", "--no-ff", "--no-commit", other, ok=False)
        return self.commit(label, parents=(mine, theirs))

    def origin_head(self, label: str) -> None:
        """What a clone records of its remote: the default branch, as last fetched."""
        self.git("update-ref", "refs/remotes/origin/main", self.commits[label])
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def untracked_cache(self) -> None:
        self.git("config", "core.untrackedCache", "true")
        self.git("update-index", "--untracked-cache")
        self.git("status", ok=False)

    def submodule(self, path: str, source: str) -> None:
        src = self.world.repos[source]
        self.git("submodule", "add", "-q", str(src.root), path)
        self.git("submodule", "update", "-q", "--init", "--recursive")
        self.subs[path] = self._adopt_sub(self, path, src)

    def _adopt_sub(self, holder: Repo, path: str, src: Repo) -> Repo:
        sub = self.world.adopt(f"{holder.name}/{path}", holder.root / path, racy=self.racy)
        for inner, inner_src in src.subs.items():
            sub.subs[inner] = self._adopt_sub(sub, inner, inner_src)
        return sub

    def inside(self, path: str, step: str, *args: Any) -> None:
        """Take one step inside a submodule, which changes it."""
        getattr(self.subs[path], step)(*args)
        self.sub_changed.add(path)

    def sub_ignore_all(self, path: str) -> None:
        self.git("config", f"submodule.{path}.ignore", "all")

    def sub_move(self, path: str) -> None:
        """Move a submodule's checked-out commit away from the one recorded."""
        sub = self.subs[path]
        sub.write("moved.txt", f"moved {self.count}\n")
        sub.commit("moved")
        self.sub_changed.add(path)

    def sub_unreadable(self, path: str) -> None:
        """Make a submodule one DWN1 cannot look into: its git folder's HEAD is not a ref."""
        gitdir = Path(self.world.git(self.root / path, "rev-parse", "--absolute-git-dir"))
        (gitdir / "HEAD").write_text("not a head\n")
        self.sub_changed.add(path)

    def worktree(self, path: str, label: str) -> None:
        self.git("worktree", "add", "-q", "--detach", path, self.commits[label])
        self.nested.add(path)

    def clone_inside(self, path: str, source: str) -> None:
        self.world.git(self.root, "clone", "-q", str(self.world.repos[source].root), path)
        self.nested.add(path)

    def plant(self) -> None:
        self.world.plant(self.root, self.name.replace("/", "-"))
        for sub in self.subs.values():
            sub.plant()

    def id(self, label: str) -> str:
        return self.commits[label]

    # --- the oracles: no git ----------------------------------------------------------------
    def lower(self, since: str | None = None) -> set[str]:
        """Every path whose bytes on disk differ from the commit compared from (deleted and new
        ones included, ignored ones not), every nested repository as one path, and every
        submodule the recipe changed."""
        commit = self.commits[since] if since is not None else self.head
        was = self.files[commit] if commit is not None else {}
        now = self._snapshot()
        out = {p for p in set(was) | set(now) if p not in self.subs and was.get(p) != now.get(p)}
        if since is not None:
            out |= (
                {p for p in self.subs if was.get(p) != self.files[self.head].get(p)}
                if self.head
                else set()
            )
        return out | self.nested | self.sub_changed

    def upper(self, since: str | None = None) -> set[str]:
        """The lower set, and every tracked file written again or staged since."""
        return self.lower(since) | {p for p in self.touched if p not in self.ignored}

    def ancestors(self, commit: str) -> set[str]:
        seen, todo = set(), [commit]
        while todo:
            at = todo.pop()
            if at not in seen:
                seen.add(at)
                todo.extend(self.parents[at])
        return seen

    def merge_bases(self, base: str, head: str) -> list[str]:
        """Brute force: the common ancestors that are no other common ancestor's ancestor."""
        common = self.ancestors(base) & self.ancestors(head)
        return sorted(
            c for c in common if not any(c != d and c in self.ancestors(d) for d in common)
        )

    def between(self, a: str, b: str) -> set[str]:
        was, now = self.files[a], self.files[b]
        return {p for p in set(was) | set(now) if was.get(p) != now.get(p)}

    def pull_paths(self, base: str, head: str) -> tuple[list[str], set[str]]:
        bases = self.merge_bases(base, head)
        paths: set[str] = set()
        for one in bases:
            paths |= self.between(one, head)
        return bases, paths


def user_config(monkeypatch: Any, folder: Path, text: str) -> Path:
    """Make `text` the user's own git config for the rest of the test, the way every git reads
    it: as `$HOME/.gitconfig`, which every version reads, and through GIT_CONFIG_GLOBAL, which git
    2.32 and later read in its place."""
    home = folder / "user-home"
    home.mkdir(parents=True, exist_ok=True)
    path = home / ".gitconfig"
    path.write_text(text)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return path


def user_config_env() -> dict[str, str]:
    """The variables that carry the user's own config the test has set, for a git run with the
    kit's own environment: none set, and the user's config is empty."""
    user = os.environ.get("GIT_CONFIG_GLOBAL", NULL)
    if user == NULL:
        return {"GIT_CONFIG_GLOBAL": NULL}
    return {"GIT_CONFIG_GLOBAL": user, "HOME": os.environ["HOME"]}


class World:
    """One temporary folder of repositories, planted programs, marks and the recorded git."""

    def __init__(self, base: Path) -> None:
        self.base = Path(os.path.realpath(base))
        self.marks_dir, self.bin, self.shim = (
            self.base / "marks",
            self.base / "planted-bin",
            self.base / "dwn1-shim",
        )
        for folder in (self.marks_dir, self.bin, self.shim, self.base / "repos"):
            folder.mkdir(parents=True, exist_ok=True)
        self.log, self.pretend = self.shim / "calls.jsonl", self.shim / "version"
        self.real = real_git()
        self.repos: dict[str, Repo] = {}
        self.tick = 0

    # --- building ---------------------------------------------------------------------------
    def env(self, date: str = "2026-01-01T00:00:00Z") -> dict[str, str]:
        return {
            "PATH": os.pathsep.join(
                p for p in os.environ.get("PATH", "").split(os.pathsep) if "dwn1-shim" not in p
            ),
            "HOME": NULL,
            "LC_ALL": "C",
            "GIT_CONFIG_GLOBAL": NULL,
            "GIT_CONFIG_SYSTEM": NULL,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "a",
            "GIT_AUTHOR_EMAIL": "a@example.invalid",
            "GIT_COMMITTER_NAME": "a",
            "GIT_COMMITTER_EMAIL": "a@example.invalid",
            "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_DATE": date,
        }

    def git(
        self, cwd: Path, *args: str, ok: bool = True, date: str = "2026-01-01T00:00:00Z"
    ) -> str:
        done = subprocess.run(
            [
                self.real,
                "-c",
                "protocol.file.allow=always",
                "-c",
                "init.defaultBranch=main",
                "-c",
                "core.hooksPath=" + NULL,
                "-c",
                "core.fsmonitor=",
                *args,
            ],
            cwd=cwd,
            env=self.env(date),
            capture_output=True,
            check=False,
        )
        assert not ok or done.returncode == 0, (
            f"a build step failed: git {' '.join(args)}: {done.stderr.decode()[:300]}"
        )
        return done.stdout.decode("utf-8", "replace").strip()

    def adopt(self, name: str, root: Path, *, racy: bool = False) -> Repo:
        repo = Repo(self, name, Path(os.path.realpath(root)), racy)
        repo.head = self.git(root, "rev-parse", "--verify", "--quiet", "HEAD", ok=False) or None
        self.repos[name] = repo
        return repo

    def new(
        self, name: str, *, racy: bool = False, at: Path | None = None, init: bool = True
    ) -> Repo:
        root = at if at is not None else self.base / "repos" / name
        root.mkdir(parents=True, exist_ok=True)
        if init:
            self.git(root, "init", "-q")
            # init.defaultBranch is read from git 2.28 on; naming HEAD works on every git
            self.git(root, "symbolic-ref", "HEAD", "refs/heads/main")
        repo = Repo(self, name, Path(os.path.realpath(root)), racy)
        self.repos[name] = repo
        return repo

    def build(
        self, name: str, steps: Iterable[list[Any]], *, racy: bool = False, at: Path | None = None
    ) -> Repo:
        repo = self.new(name, racy=racy, at=at)
        for step in steps:
            getattr(repo, step[0])(*step[1:])
        return repo

    def recipe(self, file: str, *, racy: bool = False) -> dict[str, Repo]:
        """Build every repository of `fixtures/downstream/repos/<file>.json`, in the file's order.
        A repository marked `planted` gets every planted program once its steps are done."""
        spec = json.loads((FIX / "repos" / f"{file}.json").read_text())
        built = {}
        for name, entry in spec["repos"].items():
            built[name] = self.build(name, entry["steps"], racy=racy)
        for name, entry in spec["repos"].items():
            if entry.get("planted"):
                built[name].plant()
        self.clear_marks()
        return built

    def clone(self, name: str, source: Repo, *args: str) -> Repo:
        """A clone made over the file transport, so `--filter` and `--depth` are honoured."""
        self.git(source.root, "config", "uploadpack.allowFilter", "true")
        self.git(source.root, "config", "uploadpack.allowAnySHA1InWant", "true")
        root = self.base / "repos" / name
        self.git(self.base, "clone", "-q", *args, f"file://{source.root}", str(root))
        repo = self.adopt(name, root)
        repo.commits, repo.files, repo.parents = dict(source.commits), source.files, source.parents
        repo.settle()
        return repo

    def partial(self, name: str, source: Repo, keep: str = "blob:none") -> Repo:
        """A partial clone whose promisor remote is an ssh address, with an ssh command that
        leaves a mark: a lazy fetch would start it before any connection."""
        repo = self.clone(name, source, f"--filter={keep}")
        self.git(repo.root, "remote", "set-url", "origin", "ssh://git@localhost.invalid/none.git")
        self.git(repo.root, "config", "core.sshCommand", self.marker(f"{name}-ssh"))
        return repo

    def ssh_remote(self, repo: Repo) -> None:
        """Give a repository a remote that only an ssh command could reach, and an ssh command
        that leaves a mark: any fetch starts it before any connection is made."""
        self.git(repo.root, "config", "remote.origin.url", "ssh://git@localhost.invalid/none.git")
        self.git(repo.root, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        self.git(repo.root, "config", "core.sshCommand", self.marker(f"{repo.name}-ssh"))

    def mark_partial(self, repo: Repo) -> None:
        """Mark a full clone as partial in its config, with nothing missing."""
        self.git(repo.root, "config", "remote.origin.url", "ssh://git@localhost.invalid/none.git")
        self.git(repo.root, "config", "remote.origin.promisor", "true")
        self.git(repo.root, "config", "remote.origin.partialclonefilter", "blob:none")
        self.git(repo.root, "config", "core.sshCommand", self.marker(f"{repo.name}-ssh"))

    # --- planted programs and their marks ---------------------------------------------------
    def marker(self, name: str, passes: bool = False) -> str:
        program = self.bin / name
        program.write_text(
            f'#!/bin/sh\necho "{name}" >> "{self.marks_dir}/{name}"\n'
            + ("cat\n" if passes else "exit 0\n")
        )
        program.chmod(0o755)
        return str(program)

    def process_filter(self, name: str) -> str:
        """A long-running filter process (`filter.<driver>.process`) that works and leaves a mark
        when it is started. `plant` does not use it."""
        program = self.bin / name
        program.write_text(PROCESS.format(python=sys.executable, mark=str(self.marks_dir / name)))
        program.chmod(0o755)
        return str(program)

    def plant(self, root: Path, tag: str) -> None:
        """Every program a repo's own config can name: a clean and a smudge filter, a
        text-conversion driver, a filesystem monitor, an ssh command, an external diff, a pager,
        an editor, a credential helper, and every hook."""
        g = lambda *a: self.git(root, *a)  # noqa: E731
        gitdir = Path(g("rev-parse", "--absolute-git-dir"))
        g("config", "filter.spy.clean", self.marker(f"{tag}-clean", True))
        g("config", "filter.spy.smudge", self.marker(f"{tag}-smudge", True))
        g("config", "filter.spy.required", "true")
        g("config", "diff.spy.textconv", self.marker(f"{tag}-textconv", True))
        g("config", "core.fsmonitor", self.marker(f"{tag}-fsmonitor"))
        g("config", "core.sshCommand", self.marker(f"{tag}-ssh"))
        g("config", "diff.external", self.marker(f"{tag}-extdiff"))
        g("config", "core.pager", self.marker(f"{tag}-pager", True))
        g("config", "core.editor", self.marker(f"{tag}-editor"))
        g("config", "credential.helper", self.marker(f"{tag}-credential"))
        (gitdir / "hooks").mkdir(exist_ok=True)
        for hook in HOOKS:
            target = gitdir / "hooks" / hook
            target.write_text(
                f'#!/bin/sh\necho "{hook}" >> "{self.marks_dir}/{tag}-hook-{hook}"\nexit 0\n'
            )
            target.chmod(0o755)

    def marks(self) -> list[str]:
        return sorted(p.name for p in self.marks_dir.iterdir())

    def drivers(self, cwd: Path | str) -> list[str]:
        """The filter drivers a folder's git config names, asked of the real git with row G5a's
        own arguments: sorted, each once. The user's own config is the one the test has set."""
        env = {**self.env(), **user_config_env()}
        done = subprocess.run(
            [self.real, *OPENING, *G5A], cwd=cwd, env=env, capture_output=True, check=False
        )
        assert done.returncode in (0, 1), (
            f"the listing of filter drivers failed: {done.stderr.decode()[:300]}"
        )
        return driver_names(
            name for name in done.stdout.decode("utf-8", "replace").split("\0") if name
        )

    def clear_marks(self) -> None:
        for mark in self.marks_dir.iterdir():
            mark.unlink()

    # --- the recorded git -------------------------------------------------------------------
    def record(self, monkeypatch: Any) -> None:
        """Put the stand-in `git` first on the path, and keep this machine's own git settings
        and any inherited `GIT_*` variable out of the test."""
        program = self.shim / "git"
        program.write_text(
            SHIM.format(
                python=sys.executable, log=str(self.log), pretend=str(self.pretend), real=self.real
            )
        )
        program.chmod(0o755)
        monkeypatch.setenv("PATH", str(self.shim) + os.pathsep + os.environ.get("PATH", ""))
        for name, value in (
            ("GIT_CONFIG_GLOBAL", NULL),
            ("GIT_CONFIG_SYSTEM", NULL),
            ("GIT_CONFIG_NOSYSTEM", "1"),
        ):
            monkeypatch.setenv(name, value)
        for name in [*ELSEWHERE, "GIT_CEILING_DIRECTORIES", *SET]:
            monkeypatch.delenv(name, raising=False)

    def pretend_version(self, text: str | None) -> None:
        """Make the stand-in report another version, and pass everything else through."""
        if text is None:
            self.pretend.unlink(missing_ok=True)
        else:
            self.pretend.write_text(text + "\n")

    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def clear_calls(self) -> None:
        self.log.unlink(missing_ok=True)


# --- the git-environment rule and the table of commands, as the tests hold them ----------------

FULL = r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
ANY = r"[^\x00]+"
#: The table of commands: each command as one pattern per argument, after the opening.
#: G5b's row here is what follows its filter settings; `which_row` holds the settings.
TABLE: dict[str, list[str]] = {
    "G1": ["version"],
    "G2": ["rev-parse", "--show-toplevel"],
    "G3": ["config", "--name-only", "-z", "--get-regexp", re.escape(PARTIAL_PATTERN)],
    "G4": ["rev-parse", "--verify", "--quiet", r"[^-\x00\n\r][^\x00\n\r]*\^\{commit\}"],
    "G5a": ["config", "--name-only", "-z", "--get-regexp", re.escape(FILTER_PATTERN)],
    "G5": [
        "diff-index",
        "--cached",
        "--name-only",
        "-z",
        "--no-renames",
        "--ignore-submodules=dirty",
        FULL,
        "--",
    ],
    "G5b": ["ls-files", "--modified", "--deleted", "-z"],
    "G6": ["ls-files", "--cached", "-z"],
    "G7": ["ls-files", "--others", "--exclude-standard", "-z"],
    "G8": ["ls-files", "--stage", "-z"],
    "G9": ["merge-base", "--all", FULL, FULL],
    "G10": [
        "diff-tree",
        "-r",
        "--name-only",
        "-z",
        "--no-renames",
        "--ignore-submodules=none",
        FULL,
        FULL,
        "--",
    ],
    "G11": ["ls-tree", "-z", "--full-tree", FULL, "--", ANY],
    "G12": ["cat-file", "blob", FULL],
}
OPENING = ["-c", "core.fsmonitor=", "-c", f"core.hooksPath={NULL}"]
#: Row G5a's arguments as they are given, after the opening.
G5A = ["config", "--name-only", "-z", "--get-regexp", FILTER_PATTERN]


def matches(args: list[str], row: list[str]) -> bool:
    return len(args) == len(row) and all(
        re.fullmatch(pattern, arg, re.S) for pattern, arg in zip(row, args)
    )


def driver_names(printed: Iterable[str]) -> list[str]:
    """The drivers named by what G5a prints. Each name printed is `filter.<name>.<key>`, and
    `<name>` is everything between the first dot and the last. Sorted, each once."""
    return sorted({name[len("filter.") : name.rindex(".")] for name in printed})


def switched_off(names: Iterable[str]) -> list[str]:
    """The settings G5b is given for these drivers: for each name once, the names sorted, its
    `clean` emptied, its `process` emptied and its `required` made false, in that order."""
    out: list[str] = []
    for name in sorted(set(names)):
        out += [
            "-c",
            f"filter.{name}.clean=",
            "-c",
            f"filter.{name}.process=",
            "-c",
            f"filter.{name}.required=false",
        ]
    return out


def settings_given(rest: list[str]) -> tuple[list[str], list[str]] | None:
    """A call's arguments after the opening, as the drivers its filter settings name and what
    follows them. `None` when the settings are not whole threes in the order `switched_off`
    gives, or name a driver twice or out of order, or name one whose name holds `=` (git cuts
    `-c` at the first `=`, so such a setting reaches no driver)."""
    names: list[str] = []
    at = 0
    while rest[at : at + 1] == ["-c"]:
        three = rest[at : at + 6]
        found = re.fullmatch(r"filter\.(.*)\.clean=", three[1], re.S) if len(three) == 6 else None
        if found is None or "=" in found.group(1) or three != switched_off([found.group(1)]):
            return None
        names.append(found.group(1))
        at += 6
    if names != sorted(set(names)):
        return None
    return names, rest[at:]


def which_row(call: Mapping[str, Any]) -> str | None:
    """The row of the table a recorded call is, "G5a" and "G5b" among them, or `None` for a
    call the table does not hold. G5b is `ls-files` as its row writes it, after filter settings
    that are whole and in order (for no driver at all, none). No other row carries a setting, G5
    among them. Whether the settings name the folder's own drivers is `filters_broken`'s to say."""
    args = call["args"]
    if args[:4] != OPENING:
        return None
    rest = args[4:]
    given = settings_given(rest)
    if given is None:
        return None
    names, tail = given
    if matches(tail, TABLE["G5b"]):
        return "G5b"
    if names:
        return None
    for name, row in TABLE.items():
        if name != "G5b" and matches(rest, row):
            return name
    return None


def which_command(call: Mapping[str, Any]) -> str | None:
    """The command of the table's twelve a recorded call is, or `None` for a call the table does
    not hold. The read of tracked changes is three calls, G5a, then G5, then G5b, and this
    answers "G5" for each, so a test that counts commands names twelve. `which_row` tells the
    three apart."""
    row = which_row(call)
    return "G5" if row in ("G5a", "G5b") else row


def filters_broken(world: World, calls: Iterable[Mapping[str, Any]]) -> list[str]:
    """Everything about one ask's recorded calls that breaks the filter rule: a `diff-index`
    that is not row G5, which carries no setting; a G5 with no G5a run before it in the same
    folder; an `ls-files --modified` that is not row G5b; a G5b with no G5 run before it in the
    same folder; a G5b whose settings are not exactly the folder's own drivers; a G5 or a G5b
    run at all where a driver's name holds `=`; and a filter setting given to any other
    command."""
    out: list[str] = []
    listed: set[str] = set()  # G5a has run here, and G5 not yet
    read: set[str] = set()  # G5 has run here, and G5b not yet
    for call in calls:
        cwd, rest, row = os.path.realpath(call["cwd"]), call["args"][4:], which_row(call)
        if row == "G5a":
            listed.add(cwd)
        elif "diff-index" in rest:
            want = world.drivers(cwd)
            if row != "G5":
                out.append(f"a read of tracked changes that is not row G5: {rest}")
            elif cwd not in listed:
                out.append(f"G5 with no G5a before it in {cwd}")
            elif any("=" in name for name in want):
                out.append(f"G5 was run where a driver's name holds an equals sign: {want}")
            else:
                read.add(cwd)
            listed.discard(cwd)
        elif "--modified" in rest:
            want = world.drivers(cwd)
            given = settings_given(rest)
            if row != "G5b" or given is None:
                out.append(f"a read of tracked changes that is not row G5b: {rest}")
            elif cwd not in read:
                out.append(f"G5b with no G5 before it in {cwd}")
            elif any("=" in name for name in want):
                out.append(f"G5b was run where a driver's name holds an equals sign: {want}")
            elif given[0] != want:
                out.append(f"G5b switched off {given[0]} where the folder's drivers are {want}")
            read.discard(cwd)
        elif [a for a in rest if a.startswith("filter.")]:
            out.append(f"a filter setting on another command: {rest}")
    return out


def rule_broken(call: Mapping[str, Any], roots: Iterable[Path]) -> list[str]:
    """Everything about one recorded call that breaks the git-environment rule (not the table)."""
    out = []
    env, cwd = call["env"], os.path.realpath(call["cwd"])
    for name, value in SET.items():
        if env.get(name) != value:
            out.append(f"{name} is not {value}")
    out.extend(f"{name} is set" for name in ELSEWHERE if name in env)
    if env.get("GIT_CEILING_DIRECTORIES", "").split(os.pathsep)[0] != os.path.dirname(cwd):
        out.append("the ceiling is not the working folder's parent, in front")
    if call["stdin"] != 0:
        out.append("something was on standard input")
    allowed = {os.path.realpath(r) for r in roots}
    if cwd not in allowed and not any(
        cwd.startswith(r + os.sep) and os.path.lexists(os.path.join(cwd, ".git")) for r in allowed
    ):
        out.append("the working folder is not a repo's root or a submodule's")
    if call["args"][:4] != OPENING:
        out.append("the call does not begin with the two guards")
    return out


def spawns(monkeypatch: Any) -> list[dict[str, Any]]:
    """Write down every program this process starts, and make every other way to start one
    raise. Returns the list that fills as programs start."""
    seen: list[dict[str, Any]] = []
    real_init = subprocess.Popen.__init__

    def init(self: Any, args: Any, *a: Any, **k: Any) -> None:
        seen.append(
            {
                "args": args if isinstance(args, str) else [os.fspath(x) for x in args],
                "shell": bool(k.get("shell", False)),
                "cwd": k.get("cwd"),
                "stdin": k.get("stdin"),
            }
        )
        real_init(self, args, *a, **k)

    monkeypatch.setattr(subprocess.Popen, "__init__", init)

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a program was started some other way than through subprocess")

    for name in (
        "system",
        "popen",
        "execv",
        "execve",
        "execvp",
        "execvpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "posix_spawn",
        "posix_spawnp",
        "startfile",
        "fork",
        "forkpty",
    ):
        if hasattr(os, name) and name not in ("fork", "execve", "execv", "posix_spawn"):
            monkeypatch.setattr(os, name, refuse)
    return seen
