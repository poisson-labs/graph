"""What the modules above are handed: every versioned pair, the pairs a measurement missed, the
nodes to pin, and the paths to watch."""

from __future__ import annotations

from collections.abc import Iterable

from ._map_evidence import need_iterable, need_map
from ._map_objects import Node, PinNode, SystemMap, Versioned, Watched
from ._map_setup import PRIMARY
from ._sets_objects import Measured


def versioned(m: SystemMap) -> tuple[Versioned, ...]:
    """Every versioned pair, by node id then change kind, with its source and every name the
    node answers to."""
    need_map(m)
    return tuple(
        Versioned(
            node=node.id,
            change_kind=version.change_kind,
            source=version.source,
            names=(node.name, *node.names),
        )
        for node in m.nodes
        for version in node.versions
    )


def _measured(measured: Iterable[Measured]) -> list[Measured]:
    need_iterable(measured, "measured")
    records = list(measured)
    if not all(isinstance(record, Measured) for record in records):
        raise TypeError("measured holds something that is not a Measured")
    return records


def missing(m: SystemMap, *, measured: Iterable[Measured]) -> tuple[tuple[str, str], ...]:
    """The versioned pairs no measured record covers, as (node id, change kind)."""
    need_map(m)
    covered = {(record.service, record.kind) for record in _measured(measured)}
    return tuple(
        (node.id, version.change_kind)
        for node in m.nodes
        for version in node.versions
        if not any((name, version.change_kind) in covered for name in (node.name, *node.names))
    )


def _units(m: SystemMap) -> dict[str, tuple[str, ...]]:
    """The units each node's pairs run in, for the kinds whose units come from the edges or the
    node's own unit."""
    by_id = {node.id: node for node in m.nodes}
    users: dict[str, set[str]] = {}
    readers: dict[str, set[str]] = {}
    for edge in m.edges:
        if edge.relation == "uses" and not edge.released:
            users.setdefault(edge.dependency, set()).add(edge.dependent)
        if edge.relation == "reads":
            readers.setdefault(edge.dependency, set()).add(edge.dependent)
    # the agent of a file with no agent table runs in a unit named as it is
    agent_units = [n.unit or n.name for n in m.nodes if n.kind == "agent"]
    out: dict[str, tuple[str, ...]] = {}
    for node in m.nodes:
        units: set[str | None] = set()
        if node.kind == "shared":
            seen: set[str] = set()
            queue = [node.id]
            while queue:
                for user in users.get(queue.pop(), ()):
                    if user not in seen:
                        seen.add(user)
                        if by_id[user].kind == "shared":
                            queue.append(user)
                        else:
                            units.add(by_id[user].unit)
        elif node.kind == "prompt":
            # a reader seen only in traces has no unit, so the prompt runs as one nothing reads
            held = {by_id[r].unit for r in readers.get(node.id, ())} - {None}
            units = held or set(agent_units)
        elif node.kind in ("agent", "service", "job", "model"):
            units = {node.unit}
        out[node.id] = tuple(sorted(u for u in units if u is not None))
    return out


def pin_nodes(m: SystemMap, *, measured: Iterable[Measured]) -> tuple[PinNode, ...]:
    """The nodes to pin: one entry per versioned pair under the name its measurement
    carries, an `outside` entry for a node with no pair, and nothing for a harness node."""
    need_map(m)
    records = _measured(measured)
    units = _units(m)
    out = []
    for node in m.nodes:
        if node.kind in ("tool", "scenario") or node.role == "harness":
            continue
        if not node.versions:
            kind = PRIMARY[node.kind] or "config"
            out.append(PinNode(service=node.name, kind=kind, how="outside", units=()))
            continue
        names = (node.name, *node.names)
        for version in node.versions:
            under = sorted(
                {r.service for r in records if r.kind == version.change_kind and r.service in names}
            ) or [node.name]
            held = units[node.id]
            if version.how == "outside" or (
                node.kind in ("service", "job") and version.change_kind == "flag"
            ):
                held = ()
            for service in under:
                out.append(
                    PinNode(service=service, kind=version.change_kind, how=version.how, units=held)
                )
    return tuple(sorted(out, key=lambda p: (p.service, p.kind, p.how, p.units)))


def _deploys(node: Node) -> str:
    primary = PRIMARY[node.kind]
    for version in node.versions:
        if version.change_kind == primary:
            return version.deploys or ("branch" if version.source == "git" else "recorded")
    return "recorded"


def watched_paths(m: SystemMap) -> tuple[Watched, ...]:
    """One entry for every agent, service, job and shared node with a repo: its own paths and
    those of every same-repo shared node it uses."""
    need_map(m)
    by_id = {node.id: node for node in m.nodes}
    uses: dict[str, set[str]] = {}
    for edge in m.edges:
        if edge.relation == "uses" and not edge.released:
            uses.setdefault(edge.dependent, set()).add(edge.dependency)
    out = []
    for node in m.nodes:
        if node.kind not in ("agent", "service", "job", "shared") or node.repo is None:
            continue
        whole = not node.paths
        paths = set(node.paths or ())
        seen: set[str] = set()
        queue = [node.id]
        while queue:
            for shared_id in uses.get(queue.pop(), ()):
                if shared_id in seen:
                    continue
                seen.add(shared_id)
                queue.append(shared_id)
                shared = by_id[shared_id]
                if shared.repo == node.repo:
                    if shared.paths:
                        paths.update(shared.paths)
                    else:
                        whole = True
        out.append(
            Watched(
                name=node.name,
                repo=node.repo,
                paths=() if whole else tuple(paths),
                whole=whole,
                deploys=_deploys(node),
            )
        )
    return tuple(sorted(out, key=lambda w: w.name))
