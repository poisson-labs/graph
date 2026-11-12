"""The rules of change sets, case by case (CS4 spec §5: CS4.2, CS4.4, CS4.17 to CS4.20, CS4.22 to
CS4.26, CS4.28 to CS4.31, CS4.33, CS4.53, CS4.54).

Each case is written out by hand in `tests/sets_cases.py` with what the set must list. Here each
is built with `poisson_upstream.sets` and compared, and the invariant it stands for is checked on
the set's own fields.

CS4.18 depends on a sighting's id naming the event. CS1's amendment of 2026-11-12 (CS1.49) makes
that the rule for every source, so the case here reports the second deploy under its own id.
A source that reused one id for two deploys would fail CS1's kit (CS1.50) before its records
reached a set; CS4 cannot tell such a source's re-application from a single one (CS4 §10).

Frozen by Session A; Session B changes none.
"""

from __future__ import annotations

import itertools
from typing import Any

import pytest

import poisson_upstream as pu
from tests import sets_cases as cases
from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, SEARCH, S, approx, at, ch


def built(name: str, *, changes: list[Any] | None = None) -> tuple[cases.Case, Any]:
    c = cases.CASES[name]()
    given = c.changes if changes is None else changes
    made = sh.build(
        given, before=sh.before_point(c.before, when=c.before_at), close=sh.by_measurement(c.close_at), width=c.width,
    )
    return c, made


def check(name: str) -> tuple[cases.Case, Any]:
    c, made = built(name)
    sh.matches(sh.summary(made), c.expected)
    return c, made


def joined(changes: list[Any]) -> dict[str, Any]:
    return {c.key: c for c in pu.join(changes).changes}


def nodes(entries: Any) -> list[tuple[str, str]]:
    return [(e.service, e.kind) for e in entries]


# --- CS4.17 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["one_change_one_step", "one_change_seen_by_two_sources", "a_better_precision_later_sets_the_step",
     "an_approximate_sighting_beside_a_precise_one_is_ignored"],
)
def test_cs4_17_one_run_of_precise_sightings_is_one_step_at_the_change_s_time(name: str) -> None:
    c, made = check(name)
    (candidate,) = made.candidates
    (step,) = candidate.steps
    change = joined(c.changes)[step.change.key]
    assert step.change == change, "a step holds CS1's joined record, whole"
    assert (step.at, step.precision) == (change.effective_at, change.precision)


# --- CS4.18 and CS4.2 -----------------------------------------------------------------------------


def test_cs4_18_applied_rolled_back_and_applied_again_is_one_candidate_not_rolled_back() -> None:
    _, made = check("applied_rolled_back_applied_again")
    (candidate,) = made.candidates
    assert (candidate.before, candidate.after, candidate.versions) == ("A", "B", ("B", "A"))
    assert made.rolled_back == ()
    assert len(candidate.steps) == 3
    assert candidate.steps[0].change == candidate.steps[2].change, "the same change, two steps"


def test_cs4_18_the_second_application_by_another_source_also_breaks_the_run() -> None:
    b_git = ch("A", "B", 5, source="git")
    a_git = ch("B", "A", 10, source="git")
    b_hud = ch("A", "B", 15, source="hud")
    made = sh.build([b_hud, a_git, b_git], before=sh.before_point({PRICING: "A"}))
    (candidate,) = made.candidates
    assert candidate.versions == ("B", "A")
    assert candidate.after == "B"


@pytest.mark.parametrize("name", ["applied_rolled_back_applied_again", "a_chain_across_sources", "a_late_step_and_a_step_inside_make_one_candidate"])
def test_cs4_02_several_changes_to_one_node_are_one_candidate(name: str) -> None:
    _, made = check(name)
    assert len(made.candidates) == 1
    (candidate,) = made.candidates
    assert len(candidate.steps) >= 2
    assert candidate.versions == tuple(s.change.after for s in candidate.steps[:-1])


def test_cs4_02_no_set_has_two_candidates_for_one_node() -> None:
    changes = [ch("v0", "v1", 5), ch("v1", "v2", 10, source="hud"), ch("v2", "v3", 15, source="otel"),
               ch("s0", "s1", 6, node=SEARCH), ch("s1", "s2", 9, node=SEARCH, source="hud")]
    made = sh.build(changes, before=sh.before_point({PRICING: "v0"}))
    assert len(nodes(made.candidates)) == len(set(nodes(made.candidates))) == 2


