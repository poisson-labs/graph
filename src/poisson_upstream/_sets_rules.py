"""The rules of a change set: which changes are the candidates of the next check, which are not
and why, and what was not heard.

Pure functions over change records. Nothing here reads a clock, keeps a store or makes a network
call: every time is an argument, and the quiet period, the longest wait and the width of an
approximate time are inputs the project sets, with no default.

Every function joins what it is given first, so the order reports arrive in and repeated reports
cannot matter. The caller passes the sources' own reports every time, never an earlier join's
changes and never a set's embedded changes: a joined change does not carry its disagreement.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from ._join import join
from ._record import Change, Sighting, is_identifier, sighting_order
from ._sets_objects import (
    BeforePoint,
    Candidate,
    ChangeSet,
    Close,
    Gap,
    Held,
    Measured,
    Refusals,
    RolledBack,
    Step,
    duration_fault,
)
from ._source import Intake, SourceInfo

_Node = tuple[str, str]


# --- what the functions are given -------------------------------------------------------------


def _changes_of(changes: Iterable[Change]) -> list[Change]:
    given = []
    for change in changes:
        if not isinstance(change, Change):
            raise TypeError("changes holds something that is not a Change")
        given.append(change)
    return given


def _require_environment(environment: object) -> None:
    if not is_identifier(environment):
        raise ValueError("environment is not an identifier")


def _require_before(before: object) -> None:
    if not isinstance(before, BeforePoint):
        raise TypeError("before is not a BeforePoint")


def _require_duration(value: object, name: str) -> None:
    fault = duration_fault(value, name)
    if fault is None:
        return
    if not isinstance(value, timedelta):
        raise TypeError(fault)
    raise ValueError(fault)


def _by_node(changes: Iterable[Change], environment: str) -> dict[_Node, list[Change]]:
    """The joined changes of one environment, node by node. The environment is filtered before
    any chain is built, so another environment's changes never reach a set."""
    nodes: dict[_Node, list[Change]] = {}
    for change in changes:
        if change.environment == environment:
            nodes.setdefault((change.service, change.kind), []).append(change)
    return nodes


def _is_approximate(change: Change) -> bool:
    """A change with no precise sighting. Its time cannot place it."""
    return all(sighting.precision == "approximate" for sighting in change.sightings)


def _follows(earlier: Change, later: Change) -> bool:
    """`later` links onto `earlier`: its earlier version is known and is the other's later one.
    An unknown version never links."""
    return later.before is not None and later.before == earlier.after


# --- the precise steps of one node, in order --------------------------------------------------


@dataclass
class _Precise:
    """One precise step of a node, before it is known whether it is in a set."""

    change: Change
    at: datetime
    precision: str
    tied: bool  # part of a same-instant tie the versions do not settle


def _settled_order(members: list[Change]) -> list[Change] | None:
    """The one order in which each change links onto the one before it, or `None` when no order
    or more than one does. Never settled by key.

    Changes of one node at one instant have different later versions, so each has at most one
    change it can follow. An order is then fixed by where it starts: from each start, the next
    change must be the only one left that follows the current one.
    """
    found: list[list[Change]] = []
    for start in members:
        order = [start]
        left = [member for member in members if member is not start]
        while left:
            following = [member for member in left if _follows(order[-1], member)]
            if len(following) != 1:
                break
            order.append(following[0])
            left.remove(following[0])
        if not left:
            found.append(order)
    return found[0] if len(found) == 1 else None


