"""A setup file as Graph reads it: the one parse of its bytes, the check of the whole file, and the
paths of one repo whose change reaches every scenario.

The parse here is the only reading of `poisson.toml` in the package. The downstream package
calls it, and so do `check_setup` and `core_paths`, so the three cannot read a file differently.
The parse takes the file's bytes, decodes them as UTF-8 and parses them as TOML, and keeps three
things: `[system] name`, the `[depends]` tables and the `id` of each `[[scenarios]]` table.
`from_setup` then builds the map from them.

Nothing here reads a clock, a file, a socket or an environment variable. The check builds the
map at a fixed environment and time, because no refusal of the map reads either.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ._map_objects import InvalidMap, Node, SystemMap, is_plain, relative_path
from ._map_setup import from_setup, marked, named_in

#: The parts of a setup file a refusal can be about.
SETUP_REASONS: tuple[str, ...] = ("depends", "no_system_name", "not_toml", "scenarios")

# The map is built at this environment and time when only its verdict is wanted. Neither is read
# by any refusal, and neither appears in what the check returns.
_ENVIRONMENT = "local"
_AS_OF = datetime(2000, 1, 1, tzinfo=UTC)


# --- the parse ------------------------------------------------------------------------------------


class UnreadSetup(Exception):
    """The parse could not take the file: `not_toml` or `no_system_name`, with its one line.

    The downstream package raises its own `SetupError` with the same reason and line, so its
    callers see no change; the map's two functions return or raise the line as Graph's words.
    """

    def __init__(self, reason: str, line: str) -> None:
        super().__init__(line)
        self.reason = reason


@dataclass(frozen=True, kw_only=True)
class SetupFile:
    """The three things read from a setup file, and nothing else of it."""

    system: str
    depends: Mapping[str, Any]
    scenarios: tuple[Any, ...]


def toml_of(data: bytes) -> dict[str, Any] | None:
    """The file's bytes decoded as UTF-8 and parsed as TOML; `None` when either step fails. A
    number of more digits than Python reads (4,300) is a plain `ValueError`, as both steps' own
    errors are. Values nested deeper than Python follows are a `RecursionError`."""
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None


def parse_setup(data: bytes) -> SetupFile:
    """Read a setup file's bytes. Raises `UnreadSetup` when they are not TOML or hold no
    `[system] name`, and `InvalidMap` when `[depends]` or `[[scenarios]]` has the wrong shape."""
    parsed = toml_of(data)
    if parsed is None:
        raise UnreadSetup("not_toml", "the setup file is not TOML")
    system = parsed.get("system")
    name = system.get("name") if isinstance(system, dict) else None
    if not isinstance(name, str) or not name:
        raise UnreadSetup("no_system_name", "the setup file has no [system] name")
    depends = parsed.get("depends", {})
    if not isinstance(depends, dict):
        raise marked(InvalidMap("[depends] is not a table of tables"), part="depends")
    listed = parsed.get("scenarios", [])
    if not isinstance(listed, list) or not all(isinstance(entry, dict) for entry in listed):
        raise marked(InvalidMap("[[scenarios]] is not a list of tables"), part="scenarios")
    return SetupFile(
        system=name, depends=depends, scenarios=tuple(entry.get("id") for entry in listed)
    )


def _bytes_of(text: object) -> bytes | None:
    """A text written as UTF-8, or bytes as given. `None` for a text that cannot be written as
    UTF-8 (a lone surrogate), which no file can hold. `TypeError` for anything else."""
    if isinstance(text, bytes):
        return text
    if isinstance(text, str):
        try:
            return text.encode("utf-8")
        except UnicodeEncodeError:
            return None
    raise TypeError("text is neither a text nor bytes")


def _read(data: bytes | None) -> tuple[SetupFile, SystemMap]:
    """The parse and the map, as Graph's reader takes a file."""
    if data is None:
        raise UnreadSetup("not_toml", "the setup file is not TOML")
    setup = parse_setup(data)
    built = from_setup(
        system=setup.system,
        environment=_ENVIRONMENT,
        depends=setup.depends,
        scenarios=list(setup.scenarios),
        granted=(),
        as_of=_AS_OF,
    )
    return setup, built


# --- check_setup ----------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class SetupProblem:
    """Why Graph's reader refuses a setup file: the part of the file (`reason`), the `[depends]`
    table and key the refusal names when each meets the name rule, and the reader's own
    sentence."""

    reason: str
    table: str | None
    key: str | None
    sentence: str

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or self.reason not in SETUP_REASONS:
            raise InvalidMap(f"SetupProblem.reason is not one of: {', '.join(SETUP_REASONS)}")
        for field, value in (("table", self.table), ("key", self.key)):
            if value is not None and not is_plain(value):
                raise InvalidMap(f"SetupProblem.{field} is neither None nor a plain name")
        if not isinstance(self.sentence, str) or not self.sentence:
            raise InvalidMap("SetupProblem.sentence is not a non-empty text")


def _problem(error: UnreadSetup | InvalidMap) -> SetupProblem:
    if isinstance(error, UnreadSetup):
        return SetupProblem(reason=error.reason, table=None, key=None, sentence=str(error))
    part, table, key = named_in(error)
    if part != "depends":
        table = key = None
    return SetupProblem(reason=part, table=table, key=key, sentence=str(error))


