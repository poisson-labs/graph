"""One change from many reports: `join` (CS1.32 to CS1.38).

Joining again and joining in steps (CS1.36) cannot hold together with CS1.35 once two sources
disagree: a joined change does not carry its disagreement, so joining it again forgets it, and a
third report can then fill in the very `before` the first two disagreed on. So those two
properties are claimed only where no source disagrees, and the product always joins from the
sources' own reports. The tests here hold:

- shuffling the reports never changes the result, disagreements included;
- joining a join's changes again never changes the changes, disagreements included;
- joining again gives the whole result back, and joining in two steps gives what one step
  gives, wherever the reports do not disagree.
"""

from __future__ import annotations

import builtins
import io
import itertools
import os
import pathlib
import random
import socket
import time
from typing import Any

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

import poisson_graph as pu
from tests import helpers as h
from tests import strategies as gen

STABLE = lambda: pu.Evidence(word="Stable", detail={"checks": 3})
HALF_RANDOM = lambda: pu.Scope(fraction=0.5, random=True)
QUARTER = lambda: pu.Scope(fraction=0.25, random=False)


def only(joined: Any) -> Any:
    assert isinstance(joined, pu.Joined)
    assert len(joined.changes) == 1
    return joined.changes[0]


# --- CS1.32 -------------------------------------------------------------------------------


def test_cs1_32_the_same_event_twice_gives_one_record_with_one_sighting() -> None:
    joined = pu.join([h.change(), h.change()])
    assert only(joined) == h.change()
    assert len(only(joined).sightings) == 1
    assert joined.conflicts == ()


def test_cs1_32_many_copies_of_the_same_event_still_give_one_record() -> None:
    assert only(pu.join([h.change() for _ in range(7)])) == h.change()


@pytest.mark.parametrize(
    ("kept", "dropped"),
    [
        pytest.param(
            {"precision": "exact", "when": h.at(9)},
            {"precision": "minute", "when": h.at(1)},
            id="better-precision-beats-earlier-time",
        ),
        pytest.param(
            {"precision": "minute", "when": h.at(1)},
            {"precision": "approximate", "when": h.at(-9)},
            id="minute-beats-approximate",
        ),
        pytest.param(
            {"precision": "minute", "when": h.at(1)},
            {"precision": "minute", "when": h.at(2)},
            id="same-precision-earlier-wins",
        ),
    ],
)
def test_cs1_32_of_two_differing_copies_the_one_that_sorts_first_is_kept(
    kept: Any, dropped: Any
) -> None:
    first = h.change(source="hub", id="d1", **kept)
    second = h.change(source="hub", id="d1", **dropped)
    for given_order in ([first, second], [second, first]):
        result = only(pu.join(given_order))
        assert result.sightings == first.sightings
        assert (result.effective_at, result.precision) == (kept["when"], kept["precision"])


def test_cs1_32_the_kept_copy_keeps_its_own_evidence() -> None:
    early = h.change(
        source="hub", id="d1", when=h.at(1), evidence=pu.Evidence(word="Monitoring", detail={})
    )
    late = h.change(source="hub", id="d1", when=h.at(4), evidence=STABLE())
    for given_order in ([early, late], [late, early]):
        result = only(pu.join(given_order))
        assert len(result.sightings) == 1
        assert result.sightings[0].evidence == pu.Evidence(word="Monitoring", detail={})


# Two copies of one sighting that tie on precision and time are told apart by
# their evidence. A copy with evidence is kept over one without; between two with evidence, the
# one whose evidence sorts first as JSON text (the word, then the detail with its keys sorted).


def copies_differing_only_in_evidence() -> list[Any]:
    return [
        h.change(source="hub", id="d1", evidence=None),
        h.change(source="hub", id="d1", evidence=pu.Evidence(word="Stable", detail={})),
        h.change(
            source="hub", id="d1", evidence=pu.Evidence(word="Monitoring", detail={"checks": 2})
        ),
        h.change(
            source="hub", id="d1", evidence=pu.Evidence(word="Monitoring", detail={"checks": 1})
        ),
    ]