def _precise_steps(changes: list[Change]) -> list[_Precise]:
    """A node's precise sightings, sorted by time, cut into steps: each unbroken run of sightings
    of one change is one step, at the run's best sighting.

    At one instant all of one change's sightings are one entry. Two or more changes at one
    instant take the one order their versions allow; a tie they do not settle cuts its changes'
    runs at its instant, so each tied change is a step of its own there.
    """
    by_instant: dict[datetime, dict[str, list[Sighting]]] = {}
    by_key: dict[str, Change] = {}
    for change in changes:
        by_key[change.key] = change
        for sighting in change.sightings:
            if sighting.precision != "approximate":
                at_instant = by_instant.setdefault(sighting.effective_at, {})
                at_instant.setdefault(change.key, []).append(sighting)

    runs: list[tuple[Change, list[Sighting], bool]] = []
    for instant in sorted(by_instant):
        seen = by_instant[instant]
        members = [by_key[key] for key in sorted(seen)]
        order = members if len(members) == 1 else _settled_order(members)
        tied = order is None
        for change in members if order is None else order:
            last = runs[-1] if runs else None
            if last is not None and last[0].key == change.key and not tied and not last[2]:
                last[1].extend(seen[change.key])
            else:
                runs.append((change, list(seen[change.key]), tied))

    steps = []
    for change, sightings, tied in runs:
        best = min(sightings, key=sighting_order)
        steps.append(
            _Precise(change=change, at=best.effective_at, precision=best.precision, tied=tied)
        )
    return steps


def _last_to(steps: list[_Precise], version: str, before_at: datetime) -> int | None:
    """The position of the last precise step, at or before the before point, that set the node
    to the version it was measured at."""
    found = None
    for position, step in enumerate(steps):
        if step.at <= before_at and step.change.after == version:
            found = position
    return found


def _late_positions(steps: list[_Precise], version: str | None, before_at: datetime) -> list[int]:
    """The precise steps that took effect at or before the measurement and were not measured:
    those after the anchor, the last earlier precise step that set the node to the measured
    version. With no known version or no anchor, or an anchor inside an unsettled tie, none is.
    No approximate change is looked at, so none decides whether a set opens."""
    if version is None:
        return []
    anchor = _last_to(steps, version, before_at)
    if anchor is None or steps[anchor].tied:
        return []
    return [i for i, step in enumerate(steps) if i > anchor and step.at <= before_at]


# --- the approximate changes of one node --------------------------------------------------------


@dataclass
class _Span:
    """The stretch of time the anchor may lie in: an instant for a precise one."""

    start: datetime
    end: datetime


def _approximate_anchor(
    steps: list[_Precise],
    approximates: list[Change],
    version: str,
    before_at: datetime,
    width: timedelta,
) -> _Span | None:
    """The anchor an approximate change is placed against: the latest of the precise anchor and
    an approximate change, wholly at or before the before point, that set the node to the
    measured version. At one instant the precise step is the anchor; a precise anchor inside an
    unsettled tie leaves the node with none."""
    precise = _last_to(steps, version, before_at)
    times = [
        change.effective_at
        for change in approximates
        if change.after == version and change.effective_at + width <= before_at
    ]
    latest = max(times) if times else None
    if precise is not None and (latest is None or steps[precise].at >= latest):
        if steps[precise].tied:
            return None
        return _Span(start=steps[precise].at, end=steps[precise].at)
    if latest is None:
        return None
    return _Span(start=latest - width, end=latest + width)


@dataclass
class _Placed:
    step: Step
    by_time: bool  # placed by its own time, with no precise step inside its uncertainty


@dataclass
class _Worked:
    """What one node does in one set."""

    chain: list[Step]
    held: list[Held]
    opened: bool  # a precise step is late or inside the interval


def _place(change: Change, inside: list[Step], width: timedelta) -> tuple[int, bool] | None:
    """Where an approximate change, wholly inside the set, stands among the precise steps of
    its node: the position it goes before, and whether its own time put it there. `None` when
    precise steps lie inside its uncertainty and no place, or more than one, links."""
    at = change.effective_at
    near = [i for i, step in enumerate(inside) if at - width <= step.at <= at + width]
    if not near:
        return sum(1 for step in inside if step.at < at), True
    # The places are before the first precise step inside the uncertainty, between two that are
    # next to each other, and after the last. A step outside the uncertainty is not looked at.
    first, last = near[0], near[-1] + 1
    linking = [
        place
        for place in range(first, last + 1)
        if (place == first or _follows(inside[place - 1].change, change))
        and (place == last or _follows(change, inside[place].change))
    ]
    return (linking[0], False) if len(linking) == 1 else None


