"""Evidence beside the declaration: edges from spans and partners, the scenario layer, and
staleness.

Each function takes the map and returns the new map. None reads a trace file, a clock or
anything else: every fact and every time is an argument.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime

from ._map_objects import (
    NODE_KINDS,
    SPAN_COUNT_NAMES,
    Counts,
    Edge,
    InvalidMap,
    Node,
    Origin,
    Reach,
    Row,
    RunReach,
    SpanFacts,
    SystemMap,
    is_hashed,
    name_of,
    pair_allowed,
)
from ._map_setup import _bare
from ._record import is_identifier, is_utc

_SEEN = ("trace", "partner")
_PRODUCER = ("create", "send")
_CONSUMER = ("receive", "process")
EdgeKey = tuple[str, str, str]


def need_map(m: object) -> SystemMap:
    if not isinstance(m, SystemMap):
        raise TypeError("the first argument is not a SystemMap")
    return m


def need_full(m: SystemMap, sentence: str) -> None:
    """Raises `ValueError` with this sentence for a map that is not in the full form."""
    if m.form != "full":
        raise ValueError(sentence)


def need_iterable(value: object, name: str) -> None:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise TypeError(f"{name} is not an iterable")


def need_utc(value: object, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} is not a datetime")
    if not is_utc(value):
        raise ValueError(f"{name} is not a timezone-aware datetime in UTC")


def rebuilt(
    m: SystemMap,
    *,
    nodes: Iterable[Node] | None = None,
    edges: Iterable[Edge] | None = None,
    rows: Iterable[Row] | None = None,
    observes: Sequence[str] | None = None,
    span_counts: Mapping[str, int] | None = None,
    clear_stale: bool = True,
) -> SystemMap:
    """The map with some of its parts replaced and its derived counts worked out again."""
    new_nodes = tuple(m.nodes if nodes is None else nodes)
    new_edges = tuple(m.edges if edges is None else edges)
    if clear_stale:
        new_edges = tuple(e if not e.stale else replace(e, stale=False) for e in new_edges)
    new_rows = tuple(m.rows if rows is None else rows)
    scenarios = {n.name for n in new_nodes if n.kind == "scenario" and "declared" in n.origins}
    counts = {name: getattr(m.counts, name) for name in SPAN_COUNT_NAMES}
    if span_counts is not None:
        counts.update(span_counts)
    return SystemMap(
        form=m.form,
        full_id=m.full_id,
        system=m.system,
        environment=m.environment,
        observes=m.observes if observes is None else tuple(observes),
        nodes=new_nodes,
        edges=new_edges,
        rows=new_rows,
        counts=Counts(
            release_unpinned=m.counts.release_unpinned,
            new_nodes=sum(1 for n in new_nodes if "declared" not in n.origins),
            hashed_names=sum(1 for n in new_nodes if is_hashed(n.name)),
            unlisted_rows=sum(1 for r in new_rows if r.scenario not in scenarios),
            **counts,
        ),
    )


# --- merging ------------------------------------------------------------------------------------


def _earlier(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None or b is None:
        return a if b is None else b
    return min(a, b)


def _later(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None or b is None:
        return a if b is None else b
    return max(a, b)


def _larger(a: int | None, b: int | None) -> int | None:
    if a is None or b is None:
        return a if b is None else b
    return max(a, b)


def _combine(a: Origin, b: Origin) -> Origin:
    """The same origin and source stated twice: the earlier, the later, the larger, and a mark
    only if both carry it."""
    return Origin(
        origin=a.origin,
        source=a.source,
        as_of=_later(a.as_of, b.as_of),
        cited=tuple(dict.fromkeys((a.cited or ()) + (b.cited or ()))),
        cited_count=len(set((a.cited or ()) + (b.cited or ()))),
        count=_larger(a.count, b.count),
        first_seen=_earlier(a.first_seen, b.first_seen),
        last_seen=_later(a.last_seen, b.last_seen),
        named_by_caller=a.named_by_caller and b.named_by_caller,
        through_unnamed=a.through_unnamed and b.through_unnamed,
    )


def _seen_origin(origin: Origin) -> Origin:
    return origin if origin.cited is not None else replace(origin, cited=(), cited_count=0)


def _merged(m: SystemMap, edges: list[Edge], nodes: list[Node]) -> tuple[list[Node], list[Edge]]:
    by_id = {node.id: node for node in m.nodes}
    for node in nodes:
        held = by_id.get(node.id)
        if held is None:
            by_id[node.id] = node
        else:
            by_id[node.id] = replace(held, origins=tuple(set(held.origins) | set(node.origins)))
    by_key: dict[EdgeKey, Edge] = {(e.dependent, e.dependency, e.relation): e for e in m.edges}
    for edge in edges:
        key = (edge.dependent, edge.dependency, edge.relation)
        for end in (edge.dependent, edge.dependency):
            if end not in by_id:
                raise InvalidMap("an edge has an end that is not a node of the map or of nodes")
        kinds = (by_id[edge.dependent].kind, by_id[edge.dependency].kind)
        if not pair_allowed(edge.relation, *kinds):
            raise InvalidMap(
                f"a {edge.relation} edge joins two kinds of node that relation does not join"
            )
        held_edge = by_key.get(key)
        origins = {(o.origin, o.source): o for o in (held_edge.origins if held_edge else ())}
        for origin in edge.origins:
            origin = _seen_origin(origin)
            mine = origins.get((origin.origin, origin.source))
            origins[(origin.origin, origin.source)] = (
                origin if mine is None else _combine(mine, origin)
            )
        if held_edge is None:
            by_key[key] = replace(edge, stale=False, origins=tuple(origins.values()))
        else:
            by_key[key] = replace(held_edge, stale=False, origins=tuple(origins.values()))
    return list(by_id.values()), list(by_key.values())


def merge(m: SystemMap, *, edges: Iterable[Edge], nodes: Iterable[Node]) -> SystemMap:
    """The map with edges and nodes a reader of traces or a partner states added to it.

    Raises `ValueError` for a map that is not in the full form, and `InvalidMap` for a node of
    kind agent that is not the map's own agent.
    """
    need_map(m)
    need_iterable(edges, "edges")
    need_iterable(nodes, "nodes")
    given_edges, given_nodes = list(edges), list(nodes)
    for edge in given_edges:
        if not isinstance(edge, Edge):
            raise TypeError("edges holds something that is not an Edge")
        if any(o.origin not in _SEEN for o in edge.origins):
            raise InvalidMap("merge takes no declared edge: only from_setup makes those")
    for node in given_nodes:
        if not isinstance(node, Node):
            raise TypeError("nodes holds something that is not a Node")
        if any(o not in _SEEN for o in node.origins):
            raise InvalidMap("merge takes no declared node: only from_setup makes those")
    need_full(m, "edges and nodes are merged into the full map; public_map gives its public form")
    new_nodes, new_edges = _merged(m, given_edges, given_nodes)
    return rebuilt(m, nodes=new_nodes, edges=new_edges)


# --- edges from spans ---------------------------------------------------------------------------


def _usable(span: SpanFacts) -> str | None:
    """The span's service name as the map holds it, or `None` when it has no usable one."""
    service = span.service
    if not service or service.startswith("unknown_service"):
        return None
    return name_of(f"{span.namespace}/{service}" if span.namespace else service)


