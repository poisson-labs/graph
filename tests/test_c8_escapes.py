"""Repairs of what had already shipped (C8.24, C8.64).

A release holds a landing when the landing is at or before the release's landing on the branch.
A link is an escape when some release holds what was repaired and not the repair. Which release
holds which landing is read from branch order, never from times.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from tests import c8_helpers as h

ID = h.ident


def escaped(result: Any) -> list[tuple[int, int, str, str]]:
    return [
        (h.number(e.link.repairing), h.number(e.link.repaired), e.link.basis, e.release)
        for e in result.escapes
    ]


def confirmed_links(landings: list[Any], pairs: list[tuple[int, int]]) -> Any:
    return h.run_link(landings, confirmed=[(ID(a), ID(b)) for a, b in pairs]).links


# --- C8.24 ---------------------------------------------------------------------------------------


def test_c8_24_a_repair_of_something_a_release_holds_and_the_repair_it_does_not_is_an_escape() -> (
    None
):
    landings = [h.landing(n) for n in range(1, 4)]
    links = confirmed_links(landings, [(3, 1)])
    result = h.D().escapes(links, landings=tuple(landings), releases=(h.release("v1.0.0", 1),))
    assert escaped(result) == [(3, 1, "confirmed", "v1.0.0")]


def test_c8_24_a_repair_in_the_same_release_as_its_target_is_not_one_whatever_the_tag_s_time() -> (
    None
):
    landings = [h.landing(n) for n in range(1, 4)]
    links = confirmed_links(landings, [(3, 1)])
    for when in (h.at(minutes=-30), h.at(hours=2), h.at(days=9)):
        result = h.D().escapes(
            links, landings=tuple(landings), releases=(h.release("v1.1.0", 3, when=when),)
        )
        assert result.escapes == ()


def test_c8_24_a_repair_that_landed_before_a_later_dated_tag_was_cut_and_is_not_in_its_release_is_one() -> (
    None
):
    landings = [h.landing(n) for n in range(1, 4)]
    links = confirmed_links(landings, [(3, 1)])
    result = h.D().escapes(
        links, landings=tuple(landings), releases=(h.release("v1.0.0", 1, when=h.at(days=20)),)
    )
    assert escaped(result) == [(3, 1, "confirmed", "v1.0.0")]


def test_c8_24_nothing_is_an_escape_when_no_release_holds_the_repaired_landing() -> None:
    landings = [h.landing(n) for n in range(1, 5)]
    links = confirmed_links(landings, [(4, 2), (3, 2)])
    result = h.D().escapes(links, landings=tuple(landings), releases=(h.release("v0.1.0", 1),))
    assert result.escapes == ()
    assert result.shipped == (("v0.1.0", 0),)


def test_c8_24_whether_a_tag_is_a_patch_version_changes_nothing() -> None:
    landings = [h.landing(n) for n in range(1, 6)]
    links = confirmed_links(landings, [(3, 1), (5, 4)])
    releases = (h.release("v1.0.0", 1), h.release("v1.0.1", 3), h.release("v2.0.0", 5))
    result = h.D().escapes(links, landings=tuple(landings), releases=releases)
    assert escaped(result) == [(3, 1, "confirmed", "v1.0.0")]
    assert result.shipped == (("v1.0.0", 0), ("v1.0.1", 1), ("v2.0.0", 0))


@pytest.mark.parametrize("seed", range(6))
def test_c8_24_an_escape_is_exactly_a_link_some_release_holds_the_target_of_and_not_the_repair(
    seed: int,
) -> None:
    rng = random.Random(seed)
    count = 9
    landings = [
        h.landing(n, when=h.at(hours=3 * n + rng.randint(0, 2))) for n in range(1, count + 1)
    ]
    pairs = sorted(
        {
            (a, b)
            for a, b in ((rng.randint(2, count), rng.randint(1, count)) for _ in range(10))
            if b < a
        }
    )
    links = confirmed_links(landings, pairs)
    places = sorted(rng.sample(range(1, count + 1), 3))
    releases = tuple(
        h.release(f"r{i}", p, when=h.at(days=rng.randint(-5, 5))) for i, p in enumerate(places)
    )
    result = h.D().escapes(links, landings=tuple(landings), releases=releases)
    expected = [
        (a, b)
        for a, b in [(h.number(x.repairing), h.number(x.repaired)) for x in links]
        if any(b <= p < a for p in places)
    ]
    assert [(a, b) for a, b, _, _ in escaped(result)] == expected


# --- C8.64 ---------------------------------------------------------------------------------------


def shipping() -> tuple[list[Any], Any, tuple[Any, ...]]:
    """Releases a (landing 1), b and c (both landing 3, c tagged later) and d (landing 6).
    Landing 2 repairs 1 by label and by revert; 4 repairs 1; 5 repairs 3; 6 repairs 5; 7 repairs 1
    and is in no release."""
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12, repairs=[h.ref(11)], reverts=[ID(1)]),
        h.landing(3, pr=13),
        h.landing(4, pr=14),
        h.landing(5, pr=15, repairs=[h.ref(13)]),
        h.landing(6, pr=16, repairs=[h.ref(15)]),
        h.landing(7, pr=17),
    ]
    linked = h.run_link(landings, confirmed=[(ID(4), ID(1)), (ID(7), ID(1))])
    releases = (
        h.release("a", 1, when=h.at(days=1)),
        h.release("b", 3, when=h.at(days=2)),
        h.release("c", 3, when=h.at(days=3)),
        h.release("d", 6, when=h.at(days=4)),
    )
    return landings, linked, releases


def test_c8_64_escapes_follow_the_links_order_each_with_the_first_release_that_holds_its_target_and_not_its_repair() -> (
    None
):
    landings, linked, releases = shipping()
    assert h.links_of(linked) == [
        (2, 1, "labeled"),
        (2, 1, "revert"),
        (4, 1, "confirmed"),
        (5, 3, "labeled"),
        (6, 5, "labeled"),
        (7, 1, "confirmed"),
    ]
    result = h.D().escapes(linked.links, landings=tuple(landings), releases=releases)
    assert type(result) is h.D().Escapes
    assert escaped(result) == [
        (2, 1, "labeled", "a"),
        (2, 1, "revert", "a"),
        (4, 1, "confirmed", "a"),
        (5, 3, "labeled", "b"),
        (7, 1, "confirmed", "a"),
    ]
    for e in result.escapes:
        assert type(e) is h.D().Escape and type(e.link) is h.D().Link and type(e.release) is str
        assert e.link in linked.links


def test_c8_64_shipped_has_one_pair_per_release_zeros_included_counting_a_pair_of_landings_once_whatever_its_bases() -> (
    None
):
    landings, linked, releases = shipping()
    result = h.D().escapes(linked.links, landings=tuple(landings), releases=releases)
    assert result.shipped == (("a", 0), ("b", 1), ("c", 0), ("d", 2))
    assert type(result.shipped) is tuple and all(
        type(p) is tuple and type(p[0]) is str and type(p[1]) is int for p in result.shipped
    )


def test_c8_64_releases_are_ordered_by_place_then_time_then_tag_whatever_order_they_are_given_in() -> (
    None
):
    landings, linked, releases = shipping()
    first = h.D().escapes(linked.links, landings=tuple(landings), releases=releases)
    shuffler = random.Random(3)
    for _ in range(8):
        given = list(releases)
        shuffler.shuffle(given)
        assert h.D().escapes(linked.links, landings=tuple(landings), releases=tuple(given)) == first


def test_c8_64_with_two_tags_on_one_landing_the_first_by_time_then_tag_takes_the_escape_and_the_count() -> (
    None
):
    landings = [h.landing(n) for n in range(1, 5)]
    links = confirmed_links(landings, [(2, 1), (4, 3)])
    by_time = (
        h.release("zz", 1, when=h.at(days=1)),
        h.release("aa", 1, when=h.at(days=2)),
        h.release("x", 2, when=h.at(days=3)),
        h.release("y", 2, when=h.at(days=3)),
    )
    result = h.D().escapes(links, landings=tuple(landings), releases=by_time)
    assert escaped(result) == [(2, 1, "confirmed", "zz")]
    assert result.shipped == (("zz", 0), ("aa", 0), ("x", 1), ("y", 0))
    same_time = (h.release("v2", 1, when=h.at(days=1)), h.release("v10", 1, when=h.at(days=1)))
    result = h.D().escapes(links, landings=tuple(landings), releases=same_time)
    assert escaped(result) == [(2, 1, "confirmed", "v10")]
    assert result.shipped == (("v10", 0), ("v2", 0))


def test_c8_64_a_release_on_no_landing_a_tag_twice_and_a_link_to_no_landing_are_refused() -> None:
    d = h.D()
    landings = [h.landing(n) for n in range(1, 4)]
    links = confirmed_links(landings, [(3, 1)])
    with pytest.raises(d.InvalidLanding):
        d.escapes(links, landings=tuple(landings), releases=(h.release("v1", 9),))
    with pytest.raises(d.InvalidLanding):
        d.escapes(
            links, landings=tuple(landings), releases=(h.release("v1", 1), h.release("v1", 2))
        )
    with pytest.raises(d.InvalidLanding):
        d.escapes(links, landings=tuple(landings[:2]), releases=(h.release("v1", 1),))
    with pytest.raises(d.InvalidLanding):
        d.escapes(links, landings=tuple(landings[1:]), releases=(h.release("v1", 2),))


def test_c8_64_no_link_and_no_release_give_empty_results() -> None:
    landings = [h.landing(1)]
    assert h.D().escapes((), landings=tuple(landings), releases=()) == h.D().Escapes(
        escapes=(), shipped=()
    )
    assert h.D().escapes(
        (), landings=tuple(landings), releases=(h.release("v1", 1),)
    ) == h.D().Escapes(escapes=(), shipped=(("v1", 0),))
