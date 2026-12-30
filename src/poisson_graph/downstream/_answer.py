"""`downstream`: one ask turned into the system map's inputs, its walk, and the answer.

This package adds no rule to the walk. It turns four kinds of question into the system map's
inputs, calls the walk and wraps the result. The order of its work is the order of its refusals:

1. the arguments alone, before any file or folder is read or any program started;
2. the folders named: the roots resolved in full, the home checkout found, and the refusals that
   need them, before the setup file's contents are read, the run layer is read or git is run;
3. the setup file (or the map file), then the run layer, then git.

It answers a question and writes nothing anywhere.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import poisson_graph.map as sysmap
from poisson_graph import KINDS
from poisson_graph._map_file import UnreadSetup, parse_setup, toml_of
from poisson_graph.map import InvalidMap, PathTouch, SystemMap

from ._envelope import tally
from ._git import Git, NoAnswer
from ._layer import read_file
from ._objects import (
    LAYER_OBSERVES,
    Answer,
    Asked,
    AskFiles,
    AskNode,
    AskPullRequest,
    AskWorkingTree,
    LayerError,
    LayerUse,
    RepoError,
    RunLayer,
    SetupError,
)
from ._text import (
    need_absolute,
    need_commit_name,
    need_pair_path,
    need_repo_name,
    need_utc,
    whole_characters,
)

_DEFAULT_BASE = "refs/remotes/origin/HEAD"


# --- 1. the arguments alone ---------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class _Given:
    """The arguments, checked, with every path as text. Nothing has been read."""

    setup: str | None
    map_file: str | None
    layer: str | None
    repos: dict[str, str]
    files: tuple[str, ...]
    pairs: tuple[tuple[str, str], ...]


def _check_ask(
    ask: object, *, with_map: bool
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    if isinstance(ask, AskNode):
        if not isinstance(ask.name, str):
            raise TypeError("the node's name is not a text")
        if ask.change_kind is not None and (
            not isinstance(ask.change_kind, str) or ask.change_kind not in KINDS
        ):
            raise ValueError("the change kind is not one of the change record's kinds")
        return (), ()
    if isinstance(ask, AskFiles):
        for held, what in ((ask.paths, "paths"), (ask.repo_paths, "repo_paths")):
            if not isinstance(held, (tuple, list)):
                raise TypeError(f"the files ask's {what} is not a tuple")
        if not ask.paths and not ask.repo_paths:
            raise ValueError("a files ask holds at least one file or one pair")
        files = tuple(need_absolute(path, "a file of the files ask") for path in ask.paths)
        pairs = []
        for pair in ask.repo_paths:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise TypeError("a pair is not a repo's name and a path")
            pairs.append(
                (need_repo_name(pair[0], "a pair's repo"), need_pair_path(pair[1], "a pair's path"))
            )
        return files, tuple(pairs)
    if isinstance(ask, AskWorkingTree):
        if ask.since is not None:
            need_commit_name(ask.since, "since")
            if with_map:
                raise ValueError("since is not given with a map file: there is no home checkout")
        return (), ()
    if isinstance(ask, AskPullRequest):
        if ask.repo is not None:
            need_repo_name(ask.repo, "the pull request's repo")
        if ask.base is not None:
            need_commit_name(ask.base, "base")
        if ask.head is not None:
            need_commit_name(ask.head, "head")
        if with_map:
            raise ValueError("a pull request ask is not given with a map file")
        return (), ()
    raise TypeError("ask is not one of the four asks")


def _check_arguments(
    *,
    setup: object,
    map_file: object,
    ask: object,
    environment: object,
    repos: object,
    home: object,
    layer: object,
    core_changed_at: object,
    min_runs: object,
    as_of: object,
) -> _Given:
    if (setup is None) == (map_file is None):
        raise ValueError("exactly one of setup and map_file is given")
    if not isinstance(repos, Mapping):
        raise TypeError("repos is not a mapping of a repo's name to its root")
    if isinstance(min_runs, bool) or not isinstance(min_runs, int):
        raise TypeError("min_runs is not a whole number")
    if min_runs < 1:
        raise ValueError("min_runs is below 1")
    if core_changed_at is not None:
        need_utc(core_changed_at, "core_changed_at")
    setup_path = map_path = layer_path = None
    if map_file is not None:
        for value, name in (
            (environment, "environment"),
            (as_of, "as_of"),
            (layer, "layer"),
            (home, "home"),
        ):
            if value is not None:
                raise ValueError(f"{name} is not given with a map file")
        map_path = need_absolute(map_file, "map_file")
    else:
        setup_path = need_absolute(setup, "setup")
        if environment is None or as_of is None:
            raise ValueError("environment and as_of are given with a setup file")
        if not isinstance(environment, str):
            raise TypeError("environment is not a text")
        need_utc(as_of, "as_of")
        if layer is not None:
            layer_path = need_absolute(layer, "layer")
        if home is not None:
            need_repo_name(home, "home")
    roots = {
        need_repo_name(name, "a key of repos"): need_absolute(root, "a root in repos")
        for name, root in repos.items()
    }
    files, pairs = _check_ask(ask, with_map=map_file is not None)
    return _Given(
        setup=setup_path, map_file=map_path, layer=layer_path, repos=roots, files=files, pairs=pairs
    )


# --- 2. the folders named -----------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class _Place:
    """Where things are on this machine: every root resolved in full, the home checkout's root
    and the setup file's path under it. With a map file there is no home checkout."""

    roots: dict[str, str]
    home_root: str | None
    setup_file: str | None
    setup_under_home: str | None
    home: str | None
    home_from: str | None