def _is_message(span: SpanFacts) -> bool:
    return (
        bool(span.operation)
        or bool(span.destination)
        or span.span_kind
        in (
            "PRODUCER",
            "CONSUMER",
        )
    )


def _side(span: SpanFacts) -> str | None:
    if span.operation:
        if span.operation in _PRODUCER:
            return "producer"
        if span.operation in _CONSUMER:
            return "consumer"
        return None
    if span.span_kind == "PRODUCER":
        return "producer"
    if span.span_kind == "CONSUMER":
        return "consumer"
    return None


class _Found:
    """The edges one batch of spans gives, before they are placed on nodes."""

    def __init__(self) -> None:
        # (dependent name, its kind when new, dependency name, its kind when new, relation)
        self.stated: dict[tuple[str, str, str, str, str], list[tuple[datetime, bool, bool]]] = {}

    def add(
        self,
        dependent: tuple[str, str],
        dependency: tuple[str, str],
        relation: str,
        at: datetime,
        *,
        by_caller: bool = False,
        bridged: bool = False,
    ) -> None:
        key = (dependent[0], dependent[1], dependency[0], dependency[1], relation)
        self.stated.setdefault(key, []).append((at, by_caller, bridged))


_SPAN_TEXTS = (
    "parent_id", "service", "namespace", "environment", "span_kind", "remote_service",
    "destination", "operation",
)  # fmt: skip