def _work_out(
    changes: list[Change],
    *,
    version: str | None,
    before_at: datetime,
    close_at: datetime,
    width: timedelta,
) -> _Worked:
    """One node's chain and held changes for the set (before_at, close_at]."""
    precise = _precise_steps([change for change in changes if not _is_approximate(change)])
    approximates = sorted(
        (change for change in changes if _is_approximate(change)),
        key=lambda change: (change.effective_at, change.key),
    )

    late = _late_positions(precise, version, before_at)
    within = [i for i, step in enumerate(precise) if before_at < step.at <= close_at]
    members = [precise[i] for i in late] + [precise[i] for i in within]
    inside = [
        Step(change=step.change, at=step.at, precision=step.precision, late=i < len(late))
        for i, step in enumerate(members)
    ]

    held: list[Held] = []
    first: list[Step] = []  # approximate changes that would be the first, late, step
    placed: dict[int, list[_Placed]] = {}
    anchor = None
    if version is not None:
        anchor = _approximate_anchor(precise, approximates, version, before_at, width)

    for change in approximates:
        at = change.effective_at
        start, end = at - width, at + width
        if start > close_at:
            continue  # later: not in this set and not listed by it
        if end > close_at:
            # Crosses the close, whether or not it also crosses the before point.
            held.append(Held(change=change, reason="straddles_close"))
        elif start > before_at:
            place = _place(change, inside, width)
            if place is None:
                held.append(Held(change=change, reason="order_unknown"))
            else:
                step = Step(change=change, at=at, precision="approximate", late=False)
                placed.setdefault(place[0], []).append(_Placed(step=step, by_time=place[1]))
        elif version is not None and change.before == version:
            # It links onto what was measured, so it was not measured: late, unless the node
            # came back to that version at or after it.
            if anchor is None or start > anchor.end:
                first.append(Step(change=change, at=at, precision="approximate", late=True))
            elif end >= anchor.start:
                held.append(Held(change=change, reason="order_unknown"))
            # Otherwise it is wholly before the anchor: earlier, and not listed.
        elif end > before_at:
            held.append(Held(change=change, reason="straddles_before"))
        # Otherwise it is wholly at or before the before point: earlier, and not listed.

    # Two or more approximate changes in one place of the chain are all held, unless every one
    # was placed by its time and no two share a time. The first, late, step is one place.
    if len(first) > 1:
        held.extend(Held(change=step.change, reason="order_unknown") for step in first)
        first = []
    chain = list(first)
    for position in range(len(inside) + 1):
        here = placed.get(position, [])
        if len(here) > 1:
            times = {entry.step.at for entry in here}
            if len(times) != len(here) or not all(entry.by_time for entry in here):
                for entry in here:
                    held.append(Held(change=entry.step.change, reason="order_unknown"))
                here = []
        chain.extend(entry.step for entry in sorted(here, key=lambda entry: entry.step.at))
        if position < len(inside):
            chain.append(inside[position])

    # A tie the versions do not settle, among the steps in the set, holds every change of the
    # node that is in the set. A change already held for another reason keeps it.
    if any(step.tied for step in members):
        already = {entry.change.key for entry in held}
        for step in chain:
            if step.change.key not in already:
                held.append(Held(change=step.change, reason="order_unknown"))
                already.add(step.change.key)
        chain = []

    return _Worked(chain=chain, held=held, opened=bool(members))


# --- opening and closing ------------------------------------------------------------------------


def environments(changes: Iterable[Change]) -> tuple[str, ...]:
    """The environments named by the changes, sorted. The caller builds one set for each it
    checks."""
    return tuple(sorted({change.environment for change in _changes_of(changes)}))


