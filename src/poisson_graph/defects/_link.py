"""Tying a repair to the landing it repaired.

Four kinds of evidence are read, each on its own, and no rule removes another rule's link:
a Repairs line (`labeled`), a revert line (`revert`), lines a fix rewrote (`inferred`, only when
asked for) and a pair a person confirmed (`confirmed`).

Earlier and later mean the order of the landings on the branch. A repair can only repair what
was already there, and a committer time can step back, so time never decides order. Time is
used for one thing here: `days`, the time between a repair and its target, never below zero.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta

from ._records import (
    BASES,
    STATUSES,
    UNRESOLVED_REASONS,
    InvalidLanding,
    Landing,
    Link,
    Linked,
    Unresolved,
    class_of,
    is_id,
    places_of,
    positive,
)

_ONE_DAY = timedelta(days=1)
#: What a number no landing carries is unresolved as, by what is known of it.
_REASON_OF_STATUS = {
    "issue": "issue",
    "pull_unmerged": "not_merged",
    "pull_merged": "not_on_branch",
}


def _statuses(known: object) -> Mapping[int, str]:
    if not isinstance(known, Mapping):
        raise ValueError("known is not a mapping from a number to a status")
    for number, status in known.items():
        if type(number) is not int or number < 1:
            raise ValueError("a key of known is not a positive whole number")
        if not isinstance(status, str) or status not in STATUSES:
            raise ValueError(f"a status in known is not one of: {', '.join(STATUSES)}")
    return known


def _pairs(confirmed: object) -> list[tuple[str, str]]:
    if not isinstance(confirmed, tuple | list):
        raise InvalidLanding("confirmed is not a tuple or a list of pairs of ids")
    pairs: list[tuple[str, str]] = []
    for pair in confirmed:
        if not isinstance(pair, tuple | list) or len(pair) != 2:
            raise InvalidLanding("a confirmed pair is not two ids")
        repairing, repaired = pair
        if not is_id(repairing) or not is_id(repaired):
            raise InvalidLanding("a confirmed pair is not two ids")
        pairs.append((repairing, repaired))
    return pairs


def days_between(later: Landing, earlier: Landing) -> float:
    """The days from `earlier` to `later`. A repair whose clock is behind its target's counts
    as a repair at day 0."""
    return max(0.0, (later.at - earlier.at).total_seconds() / 86400)


def link(
    landings: Sequence[Landing],
    *,
    known: Mapping[int, str],
    confirmed: Sequence[tuple[str, str]],
    inferred: bool,
    window_days: int,
    min_lines: int,
) -> Linked:
    """Every repair among `landings`, which are in first-parent order, oldest first.

    `known` says what a number is that a Repairs line names and no landing carries:
    `"pull_merged"`, `"pull_unmerged"` or `"issue"`. `confirmed` holds (repairing id, repaired
    id) pairs. `inferred` says whether a fix that rewrote an earlier landing's lines is linked
    to it: at least `min_lines` product or test lines, within `window_days` days.

    An inferred link cannot see a repair that only adds lines, one in a file its target did not
    touch, or one whose title has no fix word.

    Returns `Linked(links, unresolved)`, each holding a line once, in one order whatever the
    order of `confirmed` and of `known`'s keys.
    """
    places = places_of(landings)
    statuses = _statuses(known)
    pairs = _pairs(confirmed)
    if type(inferred) is not bool:
        raise ValueError("inferred is not a bool")
    window = positive(window_days, "window_days")
    least = positive(min_lines, "min_lines")

    by_pr: dict[int, int] = {}
    by_commit: dict[str, int] = {}
    latest = None
    for place, landing in enumerate(landings):
        if landing.pr is not None:
            if landing.pr in by_pr:
                raise InvalidLanding("two landings have one pull request")
            by_pr[landing.pr] = place
        for commit in landing.commits:
            if commit in by_commit:
                raise InvalidLanding("a commit is listed by two landings")
            by_commit[commit] = place
        if latest is not None and landing.at < latest - _ONE_DAY:
            raise InvalidLanding(
                "a landing's time is more than one day before an earlier landing's"
            )
        latest = landing.at if latest is None else max(latest, landing.at)

    count = len(landings)
    found: dict[tuple[int, int, int], Link] = {}
    lines: set[tuple[int, int, int, str, str]] = set()

    def linked(place: int, target: int, basis: str) -> None:
        key = (place, target, BASES.index(basis))
        if key not in found:
            repairing, repaired = landings[place], landings[target]
            found[key] = Link(
                repairing=repairing.id,
                repaired=repaired.id,
                basis=basis,
                days=days_between(repairing, repaired),
                cls=class_of(repairing),
            )

    def unresolved(place: int, repairing: str, target: str, basis: str, reason: str) -> None:
        lines.add((place, BASES.index(basis), UNRESOLVED_REASONS.index(reason), repairing, target))

    for place, landing in enumerate(landings):
        # Rule 1, labeled: the first row that fits wins, and a landing that carries the number
        # wins over what `known` says of it.
        for ref in landing.repairs:
            if ref.repo is not None:
                unresolved(place, landing.id, f"{ref.repo}#{ref.number}", "labeled", "other_repo")
                continue
            named = f"#{ref.number}"
            target = by_pr.get(ref.number)
            if ref.number == landing.pr:
                unresolved(place, landing.id, named, "labeled", "self")
            elif target is not None and target < place:
                linked(place, target, "labeled")
            elif target is not None:
                unresolved(place, landing.id, named, "labeled", "later")
            else:
                status = statuses.get(ref.number)
                reason = "unknown" if status is None else _REASON_OF_STATUS[status]
                unresolved(place, landing.id, named, "labeled", reason)

        # Rule 2, revert: a revert of a commit inside the same landing is neither a link nor
        # unresolved.
        own = set(landing.commits)
        reverts_another = False
        for reverted in landing.reverts:
            if reverted in own:
                continue
            reverts_another = True
            target = by_commit.get(reverted)
            if target is not None and target < place:
                linked(place, target, "revert")
            else:
                unresolved(place, landing.id, reverted, "revert", "unknown")

        # Rule 3, inferred: only for a fix that names nothing itself.
        if inferred and landing.fix_signal and not landing.repairs and not reverts_another:
            rewritten: dict[int, int] = {}
            for rewrite in landing.rewrites:
                target = places.get(rewrite.target)
                if rewrite.cls != "docs" and target is not None and target < place:
                    rewritten[target] = rewritten.get(target, 0) + rewrite.lines
            kept = [
                (total, target)
                for target, total in rewritten.items()
                if total >= least and days_between(landing, landings[target]) <= window
            ]
            if kept:
                # the most lines; on a tie, the target latest in branch order
                linked(place, max(kept)[1], "inferred")

    # Rule 4, confirmed.
    for repairing, repaired in pairs:
        first, second = places.get(repairing), places.get(repaired)
        at = count if first is None else first
        if repairing == repaired:
            unresolved(at, repairing, repaired, "confirmed", "self")
        elif first is None or second is None:
            unresolved(at, repairing, repaired, "confirmed", "unknown")
        elif second < first:
            linked(first, second, "confirmed")
        else:
            unresolved(at, repairing, repaired, "confirmed", "later")

    return Linked(
        links=tuple(found[key] for key in sorted(found)),
        unresolved=tuple(
            Unresolved(
                repairing=repairing,
                target=target,
                basis=BASES[basis],
                reason=UNRESOLVED_REASONS[reason],
            )
            for _, basis, reason, repairing, target in sorted(lines)
        ),
    )
