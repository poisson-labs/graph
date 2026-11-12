"""The slow reference is held to the hand-written cases, and its own claims are checked.

`tests/sets_reference.py` is the oracle the generated tests of CS4.27, CS4.39 and CS4.54 compare
`poisson_upstream.sets` against. These tests need no part of `poisson_upstream.sets`: they check
that the reference, written from the spec, agrees with every case written out by hand in
`tests/sets_cases.py`, and that over generated histories it keeps the invariants it is used to
check. They pass before the module exists. A test the reference fails here is a fault in the test
tree, not in the module under test.

Frozen by Session A; Session B changes none.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import assume, given

from tests import sets_cases as cases
from tests import sets_helpers as sh
from tests import sets_reference as ref
from tests import sets_strategies as gen


@pytest.mark.parametrize("name", sorted(cases.CASES))
def test_reference_agrees_with_every_hand_written_case(name: str) -> None:
    c = cases.CASES[name]()
    result = sh.reference(c.changes, before=c.before, before_at=c.before_at, close_at=c.close_at, width=c.width)
    sh.matches(result, c.expected)


def sets_of(changes: list[Any], measured: dict[Any, str]) -> list[Any]:
    try:
        return sh.run_reference(changes, measured, width=gen.WIDTH)
    except ref.Unspecified:
        assume(False)
        raise


@given(gen.history(), gen.measured_at_start())
def test_reference_lists_every_precise_step_in_exactly_one_set(changes: list[Any], measured: dict[Any, str]) -> None:
    # CS4.39's first claim, on the reference.
    run = sets_of(changes, measured)
    assume(run)
    last_close = run[-1][2][0]
    seen: dict[tuple[str, Any], int] = {}
    for _, _, _, result in run:
        listed = {s[0] for c in result["candidates"] for s in c["steps"] if s[2] != "approximate"}
        listed |= {s[0] for r in result["rolled_back"] for s in r["steps"] if s[2] != "approximate"}
        listed |= {k for k, _ in result["held"]}
        for k in listed:
            seen[k] = seen.get(k, 0) + 1
    joined = [c for c in ref.pu.join(changes).changes if c.environment == sh.ENV]
    for change in joined:
        precise = [s.effective_at for s in change.sightings if s.precision != "approximate"]
        if precise and sh.B0 < min(precise) <= last_close:
            assert seen.get(change.key, 0) >= 1
    for change in joined:
        steps_inside = 0
        for _, _, _, result in run:
            chain = {s[0] for c in result["candidates"] for s in c["steps"]} | {s[0] for r in result["rolled_back"] for s in r["steps"]}
            if change.key in chain:
                steps_inside += 1
        # a change is in the chains of two sets only when it has a step of its own in each
        assert steps_inside <= max(1, len({s.effective_at for s in change.sightings}))


@given(gen.history(), gen.measured_at_start())
def test_reference_never_lists_a_set_s_steps_again_in_the_next(changes: list[Any], measured: dict[Any, str]) -> None:
    # CS4.54, on the reference.
    run = sets_of(changes, measured)
    for (_, _, close_a, first), (_, _, _, second) in zip(run, run[1:]):
        first_chain = {s[0] for c in first["candidates"] for s in c["steps"]} | {s[0] for r in first["rolled_back"] for s in r["steps"]}
        for entry in [*second["candidates"], *second["rolled_back"]]:
            for k, when, _, _ in entry["steps"]:
                if k in first_chain:
                    assert when > close_a[0], "a step of one set is listed again by the next"
        held_hard = {k for k, why in first["held"] if why != "straddles_close"}
        for entry in second["candidates"]:
            for k, when, _, _ in entry["steps"]:
                assert k not in held_hard or when > close_a[0], "a held change is a candidate without a step of its own"


@given(gen.history(), gen.measured_at_start())
def test_reference_candidates_link_from_one_set_to_the_next(changes: list[Any], measured: dict[Any, str]) -> None:
    # CS4.39's second claim, on the reference.
    run = sets_of(changes, measured)
    last_after: dict[Any, str] = {}
    for _, versions, _, result in run:
        for entry in result["candidates"]:
            node = (entry["service"], entry["kind"])
            if node in versions and node in last_after:
                assert entry["before"] == last_after[node]
            last_after[node] = entry["after"]
        for entry in result["rolled_back"]:
            last_after[(entry["service"], entry["kind"])] = entry["version"]