def close_time(
    changes: Iterable[Change],
    *,
    environment: str,
    before: BeforePoint,
    quiet: timedelta,
    longest_wait: timedelta,
) -> Close | None:
    """When the set that opens after `before` closes, and by which rule; `None` when nothing
    has opened one.

    The quiet period runs between the times changes took effect, and the longest wait from the
    first of them. A step that is late counts as at the before point. A change whose time is
    only approximate neither opens the set nor moves its close. The caller compares the answer
    to its own clock and calls `build` only once that time has passed.
    """
    _require_environment(environment)
    _require_before(before)
    _require_duration(quiet, "quiet")
    _require_duration(longest_wait, "longest_wait")
    if longest_wait < quiet:
        raise ValueError("longest_wait is shorter than quiet")
    joined = join(_changes_of(changes))

    versions = {(entry.service, entry.kind): entry.version for entry in before.measured}
    times: list[datetime] = []
    for node, node_changes in _by_node(joined.changes, environment).items():
        steps = _precise_steps([change for change in node_changes if not _is_approximate(change)])
        times += [before.at for _ in _late_positions(steps, versions.get(node), before.at)]
        times += [step.at for step in steps if step.at > before.at]
    if not times:
        return None

    times.sort()
    last_moment = times[0] + longest_wait
    closing = min(times[0] + quiet, last_moment)
    for moment in times[1:]:
        if moment > closing:
            break
        closing = min(moment + quiet, last_moment)
    return Close(
        at=closing,
        by="longest_wait" if closing == last_moment else "quiet",
        quiet=quiet,
        longest_wait=longest_wait,
    )


# --- what was not heard -------------------------------------------------------------------------


def _gaps(
    intakes: list[Intake], sources: list[SourceInfo], since: datetime, until: datetime
) -> tuple[Gap, ...]:
    """For each source the caller expected to hear from, the parts of the set's interval it did
    not vouch for. A source that only takes pushes vouches for nothing: a push says what
    happened and never what did not."""
    modes: dict[str, set[str]] = {}
    for info in sources:
        modes.setdefault(info.name, set()).update(info.modes)

    gaps = []
    for name in sorted(modes):
        if "poll" not in modes[name]:
            gaps.append(Gap(source=name, since=since, until=until, why="push_only"))
            continue
        mine = [intake for intake in intakes if intake.source == name]
        # A call that failed does not say which interval it was asked for, so it marks every
        # gap of its source, and it never closes one, whatever it claims to cover.
        why = "error" if any(intake.error is not None for intake in mine) else "not_polled"
        covers = sorted(
            intake.covered
            for intake in mine
            if intake.error is None and intake.covered is not None
        )
        heard_to = since
        for start, end in covers:
            if start > heard_to and heard_to < until:
                gaps.append(Gap(source=name, since=heard_to, until=min(start, until), why=why))
            heard_to = max(heard_to, end)
        if heard_to < until:
            gaps.append(Gap(source=name, since=heard_to, until=until, why=why))
    return tuple(gaps)


def _refusals(intakes: list[Intake]) -> tuple[Refusals, ...]:
    """Per source, how many records its intakes refused, whether or not the source was one the
    caller expected: a refused record is a change that was reported and is not in the set."""
    counts: dict[str, int] = {}
    for intake in intakes:
        counts[intake.source] = counts.get(intake.source, 0) + len(intake.refused)
    return tuple(
        Refusals(source=name, count=counts[name]) for name in sorted(counts) if counts[name]
    )


# --- the set ------------------------------------------------------------------------------------


