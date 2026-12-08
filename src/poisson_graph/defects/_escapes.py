"""Repairs of what had already shipped.

A release holds a landing when the landing is at or before the release's landing on the
branch. Which release holds which landing is read from branch order, never from times.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

from ._records import Escape, Escapes, InvalidLanding, Landing, Link, Release, places_of


def escapes(
    links: Sequence[Link], *, landings: Sequence[Landing], releases: Sequence[Release]
) -> Escapes:
    """The links that repair something a release had shipped without its repair.

    A link is an escape when some release holds the repaired landing and not the repairing
    one. A repair in the same release as its target is not one, whatever the tag's time.

    Releases are ordered by (the place of their landing, their time, their tag). Returns
    `Escapes(escapes, shipped)`: one `Escape` per escaping link, in the order of `links`, each
    with the first release that holds its target and not its repair; and one `(tag, count)`
    per release, the pairs of landings among the escapes whose repair that release was the
    first to hold.
    """
    places = places_of(landings)
    if not isinstance(links, tuple | list):
        raise InvalidLanding("links is not a tuple or a list of Link")
    if not isinstance(releases, tuple | list):
        raise InvalidLanding("releases is not a tuple or a list of Release")

    tags: set[str] = set()
    for release in releases:
        if not isinstance(release, Release):
            raise InvalidLanding("releases hold something that is not a Release")
        if release.landing not in places:
            raise InvalidLanding("a release's landing is not among the landings")
        if release.tag in tags:
            raise InvalidLanding("two releases have one tag")
        tags.add(release.tag)
    ordered = sorted(releases, key=lambda r: (places[r.landing], r.at, r.tag))
    held_to = [places[release.landing] for release in ordered]

    found: list[Escape] = []
    shipped_pairs: set[tuple[int, int]] = set()
    for link in links:
        if not isinstance(link, Link):
            raise InvalidLanding("links hold something that is not a Link")
        place, target = places.get(link.repairing), places.get(link.repaired)
        if place is None or target is None:
            raise InvalidLanding("a link names a landing that is not among the landings")
        # the first release that holds the target; an escape when it does not hold the repair
        first = bisect_left(held_to, target)
        if first < len(ordered) and held_to[first] < place:
            found.append(Escape(link=link, release=ordered[first].tag))
            shipped_pairs.add((place, target))

    counts = [0] * len(ordered)
    for place, _ in shipped_pairs:
        first = bisect_left(held_to, place)
        if first < len(ordered):
            counts[first] += 1
    return Escapes(
        escapes=tuple(found),
        shipped=tuple((release.tag, count) for release, count in zip(ordered, counts, strict=True)),
    )
