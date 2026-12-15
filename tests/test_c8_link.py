"""Tying a repair to what it repaired (C8.10 to C8.16, C8.18, C8.19, C8.60, C8.63).

`link` reads four kinds of evidence: a Repairs line (labeled), a revert line (revert), lines a
fix rewrote (inferred, only when asked for), and a pair a person confirmed (confirmed). Earlier
and later always mean the order of the landings on the branch, never their times.
"""

from __future__ import annotations

import itertools
import random
from datetime import timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import c8_helpers as h

ID = h.ident


def unresolved(linked: Any) -> list[tuple[int | str, str, str, str]]:
    """Each unresolved line, its repairing side as a landing number when it is the id of a
    numbered landing (below 1000), and as the id itself otherwise."""
    out: list[tuple[int | str, str, str, str]] = []
    for u in linked.unresolved:
        side: int | str = h.number(u.repairing)
        if side >= 1000:
            side = u.repairing
        out.append((side, u.target, u.basis, u.reason))
    return out


# --- C8.10: rule 1, labeled ------------------------------------------------------------------------


def test_c8_10_a_ref_to_the_pull_request_of_an_earlier_landing_gives_one_labeled_link() -> None:
    landings = [h.landing(1, pr=11), h.landing(2, pr=12), h.landing(3, pr=13, repairs=[h.ref(11)])]
    linked = h.run_link(landings)
    assert h.links_of(linked) == [(3, 1, "labeled")]
    assert linked.unresolved == ()
    only = linked.links[0]
    assert (only.repairing, only.repaired) == (ID(3), ID(1))
    assert only.days == pytest.approx(2 / 24)


@pytest.mark.parametrize(
    "status, reason",
    [
        ("issue", "issue"),
        ("pull_unmerged", "not_merged"),
        ("pull_merged", "not_on_branch"),
        (None, "unknown"),
    ],
)
def test_c8_10_a_number_no_landing_carries_is_unresolved_with_the_reason_known_gives(
    status: str | None, reason: str
) -> None:
    landings = [h.landing(1, pr=11), h.landing(2, pr=12, repairs=[h.ref(40)])]
    known = {} if status is None else {40: status}
    linked = h.run_link(landings, known=known)
    assert linked.links == ()
    assert unresolved(linked) == [(2, "#40", "labeled", reason)]


def test_c8_10_a_ref_to_the_landing_s_own_pull_request_is_unresolved_self() -> None:
    linked = h.run_link(
        [h.landing(1, pr=11), h.landing(2, pr=12, repairs=[h.ref(12)])], known={12: "issue"}
    )
    assert linked.links == ()
    assert unresolved(linked) == [(2, "#12", "labeled", "self")]


def test_c8_10_a_ref_to_the_pull_request_of_a_later_landing_is_unresolved_later_and_never_linked() -> (
    None
):
    landings = [h.landing(1, pr=11, repairs=[h.ref(12)]), h.landing(2, pr=12)]
    linked = h.run_link(landings, known={12: "pull_merged"})
    assert linked.links == ()
    assert unresolved(linked) == [(1, "#12", "labeled", "later")]


def test_c8_10_a_landing_that_carries_the_number_wins_over_what_known_says() -> None:
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12, repairs=[h.ref(11)]),
        h.landing(3, pr=13, repairs=[h.ref(14)]),
        h.landing(4, pr=14),
    ]
    for status in ("issue", "pull_unmerged", "pull_merged"):
        linked = h.run_link(landings, known={11: status, 14: status})
        assert h.links_of(linked) == [(2, 1, "labeled")]
        assert unresolved(linked) == [(3, "#14", "labeled", "later")]


def test_c8_10_an_issue_is_never_linked_to_the_landing_whose_pull_request_number_is_nearest() -> (
    None
):
    landings = [h.landing(1, pr=39), h.landing(2, pr=41), h.landing(3, pr=42, repairs=[h.ref(40)])]
    linked = h.run_link(landings, known={40: "issue"})
    assert linked.links == ()
    assert unresolved(linked) == [(3, "#40", "labeled", "issue")]


