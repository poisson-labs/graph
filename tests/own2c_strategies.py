"""Generated deployments that always hold the case planted mistake 20 of the second pass needs
(`github-before-by-creation`: `before` taken in the order the deployments were made, not the order
they succeeded): an older deployment that succeeds after a newer one (ruling 2 of 2026-11-18, in
the CS2 spec's "Rulings, 2026-11-18 (CS2 second pass build, four)").

Each world is one of the second pass's generated worlds (`own2_strategies.gh_worlds`, its
deployments made in the first eight minutes and succeeded by the eleventh), then four more
deployments to one GitHub environment that a service lists, after all of those:

- `P`, made at 11.5 minutes, succeeds at once or half a minute later, with a commit that is not B's;
- `A`, made at 12.5 minutes, with a commit that is not B's;
- `B`, made half a minute or a minute after A, succeeds before A does;
- `X`, made at least three and a half minutes after B, with a commit that is not A's, succeeds by
  19.5 minutes.

In that environment the successes run P, B, A, X. Taken in the order the deployments were made
they run P, A, B, X, which gives A, B and X each another `before`, or drops one. Every deployment
succeeds within `LOOKBACK_S` of being made, so ruling 3 of 2026-11-18 (`before` looked for only
among such deployments) leaves the reference's answer whole. A poll from X's making (`after_since`)
finds X's `before` among deployments made more than `LOOKBACK_S` before the interval.

Written by CS2's follow-up test session of 2026-11-18; Session B changes none.
"""

from __future__ import annotations

from dataclasses import dataclass

from hypothesis import strategies as st

from tests import own2_strategies as gen2

#: Three minutes: the longest any generated deployment takes to succeed (a status at most six
#: half-minutes after its deployment, in `own2_strategies` and here).
LOOKBACK_S = 180
#: The GitHub environments a service of each generated repo lists (`own2_strategies.REPOS`).
MAPPED = {0: ("production", "staging", "prod-eu"), 1: ("production",)}
#: The last half-minute anything generated here may succeed at: inside the second pass's whole
#: poll, which ends at minute 20.
LAST = 39


@dataclass(frozen=True)
class Crossed:
    world: gen2.GHWorld
    repo: int
    environment: str
    commits: tuple[int, int, int, int]  # P's, A's, B's and X's, from the repo's pool
    after_since: int  # half-minutes: when X was made


def _planned(repo: int, environment: str, commit: int, created: int, took: int) -> gen2.Planned:
    return gen2.Planned(repo=repo, environment=environment, commit=commit, created=created,
                        statuses=(("pending", 0), ("success", took)))


@st.composite
def crossed_worlds(draw: st.DrawFn) -> Crossed:
    base = draw(gen2.gh_worlds())
    repo = draw(st.integers(0, len(MAPPED) - 1))
    environment = draw(st.sampled_from(MAPPED[repo]))
    pool = range(gen2.POOL)
    b = draw(st.sampled_from(pool))
    a = draw(st.sampled_from([c for c in pool if c != b]))
    p = draw(st.sampled_from([c for c in pool if c != b]))
    x = draw(st.sampled_from([c for c in pool if c != a]))
    p_took = draw(st.integers(0, 1))
    a_made = 25
    b_later = draw(st.integers(1, 2))  # B is made after A
    a_took = draw(st.integers(b_later + 1, 6))  # A succeeds after B is made
    b_took = draw(st.integers(0, a_took - b_later - 1))  # and after B succeeds
    b_made = a_made + b_later
    x_made = b_made + 7 + draw(st.integers(0, 1))  # A and B made more than LOOKBACK_S before X
    x_took = draw(st.integers(0, min(6, LAST - x_made)))
    four = (
        _planned(repo, environment, p, 23, p_took),
        _planned(repo, environment, a, a_made, a_took),
        _planned(repo, environment, b, b_made, b_took),
        _planned(repo, environment, x, x_made, x_took),
    )
    return Crossed(world=gen2.GHWorld(deployments=(*base.deployments, *four)), repo=repo, environment=environment,
                   commits=(p, a, b, x), after_since=x_made)


def chain(world: gen2.GHWorld, *, by: str) -> set[tuple[int, str, int | None, int, int]]:
    """What the world's successes give, as (repo, GitHub environment, earlier commit, later commit,
    half-minute), the environments no service lists left out: taken in the order they succeeded
    (`by="success"`, as the spec says), or in the order their deployments were made
    (`by="made"`, planted mistake 20). GitHub numbers deployments in the order they were made and
    statuses in the order of their time, the order generated where two share a time."""
    events = [
        (p.repo, p.environment, p.created + took, p.created, number, nth, p.commit)
        for number, p in enumerate(world.deployments)
        for nth, (state, took) in enumerate(p.statuses) if state == "success" and p.environment in MAPPED[p.repo]
    ]
    if by == "success":
        events.sort(key=lambda e: (e[2], e[4], e[5]))
    else:
        events.sort(key=lambda e: (e[3], e[4], e[2], e[5]))
    found: set[tuple[int, str, int | None, int, int]] = set()
    previous: dict[tuple[int, str], int] = {}
    for repo, environment, when, _, _, _, commit in events:
        before = previous.get((repo, environment))
        if before == commit:
            continue
        found.add((repo, environment, before, commit, when))
        previous[(repo, environment)] = commit
    return found
