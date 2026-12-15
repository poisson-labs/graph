"""The slow reference of the branch and setup sources (`tests/own_reference.py`) held to every
hand-written case, and the fixtures held to what they say they make. Nothing here needs the
adapter: these tests are what says the oracle of the generated histories, and the repositories
the other tests are run against, are right.
"""

from __future__ import annotations

import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests import own_strategies as gen
from tests.own_git import Spec
from tests.own_helpers import at


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


@pytest.mark.parametrize("name", sorted(cases.CASES))
def test_the_reference_gives_what_each_hand_written_case_states(name: str, tmp_path: Path) -> None:
    case = cases.CASES[name](tmp_path)
    assert case.branch is not None or case.setup is not None
    if case.branch is not None:
        assert ref.branch(case.models()) == ref.ordered(case.branch)
    if case.setup is not None:
        key = None if case.key is None else case.key.encode()
        assert ref.setup(case.models(), key) == ref.ordered(case.setup)


def test_the_fixture_s_log_holds_the_times_it_was_given_and_never_a_commit_s_own_date(
    tmp_path: Path,
) -> None:
    case = cases.force(tmp_path)
    a, b = case.ids["a"], case.ids["b"]
    assert case.repos[0].entries() == [
        (None, a, cases.CREATED),
        (a, b, at(1)),
        (b, a, at(2)),
        (a, b, at(3)),
    ]
    dated = case.repos[0].git("show", "-s", "--format=%at %ct", a).split()
    assert {datetime.fromtimestamp(int(t), tz=og.OLD.tzinfo) for t in dated} == {og.OLD}
    assert og.OLD < cases.CREATED - oh.minutes(60 * 24 * 300)


def test_the_fixture_s_commits_hold_the_files_they_were_given_byte_for_byte(tmp_path: Path) -> None:
    r = og.Repo(tmp_path / "r")
    odd = {"crlf.txt": b"one\r\ntwo\r\n", ":odd/p.md": b"\x00\xff", "dir with space/f": b""}
    sha = r.commit(odd)
    listed = r.git("ls-tree", "-r", "-z", "--name-only", sha).split("\x00")
    assert sorted(p for p in listed if p) == sorted(odd)
    for path, content in odd.items():
        blob = r.git("rev-parse", f"{sha}:{path}")
        held = subprocess.run(
            [og.REAL_GIT, "cat-file", "blob", blob],
            cwd=r.path,
            env=og.environment(),
            capture_output=True,
            check=True,
        )
        assert held.stdout == content


def test_a_dropped_commit_can_no_longer_be_read_and_its_log_entry_stays(tmp_path: Path) -> None:
    case = cases.earlier_gone(tmp_path)
    r, c0 = case.repos[0], case.ids["c0"]
    assert not r.readable(c0) and r.readable(case.ids["c1"])
    assert r.entries()[0] == (None, c0, cases.CREATED)
    assert case.models()[0].gone == frozenset({c0})


def test_a_real_fetch_writes_the_log_entry_the_fixture_s_move_writes(tmp_path: Path) -> None:
    origin = og.Repo(tmp_path / "origin")
    c0, c1, x = origin.commits(
        [Spec({"f": "0\n"}), Spec({"f": "1\n"}, parent=0), Spec({"g": "x\n"})]
    )
    origin.branch(c0)
    for depth in (None, 1):
        clone = og.clone(origin, tmp_path / f"clone-{depth}", depth=depth)
        assert not clone.log_path().exists(), "a fresh clone keeps no log of its remote branch"
        origin.branch(c1)
        clone.fetch(at(1))
        origin.branch(x)
        clone.fetch(at(2))  # a force-push: x shares no history with c1
        assert clone.entries() == [(c0, c1, at(1)), (c1, x, at(2))]
        assert (clone.dot_git / "shallow").exists() is (depth == 1)
        origin.branch(c0)


def test_the_scripted_git_records_each_call_and_does_what_its_mode_says(tmp_path: Path) -> None:
    r = og.Repo(tmp_path / "r")
    for mode, code in (("pass", 0), ("noisy", 0), ("fail", 128), ("old", 0)):
        log = tmp_path / f"{mode}.log"
        bin_dir = og.scripted_git(tmp_path / f"bin-{mode}", log=log, mode=mode, marker="MARKED")
        env = {**og.environment(), "PATH": f"{bin_dir}:{og.environment()['PATH']}"}
        done = subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            cwd=r.path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == code
        assert ("MARKED" in done.stderr) is (mode in ("noisy", "fail"))
        assert og.calls(log) == [{"prompt": "0", "args": ["rev-parse", "--git-dir"]}]
        version = subprocess.run(
            ["git", "--version"], env=env, capture_output=True, text=True, check=False
        )
        assert version.returncode == 0
        assert (version.stdout.strip() == "git version 2.23.0") is (mode == "old")