def test_c8_10_each_of_a_landing_s_refs_is_read_on_its_own() -> None:
    landings = [
        h.landing(1, pr=11),
        h.landing(
            2,
            pr=12,
            repairs=[
                h.ref(11),
                h.ref(12),
                h.ref(13),
                h.ref(50),
                h.ref(51),
                h.ref(52),
                h.ref(53),
                h.ref(11, "other/repo"),
            ],
        ),
        h.landing(3, pr=13),
    ]
    linked = h.run_link(
        landings, known={50: "issue", 51: "pull_unmerged", 52: "pull_merged", 11: "issue"}
    )
    assert h.links_of(linked) == [(2, 1, "labeled")]
    assert sorted(unresolved(linked)) == sorted(
        [
            (2, "#12", "labeled", "self"),
            (2, "#13", "labeled", "later"),
            (2, "#50", "labeled", "issue"),
            (2, "#51", "labeled", "not_merged"),
            (2, "#52", "labeled", "not_on_branch"),
            (2, "#53", "labeled", "unknown"),
            (2, "other/repo#11", "labeled", "other_repo"),
        ]
    )


@pytest.mark.parametrize("status", ["closed", "merged", "Issue", "", None, 3])
def test_c8_10_a_status_outside_the_three_is_refused(status: Any) -> None:
    with pytest.raises(ValueError) as refused:
        h.run_link([h.landing(1, pr=11, repairs=[h.ref(7)])], known={7: status})
    assert h.is_plain_value_error(refused.value)


# --- C8.11 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("status", [None, "issue", "pull_unmerged", "pull_merged"])
def test_c8_11_a_ref_naming_another_repo_is_always_unresolved_other_repo(
    status: str | None,
) -> None:
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12, repairs=[h.ref(11, "Other/Repo")]),
        h.landing(3, pr=13, repairs=[h.ref(12, "other/repo")]),
    ]
    known = {} if status is None else {11: status, 12: status}
    linked = h.run_link(landings, known=known)
    assert linked.links == ()
    assert unresolved(linked) == [
        (2, "Other/Repo#11", "labeled", "other_repo"),
        (3, "other/repo#12", "labeled", "other_repo"),
    ]


# --- C8.12: rule 2, revert -------------------------------------------------------------------------


def test_c8_12_a_revert_of_any_commit_of_an_earlier_landing_links_to_that_landing() -> None:
    landings = [
        h.landing(1, extra=3),
        h.landing(2),
        h.landing(3, reverts=[h.cid(1, 2)]),
        h.landing(4, reverts=[h.ident(1)]),
    ]
    linked = h.run_link(landings)
    assert h.links_of(linked) == [(3, 1, "revert"), (4, 1, "revert")]
    assert linked.unresolved == ()


def test_c8_12_a_reverted_id_no_earlier_landing_holds_is_unresolved_unknown() -> None:
    stranger = "f" * 40
    landings = [h.landing(1), h.landing(2, reverts=[stranger, h.ident(3)]), h.landing(3)]
    linked = h.run_link(landings)
    assert linked.links == ()
    assert unresolved(linked) == [
        (2, ID(3), "revert", "unknown"),
        (2, stranger, "revert", "unknown"),
    ]


def test_c8_12_a_revert_of_a_commit_inside_the_same_landing_gives_neither_a_link_nor_an_unresolved_line() -> (
    None
):
    landings = [h.landing(1), h.landing(2, extra=2, reverts=[h.cid(2, 1), h.ident(2)])]
    linked = h.run_link(landings)
    assert linked == h.D().Linked(links=(), unresolved=())


# --- C8.13 ---------------------------------------------------------------------------------------


def inferable() -> list[Any]:
    """Landing 3 is a fix that rewrote 5 product lines of landing 1."""
    return [h.landing(1), h.landing(2), h.landing(3, fix=True, rewrites=[h.rw(1, 5)])]


def test_c8_13_rule_3_gives_no_link_when_it_is_not_asked_for() -> None:
    assert h.run_link(inferable(), inferred=False) == h.D().Linked(links=(), unresolved=())
    assert h.links_of(h.run_link(inferable(), inferred=True)) == [(3, 1, "inferred")]


