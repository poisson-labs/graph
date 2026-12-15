"""Generated histories (hypothesis) for the branch, setup and pipeline sources: CS2.17, CS2.29,
CS2.41 and CS2.42, and the three sources held to the slow reference over every generated history
(CS2.12 to CS2.16, CS2.18 to CS2.22, CS2.25).

Every example builds real repositories in its own temporary folder (`tests/own_strategies.py`), so
these properties run fewer examples than the suite's profile: 25 where the history is made by
moving a ref, 8 where it is made by real clones and fetches. They are derandomised like the rest.

The generator names the cases its histories are meant to hold (`own_strategies.CASES`). Each of the
three properties that compare a source with the reference also compares, every run, the simplest
world that holds each case its source reads, so no case depends on which examples were drawn.
"""

from __future__ import annotations

import functools
import random
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, find, given, settings
from hypothesis import strategies as st

import poisson_graph as pu
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests import own_strategies as gen
from tests.own_git import Spec
from tests.own_helpers import SECRET, SECRET_ENV, at, body_of, decl, entry, spool_of


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(SECRET_ENV, SECRET)


def examples(n: int) -> settings:
    return settings(
        max_examples=n,
        deadline=None,
        derandomize=True,
        database=None,
        suppress_health_check=list(HealthCheck),
    )


MOVED, CLONED = examples(25), examples(8)


def needs_the_adapter() -> None:
    """Fail the test on a missing module before a single history is generated: hypothesis would
    otherwise shrink the failure by building repository after repository."""
    oh.G()
    oh.SU()


Window = tuple[datetime, datetime, datetime]


@contextmanager
def folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


def deploy_rows(built: gen.Built) -> list[ref.Row]:
    """What the pipeline source must give for the world's report lines: each side that the clone
    of the repo that registers the service can read, and none for a service no repo registers."""
    rows = []
    for n, d in enumerate(built.world.deploys):
        registered = d.service != "checkout"
        pool = built.ids[gen.SOLO if d.service == "notifier" else gen.MONO]
        after, before = pool[d.commit], None if d.before is None else pool[d.before]
        if after == before:
            before = None
        sides = {"after"} | ({"before"} if before is not None else set()) if registered else set()
        rows.append(
            ref.row(
                d.service,
                before,
                after,
                at(d.minute, d.second),
                f"run-{n}",
                pinnable=sides,
                source="pipeline",
                precision="exact",
            )
        )
    return ref.ordered(rows)


def sources(built: gen.Built, root: Path, *, short: bool = False) -> dict[str, Any]:
    spool = spool_of(root / "spool", deploys=built.lines(short=short))
    return {
        "branch": oh.branch(built.registry),
        "setup": oh.setup(built.registry),
        "pipeline": oh.pipeline(built.registry, spool=str(spool), secret_env=SECRET_ENV),
    }


# --- the generator ---------------------------------------------------------------------------------


#: The named cases that are about report lines, and the one that is about a declared file. The
#: others are about how a watched ref moved.
OF_REPORTS = frozenset(
    {
        "a deploy of a commit off the watched branch",
        "a deploy, a rollback and a redeploy of one version",
    }
)
OF_DECLARED = frozenset({"a declared version reached twice"})


#: The widest interval of the generators' grid, with its seam in the middle.
WHOLE: Window = (at(-0.5), at(4), at(8))


@functools.cache
def world_holding(case: str) -> gen.World:
    """The simplest generated world that holds the named case, the same one every run."""
    found: gen.World = find(
        gen.worlds(),
        gen.CASES[case],
        settings=settings(max_examples=5000, database=None, derandomize=True, deadline=None),
    )
    return found


@pytest.mark.parametrize("case", sorted(gen.CASES))
def test_the_generated_histories_hold_every_case(case: str) -> None:
    """The generator can make the case: `find` raises when none of up to 5000 worlds holds it.
    That is more worlds than a property runs, and which worlds a property draws changes whenever
    its text does, so each property that compares a source with the reference also compares the
    simplest world of each named case (`world_holding`)."""
    assert gen.CASES[case](world_holding(case))


# --- the three sources against the reference -------------------------------------------------------