def _span_order(span: SpanFacts) -> tuple[object, ...]:
    """Every field of a span, so that spans are taken in one order whatever order they were given
    in and whatever the process's hash seed. Of two spans with one trace id, span id and start
    time, the first in this order is the one kept, and a field that is missing sorts after one
    that is given, so the span that says more is kept."""
    texts = tuple((getattr(span, name) is None, getattr(span, name) or "") for name in _SPAN_TEXTS)
    return (span.trace_id, span.span_id, span.at, *texts, not span.links, span.links)


def edges_from_spans(
    m: SystemMap, *, spans: Iterable[SpanFacts], origin: str, source: str
) -> SystemMap:
    """The map with the edges a batch of spans shows merged in, and with the six span counts
    replaced by this call's.

    Raises `ValueError` for a map that is not in the full form.
    """
    need_map(m)
    need_iterable(spans, "spans")
    if not isinstance(origin, str) or not isinstance(source, str):
        raise TypeError("origin and source are texts")
    if origin not in _SEEN:
        raise ValueError("origin is not trace or partner")
    if not is_identifier(source):
        raise ValueError("source is not an identifier")
    batch = list(spans)
    if not all(isinstance(span, SpanFacts) for span in batch):
        raise TypeError("spans holds something that is not a SpanFacts")
    need_full(m, "spans are read onto the full map; public_map gives its public form")
    counts = dict.fromkeys(SPAN_COUNT_NAMES, 0)
    here = []
    for span in sorted(set(batch), key=_span_order):
        if span.environment is not None and span.environment != m.environment:
            counts["other_environment"] += 1
        else:
            here.append(span)
    by_id: dict[tuple[str, str], SpanFacts] = {}
    for span in here:
        by_id.setdefault((span.trace_id, span.span_id), span)
    name = {key: _usable(span) for key, span in by_id.items()}
    named_children: set[tuple[str, str]] = set()
    for key, span in by_id.items():
        if span.parent_id is not None and name[key] is not None:
            named_children.add((span.trace_id, span.parent_id))

    # names to nodes: an exact match with a name or an alias among the table names, read from the
    # map given only, so a node this batch makes is never a holder; each node once under a name
    holders: dict[str, list[Node]] = {}
    for node in m.nodes:
        if node.kind not in ("tool", "scenario"):
            for held in dict.fromkeys((node.name, *node.names)):
                holders.setdefault(held, []).append(node)

    def holding(text: str, kind: str) -> list[Node]:
        """The nodes a name is placed on: every node that holds it, except that where a channel
        and a node that is not a channel hold one name, a destination goes to the channels alone
        and a service name to the others alone. Empty when no node of the map holds the name."""
        on = holders.get(text, [])
        by_kind = [node for node in on if (node.kind == "channel") == (kind == "channel")]
        return by_kind or on

    def one_node(one: str, other: str) -> bool:
        """Whether two service names are inside one node: equal, or placed on a node they share.
        Such a pair is traffic within that node. It is decided for the two names before any pair
        of their holders is looked at, and gives no edge, no node and no count."""
        if one == other:
            return True
        theirs = {node.id for node in holding(other, "service")}
        return any(node.id in theirs for node in holding(one, "service"))

    found = _Found()
    paired: set[tuple[str, str]] = set()
    for key, span in by_id.items():
        mine = name[key]
        if mine is None or not _is_message(span) or span.destination or _side(span) != "consumer":
            continue
        ties = [(span.trace_id, span.parent_id)] if span.parent_id is not None else []
        for tie in ties + list(span.links):
            other = by_id.get((tie[0], tie[1] or ""))
            theirs = name.get((tie[0], tie[1] or ""))
            if other is None or theirs is None or one_node(mine, theirs):
                # inside one node, a pair marks neither span as paired: each is counted in
                # no_destination below unless another pair of its gives an edge or is refused
                continue
            if _is_message(other) and not other.destination and _side(other) == "producer":
                found.add((mine, "service"), (theirs, "service"), "fed_by", span.at)
                paired.add(key)
                paired.add((other.trace_id, other.span_id))

    for key, span in by_id.items():
        mine = name[key]
        if mine is None:
            counts["unnamed"] += 1
            continue
        message = _is_message(span)
        if message:
            side = _side(span)
            if span.destination:
                channel = (name_of(span.destination), "channel")
                if side == "producer":
                    found.add(channel, (mine, "service"), "fed_by", span.at)
                elif side == "consumer":
                    found.add((mine, "service"), channel, "consumes", span.at)
                else:
                    counts["message_unsided"] += 1
            elif key not in paired:
                counts["no_destination"] += 1
        else:
            # a call: the nearest named ancestor, in the same trace
            bridged, seen, parent = False, {key}, span.parent_id
            while parent is not None:
                up = (span.trace_id, parent)
                if up in seen or up not in by_id:
                    break
                seen.add(up)
                caller = name[up]
                if caller is not None:
                    if not _is_message(by_id[up]) and not one_node(caller, mine):
                        found.add(
                            (caller, "service"),
                            (mine, "service"),
                            "calls",
                            span.at,
                            bridged=bridged,
                        )
                    break
                bridged = True
                parent = by_id[up].parent_id
        if span.span_kind == "CLIENT" and key not in named_children:
            if span.remote_service and not message:
                remote = name_of(span.remote_service)
                # a remote name of the caller's own node is a call inside it: not in
                # refused_pairs and not in unnamed_remote
                if not one_node(mine, remote):
                    found.add(
                        (mine, "service"), (remote, "service"), "calls", span.at, by_caller=True
                    )
            elif not span.remote_service and not message:
                counts["unnamed_remote"] += 1

    known = {node.id: node for node in m.nodes}
    new_nodes: dict[str, Node] = {}
    new_edges: list[Edge] = []

    def placed(end: tuple[str, str]) -> list[tuple[str, str]]:
        # a name no node of the map holds lands on a node of its own, of the end's kind: two
        # nodes when a service name and a destination share it, made only by an allowed pair
        on = holding(*end)
        if on:
            return [(node.id, node.kind) for node in on]
        return [(f"{end[1]}:{end[0]}", end[1])]

    for (a_name, a_kind, b_name, b_kind, relation), sightings in sorted(found.stated.items()):
        refused = False
        for dependent, dependent_kind in placed((a_name, a_kind)):
            for dependency, dependency_kind in placed((b_name, b_kind)):
                if (
                    dependent == dependency
                    or not pair_allowed(relation, dependent_kind, dependency_kind)
                    or (a_kind == "channel" and dependent_kind != "channel")
                    or (b_kind == "channel" and dependency_kind != "channel")
                ):
                    # a pair whose two ends are one node, of kinds the relation does not allow,
                    # or that puts a destination on a node that is not a channel (producer and
                    # consumer side alike) gives no edge and no node
                    refused = True
                    continue
                for node_id, kind, text in (
                    (dependent, dependent_kind, a_name),
                    (dependency, dependency_kind, b_name),
                ):
                    if node_id in new_nodes:
                        continue
                    if text not in holders:
                        new_nodes[node_id] = _bare(kind, text, code=False, origin=origin)
                    else:
                        # a node the batch names gains the batch's origin
                        new_nodes[node_id] = replace(known[node_id], origins=(origin,))
                new_edges.append(
                    Edge(
                        dependent=dependent,
                        dependency=dependency,
                        relation=relation,
                        released=False,
                        unconfirmed=False,
                        stale=False,
                        origins=(
                            Origin(
                                origin=origin,
                                source=source,
                                as_of=None,
                                cited=(),
                                cited_count=0,
                                count=len(sightings),
                                first_seen=min(s[0] for s in sightings),
                                last_seen=max(s[0] for s in sightings),
                                named_by_caller=all(s[1] for s in sightings),
                                through_unnamed=all(s[2] for s in sightings),
                            ),
                        ),
                    )
                )
        if refused:
            # each sighting is counted once, however many nodes hold a name it gives, and the
            # pairs of holders the relation allows still give their edges
            counts["refused_pairs"] += len(sightings)
    # one batch may state one edge under two names of one node: combine within the batch first
    within: dict[EdgeKey, Edge] = {}
    for edge in new_edges:
        key3 = (edge.dependent, edge.dependency, edge.relation)
        if key3 in within:
            a, b = within[key3].origins[0], edge.origins[0]
            both = replace(_combine(a, b), count=(a.count or 0) + (b.count or 0))
            within[key3] = replace(edge, origins=(both,))
        else:
            within[key3] = edge
    nodes, edges = _merged(m, list(within.values()), list(new_nodes.values()))
    return rebuilt(m, nodes=nodes, edges=edges, span_counts=counts)