def test_cs1_32_of_copies_differing_only_in_evidence_one_with_evidence_is_kept() -> None:
    none, stable = copies_differing_only_in_evidence()[:2]
    for given_order in ([none, stable], [stable, none], [none, stable, none]):
        result = only(pu.join(given_order))
        assert len(result.sightings) == 1
        assert result.sightings[0].evidence == pu.Evidence(word="Stable", detail={})


def test_cs1_32_of_two_judgements_of_one_sighting_the_one_that_sorts_first_is_kept() -> None:
    _, stable, monitoring_2, monitoring_1 = copies_differing_only_in_evidence()
    by_word = only(pu.join([stable, monitoring_2]))
    assert by_word.sightings[0].evidence.word == "Monitoring"
    by_detail = only(pu.join([monitoring_2, monitoring_1]))
    assert by_detail.sightings[0].evidence == pu.Evidence(word="Monitoring", detail={"checks": 1})


def test_cs1_32_which_copy_s_evidence_is_kept_never_depends_on_the_order_heard() -> None:
    copies = copies_differing_only_in_evidence()
    expected = pu.join(copies)
    assert only(expected).sightings[0].evidence == pu.Evidence(
        word="Monitoring", detail={"checks": 1}
    )
    for order in itertools.permutations(copies):
        assert pu.join(list(order)) == expected
    assert pu.join([*pu.join(copies[:2]).changes, *copies[2:]]) == expected


def test_cs1_32_time_and_precision_still_come_before_evidence() -> None:
    earlier_unjudged = h.change(source="hub", id="d1", when=h.at(-1), evidence=None)
    later_judged = h.change(
        source="hub", id="d1", when=h.at(1), evidence=pu.Evidence(word="Stable", detail={})
    )
    assert only(pu.join([later_judged, earlier_unjudged])).sightings[0].evidence is None


def test_cs1_32_the_same_source_and_id_under_another_key_is_another_change() -> None:
    joined = pu.join(
        [h.change(source="hub", id="d1", after="c1"), h.change(source="hub", id="d1", after="c2")]
    )
    assert len(joined.changes) == 2


# --- CS1.33 -------------------------------------------------------------------------------


def test_cs1_33_a_commit_seen_by_git_and_by_hub_is_one_change_listing_both() -> None:
    commit = "9f3c2b7a41d0e6c5b8a79f3c2b7a41d0e6c5b8a7"
    from_git = h.change(
        after=commit, source="git", id="push-4412", when=h.at(3, 10), precision="exact"
    )
    from_hub = h.change(
        after=commit,
        source="hub",
        id="dep-81c2",
        when=h.at(4),
        precision="minute",
        evidence=STABLE(),
    )

    for given_order in ([from_git, from_hub], [from_hub, from_git]):
        joined = pu.join(given_order)
        result = only(joined)
        assert result.sightings == (from_git.sightings[0], from_hub.sightings[0])
        assert result.sources == ("git", "hub")
        assert result.key == from_git.key == from_hub.key
        assert (result.effective_at, result.precision) == (h.at(3, 10), "exact")
        assert result.sightings[1].evidence == STABLE()
        assert joined.conflicts == ()


def test_cs1_33_three_sources_and_a_repeat_give_one_change_with_three_sightings() -> None:
    reports = [
        h.change(source="otel", id="span-1", when=h.at(6), precision="approximate"),
        h.change(source="hub", id="d1", when=h.at(4), precision="minute"),
        h.change(source="git", id="p1", when=h.at(3), precision="exact"),
        h.change(source="hub", id="d1", when=h.at(4), precision="minute"),
    ]
    result = only(pu.join(reports))
    assert [(s.source, s.id) for s in result.sightings] == [
        ("git", "p1"),
        ("hub", "d1"),
        ("otel", "span-1"),
    ]
    assert result.sources == ("git", "hub", "otel")


def test_cs1_33_one_source_seeing_one_change_twice_under_two_ids_keeps_both_sightings() -> None:
    result = only(
        pu.join([h.change(source="hub", id="d1"), h.change(source="hub", id="d2", when=h.at(1))])
    )
    assert [(s.source, s.id) for s in result.sightings] == [("hub", "d1"), ("hub", "d2")]
    assert result.sources == ("hub",)


