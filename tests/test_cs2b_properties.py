"""Generated histories (hypothesis) for the second pass: the GitHub source and the detector held to
the slow reference, and CS2.33, CS2.34, CS2.41 and CS2.42 over them.

Every GitHub example builds real clones and serves a fake GitHub on this machine, so those
properties run 25 examples, as the first pass's do where a history is made by moving a ref
(ruling 14 of 2026-11-13). The detector is a pure function and needs nothing built, so its
properties run 200. They are derandomised like the rest.

Moved on 2026-11-18 (ruling F3 of CS2's follow-up Session A): the GitHub source is shown the
generated deployments at dates counted from the day the suite runs, through `own2c_moved`, and
what it returns is moved back before it is compared. No expectation changed.

Written by the second pass's Session A; Session B changes none.
"""

from __future__ import annotations

import random
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import poisson_upstream as pu
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2_reference as ref2
from tests import own2_strategies as gen2
from tests import own2c_moved as mv
from tests import own_helpers as oh
from tests import own_reference as ref
from tests import own_strategies as gen
from tests.own_helpers import at


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


def examples(n: int) -> settings:
    return settings(max_examples=n, deadline=None, derandomize=True, database=None, suppress_health_check=list(HealthCheck))


BUILT, PURE = examples(25), examples(200)
Window = tuple[datetime, datetime, datetime]


@contextmanager
def folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


def needs_github() -> None:
    oh.G().GitHubSource  # noqa: B018 - fail before a single history is built


def needs_otel() -> None:
    o2.OT()


@contextmanager
def github_of(world: gen2.GHWorld, root: Path) -> Iterator[tuple[gen2.GHBuilt, Any]]:
    built = gen2.gh_build(world, root)
    with mv.Fake(built.repos) as fake:
        yield built, o2.github(built.registry, fake)


# --- the GitHub source --------------------------------------------------------------------------------------


def test_cs2_github_over_generated_deployments_gives_what_the_reference_gives(tmp_path: Path) -> None:
    needs_github()

    @BUILT
    @given(world=gen2.gh_worlds(), window=gen.windows())
    def holds(world: gen2.GHWorld, window: Window) -> None:
        since, _, until = window
        with folder(tmp_path) as root, github_of(world, root) as (built, loaded):
            expected = ref2.github_rows(built.model())
            assert oh.rows(mv.polled(loaded, since, until)) == ref.inside(expected, since, until)
            assert oh.rows(mv.polled(loaded, at(-1), at(20))) == expected

    holds()


def test_cs2_41_every_github_sighting_id_names_one_event_and_never_the_version(tmp_path: Path) -> None:
    needs_github()

    @BUILT
    @given(world=gen2.gh_worlds())
    def holds(world: gen2.GHWorld) -> None:
        with folder(tmp_path) as root, github_of(world, root) as (_, loaded):
            changes = mv.polled(loaded, at(-1), at(20))
            seen: dict[tuple[str, str], datetime] = {}
            for change in changes:
                for s in change.sightings:
                    assert seen.setdefault((change.key, s.id), s.effective_at) == s.effective_at
                    assert s.id not in (change.after, change.before)
            joined = pu.join(changes)
            assert sum(len(c.sightings) for c in joined.changes) == len(changes), "no two events were taken for one"

    holds()


def test_cs2_42_a_github_poll_twice_gives_equal_changes_and_two_adjoining_polls_give_what_one_gives(tmp_path: Path) -> None:
    needs_github()

    @BUILT
    @given(world=gen2.gh_worlds(), window=gen.windows())
    def holds(world: gen2.GHWorld, window: Window) -> None:
        since, seam, until = window
        with folder(tmp_path) as root, github_of(world, root) as (_, loaded):
            whole = mv.polled(loaded, since, until)
            assert mv.polled(loaded, since, until) == whole
            assert pu.join([*mv.polled(loaded, since, seam), *mv.polled(loaded, seam, until)]) == pu.join(whole)

    holds()


# --- the detector -------------------------------------------------------------------------------------------


def test_cs2_detect_over_generated_observations_gives_what_the_reference_gives() -> None:
    needs_otel()

    @PURE
    @given(world=gen2.trace_worlds())
    def holds(world: tuple[list[ref2.Obs], dict[str, Any]]) -> None:
        obs, settings_ = world
        assert o2.found(o2.detect(obs, **settings_)) == o2.expected(obs, **settings_)

    holds()


def test_cs2_34_the_same_observations_in_any_order_of_arrival_give_the_same_result_ties_included() -> None:
    needs_otel()

    @PURE
    @given(world=gen2.trace_worlds(ties=True), seed=st.integers(0, 2**16))
    def holds(world: tuple[list[ref2.Obs], dict[str, Any]], seed: int) -> None:
        obs, settings_ = world
        shuffled = list(obs)
        random.Random(seed).shuffle(shuffled)
        assert o2.detect(shuffled, **settings_) == o2.detect(obs, **settings_)
        assert o2.detect(list(reversed(obs)), **settings_) == o2.detect(obs, **settings_)

    holds()


def test_cs2_33_observations_with_no_service_name_change_no_node_s_result() -> None:
    needs_otel()

    @PURE
    @given(world=gen2.trace_worlds(ties=True))
    def holds(world: tuple[list[ref2.Obs], dict[str, Any]]) -> None:
        obs, settings_ = world
        named = [o for o in obs if not ref2.nameless(o.service_name)]
        with_them, without = o2.detect(obs, **settings_), o2.detect(named, **settings_)
        assert with_them.changes == without.changes
        assert with_them.unnamed == len(obs) - len(named) and without.unnamed == 0

    holds()


def test_cs2_41_every_detected_sighting_id_names_one_event_and_never_the_version() -> None:
    needs_otel()

    @PURE
    @given(world=gen2.trace_worlds(ties=True))
    def holds(world: tuple[list[ref2.Obs], dict[str, Any]]) -> None:
        obs, settings_ = world
        changes = o2.detect(obs, **settings_).changes
        seen: dict[tuple[str, str], datetime] = {}
        for change in changes:
            s = change.sightings[0]
            assert o2.ID.match(s.id) and s.id not in (change.after, change.before)
            assert seen.setdefault((change.key, s.id), s.effective_at) == s.effective_at
        assert len({c.sightings[0].id for c in changes}) == len(changes), "each event has an id of its own"

    holds()


def test_cs2_42_the_detector_polled_twice_gives_equal_changes_and_two_adjoining_polls_give_what_one_gives() -> None:
    needs_otel()

    @PURE
    @given(world=gen2.trace_worlds(ties=True), window=gen.windows())
    def holds(world: tuple[list[ref2.Obs], dict[str, Any]], window: Window) -> None:
        obs, settings_ = world
        since, seam, until = window
        loaded = o2.detected_source(obs, **settings_)
        whole = oh.polled(loaded, since, until)
        assert oh.polled(loaded, since, until) == whole
        assert pu.join([*oh.polled(loaded, since, seam), *oh.polled(loaded, seam, until)]) == pu.join(whole)

    holds()