def test_the_reference_s_ordinal_counts_entries_with_the_same_tips_and_time() -> None:
    a, b = "a" * 40, "b" * 40
    found = ref.movements(
        "n",
        og.WATCHED,
        [(None, a, at(0)), (a, b, at(1)), (b, a, at(1)), (a, b, at(1)), (b, b, at(2))],
    )
    assert [(m.old, m.new) for m in found] == [(a, b), (b, a), (a, b)]
    assert found[0].id == ref.movement_id("n", og.WATCHED, a, b, at(1), 0)
    assert found[2].id == ref.movement_id("n", og.WATCHED, a, b, at(1), 1)
    assert len({m.id for m in found}) == 3 and all(
        m.id.startswith("mv-") and len(m.id) == 19 for m in found
    )


def test_the_reference_gives_what_the_shallow_and_the_whole_clone_must_both_give(
    tmp_path: Path,
) -> None:
    full, shallow, ids = cases.shallow_pair(tmp_path)
    branch, setup = cases.shallow_rows(ids)
    for clone in (full, shallow):
        registered = oh.entry(
            clone, services=cases.SHALLOW_SERVICES, declared=cases.SHALLOW_DECLARED
        )
        model = oh.model_of(clone, registered)
        assert ref.branch([model]) == ref.ordered(branch)
        assert ref.setup([model]) == ref.ordered(setup)
    assert not shallow.readable(ids["c0"]) and full.readable(ids["c0"])
    shallow.drop(ids["c1"])
    assert (
        not shallow.readable(ids["c1"])
        and shallow.readable(ids["c2"])
        and shallow.readable(ids["x"])
    )


def test_a_log_emptied_of_its_entries_is_still_there_and_holds_none(tmp_path: Path) -> None:
    case = cases.plain(tmp_path)
    case.repos[0].git("reflog", "expire", "--expire=all", og.WATCHED)
    assert case.repos[0].log_path().exists() and case.repos[0].entries() == []
    again = cases.plain(tmp_path / "again")
    again.repos[0].empty()
    assert again.repos[0].log_path().exists() and again.repos[0].entries() == []


def test_git_s_own_expiry_leaves_the_oldest_entry_its_earlier_tip_and_its_rewrite_option_does_not(
    tmp_path: Path,
) -> None:
    # How far back a poll may reach turns on this: as `git gc` expires a log, the oldest entry that
    # stays keeps the earlier tip it was written with, so it does not read as the creation of the ref.
    case = cases.monorepo(tmp_path / "expired")
    r, ids = case.repos[0], case.ids
    assert r.entries()[0] == (None, ids["c0"], cases.CREATED)
    r.expire(at(3))
    assert r.entries()[0] == (ids["c2"], ids["c3"], at(3)) and len(r.entries()) == 4
    # With `--rewrite`, which nothing runs unless a person asks for it, the oldest entry that stays
    # is rewritten with no earlier tip: it reads exactly as a creation, and is read as one.
    other = cases.monorepo(tmp_path / "rewritten").repos[0]
    stamp = str(int(at(3).timestamp()))
    other.git(
        "reflog",
        "expire",
        "--rewrite",
        f"--expire={stamp}",
        f"--expire-unreachable={stamp}",
        og.WATCHED,
    )
    assert other.entries()[0] == (None, ids["c3"], at(3)) and len(other.entries()) == 4


def test_one_entry_taken_out_of_a_log_leaves_the_others_as_they_were(tmp_path: Path) -> None:
    case = cases.plain(tmp_path)
    r, ids = case.repos[0], case.ids
    r.forget(at(1))
    assert r.entries() == [(None, ids["c0"], cases.CREATED), (ids["c1"], ids["c2"], at(2))]


def test_the_marked_history_holds_a_marker_in_each_place_it_says(tmp_path: Path) -> None:
    case = cases.marked(tmp_path)
    r, m = case.repos[0], cases.MARKERS
    shown = r.git("show", "-s", "--format=%an|%ae|%s", case.ids["c3"])
    assert m["author"] in shown and m["email"] in shown and m["message"] in shown
    assert m["url"] in r.git("remote", "get-url", "origin") and m["clone"] in str(r.path)
    assert m["dir"] in r.git("ls-tree", "-r", "--name-only", case.ids["c3"])
    for marker in (m["prompt"], m["schema"], m["config"], m["index"]):
        assert any(marker.encode() in content for content in r.trees[case.ids["c3"]].values())
    model = case.models()[0]
    assert len(ref.branch([model])) == 3 and len(ref.setup([model])) == 12
    text = repr(ref.branch([model])) + repr(ref.setup([model]))
    assert not any(marker in text for marker in case.notes["markers"])


def test_the_fixture_finds_four_characters_that_begin_two_commits(tmp_path: Path) -> None:
    r = og.Repo(tmp_path / "r")
    prefix = r.ambiguous_prefix()
    assert len(prefix) == 4 and sum(1 for sha in r.trees if sha.startswith(prefix)) >= 2