def _under(root: str, path: str) -> str | None:
    """A path's place under a root, with `/` between parts, or `None` when it is not below it."""
    if not path.startswith(root.rstrip(os.sep) + os.sep):
        return None
    rest = path[len(root.rstrip(os.sep)) + 1 :]
    return rest.replace(os.sep, "/") if rest else None


def _resolved(path: str) -> str:
    """A file's path with its folder resolved through links and its last part left as it is, so
    a file that is itself a link is a path in its repo."""
    normal = os.path.normpath(path)
    folder, last = os.path.split(normal)
    return os.path.join(os.path.realpath(folder), last) if last else os.path.realpath(folder)


def _nest_check(roots: Mapping[str, str]) -> None:
    """Two repos mapped to one root, or one root inside another, are refused. The words name
    the repos and no path."""
    names = sorted(roots)
    for index, one in enumerate(names):
        for other in names[index + 1 :]:
            a, b = roots[one], roots[other]
            if a == b:
                raise ValueError(f"the repos {one} and {other} are mapped to one root")
            if _under(a, b) is not None:
                raise ValueError(f"the root of the repo {other} is inside the root of {one}")
            if _under(b, a) is not None:
                raise ValueError(f"the root of the repo {one} is inside the root of {other}")


def _find_place(given: _Given, home: str | None) -> _Place:
    roots = {name: os.path.realpath(root) for name, root in given.repos.items()}
    if given.setup is None:
        _nest_check(roots)
        return _Place(
            roots=roots,
            home_root=None,
            setup_file=None,
            setup_under_home=None,
            home=None,
            home_from=None,
        )
    setup_file = _resolved(given.setup)
    folder = os.path.dirname(setup_file)
    home_root, at = folder, folder
    while True:
        if os.path.lexists(os.path.join(at, ".git")):
            home_root = at
            break
        above = os.path.dirname(at)
        if above == at:
            break
        at = above
    named = sorted(name for name, root in roots.items() if root == home_root)
    if len(named) > 1:
        raise ValueError(f"the repos {named[0]} and {named[1]} are mapped to one root")
    name, name_from = None, None
    if named:
        name, name_from = named[0], "repos"
        if home is not None and home != name:
            raise ValueError(f"repos and home give the home checkout two names, {name} and {home}")
    elif home is not None:
        if home in roots:
            raise ValueError(
                f"home names {home}, and repos maps {home} to a root that is not the home checkout"
            )
        name, name_from = home, "home"
    known = dict(roots)
    if name is not None:
        known[name] = home_root
    _nest_check(known)
    return _Place(
        roots=roots,
        home_root=home_root,
        setup_file=setup_file,
        setup_under_home=_under(home_root, setup_file),
        home=name,
        home_from=name_from,
    )


