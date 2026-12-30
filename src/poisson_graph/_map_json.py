"""The graph export: a map and a walk as one line of JSON each, and the reader.

A document's id is over its text. It is the first 16 hexadecimal characters of the SHA-256 of
the document's UTF-8 bytes with those 16 characters removed. The reader checks it on the text as
it was read, so a document that carries a key this version does not know still verifies.

A refusal names the key that was wrong and never shows a value, but for a word of a closed list
that is itself shaped like an identifier.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from . import _map_objects as _objects
from ._map_objects import (
    COUNT_NAMES,
    MAP_FORMAT,
    WALK_FORMAT,
    Changed,
    ChangedNode,
    Citation,
    CoreReach,
    Counts,
    Downstream,
    Edge,
    InvalidMap,
    Node,
    NotOnMap,
    Origin,
    Outcome,
    PathEdge,
    Pending,
    PerChange,
    Reach,
    Row,
    SystemMap,
    Version,
    Walk,
    WalkInput,
    carry_id,
    time_text,
)
from ._record import NewerFormat

_MAJOR = 1
_SCHEMA = re.compile(r"(poisson\.system_map|poisson\.walk)/(0|[1-9][0-9]{0,8})")
_BEGINS = re.compile(r'\{"schema": "([^"\\]*)", "id": "([0-9a-f]{16})", ')
_ID_AT = '"id": "'


# --- writing ------------------------------------------------------------------------------------


def seal(document: dict[str, Any]) -> str:
    """The document as its text, with its id written in. The document's first key is `schema`
    and its second `id`."""
    blank = json.dumps({**document, "id": ""}, ensure_ascii=True, allow_nan=False)
    start = blank.index(_ID_AT) + len(_ID_AT)
    return blank[:start] + text_id(blank) + blank[start:]


def text_id(blank: str) -> str:
    """The id of a text whose id is not yet written in."""
    return hashlib.sha256(blank.encode("utf-8")).hexdigest()[:16]


def _when(moment: datetime | None) -> str | None:
    return None if moment is None else time_text(moment)


def _version_doc(version: Version, public: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "change_kind": version.change_kind,
        "source": version.source,
        "deploys": version.deploys,
    }
    if not public:
        out["files"] = list(version.files or ())
    out["read"] = version.read
    if not public:
        out["key"] = version.key
    out["how"] = version.how
    return out


def _node_doc(node: Node, public: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": node.id,
        "kind": node.kind,
        "name": node.name,
        "names": list(node.names),
        "code": node.code,
        "core": node.core,
        "role": node.role,
    }
    if not public:
        out["repo"] = node.repo
        out["paths"] = list(node.paths or ())
    out["form"] = node.form
    out["unit"] = node.unit
    out["versions"] = [_version_doc(version, public) for version in node.versions]
    out["origins"] = list(node.origins)
    return out


def _origin_doc(origin: Origin, public: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "origin": origin.origin,
        "source": origin.source,
        "as_of": _when(origin.as_of),
    }
    if not public:
        out["cited"] = [{"end": c.end, "at": c._at} for c in origin.cited or ()]
    out["cited_count"] = origin.cited_count
    out["count"] = origin.count
    out["first_seen"] = _when(origin.first_seen)
    out["last_seen"] = _when(origin.last_seen)
    out["named_by_caller"] = origin.named_by_caller
    out["through_unnamed"] = origin.through_unnamed
    return out


def _edge_doc(edge: Edge, public: bool) -> dict[str, Any]:
    return {
        "dependent": edge.dependent,
        "dependency": edge.dependency,
        "relation": edge.relation,
        "class": edge.cls,
        "released": edge.released,
        "unconfirmed": edge.unconfirmed,
        "stale": edge.stale,
        "origins": [_origin_doc(origin, public) for origin in edge.origins],
    }


def _row_doc(row: Row) -> dict[str, Any]:
    return {
        "scenario": row.scenario,
        "runs": row.runs,
        "since": _when(row.since),
        "last_at": _when(row.last_at),
        "reaches": [{"nodes": sorted(reach.nodes), "runs": reach.runs} for reach in row.reaches],
    }


def counts_doc(counts: Counts) -> dict[str, Any]:
    return {name: getattr(counts, name) for name in COUNT_NAMES}


def map_doc(m: SystemMap) -> dict[str, Any]:
    """The map as the plain document of the export, its id left blank."""
    public = m.form == "public"
    return {
        "schema": MAP_FORMAT,
        "id": "",
        "form": m.form,
        "full_id": m.full_id,
        "system": m.system,
        "environment": m.environment,
        "observes": list(m.observes),
        "nodes": [_node_doc(node, public) for node in m.nodes],
        "edges": [_edge_doc(edge, public) for edge in m.edges],
        "scenarios": [_row_doc(row) for row in m.rows],
        "counts": counts_doc(m.counts),
    }


def _item_doc(item: Changed) -> dict[str, Any]:
    return {
        "name": item.name,
        "change_kind": item.change_kind,
        "environment": item.environment,
        "keys": list(item.keys),
        "events": list(item.events),
    }


def _input_doc(given: WalkInput, public: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "door": given.door,
        "change_set": given.change_set,
        "declaration_changed": given.declaration_changed,
        "items": [_item_doc(item) for item in given.items],
    }
    if not public:
        out["unmatched_paths"] = list(given.unmatched_paths or ())
    out["unmatched_count"] = given.unmatched_count
    return out


def walk_doc(w: Walk) -> dict[str, Any]:
    """The walk as the plain document of the export, its id left blank."""
    return {
        "schema": WALK_FORMAT,
        "id": "",
        "form": w.form,
        "full_id": w.full_id,
        "map": w.map,
        "environment": w.environment,
        "input": _input_doc(w.input, w.form == "public"),
        "min_runs": w.min_runs,
        "core_changed_at": _when(w.core_changed_at),
        "connected": w.connected,
        "changed": [
            {
                "node": c.node,
                "change_kind": c.change_kind,
                "keys": list(c.keys),
                "kind_status": c.kind_status,
                "status": c.status,
                "async_only": c.async_only,
                "folded_into": list(c.folded_into),
            }
            for c in w.changed
        ],
        "downstream": [
            {
                "node": d.node,
                "reached_from": list(d.reached_from),
                "through_async": d.through_async,
                "via": list(d.via),
                "through_stale": d.through_stale,
            }
            for d in w.downstream
        ],
        "path": [
            {
                "dependent": e.dependent,
                "dependency": e.dependency,
                "relation": e.relation,
                "serves": list(e.serves),
            }
            for e in w.path
        ],
        "core": [{"node": c.node, "harness": c.harness, "how": c.how} for c in w.core],
        "pending": [{"node": p.node, "waits_on": list(p.waits_on)} for p in w.pending],
        "dead_ends": list(w.dead_ends),
        "scenarios": [
            {
                "scenario": s.scenario,
                "outcome": s.outcome,
                "reason": s.reason,
                "runs": s.runs,
                "reaching": s.reaching,
                "last_at": _when(s.last_at),
                "stale": s.stale,
                "per_change": [
                    {
                        "node": p.node,
                        "outcome": p.outcome,
                        "reason": p.reason,
                        "reaching": p.reaching,
                    }
                    for p in s.per_change
                ],
            }
            for s in w.scenarios
        ],
        "not_on_map": [
            {
                "name": n.name,
                "change_kind": n.change_kind,
                "keys": list(n.keys),
                "reason": n.reason,
                "nearest": list(n.nearest),
            }
            for n in w.not_on_map
        ],
        "cycles": [list(cycle) for cycle in w.cycles],
        "counts": counts_doc(w.counts),
    }


def to_json(doc: SystemMap | Walk) -> str:
    """The map or the walk as one line of JSON, the same bytes for equal documents. The id
    written is the id of the bytes written."""
    if isinstance(doc, SystemMap):
        return seal(map_doc(doc))
    if isinstance(doc, Walk):
        return seal(walk_doc(doc))
    raise TypeError("to_json takes a SystemMap or a Walk")


_objects._writers.append(to_json)


# --- reading ------------------------------------------------------------------------------------


def _object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidMap(f"{where} is not an object")
    return value


def _get(holder: dict[str, Any], key: str, where: str) -> Any:
    if key not in holder:
        raise InvalidMap(f"{where} has no {key}")
    return holder[key]


def _list(holder: dict[str, Any], key: str, where: str) -> list[Any]:
    value = _get(holder, key, where)
    if not isinstance(value, list):
        raise InvalidMap(f"{where}.{key} is not a list")
    return value


def _texts(holder: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = _list(holder, key, where)
    if not all(isinstance(entry, str) for entry in value):
        raise InvalidMap(f"{where}.{key} holds something that is not a text")
    return tuple(value)


def _objects_of(holder: dict[str, Any], key: str, where: str) -> list[dict[str, Any]]:
    return [_object(entry, f"an entry of {where}.{key}") for entry in _list(holder, key, where)]


def _moment(holder: dict[str, Any], key: str, where: str) -> datetime | None:
    value = _get(holder, key, where)
    if value is None:
        return None
    if not isinstance(value, str) or not value.endswith("Z"):
        raise InvalidMap(f"{where}.{key} is not a time in UTC written with a Z")
    try:
        read = datetime.fromisoformat(value[:-1])
    except ValueError:
        raise InvalidMap(f"{where}.{key} is not a time in UTC written with a Z") from None
    if read.tzinfo is not None:
        raise InvalidMap(f"{where}.{key} is not a time in UTC written with a Z")
    return read.replace(tzinfo=UTC)


def _citation(entry: dict[str, Any], where: str) -> Citation:
    at = _get(entry, "at", where)
    end = _get(entry, "end", where)
    if not isinstance(at, str) or at.count(":") < 2:
        raise InvalidMap(f"{where}.at is not repo:path:line")
    repo, rest = at.split(":", 1)
    path, line = rest.rsplit(":", 1)
    if not line.isascii() or not line.isdigit():
        raise InvalidMap(f"{where}.at is not repo:path:line")
    try:
        number = int(line)
    except ValueError:  # more digits than Python reads
        raise InvalidMap(f"{where}.at is not repo:path:line") from None
    return Citation(repo=repo, path=path, line=number, end=end)


def _read_version(entry: dict[str, Any], public: bool) -> Version:
    where = "a version"
    return Version(
        change_kind=_get(entry, "change_kind", where),
        source=_get(entry, "source", where),
        deploys=_get(entry, "deploys", where),
        files=None if public else _texts(entry, "files", where),
        read=_get(entry, "read", where),
        key=None if public else _get(entry, "key", where),
        how=_get(entry, "how", where),
    )


def _read_node(entry: dict[str, Any], public: bool) -> Node:
    where = "a node"
    return Node(
        id=_get(entry, "id", where),
        kind=_get(entry, "kind", where),
        name=_get(entry, "name", where),
        names=_texts(entry, "names", where),
        code=_get(entry, "code", where),
        core=_get(entry, "core", where),
        role=_get(entry, "role", where),
        repo=None if public else _get(entry, "repo", where),
        paths=None if public else _texts(entry, "paths", where),
        form=_get(entry, "form", where),
        unit=_get(entry, "unit", where),
        versions=tuple(
            _read_version(version, public) for version in _objects_of(entry, "versions", where)
        ),
        origins=_texts(entry, "origins", where),
    )


def _read_origin(entry: dict[str, Any], public: bool) -> Origin:
    where = "an origin"
    cited = None
    if not public:
        cited = tuple(_citation(c, "a citation") for c in _objects_of(entry, "cited", where))
    return Origin(
        origin=_get(entry, "origin", where),
        source=_get(entry, "source", where),
        as_of=_moment(entry, "as_of", where),
        cited=cited,
        cited_count=_get(entry, "cited_count", where),
        count=_get(entry, "count", where),
        first_seen=_moment(entry, "first_seen", where),
        last_seen=_moment(entry, "last_seen", where),
        named_by_caller=_get(entry, "named_by_caller", where),
        through_unnamed=_get(entry, "through_unnamed", where),
    )


def _read_edge(entry: dict[str, Any], public: bool) -> Edge:
    where = "an edge"
    relation = _get(entry, "relation", where)
    edge = Edge(
        dependent=_get(entry, "dependent", where),
        dependency=_get(entry, "dependency", where),
        relation=relation,
        released=_get(entry, "released", where),
        unconfirmed=_get(entry, "unconfirmed", where),
        stale=_get(entry, "stale", where),
        origins=tuple(_read_origin(o, public) for o in _objects_of(entry, "origins", where)),
    )
    if _get(entry, "class", where) != edge.cls:
        raise InvalidMap("an edge's class is not its relation's")
    return edge


def _read_row(entry: dict[str, Any]) -> Row:
    where = "a scenario's row"
    reaches = []
    for reach in _objects_of(entry, "reaches", where):
        reaches.append(
            Reach(
                nodes=frozenset(_texts(reach, "nodes", "a reach")),
                runs=_get(reach, "runs", "a reach"),
            )
        )
    return Row(
        scenario=_get(entry, "scenario", where),
        runs=_get(entry, "runs", where),
        since=_moment(entry, "since", where),
        last_at=_moment(entry, "last_at", where),
        reaches=tuple(reaches),
    )


def _read_counts(holder: dict[str, Any], where: str) -> Counts:
    counts = _object(_get(holder, "counts", where), f"{where}.counts")
    return Counts(**{name: _get(counts, name, "counts") for name in COUNT_NAMES})


def _read_map(document: dict[str, Any]) -> SystemMap:
    where = "the map"
    form = _get(document, "form", where)
    public = form == "public"
    return SystemMap(
        form=form,
        full_id=_get(document, "full_id", where),
        system=_get(document, "system", where),
        environment=_get(document, "environment", where),
        observes=_texts(document, "observes", where),
        nodes=tuple(_read_node(n, public) for n in _objects_of(document, "nodes", where)),
        edges=tuple(_read_edge(e, public) for e in _objects_of(document, "edges", where)),
        rows=tuple(_read_row(r) for r in _objects_of(document, "scenarios", where)),
        counts=_read_counts(document, where),
    )


def _read_input(entry: dict[str, Any], public: bool) -> WalkInput:
    where = "the input"
    items = []
    for item in _objects_of(entry, "items", where):
        items.append(
            Changed(
                name=_get(item, "name", "an item"),
                change_kind=_get(item, "change_kind", "an item"),
                environment=_get(item, "environment", "an item"),
                keys=_texts(item, "keys", "an item"),
                events=_texts(item, "events", "an item"),
            )
        )
    return WalkInput(
        door=_get(entry, "door", where),
        change_set=_get(entry, "change_set", where),
        declaration_changed=_get(entry, "declaration_changed", where),
        items=tuple(items),
        unmatched_paths=None if public else _texts(entry, "unmatched_paths", where),
        unmatched_count=_get(entry, "unmatched_count", where),
    )


def _read_walk(document: dict[str, Any]) -> Walk:
    where = "the walk"
    form = _get(document, "form", where)
    public = form == "public"
    scenarios = []
    for s in _objects_of(document, "scenarios", where):
        at = "a scenario"
        scenarios.append(
            Outcome(
                scenario=_get(s, "scenario", at),
                outcome=_get(s, "outcome", at),
                reason=_get(s, "reason", at),
                runs=_get(s, "runs", at),
                reaching=_get(s, "reaching", at),
                last_at=_moment(s, "last_at", at),
                stale=_get(s, "stale", at),
                per_change=tuple(
                    PerChange(
                        node=_get(p, "node", "a per_change entry"),
                        outcome=_get(p, "outcome", "a per_change entry"),
                        reason=_get(p, "reason", "a per_change entry"),
                        reaching=_get(p, "reaching", "a per_change entry"),
                    )
                    for p in _objects_of(s, "per_change", at)
                ),
            )
        )
    cycles = []
    for cycle in _list(document, "cycles", where):
        if not isinstance(cycle, list) or not all(isinstance(n, str) for n in cycle):
            raise InvalidMap("the walk.cycles holds something that is not a list of node ids")
        cycles.append(tuple(cycle))
    return Walk(
        form=form,
        full_id=_get(document, "full_id", where),
        map=_get(document, "map", where),
        environment=_get(document, "environment", where),
        input=_read_input(_object(_get(document, "input", where), "the input"), public),
        min_runs=_get(document, "min_runs", where),
        core_changed_at=_moment(document, "core_changed_at", where),
        connected=_get(document, "connected", where),
        changed=tuple(
            ChangedNode(
                node=_get(c, "node", "a changed node"),
                change_kind=_get(c, "change_kind", "a changed node"),
                keys=_texts(c, "keys", "a changed node"),
                kind_status=_get(c, "kind_status", "a changed node"),
                status=_get(c, "status", "a changed node"),
                async_only=_get(c, "async_only", "a changed node"),
                folded_into=_texts(c, "folded_into", "a changed node"),
            )
            for c in _objects_of(document, "changed", where)
        ),
        downstream=tuple(
            Downstream(
                node=_get(d, "node", "a downstream node"),
                reached_from=_texts(d, "reached_from", "a downstream node"),
                through_async=_get(d, "through_async", "a downstream node"),
                via=_texts(d, "via", "a downstream node"),
                through_stale=_get(d, "through_stale", "a downstream node"),
            )
            for d in _objects_of(document, "downstream", where)
        ),
        path=tuple(
            PathEdge(
                dependent=_get(e, "dependent", "a path edge"),
                dependency=_get(e, "dependency", "a path edge"),
                relation=_get(e, "relation", "a path edge"),
                serves=_texts(e, "serves", "a path edge"),
            )
            for e in _objects_of(document, "path", where)
        ),
        core=tuple(
            CoreReach(
                node=_get(c, "node", "a core entry"),
                harness=_get(c, "harness", "a core entry"),
                how=_get(c, "how", "a core entry"),
            )
            for c in _objects_of(document, "core", where)
        ),
        pending=tuple(
            Pending(
                node=_get(p, "node", "a pending entry"),
                waits_on=_texts(p, "waits_on", "a pending entry"),
            )
            for p in _objects_of(document, "pending", where)
        ),
        dead_ends=_texts(document, "dead_ends", where),
        scenarios=tuple(scenarios),
        not_on_map=tuple(
            NotOnMap(
                name=_get(n, "name", "a not_on_map entry"),
                change_kind=_get(n, "change_kind", "a not_on_map entry"),
                keys=_texts(n, "keys", "a not_on_map entry"),
                reason=_get(n, "reason", "a not_on_map entry"),
                nearest=_texts(n, "nearest", "a not_on_map entry"),
            )
            for n in _objects_of(document, "not_on_map", where)
        ),
        cycles=tuple(cycles),
        counts=_read_counts(document, where),
    )


def from_json(text: str) -> SystemMap | Walk:
    """Read a map or a walk. The id is checked on the text as it was read, and the object given
    carries it. Raises `InvalidMap` when the text is refused and `NewerFormat` when it is written
    in a major version this reader does not know."""
    if not isinstance(text, str):
        raise TypeError("from_json takes a text")
    try:
        document = json.loads(text)
    except (ValueError, RecursionError):
        raise InvalidMap("the text is not JSON") from None
    document = _object(document, "the document")
    schema = document.get("schema")
    matched = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if matched is None:
        raise InvalidMap("schema is not poisson.system_map/<n> or poisson.walk/<n>")
    family, major = matched.group(1), int(matched.group(2))
    if major > _MAJOR:
        raise NewerFormat(
            f"the document is written in format {family}/{major}, "
            f"and this reader knows {family}/{_MAJOR}"
        )
    if major != _MAJOR:
        raise InvalidMap(f"schema is not {family}/{_MAJOR}")
    begins = _BEGINS.match(text)
    if begins is None or begins.group(1) != schema:
        raise InvalidMap("the text does not begin with its schema and a 16-character id")
    start = begins.start(2)
    if text_id(text[:start] + text[start + 16 :]) != begins.group(2):
        raise InvalidMap("id is not the id of the text")
    try:
        read: SystemMap | Walk
        read = _read_map(document) if family == "poisson.system_map" else _read_walk(document)
    except TypeError:
        raise InvalidMap("the document holds a value of the wrong type") from None
    carry_id(read, begins.group(2))
    return read