def test_cs1_33_a_change_already_joined_can_be_joined_with_a_new_report() -> None:
    first = only(
        pu.join([h.change(source="git", id="p1"), h.change(source="hub", id="d1", when=h.at(1))])
    )
    result = only(pu.join([h.change(source="otel", id="s1", when=h.at(2)), first]))
    assert result.sources == ("git", "hub", "otel")
    assert len(result.sightings) == 3


def test_cs1_33_join_takes_any_iterable_and_an_empty_one() -> None:
    assert pu.join(iter([h.change()])) == pu.join([h.change()])
    assert pu.join(c for c in (h.change(), h.change())) == pu.join([h.change()])
    empty = pu.join([])
    assert (empty.changes, empty.conflicts) == ((), ())


# --- CS1.34 -------------------------------------------------------------------------------


def test_cs1_34_before_is_filled_from_the_one_source_that_knows_it() -> None:
    knows = h.change(source="git", id="p1", before="c0")
    does_not = h.change(source="otel", id="s1", before=None)
    for given_order in ([knows, does_not], [does_not, knows]):
        joined = pu.join(given_order)
        assert only(joined).before == "c0"
        assert joined.conflicts == ()


def test_cs1_34_before_stays_unknown_when_no_source_knows_it() -> None:
    joined = pu.join(
        [
            h.change(source="git", id="p1", before=None),
            h.change(source="otel", id="s1", before=None),
        ]
    )
    assert only(joined).before is None
    assert joined.conflicts == ()


def test_cs1_34_two_sources_that_agree_on_before_are_not_a_conflict() -> None:
    joined = pu.join(
        [h.change(source="git", id="p1", before="c0"), h.change(source="hub", id="d1", before="c0")]
    )
    assert only(joined).before == "c0"
    assert joined.conflicts == ()


@pytest.mark.parametrize(
    ("one", "other", "union"),
    [
        (("before",), ("after",), ("before", "after")),
        ((), ("after",), ("after",)),
        (("before", "after"), (), ("before", "after")),
        ((), (), ()),
        (("after",), ("after",), ("after",)),
    ],
)
def test_cs1_34_pinnable_is_the_union(
    one: tuple[str, ...], other: tuple[str, ...], union: tuple[str, ...]
) -> None:
    a = h.change(source="git", id="p1", pinnable=one)
    b = h.change(source="hub", id="d1", pinnable=other)
    for given_order in ([a, b], [b, a]):
        assert only(pu.join(given_order)).pinnable == frozenset(union)


def test_cs1_34_a_before_filled_from_one_source_is_pinnable_only_if_some_source_said_so() -> None:
    cannot_pin = h.change(source="otel", id="s1", before=None, pinnable={"after"})
    can_pin = h.change(source="git", id="p1", before="c0", pinnable={"before"})
    silent = h.change(source="git", id="p1", before="c0", pinnable=())
    assert only(pu.join([cannot_pin, can_pin])).pinnable == h.BOTH
    assert only(pu.join([cannot_pin, silent])).pinnable == frozenset({"after"})


def test_cs1_34_scope_is_the_given_one_when_the_others_do_not_know() -> None:
    says = h.change(source="flags", id="f1", scope=HALF_RANDOM())
    does_not = h.change(source="git", id="p1")
    for given_order in ([says, does_not], [does_not, says]):
        joined = pu.join(given_order)
        assert only(joined).scope == HALF_RANDOM()
        assert joined.conflicts == ()


def test_cs1_34_all_traffic_not_at_random_is_a_given_scope_not_the_unknown_one() -> None:
    says = h.change(source="flags", id="f1", scope=pu.Scope(fraction=1.0, random=False))
    joined = pu.join([says, h.change(source="git", id="p1")])
    assert only(joined).scope == pu.Scope(fraction=1.0, random=False)
    assert joined.conflicts == ()


def test_cs1_34_scope_stays_unknown_when_no_source_knows_it() -> None:
    joined = pu.join([h.change(source="git", id="p1"), h.change(source="hub", id="d1")])
    assert only(joined).scope == h.unknown_scope()
    assert joined.conflicts == ()