# --- 3. the setup file --------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class _Declaration:
    """The three things read from a setup file, and nothing else of it."""

    system: str
    depends: Mapping[str, Any]
    scenarios: tuple[Any, ...]

    def tables(self) -> list[Mapping[str, Any]]:
        return [table for table in self.depends.values() if isinstance(table, Mapping)]

    def repos(self) -> set[str]:
        """Every repo the declaration names."""
        return {table["repo"] for table in self.tables() if isinstance(table.get("repo"), str)}

    def every_repo_is_text(self) -> bool:
        return all(isinstance(table.get("repo", ""), str) for table in self.tables())

    def agent_repo(self) -> str | None:
        """The repo the home checkout is taken to be when nothing names it: the agent table's
        repo, when the declaration has an agent table with a repo and every repo in every table
        is that same name."""
        agents: set[str] = {
            table["repo"]
            for table in self.tables()
            if table.get("kind") == "agent" and isinstance(table.get("repo"), str)
        }
        if len(agents) == 1 and self.every_repo_is_text() and self.repos() == agents:
            return next(iter(agents))
        return None


def _parse_setup(data: bytes) -> _Declaration:
    """The map's one parse of a setup file; its two refusals of the file itself are this
    package's `SetupError`s, and a `[depends]` or `[[scenarios]]` of the wrong shape is the map's
    `InvalidMap`."""
    try:
        parsed = parse_setup(data)
    except UnreadSetup as error:
        raise SetupError(error.reason, str(error)) from None
    return _Declaration(system=parsed.system, depends=parsed.depends, scenarios=parsed.scenarios)


def _read_setup(path: str) -> _Declaration:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        raise SetupError("not_found", "there is no setup file at the path given") from None
    return _parse_setup(data)


def _depends_or_none(data: bytes | None) -> Mapping[str, Any] | None:
    """The `[depends]` tables of a setup file's bytes at a commit; none when the commit does not
    hold the file. `None` when they cannot be read, which no declaration equals."""
    if data is None:
        return {}
    parsed = toml_of(data)
    if parsed is None:
        return None
    depends = parsed.get("depends", {})
    return depends if isinstance(depends, dict) else None


def _build_map(
    declaration: _Declaration, *, environment: str, as_of: datetime, home: str | None
) -> SystemMap:
    granted = declaration.repos() | ({home} if home is not None else set())
    return sysmap.from_setup(
        system=declaration.system,
        environment=environment,
        depends=declaration.depends,
        scenarios=list(declaration.scenarios),
        granted=sorted(granted),
        as_of=as_of,
    )


def _with_layer(m: SystemMap, layer: RunLayer) -> SystemMap:
    """One `run_reach` per run counted, and `layer` over all of them, observing tools only."""
    reaches = []
    for run in layer.runs:
        reach = sysmap.run_reach(m, scenario=run.scenario, at=run.at, tools=run.tools)
        reaches.extend([reach] * run.count)
    return sysmap.layer(m, runs=reaches, observes=LAYER_OBSERVES)


def _checked_layer(layer: RunLayer, *, system: str, environment: str) -> None:
    if layer.system != system:
        raise LayerError("other_system", "the run layer is another system's")
    if layer.environment != environment:
        raise LayerError("other_environment", "the run layer is another environment's")


def _stale_time(
    file_time: datetime | None, given: datetime | None
) -> tuple[datetime | None, str | None]:
    """The time the walk uses, and where it came from: the later of the run layer's time and
    the time given, and the run layer's when they are equal."""
    if given is None:
        return (None, None) if file_time is None else (file_time, "file")
    if file_time is None or given > file_time:
        return given, "given"
    return file_time, "file"


# --- 4. git -------------------------------------------------------------------------------------


def _git_failed(repo: str) -> RepoError:
    return RepoError("git_failed", f"git gave no answer in the repo {repo}")


def _needs_fetch(repo: str) -> RepoError:
    return RepoError(
        "partial_clone",
        f"the repo {repo} is a partial clone and cannot be read without a fetch: "
        "use a full clone, or git 2.44 or later",
    )


