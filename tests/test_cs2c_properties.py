"""The GitHub source held to the slow reference over generated deployments that always hold an
older deployment succeeding after a newer one (ruling 2 of 2026-11-18, in the CS2 spec's
"Rulings, 2026-11-18 (CS2 second pass build, four)"): the reference property catches planted
mistake 20 of the second pass (`github-before-by-creation`) on its own, by generating the case
that exposes it.

The second pass's own property (`test_cs2_github_over_generated_deployments_gives_what_the_reference_gives`)
is left as it was frozen. This one is beside it: the same reference, the same clones and the same
fake GitHub, with the four deployments of `own2c_strategies.crossed_worlds` added to every world,
`lookback_s` of three minutes so that a poll reads older deployments to find a `before`, and three
polls of each world: the whole of it, from X's making, and an interval drawn anywhere in it.

Each example builds real clones, so it runs 25 examples, derandomised (ruling 14 of 2026-11-13).
The worlds are moved to the day before the suite runs (`own2c_github.moved`), so the property
holds whatever date it runs on once ruling L5 is built.

Written by CS2's follow-up test session of 2026-11-18; Session B changes none.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2_reference as ref2
from tests import own2_strategies as gen2
from tests import own2c_github as o3
from tests import own2c_strategies as gen3
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own2c_github import here


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


BUILT = settings(max_examples=25, deadline=None, derandomize=True, database=None, suppress_health_check=list(HealthCheck))


@contextmanager
def folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


@contextmanager
def github_of(crossed: gen3.Crossed, root: Path) -> Iterator[tuple[gen2.GHBuilt, Any]]:
    built = gen2.gh_build(crossed.world, root)
    built.repos = o3.moved(built.repos)
    with gh.FakeGitHub(built.repos) as fake:
        yield built, o2.github(built.registry, fake, lookback_s=gen3.LOOKBACK_S)


def test_cs2_github_over_generated_deployments_that_succeed_out_of_the_order_they_were_made_gives_what_the_reference_gives(
    tmp_path: Path,
) -> None:
    oh.G().GitHubSource  # noqa: B018 - fail before a single history is built

    @BUILT
    @given(crossed=gen3.crossed_worlds(), drawn=st.lists(st.integers(-2, 40), min_size=2, max_size=2, unique=True))
    def holds(crossed: gen3.Crossed, drawn: list[int]) -> None:
        start, end = sorted(drawn)
        polls = [(here(-1), here(20)), (here(crossed.after_since / 2), here(20)), (here(start / 2), here(end / 2))]
        with folder(tmp_path) as root, github_of(crossed, root) as (built, loaded):
            expected = ref2.github_rows(built.model())
            pool = built.pools[crossed.repo]
            _, a, _, x = crossed.commits
            assert any((r["before"], r["after"]) == (pool[a], pool[x]) for r in expected), "the reference: A, then X"
            for since, until in polls:
                assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(expected, since, until), (since, until)

    holds()
