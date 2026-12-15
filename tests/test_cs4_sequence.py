"""One set after another (CS4.6, CS4.32, CS4.34, CS4.38, CS4.40, CS4.41), case by case. The generated forms of CS4.39, CS4.40, CS4.41 and CS4.54 are in
`tests/test_cs4_properties.py`.

Nothing here can express "the check has started": it is stated as the caller
keeping the first set's value and building the next set from `next_before` of it, with every
report it holds given again. The reports given are always the sources' own, never a set's
embedded changes.

CS4.6 holds for every function but `public`: `public(s)` is the form of `s`
that may leave the customer's side, and keeps its id by design (CS4.49).

CS4.40 claims no candidate where `next_before(s)` knows the node's version. CS4.41: the next
set lists a change reported late wherever CS4.20 makes it late, and a change superseded inside the earlier set, or to a node no before point
knows, is listed by no set.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, SEARCH, S, approx, at, ch

CONFIG = sh.PRICING_CONFIG
RANKER = ("ranker", "model")
QUEUE = ("queue", "flag")
CACHE = ("cache", "index")


def first_set(
    changes: list[Any], versions: dict[Any, str] | None = None, *, close_minute: float = 30
) -> Any:
    return sh.build(
        changes, before=sh.before_point(versions), close=sh.by_measurement(at(close_minute))
    )


def then(change_set: Any, changes: list[Any], *, close_minute: float = 60) -> Any:
    return sh.build(
        changes, before=S().next_before(change_set), close=sh.by_measurement(at(close_minute))
    )


def nodes(entries: Any) -> list[tuple[str, str]]:
    return [(e.service, e.kind) for e in entries]


# --- CS4.38 and CS4.34 --------------------------------------------------------------------------------


def mixed() -> tuple[list[Any], dict[Any, str]]:
    versions = {PRICING: "v0", SEARCH: "s0", CONFIG: "c0", RANKER: "r0", QUEUE: "q0"}
    changes = [
        ch("v0", "v1", 5),
        ch("v1", "v2", 10),  # a candidate: pricing to v2
        ch("s0", "s1", 5, node=SEARCH),
        ch("s1", "s0", 10, node=SEARCH),  # rolled back to s0
        ch("c0", "c1", 10, node=CONFIG),
        ch("c0", "c2", 10, node=CONFIG),  # a tie: held
        approx("r0", "r1", 29, node=RANKER),  # straddles the close only
        ch("q0", "q1", 5, node=QUEUE),
        approx("q1", "q2", 29, node=QUEUE),  # a candidate and a straddler
        ch("x0", "x1", 5, node=CACHE),  # a node the before point did not know
    ]
    return changes, versions


def test_cs4_38_the_next_before_point_is_the_close_the_id_and_the_versions_now() -> None:
    changes, versions = mixed()
    s = first_set(changes, versions)
    point = S().next_before(s)
    assert point.at == s.close.at
    assert point.ref == s.id
    assert sh.versions_of(point) == {
        PRICING: "v2",
        SEARCH: "s0",
        RANKER: "r0",
        QUEUE: "q1",
        CACHE: "x1",
    }
    assert [(m.service, m.kind) for m in point.measured] == sorted(
        (m.service, m.kind) for m in point.measured
    )


def test_cs4_38_a_node_with_no_step_keeps_what_the_before_point_knew() -> None:
    s = first_set([ch("v0", "v1", 5)], {PRICING: "v0", SEARCH: "s7"})
    assert sh.versions_of(S().next_before(s)) == {PRICING: "v1", SEARCH: "s7"}


def test_cs4_38_a_set_from_a_before_point_that_knew_nothing() -> None:
    s = first_set([ch(None, "v1", 5), ch("s0", "s1", 6, node=SEARCH)])
    assert sh.versions_of(S().next_before(s)) == {PRICING: "v1", SEARCH: "s1"}


def test_cs4_38_an_empty_set_hands_on_its_before_point_s_versions() -> None:
    s = first_set([], {PRICING: "v0"})
    point = S().next_before(s)
    assert (point.at, point.ref, sh.versions_of(point)) == (s.close.at, s.id, {PRICING: "v0"})


def test_cs4_34_a_node_with_a_change_held_for_order_has_no_entry() -> None:
    changes, versions = mixed()
    assert CONFIG not in sh.versions_of(S().next_before(first_set(changes, versions)))


def test_cs4_34_a_node_whose_only_held_change_straddles_the_close_keeps_its_version() -> None:
    changes, versions = mixed()
    known = sh.versions_of(S().next_before(first_set(changes, versions)))
    assert known[RANKER] == "r0"
    assert known[QUEUE] == "q1"


@pytest.mark.parametrize(
    "held",
    [
        pytest.param(lambda: approx("v5", "v6", 14), id="placed-by-no-link"),
        pytest.param(lambda: approx("v9", "v8", 1), id="straddles-before"),
    ],
)
def test_cs4_34_a_node_with_a_change_held_for_any_other_reason_is_forgotten(held: Any) -> None:
    s = first_set([ch("v0", "v1", 15), held()], {PRICING: "v0"})
    assert s.held and all(h.reason != "straddles_close" for h in s.held)
    assert s.candidates, "the rest of the node's chain is still a candidate"
    assert PRICING not in sh.versions_of(S().next_before(s))


# --- CS4.32 ---------------------------------------------------------------------------------------


def test_cs4_32_an_approximate_change_across_the_boundary_is_held_then_a_late_candidate() -> None:
    # Its time, 30:00 plus a minute, is after the boundary: it is late because it links onto the
    # measured version, not because of its time.
    straddler = approx("v0", "v1", 31)
    changes = [straddler]
    s1 = first_set(changes, {PRICING: "v0"})
    assert [(h.change.key, h.reason) for h in s1.held] == [(straddler.key, "straddles_close")]
    assert s1.candidates == ()
    s2 = then(s1, changes)
    (candidate,) = s2.candidates
    assert (candidate.before, candidate.after, candidate.late, candidate.approximate) == (
        "v0",
        "v1",
        True,
        True,
    )
    assert sh.step_tuple(candidate.steps[0]) == (straddler.key, at(31), "approximate", True)
    assert s2.held == ()


def test_cs4_32_an_approximate_change_across_the_boundary_from_elsewhere_is_held_by_both() -> None:
    straddler = approx("v5", "v1", 29)
    s1 = first_set([straddler], {PRICING: "v0"})
    s2 = then(s1, [straddler])
    assert [h.reason for h in s1.held] == ["straddles_close"]
    assert [h.reason for h in s2.held] == ["straddles_before"]
    assert s1.candidates == () and s2.candidates == ()


def test_cs4_32_an_approximate_change_across_the_boundary_with_no_known_version_is_held_by_both() -> (
    None
):
    straddler = approx("v0", "v1", 29)
    s1 = first_set([straddler])
    s2 = then(s1, [straddler])
    assert [h.reason for h in s2.held] == ["straddles_before"]
    assert s2.candidates == ()


def test_cs4_32_no_change_is_a_candidate_of_two_sets_for_one_step() -> None:
    changes = [ch("v0", "v1", 5), approx("v1", "v2", 29), ch("v2", "v3", 40)]
    s1 = first_set(changes, {PRICING: "v0"})
    s2 = then(s1, changes)
    in_s1 = {sh.step_tuple(s) for c in s1.candidates for s in c.steps}
    in_s2 = {sh.step_tuple(s) for c in s2.candidates for s in c.steps}
    assert in_s1 and in_s2
    assert not {(k, t) for k, t, _, _ in in_s1} & {(k, t) for k, t, _, _ in in_s2}
    (candidate,) = s2.candidates
    assert (candidate.before, candidate.after, candidate.versions) == ("v1", "v3", ("v2",))


# --- CS4.6 ----------------------------------------------------------------------------------------


def test_cs4_06_no_function_alters_a_set_it_is_given() -> None:
    sets = S()
    changes, versions = mixed()
    s = first_set(changes, versions)
    text, ident = sets.to_json(s), s.id
    sets.next_before(s)
    sets.to_json(s)
    sets.public(s)
    sets.from_json(text)
    then(s, changes)
    assert sets.to_json(s) == text and s.id == ident
    assert s == first_set(changes, versions)


def test_cs4_06_no_function_but_public_returns_a_different_set_with_the_same_id() -> None:
    sets = S()
    changes, versions = mixed()
    s = first_set(changes, versions)
    assert sets.from_json(sets.to_json(s)) == s
    assert first_set(list(reversed(changes)), versions) == s
    later = then(s, changes)
    assert later.id != s.id


def test_cs4_06_a_change_arriving_after_the_check_started_goes_to_the_next_set() -> None:
    sets = S()
    held_by_caller = [ch("v0", "v1", 5)]
    s = first_set(held_by_caller, {PRICING: "v0"})
    text, ident = sets.to_json(s), s.id
    arrived = ch("v1", "v2", 20, source="hub")
    nxt = then(s, [*held_by_caller, arrived])
    assert [step.change.key for c in nxt.candidates for step in c.steps] == [arrived.key]
    assert sets.to_json(s) == text and s.id == ident


# --- CS4.40 ---------------------------------------------------------------------------------------


def a_frozen_set() -> tuple[Any, list[Any], Any]:
    c1 = ch("v0", "v1", 5, source="git")
    s = first_set([c1], {PRICING: "v0"})
    assert len(s.candidates) == 1
    return s, [c1], c1


@pytest.mark.parametrize(
    "minutes, precision",
    [
        (40, "minute"),
        (40, "exact"),
        (35, "approximate"),
        (10, "minute"),
        (5, "exact"),
        (-5, "exact"),
        (-5, "minute"),
        (90, "exact"),
    ],
)
def test_cs4_40_a_later_sighting_of_a_listed_change_makes_no_new_candidate(
    minutes: int, precision: str
) -> None:
    s, held, c1 = a_frozen_set()
    text = S().to_json(s)
    again = ch("v0", "v1", minutes, source="hub", precision=precision)
    assert again.key == c1.key
    nxt = then(s, [*held, again])
    assert PRICING not in nodes(nxt.candidates)
    # Here no step moves past the next before point, so the node is not listed at all: the
    # change is the anchor, and nothing after it is late.
    assert PRICING not in nodes(nxt.rolled_back)
    assert c1.key not in [h.change.key for h in nxt.held]
    assert S().to_json(s) == text


@pytest.mark.parametrize(
    "minutes, precision",
    [(40, "minute"), (35, "approximate"), (10, "minute"), (90, "exact"), (40, "exact")],
)
def test_cs4_40_a_sighting_that_moves_no_step_leaves_the_set_s_id_as_it_was(
    minutes: int, precision: str
) -> None:
    s, held, _ = a_frozen_set()
    again = ch("v0", "v1", minutes, source="hub", precision=precision)
    rebuilt = first_set([*held, again], {PRICING: "v0"})
    assert [sh.step_tuple(st) for c in rebuilt.candidates for st in c.steps] == [
        sh.step_tuple(st) for c in s.candidates for st in c.steps
    ]
    assert rebuilt.id == s.id
    assert rebuilt.candidates[0].sources == ("git", "hub")


def test_cs4_40_a_sighting_that_moves_the_step_after_the_before_point_lists_the_node_as_rolled_back() -> (
    None
):
    c1 = ch("v0", "v1", 5, source="git", precision="minute")
    s = first_set([c1], {PRICING: "v0"})
    better = ch("v0", "v1", 40, source="hub", precision="exact")
    nxt = then(s, [c1, better])
    assert nxt.candidates == ()
    (entry,) = nxt.rolled_back
    assert entry.version == "v1"
    assert [sh.step_tuple(st) for st in entry.steps] == [(c1.key, at(40), "exact", False)]
    assert entry.versions == ()


def test_cs4_40_where_the_next_before_point_forgot_the_node_a_moved_step_is_a_candidate() -> None:
    # CS4.40 holds where next_before(s) knows the node's version.
    # Here an approximate change near the step links nowhere and is held, so the node is
    # forgotten; a better-timed sighting moves the step into the next set, which tests it from
    # the change's own before.
    c1 = ch("v0", "v1", 5, source="git", precision="minute")
    unplaced = approx("v7", "v8", 6)
    s = first_set([c1, unplaced], {PRICING: "v0"})
    assert [h.reason for h in s.held] == ["order_unknown"] and len(s.candidates) == 1
    assert PRICING not in sh.versions_of(S().next_before(s))
    better = ch("v0", "v1", 40, source="hub", precision="exact")
    nxt = then(s, [c1, unplaced, better])
    (candidate,) = nxt.candidates
    assert (candidate.before, candidate.after) == ("v0", "v1")
    assert [sh.step_tuple(st) for st in candidate.steps] == [(c1.key, at(40), "exact", False)]


# --- CS4.41 ---------------------------------------------------------------------------------------


def test_cs4_41_a_change_reported_after_the_check_started_is_listed_late_by_the_next_set() -> None:
    sets = S()
    c1 = ch("v0", "v1", 5)
    s = first_set([c1], {PRICING: "v0"})
    text = sets.to_json(s)
    reported_late = ch("v1", "v2", 20, source="hub")
    opened = sh.close_time([c1, reported_late], before=sets.next_before(s))
    assert opened is not None and opened.at == s.close.at + sh.QUIET
    nxt = sh.build([c1, reported_late], before=sets.next_before(s), close=opened)
    (candidate,) = nxt.candidates
    assert (candidate.before, candidate.after, candidate.late) == ("v1", "v2", True)
    assert [sh.step_tuple(st) for st in candidate.steps] == [
        (reported_late.key, at(20), "exact", True)
    ]
    assert sets.to_json(s) == text


def test_cs4_41_a_change_on_a_node_the_set_did_not_touch_is_listed_where_it_is_after_the_anchor() -> (
    None
):
    history = [ch("v0", "v1", 5), ch("s9", "s0", -10, node=SEARCH)]
    s = first_set(history, {PRICING: "v0", SEARCH: "s0"})
    assert nodes(s.candidates) == [PRICING]
    reported_late = ch("s0", "s1", 20, node=SEARCH)
    nxt = then(s, [*history, reported_late])
    assert nodes(nxt.candidates) == [SEARCH]
    assert nxt.candidates[0].late is True


def test_cs4_41_a_change_on_a_node_with_no_anchor_is_listed_by_no_set() -> None:
    # The before point knows the node's version, but no step set the node to it.
    s = first_set([ch("v0", "v1", 5)], {PRICING: "v0", SEARCH: "s0"})
    reported_late = ch("s0", "s1", 20, node=SEARCH)
    nxt = then(s, [ch("v0", "v1", 5), reported_late])
    assert nxt.candidates == () and nxt.held == ()


def test_cs4_41_a_change_superseded_inside_the_earlier_set_is_listed_by_no_set() -> None:
    c1 = ch("v0", "v1", 5)
    s = first_set([c1], {PRICING: "v0"})
    superseded = ch("v0", "v9", 3, source="hub")
    nxt = then(s, [c1, superseded])
    assert nxt.candidates == () and nxt.rolled_back == () and nxt.held == ()


def test_cs4_41_a_change_to_a_node_no_before_point_knows_is_listed_by_no_set() -> None:
    s = first_set([ch("v0", "v1", 5)], {PRICING: "v0"})
    unknown = ch("s0", "s1", 20, node=SEARCH)
    nxt = then(s, [ch("v0", "v1", 5), unknown])
    assert nxt.candidates == () and nxt.rolled_back == () and nxt.held == ()
    assert sh.close_time([ch("v0", "v1", 5), unknown], before=S().next_before(s)) is None


def test_cs4_41_the_first_set_is_the_same_value_whatever_arrives_after() -> None:
    sets = S()
    c1 = ch("v0", "v1", 5)
    s = first_set([c1], {PRICING: "v0"})
    snapshot = (s, sets.to_json(s), s.id)
    for arrived in (ch("v1", "v2", 20), approx("v1", "v2", 12), ch("v0", "v1", 7, source="hub")):
        then(s, [c1, arrived], close_minute=60)
        assert (s, sets.to_json(s), s.id) == snapshot


def test_cs4_41_the_late_set_opens_at_the_before_point_for_closing() -> None:
    c1 = ch("v0", "v1", 5)
    s = first_set([c1], {PRICING: "v0"})
    late_a = ch("v1", "v2", 20)
    late_b = ch("v2", "v3", 25)
    after = ch("v3", "v4", 30 + 9)
    opened = sh.close_time([c1, late_a, late_b, after], before=S().next_before(s))
    assert (opened.at, opened.by) == (at(30) + timedelta(minutes=19), "quiet")