def test_cs2_branch_over_generated_histories_gives_what_the_reference_gives(tmp_path: Path) -> None:
    needs_the_adapter()

    def compare(world: gen.World, window: Window, lost: int | None) -> None:
        since, _, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            if lost is not None:  # one commit of the monorepo's pool can no longer be read (CS2.15)
                built.repos[gen.MONO].drop(built.ids[gen.MONO][lost % len(built.ids[gen.MONO])])
            expected = ref.branch(built.models())
            loaded = oh.branch(built.registry)
            assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(expected, since, until)
            assert oh.rows(oh.polled(loaded)) == expected
            assert "billing" not in {c.service for c in oh.polled(loaded)}, (
                "a recorded service is never reported (CS2.22)"
            )

    @MOVED
    @given(world=gen.worlds(), window=gen.windows(), lost=st.one_of(st.none(), st.integers(0, 4)))
    def holds(world: gen.World, window: Window, lost: int | None) -> None:
        compare(world, window, lost)

    holds()
    for case in sorted(set(gen.CASES) - OF_REPORTS - OF_DECLARED):
        compare(world_holding(case), WHOLE, None)


def test_cs2_setup_over_generated_histories_gives_what_the_reference_gives(tmp_path: Path) -> None:
    needs_the_adapter()

    def compare(world: gen.World, window: Window, lost: int | None) -> None:
        since, _, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            if lost is not None:
                # One commit of the monorepo's pool can no longer be read: as a movement's earlier
                # tip, as its later tip, or as both.
                built.repos[gen.MONO].drop(built.ids[gen.MONO][lost % len(built.ids[gen.MONO])])
            expected = ref.setup(built.models())
            loaded = oh.setup(built.registry)
            assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(expected, since, until)
            assert oh.rows(oh.polled(loaded)) == expected

    @MOVED
    @given(world=gen.worlds(), window=gen.windows(), lost=st.one_of(st.none(), st.integers(0, 4)))
    def holds(world: gen.World, window: Window, lost: int | None) -> None:
        compare(world, window, lost)

    holds()
    for case in sorted(set(gen.CASES) - OF_REPORTS):
        compare(world_holding(case), WHOLE, None)


def test_cs2_pipeline_over_generated_histories_gives_each_report_line_s_change(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    def compare(world: gen.World, window: Window) -> None:
        since, _, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            expected = deploy_rows(built)
            loaded = sources(built, root)["pipeline"]
            assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(expected, since, until)
            body = body_of(*built.lines())
            if body:
                assert oh.rows(oh.received(loaded, body)) == expected

    @MOVED
    @given(world=gen.worlds(), window=gen.windows())
    def holds(world: gen.World, window: Window) -> None:
        compare(world, window)

    holds()
    for case in sorted(OF_REPORTS):
        compare(world_holding(case), WHOLE)


# --- CS2.17 ----------------------------------------------------------------------------------------


def test_cs2_17_a_service_s_changes_link_over_any_log(tmp_path: Path) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds())
    def holds(world: gen.World) -> None:
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            changes = oh.polled(oh.branch(built.registry))
            # The log's own order, by the event ids of its movements, read from the fixture's log.
            order: dict[str, int] = {}
            for model in built.models():
                for position, m in enumerate(
                    ref.movements(model.name, og.WATCHED, model.entries[og.WATCHED])
                ):
                    order[m.id] = position
            chains: dict[tuple[str, str], list[Any]] = {}
            for change in sorted(changes, key=lambda c: order[c.sightings[0].id]):
                chains.setdefault((change.service, change.environment), []).append(change)
            for chain in chains.values():
                for earlier, later in zip(chain, chain[1:]):
                    assert later.before == earlier.after
                assert all(c.before is not None and c.before != c.after for c in chain)

    holds()


# --- CS2.41, CS2.42 --------------------------------------------------------------------------------


def test_cs2_41_every_sighting_id_names_one_event_and_never_the_version(tmp_path: Path) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds())
    def holds(world: gen.World) -> None:
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            for name, loaded in sources(built, root).items():
                changes = oh.polled(loaded)
                times: dict[tuple[str, str], datetime] = {}
                for change in changes:
                    (sighting,) = change.sightings
                    assert sighting.id != change.after and sighting.id != change.before, name
                    assert (
                        times.setdefault((change.key, sighting.id), sighting.effective_at)
                        == sighting.effective_at
                    ), name
                report = oh.h.kit().check_source(loaded, window=(oh.SINCE, oh.UNTIL))
                assert "10" in report.passed and report.failed == (), name

    holds()