def test_cs1_34_two_sources_that_agree_on_scope_are_not_a_conflict() -> None:
    joined = pu.join(
        [
            h.change(source="flags", id="f1", scope=QUARTER()),
            h.change(source="hub", id="d1", scope=QUARTER()),
        ]
    )
    assert only(joined).scope == QUARTER()
    assert joined.conflicts == ()


def test_cs1_34_join_never_invents_a_before_a_scope_or_a_side() -> None:
    lone = h.change(before=None, pinnable=())
    assert only(pu.join([lone])) == lone


# --- CS1.35 -------------------------------------------------------------------------------


def disagree_on_before() -> list[Any]:
    return [
        h.change(
            source="hub", id="d1", before="bbb", pinnable=h.BOTH, when=h.at(1), precision="minute"
        ),
        h.change(source="git", id="p1", before="aaa", pinnable=h.BOTH),
    ]


def test_cs1_35_a_disagreement_on_before_keeps_neither() -> None:
    for given_order in (disagree_on_before(), list(reversed(disagree_on_before()))):
        joined = pu.join(given_order)
        result = only(joined)
        assert result.before is None
        assert result.pinnable == frozenset({"after"})
        assert result.sources == ("git", "hub")
        assert len(result.sightings) == 2


def test_cs1_35_a_disagreement_on_before_is_recorded_as_a_conflict() -> None:
    for given_order in (disagree_on_before(), list(reversed(disagree_on_before()))):
        joined = pu.join(given_order)
        assert len(joined.conflicts) == 1
        conflict = joined.conflicts[0]
        assert isinstance(conflict, pu.Conflict)
        assert conflict.key == only(joined).key
        assert conflict.field == "before"
        assert conflict.values == ("aaa", "bbb")
        assert sorted(set(conflict.sources)) == ["git", "hub"]
        assert isinstance(conflict.sources, tuple)


def test_cs1_35_a_third_source_that_does_not_know_does_not_settle_a_disagreement() -> None:
    joined = pu.join(
        [*disagree_on_before(), h.change(source="otel", id="s1", before=None, when=h.at(2))]
    )
    assert only(joined).before is None
    assert "before" not in only(joined).pinnable
    assert len(joined.conflicts) == 1


def test_cs1_35_a_third_source_that_sides_with_one_does_not_settle_a_disagreement() -> None:
    joined = pu.join(
        [*disagree_on_before(), h.change(source="otel", id="s1", before="aaa", pinnable=h.BOTH)]
    )
    assert only(joined).before is None
    assert "before" not in only(joined).pinnable
    assert [c.field for c in joined.conflicts] == ["before"]
    assert set(joined.conflicts[0].values) == {"aaa", "bbb"}
    assert set(joined.conflicts[0].sources) == {"git", "hub", "otel"}


def disagree_on_scope() -> list[Any]:
    return [
        h.change(source="flags", id="f1", scope=HALF_RANDOM(), pinnable=h.BOTH),
        h.change(source="hub", id="d1", scope=QUARTER(), pinnable=h.BOTH, when=h.at(1)),
    ]


def test_cs1_35_a_disagreement_on_scope_takes_the_unknown_scope_and_is_recorded() -> None:
    for given_order in (disagree_on_scope(), list(reversed(disagree_on_scope()))):
        joined = pu.join(given_order)
        result = only(joined)
        assert result.scope == h.unknown_scope()
        assert result.before == "c0"
        assert result.pinnable == h.BOTH  # a disagreement on scope takes no side away
        assert len(joined.conflicts) == 1
        conflict = joined.conflicts[0]
        assert conflict.key == result.key
        assert conflict.field == "scope"
        assert len(conflict.values) == 2
        assert all(isinstance(v, str) for v in conflict.values)
        assert list(conflict.values) == sorted(conflict.values)
        assert sorted(set(conflict.sources)) == ["flags", "hub"]


