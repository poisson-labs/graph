"""What may leave the customer's side: the public form of a map and of a walk, and the receipt.

The public form keeps a name only when a person wrote it into the confirmed declaration and it
meets the setup file's name rule. Every other name is replaced by its hash, wherever it appears.
An origin's source is not a name of the map: it is written as it is when it meets the name rule,
and as its hash otherwise, and it makes no name declared. The receipt holds ids, change keys and
counts, and no name of any kind; its ids and counts are the full walk's and the full map's,
whichever form the pair it is made from is in.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from ._map_evidence import need_map, table_names
from ._map_json import counts_doc, seal
from ._map_objects import (
    OUTCOMES,
    RECEIPT_FORMAT,
    STATUSES,
    InvalidMap,
    Reach,
    SystemMap,
    Walk,
    hashed,
    is_hashed,
    is_plain,
)

Namer = Callable[[str], str]

_NAME_BESIDE_ITS_HASH = (
    "a name and its own hash are both on the map, and the public form would write the two as "
    "one name"
)


def check_pair(m: SystemMap, *, walk: Walk) -> None:
    """Raises `InvalidMap` unless the walk was made on this map: its `map` is the map's id, and
    the two have one form and one environment."""
    need_map(m)
    if not isinstance(walk, Walk):
        raise TypeError("walk is not a Walk")
    if walk.map != m.id:
        raise InvalidMap("the walk was not made on this map: its map is not the map's id")
    if walk.form != m.form:
        raise InvalidMap("the walk and the map are not in one form")
    if walk.environment != m.environment:
        raise InvalidMap("the walk and the map are not of one environment")


def _namer(m: SystemMap) -> Namer:
    """How the public form writes a name of this full map."""
    declared = {m.system, m.environment}
    for node in m.nodes:
        if "declared" in node.origins:
            declared.update((node.name, *node.names))

    def public(name: str) -> str:
        if is_hashed(name) or (name in declared and is_plain(name)):
            return name
        return hashed(name)

    return public


def _source(source: str) -> str:
    """How the public form writes an origin's source: a plain word as it was written."""
    return source if is_plain(source) or is_hashed(source) else hashed(source)


def _need_no_name_beside_its_hash(m: SystemMap, public: Namer) -> None:
    """Raises `InvalidMap` when the map holds a name the public form writes as its hash and
    holds that hash as a name too: the two would be written as one name."""
    held = {m.system, m.environment}
    for node in m.nodes:
        held.update((node.name, *node.names))
    held.update(row.scenario for row in m.rows)
    given_as_hashes = {name for name in held if is_hashed(name)}
    # a unit is written as it is unless it is a node's name, so only one shaped like a hash counts
    given_as_hashes.update(
        node.unit for node in m.nodes if node.unit is not None and is_hashed(node.unit)
    )
    if any(public(name) in given_as_hashes for name in held - given_as_hashes):
        raise InvalidMap(_NAME_BESIDE_ITS_HASH)


def _need_no_unplaced_item_on_a_public_name(w: Walk, m: SystemMap, public: Namer) -> None:
    """Raises `InvalidMap` when an item the walk placed on no node would be written with a name
    and an environment that the public map holds: beside the public map it would read as placed,
    and the two receipts would count it differently."""
    holders = table_names(m)
    public_names = {public(name) for name in holders}
    for item in w.input.items:
        placed = (
            item.environment is None or item.environment == m.environment
        ) and item.name in holders
        if (
            not placed
            and (item.environment is None or public(item.environment) == public(m.environment))
            and public(item.name) in public_names
        ):
            raise InvalidMap(_NAME_BESIDE_ITS_HASH)


def _node_id(node_id: str, public: Namer) -> str:
    kind, name = node_id.split(":", 1)
    return f"{kind}:{public(name)}"


def public_map(m: SystemMap) -> SystemMap:
    """The map in its public form: no repo, path, file, config key or citation, and every name
    that is not both declared and plain replaced by its hash.

    Raises `InvalidMap` for a map that holds a name the public form replaces by its hash and
    holds that hash as a name too.
    """
    need_map(m)
    if m.form == "public":
        return m
    public = _namer(m)
    _need_no_name_beside_its_hash(m, public)
    node_names = {name for node in m.nodes for name in (node.name, *node.names)}

    def unit(value: str | None) -> str | None:
        if value is None:
            return None
        if value in node_names:
            return public(value)
        return value if is_plain(value) or is_hashed(value) else hashed(value)

    nodes = [
        replace(
            node,
            id=_node_id(node.id, public),
            name=public(node.name),
            names=tuple(public(name) for name in node.names),
            repo=None,
            paths=None,
            unit=unit(node.unit),
            versions=tuple(replace(v, files=None, key=None) for v in node.versions),
        )
        for node in m.nodes
    ]
    edges = [
        replace(
            edge,
            dependent=_node_id(edge.dependent, public),
            dependency=_node_id(edge.dependency, public),
            origins=tuple(replace(o, source=_source(o.source), cited=None) for o in edge.origins),
        )
        for edge in m.edges
    ]
    rows = [
        replace(
            row,
            scenario=public(row.scenario),
            reaches=tuple(
                Reach(nodes=frozenset(_node_id(n, public) for n in reach.nodes), runs=reach.runs)
                for reach in row.reaches
            ),
        )
        for row in m.rows
    ]
    return SystemMap(
        form="public",
        full_id=m.id,
        system=public(m.system),
        environment=public(m.environment),
        observes=m.observes,
        nodes=tuple(nodes),
        edges=tuple(edges),
        rows=tuple(rows),
        # a derived count is a function of the map it is on: this map names more nodes by a hash
        counts=replace(m.counts, hashed_names=sum(1 for node in nodes if is_hashed(node.name))),
    )


