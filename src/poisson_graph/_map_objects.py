"""The objects of the system map: the map, the inputs of a walk, the walk, and what the modules
above are handed.

Everything here is frozen, built with keywords only, compares by value and can be hashed. An
object that is built wrong is refused with `InvalidMap` where it is built. Each object holds its
lists in the order the export writes them, whatever order they were given in, so two objects
that say the same are equal.

A refusal names the field that was wrong and never shows the value, with one exception: a word
of a closed list that is itself shaped like an identifier is named, so that a reader meeting a
word from a later version of the format can say which word it was.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any

from ._record import KINDS, ChangeError, is_identifier, is_utc

MAP_FORMAT: str = "poisson.system_map/1"
WALK_FORMAT: str = "poisson.walk/1"
RECEIPT_FORMAT: str = "poisson.walk_receipt/1"
FORMS: tuple[str, ...] = ("full", "public")
NODE_KINDS: tuple[str, ...] = (
    "agent", "service", "job", "channel", "shared", "memory", "index", "model", "prompt", "tool",
    "scenario",
)  # fmt: skip
RELATIONS: tuple[str, ...] = ("served_by", "calls", "reads", "consumes", "fed_by", "uses")
CLASS_OF: Mapping[str, str] = MappingProxyType(
    {
        "served_by": "sync",
        "calls": "sync",
        "reads": "sync",
        "consumes": "async",
        "fed_by": "async",
        "uses": "shared_code",
    }
)
ORIGINS: tuple[str, ...] = ("declared", "trace", "partner")
ENDS: tuple[str, ...] = ("dependent", "dependency")
HOW: tuple[str, ...] = ("container", "recording", "snapshot", "tree", "outside", "overlay")
SHARED_FORMS: tuple[str, ...] = ("path", "lockfile", "submodule", "library")
DOORS: tuple[str, ...] = ("changes", "paths", "node")
OUTCOMES: tuple[str, ...] = ("reached", "not_seen", "unknown")
UNKNOWN_REASONS: tuple[str, ...] = (
    "no_runs", "too_few_runs", "stale", "not_observed", "undeclared_tool", "stale_map", "dead_end",
    "unmatched_path",
)  # fmt: skip
KIND_STATUSES: tuple[str, ...] = ("declared", "undeclared", "unexpected", "none")
STATUSES: tuple[str, ...] = ("connected", "dead_end", "pending_only", "no_path")
NOT_ON_MAP: tuple[str, ...] = ("no_match", "other_environment")
CORE_HOW: tuple[str, ...] = ("changed", "downstream", "uses")

#: Words the documents hold that are not public constants.
DEPLOYS: tuple[str, ...] = ("branch", "recorded")
READS: tuple[str, ...] = ("hash", "id")
ROLES: tuple[str, ...] = ("harness",)
CHANGE_KINDS: tuple[str, ...] = tuple(sorted(KINDS))

#: The allowed pairs of node kinds for each relation: (dependent kinds, dependency kinds).
PAIRS: tuple[tuple[str, frozenset[str], frozenset[str]], ...] = (
    ("served_by", frozenset({"tool"}), frozenset({"agent", "service", "memory", "index"})),
    ("served_by", frozenset({"prompt", "index", "memory", "model"}), frozenset({"service"})),
    (
        "calls",
        frozenset({"agent", "service", "job"}),
        frozenset({"agent", "service", "model", "memory", "index"}),
    ),
    ("reads", frozenset({"agent", "service", "job"}), frozenset({"prompt", "index", "memory"})),
    ("consumes", frozenset({"agent", "service", "job"}), frozenset({"channel"})),
    ("fed_by", frozenset({"channel"}), frozenset({"agent", "service", "job"})),
    (
        "fed_by",
        frozenset({"agent", "service", "memory", "index"}),
        frozenset({"agent", "service", "job"}),
    ),
    ("uses", frozenset({"agent", "service", "job", "shared"}), frozenset({"shared"})),
)

_PLAIN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_HASHED = re.compile(r"sha256:[0-9a-f]{64}")
_HEX16 = re.compile(r"[0-9a-f]{16}")


class MapError(ChangeError):
    """Something about a system map went wrong."""


class InvalidMap(MapError, ValueError):
    """A declaration, an object or a file that breaks a rule."""


# --- names -------------------------------------------------------------------------------------


def is_plain(value: object) -> bool:
    """The setup file's name rule: lowercase letters, digits, `.`, `_`, `-`, starting with a
    letter or a digit, at most 64 characters."""
    return isinstance(value, str) and _PLAIN.fullmatch(value) is not None


def is_hashed(value: object) -> bool:
    return isinstance(value, str) and _HASHED.fullmatch(value) is not None


def hashed(text: str) -> str:
    """`sha256:` and the 64 hexadecimal characters of the SHA-256 of the text's UTF-8 bytes."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def name_of(text: str) -> str:
    """A name as the map holds it: itself when it is an identifier, and its hash otherwise."""
    return text if is_identifier(text) else hashed(text)