@given(st.integers(min_value=1, max_value=6), st.data())
def test_c8_13_rule_3_never_links_when_not_asked_for_whatever_the_landings_hold(
    count: int, data: st.DataObject
) -> None:
    landings = []
    for n in range(1, count + 1):
        targets = data.draw(
            st.lists(st.integers(min_value=1, max_value=count), unique=True, max_size=3)
        )
        rewrites = [
            h.rw(
                t,
                data.draw(st.integers(1, 50)),
                data.draw(st.sampled_from(["product", "tests_ci", "docs"])),
            )
            for t in targets
            if t != n
        ]
        landings.append(h.landing(n, fix=data.draw(st.booleans()), rewrites=rewrites))
    linked = h.run_link(landings, inferred=False)
    assert [x for x in linked.links if x.basis == "inferred"] == []


@pytest.mark.parametrize("inferred", [None, 1, 0, "yes"])
def test_c8_13_inferred_is_a_bool(inferred: Any) -> None:
    with pytest.raises(ValueError) as refused:
        h.D().link(
            (h.landing(1),), known={}, confirmed=(), inferred=inferred, window_days=30, min_lines=1
        )
    assert h.is_plain_value_error(refused.value)


# --- C8.14 ---------------------------------------------------------------------------------------


def test_c8_14_rule_3_needs_the_fix_signal() -> None:
    landings = [h.landing(1), h.landing(2, fix=False, rewrites=[h.rw(1, 50)])]
    assert h.run_link(landings, inferred=True).links == ()


@pytest.mark.parametrize(
    "number, repo, known",
    [
        (11, None, {}),
        (40, None, {40: "issue"}),
        (9, "other/repo", {}),
        (40, None, {}),
        (13, None, {}),
    ],
    ids=["resolved", "issue", "other_repo", "unknown", "self"],
)
def test_c8_14_rule_3_skips_a_landing_with_any_repairs_ref_resolved_or_not(
    number: int, repo: str | None, known: dict[int, str]
) -> None:
    ref = h.ref(number, repo)
    landings = [
        h.landing(1, pr=11),
        h.landing(2, pr=12),
        h.landing(3, pr=13, fix=True, repairs=[ref], rewrites=[h.rw(2, 30)]),
    ]
    linked = h.run_link(landings, known=known, inferred=True)
    assert [x for x in h.links_of(linked) if x[2] == "inferred"] == []


