"""Generated deployments with some that take longer than `lookback_s` to succeed: a deployment
that took longer than `lookback_s` to succeed is never taken as `before`.

`LOOKBACK_S` is three minutes, six half-minutes. Each world, in half-minutes after the suite's
zero:

- in one GitHub environment a service lists, `Q`, made in the first five minutes, succeeds within
  `LOOKBACK_S`; then `S`, made after `Q`, succeeds more than `LOOKBACK_S` after it was made, and
  after `Q`; their commits differ. No other deployment to that environment succeeds before the
  interval;
- in the other environments, deployments that succeed within `LOOKBACK_S` (the
  generated statuses of `own2_strategies`) and some slow ones;
- the interval starts after every slow success and after `LOOKBACK_S` has passed since every slow
  deployment was made, so no slow success is inside it and every slow deployment is made before
  the interval less the lookback; `X`, to `Q` and `S`'s environment, succeeds inside it, and the
  generated deployments of `own2_strategies` are added after its start.

By that rule, the `before` of the first change in that environment is `Q`'s commit. A source that
takes the latest success before the interval, however long it took, gives `S`'s. So what the
source must report over the interval is what the slow reference (`own2_reference.github_rows`)
gives for the same world with every slow deployment left out.
"""

from __future__ import annotations

from dataclasses import dataclass

from hypothesis import strategies as st

from tests import own2_strategies as gen2
from tests.own2c_strategies import MAPPED

LOOKBACK_S = 180
WITHIN = 6  # half-minutes: the longest a deployment within LOOKBACK_S takes
SPAN = 30  # half-minutes from the interval's start to its end


@dataclass(frozen=True)
class Slow:
    world: gen2.GHWorld
    repo: int
    environment: str
    slow: frozenset[int]  # the places in `world.deployments` of the slow deployments
    q: int  # the place of Q, S and X in `world.deployments`
    s: int
    x: int
    since: int  # half-minutes
    until: int


def _planned(repo: int, environment: str, commit: int, made: int, took: int) -> gen2.Planned:
    return gen2.Planned(
        repo=repo,
        environment=environment,
        commit=commit,
        created=made,
        statuses=(("pending", 0), ("in_progress", min(1, took)), ("success", took)),
    )


ELSEWHERE = [(repo, environment) for repo in MAPPED for environment in gen2.GH_ENVIRONMENTS]


@st.composite
def slow_worlds(draw: st.DrawFn) -> Slow:
    repo = draw(st.integers(0, len(MAPPED) - 1))
    environment = draw(st.sampled_from(MAPPED[repo]))
    others = [(r, e) for r, e in ELSEWHERE if (r, e) != (repo, environment)]
    pool = range(gen2.POOL)
    q_commit = draw(st.sampled_from(pool))
    s_commit = draw(st.sampled_from([c for c in pool if c != q_commit]))
    q_made = draw(st.integers(0, 10))
    q = _planned(repo, environment, q_commit, q_made, draw(st.integers(0, WITHIN)))
    s = _planned(
        repo,
        environment,
        s_commit,
        draw(st.integers(q_made + 1, 20)),
        draw(st.integers(WITHIN + 1, 20)),
    )
    quick = [
        gen2.Planned(
            repo=r,
            environment=e,
            commit=draw(st.sampled_from(pool)),
            created=draw(st.integers(0, 20)),
            statuses=tuple(
                sorted(
                    draw(
                        st.lists(
                            st.tuples(st.sampled_from(gen2.STATE_POOL), st.integers(0, WITHIN)),
                            max_size=3,
                        )
                    ),
                    key=lambda t: t[1],
                )
            ),
        )
        for r, e in draw(st.lists(st.sampled_from(others), max_size=5))
    ]
    slow_others = [
        _planned(
            r,
            e,
            draw(st.sampled_from(pool)),
            draw(st.integers(0, 20)),
            draw(st.integers(WITHIN + 1, 20)),
        )
        for r, e in draw(st.lists(st.sampled_from(others), max_size=3))
    ]
    slow_success = [p.created + p.statuses[-1][1] for p in (s, *slow_others)]
    since = max(slow_success) + 1 + draw(st.integers(0, 3))
    x = _planned(
        repo,
        environment,
        draw(st.sampled_from(pool)),
        since + draw(st.integers(0, 2)),
        draw(st.integers(0, WITHIN)),
    )
    later = [
        gen2.Planned(
            repo=p.repo,
            environment=p.environment,
            commit=p.commit,
            created=p.created + since,
            statuses=p.statuses,
        )
        for p in draw(gen2.gh_worlds()).deployments
    ]
    made = [q, *quick, s, *slow_others, x, *later]
    at_s = 1 + len(quick)
    at_x = at_s + 1 + len(slow_others)
    return Slow(
        world=gen2.GHWorld(deployments=tuple(made)),
        repo=repo,
        environment=environment,
        slow=frozenset(range(at_s, at_x)),
        q=0,
        s=at_s,
        x=at_x,
        since=since,
        until=since + SPAN,
    )