class _Reader:
    """One repo read with git, after G2 has shown it is a git checkout: G3 and the
    partial-clone rule first, then what the ask needs."""

    def __init__(self, git: Git, repo: str, root: str) -> None:
        self.git, self.repo, self.root = git, repo, root
        try:
            self.partial = git.is_partial(root)
        except NoAnswer:
            raise _git_failed(repo) from None
        if self.partial and not git.no_lazy_fetch:
            raise _needs_fetch(repo)

    def _lacks(self) -> RepoError:
        """G5, G10, G11 or G12 failed: in a partial clone the clone lacks an object the answer
        needs, and nothing is fetched."""
        return _needs_fetch(self.repo) if self.partial else _git_failed(self.repo)

    def resolve(self, name: str) -> str | None:
        try:
            return self.git.resolve(self.root, name)
        except NoAnswer:
            raise _git_failed(self.repo) from None

    def working_tree(self, commit: str | None) -> set[str]:
        try:
            return self.git.working_tree(self.root, commit)
        except NoAnswer:
            raise self._lacks() from None

    def merge_bases(self, base: str, head: str) -> list[str]:
        try:
            return self.git.merge_bases(self.root, base, head)
        except NoAnswer:
            raise _git_failed(self.repo) from None

    def between(self, older: str, newer: str) -> set[str]:
        try:
            return self.git.between(self.root, older, newer)
        except NoAnswer:
            raise self._lacks() from None

    def file_at(self, commit: str, path: str) -> bytes | None:
        try:
            return self.git.file_at(self.root, commit, path)
        except NoAnswer:
            raise self._lacks() from None


# --- the answer ---------------------------------------------------------------------------------


@dataclass(kw_only=True)
class _Found:
    """What one ask found, before the walk."""

    touches: dict[str, set[str]]
    declaration_changed: bool = False
    files: dict[str, int] | None = None
    unplaced: tuple[int, ...] = ()
    pair_repos: tuple[str, ...] = ()
    looked: dict[str, str | None] = field(default_factory=dict)
    not_looked: dict[str, str] = field(default_factory=dict)
    since: str | None = None
    base: str | None = None
    head: str | None = None
    merge_bases: tuple[str, ...] | None = None
    base_from: str | None = None
    declaration_from: str = "file"


def _place_files(given: _Given, place: _Place, known: Mapping[str, str]) -> _Found:
    """Each file on disk to a repo's name and a path under its root; each pair as given."""
    touches: dict[str, set[str]] = {}
    unplaced = []
    for position, path in enumerate(given.files):
        full = _resolved(path)
        for repo, root in known.items():
            under = _under(root, full)
            if under is not None:
                touches.setdefault(repo, set()).add(under)
                break
        else:
            unplaced.append(position)
    for repo, path in given.pairs:
        touches.setdefault(repo, set()).add(path)
    total = len(given.files) + len(given.pairs)
    return _Found(
        touches=touches,
        declaration_changed=(
            place.home is not None
            and place.setup_under_home is not None
            and place.setup_under_home in touches.get(place.home, set())
        ),
        files={"given": total, "placed": total - len(unplaced), "unplaced": len(unplaced)},
        unplaced=tuple(unplaced),
        pair_repos=tuple(sorted({repo for repo, _ in given.pairs})),
    )


def _read_working_tree(
    ask: AskWorkingTree, place: _Place, declaration: _Declaration | None
) -> _Found:
    """Every known repo whose root is a git checkout, the home checkout first. The home
    checkout must be readable; any other known repo that is not a git checkout is listed and
    nothing is raised for it."""
    targets: list[tuple[str, str, bool]] = []
    if place.home_root is not None:
        if place.home is None:
            raise RepoError(
                "repo_unknown",
                "which repo the home checkout is is not known: give its name, or map it in repos",
            )
        if not _has_git_entry(place.home_root):
            raise _not_a_checkout(place.home)
        targets.append((place.home, place.home_root, True))
    elif not place.roots:
        raise RepoError(
            "repo_unknown", "no repo's root is known, so there is no working tree to read"
        )
    targets += [
        (name, place.roots[name], False) for name in sorted(place.roots) if name != place.home
    ]
    found = _Found(touches={})
    git = Git()
    started = False
    for repo, root, is_home in targets:
        if not _has_git_entry(root):
            found.not_looked[repo] = "not_a_checkout"
            continue
        if not started:
            git.start(root)
            started = True
        if not git.is_checkout(root):
            if is_home:
                raise _not_a_checkout(repo)
            found.not_looked[repo] = "not_a_checkout"
            continue
        reader = _Reader(git, repo, root)
        commit = reader.resolve("HEAD")
        if is_home and ask.since is not None:
            commit = reader.resolve(ask.since)
            if commit is None:
                raise RepoError("rev_unknown", f"since names no commit of the repo {repo}")
            found.since = commit
        paths = reader.working_tree(commit)
        if paths:
            found.touches[repo] = paths
        found.looked[repo] = commit
        if is_home and declaration is not None and place.setup_under_home is not None:
            before: Mapping[str, Any] | None = {}
            if commit is not None:
                before = _depends_or_none(reader.file_at(commit, place.setup_under_home))
            found.declaration_changed = before is None or before != declaration.depends
    return found