# --- the scenario layer -------------------------------------------------------------------------


def run_reach(m: SystemMap, *, scenario: str, at: datetime, tools: Iterable[str]) -> RunReach:
    """One recorded run as the node ids it reached: each tool's node, by name or alias."""
    need_map(m)
    if not isinstance(scenario, str):
        raise TypeError("scenario is not a text")
    need_utc(at, "at")
    need_iterable(tools, "tools")
    held: dict[str, str] = {}
    for node in m.nodes:
        if node.kind == "tool":
            for name in (node.name, *node.names):
                held.setdefault(name, node.id)
    reached = set()
    for tool in tools:
        if not isinstance(tool, str):
            raise TypeError("tools holds something that is not a text")
        reached.add(held.get(tool) or held.get(name_of(tool)) or f"tool:{name_of(tool)}")
    return RunReach(scenario=name_of(scenario), at=at, nodes=frozenset(reached))


def layer(m: SystemMap, *, runs: Iterable[RunReach], observes: Sequence[str]) -> SystemMap:
    """The map with its rows replaced by the rows these runs give, and `observes` set.

    Raises `ValueError` for a map that is not in the full form.
    """
    need_map(m)
    need_iterable(runs, "runs")
    need_iterable(observes, "observes")
    kinds = list(observes)
    for kind in kinds:
        if not isinstance(kind, str):
            raise TypeError("observes holds something that is not a text")
        if kind not in NODE_KINDS:
            raise ValueError("observes holds a word that is not a node kind")
    recorded = list(runs)
    if not all(isinstance(run, RunReach) for run in recorded):
        raise TypeError("runs holds something that is not a RunReach")
    need_full(m, "runs are layered onto the full map; public_map gives its public form")
    grouped: dict[str, list[RunReach]] = {}
    for run in recorded:
        grouped.setdefault(run.scenario, []).append(run)
    rows = []
    for scenario, its in grouped.items():
        signatures: dict[frozenset[str], int] = {}
        for run in its:
            signatures[run.nodes] = signatures.get(run.nodes, 0) + 1
        rows.append(
            Row(
                scenario=scenario,
                runs=len(its),
                since=min(run.at for run in its),
                last_at=max(run.at for run in its),
                reaches=tuple(Reach(nodes=nodes, runs=n) for nodes, n in signatures.items()),
            )
        )
    known = {node.id for node in m.nodes}
    nodes = list(m.nodes)
    for node_id in sorted({n for run in recorded for n in run.nodes} - known):
        if node_id.startswith("tool:"):
            nodes.append(_bare("tool", node_id.split(":", 1)[1], code=False, origin="trace"))
    return rebuilt(m, nodes=nodes, rows=rows, observes=[k for k in NODE_KINDS if k in kinds])


