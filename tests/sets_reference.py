"""A slow reference for the change sets spec's section 5, written in the test tree (CS4 spec §11).

It is the oracle for CS4.27 and CS4.39 and for the generated checks of section 5. It is written
from the spec with its rulings of 2026-11-12 applied: the spec's own "Rulings, 2026-11-12" (§13, 3
replaces two rows of §5.5) and "Amendment, 2026-11-12" (an approximate change near a precise step
of its node is placed by its versions, CS4.53, and the rulings on Session A's yes/nos it records).
It uses only CS1's public names and the standard library, and it builds no object of
`poisson_upstream.sets`: it returns plain values that `tests.sets_helpers.summary` also makes from
a real set, so the two can be compared.

Clarity over speed: every node is worked out from scratch, ties are settled by trying every
order, and nothing is cached.

Where the spec does not settle a case, `Unspecified` is raised and the generated tests skip that
example (ruled 2026-11-12: no test is frozen on these until each is ruled). The cases:

- (a) an approximate change whose uncertainty crosses both the before point and the close;
- (b) two approximate changes of one node that land in the same place in its chain, unless both
  are placed by time at different times; and two candidates for the anchor at one instant when
  one of them is approximate, or both are;
- (c) a same-instant tie that the versions do not settle, when one of its changes also has a
  precise sighting at another instant, or when the anchor is inside it.

(d) and (e) of the same ruling are about intakes and `BeforePoint.measured` and do not reach here.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import poisson_upstream as pu

PRECISE = ("exact", "minute")
RANK = {"exact": 0, "minute": 1, "approximate": 2}

Node = tuple[str, str]


class Unspecified(Exception):
    """The spec does not settle this input; no test is frozen on it until it is ruled."""


# --- small pieces ---------------------------------------------------------------------------


def node_of(change: Any) -> Node:
    return (change.service, change.kind)


def sighting_order(s: Any) -> tuple[int, datetime, str, str]:
    """CS1 §7.4: better precision, then earlier, then source, then id."""
    return (RANK[s.precision], s.effective_at, s.source, s.id)


def is_approximate(change: Any) -> bool:
    """A change whose every sighting is approximate (§5.1)."""
    return all(s.precision == "approximate" for s in change.sightings)


def links(earlier: Any, later: Any) -> bool:
    """`later` follows `earlier`: its before is known and is the earlier one's after."""
    return later.before is not None and later.before == earlier.after


@dataclass
class RStep:
    change: Any
    at: datetime
    precision: str
    late: bool = False
    tied: int | None = None  # the index of an unsettled tie this step is part of
    lo: datetime | None = None  # an approximate step's uncertainty
    hi: datetime | None = None

    @property
    def approximate(self) -> bool:
        return self.precision == "approximate"


# --- §5.1 and the ruling on ties: the precise steps of one node, in order ---------------------


@dataclass
class Precise:
    steps: list[RStep]
    unsettled: list[tuple[datetime, frozenset[str]]] = field(default_factory=list)


def precise_steps(changes: list[Any]) -> Precise:
    """One node's precise steps. At one instant all of one change's sightings are one entry;
    two or more changes at one instant are ordered by the one order in which each next change
    links onto the one before it, and the tie is unsettled otherwise (ruled 2026-11-12)."""
    by_instant: dict[datetime, dict[str, tuple[Any, list[Any]]]] = {}
    for change in changes:
        for s in change.sightings:
            if s.precision in PRECISE:
                at_instant = by_instant.setdefault(s.effective_at, {})
                at_instant.setdefault(change.key, (change, []))[1].append(s)

    entries: list[tuple[Any, list[Any], int | None]] = []
    unsettled: list[tuple[datetime, frozenset[str]]] = []
    for instant in sorted(by_instant):
        group = by_instant[instant]
        members = sorted(group.values(), key=lambda pair: pair[0].key)
        if len(members) == 1:
            entries.append((members[0][0], members[0][1], None))
            continue
        orders = [
            order for order in itertools.permutations(members)
            if all(links(a[0], b[0]) for a, b in zip(order, order[1:]))
        ]
        if len(orders) == 1:
            entries.extend((c, ss, None) for c, ss in orders[0])
        else:
            index = len(unsettled)
            unsettled.append((instant, frozenset(c.key for c, _ in members)))
            entries.extend((c, ss, index) for c, ss in members)

    runs: list[tuple[Any, list[Any], set[int]]] = []
    for change, sightings, tie in entries:
        if runs and runs[-1][0].key == change.key:
            runs[-1][1].extend(sightings)
            if tie is not None:
                runs[-1][2].add(tie)
        else:
            runs.append((change, list(sightings), set() if tie is None else {tie}))

    steps = []
    for change, sightings, ties in runs:
        first = min(sightings, key=sighting_order)
        if len(ties) > 1:
            raise Unspecified("(c) one step spans two unsettled ties")
        steps.append(RStep(change=change, at=first.effective_at, precision=first.precision,
                           tied=next(iter(ties)) if ties else None))
    return Precise(steps=steps, unsettled=unsettled)