def check_setup(text: str | bytes) -> tuple[SetupProblem, ...]:
    """A setup file checked as Graph's reader takes it: `()` when the reader loads it, else the
    reader's first refusal as one `SetupProblem`.

    `text` is the file's text or its bytes; a text is checked as its UTF-8 bytes. The whole of
    what the reader reads is checked: `[system] name`, every `[depends]` table on its own and
    against the others, the agent's `paths`, and the `[[scenarios]]` ids. The answer is the same
    for every environment, set of granted repos and time. Raises `TypeError` when `text` is
    neither a text nor bytes; every refusal of the content is returned, not raised.
    """
    data = _bytes_of(text)
    try:
        _read(data)
    except (UnreadSetup, InvalidMap) as error:
        return (_problem(error),)
    return ()


# --- core_paths -----------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class CorePaths:
    """The paths of one repo whose change reaches every scenario.

    `paths` are relative to the repo's top, sorted, each once; each covers itself and everything
    under it. `whole` true means every file of the repo is core, and `paths` is then empty.
    """

    repo: str | None
    paths: tuple[str, ...]
    whole: bool

    def __post_init__(self) -> None:
        if self.repo is not None and not is_plain(self.repo):
            raise InvalidMap("CorePaths.repo is neither None nor a plain name")
        paths = self.paths
        if isinstance(paths, (str, bytes)) or not isinstance(paths, (tuple, list)):
            raise InvalidMap("CorePaths.paths is not a tuple")
        for path in paths:
            if not isinstance(path, str) or not relative_path(path):
                raise InvalidMap("CorePaths.paths holds a path that is not relative with no ..")
        if list(paths) != sorted(set(paths)):
            raise InvalidMap("CorePaths.paths is not sorted with each path once")
        object.__setattr__(self, "paths", tuple(paths))
        if not isinstance(self.whole, bool):
            raise InvalidMap("CorePaths.whole is not true or false")
        if self.whole and self.paths:
            raise InvalidMap("CorePaths.whole is true and paths are given")


_CODE_KINDS = frozenset({"agent", "service", "job", "shared"})


def _reaching_core(built: SystemMap) -> list[Node]:
    """The nodes a change to which makes the walk reach every scenario: the agent; every node
    the map marks core; and every node whose own downstream set holds a core node or a shared
    node the agent uses through an edge that is not released. The own downstream set of a node is
    it and every dependent reached against the edges, never through a released `uses` edge."""
    agent = next(node.id for node in built.nodes if node.kind == "agent")
    dependents: dict[str, list[str]] = {}
    used: set[str] = set()
    for edge in built.edges:
        if edge.relation == "uses" and edge.released:
            continue
        dependents.setdefault(edge.dependency, []).append(edge.dependent)
        if edge.relation == "uses" and edge.dependent == agent:
            used.add(edge.dependency)
    marks = {node.id for node in built.nodes if node.core} | used
    out = []
    for node in built.nodes:
        seen, queue = {node.id}, [node.id]
        while queue:
            for nxt in dependents.get(queue.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        if node.id == agent or seen & marks:
            out.append(node)
    return out


def core_paths(text: str | bytes, *, repo: str | None) -> CorePaths:
    """The paths of one repo whose change makes Graph's walk reach every scenario.

    Core is the agent's own code (its `paths`, or its whole repo when it names none, and its
    versions' files), every node the map marks core, shared code the agent uses through an edge
    that is not released, and every node a core node depends on. Of those, the nodes in `repo`
    give their `paths` (none means the whole repo, for an agent, service, job or shared node) and
    the `files` of every version they declare. `repo=None` means the agent table's repo. A file
    with no agent table gives the whole repo, with `repo` as given.

    Raises `TypeError` for a `text` that is neither a text nor bytes or a `repo` that is neither
    a text nor None, `ValueError` for a `repo` that does not meet the name rule, and `InvalidMap`
    with the reader's words when Graph's reader refuses the file.
    """
    data = _bytes_of(text)
    if repo is not None and not isinstance(repo, str):
        raise TypeError("repo is neither a text nor None")
    if repo is not None and not is_plain(repo):
        raise ValueError("repo does not meet the setup file's name rule")
    try:
        setup, built = _read(data)
    except UnreadSetup as error:
        raise InvalidMap(str(error)) from None
    agent_tables = [
        table
        for table in setup.depends.values()
        if isinstance(table, Mapping) and table.get("kind") == "agent"
    ]
    if not agent_tables:
        return CorePaths(repo=repo, paths=(), whole=True)
    asked = repo if repo is not None else agent_tables[0]["repo"]
    paths: set[str] = set()
    whole = False
    for node in _reaching_core(built):
        if node.repo != asked:
            continue
        if node.kind in _CODE_KINDS:
            if not node.paths:
                whole = True
            paths.update(node.paths or ())
        for version in node.versions:
            paths.update(version.files or ())
    if whole:
        return CorePaths(repo=asked, paths=(), whole=True)
    return CorePaths(repo=asked, paths=tuple(sorted(paths)), whole=False)