# --- CS4.19 ---------------------------------------------------------------------------------------


def test_cs4_19_a_step_at_exactly_the_before_point_is_not_in_the_set() -> None:
    _, made = check("a_step_at_the_before_point_is_earlier")
    assert made.candidates == () and made.rolled_back == () and made.held == ()


def test_cs4_19_a_step_at_exactly_the_close_is_in_and_one_after_is_nowhere() -> None:
    c, made = check("a_step_at_the_close_is_in_and_one_after_is_nowhere")
    after_close = c.changes[1]
    listed = [s.change.key for e in made.candidates for s in e.steps] + [h.change.key for h in made.held]
    assert after_close.key not in listed
    assert after_close.key not in sh.S().to_json(made)


# --- CS4.20 ---------------------------------------------------------------------------------------


def test_cs4_20_an_earlier_step_after_the_anchor_is_in_the_set_and_late() -> None:
    c, made = check("late_steps_after_the_anchor_are_in")
    (candidate,) = made.candidates
    assert candidate.late is True
    assert [s.late for s in candidate.steps] == [True]
    older, anchor, _ = c.changes
    listed = sh.S().to_json(made)
    assert older.key not in listed and anchor.key not in listed


@pytest.mark.parametrize("name", ["no_late_step_when_the_version_is_not_known", "no_late_step_without_an_anchor"])
def test_cs4_20_no_earlier_step_is_in_the_set_without_a_known_version_and_an_anchor(name: str) -> None:
    _, made = check(name)
    assert made.candidates == () and made.rolled_back == () and made.held == ()


def test_cs4_20_a_step_inside_the_set_is_not_late() -> None:
    _, made = check("a_late_step_and_a_step_inside_make_one_candidate")
    (candidate,) = made.candidates
    assert [s.late for s in candidate.steps] == [True, False]
    assert candidate.late is True


def test_cs4_20_a_candidate_with_no_late_step_is_not_late() -> None:
    _, made = check("a_chain_across_sources")
    assert made.candidates[0].late is False
    assert all(s.late is False for s in made.candidates[0].steps)


# --- CS4.22 to CS4.26 -------------------------------------------------------------------------------


def test_cs4_22_before_is_the_before_point_s_when_it_knows_one() -> None:
    _, made = check("the_before_point_knows_better_than_the_first_step")
    (candidate,) = made.candidates
    assert candidate.before == "v0"
    assert candidate.steps[0].change.before == "v7"


def test_cs4_22_before_is_the_first_step_s_when_the_before_point_does_not_know() -> None:
    _, made = check("a_chain_across_sources")
    (candidate,) = made.candidates
    assert candidate.before == candidate.steps[0].change.before == "v0"


def test_cs4_22_after_key_and_time_are_the_last_step_s() -> None:
    _, made = check("a_chain_across_sources")
    (candidate,) = made.candidates
    last = candidate.steps[-1]
    assert candidate.after == last.change.after
    assert candidate.key == last.change.key
    assert candidate.at == last.at


def test_cs4_23_a_chain_across_two_sources_is_one_candidate_naming_both() -> None:
    _, made = check("a_chain_across_sources")
    (candidate,) = made.candidates
    assert (candidate.before, candidate.after, candidate.versions) == ("v0", "v2", ("v1",))
    assert candidate.sources == ("git", "hud")


def test_cs4_24_a_break_is_recorded_and_nothing_is_dropped() -> None:
    _, made = check("a_break_is_recorded_and_the_candidate_kept")
    (candidate,) = made.candidates
    assert candidate.breaks == (1,)
    assert (candidate.before, candidate.after) == ("v0", "v3")
    assert len(candidate.steps) == 3
    assert made.held == ()


def test_cs4_24_a_break_at_the_first_step_is_against_the_measured_version() -> None:
    _, made = check("the_before_point_knows_better_than_the_first_step")
    assert made.candidates[0].breaks == (0,)


def test_cs4_24_a_step_whose_before_is_unknown_is_never_a_break() -> None:
    made = sh.build([ch(None, "v1", 5), ch(None, "v2", 10)], before=sh.before_point({PRICING: "v0"}))
    assert made.candidates[0].breaks == ()