def unsettled_reaches_elsewhere(changes: list[Any], found: Precise) -> bool:
    """(c): a change in an unsettled tie also has a precise sighting at another instant, so
    the arbitrary order inside the tie would decide how its steps are cut."""
    for instant, keys in found.unsettled:
        for change in changes:
            if change.key in keys and any(
                s.precision in PRECISE and s.effective_at != instant for s in change.sightings
            ):
                return True
    return False


# --- §5.3, and the anchor ruling of 2026-11-12 for approximate changes ------------------------


@dataclass
class Anchor:
    lo: datetime
    hi: datetime
    index: int | None  # the precise step's position, when the anchor is precise


def find_anchor(
    precise: list[RStep], approximates: list[Any], *, before_at: datetime, measured: str,
    width: timedelta,
) -> Anchor | None:
    """The last earlier step that set the node to the measured version. Given approximate
    changes, one whose whole uncertainty is at or before the before point counts, at its own
    time: that is the anchor an approximate change is placed against. Given none, it is §5.3's
    anchor for precise steps."""
    found: list[tuple[datetime, int, Anchor]] = []
    for i, step in enumerate(precise):
        if step.at <= before_at and step.change.after == measured:
            found.append((step.at, 0, Anchor(lo=step.at, hi=step.at, index=i)))
    for change in approximates:
        t = change.effective_at
        if t + width <= before_at and change.after == measured:
            found.append((t, 1, Anchor(lo=t - width, hi=t + width, index=None)))
    if not found:
        return None
    latest = max(when for when, _, _ in found)
    last = [entry for entry in found if entry[0] == latest]
    if len(last) > 1 and any(kind == 1 for _, kind, _ in last):
        raise Unspecified("(b) two candidates for the anchor at one instant, one approximate")
    if len(last) > 1:  # two precise steps at one instant: the later in the settled order
        return max((entry[2] for entry in last), key=lambda a: a.index if a.index is not None else -1)
    return last[0][2]


# --- the whole of §5 for one set ----------------------------------------------------------------


@dataclass
class NodeResult:
    chain: list[RStep]
    held: list[tuple[Any, str]]
    measured_version: str | None