def public_walk(w: Walk, *, m: SystemMap) -> Walk:
    """The walk in its public form, beside the public form of its map.

    Raises `InvalidMap` for a map `public_map` refuses, and for a walk that holds an item on no
    node whose public name is a name the public map holds.
    """
    if not isinstance(w, Walk):
        raise TypeError("the first argument is not a Walk")
    check_pair(m, walk=w)
    if w.form == "public":
        return w
    public = _namer(m)
    public_form = public_map(m)
    _need_no_unplaced_item_on_a_public_name(w, m, public)

    def ids(values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_node_id(value, public) for value in values)

    return Walk(
        form="public",
        full_id=w.id,
        map=public_form.id,
        environment=public(w.environment),
        input=replace(
            w.input,
            items=tuple(
                replace(
                    item,
                    name=public(item.name),
                    environment=None if item.environment is None else public(item.environment),
                )
                for item in w.input.items
            ),
            unmatched_paths=None,
        ),
        min_runs=w.min_runs,
        core_changed_at=w.core_changed_at,
        connected=w.connected,
        changed=tuple(
            replace(c, node=_node_id(c.node, public), folded_into=ids(c.folded_into))
            for c in w.changed
        ),
        downstream=tuple(
            replace(
                d,
                node=_node_id(d.node, public),
                reached_from=ids(d.reached_from),
                via=ids(d.via),
            )
            for d in w.downstream
        ),
        path=tuple(
            replace(
                e,
                dependent=_node_id(e.dependent, public),
                dependency=_node_id(e.dependency, public),
                serves=ids(e.serves),
            )
            for e in w.path
        ),
        core=tuple(replace(c, node=_node_id(c.node, public)) for c in w.core),
        pending=tuple(
            replace(p, node=_node_id(p.node, public), waits_on=ids(p.waits_on)) for p in w.pending
        ),
        dead_ends=ids(w.dead_ends),
        scenarios=tuple(
            replace(
                s,
                scenario=public(s.scenario),
                per_change=tuple(replace(p, node=_node_id(p.node, public)) for p in s.per_change),
            )
            for s in w.scenarios
        ),
        not_on_map=tuple(
            replace(n, name=public(n.name), nearest=tuple(public(x) for x in n.nearest))
            for n in w.not_on_map
        ),
        cycles=tuple(ids(cycle) for cycle in w.cycles),
        # the walk's counts are the full walk's: the public form leaves them as they are
        counts=w.counts,
    )


def receipt(w: Walk, *, m: SystemMap) -> str:
    """The receipt of a walk: ids, change keys and counts, and no name of any kind. Made from a
    public walk beside its public map, it names the full walk and the full map and carries the
    full map's counts, as the receipt of the full pair does."""
    if not isinstance(w, Walk):
        raise TypeError("the first argument is not a Walk")
    check_pair(m, walk=w)
    holders = table_names(m)
    unplaced = sum(
        1
        for item in w.input.items
        if (item.environment is not None and item.environment != m.environment)
        or item.name not in holders
    )
    status_of = {c.node: c.status for c in w.changed}
    document = {
        "schema": RECEIPT_FORMAT,
        "id": "",
        "walk": w.full_id or w.id,
        "map": m.full_id or m.id,
        "change_set": w.input.change_set,
        "door": w.input.door,
        "keys": sorted({key for item in w.input.items for key in item.keys}),
        "connected": w.connected,
        "statuses": {
            status: sum(1 for held in status_of.values() if held == status) for status in STATUSES
        },
        "not_on_map": unplaced,
        "outcomes": {
            outcome: sum(1 for s in w.scenarios if s.outcome == outcome) for outcome in OUTCOMES
        },
        "nodes": len(m.nodes),
        "edges": len(m.edges),
        "scenarios": len(m.rows),
        # the walk carries its full map's counts in both forms
        "counts": {**counts_doc(w.counts), "unmatched_count": w.input.unmatched_count},
    }
    return seal(document)
