"""Counting what `link` found (C8.17, C8.20 to C8.23, C8.61, C8.62).

`tally` gives one `Tally` per family and group. A family counts links of one basis (`labeled`,
`revert`, `inferred`, `confirmed`), or of revert and inferred together (`code`), each on its own.
A landing is counted when it landed at or before `as_of`; a link when both its landings are. A
Repairs line that names an issue makes its landing a repair and charges no earlier change.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import c8_helpers as h

ID = h.ident
FAMILIES = ("labeled", "revert", "inferred", "confirmed", "code")
AS_OF = h.at(days=60)


def by_family(tallies: Any, group: str = "all") -> dict[str, Any]:
    return {f: h.one(tallies, f, group) for f in FAMILIES}


def zero(t: Any) -> bool:
    return (t.repairing, t.issue_repairs, t.repaired, t.repaired_in_window) == (
        0,
        0,
        0,
        0,
    ) and not any(t.observed)


# --- C8.17 ---------------------------------------------------------------------------------------


def test_c8_17_a_labeled_and_an_inferred_link_to_one_landing_are_both_kept_and_counted_in_each_family() -> (
    None
):
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12, repairs=[h.ref(11)]),
        h.landing(3, pr=13, fix=True, rewrites=[h.rw(1, 5)]),
    ]
    linked = h.run_link(landings, inferred=True)
    assert h.links_of(linked) == [(2, 1, "labeled"), (3, 1, "inferred")]
    t = by_family(h.run_tally(landings, linked=linked, as_of=AS_OF))
    for family in ("labeled", "inferred", "code"):
        assert (t[family].repaired, t[family].repairing, t[family].repaired_in_window) == (
            1,
            1,
            1,
        ), family
        assert t[family].observed == (True, False, False), family
    for family in ("revert", "confirmed"):
        assert zero(t[family]), family


# --- C8.21 ---------------------------------------------------------------------------------------


def four_bases() -> tuple[list[Any], Any]:
    """Landing 5 repairs 1 by label, 6 reverts 2, 7 infers 3, and 8 is confirmed to repair 4."""
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12),
        h.landing(3, pr=13),
        h.landing(4, pr=14),
        h.landing(5, pr=15, repairs=[h.ref(11)]),
        h.landing(6, pr=16, reverts=[ID(2)]),
        h.landing(7, pr=17, fix=True, rewrites=[h.rw(3, 8)]),
        h.landing(8, pr=18),
    ]
    return landings, h.run_link(landings, confirmed=[(ID(8), ID(4))], inferred=True)


def test_c8_21_each_basis_family_holds_its_own_basis_and_no_other() -> None:
    landings, linked = four_bases()
    assert h.links_of(linked) == [
        (5, 1, "labeled"),
        (6, 2, "revert"),
        (7, 3, "inferred"),
        (8, 4, "confirmed"),
    ]
    t = by_family(h.run_tally(landings, linked=linked, as_of=AS_OF))
    expected = {"labeled": 0, "revert": 1, "inferred": 2, "confirmed": 3}
    for family, target in expected.items():
        assert t[family].repaired == 1 and t[family].repairing == 1, family
        assert t[family].observed == tuple(i == target for i in range(8)), family


def test_c8_21_code_holds_revert_and_inferred_links_and_never_labeled_or_confirmed() -> None:
    landings, linked = four_bases()
    code = h.one(h.run_tally(landings, linked=linked, as_of=AS_OF), "code")
    assert (code.repaired, code.repairing) == (2, 2)
    assert code.observed == (False, True, True, False, False, False, False, False)


def test_c8_21_a_landing_repaired_by_a_revert_and_an_inferred_link_is_counted_once_in_code() -> (
    None
):
    landings = [
        h.landing(1, when=h.at()),
        h.landing(2, when=h.at(days=2), reverts=[ID(1)]),
        h.landing(3, when=h.at(days=5), fix=True, rewrites=[h.rw(1, 4)]),
    ]
    linked = h.run_link(landings, inferred=True)
    assert h.links_of(linked) == [(2, 1, "revert"), (3, 1, "inferred")]
    code = h.one(h.run_tally(landings, linked=linked, as_of=AS_OF), "code")
    assert (code.landings, code.repaired, code.repaired_in_window, code.repairing) == (3, 1, 1, 2)
    assert code.days[0] == 2.0 and code.observed == (True, False, False)


# --- C8.22 ---------------------------------------------------------------------------------------


def test_c8_22_an_unrepaired_landing_s_days_is_its_age_and_a_repaired_one_s_the_smallest_repair_even_past_the_window() -> (
    None
):
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=3)),
        h.landing(3, pr=13, when=h.at(days=10), repairs=[h.ref(11)]),
        h.landing(4, pr=14, when=h.at(days=48), repairs=[h.ref(12)]),
        h.landing(5, pr=15, when=h.at(days=50), repairs=[h.ref(11)]),
    ]
    linked = h.run_link(landings)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=60)), "labeled")
    assert t.days == pytest.approx((10.0, 45.0, 50.0, 12.0, 10.0))
    assert t.days[:2] == (10.0, 45.0)
    assert t.observed == (True, True, False, False, False)
    assert (t.landings, t.matured, t.repaired, t.repaired_in_window, t.repairing) == (5, 3, 2, 1, 3)
    assert all(type(d) is float for d in t.days) and all(type(o) is bool for o in t.observed)


def test_c8_22_the_entries_follow_branch_order_not_time() -> None:
    landings = [
        h.landing(1, when=h.at(days=2)),
        h.landing(2, when=h.at(days=1, hours=6)),
        h.landing(3, when=h.at(days=3)),
    ]
    linked = h.run_link(landings)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=10)), "labeled")
    assert t.days == pytest.approx((8.0, 8.75, 7.0))


# --- C8.23 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("by", [None, "class", "node"])
def test_c8_23_tally_returns_a_tuple_of_tally_holding_strings_whole_numbers_and_two_tuples(
    by: Any,
) -> None:
    landings, linked = four_bases()
    tallies = h.run_tally(landings, linked=linked, as_of=AS_OF, by=by)
    assert type(tallies) is tuple and tallies
    for t in tallies:
        assert type(t) is h.D().Tally
        assert type(t.family) is str and type(t.group) is str
        for value in (
            t.landings,
            t.matured,
            t.repairing,
            t.issue_repairs,
            t.repaired,
            t.repaired_in_window,
        ):
            assert type(value) is int
        assert type(t.days) is tuple and all(type(d) is float for d in t.days)
        assert type(t.observed) is tuple and all(type(o) is bool for o in t.observed)
        assert len(t.days) == len(t.observed) == t.landings


# --- C8.20 ---------------------------------------------------------------------------------------


def test_c8_20_a_landing_after_as_of_is_not_counted_and_neither_is_a_link_from_it() -> None:
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=40)),
        h.landing(3, pr=13, when=h.at(days=45), repairs=[h.ref(11)]),
    ]
    linked = h.run_link(landings)
    t = by_family(h.run_tally(landings, linked=linked, as_of=h.at(days=44)))
    for family in FAMILIES:
        assert t[family].landings == 2 and len(t[family].days) == 2, family
        assert zero(t[family]), family
    on_the_edge = by_family(h.run_tally(landings, linked=linked, as_of=h.at(days=45)))
    assert on_the_edge["labeled"].landings == 3 and on_the_edge["labeled"].repaired == 1


def test_c8_20_matured_counts_landings_at_least_the_window_old_and_repaired_in_window_only_matured_ones() -> (
    None
):
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=10)),
        h.landing(3, pr=13, when=h.at(days=12), repairs=[h.ref(11), h.ref(12)]),
    ]
    linked = h.run_link(landings)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=30)), "labeled")
    assert (t.landings, t.matured, t.repaired, t.repaired_in_window) == (3, 1, 2, 1)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=30, seconds=-1)), "labeled")
    assert (t.matured, t.repaired, t.repaired_in_window) == (0, 2, 0)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=40)), "labeled")
    assert (t.matured, t.repaired_in_window) == (2, 2)


def test_c8_20_a_repair_on_the_window_s_edge_is_within_it() -> None:
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=30), repairs=[h.ref(11)]),
    ]
    linked = h.run_link(landings)
    assert linked.links[0].days == 30.0
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=90)), "labeled")
    assert (t.repaired, t.repaired_in_window) == (1, 1)
    t = h.one(h.run_tally(landings, linked=linked, as_of=h.at(days=90), window_days=29), "labeled")
    assert (t.repaired, t.repaired_in_window) == (1, 0)


@given(
    st.lists(st.integers(min_value=-20 * 60, max_value=20 * 24 * 60), min_size=1, max_size=7),
    st.integers(min_value=-5 * 24 * 60, max_value=90 * 24 * 60),
    st.integers(min_value=1, max_value=40),
    st.data(),
)
def test_c8_20_counted_matured_and_repaired_in_window_follow_as_of_and_the_window(
    steps: list[int], as_of_minutes: int, window: int, data: st.DataObject
) -> None:
    times: list[Any] = []
    latest = None
    for minutes in steps:
        when = h.at() if latest is None else latest + timedelta(minutes=minutes)
        times.append(when)
        latest = when if latest is None else max(latest, when)
    count = len(times)
    landings = [h.landing(n, when=times[n - 1]) for n in range(1, count + 1)]
    pairs = data.draw(
        st.lists(
            st.tuples(st.integers(1, count), st.integers(1, count)).filter(lambda p: p[1] < p[0]),
            max_size=6,
        )
    )
    linked = h.run_link(landings, confirmed=[(ID(a), ID(b)) for a, b in pairs])
    as_of = h.at(minutes=as_of_minutes)
    t = h.one(h.run_tally(landings, linked=linked, as_of=as_of, window_days=window), "confirmed")

    counted = [n for n in range(1, count + 1) if times[n - 1] <= as_of]
    matured = [n for n in counted if as_of - times[n - 1] >= timedelta(days=window)]
    links = [(h.number(x.repairing), h.number(x.repaired), x.days) for x in linked.links]
    live = [(a, b, d) for a, b, d in links if a in counted and b in counted]
    smallest = {b: min(d for _, bb, d in live if bb == b) for _, b, _ in live}
    assert t.landings == len(counted)
    assert t.matured == len(matured)
    assert t.repaired == len(smallest)
    assert t.repairing == len({a for a, _, _ in live})
    assert t.repaired_in_window == len(
        [n for n in matured if any(b == n and d <= window for _, b, d in live)]
    )
    assert t.observed == tuple(n in smallest for n in counted)
    for n, got in zip(counted, t.days, strict=True):
        assert got == (
            smallest[n]
            if n in smallest
            else pytest.approx((as_of - times[n - 1]).total_seconds() / 86400)
        )


@pytest.mark.parametrize("bad", [0, -1, 1.5, "30", None])
def test_c8_20_window_days_is_a_positive_whole_number(bad: Any) -> None:
    landings = [h.landing(1)]
    with pytest.raises(ValueError) as refused:
        h.D().tally(
            tuple(landings), linked=h.run_link(landings), as_of=AS_OF, window_days=bad, by=None
        )
    assert h.is_plain_value_error(refused.value)


# --- C8.61 ---------------------------------------------------------------------------------------


def issue_case(extra_ref: Any | None, known: dict[int, str]) -> tuple[Any, ...]:
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=2), repairs=[h.ref(11)], reverts=[ID(1)]),
        h.landing(
            3,
            pr=13,
            when=h.at(days=4),
            repairs=[] if extra_ref is None else [extra_ref],
            tests_ci=1,
            product=0,
        ),
        h.landing(4, pr=14, when=h.at(days=5)),
    ]
    linked = h.run_link(landings, known=known, confirmed=[(ID(4), ID(3))])
    return h.run_tally(landings, linked=linked, as_of=AS_OF) + h.run_tally(
        landings, linked=linked, as_of=AS_OF, by="class"
    )


def test_c8_61_a_repairs_line_naming_an_issue_adds_one_repair_and_charges_no_earlier_change() -> (
    None
):
    before = issue_case(None, {})
    after = issue_case(h.ref(40), {40: "issue"})
    assert len(before) == len(after) == 20
    for old, new in zip(before, after, strict=True):
        assert (old.family, old.group) == (new.family, new.group)
        if old.family == "labeled" and old.group in ("all", "tests_ci"):
            assert new.repairing == old.repairing + 1
            assert new.issue_repairs == old.issue_repairs + 1 == 1
            assert (
                new.landings,
                new.matured,
                new.repaired,
                new.repaired_in_window,
                new.days,
                new.observed,
            ) == (
                old.landings,
                old.matured,
                old.repaired,
                old.repaired_in_window,
                old.days,
                old.observed,
            )
        else:
            assert h.counts(new) == h.counts(old), (old.family, old.group)


@pytest.mark.parametrize(
    "reason, number, repo, known",
    [
        ("other_repo", 40, "other/repo", {40: "issue"}),
        ("unknown", 40, None, {}),
        ("not_merged", 40, None, {40: "pull_unmerged"}),
        ("not_on_branch", 40, None, {40: "pull_merged"}),
        ("self", 13, None, {13: "issue"}),
        ("later", 14, None, {14: "issue"}),
    ],
)
def test_c8_61_a_line_unresolved_for_any_other_reason_changes_no_count(
    reason: str, number: int, repo: str | None, known: dict[int, str]
) -> None:
    made = h.ref(number, repo)
    before = issue_case(None, {})
    after = issue_case(made, known)
    assert [h.counts(t) for t in after] == [h.counts(t) for t in before]


def test_c8_61_an_issue_line_on_a_landing_that_already_repairs_by_label_adds_nothing() -> None:
    landings = [h.landing(1, pr=11), h.landing(2, pr=12, repairs=[h.ref(11), h.ref(40)])]
    linked = h.run_link(landings, known={40: "issue"})
    t = h.one(h.run_tally(landings, linked=linked, as_of=AS_OF), "labeled")
    assert (t.repairing, t.issue_repairs, t.repaired) == (1, 0, 1)


def test_c8_61_issue_repairs_is_zero_outside_labeled_and_an_issue_line_after_as_of_is_not_counted() -> (
    None
):
    landings = [
        h.landing(1, pr=11, when=h.at()),
        h.landing(2, pr=12, when=h.at(days=1), repairs=[h.ref(40)]),
    ]
    linked = h.run_link(landings, known={40: "issue"})
    t = by_family(h.run_tally(landings, linked=linked, as_of=AS_OF))
    assert (t["labeled"].repairing, t["labeled"].issue_repairs) == (1, 1)
    for family in ("revert", "inferred", "confirmed", "code"):
        assert (t[family].repairing, t[family].issue_repairs) == (0, 0), family
    early = h.one(h.run_tally(landings, linked=linked, as_of=h.at(hours=12)), "labeled")
    assert (early.landings, early.repairing, early.issue_repairs) == (1, 0, 0)


# --- C8.62 ---------------------------------------------------------------------------------------


def grouped() -> tuple[list[Any], Any]:
    landings = [
        h.landing(1, pr=11, nodes=("web", "api"), product=0, tests_ci=2),
        h.landing(2, pr=12, nodes=("api",), product=0, docs=1),
        h.landing(3, pr=13, nodes=(), repairs=[h.ref(11)]),
        h.landing(4, pr=14, nodes=("Zeta",), product=0, docs=0, reverts=[ID(2)]),
    ]
    return landings, h.run_link(landings)


def groups_of(tallies: Any) -> list[tuple[str, str]]:
    return [(t.family, t.group) for t in tallies]


def test_c8_62_by_none_gives_one_group_all_five_tallies_in_family_order() -> None:
    landings, linked = grouped()
    assert groups_of(h.run_tally(landings, linked=linked, as_of=AS_OF, by=None)) == [
        (f, "all") for f in FAMILIES
    ]


def test_c8_62_by_class_gives_all_three_classes_in_order_even_one_with_no_landing() -> None:
    landings = [h.landing(1, pr=11), h.landing(2, pr=12, repairs=[h.ref(11)])]
    tallies = h.run_tally(landings, linked=h.run_link(landings), as_of=AS_OF, by="class")
    assert groups_of(tallies) == [(f, g) for f in FAMILIES for g in ("product", "tests_ci", "docs")]
    assert h.one(tallies, "labeled", "product").landings == 2
    assert (
        h.one(tallies, "labeled", "docs").landings == 0
        and h.one(tallies, "labeled", "docs").days == ()
    )


def test_c8_62_by_node_gives_each_node_in_text_order_then_none_and_counts_a_landing_in_each_of_its_nodes() -> (
    None
):
    landings, linked = grouped()
    tallies = h.run_tally(landings, linked=linked, as_of=AS_OF, by="node")
    order = ["Zeta", "api", "web", "(none)"]
    assert groups_of(tallies) == [(f, g) for f in FAMILIES for g in order]
    assert [h.one(tallies, "labeled", g).landings for g in order] == [1, 2, 1, 1]


def test_c8_62_a_link_across_groups_adds_to_repairing_in_the_repairer_s_group_and_to_repaired_in_the_repaired_s() -> (
    None
):
    landings, linked = grouped()
    assert h.links_of(linked) == [(3, 1, "labeled"), (4, 2, "revert")]
    by_node = h.run_tally(landings, linked=linked, as_of=AS_OF, by="node")
    labeled = {g: h.one(by_node, "labeled", g) for g in ("Zeta", "api", "web", "(none)")}
    assert {g: (t.repairing, t.repaired) for g, t in labeled.items()} == {
        "Zeta": (0, 0),
        "api": (0, 1),
        "web": (0, 1),
        "(none)": (1, 0),
    }
    revert = {g: h.one(by_node, "revert", g) for g in ("Zeta", "api", "web", "(none)")}
    assert {g: (t.repairing, t.repaired) for g, t in revert.items()} == {
        "Zeta": (1, 0),
        "api": (0, 1),
        "web": (0, 0),
        "(none)": (0, 0),
    }
    by_class = h.run_tally(landings, linked=linked, as_of=AS_OF, by="class")
    assert {
        g: (h.one(by_class, "labeled", g).repairing, h.one(by_class, "labeled", g).repaired)
        for g in ("product", "tests_ci", "docs")
    } == {"product": (1, 0), "tests_ci": (0, 1), "docs": (0, 0)}
    assert {
        g: (h.one(by_class, "code", g).repairing, h.one(by_class, "code", g).repaired)
        for g in ("product", "tests_ci", "docs")
    } == {"product": (0, 0), "tests_ci": (0, 0), "docs": (1, 1)}


def test_c8_62_a_mapping_groups_by_the_caller_s_names_then_none_for_a_landing_absent_or_given_none() -> (
    None
):
    landings, linked = grouped()
    mapping = {ID(1): ("north", "tests"), ID(2): ("east",), ID(3): (), ID(9): ("ghost",)}
    tallies = h.run_tally(landings, linked=linked, as_of=AS_OF, by=mapping)
    order = ["east", "north", "tests", "(none)"]
    assert groups_of(tallies) == [(f, g) for f in FAMILIES for g in order]
    assert [h.one(tallies, "labeled", g).landings for g in order] == [1, 1, 1, 2]
    covered = {ID(1): ("b",), ID(2): ("a",), ID(3): ("a",), ID(4): ("b", "a")}
    assert [t.group for t in h.run_tally(landings, linked=linked, as_of=AS_OF, by=covered)][:2] == [
        "a",
        "b",
    ]
    assert "(none)" not in [
        t.group for t in h.run_tally(landings, linked=linked, as_of=AS_OF, by=covered)
    ]


def test_c8_62_none_appears_only_for_a_counted_landing_with_no_group() -> None:
    landings = [
        h.landing(1, when=h.at(), nodes=("api",)),
        h.landing(2, when=h.at(days=5), nodes=()),
    ]
    linked = h.run_link(landings)
    assert [
        t.group for t in h.run_tally(landings, linked=linked, as_of=h.at(days=1), by="node")
    ] == ["api"] * 5
    assert [
        t.group for t in h.run_tally(landings, linked=linked, as_of=h.at(days=6), by="node")
    ] == ["api", "(none)"] * 5


def test_c8_62_with_no_counted_landing_none_and_class_give_zeros_and_node_and_a_mapping_give_nothing() -> (
    None
):
    landings = [h.landing(1, when=h.at(days=5), nodes=("api",))]
    linked = h.run_link(landings)
    for by, groups in ((None, ["all"]), ("class", ["product", "tests_ci", "docs"])):
        tallies = h.run_tally(landings, linked=linked, as_of=h.at(), by=by)
        assert groups_of(tallies) == [(f, g) for f in FAMILIES for g in groups]
        for t in tallies:
            assert h.counts(t) == (0, 0, 0, 0, 0, 0, (), ())
    assert h.run_tally(landings, linked=linked, as_of=h.at(), by="node") == ()
    assert h.run_tally(landings, linked=linked, as_of=h.at(), by={ID(1): ("a",)}) == ()
    assert (
        h.run_tally((), linked=h.D().Linked(links=(), unresolved=()), as_of=h.at(), by="node") == ()
    )


@pytest.mark.parametrize("by", ["nodes", "classes", "all", "", 3, ["class"], ("node",)])
def test_c8_62_any_other_by_is_refused(by: Any) -> None:
    landings = [h.landing(1)]
    with pytest.raises(ValueError) as refused:
        h.run_tally(landings, linked=h.run_link(landings), as_of=AS_OF, by=by)
    assert h.is_plain_value_error(refused.value)


def test_c8_62_a_link_or_an_unresolved_line_whose_landing_is_not_among_the_landings_is_refused() -> (
    None
):
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12, repairs=[h.ref(11), h.ref(40)]),
        h.landing(3, pr=13),
    ]
    linked = h.run_link(landings, known={40: "issue"})
    with pytest.raises(h.D().InvalidLanding):
        h.run_tally(
            [landings[0], landings[2]],
            linked=h.D().Linked(links=linked.links, unresolved=()),
            as_of=AS_OF,
        )
    with pytest.raises(h.D().InvalidLanding):
        h.run_tally(
            [landings[1], landings[2]],
            linked=h.D().Linked(links=linked.links, unresolved=()),
            as_of=AS_OF,
        )
    with pytest.raises(h.D().InvalidLanding):
        h.run_tally(
            [landings[0], landings[2]],
            linked=h.D().Linked(links=(), unresolved=linked.unresolved),
            as_of=AS_OF,
        )
