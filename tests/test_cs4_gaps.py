"""What a set did not hear (CS4.7, CS4.42, CS4.43, CS4.44, CS4.45).

Intakes are built directly, so each test chooses what a source covered, whether its call failed
and what was refused. The set is (0, 30] in minutes from 14:00 UTC. A gap is written [since,
until): the source vouched for nothing in it.

Refusals from an intake whose source is not in `sources` are counted.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, S, approx, at, ch


def gaps_of(
    intakes: list[Any], sources: list[Any], changes: list[Any] | None = None
) -> list[tuple[str, Any, Any, str]]:
    made = sh.build(
        [ch("v0", "v1", 5)] if changes is None else changes, intakes=intakes, sources=sources
    )
    return [(g.source, g.since, g.until, g.why) for g in made.gaps]


GIT = sh.source_info("git")
HUB = sh.source_info("hub")


def covered(source: str, start: float, end: float) -> Any:
    return sh.intake(source, covered=(at(start), at(end)))


# --- CS4.42 ---------------------------------------------------------------------------------------


def test_cs4_42_a_source_that_covered_the_whole_interval_has_no_gap() -> None:
    assert gaps_of([covered("git", -10, 40)], [GIT]) == []
    assert gaps_of([covered("git", 0, 30)], [GIT]) == []


def test_cs4_42_adjoining_and_overlapping_covers_merge() -> None:
    intakes = [covered("git", 0, 10), covered("git", 10, 20), covered("git", 15, 25)]
    assert gaps_of(intakes, [GIT]) == [("git", at(25), at(30), "not_polled")]


def test_cs4_42_the_covers_may_come_in_any_order() -> None:
    intakes = [covered("git", 15, 25), covered("git", 0, 10), covered("git", 10, 20)]
    assert gaps_of(intakes, [GIT]) == [("git", at(25), at(30), "not_polled")]


def test_cs4_42_a_cover_inside_another_changes_nothing() -> None:
    assert gaps_of([covered("git", 0, 25), covered("git", 5, 10)], [GIT]) == [
        ("git", at(25), at(30), "not_polled")
    ]


def test_cs4_42_a_hole_outside_the_interval_is_not_a_gap() -> None:
    assert gaps_of([covered("git", -60, -30), covered("git", -10, 40)], [GIT]) == []
    assert gaps_of([covered("git", -10, 40), covered("git", 50, 60)], [GIT]) == []


def test_cs4_42_a_cover_reaching_outside_the_interval_is_cut_to_it() -> None:
    assert gaps_of([covered("git", -60, 5), covered("git", 28, 90)], [GIT]) == [
        ("git", at(5), at(28), "not_polled")
    ]


def test_cs4_42_a_cover_wholly_outside_the_interval_covers_nothing_in_it() -> None:
    assert gaps_of([covered("git", -60, 0), covered("git", 30, 90)], [GIT]) == [
        ("git", at(0), at(30), "not_polled")
    ]


def test_cs4_42_holes_between_covers_are_each_a_gap_in_order() -> None:
    intakes = [covered("git", 20, 25), covered("git", 2, 8)]
    assert gaps_of(intakes, [GIT]) == [
        ("git", at(0), at(2), "not_polled"),
        ("git", at(8), at(20), "not_polled"),
        ("git", at(25), at(30), "not_polled"),
    ]


def test_cs4_42_a_source_with_no_intake_has_one_gap_over_the_whole_interval() -> None:
    assert gaps_of([], [GIT]) == [("git", at(0), at(30), "not_polled")]


def test_cs4_42_gaps_are_in_order_of_source_then_since() -> None:
    intakes = [covered("hub", 10, 20), covered("git", 5, 25)]
    zeta = sh.source_info("zeta")
    assert gaps_of(intakes, [zeta, HUB, GIT]) == [
        ("git", at(0), at(5), "not_polled"),
        ("git", at(25), at(30), "not_polled"),
        ("hub", at(0), at(10), "not_polled"),
        ("hub", at(20), at(30), "not_polled"),
        ("zeta", at(0), at(30), "not_polled"),
    ]


def test_cs4_42_a_source_s_covers_do_not_close_another_s_gaps() -> None:
    assert gaps_of([covered("hub", -10, 40)], [GIT, HUB]) == [("git", at(0), at(30), "not_polled")]


def test_cs4_42_a_source_that_polls_and_is_pushed_to_is_held_to_its_polls() -> None:
    both = sh.source_info("hub", modes=("poll", "push"))
    pushed = sh.intake("hub", covered=None, changes=[ch("v0", "v1", 5, source="hub")])
    assert gaps_of([pushed, covered("hub", 0, 20)], [both]) == [
        ("hub", at(20), at(30), "not_polled")
    ]


# --- CS4.43 ---------------------------------------------------------------------------------------


def test_cs4_43_every_gap_of_a_source_with_a_failed_call_says_error() -> None:
    failed = sh.intake("git", error="the source raised during poll")
    assert gaps_of([covered("git", 0, 10), covered("git", 20, 25), failed], [GIT]) == [
        ("git", at(10), at(20), "error"),
        ("git", at(25), at(30), "error"),
    ]


def test_cs4_43_a_failed_call_alone_leaves_the_whole_interval_a_gap() -> None:
    failed = sh.intake("git", error="the source raised during poll")
    assert gaps_of([failed], [GIT]) == [("git", at(0), at(30), "error")]


def test_cs4_43_a_failed_call_never_closes_a_gap_whatever_it_claims_to_cover() -> None:
    claims = sh.intake("git", error="the source raised during poll", covered=(at(0), at(30)))
    assert gaps_of([claims], [GIT]) == [("git", at(0), at(30), "error")]


def test_cs4_43_another_source_s_failure_does_not_mark_this_source_s_gaps() -> None:
    failed = sh.intake("hub", error="the source raised during poll")
    assert gaps_of([covered("git", 0, 20), failed], [GIT, HUB]) == [
        ("git", at(20), at(30), "not_polled"),
        ("hub", at(0), at(30), "error"),
    ]


def test_cs4_43_a_push_only_source_has_one_gap_over_the_whole_interval_whatever_it_pushed() -> None:
    pushy = sh.source_info("hub", modes=("push",))
    pushed = sh.intake("hub", changes=[ch("v0", "v1", 5, source="hub")])
    claims = sh.intake("hub", covered=(at(-10), at(40)))
    for intakes in ([], [pushed], [pushed, claims]):
        assert gaps_of(intakes, [pushy]) == [("hub", at(0), at(30), "push_only")]


def test_cs4_43_a_source_not_named_has_no_gap() -> None:
    assert (
        gaps_of(
            [covered("otel", 0, 5), sh.intake("otel", error="the source raised during poll")], []
        )
        == []
    )
    assert gaps_of([covered("otel", 0, 5)], [GIT]) == [("git", at(0), at(30), "not_polled")]


def test_cs4_43_no_source_named_means_no_gap_was_expected() -> None:
    assert sh.build([ch("v0", "v1", 5)], intakes=[], sources=[]).gaps == ()


# --- CS4.44 ---------------------------------------------------------------------------------------


def test_cs4_44_refusals_count_the_refused_records_of_each_source_s_intakes() -> None:
    intakes = [
        sh.intake("hub", covered=(at(0), at(30)), refused=["one", "two"]),
        sh.intake("hub", covered=(at(0), at(30)), refused=["three"]),
        sh.intake("git", covered=(at(0), at(30)), refused=["four"]),
        sh.intake("otel", covered=(at(0), at(30))),
    ]
    made = sh.build(
        [ch("v0", "v1", 5)], intakes=intakes, sources=[GIT, HUB, sh.source_info("otel")]
    )
    assert [(r.source, r.count) for r in made.refusals] == [("git", 1), ("hub", 3)]


def test_cs4_44_a_rejected_push_is_counted_as_one_refused_record() -> None:
    pushy = sh.source_info("hub", modes=("push",))
    rejected = sh.intake("hub", refused=["the request failed verification"])
    made = sh.build([ch("v0", "v1", 5)], intakes=[rejected], sources=[pushy])
    assert [(r.source, r.count) for r in made.refusals] == [("hub", 1)]


def test_cs4_44_refusals_from_a_source_not_named_are_counted() -> None:
    # A refused record is a reported change the set does not hold.
    intakes = [sh.intake("otel", refused=["one", "two"]), sh.intake("git", covered=(at(0), at(30)))]
    made = sh.build([ch("v0", "v1", 5)], intakes=intakes, sources=[GIT])
    assert [(r.source, r.count) for r in made.refusals] == [("otel", 2)]
    assert [g.source for g in made.gaps] == []


def test_cs4_44_no_refusal_no_entry() -> None:
    made = sh.build([ch("v0", "v1", 5)], intakes=[covered("git", 0, 30)], sources=[GIT])
    assert made.refusals == ()


# --- CS4.7 ----------------------------------------------------------------------------------------


def test_cs4_07_a_set_says_which_sources_and_intervals_it_did_not_hear_from() -> None:
    failed = sh.intake("hub", error="the source raised during poll")
    made = sh.build(
        [ch("v0", "v1", 5)],
        intakes=[covered("git", 0, 12), failed, sh.intake("deploy", refused=["bad record"])],
        sources=[GIT, HUB, sh.source_info("deploy", modes=("push",))],
    )
    assert [(g.source, g.since, g.until, g.why) for g in made.gaps] == [
        ("deploy", at(0), at(30), "push_only"),
        ("git", at(12), at(30), "not_polled"),
        ("hub", at(0), at(30), "error"),
    ]
    assert [(r.source, r.count) for r in made.refusals] == [("deploy", 1)]
    assert made.candidates, "what was heard is still listed"


def test_cs4_07_gaps_do_not_change_what_the_set_lists() -> None:
    changes = [ch("v0", "v1", 5), approx("v1", "v2", 29)]
    quiet = sh.build(
        changes,
        before=sh.before_point({PRICING: "v0"}),
        intakes=[covered("git", 0, 30)],
        sources=[GIT],
    )
    loud = sh.build(
        changes,
        before=sh.before_point({PRICING: "v0"}),
        intakes=[sh.intake("git", error="x")],
        sources=[GIT, HUB],
    )
    assert sh.summary(quiet) == sh.summary(loud)
    assert quiet.gaps != loud.gaps


# --- CS4.45 ---------------------------------------------------------------------------------------


def test_cs4_45_a_set_closed_by_a_measurement_with_no_change_is_empty_and_stable() -> None:
    sets = S()
    a = sh.build([], intakes=[covered("git", 0, 10)], sources=[GIT])
    b = sh.build([], intakes=[covered("git", 0, 10)], sources=[GIT])
    assert a.empty is True
    assert a.candidates == () and a.rolled_back == () and a.held == ()
    assert a.id == b.id == sh.expected_id(a)
    assert [(g.source, g.since, g.until, g.why) for g in a.gaps] == [
        ("git", at(10), at(30), "not_polled")
    ]
    assert sets.from_json(sets.to_json(a)) == a


def test_cs4_45_changes_outside_the_interval_leave_a_set_empty() -> None:
    made = sh.build([ch("v0", "v1", -5), ch("v1", "v2", 45)])
    assert made.empty is True


@pytest.mark.parametrize(
    "changes, versions",
    [
        pytest.param(
            lambda: [ch("v0", "v1", 5), ch("v1", "v0", 10)], {PRICING: "v0"}, id="rolled-back"
        ),
        pytest.param(lambda: [approx("v0", "v1", 29)], {PRICING: "v0"}, id="held"),
    ],
)
def test_cs4_45_a_set_with_no_candidate_is_empty_whatever_else_it_lists(
    changes: Any, versions: dict[Any, str]
) -> None:
    made = sh.build(changes(), before=sh.before_point(versions))
    assert made.candidates == ()
    assert made.rolled_back or made.held
    assert made.empty is True


def test_cs4_45_a_set_with_a_candidate_is_not_empty() -> None:
    assert sh.build([ch("v0", "v1", 5)]).empty is False
