"""The walk: from "this changed" to what it reaches, each scenario's outcome, and what could not
be placed.

A pure function of its arguments. It follows every edge from a changed dependency to its
dependents, of every relation and origin, stale or not, except a released `uses` edge. It reads
no clock: the last core change is an argument.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from ._map_evidence import need_iterable, need_map, need_utc, table_names
from ._map_objects import (
    CHANGE_KINDS,
    DOORS,
    Changed,
    ChangedNode,
    CoreReach,
    Downstream,
    Edge,
    Node,
    NotOnMap,
    Outcome,
    PathEdge,
    PathTouch,
    Pending,
    PerChange,
    Row,
    SystemMap,
    Walk,
    WalkInput,
    name_of,
)
from ._map_setup import EXPECTED, PRIMARY, covers
from ._record import Change, is_identifier
from ._sets_objects import Candidate

# --- the front doors ----------------------------------------------------------------------------


def changed_from_changes(changes: Iterable[Change | Candidate]) -> tuple[Changed, ...]:
    """One changed item per change or candidate: its service, kind, environment, key and the
    sighting ids of every step."""
    need_iterable(changes, "changes")
    out = []
    for change in changes:
        if isinstance(change, Change):
            out.append(
                Changed(
                    name=change.service,
                    change_kind=change.kind,
                    environment=change.environment,
                    keys=(change.key,),
                    events=tuple(s.id for s in change.sightings),
                )
            )
        elif isinstance(change, Candidate):
            last = change.steps[-1].change
            out.append(
                Changed(
                    name=change.service,
                    change_kind=change.kind,
                    environment=last.environment,
                    keys=(change.key,),
                    events=tuple(s.id for step in change.steps for s in step.change.sightings),
                )
            )
        else:
            raise TypeError("changes holds something that is not a Change or a Candidate")
    return tuple(out)


def _primary_kind(node: Node) -> str | None:
    return PRIMARY[node.kind]


def changed_from_paths(
    m: SystemMap, *, touches: Iterable[PathTouch], services: Iterable[str]
) -> tuple[tuple[Changed, ...], tuple[str, ...]]:
    """What a pull request's paths change: the changed items, and the paths no node covers, each
    as `repo:path`."""
    need_map(m)
    need_iterable(touches, "touches")
    need_iterable(services, "services")
    found: set[tuple[str, str | None]] = set()
    unmatched: set[str] = set()
    for touch in touches:
        if not isinstance(touch, PathTouch):
            raise TypeError("touches holds something that is not a PathTouch")
        here = [n for n in m.nodes if n.repo == touch.repo]
        if touch.whole:
            for node in here:
                primary = _primary_kind(node)
                for version in node.versions:
                    code = version.change_kind == primary and node.kind in (
                        "agent",
                        "service",
                        "job",
                        "shared",
                    )
                    if code or version.source in ("git", "setup"):
                        found.add((node.name, version.change_kind))
            continue
        for path in dict.fromkeys(touch.paths + touch.renamed_from):
            gave = False
            for node in here:
                primary = _primary_kind(node)
                if node.kind in ("agent", "service", "job", "shared") and primary is not None:
                    if not node.paths or any(covers(p, path) for p in node.paths):
                        found.add((node.name, primary))
                        gave = True
                for version in node.versions:
                    if path in (version.files or ()):
                        found.add((node.name, version.change_kind))
                        gave = True
            if not gave:
                unmatched.add(f"{touch.repo}:{path}")
    holders = table_names(m)
    for service in services:
        if not isinstance(service, str):
            raise TypeError("services holds something that is not a text")
        on = holders.get(service) or holders.get(name_of(service)) or []
        if not on:
            found.add((name_of(service), None))
        for node in on:
            found.add((node.name, _primary_kind(node)))
    items = [
        Changed(name=name, change_kind=kind, environment=None, keys=(), events=())
        for name, kind in found
    ]
    return WalkInput(
        door="paths",
        change_set=None,
        declaration_changed=False,
        items=tuple(items),
        unmatched_paths=(),
        unmatched_count=0,
    ).items, tuple(sorted(unmatched))


def changed_from_node(m: SystemMap, *, name: str, change_kind: str | None) -> tuple[Changed, ...]:
    """One node someone asks about, as changed items: one for each change kind it has a version
    source for, or one with no kind."""
    need_map(m)
    if not isinstance(name, str):
        raise TypeError("name is not a text")
    if change_kind is not None:
        if not isinstance(change_kind, str):
            raise TypeError("change_kind is not a text")
        if change_kind not in CHANGE_KINDS:
            raise ValueError("change_kind is not a change kind")
    asked = name_of(name)

    def item(kind: str | None) -> Changed:
        return Changed(name=asked, change_kind=kind, environment=None, keys=(), events=())

    if change_kind is not None:
        return (item(change_kind),)
    kinds: set[str] = set()
    for node in table_names(m).get(asked, ()):
        kinds.update(version.change_kind for version in node.versions)
    if not kinds:
        return (item(None),)
    return tuple(item(kind) for kind in sorted(kinds))


# --- the nearest names --------------------------------------------------------------------------


def _normal(name: str) -> str:
    return name.lower().replace("-", "").replace("_", "").replace(".", "")


def _distance(a: str, b: str) -> int:
    """Levenshtein distance: insertions, deletions and substitutions, each costing 1."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[len(b)]