def test_cs1_35_a_random_and_a_non_random_split_of_the_same_size_disagree() -> None:
    joined = pu.join(
        [
            h.change(source="flags", id="f1", scope=pu.Scope(fraction=0.5, random=True)),
            h.change(source="hub", id="d1", scope=pu.Scope(fraction=0.5, random=False)),
        ]
    )
    assert only(joined).scope == h.unknown_scope()
    assert [c.field for c in joined.conflicts] == ["scope"]


def test_cs1_35_a_disagreement_on_both_is_two_conflicts_on_one_change() -> None:
    joined = pu.join(
        [
            h.change(source="flags", id="f1", before="aaa", scope=HALF_RANDOM(), pinnable=h.BOTH),
            h.change(source="hub", id="d1", before="bbb", scope=QUARTER(), pinnable=h.BOTH),
        ]
    )
    result = only(joined)
    assert (result.before, result.scope, result.pinnable) == (
        None,
        h.unknown_scope(),
        frozenset({"after"}),
    )
    assert sorted(c.field for c in joined.conflicts) == ["before", "scope"]
    assert {c.key for c in joined.conflicts} == {result.key}


def test_cs1_35_a_change_is_never_dropped_for_a_conflict() -> None:
    bystander = h.change(service="search", source="git", id="p9", when=h.at(-3))
    joined = pu.join([*disagree_on_before(), *disagree_on_scope_elsewhere(), bystander])
    assert len(joined.changes) == 3
    assert bystander in joined.changes
    assert len(joined.conflicts) == 2
    assert {c.key for c in joined.conflicts} < {c.key for c in joined.changes}


def disagree_on_scope_elsewhere() -> list[Any]:
    return [
        h.change(environment="staging", source="flags", id="f1", scope=HALF_RANDOM()),
        h.change(environment="staging", source="hub", id="d1", scope=QUARTER()),
    ]


def test_cs1_35_the_sighting_of_each_disagreeing_source_is_kept() -> None:
    result = only(pu.join(disagree_on_before()))
    assert [(s.source, s.id) for s in result.sightings] == [("git", "p1"), ("hub", "d1")]


# --- CS1.36 -------------------------------------------------------------------------------


def shuffled(items: list[Any], seed: int) -> list[Any]:
    out = list(items)
    random.Random(seed).shuffle(out)
    return out


def test_cs1_36_the_generated_reports_include_the_three_named_cases() -> None:
    for pair in gen.differing_in_one_key_field():
        assert len({c.key for c in pair}) == 2
        assert len(pu.join(pair).changes) == 2
    tied = gen.tying_on_time()
    assert len({c.effective_at for c in tied}) == 1
    one_sided = gen.before_known_to_one_side_only()
    assert [c.before for c in one_sided] == [None, "h0"]
    assert only(pu.join(one_sided)).before == "h0"


@given(reports=gen.reports(), seed=st.integers(0, 10**6))
@example(reports=None, seed=1)
def test_cs1_36_the_order_reports_arrive_in_never_matters(reports: Any, seed: int) -> None:
    if reports is None:  # the three cases that must be among the generated changes
        reports = [
            *[c for pair in gen.differing_in_one_key_field() for c in pair],
            *gen.tying_on_time(),
            *gen.before_known_to_one_side_only(),
        ]
        for n in range(25):
            assert pu.join(shuffled(reports, n)) == pu.join(reports)
        assert pu.join(list(reversed(reports))) == pu.join(reports)
        return
    assert pu.join(shuffled(reports, seed)) == pu.join(reports)
    assert pu.join(list(reversed(reports))) == pu.join(reports)


@given(reports=gen.reports(), seed=st.integers(0, 10**6))
def test_cs1_36_a_report_heard_twice_changes_nothing(reports: Any, seed: int) -> None:
    assert pu.join(shuffled(reports + reports, seed)) == pu.join(reports)


@given(reports=gen.reports())
def test_cs1_36_joining_again_never_changes_the_changes(reports: Any) -> None:
    once = pu.join(reports)
    assert pu.join(once.changes).changes == once.changes


