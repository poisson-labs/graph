"""One change from many reports.

`join` is a pure function of the reports it is given: it reads no clock and no file, makes no
network call and calls no source, and the order the reports arrive in never matters.

A joined change does not carry its disagreements; they are in `Joined.conflicts`. So the layer
above always joins from the sources' own reports, never from an earlier join's changes: joining
a joined change again would forget that two sources disagreed.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from ._record import (
    Change,
    Scope,
    Sighting,
    change_order,
    evidence_order,
    precision_rank,
)

_UNKNOWN_SCOPE = Scope(fraction=1.0, random=None)


@dataclass(frozen=True, kw_only=True)
class Conflict:
    """Two sources said different things about one change, and the record keeps neither."""

    key: str
    field: str  # "before" or "scope"
    values: tuple[str, ...]  # what the sources said, as text, sorted
    sources: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Joined:
    changes: tuple[Change, ...]  # one per key, in order
    conflicts: tuple[Conflict, ...]


def _copy_order(sighting: Sighting) -> tuple[int, datetime, int, str, str]:
    """Which of two reports of one sighting (same key, source and id) is kept: the better
    precision, then the earlier time, then one with evidence over one without, then the
    evidence that sorts first as JSON text."""
    if sighting.evidence is None:
        judged: tuple[int, str, str] = (1, "", "")
    else:
        judged = (0, *evidence_order(sighting.evidence))
    return (precision_rank(sighting.precision), sighting.effective_at, *judged)


def _scope_text(scope: Scope) -> str:
    return json.dumps({"fraction": scope.fraction, "random": scope.random})


def _said_by(reports: Iterable[Change]) -> tuple[str, ...]:
    return tuple(sorted({sighting.source for report in reports for sighting in report.sightings}))


def _join_one(reports: list[Change]) -> tuple[Change, list[Conflict]]:
    """Join the reports of one change (the same environment, service, kind and after)."""
    first = reports[0]
    conflicts: list[Conflict] = []

    # Two reports are the same sighting only when they share source and id. Never because they
    # carry the same version, time, precision or evidence: an id names an event.
    sightings: dict[tuple[str, str], Sighting] = {}
    for report in reports:
        for sighting in report.sightings:
            name = (sighting.source, sighting.id)
            held = sightings.get(name)
            if held is None or _copy_order(sighting) < _copy_order(held):
                sightings[name] = sighting

    # Every report's before, scope and sides count, a repeated sighting's copy included.
    pinnable = frozenset().union(*(report.pinnable for report in reports))
    befores = {report.before for report in reports if report.before is not None}
    before = next(iter(befores)) if len(befores) == 1 else None
    if len(befores) > 1:
        pinnable = pinnable - {"before"}
        conflicts.append(
            Conflict(
                key=first.key,
                field="before",
                values=tuple(sorted(befores)),
                sources=_said_by(report for report in reports if report.before is not None),
            )
        )
    scopes = {report.scope for report in reports if report.scope != _UNKNOWN_SCOPE}
    scope = next(iter(scopes)) if len(scopes) == 1 else _UNKNOWN_SCOPE
    if len(scopes) > 1:
        conflicts.append(
            Conflict(
                key=first.key,
                field="scope",
                values=tuple(sorted(_scope_text(said) for said in scopes)),
                sources=_said_by(report for report in reports if report.scope != _UNKNOWN_SCOPE),
            )
        )

    joined = Change(
        service=first.service,
        kind=first.kind,
        environment=first.environment,
        before=before,
        after=first.after,
        scope=scope,
        pinnable=pinnable,
        sightings=tuple(sightings.values()),
    )
    return joined, conflicts


def join(changes: Iterable[Change]) -> Joined:
    """Make one change of every report of it. Reports join only when they agree on
    environment, service, kind and after; what one lacks is filled from another and nothing is
    invented; a real disagreement keeps neither value and is listed in `conflicts`."""
    groups: dict[tuple[str, str, str, str], list[Change]] = {}
    for change in changes:
        if not isinstance(change, Change):
            raise TypeError("join takes changes and nothing else")
        same = (change.environment, change.service, change.kind, change.after)
        groups.setdefault(same, []).append(change)
    results = sorted((_join_one(reports) for reports in groups.values()), key=_result_order)
    return Joined(
        changes=tuple(change for change, _ in results),
        conflicts=tuple(conflict for _, conflicts in results for conflict in conflicts),
    )


def _result_order(result: tuple[Change, list[Conflict]]) -> tuple[object, ...]:
    return change_order(result[0])
