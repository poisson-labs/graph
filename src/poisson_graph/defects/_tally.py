"""Counting what `link` found, per family of links and per group of landings.

`tally` returns counts and the two tuples a survival estimate is made from. It returns no
rate, no interval and no p-value: those are the caller's to compute from the counts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from ._records import (
    CLASSES,
    FAMILIES,
    NO_GROUP,
    InvalidLanding,
    Landing,
    Linked,
    Tally,
    class_of,
    is_id,
    is_name,
    places_of,
    positive,
)

#: The bases each family counts. Each basis has its own family; `code` is what code alone
#: shows, a revert or an inferred link, and holds no labeled or confirmed link.
_BASES_OF_FAMILY = {
    "labeled": ("labeled",),
    "revert": ("revert",),
    "inferred": ("inferred",),
    "confirmed": ("confirmed",),
    "code": ("revert", "inferred"),
}

Grouping = Mapping[str, tuple[str, ...]]


def _checked_mapping(by: Mapping[object, object]) -> None:
    for landing_id, names in by.items():
        if not is_id(landing_id):
            raise ValueError("a key of by is not a landing id")
        if not isinstance(names, tuple) or not all(is_name(name) for name in names):
            raise ValueError("a value of by is not a tuple of names")
        if NO_GROUP in names or len(set(names)) != len(names):
            raise ValueError(f"a value of by holds a name twice, or {NO_GROUP}")


def _groups(
    by: object, landings: Sequence[Landing], counted: Sequence[int]
) -> list[tuple[str, list[int]]]:
    """Each group's name and the places of the counted landings in it, in branch order."""
    if by is None:
        return [("all", list(counted))]
    if isinstance(by, str):
        if by == "class":
            return [
                (name, [place for place in counted if class_of(landings[place]) == name])
                for name in CLASSES
            ]
        if by != "node":
            raise ValueError('by is not None, "class", "node" or a mapping')
        given = {place: landings[place].nodes for place in counted}
    elif isinstance(by, Mapping):
        _checked_mapping(by)
        given = {place: by.get(landings[place].id, ()) for place in counted}
    else:
        raise ValueError('by is not None, "class", "node" or a mapping')

    members: dict[str, list[int]] = {}
    without: list[int] = []
    for place in counted:
        for name in given[place]:
            members.setdefault(name, []).append(place)
        if not given[place]:
            without.append(place)
    groups = [(name, members[name]) for name in sorted(members)]
    if without:
        groups.append((NO_GROUP, without))
    return groups


def tally(
    landings: Sequence[Landing],
    *,
    linked: Linked,
    as_of: datetime,
    window_days: int,
    by: None | str | Grouping,
) -> tuple[Tally, ...]:
    """One `Tally` per family and group, families in the order of `FAMILIES`.

    `linked` is what `link` returned for these landings. A landing is counted when it landed at
    or before `as_of`, and a link when both its landings are. A landing is matured when it
    landed at least `window_days` days before `as_of`.

    `by` groups the landings: None gives one group, `"all"`; `"class"` the three classes;
    `"node"` each node id a counted landing has; a mapping from a landing's id to a tuple of
    names, the caller's own groups. A landing in no group is in `"(none)"`.

    A landing whose Repairs line names an issue is a repair in the `labeled` family: it is in
    `repairing` and `issue_repairs`, and it charges no earlier landing.
    """
    places = places_of(landings)
    if not isinstance(linked, Linked):
        raise InvalidLanding("linked is not a Linked")
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("as_of is not a datetime with a time zone")
    window = positive(window_days, "window_days")

    counted = [place for place, landing in enumerate(landings) if landing.at <= as_of]
    groups = _groups(by, landings, counted)
    is_counted = set(counted)
    try:
        span: timedelta | None = timedelta(days=window)
    except OverflowError:
        span = None  # a window longer than any span of time: nothing has matured
    age = {place: as_of - landings[place].at for place in counted}
    matured = {place for place in counted if span is not None and age[place] >= span}

    # Per basis: who repairs, and each repaired landing's links' days.
    repairing: dict[str, set[int]] = {}
    repairs_of: dict[str, dict[int, list[float]]] = {}
    for link in linked.links:
        place, target = places.get(link.repairing), places.get(link.repaired)
        if place is None or target is None:
            raise InvalidLanding("a link names a landing that is not among the landings")
        if place in is_counted and target in is_counted:
            repairing.setdefault(link.basis, set()).add(place)
            repairs_of.setdefault(link.basis, {}).setdefault(target, []).append(link.days)

    names_issue: set[int] = set()
    for line in linked.unresolved:
        place = places.get(line.repairing)
        if place is None:
            if line.basis == "confirmed" or line.reason == "unknown":
                continue  # it names nothing on this branch, so it counts nowhere
            raise InvalidLanding("an unresolved line's landing is not among the landings")
        if line.basis == "labeled" and line.reason == "issue" and place in is_counted:
            names_issue.add(place)

    tallies: list[Tally] = []
    for family in FAMILIES:
        by_link: set[int] = set()
        smallest: dict[int, float] = {}
        for basis in _BASES_OF_FAMILY[family]:
            by_link |= repairing.get(basis, set())
            for target, days in repairs_of.get(basis, {}).items():
                low = min(days)
                smallest[target] = low if target not in smallest else min(low, smallest[target])
        by_issue = names_issue - by_link if family == "labeled" else set()
        for group, members in groups:
            tallies.append(
                Tally(
                    family=family,
                    group=group,
                    landings=len(members),
                    matured=sum(1 for place in members if place in matured),
                    repairing=sum(1 for place in members if place in by_link or place in by_issue),
                    issue_repairs=sum(1 for place in members if place in by_issue),
                    repaired=sum(1 for place in members if place in smallest),
                    repaired_in_window=sum(
                        1
                        for place in members
                        if place in matured and place in smallest and smallest[place] <= window
                    ),
                    days=tuple(
                        smallest[place] if place in smallest else age[place].total_seconds() / 86400
                        for place in members
                    ),
                    observed=tuple(place in smallest for place in members),
                )
            )
    return tuple(tallies)