@given(reports=gen.reports())
@example(reports=None)
def test_cs1_36_joining_again_gives_the_same_result_where_no_source_disagrees(reports: Any) -> None:
    if reports is None:
        reports = [*gen.tying_on_time(), *gen.before_known_to_one_side_only()]
    once = pu.join(reports)
    assume(once.conflicts == ())
    assert pu.join(once.changes) == once
    assert pu.join(shuffled(list(once.changes), 3)) == once


@given(a=gen.reports(6), b=gen.reports(6))
@example(a=None, b=None)
def test_cs1_36_joining_in_two_steps_gives_what_one_step_gives_where_no_source_disagrees(
    a: Any, b: Any
) -> None:
    if a is None:
        a = [*gen.tying_on_time()[:2], gen.before_known_to_one_side_only()[0]]
        b = [*gen.tying_on_time()[2:], gen.before_known_to_one_side_only()[1]]
    whole = pu.join(a + b)
    assume(whole.conflicts == ())
    assert pu.join([*pu.join(a).changes, *b]) == whole
    assert pu.join([*a, *pu.join(b).changes]) == whole
    assert pu.join([*pu.join(a).changes, *pu.join(b).changes]) == whole


@given(reports=gen.reports())
def test_cs1_36_the_result_is_one_change_per_key_in_order_with_ordered_sightings(
    reports: Any,
) -> None:
    joined = pu.join(reports)
    keys = [c.key for c in joined.changes]
    assert sorted(set(keys)) == sorted({c.key for c in reports})
    assert len(keys) == len(set(keys))
    assert list(joined.changes) == sorted(joined.changes, key=h.change_order)
    for c in joined.changes:
        heard = {(s.source, s.id) for r in reports if r.key == c.key for s in r.sightings}
        assert {(s.source, s.id) for s in c.sightings} == heard
        assert len(c.sightings) == len(heard)
        assert list(c.sightings) == sorted(c.sightings, key=h.sighting_order)
        best = min(
            (s for r in reports if r.key == c.key for s in r.sightings), key=h.sighting_order
        )
        assert (c.effective_at, c.precision) == (best.effective_at, best.precision)
    assert {k.key for k in joined.conflicts} <= set(keys)


@given(reports=gen.reports())
def test_cs1_36_what_the_reports_said_decides_before_scope_and_sides(reports: Any) -> None:
    joined = pu.join(reports)
    unknown = h.unknown_scope()
    for c in joined.changes:
        mine = [r for r in reports if r.key == c.key]
        befores = {r.before for r in mine if r.before is not None}
        scopes = {r.scope for r in mine if r.scope != unknown}
        fields = sorted(k.field for k in joined.conflicts if k.key == c.key)
        sides = frozenset().union(*(r.pinnable for r in mine))

        assert c.before == (next(iter(befores)) if len(befores) == 1 else None)
        assert c.scope == (next(iter(scopes)) if len(scopes) == 1 else unknown)
        assert c.pinnable == (sides - {"before"} if len(befores) > 1 else sides)
        assert fields == sorted(
            (["before"] if len(befores) > 1 else []) + (["scope"] if len(scopes) > 1 else [])
        )


# --- CS1.37 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param(
            {"environment": "staging"},
            {"environment": "production"},
            id="staging-and-production-deploys-of-one-commit",
        ),
        pytest.param(
            {"kind": "prompt"}, {"kind": "config"}, id="a-prompt-and-a-config-sharing-a-hash"
        ),
        pytest.param(
            {"service": "pricing"}, {"service": "search"}, id="two-services-on-one-commit"
        ),
        pytest.param({"after": "c1"}, {"after": "c2"}, id="two-commits-to-one-service"),
        pytest.param(
            {"after": "9f3c"}, {"after": "9f3c2b7a"}, id="a-short-commit-and-the-full-one"
        ),
    ],
)
def test_cs1_37_join_never_merges_across_a_key_field(
    one: dict[str, str], other: dict[str, str]
) -> None:
    a = h.change(source="git", id="p1", **one)
    b = h.change(source="hub", id="p1", **other)
    same_source = h.change(source="git", id="p1", **other)
    for reports in ([a, b], [b, a], [a, same_source]):
        joined = pu.join(reports)
        assert len(joined.changes) == 2
        assert set(joined.changes) == set(reports)
        assert joined.conflicts == ()
        assert all(len(c.sightings) == 1 for c in joined.changes)