def test_cs2_42_a_poll_twice_gives_equal_changes_and_two_adjoining_polls_give_what_one_gives(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds(), window=gen.windows())
    def holds(world: gen.World, window: Window) -> None:
        since, seam, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            for name, loaded in sources(built, root).items():
                whole = oh.intake(loaded, since, until)
                assert whole.error is None and whole.refused == (), name
                assert oh.intake(loaded, since, until) == whole, name
                left, right = oh.polled(loaded, since, seam), oh.polled(loaded, seam, until)
                assert pu.join([*left, *right]) == pu.join(whole.changes), name
                assert sorted(pu.to_json(c) for c in (*left, *right)) == sorted(
                    pu.to_json(c) for c in whole.changes
                ), name
                # A fresh source over the same disk gives the same: nothing is kept between polls.
                again = sources(built, root)[name]
                assert oh.intake(again, since, until) == whole, name

    holds()


def test_cs2_42_report_lines_in_any_order_and_any_number_of_files_or_pushes_give_the_same_records(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds(), seed=st.integers(0, 2**16), cut=st.integers(1, 4))
    def holds(world: gen.World, seed: int, cut: int) -> None:
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            lines = built.lines()
            assume(lines)
            one_file = oh.pipeline(
                built.registry,
                spool=str(spool_of(root / "one", deploys=lines)),
                secret_env=SECRET_ENV,
            )
            expected = pu.join(oh.polled(one_file))
            shuffled = list(lines)
            random.Random(seed).shuffle(shuffled)
            parts = [shuffled[i::cut] for i in range(cut)]
            files = {f"part-{i}": part for i, part in enumerate(parts)}
            many_files = oh.pipeline(built.registry, spool=str(spool_of(root / "many", **files)))
            assert pu.join(oh.polled(many_files)) == expected
            pushed = [c for part in parts if part for c in oh.received(one_file, body_of(*part))]
            assert pu.join(pushed) == expected
            # ... and each line reported twice, by a push and by the spool, is still one record each.
            assert pu.join([*pushed, *oh.polled(many_files)]) == expected

    holds()


# --- CS2.18: a short id ----------------------------------------------------------------------------


def test_cs2_18_report_lines_that_name_their_commits_by_a_short_id_give_the_changes_full_ids_give(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds())
    def holds(world: gen.World) -> None:
        assume(world.deploys)
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            full = oh.polled(sources(built, root)["pipeline"])
            short = oh.polled(sources(built, root, short=True)["pipeline"])
            assert short == full
            for change in short:
                for version in (change.after, change.before):
                    assert version is None or (
                        len(version) == 40 and set(version) <= set("0123456789abcdef")
                    )

    holds()


# --- CS2.19: a shallow clone -----------------------------------------------------------------------