def build(
    changes: Iterable[Change],
    *,
    environment: str,
    before: BeforePoint,
    close: Close,
    approximate_within: timedelta,
    intakes: Iterable[Intake],
    sources: Iterable[SourceInfo],
) -> ChangeSet:
    """The set of the changes of one environment in (before.at, close.at].

    `sources` is every source the caller expected to hear from and `intakes` is every intake it
    holds; both are required, so "no gaps" is never a default. Changes of other environments
    are left out: they belong to those environments' sets.
    """
    _require_environment(environment)
    _require_before(before)
    if not isinstance(close, Close):
        raise TypeError("close is not a Close")
    _require_duration(approximate_within, "approximate_within")
    if close.at <= before.at:
        raise ValueError("close is not after before")
    joined = join(_changes_of(changes))
    held_intakes = []
    for intake in intakes:
        if not isinstance(intake, Intake):
            raise TypeError("intakes holds something that is not an Intake")
        held_intakes.append(intake)
    expected = []
    for info in sources:
        if not isinstance(info, SourceInfo):
            raise TypeError("sources holds something that is not a SourceInfo")
        expected.append(info)

    versions = {(entry.service, entry.kind): entry.version for entry in before.measured}
    candidates: list[Candidate] = []
    rolled_back: list[RolledBack] = []
    held: list[Held] = []
    opened = False
    for node, node_changes in sorted(_by_node(joined.changes, environment).items()):
        worked = _work_out(
            node_changes,
            version=versions.get(node),
            before_at=before.at,
            close_at=close.at,
            width=approximate_within,
        )
        opened = opened or worked.opened
        held += worked.held
        if not worked.chain:
            continue
        chain = tuple(worked.chain)
        # The version the node was measured at: the before point's when it knows one, and
        # otherwise the first step's earlier version, which may not be known either.
        measured = versions.get(node, chain[0].change.before)
        last = chain[-1].change.after
        if measured is not None and last == measured:
            rolled_back.append(
                RolledBack(service=node[0], kind=node[1], version=measured, steps=chain)
            )
        else:
            candidates.append(
                Candidate(service=node[0], kind=node[1], before=measured, after=last, steps=chain)
            )
    if close.by != "measurement" and not opened:
        raise ValueError(
            "a quiet period or a longest wait cannot close a set nothing opened: no precisely "
            "timed step is in it"
        )

    listed = {step.change.key for entry in candidates for step in entry.steps}
    listed |= {step.change.key for entry in rolled_back for step in entry.steps}
    listed |= {entry.change.key for entry in held}
    return ChangeSet(
        environment=environment,
        before=before,
        close=close,
        candidates=tuple(sorted(candidates, key=lambda entry: (entry.at, entry.key))),
        rolled_back=tuple(
            sorted(rolled_back, key=lambda entry: (entry.at, entry.steps[-1].change.key))
        ),
        held=tuple(sorted(held, key=lambda entry: (entry.change.effective_at, entry.change.key))),
        gaps=_gaps(held_intakes, expected, before.at, close.at),
        refusals=_refusals(held_intakes),
        conflicts=tuple(
            sorted(
                (conflict for conflict in joined.conflicts if conflict.key in listed),
                key=lambda conflict: (conflict.key, conflict.field),
            )
        ),
    )


def next_before(change_set: ChangeSet) -> BeforePoint:
    """The before point of the set that follows this one: at its close, named by its id, with
    each candidate's node at its last version and each rolled-back node at the version it
    returned to. A node with a held change is forgotten, since what it is at is no longer
    known, unless its only held changes cross the close: the next set places those."""
    if not isinstance(change_set, ChangeSet):
        raise TypeError("next_before takes a ChangeSet")
    versions = {
        (entry.service, entry.kind): entry.version for entry in change_set.before.measured
    }
    for candidate in change_set.candidates:
        versions[(candidate.service, candidate.kind)] = candidate.after
    for rolled in change_set.rolled_back:
        versions[(rolled.service, rolled.kind)] = rolled.version
    for held in change_set.held:
        if held.reason != "straddles_close":
            versions.pop((held.change.service, held.change.kind), None)
    return BeforePoint(
        at=change_set.close.at,
        ref=change_set.id,
        measured=tuple(
            Measured(service=service, kind=kind, version=version)
            for (service, kind), version in sorted(versions.items())
        ),
    )