def test_cs1_37_changes_alike_in_three_key_fields_each_join_only_with_their_own() -> None:
    reports = [c for pair in gen.differing_in_one_key_field() for c in pair]
    joined = pu.join(reports)
    assert len(joined.changes) == 5  # the shared base and one more for each of the four fields
    assert joined.conflicts == ()
    base = next(c for c in joined.changes if c.key == reports[0].key)
    assert base == reports[0]


def test_cs1_37_changes_are_ordered_by_time_then_key() -> None:
    reports = [
        h.change(after="x1", when=h.at(5)),
        h.change(after="x2", when=h.at(5)),
        h.change(after="x3", when=h.at(5)),
        h.change(after="x0", when=h.at(-5)),
        h.change(after="x9", when=h.at(50)),
    ]
    result = pu.join(shuffled(reports, 4)).changes
    assert result == h.in_order(reports)
    assert [c.after for c in result][0] == "x0"
    assert [c.after for c in result][-1] == "x9"


# --- CS1.38 -------------------------------------------------------------------------------


def test_cs1_38_join_makes_no_network_call_and_reads_no_clock_and_no_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports = [
        *disagree_on_before(),
        *disagree_on_scope_elsewhere(),
        h.change(service="search", source="hub", id="d7", evidence=STABLE(), when=h.at(7)),
        h.change(service="search", source="git", id="p7", before=None),
    ]
    expected = pu.join(reports)
    touched: list[str] = []

    def refuse(what: str) -> Any:
        def refused(*args: Any, **kwargs: Any) -> Any:
            touched.append(what)
            raise AssertionError(f"join used {what}")

        return refused

    with monkeypatch.context() as patched:
        for name in (
            "time",
            "time_ns",
            "monotonic",
            "monotonic_ns",
            "perf_counter",
            "perf_counter_ns",
            "localtime",
            "gmtime",
        ):
            patched.setattr(time, name, refuse(f"time.{name}"))
        patched.setattr(socket, "socket", refuse("socket.socket"))
        patched.setattr(socket, "create_connection", refuse("socket.create_connection"))
        patched.setattr(socket, "getaddrinfo", refuse("socket.getaddrinfo"))
        patched.setattr(builtins, "open", refuse("open"))
        patched.setattr(io, "open", refuse("io.open"))
        patched.setattr(os, "open", refuse("os.open"))
        patched.setattr(os, "stat", refuse("os.stat"))
        patched.setattr(os, "listdir", refuse("os.listdir"))
        patched.setattr(pathlib.Path, "open", refuse("Path.open"))
        patched.setattr(pathlib.Path, "read_text", refuse("Path.read_text"))
        patched.setattr(pathlib.Path, "read_bytes", refuse("Path.read_bytes"))
        result = pu.join(list(reversed(reports)))

    assert touched == []
    assert result == expected


def test_cs1_38_join_leaves_what_it_was_given_as_it_was() -> None:
    reports = disagree_on_before()
    copies = disagree_on_before()
    pu.join(reports)
    assert reports == copies


# --- CS1.49: a sighting's id names the event, never the version --------------------------------
#
# Version B is deployed, rolled back to A, and deployed again. The key leaves out time, so both
# deploys of B are one change; what keeps them apart is that each event has its own id.

A, B = "aaa1", "bbb2"
FIRST, BACK, AGAIN = h.at(0), h.at(10), h.at(20)


def redeployed(ids: tuple[str, str, str], *, source: str = "deploys") -> list[Any]:
    """Deploy B, roll back to A, deploy B again, each reported under the id given."""
    return [
        h.change(source=source, id=ids[0], before=A, after=B, when=FIRST),
        h.change(source=source, id=ids[1], before=B, after=A, when=BACK),
        h.change(source=source, id=ids[2], before=A, after=B, when=AGAIN),
    ]


def last_applied(changes: Any) -> Any:
    """The change holding the latest sighting of all: the state the service was left in."""
    return max(changes, key=lambda c: max(s.effective_at for s in c.sightings))


