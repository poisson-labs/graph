"""A deployment that took longer than `lookback_s` to succeed is never taken as `before`. "Took" is
from when the deployment was made (its `created_at`) to its `success` status; a deployment that
took exactly `lookback_s` is within it.

What these tests do not touch: a slow deployment's success inside the interval (a deploy slower
than `lookback_s` is outside what CS2.42 promises; set `lookback_s` to the slowest deploy).

The in-process tests show the GitHub source dates on the day before the suite runs
(`own2c_github.moved`), so they hold whatever date they run on.
"""

from __future__ import annotations

import dataclasses
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings

from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2_reference as ref2
from tests import own2_strategies as gen2
from tests import own2c_github as o3
from tests import own2c_slow as slow3
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own2_github import Ids, deployed, success_id
from tests.own2c_github import here


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return gh.only_this_machine(monkeypatch)


# --- the hand-written cases -------------------------------------------------------------------------------

MINUTE = 60

#: Each case: `lookback_s`; the deployments before the interval as (commit, made, first status,
#: success), in seconds after the suite's zero; the interval and the success inside it (`c3`), in
#: seconds; and the commit `before` must be, or None.
SLOW_CASES: dict[str, dict[str, Any]] = {
    # Cases where a source that ignores how long a deployment took takes the slow one.
    "a-lone-slow-deployment": {
        "lookback_s": 10 * MINUTE,
        "before": [(2, 20 * MINUTE, 20 * MINUTE, 60 * MINUTE)],
        "interval": (100 * MINUTE, 200 * MINUTE),
        "inside": (150 * MINUTE, 152 * MINUTE),
        "expected": None,
    },
    "a-slow-deployment-made-after-a-quick-one": {
        "lookback_s": 10 * MINUTE,
        "before": [
            (1, 20 * MINUTE, 20 * MINUTE, 25 * MINUTE),
            (2, 30 * MINUTE, 30 * MINUTE, 60 * MINUTE),
        ],
        "interval": (100 * MINUTE, 200 * MINUTE),
        "inside": (150 * MINUTE, 152 * MINUTE),
        "expected": 1,
    },
    "one-second-longer-than-lookback": {
        "lookback_s": 100,
        "before": [(2, 0, 0, 101), (1, 50, 50, 100)],
        "interval": (5 * MINUTE, 20 * MINUTE),
        "inside": (10 * MINUTE, 11 * MINUTE),
        "expected": 1,
    },
    # A slow deployment that succeeds within `lookback_s` of the interval's start: the lookback is
    # counted from when a deployment was made, not from the poll.
    "slow-and-succeeding-just-before-the-interval": {
        "lookback_s": 10 * MINUTE,
        "before": [
            (1, 40 * MINUTE, 40 * MINUTE, 45 * MINUTE),
            (2, 70 * MINUTE, 70 * MINUTE, 95 * MINUTE),
        ],
        "interval": (100 * MINUTE, 200 * MINUTE),
        "inside": (150 * MINUTE, 152 * MINUTE),
        "expected": 1,
    },
    # Made long before its first status: how long it took counts from its making.
    "made-long-before-its-first-status": {
        "lookback_s": 10 * MINUTE,
        "before": [
            (1, 10 * MINUTE, 10 * MINUTE, 15 * MINUTE),
            (2, 20 * MINUTE, 58 * MINUTE, 60 * MINUTE),
        ],
        "interval": (100 * MINUTE, 200 * MINUTE),
        "inside": (150 * MINUTE, 152 * MINUTE),
        "expected": 1,
    },
    # Exactly `lookback_s` is within it, and the later success is taken.
    "exactly-lookback": {
        "lookback_s": 100,
        "before": [(2, 0, 0, 100), (1, 50, 50, 99)],
        "interval": (5 * MINUTE, 20 * MINUTE),
        "inside": (10 * MINUTE, 11 * MINUTE),
        "expected": 2,
    },
    # Only slow deployments in the environment, one quick one in another: nothing is `before`.
    "slow-ones-only": {
        "lookback_s": 10 * MINUTE,
        "before": [(1, 0, 0, 11 * MINUTE), (2, 30 * MINUTE, 30 * MINUTE, 90 * MINUTE)],
        "staging": [(4, 20 * MINUTE, 20 * MINUTE, 21 * MINUTE)],
        "interval": (100 * MINUTE, 200 * MINUTE),
        "inside": (150 * MINUTE, 152 * MINUTE),
        "expected": None,
    },
}


def _slow_case(
    tmp_path: Path, name: str
) -> tuple[list[dict[str, Any]], dict[str, list[gh.Deployment]], gh.Deployment, list[str]]:
    case = SLOW_CASES[name]
    r, commits = cases2.clone_with(tmp_path, 5)
    zero = oh.at(0)
    ids = Ids()

    def made(
        commit: int, created: int, first: int, success: int, environment: str = "production"
    ) -> gh.Deployment:
        when = [zero + timedelta(seconds=t) for t in (created, first, success)]
        return deployed(
            ids,
            commits[commit],
            environment=environment,
            created=when[0],
            states=[("pending", when[1]), ("success", when[2])],
        )

    deployments = [made(c, m, f, s) for c, m, f, s in case["before"]]
    deployments += [
        made(c, m, f, s, environment="staging") for c, m, f, s in case.get("staging", [])
    ]
    inside = made(3, case["inside"][0], case["inside"][0], case["inside"][1])
    repos = o3.moved({cases2.SLUG: [*deployments, inside]})
    return [cases2.registered(r, cases2.PROD)], repos, inside, commits