def _nearest(m: SystemMap, name: str) -> tuple[str, ...]:
    asked = _normal(name)
    kept = []
    for held in table_names(m):
        other = _normal(held)
        distance = _distance(asked, other)
        contains = bool(asked) and bool(other) and (asked in other or other in asked)
        if distance <= 2 or contains:
            kept.append((distance, held))
    return tuple(held for _, held in sorted(kept)[:3])


def nearest(m: SystemMap, *, name: str) -> tuple[str, ...]:
    """At most three names of the map that are near the one asked for. Nothing is ever placed by
    this."""
    need_map(m)
    if not isinstance(name, str):
        raise TypeError("name is not a text")
    return _nearest(m, name)


# --- the walk -----------------------------------------------------------------------------------


class _Graph:
    """The map's edges as the walk follows them."""

    def __init__(self, m: SystemMap) -> None:
        self.m = m
        self.node = {node.id: node for node in m.nodes}
        self.followed = [e for e in m.edges if not (e.relation == "uses" and e.released)]
        self.released = [e for e in m.edges if e.relation == "uses" and e.released]
        self.into: dict[str, list[Edge]] = {}
        for edge in self.followed:
            self.into.setdefault(edge.dependency, []).append(edge)
        self.depended_on = {edge.dependency for edge in m.edges}
        self.served = {e.dependent for e in m.edges if e.relation == "served_by"}
        self.repos = {node.repo for node in m.nodes if node.repo is not None}
        agents = [node.id for node in m.nodes if node.kind == "agent"]
        self.agent = agents[0] if agents else None
        self._own: dict[str, frozenset[str]] = {}

    def reach(self, starts: Iterable[str], *, skip: str | None = None) -> set[str]:
        """Every node that depends on a start by a chain of followed edges, the starts included.
        With `skip`, edges of that class (`async`) or that are stale (`stale`) are not crossed."""
        seen = set(starts)
        queue = list(seen)
        while queue:
            for edge in self.into.get(queue.pop(), ()):
                if skip == "async" and edge.cls == "async":
                    continue
                if skip == "stale" and edge.stale:
                    continue
                if edge.dependent not in seen:
                    seen.add(edge.dependent)
                    queue.append(edge.dependent)
        return seen

    def own(self, node: str) -> frozenset[str]:
        if node not in self._own:
            self._own[node] = frozenset(self.reach([node]))
        return self._own[node]

    def is_core(self, node: str) -> bool:
        return self.node[node].core

    def is_end(self, node: str) -> bool:
        """A tool, a core node or the agent."""
        held = self.node[node]
        return held.kind in ("tool", "agent") or held.core


class _Set:
    """One downstream set: of one changed node alone, or of the walk as a whole."""

    def __init__(self, g: _Graph, starts: list[str]) -> None:
        self.g = g
        self.starts = sorted(set(starts))
        self.nodes: set[str] = set()
        for start in self.starts:
            self.nodes |= g.own(start)
        self.path = [e for e in g.followed if e.dependency in self.nodes]
        sync_only = g.reach(self.starts, skip="async")
        self.through_async = {n for n in self.nodes if n not in sync_only}
        fresh_only = g.reach(self.starts, skip="stale")
        self.through_stale = {n for n in self.nodes if n not in fresh_only}
        self.dead_ends = sorted(
            {e.dependent for e in self.path if e.cls == "async"} - g.depended_on
        )
        self.core = self._core()
        self.entries = {n for n in self.nodes if g.node[n].kind == "tool"} | {
            e.dependency for e in self.path if e.dependent == g.agent and e.relation != "uses"
        }
        self.stale_path = any(e.stale for e in self.path)

    def _core(self) -> list[CoreReach]:
        g, out = self.g, []
        for node in sorted(self.nodes):
            held = g.node[node]
            harness = held.role == "harness"
            if node in self.starts and (held.kind == "agent" or held.core):
                out.append(CoreReach(node=node, harness=harness, how="changed"))
            elif held.core:
                out.append(CoreReach(node=node, harness=harness, how="downstream"))
            if held.kind == "agent" and any(
                e.dependent == node and e.relation == "uses" for e in self.path
            ):
                out.append(CoreReach(node=node, harness=harness, how="uses"))
        return out

    def classify(
        self, row: Row | None, stale: bool, min_runs: int, *, unmatched: bool
    ) -> tuple[str, str | None, int]:
        """A scenario's outcome, its reason and how many of its runs reach this set."""
        g = self.g
        runs = 0 if row is None else row.runs
        if self.core:
            return "reached", "core", runs
        reaching = 0
        if row is not None:
            reaching = sum(r.runs for r in row.reaches if r.nodes & self.nodes)
        if reaching:
            return "reached", None, reaching
        if row is None or runs == 0:
            return "unknown", "no_runs", 0
        if runs < min_runs:
            return "unknown", "too_few_runs", 0
        if stale:
            return "unknown", "stale", 0
        if any(g.node[n].kind not in g.m.observes for n in self.entries):
            return "unknown", "not_observed", 0
        for reach in row.reaches:
            if any(n.startswith("tool:") and n not in g.served for n in reach.nodes):
                return "unknown", "undeclared_tool", 0
        if self.stale_path:
            return "unknown", "stale_map", 0
        if self.dead_ends:
            return "unknown", "dead_end", 0
        if unmatched:
            return "unknown", "unmatched_path", 0
        return "not_seen", None, 0


