"""Properties over generated change histories (CS4.1, CS4.2, CS4.5, CS4.21, CS4.27, CS4.28,
CS4.39, CS4.40, CS4.41, CS4.54), with the slow reference of `tests/sets_reference.py` as the oracle
for CS4.27 and CS4.39.

The histories are `tests/sets_strategies.py`'s: ties on time, a rollback and a re-apply inside
one set, supersede chains across sources and approximate changes straddling a close all occur
(`test_the_generated_histories_hold_every_case`). A late sighting of a change in a set already
built is added by the CS4.40 and CS4.41 tests themselves.

CS4.1's `build(join(x).changes) == build(x)` is claimed where `join(x)` has no conflict, the id
always; CS4.27 lets `held` list some of a candidate's node's changes.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from hypothesis import assume, find, given
from hypothesis import strategies as st

import poisson_graph as pu
from tests import sets_helpers as sh
from tests import sets_reference as ref
from tests import sets_strategies as gen
from tests.sets_helpers import S


def one(
    inputs: dict[str, Any], changes: list[Any] | None = None, *, environment: str = sh.ENV
) -> Any:
    return sh.build(
        inputs["changes"] if changes is None else changes,
        before=sh.before_point(inputs["measured"]),
        close=sh.by_measurement(inputs["close_at"]),
        width=gen.WIDTH,
        environment=environment,
    )


def reference_of(
    inputs: dict[str, Any], changes: list[Any] | None = None, *, environment: str = sh.ENV
) -> dict[str, Any]:
    return sh.reference(
        inputs["changes"] if changes is None else changes,
        before=inputs["measured"],
        close_at=inputs["close_at"],
        width=gen.WIDTH,
        environment=environment,
    )


def chain_keys(change_set: Any) -> set[str]:
    return {
        s.change.key for e in [*change_set.candidates, *change_set.rolled_back] for s in e.steps
    }


# --- the generated histories hold every kind of case ---------------------------------------------------


def test_the_generated_histories_hold_every_case() -> None:
    for kind in ("ties", "reapplied", "across_sources", "approximate"):
        find(gen.history(), lambda h, kind=kind: gen.every_case_listed(h)[kind])

    def straddles_a_close(drawn: tuple[list[Any], dict[Any, str]]) -> bool:
        run = sh.run_reference(drawn[0], drawn[1], width=gen.WIDTH)
        held = [why for _, _, _, result in run for _, why in result["held"]]
        return "straddles_close" in held and len(run) >= 2

    find(st.tuples(gen.history(), gen.measured_at_start()), straddles_a_close)

    def rolled_back_and_reapplied_in_one_set(drawn: tuple[list[Any], dict[Any, str]]) -> bool:
        run = sh.run_reference(drawn[0], drawn[1], width=gen.WIDTH)
        for _, _, _, result in run:
            for entry in result["candidates"]:
                k = [s[0] for s in entry["steps"]]
                if len(k) != len(set(k)):
                    return True
        return False

    find(st.tuples(gen.history(), gen.measured_at_start()), rolled_back_and_reapplied_in_one_set)


# --- CS4.1 ----------------------------------------------------------------------------------------


@given(gen.one_set(), st.randoms(use_true_random=False))
def test_cs4_01_the_same_changes_give_the_same_set_whatever_order_they_arrive_in(
    inputs: dict[str, Any], rnd: Any
) -> None:
    x = inputs["changes"]
    shuffled = list(x)
    rnd.shuffle(shuffled)
    made = one(inputs)
    assert one(inputs, shuffled) == made
    assert one(inputs, x + x) == made
    joined = pu.join(x)
    again = one(inputs, list(joined.changes))
    assert again.id == made.id
    if not joined.conflicts:
        assert again == made
    assert made.before == sh.before_point(inputs["measured"])
    assert made.close == sh.by_measurement(inputs["close_at"])


@given(gen.history(), gen.measured_at_start(), st.randoms(use_true_random=False))
def test_cs4_01_the_same_changes_give_the_same_close_whatever_order_they_arrive_in(
    changes: list[Any], measured: dict[Any, str], rnd: Any
) -> None:
    before = sh.before_point(measured)
    shuffled = list(changes)
    rnd.shuffle(shuffled)
    made = sh.close_time(changes, before=before)
    assert sh.close_time(shuffled, before=before) == made
    assert sh.close_time(changes + changes, before=before) == made
    assert sh.close_time(list(pu.join(changes).changes), before=before) == made


# --- CS4.27, CS4.2, CS4.28 --------------------------------------------------------------------------


@given(gen.one_set())
def test_cs4_27_a_set_lists_what_the_slow_reference_lists(inputs: dict[str, Any]) -> None:
    expected = reference_of(inputs)
    made = one(inputs)
    assert sh.summary(made) == sh.listed(expected)


@given(gen.one_set())
def test_cs4_27_every_node_and_every_change_is_in_one_place(inputs: dict[str, Any]) -> None:
    expected = reference_of(inputs)
    made = one(inputs)
    candidates = [(c.service, c.kind) for c in made.candidates]
    rolled = [(r.service, r.kind) for r in made.rolled_back]
    assert not set(candidates) & set(rolled)
    in_chain = chain_keys(made)
    held = [h.change.key for h in made.held]
    assert len(held) == len(set(held))
    assert not in_chain & set(held)
    mine = {c.key for c in pu.join(inputs["changes"]).changes if c.environment == sh.ENV}
    assert in_chain | set(held) <= mine
    for key, where in expected["place"].items():
        assert (key in in_chain) == (where == "chain")
        assert (key in held) == (where == "held")


@given(gen.one_set())
def test_cs4_02_no_set_has_two_candidates_for_one_node(inputs: dict[str, Any]) -> None:
    made = one(inputs)
    nodes = [(c.service, c.kind) for c in made.candidates]
    assert len(nodes) == len(set(nodes))
    for c in made.candidates:
        assert c.versions == tuple(s.change.after for s in c.steps[:-1])
        assert c.after == c.steps[-1].change.after


@given(gen.one_set())
def test_cs4_28_entries_are_in_the_documented_orders(inputs: dict[str, Any]) -> None:
    made = one(inputs, environment=sh.ENV)
    assert [(c.at, c.key) for c in made.candidates] == sorted(
        (c.at, c.key) for c in made.candidates
    )
    rolled = [(r.at, r.steps[-1].change.key) for r in made.rolled_back]
    assert rolled == sorted(rolled)
    held = [(h.change.effective_at, h.change.key) for h in made.held]
    assert held == sorted(held)
    conflicts = [(c.key, c.field) for c in made.conflicts]
    assert conflicts == sorted(conflicts)


# --- CS4.5 ----------------------------------------------------------------------------------------


@given(gen.one_set())
def test_cs4_05_a_set_never_mixes_environments(inputs: dict[str, Any]) -> None:
    sets = S()
    x = inputs["changes"]
    envs = sets.environments(x)
    assert list(envs) == sorted({c.environment for c in x})
    assert isinstance(envs, tuple)
    for env in envs:
        mixed = one(inputs, environment=env)
        alone = one(inputs, [c for c in x if c.environment == env], environment=env)
        assert mixed == alone
        assert mixed.environment == env
        every = [s.change for e in [*mixed.candidates, *mixed.rolled_back] for s in e.steps] + [
            h.change for h in mixed.held
        ]
        assert all(c.environment == env for c in every)


def test_cs4_05_environments_of_nothing_is_empty() -> None:
    assert S().environments([]) == ()


# --- CS4.21 ---------------------------------------------------------------------------------------


def anchors(changes: list[Any], measured: dict[Any, str]) -> dict[Any, Any]:
    """Each node's precise anchor time, worked out with the reference's own pieces."""
    out = {}
    by_node: dict[Any, list[Any]] = {}
    for c in pu.join(changes).changes:
        if c.environment == sh.ENV:
            by_node.setdefault(ref.node_of(c), []).append(c)
    for node, version in measured.items():
        precise = [c for c in by_node.get(node, []) if not ref.is_approximate(c)]
        found = ref.precise_steps(precise)
        anchor = ref.find_anchor(
            found.steps, [], before_at=sh.B0, measured=version, width=timedelta(0)
        )
        if anchor is not None:
            out[node] = anchor.lo
    return out


@given(gen.one_set(), st.data())
def test_cs4_21_passing_more_history_changes_nothing(inputs: dict[str, Any], data: Any) -> None:
    found = anchors(inputs["changes"], inputs["measured"])
    assume(found)
    extra = []
    for i, (node, anchor_at) in enumerate(sorted(found.items())):
        for j in range(data.draw(st.integers(min_value=1, max_value=3))):
            minutes_before = data.draw(st.integers(min_value=1, max_value=40))
            when = anchor_at - timedelta(minutes=minutes_before)
            approximate = data.draw(st.booleans())
            if approximate:
                when -= gen.WIDTH  # its whole uncertainty before the anchor
            extra.append(
                sh.h.change(
                    service=node[0],
                    kind=node[1],
                    before=data.draw(st.sampled_from([None, *gen.VERSIONS, f"h{i}{j}x"])),
                    after=f"h{i}{j}",
                    source=data.draw(st.sampled_from(gen.SOURCES)),
                    id=f"history-{i}-{j}",
                    when=when,
                    precision="approximate"
                    if approximate
                    else data.draw(st.sampled_from(["exact", "minute"])),
                )
            )
    more = inputs["changes"] + extra
    assert one(inputs, more) == one(inputs)
    before = sh.before_point(inputs["measured"])
    assert sh.close_time(more, before=before) == sh.close_time(inputs["changes"], before=before)


# --- CS4.39 and CS4.54 ----------------------------------------------------------------------------------


def runs(changes: list[Any], measured: dict[Any, str]) -> tuple[list[Any], list[Any]]:
    expected = sh.run_reference(changes, measured, width=gen.WIDTH)
    made = sh.run_sets(changes, sh.before_point(measured), width=gen.WIDTH)
    return made, expected


@given(gen.history(), gen.measured_at_start())
def test_cs4_39_one_set_after_another_is_the_reference_s(
    changes: list[Any], measured: dict[Any, str]
) -> None:
    made, expected = runs(changes, measured)
    assert len(made) == len(expected)
    for s, (before_at, versions, (close_at, by), result) in zip(made, expected):
        assert (s.before.at, sh.versions_of(s.before)) == (before_at, versions)
        assert (s.close.at, s.close.by) == (close_at, by)
        assert sh.summary(s) == sh.listed(result)


@given(gen.history(), gen.measured_at_start())
def test_cs4_39_every_precise_step_is_in_exactly_one_set_and_candidates_link(
    changes: list[Any], measured: dict[Any, str]
) -> None:
    made, _ = runs(changes, measured)
    assume(made)
    last_close = made[-1].close.at
    seen: dict[tuple[str, Any], int] = {}
    held_in: dict[str, int] = {}
    for s in made:
        for e in [*s.candidates, *s.rolled_back]:
            for step in e.steps:
                if step.precision != "approximate":
                    seen[(step.change.key, step.at)] = seen.get((step.change.key, step.at), 0) + 1
        for h in s.held:
            held_in[h.change.key] = held_in.get(h.change.key, 0) + 1
    assert all(n == 1 for n in seen.values())
    for c in pu.join(changes).changes:
        if c.environment != sh.ENV or all(s.precision == "approximate" for s in c.sightings):
            continue
        times = [s.effective_at for s in c.sightings if s.precision != "approximate"]
        if sh.B0 < min(times) <= last_close:
            assert any(k == c.key for k, _ in seen) or c.key in held_in
    last_after: dict[Any, str] = {}
    for s in made:
        known = sh.versions_of(s.before)
        for c in s.candidates:
            node = (c.service, c.kind)
            if node in known and node in last_after:
                assert c.before == last_after[node]
            last_after[node] = c.after
        for r in s.rolled_back:
            last_after[(r.service, r.kind)] = r.version


@given(gen.history(), gen.measured_at_start())
def test_cs4_54_no_set_lists_the_previous_set_s_steps_again(
    changes: list[Any], measured: dict[Any, str]
) -> None:
    made, _ = runs(changes, measured)
    for first, second in zip(made, made[1:]):
        before = {
            (s.change.key, s.at) for e in [*first.candidates, *first.rolled_back] for s in e.steps
        }
        after = {
            (s.change.key, s.at) for e in [*second.candidates, *second.rolled_back] for s in e.steps
        }
        assert not before & after
        listed_before = chain_keys(first)
        for e in [*second.candidates, *second.rolled_back]:
            for s in e.steps:
                if s.change.key in listed_before:
                    assert s.at > first.close.at, (
                        "a change of one set's chain is in the next only by a step of its own"
                    )
        hard = {h.change.key for h in first.held if h.reason != "straddles_close"}
        assert not hard & {
            s.change.key for c in second.candidates for s in c.steps if s.at <= first.close.at
        }


# --- CS4.40 and CS4.41 over generated histories ----------------------------------------------------------


#: How many generated examples reached each check below that is made only on some examples.
REACHED: Counter[str] = Counter()


def frozen_with_candidate(made: list[Any], index: int) -> Any:
    with_candidates = [s for s in made if s.candidates]
    assume(with_candidates)
    return with_candidates[index % len(with_candidates)]


@given(gen.history(), gen.measured_at_start(), st.integers(min_value=0, max_value=5), st.data())
def a_later_sighting_of_a_frozen_set_s_change(
    changes: list[Any], measured: dict[Any, str], index: int, data: Any
) -> None:
    sets = S()
    made, _ = runs(changes, measured)
    s = frozen_with_candidate(made, index)
    text = sets.to_json(s)
    candidate = data.draw(st.sampled_from(s.candidates))
    c = candidate.steps[-1].change
    minute = data.draw(st.sampled_from(gen.GRID + [g + 2 for g in gen.GRID]))
    precision = data.draw(st.sampled_from(["exact", "minute", "approximate"]))
    late = pu.Change(
        service=c.service,
        kind=c.kind,
        environment=c.environment,
        before=None,
        after=c.after,
        scope=pu.Scope(fraction=1.0, random=None),
        pinnable=frozenset(),
        sightings=(
            pu.Sighting(
                source="late",
                id="late-1",
                effective_at=sh.at(minute),
                precision=precision,
                evidence=None,
            ),
        ),
    )
    more = changes + [late]
    point = sets.next_before(s)
    versions = sh.versions_of(point)
    expected = ref.build(
        more,
        environment=sh.ENV,
        before_at=point.at,
        measured=versions,
        close_at=point.at + timedelta(minutes=30),
        width=gen.WIDTH,
    )
    nxt = sh.build(
        more,
        before=point,
        close=sh.by_measurement(point.at + timedelta(minutes=30)),
        width=gen.WIDTH,
    )
    assert sh.summary(nxt) == sh.listed(expected)
    assert sets.to_json(s) == text
    node_changes = [
        x
        for x in pu.join(more).changes
        if (x.service, x.kind, x.environment) == (c.service, c.kind, c.environment)
    ]
    # "Unless a different version followed": at or after the change's earliest precise sighting,
    # which the late sighting itself may have moved earlier, or at or after the change's own place
    # in `s`, which the late sighting may have moved later.
    joined_c = next(x for x in node_changes if x.key == c.key)
    precise_times = [si.effective_at for si in joined_c.sightings if si.precision != "approximate"]
    earliest = min(precise_times) if precise_times else joined_c.effective_at - gen.WIDTH
    placed = candidate.steps[-1].at
    others_after = any(
        x.key != c.key
        and any(si.effective_at >= earliest or si.effective_at >= placed for si in x.sightings)
        for x in node_changes
    )
    if not others_after and (c.service, c.kind) in versions:  # CS4.40: where the node is known
        REACHED["no candidate again"] += 1
        assert (c.service, c.kind) not in [(x.service, x.kind) for x in nxt.candidates]
    rebuilt_expected = ref.build(
        more,
        environment=sh.ENV,
        before_at=s.before.at,
        measured=sh.versions_of(s.before),
        close_at=s.close.at,
        width=gen.WIDTH,
    )
    original = sh.reference(
        changes,
        before=sh.versions_of(s.before),
        before_at=s.before.at,
        close_at=s.close.at,
        width=gen.WIDTH,
    )
    steps_of = lambda r: (
        [e["steps"] for e in r["candidates"]] + [e["steps"] for e in r["rolled_back"]] + [r["held"]]
    )  # noqa: E731
    if steps_of(rebuilt_expected) == steps_of(original):
        REACHED["same id"] += 1
        rebuilt = sh.build(more, before=s.before, close=s.close, width=gen.WIDTH)
        assert rebuilt.id == s.id


def test_cs4_40_a_later_sighting_of_a_frozen_set_s_change() -> None:
    REACHED.clear()
    a_later_sighting_of_a_frozen_set_s_change()
    assert REACHED["no candidate again"], (
        "no example had a known node with no different version after the change"
    )
    assert REACHED["same id"], "no example rebuilt the frozen set with the same steps"


@given(gen.history(), gen.measured_at_start(), st.integers(min_value=0, max_value=5), st.data())
def a_change_reported_after_a_frozen_set(
    changes: list[Any], measured: dict[Any, str], index: int, data: Any
) -> None:
    sets = S()
    made, _ = runs(changes, measured)
    assume(made)
    s = made[index % len(made)]
    text = sets.to_json(s)
    point = sets.next_before(s)
    known = sh.versions_of(point)
    node = data.draw(st.sampled_from(gen.NODES))
    span = int((s.close.at - s.before.at).total_seconds())
    when = s.before.at + timedelta(seconds=data.draw(st.integers(min_value=1, max_value=span)))
    arrived = sh.h.change(
        service=node[0],
        kind=node[1],
        before=known.get(node, data.draw(st.sampled_from(gen.VERSIONS))),
        after="arrived",
        source="late",
        id="late-1",
        when=when,
        precision=data.draw(st.sampled_from(["exact", "minute"])),
    )
    more = changes + [arrived]
    expected = ref.build(
        more,
        environment=sh.ENV,
        before_at=point.at,
        measured=known,
        close_at=point.at + timedelta(minutes=30),
        width=gen.WIDTH,
    )
    nxt = sh.build(
        more,
        before=point,
        close=sh.by_measurement(point.at + timedelta(minutes=30)),
        width=gen.WIDTH,
    )
    assert sh.summary(nxt) == sh.listed(expected)
    assert sets.to_json(s) == text
    if expected["place"].get(arrived.key) == "chain":
        REACHED["late step"] += 1
        steps = [
            st_
            for e in [*nxt.candidates, *nxt.rolled_back]
            for st_ in e.steps
            if st_.change.key == arrived.key
        ]
        assert steps and all(st_.late for st_ in steps)


def test_cs4_41_a_change_reported_after_a_frozen_set() -> None:
    REACHED.clear()
    a_change_reported_after_a_frozen_set()
    assert REACHED["late step"], "no example put the change reported afterwards in the next set"