@pytest.mark.parametrize(
    "name",
    ["pinnable_from_the_ends_only", "pinnable_never_wider_than_its_steps",
     "no_before_pin_when_the_first_step_does_not_start_at_the_measured_version",
     "no_before_pin_when_the_candidate_s_before_is_none"],
)
def test_cs4_25_pinnable_is_derived_from_the_ends_and_never_wider(name: str) -> None:
    _, made = check(name)
    (candidate,) = made.candidates
    first, last = candidate.steps[0].change, candidate.steps[-1].change
    assert candidate.pinnable <= (first.pinnable & {"before"}) | (last.pinnable & {"after"})
    if candidate.before is None or first.before != candidate.before:
        assert "before" not in candidate.pinnable


def test_cs4_26_an_unknown_measured_version_is_never_rolled_back() -> None:
    _, made = check("unknown_measured_version_is_a_candidate_from_none")
    assert made.rolled_back == ()
    assert made.candidates[0].before is None


def test_cs4_26_a_lone_change_from_nothing_known_is_a_candidate_from_none() -> None:
    made = sh.build([ch(None, "v1", 5)])
    (candidate,) = made.candidates
    assert (candidate.before, candidate.after) == (None, "v1")


# --- CS4.4 -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["rolled_back_inside_the_set", "rolled_back_to_the_first_step_s_before"])
def test_cs4_04_a_node_that_ends_where_it_was_measured_is_rolled_back_not_a_candidate(name: str) -> None:
    _, made = check(name)
    assert made.candidates == ()
    (entry,) = made.rolled_back
    assert entry.version == "v0"
    assert entry.at == entry.steps[-1].at
    assert entry.versions == ("v1",)


# --- CS4.28 ----------------------------------------------------------------------------------------


def test_cs4_28_candidates_and_rolled_back_are_in_order_of_time_then_key() -> None:
    changes = [ch("s0", "s1", 20, node=SEARCH), ch("v0", "v1", 10), ch("c0", "c1", 10, node=sh.PRICING_CONFIG),
               ch("v1", "v2", 25), ch("r0", "r1", 3, node=("ranker", "model")), ch("r1", "r0", 4, node=("ranker", "model")),
               ch("q0", "q1", 2, node=("queue", "flag")), ch("q1", "q0", 28, node=("queue", "flag"))]
    made = sh.build(changes, before=sh.before_point({("ranker", "model"): "r0", ("queue", "flag"): "q0"}))
    order = [(c.at, c.key) for c in made.candidates]
    assert order == sorted(order) and len(order) == 3
    rolled = [(r.at, r.steps[-1].change.key) for r in made.rolled_back]
    assert rolled == sorted(rolled) and len(rolled) == 2


def test_cs4_28_held_changes_are_in_order_of_time_then_key() -> None:
    _, made = check("a_tie_holds_the_node_s_other_changes_in_the_set")
    order = [(h.change.effective_at, h.change.key) for h in made.held]
    assert order == sorted(order) and len(order) == 3


def test_cs4_28_conflicts_are_in_order_of_key_then_field() -> None:
    reports = [
        ch("v0", "v1", 5, source="git"), ch("v9", "v1", 5, source="hud"),
        ch("s0", "s1", 6, node=SEARCH, source="git"), ch("s7", "s1", 6, node=SEARCH, source="hud"),
        sh.h.change(service="pricing", before="v1", after="v2", source="git", id="g2", when=at(8),
                    scope=pu.Scope(fraction=0.5, random=True)),
        sh.h.change(service="pricing", before="v8", after="v2", source="hud", id="h2", when=at(8),
                    scope=pu.Scope(fraction=0.25, random=False)),
    ]
    made = sh.build(reports)
    order = [(c.key, c.field) for c in made.conflicts]
    assert order == sorted(order)
    assert len(order) == 4
    listed_keys = {s.change.key for e in made.candidates for s in e.steps}
    assert {c.key for c in made.conflicts} <= listed_keys


def test_cs4_28_a_set_carries_only_the_conflicts_of_the_changes_it_lists() -> None:
    inside = [ch("v0", "v1", 5, source="git"), ch("v9", "v1", 5, source="hud")]
    elsewhere = [ch("s0", "s1", 50, node=SEARCH, source="git"), ch("s7", "s1", 50, node=SEARCH, source="hud")]
    made = sh.build(inside + elsewhere)
    assert {c.key for c in made.conflicts} == {inside[0].key}


