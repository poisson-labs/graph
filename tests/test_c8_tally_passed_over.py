"""`tally` passes over an unresolved line that names nothing on the branch (C8.77).

`link` keeps a confirmed pair whose first id is no landing as an unresolved line, so what `link`
returns can hold a line no landing owns. `tally` given that line returns the same tallies as
without it and raises nothing: the line is counted in no family and no group. A Repairs line
that names an issue is still refused when its landing is not among the landings.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import c8_helpers as h

ID = h.ident
AS_OF = h.at(days=60)
STRANGER, OTHER = "a" * 40, "b" * 40


def case() -> tuple[list[Any], dict[int, str], list[tuple[str, str]]]:
    """Four landings with a link on three bases, an issue line and a line unresolved as later."""
    landings = [
        h.landing(1, pr=11, nodes=("api",)),
        h.landing(2, pr=12, repairs=[h.ref(11), h.ref(40)], nodes=("api", "web")),
        h.landing(3, pr=13, reverts=[ID(1)], tests_ci=1, product=0),
        h.landing(4, pr=14, docs=1, product=0),
    ]
    return landings, {40: "issue"}, [(ID(4), ID(2)), (ID(1), ID(3))]


#: Pairs whose first id is no landing, with the reason `link` gives each.
STRANGERS = [
    ((STRANGER, ID(1)), "unknown"),
    ((STRANGER, OTHER), "unknown"),
    ((STRANGER, STRANGER), "self"),
]

GROUPINGS = [None, "class", "node", {ID(1): ("north",), ID(2): ("north", "east")}]


@pytest.mark.parametrize("by", GROUPINGS, ids=["none", "class", "node", "mapping"])
@pytest.mark.parametrize(
    "pair, reason", STRANGERS, ids=["to-a-landing", "to-no-landing", "to-itself"]
)
def test_c8_77_a_confirmed_line_whose_first_id_is_no_landing_changes_no_tally_and_raises_nothing(
    pair: tuple[str, str], reason: str, by: Any
) -> None:
    landings, known, confirmed = case()
    without = h.run_link(landings, known=known, confirmed=confirmed)
    with_line = h.run_link(landings, known=known, confirmed=[*confirmed, pair])
    added = [u for u in with_line.unresolved if u not in without.unresolved]
    assert h.unresolved_of(h.D().Linked(links=(), unresolved=tuple(added))) == [
        (pair[0], pair[1], "confirmed", reason)
    ]
    assert with_line.links == without.links
    expected = h.run_tally(landings, linked=without, as_of=AS_OF, by=by)
    assert expected
    assert h.run_tally(landings, linked=with_line, as_of=AS_OF, by=by) == expected


def test_c8_77_what_link_returns_for_pairs_that_name_no_landing_is_tallied_as_if_they_were_not_given() -> (
    None
):
    landings, known, confirmed = case()
    every = [*confirmed, *(pair for pair, _ in STRANGERS)]
    linked = h.run_link(landings, known=known, confirmed=every)
    assert len([u for u in linked.unresolved if u.repairing == STRANGER]) == 3
    tallies = h.run_tally(landings, linked=linked, as_of=AS_OF)
    assert tallies == h.run_tally(
        landings, linked=h.run_link(landings, known=known, confirmed=confirmed), as_of=AS_OF
    )
    labeled, confirmed_family = h.one(tallies, "labeled"), h.one(tallies, "confirmed")
    assert (labeled.landings, labeled.repairing, labeled.issue_repairs, labeled.repaired) == (
        4,
        1,
        0,
        1,
    )
    assert (confirmed_family.repairing, confirmed_family.repaired) == (1, 1)


def test_c8_77_only_such_lines_and_no_landing_at_all_still_give_the_stated_empty_results() -> None:
    d = h.D()
    linked = h.run_link([], confirmed=[(STRANGER, OTHER), (STRANGER, STRANGER)])
    assert h.unresolved_of(linked) == [
        (STRANGER, STRANGER, "confirmed", "self"),
        (STRANGER, OTHER, "confirmed", "unknown"),
    ]
    empty = d.Linked(links=(), unresolved=())
    for by in GROUPINGS:
        assert h.run_tally([], linked=linked, as_of=AS_OF, by=by) == h.run_tally(
            [], linked=empty, as_of=AS_OF, by=by
        )
    assert [h.counts(t) for t in h.run_tally([], linked=linked, as_of=AS_OF)] == [
        (0, 0, 0, 0, 0, 0, (), ())
    ] * 5


def test_c8_77_an_issue_line_whose_landing_is_not_among_the_landings_is_still_refused() -> None:
    landings, known, _ = case()
    linked = h.run_link(landings, known=known, confirmed=[(STRANGER, ID(1))])
    assert (ID(2), "#40", "labeled", "issue") in h.unresolved_of(linked)
    kept = [landings[0], landings[2], landings[3]]
    with pytest.raises(h.D().InvalidLanding):
        h.run_tally(kept, linked=h.D().Linked(links=(), unresolved=linked.unresolved), as_of=AS_OF)