# --- staleness ----------------------------------------------------------------------------------


def mark_stale(
    m: SystemMap,
    *,
    touched: Mapping[str, Iterable[tuple[str, datetime]]],
    changed_at: Mapping[str, datetime],
) -> SystemMap:
    """The map with every edge's `stale` worked out afresh from what was touched and when each
    node last changed.

    Raises `ValueError` for a map that is not in the full form: the public form holds no
    citation to compare.
    """
    need_map(m)
    if not isinstance(touched, Mapping) or not isinstance(changed_at, Mapping):
        raise TypeError("touched and changed_at are mappings")
    latest: dict[tuple[str, str], datetime] = {}
    for repo, pairs in touched.items():
        for entry in pairs:
            path, when = entry
            need_utc(when, "a time in touched")
            if (repo, path) not in latest or when > latest[(repo, path)]:
                latest[(repo, path)] = when
    for when in changed_at.values():
        need_utc(when, "a time in changed_at")
    need_full(m, "staleness is worked out on the full map; public_map gives its public form")

    def stale(edge: Edge, origin: Origin) -> bool:
        if origin.origin == "declared":
            if origin.as_of is None:
                return False
            return any(
                (c.repo, c.path) in latest and latest[(c.repo, c.path)] > origin.as_of
                for c in origin.cited or ()
            )
        if origin.last_seen is None:
            return False
        return any(
            end in changed_at and origin.last_seen < changed_at[end]
            for end in (edge.dependent, edge.dependency)
        )

    edges = [
        replace(edge, stale=all(stale(edge, origin) for origin in edge.origins)) for edge in m.edges
    ]
    return rebuilt(m, edges=edges, clear_stale=False)


def table_names(m: SystemMap) -> dict[str, list[Node]]:
    """Every name and alias of every node other than a scenario, with the nodes that hold it."""
    out: dict[str, list[Node]] = {}
    for node in m.nodes:
        if node.kind != "scenario":
            for name in dict.fromkeys((node.name, *node.names)):
                out.setdefault(name, []).append(node)
    return out