def test_cs1_49_deployed_rolled_back_and_deployed_again_stays_three_sightings() -> None:
    reports = redeployed(("dep-1", "dep-2", "dep-3"))
    for given_order in (reports, list(reversed(reports)), shuffled(reports, 5)):
        joined = pu.join(given_order)
        assert joined.conflicts == ()
        assert len(joined.changes) == 2
        to_b = next(c for c in joined.changes if c.after == B)
        to_a = next(c for c in joined.changes if c.after == A)
        assert [(s.id, s.effective_at) for s in to_b.sightings] == [
            ("dep-1", FIRST),
            ("dep-3", AGAIN),
        ]
        assert [(s.id, s.effective_at) for s in to_a.sightings] == [("dep-2", BACK)]
        assert sum(len(c.sightings) for c in joined.changes) == 3


def test_cs1_49_the_last_state_is_the_live_version() -> None:
    joined = pu.join(redeployed(("dep-1", "dep-2", "dep-3")))
    last = last_applied(joined.changes)
    assert last.after == B
    assert max(s.effective_at for s in last.sightings) == AGAIN
    rollback = next(c for c in joined.changes if c.after == A)
    assert FIRST < rollback.effective_at < AGAIN


def test_cs1_49_three_events_polled_at_once_are_three_changes_in_the_intake() -> None:
    reports = redeployed(("dep-1", "dep-2", "dep-3"), source="acme")
    intake = h.run_poll(h.load("Fake", poll=list(reversed(reports))))
    assert intake.refused == ()
    assert intake.changes == tuple(reports)
    assert only_b_sightings(pu.join(intake.changes)) == ["dep-1", "dep-3"]


def only_b_sightings(joined: Any) -> list[str]:
    return [s.id for c in joined.changes if c.after == B for s in c.sightings]


def test_cs1_49_the_same_version_under_two_event_ids_is_two_sightings() -> None:
    first = h.change(source="deploys", id="dep-1", after=B, when=FIRST)
    again = h.change(source="deploys", id="dep-3", after=B, when=AGAIN)
    for given_order in ([first, again], [again, first], [first, again, first, again]):
        result = only(pu.join(given_order))
        assert [s.id for s in result.sightings] == ["dep-1", "dep-3"]
        assert [s.effective_at for s in result.sightings] == [FIRST, AGAIN]
        assert result.sources == ("deploys",)


def test_cs1_49_same_version_same_time_and_same_evidence_under_two_ids_is_still_two_sightings() -> (
    None
):
    # Nothing but source and id makes two reports one sighting: not the version, not the time,
    # not the precision, not what the source said about it.
    one = h.change(source="deploys", id="dep-1", after=B, evidence=STABLE())
    two = h.change(source="deploys", id="dep-2", after=B, evidence=STABLE())
    assert [s.id for s in only(pu.join([one, two])).sightings] == ["dep-1", "dep-2"]


def test_cs1_49_the_same_event_id_twice_is_one_sighting_as_before() -> None:
    once = h.change(source="deploys", id="dep-1", after=B, when=FIRST)
    redelivered = h.change(source="deploys", id="dep-1", after=B, when=FIRST)
    result = only(pu.join([once, redelivered, once]))
    assert len(result.sightings) == 1
    assert result == once


def test_cs1_49_an_id_that_is_the_version_loses_the_second_deploy() -> None:
    # What an id per event prevents, held as a test so the rule of CS1.32 is not loosened to
    # hide it: a source that uses the version as its id reports two deploys of B as one event,
    # the earlier time is kept, and the service then reads as left on A while B is live.
    joined = pu.join(redeployed((B, A, B)))
    to_b = next(c for c in joined.changes if c.after == B)
    assert [(s.id, s.effective_at) for s in to_b.sightings] == [(B, FIRST)]
    assert last_applied(joined.changes).after == A


def test_cs1_49_every_sighting_of_a_redeployed_version_reads_back() -> None:
    for c in pu.join(redeployed(("dep-1", "dep-2", "dep-3"))).changes:
        assert pu.from_json(pu.to_json(c)) == c
        assert len(pu.public(c).sightings) == len(c.sightings)