def test_cs2_19_a_shallow_clone_and_a_whole_clone_of_any_history_give_the_same_changes(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @CLONED
    @given(world=gen.worlds())
    def holds(world: gen.World) -> None:
        # A clone whose branch never moved keeps no log, which is an instrument error (CS2.13).
        assume(gen.movements(world.mono) and gen.movements(world.solo))
        with folder(tmp_path) as root:
            whole, shallow = (
                gen.build_cloned(world, root / "whole", depth=None),
                gen.build_cloned(world, root / "shallow", depth=1),
            )
            assert all(
                clone.log_path().exists()
                for built in (whole, shallow)
                for clone in built.repos.values()
            )
            assert (shallow.repos[gen.MONO].dot_git / "shallow").exists()
            # A clone's log begins at its first fetch that moved the branch, so a poll of the two
            # repos starts where the later of the two logs does; one
            # that reaches back before either is an instrument error.
            since = max(clone.entries()[0][2] for clone in shallow.repos.values())
            earliest = min(clone.entries()[0][2] for clone in shallow.repos.values())
            for load, reference in ((oh.branch, ref.branch), (oh.setup, ref.setup)):
                from_whole, from_shallow = (
                    oh.polled(load(whole.registry), since),
                    oh.polled(load(shallow.registry), since),
                )
                assert from_shallow == from_whole
                assert oh.rows(from_shallow) == ref.inside(
                    reference(shallow.models()), since, oh.UNTIL
                )
                for clones in (whole, shallow):
                    oh.assert_failed(oh.intake(load(clones.registry)))
                    oh.assert_failed(oh.intake(load(clones.registry), earliest - oh.minutes(1)))
                    if since > earliest:
                        oh.assert_failed(oh.intake(load(clones.registry), earliest))

    holds()


# --- a log that is not whole ----------------------------------


def test_cs2_log_start_over_generated_histories_a_poll_is_answered_exactly_when_every_log_reaches_back_to_it(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @MOVED
    @given(
        world=gen.worlds(),
        window=gen.windows(),
        expire_before=st.integers(1, 8),
        which=st.sampled_from([gen.MONO, gen.SOLO]),
    )
    def holds(world: gen.World, window: Window, expire_before: int, which: str) -> None:
        since, _, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            # git expires every entry of one repo's log older than a minute of the grid: the
            # creation always, some or all of the movements with it.
            built.repos[which].expire(at(expire_before))
            answered = all(ref.reaches(repo.entries(), since) for repo in built.repos.values())
            assert not ref.reaches(built.repos[which].entries(), oh.SINCE)
            for load, reference in ((oh.branch, ref.branch), (oh.setup, ref.setup)):
                loaded = load(built.registry)
                oh.assert_failed(oh.intake(loaded))
                if answered:
                    assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(
                        reference(built.models()), since, until
                    )
                else:
                    oh.assert_failed(oh.intake(loaded, since, until))

    holds()


def test_cs2_log_gap_over_generated_histories_a_log_with_entries_missing_from_its_middle_gives_what_the_reference_gives(
    tmp_path: Path,
) -> None:
    needs_the_adapter()

    @MOVED
    @given(
        world=gen.worlds(),
        window=gen.windows(),
        missing=st.lists(st.integers(0, 5), min_size=1, max_size=3),
    )
    def holds(world: gen.World, window: Window, missing: list[int]) -> None:
        since, _, until = window
        with folder(tmp_path) as root:
            built = gen.build(world, root)
            mono = built.repos[gen.MONO]
            assume(len(mono.entries()) >= 3)
            for n in missing:  # never the entry that created the ref: the log still reaches back
                if len(mono.entries()) > 2:
                    mono.forget_entry(1 + n % (len(mono.entries()) - 1))
            assert mono.entries()[0][0] is None
            for load, reference in ((oh.branch, ref.branch), (oh.setup, ref.setup)):
                expected = reference(built.models())
                changes = oh.polled(load(built.registry))
                assert oh.rows(changes) == expected
                assert oh.rows(oh.polled(load(built.registry), since, until)) == ref.inside(
                    expected, since, until
                )
                assert all(c.before != c.after for c in changes)

    holds()


# --- CS2.29 ----------------------------------------------------------------------------------------

NAMES = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyzABC0123456789-_. ", min_size=1, max_size=12
).filter(lambda s: s.strip() == s and s not in (".", "..") and not s.endswith("."))
CONTENTS = st.one_of(
    st.binary(max_size=64),
    st.sampled_from([b"", b"true", b"\r\n", b"a\r\nb\n", b"\xff\xfe\x00", b"x" * 5000]),
)


def test_cs2_29_the_version_is_the_documented_hash_byte_for_byte_over_generated_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    needs_the_adapter()

    @MOVED
    @given(
        files=st.dictionaries(NAMES, st.tuples(CONTENTS, CONTENTS), min_size=1, max_size=3),
        keyed=st.booleans(),
        key=st.text(alphabet="abcdefXYZ0189-_", min_size=1, max_size=20),
    )
    def holds(files: dict[str, tuple[bytes, bytes]], keyed: bool, key: str) -> None:
        paths = sorted(f"declared/{name}" for name in files)
        old = {f"declared/{name}": pair[0] for name, pair in files.items()}
        new = {f"declared/{name}": pair[1] for name, pair in files.items()}
        with folder(tmp_path) as root, monkeypatch.context() as patched:
            patched.setenv(oh.HASH_KEY_ENV, key)
            r = og.Repo(root / "support-agent")
            c0, c1 = r.commits(
                [Spec({**old, "app.py": "0\n"}), Spec({**new, "app.py": "1\n"}, parent=0)]
            )
            r.move(c0, at(-20))
            r.move(c1, at(1))
            registry = [entry(r, "support-agent", declared=[decl("node", "config", paths)])]
            changes = oh.polled(
                oh.setup(registry, **({"hash_key_env": oh.HASH_KEY_ENV} if keyed else {}))
            )
            secret = key.encode() if keyed else None
            before, after = (
                ref.hashed([(p, tree[p]) for p in paths], secret) for tree in (old, new)
            )
            if before == after:
                assert changes == ()
            else:
                assert [(c.before, c.after) for c in changes] == [(before, after)]

    holds()