def work_out_node(
    changes: list[Any], *, before_at: datetime, close_at: datetime, measured: str | None,
    width: timedelta,
) -> NodeResult:
    precise_changes = [c for c in changes if not is_approximate(c)]
    approximates = sorted((c for c in changes if is_approximate(c)), key=lambda c: (c.effective_at, c.key))
    found = precise_steps(precise_changes)
    if found.unsettled and unsettled_reaches_elsewhere(precise_changes, found):
        if any(instant <= close_at for instant, _ in found.unsettled) or any(
            s.precision in PRECISE and s.effective_at <= close_at
            for c in precise_changes if any(c.key in keys for _, keys in found.unsettled)
            for s in c.sightings
        ):
            raise Unspecified("(c) an unsettled tie whose changes have sightings elsewhere")
    steps = found.steps

    # Which precise steps are in the set: late ones (§5.3, whose anchor is precise only) and
    # those in (before_at, close_at] (§5.2).
    precise_anchor = None
    anchor = None  # for approximate changes: approximate ones count too (the ruling)
    if measured is not None:
        precise_anchor = find_anchor(steps, [], before_at=before_at, measured=measured, width=width)
        anchor = find_anchor(steps, approximates, before_at=before_at, measured=measured, width=width)
    late: list[int] = []
    if precise_anchor is not None and precise_anchor.index is not None:
        if steps[precise_anchor.index].tied is not None:
            raise Unspecified("(c) the anchor is inside an unsettled tie")
        late = [i for i, s in enumerate(steps) if s.at <= before_at and i > precise_anchor.index]
    inside = [i for i, s in enumerate(steps) if before_at < s.at <= close_at]
    chain_precise = [steps[i] for i in late + inside]
    for i in late:
        steps[i].late = True

    held: list[tuple[Any, str]] = []
    late_approximate: list[RStep] = []
    joining: list[tuple[Any, datetime, datetime]] = []  # wholly inside: placed below
    for change in approximates:
        t = change.effective_at
        lo, hi = t - width, t + width
        links_on = measured is not None and change.before == measured
        if lo > before_at and hi <= close_at:
            joining.append((change, lo, hi))
        elif lo > before_at and lo <= close_at < hi:
            held.append((change, "straddles_close"))
        elif lo <= before_at and hi > close_at:
            raise Unspecified("(a) the uncertainty crosses both the before point and the close")
        elif lo > close_at:
            continue  # later
        else:
            crosses_before = hi > before_at  # otherwise wholly at or before it
            if links_on:
                if anchor is None or lo > anchor.hi:
                    late_approximate.append(RStep(change=change, at=t, precision="approximate",
                                                  late=True, lo=lo, hi=hi))
                elif hi >= anchor.lo:
                    held.append((change, "order_unknown"))
                elif crosses_before:
                    held.append((change, "straddles_before"))
                # else: wholly before the anchor, so earlier; not listed
            elif crosses_before:
                held.append((change, "straddles_before"))
            # else: earlier; not listed
    if len(late_approximate) > 1:
        raise Unspecified("(b) two approximate changes of one node both first in its chain")

    # §5.5's first two rows, the second as the amendment of 2026-11-12 replaces it.
    placed: dict[int, list[tuple[datetime, bool, RStep]]] = {}
    for change, lo, hi in joining:
        t = change.effective_at
        near = [k for k, s in enumerate(chain_precise) if lo <= s.at <= hi]
        if not near:
            gap = sum(1 for s in chain_precise if s.at < t)
            by_time = True
        else:
            first, count = near[0], len(near)
            linking = []
            for j in range(count + 1):
                left_ok = j == 0 or links(chain_precise[first + j - 1].change, change)
                right_ok = j == count or links(change, chain_precise[first + j].change)
                if left_ok and right_ok:
                    linking.append(j)
            if len(linking) != 1:
                held.append((change, "order_unknown"))
                continue
            gap = first + linking[0]
            by_time = False
        placed.setdefault(gap, []).append(
            (t, by_time, RStep(change=change, at=t, precision="approximate", lo=lo, hi=hi))
        )

    chain: list[RStep] = list(late_approximate)
    for k in range(len(chain_precise) + 1):
        here = placed.get(k, [])
        if len(here) > 1:
            times = [t for t, _, _ in here]
            if not all(by_time for _, by_time, _ in here) or len(set(times)) != len(times):
                raise Unspecified("(b) two approximate changes in one place of a chain")
            here = sorted(here, key=lambda entry: entry[0])
        chain.extend(step for _, _, step in here)
        if k < len(chain_precise):
            chain.append(chain_precise[k])

    # §5.6 with the ruling on ties: an unsettled tie among the steps in the set holds every
    # change of the node that is in the set; changes held for another reason keep it.
    if any(s.tied is not None for s in chain_precise):
        already = {c.key for c, _ in held}
        for step in chain:
            if step.change.key not in already:
                held.append((step.change, "order_unknown"))
                already.add(step.change.key)
        chain = []

    measured_version = measured
    if chain and measured is None:
        measured_version = chain[0].change.before
    return NodeResult(chain=chain, held=held, measured_version=measured_version)


# --- the plain form a set is compared in --------------------------------------------------------


def step_tuple(step: Any) -> tuple[str, datetime, str, bool]:
    return (step.change.key, step.at, step.precision, step.late)


def candidate_entry(service: str, kind: str, before: str | None, steps: list[Any]) -> dict[str, Any]:
    first, last = steps[0], steps[-1]
    breaks = []
    for i, step in enumerate(steps):
        previous = before if i == 0 else steps[i - 1].change.after
        if step.change.before is not None and step.change.before != previous:
            breaks.append(i)
    pinnable = set()
    if "before" in first.change.pinnable and first.change.before == before:
        pinnable.add("before")
    if "after" in last.change.pinnable:
        pinnable.add("after")
    return {
        "service": service,
        "kind": kind,
        "before": before,
        "after": last.change.after,
        "steps": tuple(step_tuple(s) for s in steps),
        "key": last.change.key,
        "at": last.at,
        "versions": tuple(s.change.after for s in steps[:-1]),
        "breaks": tuple(breaks),
        "pinnable": frozenset(pinnable),
        "sources": tuple(dict.fromkeys(src for s in steps for src in s.change.sources)),
        "late": any(s.late for s in steps),
        "approximate": any(s.precision == "approximate" for s in steps),
    }


def rolled_back_entry(service: str, kind: str, version: str, steps: list[Any]) -> dict[str, Any]:
    return {
        "service": service,
        "kind": kind,
        "version": version,
        "steps": tuple(step_tuple(s) for s in steps),
        "at": steps[-1].at,
        "versions": tuple(s.change.after for s in steps[:-1]),
    }