def test_c8_14_rule_3_skips_a_landing_that_reverts_another_landing_s_commit_resolved_or_not() -> (
    None
):
    landings = [
        h.landing(1),
        h.landing(2),
        h.landing(3, fix=True, reverts=[h.ident(1)], rewrites=[h.rw(2, 30)]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(3, 1, "revert")]
    stray = [
        h.landing(1),
        h.landing(2),
        h.landing(3, fix=True, reverts=["e" * 40], rewrites=[h.rw(2, 30)]),
    ]
    assert h.run_link(stray, inferred=True).links == ()


def test_c8_14_a_landing_whose_only_reverts_are_of_its_own_commits_is_not_held_back() -> None:
    landings = [
        h.landing(1),
        h.landing(2, extra=1, fix=True, reverts=[h.cid(2, 1)], rewrites=[h.rw(1, 30)]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(2, 1, "inferred")]


# --- C8.15 ---------------------------------------------------------------------------------------


def test_c8_15_the_target_with_the_most_lines_summed_over_product_and_tests_ci_wins_alone() -> None:
    landings = [
        h.landing(1),
        h.landing(2),
        h.landing(3),
        h.landing(
            4,
            fix=True,
            rewrites=[h.rw(1, 6), h.rw(2, 4), h.rw(2, 3, "tests_ci"), h.rw(3, 50, "docs")],
        ),
    ]
    linked = h.run_link(landings, inferred=True, min_lines=1)
    assert h.links_of(linked) == [(4, 2, "inferred")]
    assert linked.links[0].cls == "product"


def test_c8_15_docs_rewrites_are_never_read() -> None:
    landings = [h.landing(1), h.landing(2, fix=True, rewrites=[h.rw(1, 500, "docs")])]
    assert h.run_link(landings, inferred=True).links == ()
    landings = [
        h.landing(1),
        h.landing(2),
        h.landing(3, fix=True, rewrites=[h.rw(1, 2), h.rw(2, 1), h.rw(2, 9, "docs")]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(3, 1, "inferred")]


def test_c8_15_a_tie_goes_to_the_target_latest_in_branch_order_whatever_the_times() -> None:
    landings = [
        h.landing(1, when=h.at(hours=5)),
        h.landing(2, when=h.at(hours=4)),
        h.landing(3, when=h.at(hours=6), fix=True, rewrites=[h.rw(2, 7), h.rw(1, 7)]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(3, 2, "inferred")]


def test_c8_15_a_target_needs_min_lines() -> None:
    landings = [
        h.landing(1),
        h.landing(2),
        h.landing(3, fix=True, rewrites=[h.rw(1, 3), h.rw(2, 2), h.rw(2, 1, "tests_ci")]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True, min_lines=3)) == [(3, 2, "inferred")]
    assert h.run_link(landings, inferred=True, min_lines=4).links == ()
    only_one = [
        h.landing(1),
        h.landing(2),
        h.landing(3, fix=True, rewrites=[h.rw(1, 3), h.rw(2, 2)]),
    ]
    assert h.links_of(h.run_link(only_one, inferred=True, min_lines=3)) == [(3, 1, "inferred")]


def test_c8_15_a_target_must_be_within_the_window_the_edge_included() -> None:
    def fix_after(days: float) -> list[Any]:
        return [
            h.landing(1, when=h.at()),
            h.landing(2, when=h.at(days=days), fix=True, rewrites=[h.rw(1, 5)]),
        ]

    assert h.links_of(h.run_link(fix_after(30), inferred=True, window_days=30)) == [
        (2, 1, "inferred")
    ]
    assert h.run_link(fix_after(30.001), inferred=True, window_days=30).links == ()
    assert h.links_of(h.run_link(fix_after(30.001), inferred=True, window_days=31)) == [
        (2, 1, "inferred")
    ]


def test_c8_15_a_heavier_target_outside_the_window_leaves_the_lighter_one_inside() -> None:
    landings = [
        h.landing(1, when=h.at()),
        h.landing(2, when=h.at(days=20)),
        h.landing(3, when=h.at(days=40), fix=True, rewrites=[h.rw(1, 90), h.rw(2, 5)]),
    ]
    assert h.links_of(h.run_link(landings, inferred=True, window_days=30)) == [(3, 2, "inferred")]


def test_c8_15_a_rewrite_of_something_that_is_not_an_earlier_landing_is_left_out() -> None:
    landings = [
        h.landing(1),
        h.landing(
            2,
            fix=True,
            rewrites=[
                h.rw(3, 90),
                h.D().Rewrite(target="d" * 40, cls="product", lines=95),
                h.rw(1, 2),
            ],
        ),
        h.landing(3),
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(2, 1, "inferred")]


def test_c8_15_a_different_landing_with_the_same_time_can_be_the_target_at_day_0() -> None:
    landings = [
        h.landing(1, when=h.at()),
        h.landing(2, when=h.at(), fix=True, rewrites=[h.rw(1, 4)]),
    ]
    linked = h.run_link(landings, inferred=True)
    assert h.links_of(linked) == [(2, 1, "inferred")]
    assert linked.links[0].days == 0.0


def test_c8_15_one_inferred_link_per_landing_at_most() -> None:
    landings = [h.landing(n) for n in range(1, 6)] + [
        h.landing(6, fix=True, rewrites=[h.rw(n, 10) for n in range(1, 6)])
    ]
    assert h.links_of(h.run_link(landings, inferred=True)) == [(6, 5, "inferred")]


@given(st.integers(min_value=2, max_value=7), st.integers(min_value=1, max_value=6), st.data())
def test_c8_15_rule_3_links_the_heaviest_kept_earlier_target_and_only_it(
    count: int, min_lines: int, data: st.DataObject
) -> None:
    hours = data.draw(
        st.lists(st.integers(min_value=-20, max_value=400), min_size=count, max_size=count)
    )
    # times may step back by less than a day, never more, so the landings are accepted
    times: list[Any] = []
    latest = None
    for step in hours:
        when = (
            h.at(hours=step)
            if latest is None
            else max(h.at(hours=step), latest - timedelta(hours=23))
        )
        times.append(when)
        latest = when if latest is None else max(latest, when)
    fixer = count
    rewrites = []
    for target in data.draw(
        st.lists(st.integers(min_value=1, max_value=count + 1), unique=True, max_size=4)
    ):
        if target == fixer:
            continue
        for cls in data.draw(
            st.lists(
                st.sampled_from(["product", "tests_ci", "docs"]),
                unique=True,
                min_size=1,
                max_size=3,
            )
        ):
            rewrites.append(h.rw(target, data.draw(st.integers(1, 9)), cls))
    landings = [h.landing(n, when=times[n - 1]) for n in range(1, count)]
    landings.append(h.landing(fixer, when=times[fixer - 1], fix=True, rewrites=rewrites))
    window = data.draw(st.integers(min_value=1, max_value=20))
    linked = h.run_link(landings, inferred=True, min_lines=min_lines, window_days=window)

    sums: dict[int, int] = {}
    for w in rewrites:
        t = h.number(w.target)
        if w.cls != "docs" and t < fixer:
            sums[t] = sums.get(t, 0) + w.lines
    kept = {
        t: lines
        for t, lines in sums.items()
        if lines >= min_lines
        and max(0.0, (times[fixer - 1] - times[t - 1]).total_seconds() / 86400) <= window
    }
    expected = [] if not kept else [(fixer, max(kept, key=lambda t: (kept[t], t)), "inferred")]
    assert h.links_of(linked) == expected


# --- C8.16: rule 4, confirmed ----------------------------------------------------------------------


def test_c8_16_a_confirmed_pair_links_only_when_both_are_landings_and_the_second_is_earlier() -> (
    None
):
    landings = [h.landing(1), h.landing(2), h.landing(3)]
    stranger = "b" * 40
    pairs = [
        (ID(3), ID(1)),
        (ID(2), ID(2)),
        (ID(1), ID(3)),
        (ID(3), stranger),
        (stranger, ID(1)),
        (stranger, stranger),
    ]
    linked = h.run_link(landings, confirmed=pairs)
    assert h.links_of(linked) == [(3, 1, "confirmed")]
    assert sorted(unresolved(linked), key=str) == sorted(
        [
            (2, ID(2), "confirmed", "self"),
            (1, ID(3), "confirmed", "later"),
            (3, stranger, "confirmed", "unknown"),
            (stranger, ID(1), "confirmed", "unknown"),
            (stranger, stranger, "confirmed", "self"),
        ],
        key=str,
    )


@pytest.mark.parametrize(
    "pair",
    [
        ("a" * 40,),
        ("a" * 40, "b" * 40, "c" * 40),
        ("A" * 40, "b" * 40),
        ("a" * 40, "not an id"),
        (None, "b" * 40),
        "ab",
        None,
    ],
    ids=["one", "three", "upper", "word", "none-in-pair", "text", "none"],
)
def test_c8_16_a_pair_that_is_not_two_ids_is_refused(pair: Any) -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([h.landing(1), h.landing(2)], confirmed=[pair])


# --- C8.18 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "counts, cls",
    [
        ((3, 2, 1), "product"),
        ((1, 0, 0), "product"),
        ((0, 4, 9), "tests_ci"),
        ((0, 1, 0), "tests_ci"),
        ((0, 0, 2), "docs"),
        ((0, 0, 0), "docs"),
    ],
)
def test_c8_18_a_link_s_class_is_the_repairing_landing_s(
    counts: tuple[int, int, int], cls: str
) -> None:
    product, tests_ci, docs = counts
    landings = [
        h.landing(1, pr=11, product=0, tests_ci=0, docs=5),
        h.landing(2, pr=12, product=product, tests_ci=tests_ci, docs=docs, repairs=[h.ref(11)]),
    ]
    linked = h.run_link(landings, confirmed=[(ID(2), ID(1))])
    assert [(x.basis, x.cls) for x in linked.links] == [("labeled", cls), ("confirmed", cls)]


# --- C8.19 ---------------------------------------------------------------------------------------


def test_c8_19_two_landings_with_one_id_are_refused() -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([h.landing(1), h.landing(1, when=h.at(hours=2))])


def test_c8_19_two_landings_with_one_pull_request_are_refused_and_two_without_one_are_not() -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([h.landing(1, pr=5), h.landing(2, pr=5)])
    assert h.run_link([h.landing(1), h.landing(2), h.landing(3, pr=5)]).links == ()


def test_c8_19_a_commit_listed_by_two_landings_is_refused() -> None:
    one = h.landing(1, extra=1)
    two = h.D().Landing(
        id=ID(2),
        at=h.at(hours=2),
        pr=None,
        commits=(ID(2), h.cid(1, 1)),
        fix_signal=False,
        repairs=(),
        reverts=(),
        paths=h.paths(1),
        rewrites=(),
        nodes=(),
    )
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([one, two])
    three = h.D().Landing(
        id=ID(3),
        at=h.at(hours=3),
        pr=None,
        commits=(ID(3), ID(1)),
        fix_signal=False,
        repairs=(),
        reverts=(),
        paths=h.paths(1),
        rewrites=(),
        nodes=(),
    )
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([h.landing(1), three])


def stepping_back(steps: int, hours: float) -> list[Any]:
    return [
        h.landing(n + 1, when=h.at(days=5) - n * timedelta(hours=hours)) for n in range(steps + 1)
    ]


def test_c8_19_steps_back_of_four_hours_are_refused_at_the_step_that_passes_one_day() -> None:
    assert h.run_link(stepping_back(6, 4)).links == ()
    with pytest.raises(h.D().InvalidLanding):
        h.run_link(stepping_back(7, 4))
    with pytest.raises(h.D().InvalidLanding):
        h.run_link(stepping_back(10, 4))


def test_c8_19_a_single_step_of_23_hours_is_not_refused_and_the_latest_earlier_time_is_the_one_measured_from() -> (
    None
):
    assert h.run_link(stepping_back(1, 23)).links == ()
    assert h.run_link([h.landing(1, when=h.at()), h.landing(2, when=h.at(hours=-24))]).links == ()
    with pytest.raises(h.D().InvalidLanding):
        h.run_link([h.landing(1, when=h.at()), h.landing(2, when=h.at(hours=-24, seconds=-1))])
    with pytest.raises(h.D().InvalidLanding):
        h.run_link(
            [
                h.landing(1, when=h.at(hours=30)),
                h.landing(2, when=h.at(hours=10)),
                h.landing(3, when=h.at(hours=29)),
                h.landing(4, when=h.at(hours=5)),
            ]
        )


@pytest.mark.parametrize("field", ["window_days", "min_lines"])
@pytest.mark.parametrize("bad", [0, -1, 1.5, "30", None])
def test_c8_19_window_days_and_min_lines_are_positive_whole_numbers(field: str, bad: Any) -> None:
    arguments: dict[str, Any] = {
        "known": {},
        "confirmed": (),
        "inferred": True,
        "window_days": 30,
        "min_lines": 1,
        field: bad,
    }
    with pytest.raises(ValueError) as refused:
        h.D().link((h.landing(1),), **arguments)
    assert h.is_plain_value_error(refused.value)


# --- C8.60 ---------------------------------------------------------------------------------------


def test_c8_60_a_repair_whose_clock_is_behind_its_target_links_at_day_0_on_every_basis() -> None:
    target = h.landing(1, pr=11, extra=1, when=h.at(hours=12))
    repair = h.landing(
        2,
        pr=12,
        when=h.at(hours=10),
        repairs=[h.ref(11)],
        reverts=[h.cid(1, 1)],
        fix=True,
        rewrites=[h.rw(1, 9)],
    )
    linked = h.run_link([target, repair], confirmed=[(ID(2), ID(1))], inferred=True)
    assert h.links_of(linked) == [(2, 1, "labeled"), (2, 1, "revert"), (2, 1, "confirmed")]
    assert [x.days for x in linked.links] == [0.0, 0.0, 0.0]
    clean = h.landing(2, pr=12, when=h.at(hours=10), fix=True, rewrites=[h.rw(1, 9)])
    inferred = h.run_link([target, clean], inferred=True)
    assert h.links_of(inferred) == [(2, 1, "inferred")]
    assert inferred.links[0].days == 0.0


def test_c8_60_rule_3_never_links_a_landing_to_one_after_it_on_the_branch_whatever_their_times() -> (
    None
):
    fix = h.landing(1, when=h.at(hours=12), fix=True, rewrites=[h.rw(2, 40)])
    later_on_branch = h.landing(2, when=h.at(hours=10))
    linked = h.run_link([fix, later_on_branch], inferred=True)
    assert linked.links == ()


def test_c8_60_reverts_and_confirmed_pairs_read_branch_order_not_time() -> None:
    early_clock_late_place = [
        h.landing(1, when=h.at(hours=12), reverts=[h.ident(2)]),
        h.landing(2, when=h.at(hours=10)),
    ]
    linked = h.run_link(early_clock_late_place, confirmed=[(ID(1), ID(2))])
    assert linked.links == ()
    assert unresolved(linked) == [(1, ID(2), "revert", "unknown"), (1, ID(2), "confirmed", "later")]


@given(
    st.lists(st.integers(min_value=-23 * 60, max_value=3 * 24 * 60), min_size=2, max_size=6),
    st.data(),
)
def test_c8_60_no_link_has_a_negative_days_and_no_link_points_forward(
    steps: list[int], data: st.DataObject
) -> None:
    times: list[Any] = []
    latest = None
    for minutes in steps:
        when = h.at() if latest is None else latest + timedelta(minutes=minutes)
        times.append(when)
        latest = when if latest is None else max(latest, when)
    count = len(times)
    landings = []
    for n in range(1, count + 1):
        others = [m for m in range(1, count + 1) if m != n]
        landings.append(
            h.landing(
                n,
                when=times[n - 1],
                pr=100 + n,
                fix=data.draw(st.booleans()),
                repairs=[
                    h.ref(100 + m)
                    for m in data.draw(st.lists(st.sampled_from(others), unique=True, max_size=2))
                ],
                reverts=[
                    ID(m)
                    for m in data.draw(st.lists(st.sampled_from(others), unique=True, max_size=2))
                ],
                rewrites=[
                    h.rw(m, 5)
                    for m in data.draw(st.lists(st.sampled_from(others), unique=True, max_size=2))
                ],
            )
        )
    pairs = data.draw(st.lists(st.tuples(st.integers(1, count), st.integers(1, count)), max_size=4))
    linked = h.run_link(
        landings, confirmed=[(ID(a), ID(b)) for a, b in pairs], inferred=True, window_days=400
    )
    for x in linked.links:
        assert type(x.days) is float and x.days >= 0.0
        assert h.number(x.repaired) < h.number(x.repairing)
        span = (
            times[h.number(x.repairing) - 1] - times[h.number(x.repaired) - 1]
        ).total_seconds() / 86400
        assert x.days == max(0.0, span)


# --- C8.63 ---------------------------------------------------------------------------------------


def test_c8_63_linked_holds_two_tuples_of_strings_as_given() -> None:
    landings = [
        h.landing(1, pr=11, extra=1),
        h.landing(2, pr=12, repairs=[h.ref(11), h.ref(30)], reverts=[h.cid(1, 1)]),
    ]
    linked = h.run_link(landings)
    assert type(linked) is h.D().Linked
    assert type(linked.links) is tuple and type(linked.unresolved) is tuple
    for x in linked.links:
        assert type(x) is h.D().Link
        assert all(type(v) is str for v in (x.repairing, x.repaired, x.basis, x.cls))
    for u in linked.unresolved:
        assert type(u) is h.D().Unresolved
        assert all(type(v) is str for v in (u.repairing, u.target, u.basis, u.reason))


def test_c8_63_two_reverted_commits_of_one_landing_give_one_link() -> None:
    landings = [h.landing(1, extra=2), h.landing(2, reverts=[h.cid(1, 1), h.cid(1, 2), h.ident(1)])]
    assert h.links_of(h.run_link(landings)) == [(2, 1, "revert")]


def test_c8_63_a_pair_confirmed_twice_gives_one_link_and_an_unresolved_pair_twice_gives_one_line() -> (
    None
):
    stranger = "a" * 40
    landings = [h.landing(1), h.landing(2)]
    linked = h.run_link(
        landings, confirmed=[(ID(2), ID(1)), (ID(2), ID(1)), (stranger, ID(1)), (stranger, ID(1))]
    )
    assert h.links_of(linked) == [(2, 1, "confirmed")]
    assert unresolved(linked) == [(stranger, ID(1), "confirmed", "unknown")]


def ordered_case() -> tuple[list[Any], dict[int, str], list[tuple[str, str]]]:
    stranger_a, stranger_b = "a" * 40, "1" + "0" * 39
    landings = [
        h.landing(1, pr=11, extra=1),
        h.landing(2, pr=12),
        h.landing(
            3,
            pr=13,
            repairs=[h.ref(12), h.ref(11), h.ref(60), h.ref(13), h.ref(61), h.ref(5, "x/y")],
            reverts=[h.cid(1, 1), "9" * 40],
        ),
        h.landing(4, pr=14, fix=True, rewrites=[h.rw(2, 6), h.rw(1, 2)]),
        h.landing(5, pr=15, repairs=[h.ref(62)]),
    ]
    known = {62: "pull_unmerged", 60: "issue", 61: "pull_merged"}
    confirmed = [
        (ID(5), ID(2)),
        (ID(4), ID(1)),
        (stranger_b, ID(1)),
        (ID(5), ID(1)),
        (stranger_a, ID(2)),
        (ID(1), ID(4)),
        (ID(4), ID(4)),
        (ID(4), ID(2)),
    ]
    return landings, known, confirmed


def test_c8_63_links_and_unresolved_lines_are_in_their_stated_orders() -> None:
    landings, known, confirmed = ordered_case()
    linked = h.run_link(landings, known=known, confirmed=confirmed, inferred=True)
    assert h.links_of(linked) == [
        (3, 1, "labeled"),
        (3, 1, "revert"),
        (3, 2, "labeled"),
        (4, 1, "confirmed"),
        (4, 2, "inferred"),
        (4, 2, "confirmed"),
        (5, 1, "confirmed"),
        (5, 2, "confirmed"),
    ]
    stranger_a, stranger_b = "a" * 40, "1" + "0" * 39
    assert unresolved(linked) == [
        (1, ID(4), "confirmed", "later"),
        (3, "#13", "labeled", "self"),
        (3, "#60", "labeled", "issue"),
        (3, "#61", "labeled", "not_on_branch"),
        (3, "x/y#5", "labeled", "other_repo"),
        (3, "9" * 40, "revert", "unknown"),
        (4, ID(4), "confirmed", "self"),
        (5, "#62", "labeled", "not_merged"),
        (stranger_b, ID(1), "confirmed", "unknown"),
        (stranger_a, ID(2), "confirmed", "unknown"),
    ]


def test_c8_63_neither_order_depends_on_the_order_of_confirmed_or_of_known_s_keys() -> None:
    landings, known, confirmed = ordered_case()
    first = h.run_link(landings, known=known, confirmed=confirmed, inferred=True)
    shuffler = random.Random(8)
    for _ in range(12):
        pairs = confirmed[:]
        shuffler.shuffle(pairs)
        keys = list(known)
        shuffler.shuffle(keys)
        assert (
            h.run_link(landings, known={k: known[k] for k in keys}, confirmed=pairs, inferred=True)
            == first
        )
    for pairs in itertools.islice(itertools.permutations(confirmed[:5]), 0, 120, 7):
        assert (
            h.run_link(landings, known=known, confirmed=[*pairs, *confirmed[5:]], inferred=True)
            == first
        )