@pytest.mark.parametrize("name", sorted(SLOW_CASES))
def test_slow_deployment_a_deployment_that_took_longer_than_lookback_to_succeed_is_never_before(
    name: str, local: list[str], tmp_path: Path
) -> None:
    case = SLOW_CASES[name]
    registry, repos, inside, commits = _slow_case(tmp_path, name)
    since, until = (oh.at(0, t) + o3.SHIFT for t in case["interval"])
    expected = None if case["expected"] is None else commits[case["expected"]]
    with gh.FakeGitHub(repos) as fake:
        loaded = o2.github(registry, fake, lookback_s=case["lookback_s"])
        production = [c for c in oh.polled(loaded, since, until) if c.environment == "production"]
    (change,) = production
    assert (change.before, change.after) == (expected, commits[3])
    assert (
        change.sightings[0].id == success_id(repos[cases2.SLUG][-1])
        and inside.id == repos[cases2.SLUG][-1].id
    )
    assert change.pinnable == (ref.BOTH if expected else frozenset({"after"}))
    assert local == []


# --- generated worlds -----------------------------------------------------------------------------------------

BUILT = settings(
    max_examples=25,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=list(HealthCheck),
)
PURE = settings(
    max_examples=200,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=list(HealthCheck),
)
FIRST_ID = (
    gh.Ids().deployment()
)  # GitHub's id of a world's first deployment, as `gh_build` numbers them


def _success(p: gen2.Planned) -> int:
    (took,) = [took for state, took in p.statuses if state == "success"]
    return p.created + took


def test_every_slow_world_holds_a_slow_deployment_that_succeeds_after_the_quick_one_before_the_interval() -> (
    None
):
    @PURE
    @given(world=slow3.slow_worlds())
    def holds(world: slow3.Slow) -> None:
        made = world.world.deployments
        q, s, x = made[world.q], made[world.s], made[world.x]
        assert {(p.repo, p.environment) for p in (q, s, x)} == {(world.repo, world.environment)}
        assert q.commit != s.commit and q.created < s.created
        assert _success(q) - q.created <= slow3.WITHIN < _success(s) - s.created
        assert _success(q) < _success(s) < world.since <= _success(x) < world.until
        for place, p in enumerate(made):
            tooks = [took for _, took in p.statuses]
            if place in world.slow:
                assert _success(p) < world.since and p.created + slow3.WITHIN < world.since, (
                    "slow: before the interval and made before its lookback"
                )
                assert _success(p) - p.created > slow3.WITHIN
            else:
                assert all(took <= slow3.WITHIN for took in tooks), (
                    "every other deployment within the lookback"
                )
            if (p.repo, p.environment) == (world.repo, world.environment) and place not in (
                world.q,
                world.s,
            ):
                assert all(p.created + took >= world.since for took in tooks), (
                    "nothing else in Q's environment before the interval"
                )
        assert slow3.LOOKBACK_S == slow3.WITHIN * 30

    holds()


@contextmanager
def _folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


def test_slow_deployment_over_generated_worlds_a_slow_deployment_is_never_before_and_the_rest_is_what_the_reference_gives(
    tmp_path: Path,
) -> None:
    """What the source reports over the interval is what the slow reference gives for the same
    world with every slow deployment left out."""
    oh.G().GitHubSource  # noqa: B018 - fail before a single history is built

    @BUILT
    @given(world=slow3.slow_worlds())
    def holds(world: slow3.Slow) -> None:
        with _folder(tmp_path) as root:
            built = gen2.gh_build(world.world, root)
            slow_ids = {FIRST_ID + place for place in world.slow}
            every = {d.id: d for ds in built.repos.values() for d in ds}
            for number in slow_ids:
                d = every[number]
                (success,) = [st.created_at for st in d.statuses if st.state == "success"]
                assert (success - d.created_at).total_seconds() > slow3.LOOKBACK_S, (
                    "the deployment is a slow one"
                )
            kept = [
                dataclasses.replace(
                    m, deployments=tuple(d for d in m.deployments if d.id not in slow_ids)
                )
                for m in built.model()
            ]
            expected = ref.ordered({**r, "at": r["at"] + o3.SHIFT} for r in ref2.github_rows(kept))
            built.repos = o3.moved(built.repos)
            since, until = here(world.since / 2), here(world.until / 2)
            with gh.FakeGitHub(built.repos) as fake:
                loaded = o2.github(built.registry, fake, lookback_s=slow3.LOOKBACK_S)
                got = oh.rows(oh.polled(loaded, since, until))
            assert got == ref.inside(expected, since, until)
            # The reference itself: the first change in Q's environment takes Q's commit as `before`.
            service, ours = next(
                (name, mapped[world.environment])
                for name, mapped in gen2.REPOS[world.repo][2]
                if world.environment in mapped
            )
            mine = [
                r
                for r in ref.inside(expected, since, until)
                if (r["service"], r["environment"]) == (service, ours)
            ]
            q, x = world.world.deployments[world.q], world.world.deployments[world.x]
            assert mine or x.commit == q.commit
            if mine:
                assert mine[0]["before"] == built.pools[world.repo][q.commit]
                with_a_change.append(True)

    with_a_change: list[bool] = []
    holds()
    assert with_a_change, "no generated world had a change in the quick deployment's environment"