def _has_git_entry(root: str) -> bool:
    return os.path.isdir(root) and os.path.lexists(os.path.join(root, ".git"))


def _not_a_checkout(repo: str) -> RepoError:
    return RepoError("not_a_checkout", f"the root of the repo {repo} is not a git checkout")


def _read_pull_request(
    ask: AskPullRequest, place: _Place, known: Mapping[str, str]
) -> tuple[_Found, _Declaration | None]:
    """One repo's commits from a base to a head, from the local clone as it is. Gives
    what was found and, for a pull request in the home checkout, the declaration at head."""
    repo = ask.repo if ask.repo is not None else place.home
    if repo is None or repo not in known:
        raise RepoError(
            "repo_unknown",
            "which repo the pull request is in is not known: give the home checkout's name, "
            "or map the repo in repos",
        )
    root = known[repo]
    if not _has_git_entry(root):
        raise _not_a_checkout(repo)
    git = Git()
    git.start(root)
    if not git.is_checkout(root):
        raise _not_a_checkout(repo)
    reader = _Reader(git, repo, root)
    if ask.base is not None:
        base, base_from = reader.resolve(ask.base), "given"
        if base is None:
            raise RepoError("rev_unknown", f"base names no commit of the repo {repo}")
    else:
        base, base_from = reader.resolve(_DEFAULT_BASE), "default"
        if base is None:
            raise RepoError(
                "base_unknown",
                f"no base was named, and the clone of the repo {repo} records no default "
                "branch of its remote",
            )
    head = reader.resolve("HEAD" if ask.head is None else ask.head)
    if head is None:
        raise RepoError("rev_unknown", f"head names no commit of the repo {repo}")
    bases = reader.merge_bases(base, head)
    if not bases:
        raise RepoError(
            "no_merge_base",
            f"base and head have no merge base in the clone of the repo {repo}",
        )
    paths: set[str] = set()
    for one in bases:
        paths |= reader.between(one, head)
    found = _Found(
        touches={repo: paths} if paths else {},
        looked={repo: None},
        base=base,
        head=head,
        merge_bases=tuple(bases),
        base_from=base_from,
    )
    if repo != place.home or place.setup_under_home is None:
        return found, None
    at_head = reader.file_at(head, place.setup_under_home)
    if at_head is None:
        raise SetupError("not_at_head", "the pull request's head does not hold the setup file")
    declaration = _parse_setup(at_head)
    for one in bases:
        before = _depends_or_none(reader.file_at(one, place.setup_under_home))
        if before is None or before != declaration.depends:
            found.declaration_changed = True
    found.declaration_from = "head"
    return found, declaration


def _layer_use_in_map(m: SystemMap) -> dict[str, Any]:
    sinces = [row.since for row in m.rows if row.since is not None]
    lasts = [row.last_at for row in m.rows if row.last_at is not None]
    return {
        "state": "in_map",
        "id": None,
        "runs": sum(row.runs for row in m.rows),
        "scenarios": len(m.rows),
        "since": min(sinces) if sinces else None,
        "last_at": max(lasts) if lasts else None,
    }


def _layer_use_read(layer: RunLayer | None) -> dict[str, Any]:
    if layer is None:
        return {
            "state": "none",
            "id": None,
            "runs": 0,
            "scenarios": 0,
            "since": None,
            "last_at": None,
        }
    times = [run.at for run in layer.runs]
    return {
        "state": "read",
        "id": layer.id,
        "runs": sum(run.count for run in layer.runs),
        "scenarios": len({run.scenario for run in layer.runs}),
        "since": min(times) if times else None,
        "last_at": max(times) if times else None,
    }


