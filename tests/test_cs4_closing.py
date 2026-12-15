"""Opening and closing a set, and the refusals about it (CS4.3, CS4.10, CS4.13, CS4.35, CS4.36,
CS4.37).

The quiet period is ten minutes and the longest wait thirty unless a test says otherwise. Times
are minutes from 14:00 UTC; the before point is at 0.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from hypothesis import given

import poisson_graph as pu
from tests import sets_helpers as sh
from tests import sets_reference as ref
from tests import sets_strategies as gen
from tests.sets_helpers import PRICING, SEARCH, S, approx, at, ch


def closing(changes: list[Any], **kwargs: Any) -> Any:
    return sh.close_time(changes, **kwargs)


# --- CS4.35 ---------------------------------------------------------------------------------------


def test_cs4_35_nothing_given_opens_nothing() -> None:
    assert closing([]) is None


def test_cs4_35_steps_at_or_before_the_before_point_that_are_not_late_open_nothing() -> None:
    assert closing([ch("v0", "v1", -10), ch("v1", "v2", 0)]) is None
    assert closing([ch("v0", "v1", -10)], before=sh.before_point({PRICING: "v7"})) is None


def test_cs4_35_steps_of_another_environment_open_nothing() -> None:
    assert closing([ch("v0", "v1", 5, environment="staging")]) is None
    assert closing([ch("v0", "v1", 5, environment="staging")], environment="staging") is not None


def test_cs4_35_a_late_step_opens_a_set_at_the_before_point() -> None:
    made = closing(
        [ch("v0", "v1", -10), ch("v1", "v2", -5)], before=sh.before_point({PRICING: "v1"})
    )
    assert made is not None
    assert (made.at, made.by) == (sh.B0 + sh.QUIET, "quiet")


# --- CS4.3, for close_time ---------------------------------------------------------------------------


def test_cs4_03_approximate_changes_alone_open_nothing() -> None:
    only = [
        approx("v0", "v1", 5),
        approx("v1", "v2", 12),
        approx("s0", "s1", 7, node=SEARCH),
        approx("v0", "v1", -3),
    ]
    assert closing(only, before=sh.before_point({PRICING: "v0"})) is None


def test_cs4_03_an_approximate_change_neither_opens_nor_moves_a_close() -> None:
    precise = [ch("v0", "v1", 5), ch("v1", "v2", 12)]
    alone = closing(precise)
    assert alone is not None
    for extra in (
        approx("s0", "s1", 3, node=SEARCH),
        approx("s0", "s1", 21, node=SEARCH),
        approx("v2", "v3", 20),
        approx("v2", "v3", 13),
        approx("s0", "s1", 50, node=SEARCH),
    ):
        assert closing([*precise, extra]) == alone


def test_cs4_03_an_approximate_change_to_the_measured_version_never_opens_a_set_on_a_precise_step() -> (
    None
):
    # No precise step set the node to v0, so no earlier precise step is late, whatever an
    # approximate change to v0 says.
    before = sh.before_point({PRICING: "v0"})
    after = ch("v0", "v3", -5)
    assert closing([after], before=before) is None
    assert closing([approx("v1", "v0", -10), after], before=before) is None


def joined_approximate_keys(changes: list[Any]) -> set[str]:
    return {
        c.key
        for c in pu.join(changes).changes
        if all(s.precision == "approximate" for s in c.sightings)
    }


@given(gen.history(), gen.measured_at_start())
def test_cs4_03_removing_every_approximate_change_leaves_close_time_unchanged(
    changes: list[Any], measured: dict[Any, str]
) -> None:
    approximate = joined_approximate_keys(changes)
    precise_only = [c for c in changes if c.key not in approximate]
    before = sh.before_point(measured)
    assert closing(changes, before=before) == closing(precise_only, before=before)
    approximate_only = [c for c in changes if c.key in approximate]
    assert closing(approximate_only, before=before) is None


# --- CS4.36 ---------------------------------------------------------------------------------------


def test_cs4_36_a_quiet_close_is_the_last_step_plus_the_quiet_period() -> None:
    made = closing([ch("v0", "v1", 5), ch("s0", "s1", 12, node=SEARCH), ch("v1", "v2", 33)])
    assert (made.at, made.by) == (at(22), "quiet")
    assert (made.quiet, made.longest_wait) == (sh.QUIET, sh.LONGEST)


def test_cs4_36_a_step_exactly_the_quiet_period_after_the_last_is_in() -> None:
    made = closing([ch("v0", "v1", 5), ch("v1", "v2", 15), ch("v2", "v3", 25, seconds=1)])
    assert (made.at, made.by) == (at(25), "quiet")


def test_cs4_36_steps_at_one_instant_close_together() -> None:
    made = closing([ch("v0", "v1", 5), ch("s0", "s1", 5, node=SEARCH)])
    assert (made.at, made.by) == (at(15), "quiet")


def test_cs4_36_the_answer_is_a_close_naming_its_inputs() -> None:
    quiet, longest = timedelta(minutes=7), timedelta(minutes=19)
    made = closing([ch("v0", "v1", 5)], quiet=quiet, longest_wait=longest)
    assert made == S().Close(at=at(12), by="quiet", quiet=quiet, longest_wait=longest)


# --- CS4.37 ---------------------------------------------------------------------------------------


def busy() -> list[Any]:
    # Steps every eight minutes: none is ever ten minutes after the last.
    return [
        ch("v0", "v1", 5),
        ch("v1", "v2", 13),
        ch("v2", "v3", 21),
        ch("v3", "v4", 29),
        ch("v4", "v5", 37),
        ch("v5", "v6", 45),
    ]


def test_cs4_37_steps_that_keep_coming_close_at_the_opener_plus_the_longest_wait() -> None:
    made = closing(busy())
    assert (made.at, made.by) == (at(35), "longest_wait")


def test_cs4_37_the_longest_wait_runs_from_the_opener_not_the_last_step() -> None:
    made = closing(busy()[1:])
    assert made.at == at(43)


def test_cs4_37_a_node_changed_both_sides_of_the_close_is_a_candidate_of_each_set() -> None:
    first_close = closing(busy())
    first = sh.build(busy(), before=sh.before_point({PRICING: "v0"}), close=first_close)
    (candidate,) = first.candidates
    assert (candidate.before, candidate.after) == ("v0", "v4")
    assert all(s.at <= first_close.at for s in candidate.steps)
    point = S().next_before(first)
    second_close = closing(busy(), before=point)
    second = sh.build(busy(), before=point, close=second_close)
    (candidate,) = second.candidates
    assert (candidate.before, candidate.after) == ("v4", "v6")
    assert [s.at for s in candidate.steps] == [at(37), at(45)]


def test_cs4_37_equal_quiet_and_longest_wait_close_by_the_longest_wait() -> None:
    made = closing([ch("v0", "v1", 5)], quiet=sh.QUIET, longest_wait=sh.QUIET)
    assert (made.at, made.by) == (at(15), "longest_wait")


# --- CS4.36 and CS4.37 over generated histories ---------------------------------------------------


@given(gen.history(), gen.measured_at_start())
def test_cs4_36_and_37_close_time_is_the_reference_s_over_generated_histories(
    changes: list[Any], measured: dict[Any, str]
) -> None:
    before = sh.before_point(measured)
    expected = ref.close_time(
        changes,
        environment=sh.ENV,
        before_at=sh.B0,
        measured=measured,
        quiet=sh.QUIET,
        longest_wait=sh.LONGEST,
    )
    made = closing(changes, before=before)
    if expected is None:
        assert made is None
    else:
        assert (made.at, made.by, made.quiet, made.longest_wait) == (
            *expected,
            sh.QUIET,
            sh.LONGEST,
        )


# --- CS4.10 ---------------------------------------------------------------------------------------


def test_cs4_10_close_time_has_no_default_for_the_quiet_period_or_the_longest_wait() -> None:
    sets = S()
    c = [ch("v0", "v1", 5)]
    with pytest.raises(TypeError):
        sets.close_time(c, environment=sh.ENV, before=sh.before_point(), longest_wait=sh.LONGEST)
    with pytest.raises(TypeError):
        sets.close_time(c, environment=sh.ENV, before=sh.before_point(), quiet=sh.QUIET)


def test_cs4_10_build_has_no_default_for_the_width() -> None:
    with pytest.raises(TypeError):
        S().build(
            [ch("v0", "v1", 5)],
            environment=sh.ENV,
            before=sh.before_point(),
            close=sh.by_measurement(),
            intakes=[],
            sources=[],
        )


def test_cs4_10_every_argument_after_the_first_is_keyword_only() -> None:
    sets = S()
    with pytest.raises(TypeError):
        sets.close_time([ch("v0", "v1", 5)], sh.ENV, sh.before_point(), sh.QUIET, sh.LONGEST)
    with pytest.raises(TypeError):
        sets.build(
            [ch("v0", "v1", 5)], sh.ENV, sh.before_point(), sh.by_measurement(), sh.WIDTH, [], []
        )


NOT_DURATIONS = [
    pytest.param(600, id="int"),
    pytest.param(600.0, id="float"),
    pytest.param(True, id="bool"),
    pytest.param("600", id="string"),
    pytest.param(None, id="none"),
]


@pytest.mark.parametrize("value", NOT_DURATIONS)
@pytest.mark.parametrize("name", ["quiet", "longest_wait"])
def test_cs4_10_close_time_refuses_a_duration_that_is_not_a_timedelta(
    name: str, value: Any
) -> None:
    with pytest.raises(TypeError):
        closing([ch("v0", "v1", 5)], **{name: value})


@pytest.mark.parametrize("value", NOT_DURATIONS)
def test_cs4_10_build_refuses_a_width_that_is_not_a_timedelta(value: Any) -> None:
    with pytest.raises(TypeError):
        sh.build([ch("v0", "v1", 5)], width=value)


@pytest.mark.parametrize("value", [timedelta(0), timedelta(seconds=-1), timedelta(minutes=-10)])
def test_cs4_10_a_duration_must_be_more_than_zero(value: timedelta) -> None:
    with pytest.raises(ValueError):
        closing([ch("v0", "v1", 5)], quiet=value)
    with pytest.raises(ValueError):
        closing([ch("v0", "v1", 5)], longest_wait=value)
    with pytest.raises(ValueError):
        sh.build([ch("v0", "v1", 5)], width=value)


def test_cs4_10_a_longest_wait_shorter_than_the_quiet_period_is_refused() -> None:
    with pytest.raises(ValueError):
        closing(
            [ch("v0", "v1", 5)],
            quiet=timedelta(minutes=10),
            longest_wait=timedelta(minutes=9, seconds=59),
        )


def test_cs4_10_a_refusal_comes_before_any_answer_even_when_nothing_opens() -> None:
    with pytest.raises(ValueError):
        closing([], quiet=timedelta(0))
    with pytest.raises(TypeError):
        closing([], longest_wait=1800)


# --- CS4.13 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("minutes", [0, -1])
def test_cs4_13_build_refuses_a_close_at_or_before_the_before_point(minutes: int) -> None:
    with pytest.raises(ValueError):
        sh.build([ch("v0", "v1", 5)], close=sh.by_measurement(at(minutes)))


@pytest.mark.parametrize("environment", ["", "has space", "x" * 201, "prod\n"])
def test_cs4_13_build_refuses_an_environment_that_is_not_an_identifier(environment: str) -> None:
    with pytest.raises(ValueError):
        sh.build([ch("v0", "v1", 5)], environment=environment)


@pytest.mark.parametrize("by", ["quiet", "longest_wait"])
def test_cs4_13_a_rule_cannot_close_a_set_nothing_opened(by: str) -> None:
    rule = S().Close(at=sh.C0, by=by, quiet=sh.QUIET, longest_wait=sh.LONGEST)
    with pytest.raises(ValueError):
        sh.build([], close=rule)
    with pytest.raises(ValueError):
        sh.build([approx("v0", "v1", 15)], before=sh.before_point({PRICING: "v0"}), close=rule)
    with pytest.raises(ValueError):
        sh.build([ch("v0", "v1", 45)], close=rule)  # after the close: not in the set
    made = sh.build([ch("v0", "v1", 15)], close=rule)
    assert made.close == rule


def test_cs4_13_a_late_precise_step_is_in_the_set_for_a_rule_close() -> None:
    rule = S().Close(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    made = sh.build(
        [ch("v0", "v1", -10), ch("v1", "v2", -5)],
        before=sh.before_point({PRICING: "v1"}),
        close=rule,
    )
    assert made.candidates[0].late is True