def test_the_reference_takes_the_odd_names_as_names(tmp_path: Path) -> None:
    r, registry, ids = cases.odd(tmp_path)
    model = oh.model_of(r, registry[0])
    assert sorted((row["service"], row["at"]) for row in ref.branch([model])) == [
        ("colon", at(1)),
        ("dash", at(3)),
        ("star", at(3)),
    ]
    assert sorted((row["service"], row["at"]) for row in ref.setup([model])) == [
        ("at-index", at(3)),
        ("colon-prompt", at(1)),
        ("dash-prompt", at(3)),
        ("star-config", at(3)),
    ]
    assert r.git("rev-parse", "origin/--upload-pack=x") == ids[3]


# --- the generated histories, built for real and read by the reference ---------------------------------


def _examples(n: int) -> settings:
    return settings(
        max_examples=n,
        deadline=None,
        derandomize=True,
        database=None,
        suppress_health_check=list(HealthCheck),
    )


def test_every_generated_history_builds_and_the_reference_s_answer_holds_its_own_claims(
    tmp_path: Path,
) -> None:
    @_examples(40)
    @given(world=gen.worlds(), lost=st.one_of(st.none(), st.integers(0, 4)))
    def holds(world: gen.World, lost: int | None) -> None:
        with tempfile.TemporaryDirectory(dir=tmp_path) as made:
            built = gen.build(world, Path(made))
            mono = built.repos[gen.MONO]
            assert [e[1] for e in mono.entries()][0] == built.ids[gen.MONO][world.mono.start]
            assert len(mono.entries()) == 1 + len(gen.movements(world.mono)), (
                "a move to the tip it is at writes no entry"
            )
            if lost is not None:
                mono.drop(built.ids[gen.MONO][lost % len(built.ids[gen.MONO])])
            rows = ref.branch(built.models())
            # CS2.17, CS2.22, CS2.41 and CS2.20, read from the reference's own answer.
            order = {
                m.id: n
                for model in built.models()
                for n, m in enumerate(
                    ref.movements(model.name, og.WATCHED, model.entries[og.WATCHED])
                )
            }
            chains: dict[str, list[ref.Row]] = {}
            for r in sorted(rows, key=lambda r: order[r["id"]]):
                chains.setdefault(r["service"], []).append(r)
            for chain in chains.values():
                assert all(
                    later["before"] == earlier["after"] for earlier, later in zip(chain, chain[1:])
                )
                assert all(r["before"] is not None and r["before"] != r["after"] for r in chain)
            assert "billing" not in chains
            times: dict[tuple[str, str], datetime] = {}
            for r in rows:
                assert times.setdefault((ref.key_of(r), r["id"]), r["at"]) == r["at"]
            pointed_at = {built.ids[gen.MONO][t] for t in gen.tips(world.mono)} | {
                built.ids[gen.SOLO][t] for t in gen.tips(world.solo)
            }
            assert {r["after"] for r in rows} <= pointed_at
            # The report lines are the core's own records, and name their commits in full or by a prefix that is one commit's.
            full, short = built.lines(), built.lines(short=True)
            assert len(full) == len(short) == len(world.deploys)
            for a, b in zip(full, short):
                long_id, short_id = oh.pu.from_json(a).after, oh.pu.from_json(b).after
                assert long_id.startswith(short_id) and (len(short_id) == 14 or short_id == long_id)
                if short_id != long_id:
                    repo = built.repos[
                        gen.SOLO if oh.pu.from_json(a).service == "notifier" else gen.MONO
                    ]
                    assert repo.git(
                        "rev-parse", "--verify", f"{short_id}^{{commit}}", ok=False
                    ) in (long_id, "")
            # Whatever was lost, the reference has an answer for the setup source.
            declared = ref.setup(built.models())
            unreadable = built.models()[0].gone
            lost_movements = {
                m.id
                for m in ref.movements(gen.MONO, og.WATCHED, mono.entries())
                if m.new in unreadable
            }
            assert not any(r["id"] in lost_movements for r in declared), (
                "nothing at a movement whose later tip cannot be read"
            )

    holds()


def test_a_generated_history_made_by_real_clones_and_fetches_is_the_one_made_by_moving_the_ref(
    tmp_path: Path,
) -> None:
    @_examples(6)
    @given(world=gen.worlds())
    def holds(world: gen.World) -> None:
        with tempfile.TemporaryDirectory(dir=tmp_path) as made:
            moved = gen.build(world, Path(made) / "moved")
            whole = gen.build_cloned(world, Path(made) / "whole", depth=None)
            shallow = gen.build_cloned(world, Path(made) / "shallow", depth=1)
            for name in (gen.MONO, gen.SOLO):
                by_moves = moved.repos[name].entries()[
                    1:
                ]  # less the creation, which a clone does not log
                for cloned in (whole, shallow):
                    log = cloned.repos[name].log_path()
                    assert (cloned.repos[name].entries() if log.exists() else []) == by_moves
            if all(
                built.repos[name].log_path().exists()
                for built in (whole, shallow)
                for name in (gen.MONO, gen.SOLO)
            ):
                assert (
                    ref.branch(whole.models())
                    == ref.branch(shallow.models())
                    == ref.branch(moved.models())
                )
                assert (
                    ref.setup(whole.models())
                    == ref.setup(shallow.models())
                    == ref.setup(moved.models())
                )

    holds()