# --- CS4.29 and CS4.30 -------------------------------------------------------------------------------


def test_cs4_29_steps_to_two_nodes_at_one_instant_are_each_their_own_candidate() -> None:
    _, made = check("two_nodes_at_one_instant")
    assert len(made.candidates) == 2
    assert all(len(c.steps) == 1 for c in made.candidates)
    assert [c.key for c in made.candidates] == sorted(c.key for c in made.candidates)


@pytest.mark.parametrize(
    "name",
    ["a_tie_the_links_settle", "a_tie_only_the_other_order_settles", "one_change_s_sightings_at_one_instant_are_one_step",
     "a_three_way_tie_the_links_settle"],
)
def test_cs4_30_a_same_instant_tie_is_ordered_by_its_links_whatever_order_it_was_given_in(name: str) -> None:
    c, first = check(name)
    for order in itertools.permutations(c.changes):
        _, again = built(name, changes=list(order))
        assert again == first


@pytest.mark.parametrize(
    "name", ["a_tie_neither_order_settles", "a_tie_both_orders_settle", "a_tie_holds_the_node_s_other_changes_in_the_set"]
)
def test_cs4_30_a_tie_the_links_do_not_settle_holds_the_node(name: str) -> None:
    c, made = check(name)
    assert made.candidates == () and made.rolled_back == ()
    assert {h.reason for h in made.held} == {"order_unknown"}
    for order in itertools.permutations(c.changes):
        assert built(name, changes=list(order))[1] == made


def test_cs4_30_an_unsettled_tie_cuts_its_changes_runs_at_its_instant() -> None:
    # Ruled 2026-11-12, (c).
    c, made = check("an_unsettled_tie_cuts_its_changes_runs")
    for order in itertools.permutations(c.changes):
        assert built("an_unsettled_tie_cuts_its_changes_runs", changes=list(order))[1] == made


def test_cs4_20_an_anchor_inside_an_unsettled_tie_is_no_anchor() -> None:
    # Ruled 2026-11-12, (c): nothing earlier is late, and nothing opens a set.
    c, made = check("an_anchor_inside_an_unsettled_tie_is_no_anchor")
    assert made.candidates == () and made.held == ()
    assert sh.close_time(c.changes, before=sh.before_point(c.before)) is None


def test_cs4_30_a_tie_is_never_settled_by_key() -> None:
    # Whichever of the two afters sorts first by key, neither is named as the last version.
    for afters in (("v1", "v2"), ("v2", "v1"), ("x9", "a0")):
        one = ch("v0", afters[0], 10)
        two = ch("v0", afters[1], 10)
        made = sh.build([one, two], before=sh.before_point({PRICING: "v0"}))
        assert made.candidates == ()


def test_cs4_30_a_tie_on_one_node_leaves_another_node_alone() -> None:
    one = ch("v0", "v1", 10)
    two = ch("v0", "v2", 10)
    other = ch("s0", "s1", 10, node=SEARCH)
    made = sh.build([one, two, other], before=sh.before_point({PRICING: "v0"}))
    assert nodes(made.candidates) == [SEARCH]


# --- CS4.31 and CS4.33 --------------------------------------------------------------------------------

ROWS = cases.with_invariant("CS4.31")


@pytest.mark.parametrize("name", ROWS)
def test_cs4_31_each_row_of_the_approximate_table(name: str) -> None:
    check(name)


def test_cs4_31_the_rows_include_both_ends_of_the_interval() -> None:
    assert {"approximate_ending_at_the_close_is_inside", "approximate_starting_at_the_close_crosses_it",
            "approximate_starting_at_the_before_point_crosses_it", "approximate_ending_at_the_before_point_is_wholly_before"} <= set(ROWS)