def _declared(declaration: _Declaration, m: SystemMap) -> dict[str, tuple[str, ...]]:
    """For each node made from a `[depends]` table, that table's own `cited`, sorted. A
    table's node is its kind, a colon and the table's name, except the agent's table: its node
    is the map's agent, named after the system (`agent:` and the map's `system`, a hash when
    the system's name is not an identifier), whatever the table is called."""
    ids = {node.id for node in m.nodes}
    out: dict[str, tuple[str, ...]] = {}
    for name, table in declaration.depends.items():
        if not isinstance(table, Mapping) or not isinstance(table.get("kind"), str):
            continue
        node = f"agent:{m.system}" if table["kind"] == "agent" else f"{table['kind']}:{name}"
        if node in ids:
            cited = table.get("cited", [])
            out[node] = tuple(sorted(cited)) if isinstance(cited, list) else ()
    return {node: out[node] for node in sorted(out)}


def downstream(
    *,
    setup: str | os.PathLike[str] | None,
    map_file: str | os.PathLike[str] | None,
    ask: AskNode | AskFiles | AskWorkingTree | AskPullRequest,
    environment: str | None,
    repos: Mapping[str, str | os.PathLike[str]],
    home: str | None,
    layer: str | os.PathLike[str] | None,
    core_changed_at: datetime | None,
    min_runs: int,
    as_of: datetime | None,
) -> Answer:
    """What one change can reach, from what is already on this machine.

    Exactly one of `setup` and `map_file` is given, and every path is absolute. With `setup`,
    `environment` and `as_of` are required; with `map_file`, `environment`, `as_of`, `layer`
    and `home` are all `None`. `ask` is one of the four asks. `repos` maps a repo's name to its
    root on this machine and may be empty; `home` names the home checkout.

    A node ask and a files ask start no program. The working-tree and pull-request asks run the
    local `git` program, read-only: git may freshen the time of its own shared index file, and no
    content changes. Nothing is written and no connection is opened.

    Raises `ValueError` or `TypeError` for a wrong argument; `SetupError`, `RepoError` and
    `LayerError` with a `reason`; the system map's `InvalidMap` unchanged; the core's `NewerFormat`.
    """
    given = _check_arguments(
        setup=setup,
        map_file=map_file,
        ask=ask,
        environment=environment,
        repos=repos,
        home=home,
        layer=layer,
        core_changed_at=core_changed_at,
        min_runs=min_runs,
        as_of=as_of,
    )
    place = _find_place(given, home)

    declaration: _Declaration | None = None
    stored: SystemMap | None = None
    if given.map_file is not None:
        try:
            with open(given.map_file, "rb") as handle:
                data = handle.read()
        except OSError:
            raise SetupError("not_found", "there is no map file at the path given") from None
        try:
            map_text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise InvalidMap("the map file is not text") from None
        read = sysmap.from_json(map_text)
        if not isinstance(read, SystemMap):
            raise InvalidMap("the map file holds a walk, not a system map")
        if read.form != "full":
            raise InvalidMap("the map file is in the public form, which is not walked")
        # A map read from a text carries that text's id. Where the text holds a field this version
        # does not know, the map is written without it, under another id. The walk and the receipt
        # name the map the answer writes, so the map is taken here without the id it was read with.
        stored = replace(read)
    else:
        assert place.setup_file is not None
        # A pull request in the home checkout is walked on the declaration at its head, so the
        # file on disk is read for one only when the home checkout's name must come from it.
        if not isinstance(ask, AskPullRequest) or place.home is None:
            declaration = _read_setup(place.setup_file)
        if place.home is None and declaration is not None:
            if not declaration.every_repo_is_text():
                # The map refuses this declaration, in its own words. It is asked before the home
                # checkout is named, because a pull request with no name for it stops there.
                assert isinstance(environment, str) and as_of is not None
                _build_map(declaration, environment=environment, as_of=as_of, home=None)
            found_name = declaration.agent_repo()
            if found_name is not None:
                if found_name in place.roots:
                    raise ValueError(
                        f"repos maps {found_name}, the agent's own repo, to a root that is "
                        "not the home checkout"
                    )
                assert place.home_root is not None
                _nest_check({**place.roots, found_name: place.home_root})
                place = _Place(
                    roots=place.roots,
                    home_root=place.home_root,
                    setup_file=place.setup_file,
                    setup_under_home=place.setup_under_home,
                    home=found_name,
                    home_from="agent_repo",
                )

    run_layer = None if given.layer is None else read_file(given.layer)

    known = dict(place.roots)
    if place.home is not None and place.home_root is not None:
        known[place.home] = place.home_root

    # A pull request is read with git before its map is built: in the home checkout it is
    # walked on the declaration at its head. Every other ask's map is built before git is run.
    found = _Found(touches={})
    if isinstance(ask, AskPullRequest):
        found, at_head = _read_pull_request(ask, place, known)
        if at_head is not None:
            declaration = at_head
        elif declaration is None:
            assert place.setup_file is not None
            declaration = _read_setup(place.setup_file)
    m: SystemMap
    if stored is not None:
        m = stored
    else:
        assert declaration is not None and isinstance(environment, str) and as_of is not None
        m = _build_map(declaration, environment=environment, as_of=as_of, home=place.home)
        if run_layer is not None:
            _checked_layer(run_layer, system=declaration.system, environment=environment)
            m = _with_layer(m, run_layer)

    if isinstance(ask, AskFiles):
        found = _place_files(given, place, known)
    elif isinstance(ask, AskWorkingTree):
        found = _read_working_tree(ask, place, declaration)

    file_time = None if run_layer is None else run_layer.core_changed_at
    used, used_from = _stale_time(file_time, core_changed_at)
    if isinstance(ask, AskNode):
        door = "node"
        changed = sysmap.changed_from_node(m, name=ask.name, change_kind=ask.change_kind)
        unmatched: tuple[str, ...] = ()
    else:
        door = "paths"
        touches = [
            PathTouch(repo=repo, paths=tuple(sorted(paths)), renamed_from=(), whole=False)
            for repo, paths in sorted(found.touches.items())
            if paths
        ]
        changed, unmatched = sysmap.changed_from_paths(m, touches=touches, services=())
        # Two paths can be written alike, so a path is written for the answer only once the map
        # has placed it by the name it has.
        unmatched = tuple(sorted({whole_characters(path) for path in unmatched}))
    walk = sysmap.walk(
        m,
        door=door,
        changed=changed,
        min_runs=min_runs,
        core_changed_at=used,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=found.declaration_changed,
    )

    holders = {node.repo for node in m.nodes if node.repo is not None}
    named = declaration.repos() if declaration is not None else set(holders)
    which = (
        "node"
        if isinstance(ask, AskNode)
        else "files"
        if isinstance(ask, AskFiles)
        else "working_tree"
        if isinstance(ask, AskWorkingTree)
        else "pull_request"
    )
    looked, not_looked = found.looked, found.not_looked
    entries = []
    for repo in sorted(named | set(known) | set(found.pair_repos)):
        seen = repo in looked
        if seen:
            reason = None
        elif which in ("node", "files"):
            reason = "not_asked"
        elif which == "pull_request":
            reason = "other_repo"
        else:
            reason = not_looked.get(repo, "not_known")
        entries.append(
            {
                "repo": repo,
                "declared": repo in named,
                "known": repo in known,
                "holds_node": repo in holders,
                "looked_at": seen,
                "reason": reason,
                "compared_from": looked.get(repo) if which == "working_tree" else None,
            }
        )
    repo_entries = tuple(entries)
    asked = Asked(
        ask=which,
        door=door,
        name=ask.name if isinstance(ask, AskNode) else None,
        change_kind=ask.change_kind if isinstance(ask, AskNode) else None,
        files=found.files,
        unplaced=tuple({"position": at, "reason": "repo_unknown"} for at in found.unplaced),
        repos=repo_entries,
        home=place.home,
        home_from=place.home_from,
        since=found.since,
        base=found.base,
        head=found.head,
        merge_bases=found.merge_bases,
        base_from=found.base_from,
        declaration_from="map_file" if stored is not None else found.declaration_from,
        environment=environment,
        min_runs=min_runs,
        as_of=as_of,
    )
    use = _layer_use_in_map(m) if stored is not None else _layer_use_read(run_layer)
    return Answer(
        asked=asked,
        layer=LayerUse(
            **use,
            core_changed_at=used,
            core_changed_at_known=used is not None,
            core_changed_at_from=used_from,
        ),
        counts=tally(walk, m, files=found.files, repos=repo_entries),
        declared=None if declaration is None else _declared(declaration, m),
        receipt=sysmap.receipt(walk, m=m),
        walk=walk,
        map=m,
    )