def _kind_status(node: Node, change_kind: str | None) -> str:
    if change_kind is None:
        return "none"
    if any(version.change_kind == change_kind for version in node.versions):
        return "declared"
    return "undeclared" if change_kind in EXPECTED[node.kind] else "unexpected"


def walk(
    m: SystemMap,
    *,
    door: str,
    changed: Iterable[Changed],
    min_runs: int,
    core_changed_at: datetime | None,
    change_set: str | None,
    unmatched_paths: Iterable[str],
    declaration_changed: bool,
) -> Walk:
    """What the changed items reach on the map, each scenario's outcome, and what could not be
    placed."""
    need_map(m)
    if not isinstance(door, str):
        raise TypeError("door is not a text")
    if door not in DOORS:
        raise ValueError(f"door is not one of: {', '.join(DOORS)}")
    need_iterable(changed, "changed")
    if isinstance(min_runs, bool) or not isinstance(min_runs, int):
        raise TypeError("min_runs is not a whole number")
    if min_runs < 1:
        raise ValueError("min_runs is below 1")
    if core_changed_at is not None:
        need_utc(core_changed_at, "core_changed_at")
    if change_set is not None:
        if not isinstance(change_set, str):
            raise TypeError("change_set is not a text")
        if not is_identifier(change_set):
            raise ValueError("change_set is not an identifier")
    need_iterable(unmatched_paths, "unmatched_paths")
    if not isinstance(declaration_changed, bool):
        raise TypeError("declaration_changed is not true or false")

    if m.form != "full":
        raise ValueError("a walk is made on the full map; public_walk gives its public form")

    given = list(changed)
    if not all(isinstance(item, Changed) for item in given):
        raise TypeError("changed holds something that is not a Changed")
    unmatched = sorted(set(unmatched_paths))
    if not all(isinstance(path, str) for path in unmatched):
        raise TypeError("unmatched_paths holds something that is not a text")
    asked = WalkInput(
        door=door,
        change_set=change_set,
        declaration_changed=declaration_changed,
        items=tuple(given),
        unmatched_paths=tuple(unmatched),
        unmatched_count=len(unmatched),
    )

    g = _Graph(m)
    holders = table_names(m)
    placed: dict[tuple[str, str | None], list[Changed]] = {}
    unplaced: dict[tuple[str, str | None, str], set[str]] = {}
    for item in asked.items:
        if item.environment is not None and item.environment != m.environment:
            why = "other_environment"
        elif item.name not in holders:
            why = "no_match"
        else:
            for holder in holders[item.name]:
                placed.setdefault((holder.id, item.change_kind), []).append(item)
            continue
        unplaced.setdefault((item.name, item.change_kind, why), set()).update(item.keys)
    not_on_map = [
        NotOnMap(
            name=name,
            change_kind=kind,
            keys=tuple(keys),
            reason=why,
            nearest=_nearest(m, name) if why == "no_match" else (),
        )
        for (name, kind, why), keys in unplaced.items()
    ]

    starts = sorted({node for node, _ in placed})
    single = {start: _Set(g, [start]) for start in starts}
    union = _Set(g, starts)

    # each changed node's status, from its own downstream set
    status: dict[str, str] = {}
    async_only: dict[str, bool] = {}
    pending_of: dict[str, dict[str, set[str]]] = {}
    for start, own in single.items():
        waits: dict[str, set[str]] = {}
        for edge in g.released:
            if edge.dependency in own.nodes and edge.dependent not in own.nodes:
                waits.setdefault(edge.dependent, set()).add(edge.dependency)
        pending_of[start] = waits
        ends = [n for n in own.nodes if g.is_end(n)]
        if ends:
            status[start] = "connected"
        elif own.dead_ends:
            status[start] = "dead_end"
        elif waits and all(g.node[n].kind == "shared" for n in own.nodes):
            status[start] = "pending_only"
        else:
            status[start] = "no_path"
        async_only[start] = (
            status[start] == "connected"
            and not g.is_end(start)
            and all(n in own.through_async for n in ends)
        )

    # folding: a changed user into the changed shared node it shares a movement with
    uses_into: dict[str, list[str]] = {}
    for edge in g.followed:
        if edge.relation == "uses":
            uses_into.setdefault(edge.dependency, []).append(edge.dependent)
    events_on: dict[str, set[str]] = {}
    for (node, _), items in placed.items():
        for item in items:
            events_on.setdefault(node, set()).update(item.events)

    def users_of(shared: str) -> set[str]:
        """Every node that uses a shared node, directly or through other shared nodes."""
        seen: set[str] = set()
        queue = [shared]
        while queue:
            for user in uses_into.get(queue.pop(), ()):
                if user not in seen:
                    seen.add(user)
                    if g.node[user].kind == "shared":
                        queue.append(user)
        return seen

    users = {s: users_of(s) for s in starts if g.node[s].kind == "shared"}
    changed_nodes = []
    for (node, kind), items in placed.items():
        mine = {event for item in items for event in item.events}
        folded = [
            shared
            for shared, its_users in users.items()
            if shared != node and node in its_users and mine & events_on.get(shared, set())
        ]
        changed_nodes.append(
            ChangedNode(
                node=node,
                change_kind=kind,
                keys=tuple(key for item in items for key in item.keys),
                kind_status=_kind_status(g.node[node], kind),
                status=status[node],
                async_only=async_only[node],
                folded_into=tuple(folded),
            )
        )

    downstream = []
    for node in union.nodes:
        via = [
            e.dependency
            for e in g.followed
            if e.dependent == node and e.relation == "uses" and e.dependency in union.nodes
        ]
        downstream.append(
            Downstream(
                node=node,
                reached_from=tuple(s for s in starts if node in single[s].nodes),
                through_async=node not in starts and node in union.through_async,
                via=tuple(via),
                through_stale=node not in starts and node in union.through_stale,
            )
        )
    path = [
        PathEdge(
            dependent=e.dependent,
            dependency=e.dependency,
            relation=e.relation,
            serves=tuple(s for s in starts if e.dependency in single[s].nodes),
        )
        for e in union.path
    ]
    waits_on: dict[str, set[str]] = {}
    for edge in g.released:
        if edge.dependency in union.nodes and edge.dependent not in union.nodes:
            waits_on.setdefault(edge.dependent, set()).add(edge.dependency)
    pending = [Pending(node=node, waits_on=tuple(on)) for node, on in waits_on.items()]

    cycles = set()
    for node in union.nodes:
        component = tuple(sorted(o for o in g.own(node) if node in g.own(o)))
        if len(component) > 1:
            cycles.add(component)

    in_mapped_repo = any(path_.split(":", 1)[0] in g.repos for path_ in unmatched)
    classified = [s for s in starts if status[s] in ("connected", "dead_end")]
    connected = bool(classified) or in_mapped_repo

    scenarios = []
    if connected:
        rows = {row.scenario: row for row in m.rows}
        for listed in m.nodes:
            if listed.kind != "scenario" or "declared" not in listed.origins:
                continue
            row = rows.get(listed.name)
            stale = (
                row is not None
                and core_changed_at is not None
                and row.since is not None
                and row.since < core_changed_at
            )
            outcome, reason, reaching = union.classify(
                row, stale, min_runs, unmatched=in_mapped_repo
            )
            per_change = []
            for start in classified:
                o, r, n = single[start].classify(row, stale, min_runs, unmatched=False)
                per_change.append(PerChange(node=start, outcome=o, reason=r, reaching=n))
            scenarios.append(
                Outcome(
                    scenario=listed.name,
                    outcome=outcome,
                    reason=reason,
                    runs=0 if row is None else row.runs,
                    reaching=reaching,
                    last_at=None if row is None else row.last_at,
                    stale=stale,
                    per_change=tuple(per_change),
                )
            )

    return Walk(
        form="full",
        full_id=None,
        map=m.id,
        environment=m.environment,
        input=asked,
        min_runs=min_runs,
        core_changed_at=core_changed_at,
        connected=connected,
        changed=tuple(changed_nodes),
        downstream=tuple(downstream),
        path=tuple(path),
        core=tuple(union.core),
        pending=tuple(pending),
        dead_ends=tuple(union.dead_ends),
        scenarios=tuple(scenarios),
        not_on_map=tuple(not_on_map),
        cycles=tuple(cycles),
        counts=m.counts,
    )