def build(
    changes: Iterable[Any], *, environment: str, before_at: datetime,
    measured: Mapping[Node, str], close_at: datetime, width: timedelta,
) -> dict[str, Any]:
    """What `build` lists, in the plain form: candidates, rolled back, held, the conflicts it
    carries, and where every change given for the environment went."""
    joined = pu.join(list(changes))
    mine = [c for c in joined.changes if c.environment == environment]
    nodes: dict[Node, list[Any]] = {}
    for change in mine:
        nodes.setdefault(node_of(change), []).append(change)

    candidates, rolled_back, held = [], [], []
    place: dict[str, str] = {}
    for node in sorted(nodes):
        result = work_out_node(
            nodes[node], before_at=before_at, close_at=close_at, measured=measured.get(node),
            width=width,
        )
        for change, reason in result.held:
            held.append((change, reason))
            place[change.key] = "held"
        for step in result.chain:
            place[step.change.key] = "chain"
        if result.chain:
            last_version = result.chain[-1].change.after
            mv = result.measured_version
            if mv is None or last_version != mv:
                candidates.append(candidate_entry(node[0], node[1], mv, result.chain))
            else:
                rolled_back.append(rolled_back_entry(node[0], node[1], mv, result.chain))

    for change in mine:
        if change.key in place:
            continue
        times = [s.effective_at for s in change.sightings]
        place[change.key] = "later" if min(times) > close_at else "earlier"

    listed = set(k for k, where in place.items() if where in ("chain", "held"))
    candidates.sort(key=lambda e: (e["at"], e["key"]))
    rolled_back.sort(key=lambda e: (e["at"], e["steps"][-1][0]))
    held.sort(key=lambda pair: (pair[0].effective_at, pair[0].key))
    conflicts = sorted(
        ((c.key, c.field, c.values, c.sources) for c in joined.conflicts if c.key in listed),
        key=lambda t: (t[0], t[1]),
    )
    return {
        "candidates": tuple(candidates),
        "rolled_back": tuple(rolled_back),
        "held": tuple((c.key, reason) for c, reason in held),
        "conflicts": tuple(conflicts),
        "place": place,
    }


def next_measured(result: Mapping[str, Any], measured: Mapping[Node, str], changes: Iterable[Any]) -> dict[Node, str]:
    """CS4.38 with the ruling on §13, 3: candidates' nodes take their after, rolled-back nodes
    their version, and a node with a change held for any reason but `straddles_close` is
    forgotten."""
    by_key = {c.key: c for c in pu.join(list(changes)).changes}
    out = dict(measured)
    for entry in result["candidates"]:
        out[(entry["service"], entry["kind"])] = entry["after"]
    for entry in result["rolled_back"]:
        out[(entry["service"], entry["kind"])] = entry["version"]
    for key, reason in result["held"]:
        if reason != "straddles_close":
            out.pop(node_of(by_key[key]), None)
    return out


def close_time(
    changes: Iterable[Any], *, environment: str, before_at: datetime,
    measured: Mapping[Node, str], quiet: timedelta, longest_wait: timedelta,
) -> tuple[datetime, str] | None:
    """§5.7. Approximate changes take no part: they neither open nor close a set, and they never
    move the anchor of a precise step."""
    joined = pu.join(list(changes))
    mine = [c for c in joined.changes if c.environment == environment]
    nodes: dict[Node, list[Any]] = {}
    for change in mine:
        nodes.setdefault(node_of(change), []).append(change)

    times: list[datetime] = []
    for node, node_changes in nodes.items():
        precise_changes = [c for c in node_changes if not is_approximate(c)]
        found = precise_steps(precise_changes)
        if found.unsettled and unsettled_reaches_elsewhere(precise_changes, found):
            raise Unspecified("(c) an unsettled tie whose changes have sightings elsewhere")
        steps = found.steps
        m = measured.get(node)
        anchor = None
        if m is not None:
            anchor = find_anchor(steps, [], before_at=before_at, measured=m, width=timedelta(0))
        for i, step in enumerate(steps):
            if step.at > before_at:
                times.append(step.at)
            elif anchor is not None and anchor.index is not None:
                if steps[anchor.index].tied is not None:
                    raise Unspecified("(c) the anchor is inside an unsettled tie")
                if i > anchor.index:
                    times.append(before_at)
    if not times:
        return None
    times.sort()
    opener = times[0]
    running = min(opener + quiet, opener + longest_wait)
    for t in times[1:]:
        if t <= running:
            running = min(t + quiet, opener + longest_wait)
        else:
            break
    return running, ("longest_wait" if running == opener + longest_wait else "quiet")