def pair_allowed(relation: str, dependent_kind: str, dependency_kind: str) -> bool:
    return any(
        relation == rel and dependent_kind in dependents and dependency_kind in dependencies
        for rel, dependents, dependencies in PAIRS
    )


def time_text(moment: datetime) -> str:
    """A time as the change record writes it: ISO 8601 in UTC with a Z, with a fraction only
    when it is not zero."""
    return moment.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


# --- checks shared by the objects ---------------------------------------------------------------


def _identifier(value: object, field: str) -> None:
    if not is_identifier(value):
        raise InvalidMap(
            f"{field} is not an identifier: it must be 1 to 200 characters of printable ASCII "
            "with no space"
        )


def _optional_identifier(value: object, field: str) -> None:
    if value is not None:
        _identifier(value, field)


def _repo(value: object, field: str) -> None:
    """A repo's name. A colon ends the repo in `repo:path`, so no name holds one."""
    _identifier(value, field)
    if ":" in str(value):
        raise InvalidMap(f"{field} is not a repo's name: it holds a colon")


def _word(value: object, allowed: tuple[str, ...], field: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        named = f" ({value})" if is_identifier(value) else ""
        raise InvalidMap(f"{field}{named} is not one of: {', '.join(allowed)}")


def _optional_word(value: object, allowed: tuple[str, ...], field: str) -> None:
    if value is not None:
        _word(value, allowed, field)


def _flag(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise InvalidMap(f"{field} is not true or false")


def _count(value: object, field: str, *, least: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise InvalidMap(f"{field} is not a whole number of {least} or more")


def _time(value: object, field: str) -> datetime:
    """A timezone-aware time with a zero offset, held in UTC. A time with no zone is never read
    as UTC."""
    if not isinstance(value, datetime) or not is_utc(value):
        raise InvalidMap(f"{field} is not a timezone-aware datetime in UTC")
    return value.astimezone(UTC)


def _optional_time(value: object, field: str) -> datetime | None:
    return None if value is None else _time(value, field)


def _sequence(value: object, field: str) -> tuple[Any, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (tuple, list, frozenset, set)):
        raise InvalidMap(f"{field} is not a tuple")
    return tuple(value)


def _names(value: object, field: str) -> tuple[str, ...]:
    """A tuple of identifiers, sorted, each once."""
    entries = _sequence(value, field)
    for entry in entries:
        _identifier(entry, field)
    return tuple(sorted(set(entries)))


def _texts(value: object, field: str) -> tuple[str, ...]:
    """A tuple of non-empty texts (paths), sorted, each once."""
    entries = _sequence(value, field)
    if not all(isinstance(entry, str) and entry for entry in entries):
        raise InvalidMap(f"{field} holds something that is not a non-empty text")
    return tuple(sorted(set(entries)))


def _whole(text: str, field: str) -> None:
    """Refuses a text that cannot be written as UTF-8, and so as strict JSON: one that holds a
    lone surrogate."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidMap(
            f"{field} holds half of a surrogate pair, which is not a character"
        ) from None


def _whole_texts(value: object, field: str) -> tuple[str, ...]:
    """`_texts`, each of whole characters."""
    texts = _texts(value, field)
    for text in texts:
        _whole(text, field)
    return texts


def _entries(
    value: object, wanted: type, field: str, key: Callable[[Any], Any], *, unique: bool = True
) -> tuple[Any, ...]:
    entries = _sequence(value, field)
    if not all(isinstance(entry, wanted) for entry in entries):
        raise InvalidMap(f"{field} holds something that is not a {wanted.__name__}")
    ordered = sorted(entries, key=key)
    if unique and len({key(entry) for entry in ordered}) != len(ordered):
        raise InvalidMap(f"{field} holds one entry twice")
    return tuple(ordered)


def _node_id(value: object, field: str) -> None:
    if not isinstance(value, str) or ":" not in value:
        raise InvalidMap(f"{field} is not a node id: a node kind, a colon and a name")
    kind, name = value.split(":", 1)
    if kind not in NODE_KINDS:
        named = f" ({kind})" if is_identifier(kind) else ""
        raise InvalidMap(f"{field} begins with a word{named} that is not a node kind")
    _identifier(name, field)


def _node_ids(value: object, field: str) -> tuple[str, ...]:
    entries = _sequence(value, field)
    for entry in entries:
        _node_id(entry, field)
    return tuple(sorted(set(entries)))


def _hex16(value: object, field: str) -> None:
    if not isinstance(value, str) or _HEX16.fullmatch(value) is None:
        raise InvalidMap(f"{field} is not 16 lowercase hexadecimal characters")


def _form(form: object, full_id: object, what: str) -> None:
    _word(form, FORMS, f"{what}.form")
    if form == "full":
        if full_id is not None:
            raise InvalidMap(f"{what}.full_id is set on a full document")
    else:
        _hex16(full_id, f"{what}.full_id")


def none_first(value: str | None) -> tuple[int, str]:
    """A sort key that puts `None` before every text."""
    return (0, "") if value is None else (1, value)


# --- the map ------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Citation:
    """One cited line: a repo's registered name, a relative path, a line, and the end of the edge
    it is on."""

    repo: str
    path: str
    line: int
    end: str

    def __post_init__(self) -> None:
        if not isinstance(self.repo, str) or not self.repo or ":" in self.repo:
            raise InvalidMap("Citation.repo is not a repo's name")
        _whole(self.repo, "Citation.repo")
        if not isinstance(self.path, str) or not relative_path(self.path):
            raise InvalidMap("Citation.path is not a relative path")
        _whole(self.path, "Citation.path")
        _count(self.line, "Citation.line", least=1)
        _word(self.end, ENDS, "Citation.end")

    @property
    def _at(self) -> str:
        return f"{self.repo}:{self.path}:{self.line}"


def relative_path(path: str) -> bool:
    """A path that is not empty, not absolute and has no `..` part."""
    if not path or path.startswith(("/", "\\")) or re.match(r"[A-Za-z]:[\\/]", path):
        return False
    return ".." not in re.split(r"[\\/]", path)


@dataclass(frozen=True, kw_only=True)
class Version:
    """Where one of a node's versions is read from, and how its pair is run."""

    change_kind: str
    source: str
    deploys: str | None
    files: tuple[str, ...] | None
    read: str | None
    key: str | None
    how: str

    def __post_init__(self) -> None:
        _word(self.change_kind, CHANGE_KINDS, "Version.change_kind")
        _identifier(self.source, "Version.source")
        _optional_word(self.deploys, DEPLOYS, "Version.deploys")
        if self.files is not None:
            object.__setattr__(self, "files", _whole_texts(self.files, "Version.files"))
        _optional_word(self.read, READS, "Version.read")
        if self.key is not None and (not isinstance(self.key, str) or not self.key):
            raise InvalidMap("Version.key is not a text")
        if self.key is not None:
            _whole(self.key, "Version.key")
        _word(self.how, HOW, "Version.how")


@dataclass(frozen=True, kw_only=True)
class Node:
    """One thing on the map."""

    id: str
    kind: str
    name: str
    names: tuple[str, ...]
    code: bool
    core: bool
    role: str | None
    repo: str | None
    paths: tuple[str, ...] | None
    form: str | None
    unit: str | None
    versions: tuple[Version, ...]
    origins: tuple[str, ...]

    def __post_init__(self) -> None:
        _word(self.kind, NODE_KINDS, "Node.kind")
        _identifier(self.name, "Node.name")
        if self.id != f"{self.kind}:{self.name}":
            raise InvalidMap("Node.id is not the node's kind, a colon and its name")
        object.__setattr__(self, "names", _names(self.names, "Node.names"))
        _flag(self.code, "Node.code")
        _flag(self.core, "Node.core")
        _optional_word(self.role, ROLES, "Node.role")
        if self.repo is not None:
            _repo(self.repo, "Node.repo")
        if self.paths is not None:
            object.__setattr__(self, "paths", _whole_texts(self.paths, "Node.paths"))
        _optional_word(self.form, SHARED_FORMS, "Node.form")
        _optional_identifier(self.unit, "Node.unit")
        versions = _entries(self.versions, Version, "Node.versions", lambda v: v.change_kind)
        object.__setattr__(self, "versions", versions)
        origins = _sequence(self.origins, "Node.origins")
        for origin in origins:
            _word(origin, ORIGINS, "Node.origins")
        if not origins:
            raise InvalidMap("Node.origins is empty")
        object.__setattr__(self, "origins", tuple(sorted(set(origins))))


@dataclass(frozen=True, kw_only=True)
class Origin:
    """Who says an edge is there, and the evidence.

    `first_seen` and `last_seen` are given together or not at all, the first no later than the
    last. A declared origin has an `as_of`: when the declaration was confirmed.
    """

    origin: str
    source: str
    as_of: datetime | None
    cited: tuple[Citation, ...] | None
    cited_count: int
    count: int | None
    first_seen: datetime | None
    last_seen: datetime | None
    named_by_caller: bool
    through_unnamed: bool

    def __post_init__(self) -> None:
        _word(self.origin, ORIGINS, "Origin.origin")
        _identifier(self.source, "Origin.source")
        object.__setattr__(self, "as_of", _optional_time(self.as_of, "Origin.as_of"))
        _count(self.cited_count, "Origin.cited_count")
        if self.cited is not None:
            cited = _entries(
                self.cited, Citation, "Origin.cited", lambda c: (c.end, c._at), unique=False
            )
            cited = tuple(dict.fromkeys(cited))
            object.__setattr__(self, "cited", cited)
            if self.cited_count != len(cited):
                raise InvalidMap("Origin.cited_count is not the number of citations")
        if self.count is not None:
            _count(self.count, "Origin.count")
        object.__setattr__(self, "first_seen", _optional_time(self.first_seen, "Origin.first_seen"))
        object.__setattr__(self, "last_seen", _optional_time(self.last_seen, "Origin.last_seen"))
        if (self.first_seen is None) != (self.last_seen is None):
            raise InvalidMap("Origin holds one of first_seen and last_seen without the other")
        if (
            self.first_seen is not None
            and self.last_seen is not None
            and self.last_seen < self.first_seen
        ):
            raise InvalidMap("Origin.last_seen is before Origin.first_seen")
        if self.origin == "declared" and self.as_of is None:
            raise InvalidMap("Origin.as_of is missing on a declared origin")
        _flag(self.named_by_caller, "Origin.named_by_caller")
        _flag(self.through_unnamed, "Origin.through_unnamed")


@dataclass(frozen=True, kw_only=True)
class Edge:
    """A statement that the dependent depends on the dependency."""

    dependent: str
    dependency: str
    relation: str
    released: bool
    unconfirmed: bool
    stale: bool
    origins: tuple[Origin, ...]

    def __post_init__(self) -> None:
        _node_id(self.dependent, "Edge.dependent")
        _node_id(self.dependency, "Edge.dependency")
        _word(self.relation, RELATIONS, "Edge.relation")
        if self.dependent == self.dependency:
            raise InvalidMap("Edge.dependent and Edge.dependency are one node")
        _flag(self.released, "Edge.released")
        _flag(self.unconfirmed, "Edge.unconfirmed")
        _flag(self.stale, "Edge.stale")
        origins = _entries(self.origins, Origin, "Edge.origins", lambda o: (o.origin, o.source))
        if not origins:
            raise InvalidMap("Edge.origins is empty")
        object.__setattr__(self, "origins", origins)

    @property
    def cls(self) -> str:
        """The relation's family: `sync`, `async` or `shared_code`."""
        return CLASS_OF[self.relation]


@dataclass(frozen=True, kw_only=True)
class Reach:
    """One run signature, and how many runs reached exactly it."""

    nodes: frozenset[str]
    runs: int

    def __post_init__(self) -> None:
        nodes = _node_ids(self.nodes, "Reach.nodes")
        object.__setattr__(self, "nodes", frozenset(nodes))
        _count(self.runs, "Reach.runs")


@dataclass(frozen=True, kw_only=True)
class Row:
    """One scenario's recorded runs. The runs of its reaches add up to `runs`, a row that counts a
    run has a `since`, and its `last_at` is no earlier than its `since`."""

    scenario: str
    runs: int
    since: datetime | None
    last_at: datetime | None
    reaches: tuple[Reach, ...]

    def __post_init__(self) -> None:
        _identifier(self.scenario, "Row.scenario")
        _count(self.runs, "Row.runs")
        object.__setattr__(self, "since", _optional_time(self.since, "Row.since"))
        object.__setattr__(self, "last_at", _optional_time(self.last_at, "Row.last_at"))
        reaches = _entries(self.reaches, Reach, "Row.reaches", lambda r: tuple(sorted(r.nodes)))
        object.__setattr__(self, "reaches", reaches)
        if sum(reach.runs for reach in reaches) != self.runs:
            raise InvalidMap("Row.runs is not the sum of the runs of Row.reaches")
        if self.runs and self.since is None:
            raise InvalidMap("Row.since is missing on a row that counts runs")
        if self.since is not None and self.last_at is not None and self.last_at < self.since:
            raise InvalidMap("Row.last_at is before Row.since")


@dataclass(frozen=True, kw_only=True)
class Counts:
    """What was dropped or counted while the map was made."""

    other_environment: int
    unnamed: int
    unnamed_remote: int
    no_destination: int
    message_unsided: int
    refused_pairs: int
    release_unpinned: int
    new_nodes: int
    hashed_names: int
    unlisted_rows: int

    def __post_init__(self) -> None:
        for name in COUNT_NAMES:
            _count(getattr(self, name), f"Counts.{name}")


COUNT_NAMES: tuple[str, ...] = (
    "other_environment", "unnamed", "unnamed_remote", "no_destination", "message_unsided",
    "refused_pairs", "release_unpinned", "new_nodes", "hashed_names", "unlisted_rows",
)  # fmt: skip
SPAN_COUNT_NAMES: tuple[str, ...] = COUNT_NAMES[:6]


def _observes(value: object, field: str) -> tuple[str, ...]:
    entries = _sequence(value, field)
    for entry in entries:
        _word(entry, NODE_KINDS, field)
    return tuple(kind for kind in NODE_KINDS if kind in entries)


def _own_fields(form: str, nodes: tuple[Node, ...], edges: tuple[Edge, ...]) -> None:
    """Raises `InvalidMap` unless a map holds the fields of its own form: a public map no repo,
    path, file, config key or citation, and a full map every list of paths and files."""
    versions = [version for node in nodes for version in node.versions]
    if form == "public":
        held = {
            "a node's repo": any(node.repo is not None for node in nodes),
            "a node's paths": any(node.paths is not None for node in nodes),
            "a version's files": any(version.files is not None for version in versions),
            "a version's key": any(version.key is not None for version in versions),
            "an origin's cited": any(o.cited is not None for e in edges for o in e.origins),
        }
        for field, there in held.items():
            if there:
                raise InvalidMap(f"SystemMap in the public form holds {field}")
    else:
        if any(node.paths is None for node in nodes):
            raise InvalidMap("SystemMap in the full form holds a node without its paths")
        if any(version.files is None for version in versions):
            raise InvalidMap("SystemMap in the full form holds a version without its files")


@dataclass(frozen=True, kw_only=True)
class SystemMap:
    """The map of one agent in one environment: exactly one of its nodes is an agent.

    A map holds the fields of its own form. In the public form no node has a `repo` or `paths`,
    no version has `files` or a `key`, and no origin has `cited`: each is `None`. In the full
    form every node has its `paths`, every version its `files` and every origin its `cited`.
    """

    form: str
    full_id: str | None
    system: str
    environment: str
    observes: tuple[str, ...]
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    rows: tuple[Row, ...]
    counts: Counts

    def __post_init__(self) -> None:
        _form(self.form, self.full_id, "SystemMap")
        _identifier(self.system, "SystemMap.system")
        _identifier(self.environment, "SystemMap.environment")
        object.__setattr__(self, "observes", _observes(self.observes, "SystemMap.observes"))
        nodes = _entries(self.nodes, Node, "SystemMap.nodes", lambda n: n.id)
        object.__setattr__(self, "nodes", nodes)
        if sum(1 for node in nodes if node.kind == "agent") != 1:
            raise InvalidMap("SystemMap.nodes does not hold exactly one node of kind agent")
        edges = _entries(
            self.edges, Edge, "SystemMap.edges", lambda e: (e.dependent, e.dependency, e.relation)
        )
        object.__setattr__(self, "edges", edges)
        rows = _entries(self.rows, Row, "SystemMap.rows", lambda r: r.scenario)
        object.__setattr__(self, "rows", rows)
        if not isinstance(self.counts, Counts):
            raise InvalidMap("SystemMap.counts is not a Counts")
        _own_fields(self.form, nodes, edges)
        kinds = {node.id: node.kind for node in nodes}
        for edge in edges:
            if edge.dependent not in kinds or edge.dependency not in kinds:
                raise InvalidMap("SystemMap.edges holds an edge whose end is not a node of the map")
            if not pair_allowed(edge.relation, kinds[edge.dependent], kinds[edge.dependency]):
                raise InvalidMap(
                    f"SystemMap.edges holds a {edge.relation} edge between two kinds of node "
                    "that relation does not join"
                )
            if self.form == "full":
                for origin in edge.origins:
                    if origin.cited is None or (origin.origin == "declared" and not origin.cited):
                        raise InvalidMap(
                            "SystemMap.edges holds a declared origin that carries no citation"
                        )

    @property
    def id(self) -> str:
        """The id of the text this map was read from, or of its own `to_json`."""
        return _doc_id(self)


@dataclass(frozen=True, kw_only=True)
class SpanFacts:
    """The facts of one span, as the map takes them."""

    trace_id: str
    span_id: str
    parent_id: str | None
    service: str | None
    namespace: str | None
    environment: str | None
    span_kind: str | None
    remote_service: str | None
    destination: str | None
    operation: str | None
    links: tuple[tuple[str, str], ...]
    at: datetime

    def __post_init__(self) -> None:
        for name in ("trace_id", "span_id"):
            if not isinstance(getattr(self, name), str):
                raise InvalidMap(f"SpanFacts.{name} is not a text")
        for name in (
            "parent_id", "service", "namespace", "environment", "span_kind", "remote_service",
            "destination", "operation",
        ):  # fmt: skip
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise InvalidMap(f"SpanFacts.{name} is not a text")
        links = []
        for link in _sequence(self.links, "SpanFacts.links"):
            pair = _sequence(link, "SpanFacts.links")
            if len(pair) != 2 or not all(isinstance(part, str) for part in pair):
                raise InvalidMap("SpanFacts.links holds something that is not a pair of ids")
            links.append((pair[0], pair[1]))
        object.__setattr__(self, "links", tuple(sorted(set(links))))
        object.__setattr__(self, "at", _time(self.at, "SpanFacts.at"))


@dataclass(frozen=True, kw_only=True)
class RunReach:
    """One recorded run: its scenario, its time and the nodes it reached."""

    scenario: str
    at: datetime
    nodes: frozenset[str]

    def __post_init__(self) -> None:
        _identifier(self.scenario, "RunReach.scenario")
        object.__setattr__(self, "at", _time(self.at, "RunReach.at"))
        object.__setattr__(self, "nodes", frozenset(_node_ids(self.nodes, "RunReach.nodes")))


@dataclass(frozen=True, kw_only=True)
class Changed:
    """One changed item, from any front door."""

    name: str
    change_kind: str | None
    environment: str | None
    keys: tuple[str, ...]
    events: tuple[str, ...]

    def __post_init__(self) -> None:
        _identifier(self.name, "Changed.name")
        _optional_word(self.change_kind, CHANGE_KINDS, "Changed.change_kind")
        _optional_identifier(self.environment, "Changed.environment")
        object.__setattr__(self, "keys", _names(self.keys, "Changed.keys"))
        object.__setattr__(self, "events", _names(self.events, "Changed.events"))


def item_order(item: Changed) -> tuple[Any, ...]:
    """Items by name and change kind, a missing kind first; ties by the rest of the record."""
    return (
        item.name,
        none_first(item.change_kind),
        none_first(item.environment),
        item.keys,
        item.events,
    )


@dataclass(frozen=True, kw_only=True)
class PathTouch:
    """What a pull request changes in one repo: paths, or the whole repo."""

    repo: str
    paths: tuple[str, ...]
    renamed_from: tuple[str, ...]
    whole: bool

    def __post_init__(self) -> None:
        if not isinstance(self.repo, str) or not self.repo or ":" in self.repo:
            raise InvalidMap("PathTouch.repo is not a repo's name")
        for name in ("paths", "renamed_from"):
            entries = _sequence(getattr(self, name), f"PathTouch.{name}")
            if not all(isinstance(entry, str) for entry in entries):
                raise InvalidMap(f"PathTouch.{name} holds something that is not a text")
            object.__setattr__(self, name, tuple(sorted(set(entries))))
        _flag(self.whole, "PathTouch.whole")


# --- the walk -----------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class WalkInput:
    """What a walk was asked."""

    door: str
    change_set: str | None
    declaration_changed: bool
    items: tuple[Changed, ...]
    unmatched_paths: tuple[str, ...] | None
    unmatched_count: int

    def __post_init__(self) -> None:
        _word(self.door, DOORS, "WalkInput.door")
        _optional_identifier(self.change_set, "WalkInput.change_set")
        _flag(self.declaration_changed, "WalkInput.declaration_changed")
        items = _entries(self.items, Changed, "WalkInput.items", item_order, unique=False)
        object.__setattr__(self, "items", tuple(dict.fromkeys(items)))
        _count(self.unmatched_count, "WalkInput.unmatched_count")
        if self.unmatched_paths is not None:
            paths = _sequence(self.unmatched_paths, "WalkInput.unmatched_paths")
            if not all(isinstance(path, str) for path in paths):
                raise InvalidMap("WalkInput.unmatched_paths holds something that is not a text")
            object.__setattr__(self, "unmatched_paths", tuple(sorted(set(paths))))
            if self.unmatched_count != len(self.unmatched_paths):
                raise InvalidMap("WalkInput.unmatched_count is not the number of unmatched paths")


@dataclass(frozen=True, kw_only=True)
class ChangedNode:
    """A node the walk starts from, for one change kind."""

    node: str
    change_kind: str | None
    keys: tuple[str, ...]
    kind_status: str
    status: str
    async_only: bool
    folded_into: tuple[str, ...]

    def __post_init__(self) -> None:
        _node_id(self.node, "ChangedNode.node")
        _optional_word(self.change_kind, CHANGE_KINDS, "ChangedNode.change_kind")
        object.__setattr__(self, "keys", _names(self.keys, "ChangedNode.keys"))
        _word(self.kind_status, KIND_STATUSES, "ChangedNode.kind_status")
        _word(self.status, STATUSES, "ChangedNode.status")
        _flag(self.async_only, "ChangedNode.async_only")
        folded = _node_ids(self.folded_into, "ChangedNode.folded_into")
        object.__setattr__(self, "folded_into", folded)


@dataclass(frozen=True, kw_only=True)
class Downstream:
    """A node of the downstream set."""

    node: str
    reached_from: tuple[str, ...]
    through_async: bool
    via: tuple[str, ...]
    through_stale: bool

    def __post_init__(self) -> None:
        _node_id(self.node, "Downstream.node")
        reached = _node_ids(self.reached_from, "Downstream.reached_from")
        object.__setattr__(self, "reached_from", reached)
        _flag(self.through_async, "Downstream.through_async")
        object.__setattr__(self, "via", _node_ids(self.via, "Downstream.via"))
        _flag(self.through_stale, "Downstream.through_stale")


@dataclass(frozen=True, kw_only=True)
class PathEdge:
    """An edge of the walk's path, and the changed nodes it serves."""

    dependent: str
    dependency: str
    relation: str
    serves: tuple[str, ...]

    def __post_init__(self) -> None:
        _node_id(self.dependent, "PathEdge.dependent")
        _node_id(self.dependency, "PathEdge.dependency")
        _word(self.relation, RELATIONS, "PathEdge.relation")
        object.__setattr__(self, "serves", _node_ids(self.serves, "PathEdge.serves"))


@dataclass(frozen=True, kw_only=True)
class CoreReach:
    """One way the walk reaches every scenario."""

    node: str
    harness: bool
    how: str

    def __post_init__(self) -> None:
        _node_id(self.node, "CoreReach.node")
        _flag(self.harness, "CoreReach.harness")
        _word(self.how, CORE_HOW, "CoreReach.how")


@dataclass(frozen=True, kw_only=True)
class Pending:
    """A node that waits on its own update to take a shared node's change."""

    node: str
    waits_on: tuple[str, ...]

    def __post_init__(self) -> None:
        _node_id(self.node, "Pending.node")
        object.__setattr__(self, "waits_on", _node_ids(self.waits_on, "Pending.waits_on"))


def _outcome(outcome: object, reason: object, what: str) -> None:
    _word(outcome, OUTCOMES, f"{what}.outcome")
    if reason is None:
        if outcome == "unknown":
            raise InvalidMap(f"{what}.reason is missing on an unknown outcome")
    elif outcome == "reached":
        _word(reason, ("core",), f"{what}.reason")
    elif outcome == "unknown":
        _word(reason, UNKNOWN_REASONS, f"{what}.reason")
    else:
        _word(reason, (), f"{what}.reason")


@dataclass(frozen=True, kw_only=True)
class PerChange:
    """A scenario's outcome for one changed node."""

    node: str
    outcome: str
    reason: str | None
    reaching: int

    def __post_init__(self) -> None:
        _node_id(self.node, "PerChange.node")
        _outcome(self.outcome, self.reason, "PerChange")
        _count(self.reaching, "PerChange.reaching")


@dataclass(frozen=True, kw_only=True)
class Outcome:
    """A scenario's outcome for the walk as a whole, and for each changed node."""

    scenario: str
    outcome: str
    reason: str | None
    runs: int
    reaching: int
    last_at: datetime | None
    stale: bool
    per_change: tuple[PerChange, ...]

    def __post_init__(self) -> None:
        _identifier(self.scenario, "Outcome.scenario")
        _outcome(self.outcome, self.reason, "Outcome")
        _count(self.runs, "Outcome.runs")
        _count(self.reaching, "Outcome.reaching")
        object.__setattr__(self, "last_at", _optional_time(self.last_at, "Outcome.last_at"))
        _flag(self.stale, "Outcome.stale")
        per_change = _entries(self.per_change, PerChange, "Outcome.per_change", lambda p: p.node)
        object.__setattr__(self, "per_change", per_change)


@dataclass(frozen=True, kw_only=True)
class NotOnMap:
    """A changed item that was not placed."""

    name: str
    change_kind: str | None
    keys: tuple[str, ...]
    reason: str
    nearest: tuple[str, ...]

    def __post_init__(self) -> None:
        _identifier(self.name, "NotOnMap.name")
        _optional_word(self.change_kind, CHANGE_KINDS, "NotOnMap.change_kind")
        object.__setattr__(self, "keys", _names(self.keys, "NotOnMap.keys"))
        _word(self.reason, NOT_ON_MAP, "NotOnMap.reason")
        nearest = _sequence(self.nearest, "NotOnMap.nearest")
        for name in nearest:
            _identifier(name, "NotOnMap.nearest")
        object.__setattr__(self, "nearest", nearest)


@dataclass(frozen=True, kw_only=True)
class Walk:
    """What a set of changed items reaches on one map."""

    form: str
    full_id: str | None
    map: str
    environment: str
    input: WalkInput
    min_runs: int
    core_changed_at: datetime | None
    connected: bool
    changed: tuple[ChangedNode, ...]
    downstream: tuple[Downstream, ...]
    path: tuple[PathEdge, ...]
    core: tuple[CoreReach, ...]
    pending: tuple[Pending, ...]
    dead_ends: tuple[str, ...]
    scenarios: tuple[Outcome, ...]
    not_on_map: tuple[NotOnMap, ...]
    cycles: tuple[tuple[str, ...], ...]
    counts: Counts

    def __post_init__(self) -> None:
        _form(self.form, self.full_id, "Walk")
        _hex16(self.map, "Walk.map")
        _identifier(self.environment, "Walk.environment")
        if not isinstance(self.input, WalkInput):
            raise InvalidMap("Walk.input is not a WalkInput")
        if (self.input.unmatched_paths is None) != (self.form == "public"):
            raise InvalidMap("Walk.input holds its unmatched paths in the full form only")
        _count(self.min_runs, "Walk.min_runs", least=1)
        changed_at = _optional_time(self.core_changed_at, "Walk.core_changed_at")
        object.__setattr__(self, "core_changed_at", changed_at)
        _flag(self.connected, "Walk.connected")
        changed = _entries(
            self.changed, ChangedNode, "Walk.changed", lambda c: (c.node, none_first(c.change_kind))
        )
        object.__setattr__(self, "changed", changed)
        downstream = _entries(self.downstream, Downstream, "Walk.downstream", lambda d: d.node)
        object.__setattr__(self, "downstream", downstream)
        path = _entries(
            self.path, PathEdge, "Walk.path", lambda e: (e.dependent, e.dependency, e.relation)
        )
        object.__setattr__(self, "path", path)
        core = _entries(self.core, CoreReach, "Walk.core", lambda c: (c.node, c.how))
        object.__setattr__(self, "core", core)
        pending = _entries(self.pending, Pending, "Walk.pending", lambda p: p.node)
        object.__setattr__(self, "pending", pending)
        object.__setattr__(self, "dead_ends", _node_ids(self.dead_ends, "Walk.dead_ends"))
        scenarios = _entries(self.scenarios, Outcome, "Walk.scenarios", lambda s: s.scenario)
        object.__setattr__(self, "scenarios", scenarios)
        not_on_map = _entries(
            self.not_on_map,
            NotOnMap,
            "Walk.not_on_map",
            lambda n: (n.name, none_first(n.change_kind), n.reason, n.keys, n.nearest),
            unique=False,
        )
        object.__setattr__(self, "not_on_map", not_on_map)
        given = _sequence(self.cycles, "Walk.cycles")
        cycles = [_node_ids(cycle, "Walk.cycles") for cycle in given]
        object.__setattr__(self, "cycles", tuple(sorted(set(cycles))))
        if not isinstance(self.counts, Counts):
            raise InvalidMap("Walk.counts is not a Counts")

    @property
    def id(self) -> str:
        """The id of the text this walk was read from, or of its own `to_json`."""
        return _doc_id(self)


# --- the lists the modules above are handed ------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Versioned:
    """One versioned pair, its source, and every name the node answers to."""

    node: str
    change_kind: str
    source: str
    names: tuple[str, ...]

    def __post_init__(self) -> None:
        _node_id(self.node, "Versioned.node")
        _word(self.change_kind, CHANGE_KINDS, "Versioned.change_kind")
        _identifier(self.source, "Versioned.source")
        object.__setattr__(self, "names", _names(self.names, "Versioned.names"))


@dataclass(frozen=True, kw_only=True)
class PinNode:
    """One entry of `pin_nodes`: a name, a change kind, how the pair is run, and its units."""

    service: str
    kind: str
    how: str
    units: tuple[str, ...]

    def __post_init__(self) -> None:
        _identifier(self.service, "PinNode.service")
        _word(self.kind, CHANGE_KINDS, "PinNode.kind")
        _word(self.how, HOW, "PinNode.how")
        object.__setattr__(self, "units", _names(self.units, "PinNode.units"))


@dataclass(frozen=True, kw_only=True)
class Watched:
    """One entry of `watched_paths`: a name, its repo, and the relative paths whose movement
    changes it, or `whole` and no paths when any movement of the repo does."""

    name: str
    repo: str
    paths: tuple[str, ...]
    whole: bool
    deploys: str

    def __post_init__(self) -> None:
        _identifier(self.name, "Watched.name")
        _repo(self.repo, "Watched.repo")
        object.__setattr__(self, "paths", _texts(self.paths, "Watched.paths"))
        if not all(relative_path(path) for path in self.paths):
            raise InvalidMap("Watched.paths holds something that is not a relative path")
        _flag(self.whole, "Watched.whole")
        if self.whole and self.paths:
            raise InvalidMap("Watched.paths names paths of a repo that is watched whole")
        _word(self.deploys, DEPLOYS, "Watched.deploys")


# --- a document's id ----------------------------------------------------------------------------

#: Set by `_map_json` when it is loaded: the text a map or a walk is written as.
_writers: list[Callable[[Any], str]] = []


def _doc_id(document: Any) -> str:
    held = document.__dict__.get("_read_id")
    if isinstance(held, str):
        return held
    made = document.__dict__.get("_made_id")
    if isinstance(made, str):
        return made
    text = _writers[0](document)
    start = text.index('"id": "') + len('"id": "')
    made = text[start : start + 16]
    object.__setattr__(document, "_made_id", made)
    return made


def carry_id(document: Any, read_id: str) -> None:
    """Make a document read from a text carry that text's id."""
    object.__setattr__(document, "_read_id", read_id)
