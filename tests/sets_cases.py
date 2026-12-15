"""Hand-written cases of the rules of change sets, each with what the set must list.

Every case is written out by hand from the rules, not from the reference. Two kinds of test read
them: the change-set tests, which build the
set with `poisson_graph.sets` and compare, and `tests/test_cs4_reference.py`, which checks the
slow reference against the same expectations so that the reference the generated tests lean on
is held to the hand-written reading.

Times are minutes from 14:00 UTC. Unless a case says otherwise the set is (0, 30], closed by a
measurement, and an approximate time is good to two minutes either side.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, SEARCH, approx, ch, steps


@dataclass
class Case:
    changes: list[Any]
    expected: dict[str, Any]
    before: dict[tuple[str, str], str] = field(default_factory=dict)
    before_at: datetime = sh.B0
    close_at: datetime = sh.C0
    width: timedelta = sh.WIDTH
    invariants: tuple[str, ...] = ()


CASES: dict[str, Callable[[], Case]] = {}


def case(*invariants: str) -> Callable[[Callable[[], Case]], Callable[[], Case]]:
    def register(make: Callable[[], Case]) -> Callable[[], Case]:
        def made() -> Case:
            c = make()
            c.invariants = invariants
            return c

        CASES[make.__name__] = made
        return made

    return register


# --- steps, and the interval ---------------------------------------------------------------------


@case("CS4.17")
def one_change_one_step() -> Case:
    c1 = ch("v0", "v1", 5)
    return Case(
        [c1], {"candidates": [dict(before="v0", after="v1", steps=steps((c1, 5)), versions=())]}
    )


@case("CS4.17", "CS4.23")
def one_change_seen_by_two_sources() -> Case:
    git = ch("v0", "v1", 5, source="git")
    hub = ch("v0", "v1", 6, source="hub", precision="minute")
    return Case(
        [git, hub],
        {"candidates": [dict(after="v1", steps=steps((git, 5)), sources=("git", "hub"))]},
    )


@case("CS4.17")
def a_better_precision_later_sets_the_step() -> Case:
    # One run of one change: the step is the run's first sighting in CS1's sighting order.
    hub = ch("v0", "v1", 5, source="hub", precision="minute")
    git = ch("v0", "v1", 7, source="git", precision="exact")
    return Case([hub, git], {"candidates": [dict(steps=steps((git, 7)))]})


@case("CS4.17")
def an_approximate_sighting_beside_a_precise_one_is_ignored() -> Case:
    exact = ch("v0", "v1", 10, source="git")
    vague = approx("v0", "v1", 29, source="otel")  # alone it would straddle the close
    return Case([exact, vague], {"candidates": [dict(steps=steps((exact, 10)), approximate=False)]})


@case("CS4.18", "CS4.2")
def applied_rolled_back_applied_again() -> Case:
    b1 = ch("A", "B", 5, id="push-1")
    a = ch("B", "A", 10, id="push-2")
    b2 = ch("A", "B", 15, id="push-3")
    return Case(
        [b1, a, b2],
        {
            "candidates": [
                dict(
                    before="A",
                    after="B",
                    steps=steps((b1, 5), (a, 10), (b2, 15)),
                    versions=("B", "A"),
                    breaks=(),
                )
            ]
        },
        before={PRICING: "A"},
    )


@case("CS4.19")
def a_step_at_the_before_point_is_earlier() -> Case:
    at_b = ch("v0", "v1", 0)
    return Case([at_b], {})


@case("CS4.19")
def a_step_at_the_close_is_in_and_one_after_is_nowhere() -> Case:
    at_c = ch("v0", "v1", 30)
    after_c = ch("v1", "v2", 30, seconds=1)
    return Case([at_c, after_c], {"candidates": [dict(after="v1", steps=steps((at_c, 30)))]})


# --- late steps --------------------------------------------------------------------------------


@case("CS4.20")
def late_steps_after_the_anchor_are_in() -> Case:
    older = ch("v9", "v0", -20)
    anchor = ch("v0", "v1", -10)
    late = ch("v1", "v2", -5)
    return Case(
        [older, anchor, late],
        {
            "candidates": [
                dict(before="v1", after="v2", steps=steps((late, -5, "exact", True)), late=True)
            ]
        },
        before={PRICING: "v1"},
    )


@case("CS4.20")
def no_late_step_when_the_version_is_not_known() -> Case:
    return Case([ch("v0", "v1", -10), ch("v1", "v2", -5)], {})


@case("CS4.20")
def no_late_step_without_an_anchor() -> Case:
    return Case([ch("v0", "v1", -10), ch("v1", "v2", -5)], {}, before={PRICING: "v7"})


@case("CS4.20", "CS4.22")
def a_late_step_and_a_step_inside_make_one_candidate() -> Case:
    anchor = ch("v0", "v1", -10)
    late = ch("v1", "v2", -5)
    inside = ch("v2", "v3", 5)
    return Case(
        [anchor, late, inside],
        {
            "candidates": [
                dict(
                    before="v1",
                    after="v3",
                    steps=steps((late, -5, "exact", True), (inside, 5)),
                    versions=("v2",),
                    late=True,
                )
            ]
        },
        before={PRICING: "v1"},
    )


# --- candidates, chains, breaks, rolled back ----------------------------------------------------


@case("CS4.23", "CS4.2")
def a_chain_across_sources() -> Case:
    git = ch("v0", "v1", 5, source="git")
    hub = ch("v1", "v2", 10, source="hub")
    return Case(
        [git, hub],
        {
            "candidates": [
                dict(before="v0", after="v2", versions=("v1",), sources=("git", "hub"), breaks=())
            ]
        },
    )


@case("CS4.4")
def rolled_back_inside_the_set() -> Case:
    up = ch("v0", "v1", 5)
    down = ch("v1", "v0", 10)
    return Case(
        [up, down],
        {"rolled_back": [dict(version="v0", steps=steps((up, 5), (down, 10)), versions=("v1",))]},
        before={PRICING: "v0"},
    )


@case("CS4.4", "CS4.26")
def rolled_back_to_the_first_step_s_before() -> Case:
    up = ch("v0", "v1", 5)
    down = ch("v1", "v0", 10)
    return Case([up, down], {"rolled_back": [dict(version="v0")]})


@case("CS4.26")
def unknown_measured_version_is_a_candidate_from_none() -> Case:
    first = ch(None, "v1", 5)
    second = ch("v1", "v2", 10)
    return Case(
        [first, second],
        {"candidates": [dict(before=None, after="v2", versions=("v1",), breaks=())]},
    )


@case("CS4.22", "CS4.24")
def the_before_point_knows_better_than_the_first_step() -> Case:
    first = ch("v7", "v1", 5)
    return Case(
        [first],
        {"candidates": [dict(before="v0", after="v1", breaks=(0,))]},
        before={PRICING: "v0"},
    )


@case("CS4.24")
def a_break_is_recorded_and_the_candidate_kept() -> Case:
    first = ch("v0", "v1", 5)
    gap = ch("v5", "v2", 10)
    unknown = ch(None, "v3", 15)
    return Case(
        [first, gap, unknown],
        {"candidates": [dict(before="v0", after="v3", versions=("v1", "v2"), breaks=(1,))]},
        before={PRICING: "v0"},
    )


@case("CS4.25")
def pinnable_from_the_ends_only() -> Case:
    first = ch("v0", "v1", 5, pinnable=("before", "after"))
    middle = ch("v1", "v2", 10, pinnable=("before",))
    last = ch("v2", "v3", 15, pinnable=("after",))
    return Case(
        [first, middle, last],
        {"candidates": [dict(pinnable=frozenset({"before", "after"}))]},
        before={PRICING: "v0"},
    )


@case("CS4.25")
def pinnable_never_wider_than_its_steps() -> Case:
    first = ch("v0", "v1", 5, pinnable=("after",))
    last = ch("v1", "v2", 10, pinnable=("before",))
    return Case([first, last], {"candidates": [dict(pinnable=frozenset())]}, before={PRICING: "v0"})


@case("CS4.25")
def no_before_pin_when_the_first_step_does_not_start_at_the_measured_version() -> Case:
    first = ch("v7", "v1", 5, pinnable=("before", "after"))
    return Case(
        [first],
        {"candidates": [dict(before="v0", pinnable=frozenset({"after"}), breaks=(0,))]},
        before={PRICING: "v0"},
    )


@case("CS4.25")
def no_before_pin_when_the_candidate_s_before_is_none() -> Case:
    first = ch(None, "v1", 5, pinnable=("after",))
    return Case([first], {"candidates": [dict(before=None, pinnable=frozenset({"after"}))]})


@case("CS4.27", "CS4.5")
def two_nodes_and_two_environments() -> Case:
    p = ch("v0", "v1", 5)
    s = ch("s0", "s1", 7, node=SEARCH)
    staging = ch("v0", "v1", 6, environment="staging")
    return Case(
        [p, s, staging],
        {"candidates": [dict(service="pricing", after="v1"), dict(service="search", after="s1")]},
    )


@case("CS4.27")
def a_node_can_be_a_candidate_and_have_a_held_change() -> Case:
    p = ch("v0", "v1", 5)
    straddling = approx("v1", "v2", 29)
    return Case(
        [p, straddling],
        {
            "candidates": [dict(after="v1", steps=steps((p, 5)))],
            "held": [(straddling.key, "straddles_close")],
        },
        before={PRICING: "v0"},
    )


# --- ties -----------------------------------------------------------------------------------------


@case("CS4.29")
def two_nodes_at_one_instant() -> Case:
    p = ch("v0", "v1", 10)
    s = ch("s0", "s1", 10, node=SEARCH)
    first, second = sorted([p, s], key=lambda c: c.key)
    return Case(
        [s, p],
        {
            "candidates": [
                dict(service=first.service, key=first.key),
                dict(service=second.service, key=second.key),
            ]
        },
    )


@case("CS4.30")
def a_tie_the_links_settle() -> Case:
    one = ch("v0", "v1", 10)
    two = ch("v1", "v2", 10)
    return Case(
        [two, one],
        {"candidates": [dict(before="v0", after="v2", steps=steps((one, 10), (two, 10)))]},
        before={PRICING: "v0"},
    )


@case("CS4.30")
def a_tie_only_the_other_order_settles() -> Case:
    later = ch("v1", "v2", 10, source="aaa")
    earlier = ch("v0", "v1", 10, source="zzz")
    return Case(
        [later, earlier],
        {"candidates": [dict(steps=steps((earlier, 10), (later, 10)))]},
        before={PRICING: "v0"},
    )


@case("CS4.30")
def a_tie_neither_order_settles() -> Case:
    one = ch("v0", "v1", 10)
    two = ch("v0", "v2", 10)
    held = sorted([one, two], key=lambda c: c.key)
    return Case(
        [one, two], {"held": [(c.key, "order_unknown") for c in held]}, before={PRICING: "v0"}
    )


@case("CS4.30")
def a_tie_both_orders_settle() -> Case:
    one = ch("v1", "v2", 10)
    two = ch("v2", "v1", 10)
    held = sorted([one, two], key=lambda c: c.key)
    return Case(
        [one, two], {"held": [(c.key, "order_unknown") for c in held]}, before={PRICING: "v1"}
    )


@case("CS4.30")
def a_tie_holds_the_node_s_other_changes_in_the_set() -> Case:
    before_tie = ch("v0", "v1", 5)
    one = ch("v1", "v2", 10)
    two = ch("v1", "v3", 10)
    held = sorted([before_tie, one, two], key=lambda c: (c.effective_at, c.key))
    return Case(
        [before_tie, one, two],
        {"held": [(c.key, "order_unknown") for c in held]},
        before={PRICING: "v0"},
    )


@case("CS4.30")
def one_change_s_sightings_at_one_instant_are_one_step() -> Case:
    # Sorted by sighting order alone these would read X (git), Y (hub), X (otel).
    x_git = ch("v0", "v1", 10, source="git")
    y_hub = ch("v1", "v2", 10, source="hub")
    x_otel = ch("v0", "v1", 10, source="otel")
    return Case(
        [x_git, y_hub, x_otel],
        {
            "candidates": [
                dict(
                    before="v0", after="v2", steps=steps((x_git, 10), (y_hub, 10)), versions=("v1",)
                )
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.30")
def a_three_way_tie_the_links_settle() -> Case:
    one = ch("v0", "v1", 10, source="zzz")
    two = ch("v1", "v2", 10, source="mmm")
    three = ch("v2", "v3", 10, source="aaa")
    return Case(
        [three, one, two],
        {
            "candidates": [
                dict(
                    after="v3",
                    steps=steps((one, 10), (two, 10), (three, 10)),
                    versions=("v1", "v2"),
                )
            ]
        },
        before={PRICING: "v0"},
    )


# --- approximate changes ---------------------------------------------------------------------------


@case("CS4.31", "CS4.33")
def approximate_alone_inside_joins_when_a_measurement_closed_the_set() -> Case:
    a = approx("v0", "v1", 15)
    return Case(
        [a],
        {"candidates": [dict(steps=steps((a, 15, "approximate")), approximate=True, late=False)]},
        before={PRICING: "v0"},
    )


@case("CS4.31")
def approximate_inside_joins_in_time_order() -> Case:
    p = ch("v0", "v1", 5)
    a = approx("v1", "v2", 15)
    q = ch("v2", "v3", 25)
    return Case(
        [q, a, p],
        {
            "candidates": [
                dict(steps=steps((p, 5), (a, 15, "approximate"), (q, 25)), approximate=True)
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.31")
def approximate_ending_at_the_close_is_inside() -> Case:
    a = approx("v0", "v1", 28)
    return Case(
        [a], {"candidates": [dict(steps=steps((a, 28, "approximate")))]}, before={PRICING: "v0"}
    )


@case("CS4.31", "CS4.32")
def approximate_crossing_the_close_is_held() -> Case:
    a = approx("v0", "v1", 29)
    return Case([a], {"held": [(a.key, "straddles_close")]}, before={PRICING: "v0"})


@case("CS4.31")
def approximate_starting_at_the_close_crosses_it() -> Case:
    a = approx("v0", "v1", 32)
    return Case([a], {"held": [(a.key, "straddles_close")]}, before={PRICING: "v0"})


@case("CS4.31", "CS4.32")
def approximate_crossing_the_before_point_onto_the_measured_version_joins_late() -> Case:
    a = approx("v0", "v1", 1)
    p = ch("v1", "v2", 10)
    return Case(
        [a, p],
        {
            "candidates": [
                dict(
                    before="v0",
                    after="v2",
                    steps=steps((a, 1, "approximate", True), (p, 10)),
                    late=True,
                    approximate=True,
                )
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.31")
def approximate_starting_at_the_before_point_crosses_it() -> Case:
    a = approx("v0", "v1", 2)
    return Case(
        [a],
        {"candidates": [dict(steps=steps((a, 2, "approximate", True)), late=True)]},
        before={PRICING: "v0"},
    )


@case("CS4.31", "CS4.32")
def approximate_crossing_the_before_point_from_elsewhere_is_held() -> Case:
    a = approx("v5", "v1", 1)
    return Case([a], {"held": [(a.key, "straddles_before")]}, before={PRICING: "v0"})


@case("CS4.31", "CS4.32")
def approximate_crossing_the_before_point_with_no_known_version_is_held() -> Case:
    a = approx("v0", "v1", 1)
    return Case([a], {"held": [(a.key, "straddles_before")]})


@case("CS4.31")
def approximate_wholly_before_onto_the_measured_version_joins_late() -> Case:
    a = approx("v0", "v1", -5)
    return Case(
        [a],
        {
            "candidates": [
                dict(steps=steps((a, -5, "approximate", True)), late=True, approximate=True)
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.31")
def approximate_wholly_before_otherwise_is_earlier() -> Case:
    return Case([approx("v5", "v1", -5)], {}, before={PRICING: "v0"})


@case("CS4.31")
def approximate_ending_at_the_before_point_is_wholly_before() -> Case:
    return Case([approx("v5", "v1", -2)], {}, before={PRICING: "v0"})


@case("CS4.31")
def approximate_wholly_after_the_close_is_later() -> Case:
    return Case([approx("v0", "v1", 40)], {}, before={PRICING: "v0"})


# --- CS4.53: an approximate change near a precise step --------------------------------------------


@case("CS4.53", "CS4.31")
def approximate_near_a_precise_step_placed_by_its_one_link() -> Case:
    p = ch("v0", "v1", 15)
    a = approx("v1", "v2", 14)  # uncertainty 12 to 16 holds the precise step at 15
    return Case(
        [a, p],
        {
            "candidates": [
                dict(
                    after="v2",
                    steps=steps((p, 15), (a, 14, "approximate")),
                    versions=("v1",),
                    at=sh.at(14),
                    breaks=(),
                )
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.53")
def approximate_placed_before_the_precise_step_it_links_into() -> Case:
    a = approx("v0", "v1", 16)
    p = ch("v1", "v2", 15)
    return Case(
        [p, a],
        {"candidates": [dict(after="v2", steps=steps((a, 16, "approximate"), (p, 15)), breaks=())]},
        before={PRICING: "v0"},
    )


@case("CS4.53")
def approximate_near_a_precise_step_held_when_no_place_links() -> Case:
    p = ch("v0", "v1", 15)
    a = approx("v5", "v6", 14)
    return Case(
        [a, p],
        {
            "candidates": [dict(after="v1", steps=steps((p, 15)))],
            "held": [(a.key, "order_unknown")],
        },
        before={PRICING: "v0"},
    )


@case("CS4.53")
def approximate_near_a_precise_step_held_when_both_places_link() -> Case:
    p = ch("v1", "v2", 15)
    a = approx("v2", "v1", 14)
    return Case(
        [a, p],
        {
            "candidates": [dict(after="v2", steps=steps((p, 15)))],
            "held": [(a.key, "order_unknown")],
        },
        before={PRICING: "v1"},
    )


@case("CS4.53")
def approximate_between_two_precise_steps_placed_where_both_sides_link() -> Case:
    p = ch("v0", "v1", 14)
    q = ch("v5", "v2", 16)
    a = approx("v1", "v5", 15)
    return Case(
        [q, a, p],
        {
            "candidates": [
                dict(after="v2", steps=steps((p, 14), (a, 15, "approximate"), (q, 16)), breaks=())
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.53")
def approximate_with_an_unknown_before_never_links_after_a_step() -> Case:
    p = ch("v0", "v1", 15)
    a = approx(None, "v2", 14)
    return Case(
        [a, p],
        {"candidates": [dict(after="v1")], "held": [(a.key, "order_unknown")]},
        before={PRICING: "v0"},
    )


# --- CS4.54: the anchor of an approximate change --------------------------------------------------


@case("CS4.54", "CS4.20")
def an_approximate_change_overlapping_the_anchor_is_held() -> Case:
    anchor = ch("v0", "v1", -3)
    a = approx("v1", "v2", -4)
    return Case([anchor, a], {"held": [(a.key, "order_unknown")]}, before={PRICING: "v1"})


@case("CS4.54", "CS4.20")
def an_approximate_change_wholly_after_the_anchor_joins_late() -> Case:
    anchor = ch("v0", "v1", -10)
    a = approx("v1", "v2", -5)
    return Case(
        [anchor, a],
        {
            "candidates": [
                dict(before="v1", after="v2", steps=steps((a, -5, "approximate", True)), late=True)
            ]
        },
        before={PRICING: "v1"},
    )


@case("CS4.54")
def an_approximate_change_the_node_returned_from_is_not_late() -> Case:
    # v1 at -30 and v1 again at -10 are one change (one key) with two events; the precise step
    # to v3 between them cuts its sightings into two steps, so the anchor is the one at -10.
    there = ch("v0", "v1", -30, id="push-1")
    a = approx("v1", "v2", -20)
    on = ch("v2", "v3", -15)
    back = ch("v3", "v1", -10, id="push-2")
    return Case([there, a, on, back], {}, before={PRICING: "v1"})


@case("CS4.54")
def an_approximate_anchor_keeps_the_steps_before_it_out() -> Case:
    # No precise change sets v0 here: one that did would share the approximate change's key and
    # `join` would make the two one precise change (CS1), so the anchor could not be approximate.
    up = ch("v0", "v1", -15)
    down = approx("v1", "v0", -10)  # the anchor: the last earlier change to v0
    return Case([up, down], {}, before={PRICING: "v0"})


@case("CS4.3", "CS4.20")
def an_approximate_change_never_makes_a_precise_step_late() -> Case:
    # Precise steps have a precise anchor only: with no
    # precise step to v0, neither step after the approximate change is late.
    down = approx("v1", "v0", -10)
    after = ch("v0", "v3", -5)
    inside = ch("v3", "v4", -9)
    return Case([down, after, inside], {}, before={PRICING: "v0"})


@case("CS4.54")
def an_approximate_change_before_an_approximate_anchor_is_not_late() -> Case:
    # v0 to v1 and back, both approximate: the change back is the anchor for approximate changes,
    # so the first is wholly before it and is not listed again.
    away = approx("v0", "v1", -20)
    back = approx("v1", "v0", -10)
    return Case([away, back], {}, before={PRICING: "v0"})


@case("CS4.54")
def an_approximate_change_overlapping_an_approximate_anchor_is_held() -> Case:
    away = approx("v0", "v1", -13)
    back = approx("v1", "v0", -10)
    return Case([away, back], {"held": [(away.key, "order_unknown")]}, before={PRICING: "v0"})


# --- crossing both ends, sharing one place, and unsettled ties -------------------------------------


@case("CS4.31")
def approximate_crossing_both_ends_is_held_as_straddling_the_close() -> Case:
    # A twenty-minute width, so the uncertainty 15 +- 20 crosses both 0 and 30.
    a = approx("v0", "v1", 15)
    return Case(
        [a],
        {"held": [(a.key, "straddles_close")]},
        before={PRICING: "v0"},
        width=timedelta(minutes=20),
    )


@case("CS4.53", "CS4.31")
def two_approximate_changes_placed_in_one_place_are_both_held() -> Case:
    # Both link after the precise step at 15 and before nothing, so they share a place.
    p = ch("v0", "v1", 15)
    a1 = approx("v1", "v2", 14)
    a2 = approx("v1", "v3", 16)
    return Case(
        [a2, p, a1],
        {
            "candidates": [dict(after="v1", steps=steps((p, 15)))],
            "held": [(a1.key, "order_unknown"), (a2.key, "order_unknown")],
        },
        before={PRICING: "v0"},
    )


@case("CS4.31")
def two_approximate_changes_at_one_time_in_one_place_are_both_held() -> Case:
    a1 = approx("v0", "v1", 15)
    a2 = approx("v0", "v2", 15)
    held = sorted([a1, a2], key=lambda c: c.key)
    return Case(
        [a1, a2], {"held": [(c.key, "order_unknown") for c in held]}, before={PRICING: "v0"}
    )


@case("CS4.31")
def two_approximate_changes_placed_by_time_at_different_times_go_in_time_order() -> Case:
    a1 = approx("v0", "v1", 10)
    a2 = approx("v1", "v2", 20)
    return Case(
        [a2, a1],
        {
            "candidates": [
                dict(after="v2", steps=steps((a1, 10, "approximate"), (a2, 20, "approximate")))
            ]
        },
        before={PRICING: "v0"},
    )


@case("CS4.31", "CS4.32")
def two_approximate_changes_that_would_both_be_the_first_late_step_are_both_held() -> Case:
    a1 = approx("v0", "v1", -5)
    a2 = approx("v0", "v2", -10)
    return Case(
        [a1, a2],
        {"held": [(a2.key, "order_unknown"), (a1.key, "order_unknown")]},
        before={PRICING: "v0"},
    )


@case("CS4.30")
def an_unsettled_tie_cuts_its_changes_runs() -> Case:
    # X is seen at 5 to the minute and at 40 exactly; at 40 it ties with Y and the versions do
    # not settle the tie. Cut at the tie, X's step in the set stays at 5.
    x_early = ch("v0", "v1", 5, source="git", precision="minute")
    x_tied = ch("v0", "v1", 40, source="otel")
    y_tied = ch("v0", "v2", 40, source="hub")
    return Case(
        [x_tied, y_tied, x_early],
        {"candidates": [dict(before="v0", after="v1", steps=steps((x_early, 5, "minute")))]},
        before={PRICING: "v0"},
    )


@case("CS4.20")
def an_anchor_inside_an_unsettled_tie_is_no_anchor() -> Case:
    # The last change to v1 ties with another at -10, so nothing after it is late.
    x = ch("v0", "v1", -10, source="git")
    y = ch("v0", "v2", -10, source="hub")
    after = ch("v1", "v3", -5)
    return Case([x, y, after], {}, before={PRICING: "v1"})


def with_invariant(invariant: str) -> list[str]:
    return [name for name, make in CASES.items() if invariant in make().invariants]