def test_cs4_33_an_approximate_change_alone_is_a_candidate_only_in_a_set_a_measurement_closed() -> None:
    _, made = check("approximate_alone_inside_joins_when_a_measurement_closed_the_set")
    assert made.close.by == "measurement"
    assert made.candidates[0].approximate is True
    alone = [approx("v0", "v1", 15)]
    assert sh.close_time(alone, before=sh.before_point({PRICING: "v0"})) is None
    rule = S().Close(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    with pytest.raises(ValueError):
        sh.build(alone, before=sh.before_point({PRICING: "v0"}), close=rule)


def test_cs4_03_an_approximate_change_never_makes_a_precise_step_late() -> None:
    # Precise steps are late only after a precise anchor (the ruling of 2026-11-12 as corrected).
    _, made = check("an_approximate_change_never_makes_a_precise_step_late")
    assert made.candidates == () and made.rolled_back == ()


# --- CS4.53 (the amendment of 2026-11-12) ---------------------------------------------------------------

PLACED = cases.with_invariant("CS4.53")


@pytest.mark.parametrize("name", PLACED)
def test_cs4_53_an_approximate_change_near_a_precise_step_is_placed_by_its_links(name: str) -> None:
    c, made = check(name)
    for order in itertools.permutations(c.changes):
        assert built(name, changes=list(order))[1] == made


def test_cs4_53_a_placed_change_keeps_its_own_time_and_precision() -> None:
    _, made = check("approximate_near_a_precise_step_placed_by_its_one_link")
    (candidate,) = made.candidates
    placed = candidate.steps[-1]
    assert (placed.at, placed.precision, placed.late) == (at(14), "approximate", False)
    assert candidate.at == at(14) < candidate.steps[0].at
    assert candidate.approximate is True


@pytest.mark.parametrize("seconds", [-60, -30, -1, 0, 1, 30, 60])
def test_cs4_53_the_place_does_not_depend_on_the_time_inside_the_uncertainty(seconds: int) -> None:
    # The precise step at 15 stays inside (14 + seconds) +- 2 minutes for every shift tried, and
    # the step at 5 stays outside.
    p = ch("v0", "v1", 15)
    a = approx("v1", "v2", 14, seconds=seconds)
    made = sh.build([a, p], before=sh.before_point({PRICING: "v0"}))
    (candidate,) = made.candidates
    assert [s.change.key for s in candidate.steps] == [p.key, a.key]
    q = ch("v2", "v3", 15)
    b = approx("v1", "v2", 15, seconds=seconds)
    made = sh.build([q, b, ch("v0", "v1", 5)], before=sh.before_point({PRICING: "v0"}))
    (candidate,) = made.candidates
    assert [s.change.key for s in candidate.steps] == [ch("v0", "v1", 5).key, b.key, q.key]


def test_cs4_53_a_held_change_leaves_the_rest_of_its_node_s_chain() -> None:
    _, made = check("approximate_near_a_precise_step_held_when_no_place_links")
    assert len(made.candidates) == 1 and len(made.held) == 1
    assert made.candidates[0].approximate is False


def test_cs4_53_a_precise_step_outside_the_uncertainty_is_not_looked_at() -> None:
    # The step at 5 does not link to the approximate change; it is outside its uncertainty, so
    # the change is placed by time after it, with a break, and not held.
    far = ch("v0", "v7", 5)
    a = approx("v1", "v2", 15)
    made = sh.build([far, a], before=sh.before_point({PRICING: "v0"}))
    (candidate,) = made.candidates
    assert [s.change.key for s in candidate.steps] == [far.key, a.key]
    assert candidate.breaks == (1,)
    assert made.held == ()


# --- CS4.54 (the anchor ruling of 2026-11-12), case by case -------------------------------------------

ANCHORED = cases.with_invariant("CS4.54")


@pytest.mark.parametrize("name", ANCHORED)
def test_cs4_54_the_anchor_counts_approximate_changes(name: str) -> None:
    check(name)


def test_cs4_54_an_approximate_anchor_moves_neither_close_time_nor_a_precise_step() -> None:
    # The correction of 2026-11-12: approximate changes count toward the anchor of approximate
    # changes only, so neither the opening nor the precise steps of a set depend on one.
    before = sh.before_point({PRICING: "v0"})
    down = approx("v1", "v0", -10)
    after = ch("v0", "v3", -5)
    assert sh.close_time([down, after], before=before) is None
    assert sh.close_time([after], before=before) is None
    anchor = ch("v9", "v0", -30)
    up = ch("v0", "v5", -8)
    with_anchor = sh.close_time([anchor, up], before=before)
    assert with_anchor is not None and with_anchor.at == sh.B0 + sh.QUIET
    assert sh.close_time([anchor, up, approx("v5", "v6", -4)], before=before) == with_anchor
