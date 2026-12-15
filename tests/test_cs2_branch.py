"""The branch source (`poisson_graph.git:BranchSource`): movements of a watched
ref read from the clone's own log, and what each gives for each service.

CS2.5 (its half), CS2.12 to CS2.17, CS2.19 to CS2.23, and the pin and the refusals.
Every repository is real and is built in the test's own temporary folder (`tests/own_git.py`);
what each case must give is written out by hand in `tests/own_cases.py`.
"""

from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_git import Spec
from tests.own_helpers import at, entry, mid, svc
from tests.own_reference import row


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def reported(case: cases.Case) -> list[ref.Row]:
    """What the branch source gives for a case, over the interval that holds all of it."""
    return oh.rows(oh.polled(oh.branch(case.registry)))


def holds(case: cases.Case) -> list[ref.Row]:
    assert case.branch is not None
    got = reported(case)
    assert got == ref.ordered(case.branch)
    return got


# --- CS2.12, CS2.5: the time -------------------------------------------------------------------------


def test_cs2_12_a_movement_s_time_is_the_log_s_and_the_creation_of_the_ref_reports_nothing(
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path)
    got = holds(case)
    # The ref was created inside the interval polled, at a commit with files in it.
    assert oh.SINCE <= cases.CREATED < oh.UNTIL
    assert [r["at"] for r in got] == [at(1), at(2)]
    assert all(r["after"] != case.ids["c0"] for r in got)


def test_cs2_12_an_entry_whose_two_tips_are_equal_reports_nothing(tmp_path: Path) -> None:
    holds(cases.equal_tips(tmp_path))


def test_cs2_12_a_ref_that_was_created_and_never_moved_gives_an_empty_poll_that_vouches(
    tmp_path: Path,
) -> None:
    r = og.Repo(tmp_path / "pricing-service")
    r.move(r.commit({"app.py": "v0\n"}), cases.CREATED)
    got = oh.intake(oh.branch([entry(r)]))
    assert got.error is None and got.changes == () and got.covered == (oh.SINCE, oh.UNTIL)


@pytest.mark.parametrize(
    "dated", [og.OLD, at(60 * 24 * 30)], ids=["a-year-before", "a-month-after"]
)
def test_cs2_05_the_time_is_the_movement_s_and_never_a_commit_s_own_date(
    dated: datetime, tmp_path: Path
) -> None:
    r = og.Repo(tmp_path / "pricing-service")
    c0, c1 = r.commits(
        [Spec({"app.py": "v0\n"}, when=dated), Spec({"app.py": "v1\n"}, parent=0, when=dated)]
    )
    r.move(c0, cases.CREATED)
    r.move(c1, at(7, 13))
    # A poll over a day either side of the commits' own date sees nothing.
    assert (
        oh.polled(oh.branch([entry(r)]), dated - timedelta(days=1), dated + timedelta(days=1)) == ()
    )
    (change,) = oh.polled(oh.branch([entry(r)]))
    assert change.effective_at == at(7, 13) == datetime(2026, 11, 12, 14, 7, 13, tzinfo=UTC)
    assert change.effective_at.utcoffset() == timedelta(0) and change.effective_at.microsecond == 0


@pytest.mark.parametrize(
    "name", [n for n, make in sorted(cases.CASES.items()) if "declared" not in n]
)
def test_cs2_05_the_branch_source_reports_approximate_and_only_approximate(
    name: str, tmp_path: Path
) -> None:
    changes = oh.polled(oh.branch(cases.CASES[name](tmp_path).registry))
    assert changes, "the case reports something"
    for change in changes:
        assert change.precision == "approximate" and [s.precision for s in change.sightings] == [
            "approximate"
        ]
        assert change.sources == ("git",) and change.kind == "code_deploy"
        assert (change.scope.fraction, change.scope.random) == (1.0, None)


def test_cs2_12_only_movements_inside_the_interval_are_reported_and_those_outside_still_count(
    tmp_path: Path,
) -> None:
    case = cases.monorepo(tmp_path)
    assert case.branch is not None
    loaded = oh.branch(case.registry)
    # [since, until): a movement at exactly `since` is in, one at exactly `until` is not.
    got = oh.rows(oh.polled(loaded, at(5), at(6)))
    assert got == ref.inside(case.branch, at(5), at(6))
    assert sorted((r["service"], r["before"]) for r in got) == [
        ("pricing", case.ids["c1"]),
        ("web", case.ids["c4"]),
    ]
    assert oh.polled(loaded, at(100), at(200)) == ()


# --- CS2.13: no log, no ref ------------------------------------------------------------------------


def test_cs2_13_a_watched_ref_that_does_not_exist_is_an_instrument_error(tmp_path: Path) -> None:
    case = cases.plain(tmp_path)
    registry = [entry(case.repos[0], watch=[("refs/remotes/origin/release", "production")])]
    oh.assert_failed(oh.intake(oh.branch(registry)))


def test_cs2_13_a_watched_ref_with_no_log_is_an_instrument_error_never_nothing_moved(
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path)
    case.repos[0].log_path().unlink()
    assert case.repos[0].git("rev-parse", og.WATCHED) == case.ids["c2"], (
        "the ref itself is still there"
    )
    got = oh.intake(oh.branch(case.registry))
    oh.assert_failed(got)


def test_cs2_13_a_fresh_clone_keeps_no_log_and_is_an_instrument_error(tmp_path: Path) -> None:
    origin = og.Repo(tmp_path / "origin")
    origin.branch(origin.commit({"app.py": "v0\n"}))
    fresh = og.clone(origin, tmp_path / "fresh")
    assert fresh.git("rev-parse", og.WATCHED), "the clone has the ref"
    oh.assert_failed(oh.intake(oh.branch([entry(fresh)])))


# --- CS2.14: force-pushes and rewritten history ----------------------------------------------------


def test_cs2_14_a_branch_moved_forced_back_and_pushed_again_gives_three_events(
    tmp_path: Path,
) -> None:
    case = cases.force(tmp_path)
    got = holds(case)
    a, b = case.ids["a"], case.ids["b"]
    assert len({r["id"] for r in got}) == 3
    joined = pu.join(oh.polled(oh.branch(case.registry)))
    assert joined.conflicts == ()
    by_after = {c.after: c for c in joined.changes}
    assert sorted(by_after) == sorted([a, b])
    assert [s.effective_at for s in by_after[b].sightings] == [at(1), at(3)]
    assert len({s.id for s in by_after[b].sightings}) == 2
    assert [s.effective_at for s in by_after[a].sightings] == [at(2)]


def test_cs2_14_a_movement_between_commits_with_no_shared_history_is_compared_tip_to_tip(
    tmp_path: Path,
) -> None:
    r = og.Repo(tmp_path / "mono")
    c0, x = r.commits([Spec(cases.code()), Spec(cases.code(search=1), message="a new root")])
    assert r.git("merge-base", c0, x, ok=False) == "", "the two commits share no history"
    r.move(c0, cases.CREATED)
    r.move(x, at(1), message="fetch origin: forced-update")
    services = [svc("pricing", ["services/pricing"]), svc("search", ["services/search"])]
    got = oh.rows(oh.polled(oh.branch([entry(r, "mono", services=services)])))
    assert got == [row("search", c0, x, at(1), mid("mono", c0, x, at(1)))]


def test_cs2_14_a_force_push_brought_by_a_real_fetch_is_reported_like_any_other(
    tmp_path: Path,
) -> None:
    origin = og.Repo(tmp_path / "origin")
    c0, c1, x = origin.commits(
        [Spec({"app.py": "0\n"}), Spec({"app.py": "1\n"}, parent=0), Spec({"app.py": "x\n"})]
    )
    origin.branch(c0)
    clone = og.clone(origin, tmp_path / "pricing-service")
    origin.branch(c1)
    clone.fetch(at(1))
    origin.branch(x)
    clone.fetch(at(2))
    origin.branch(c1)
    clone.fetch(at(3))
    n = "pricing-service"
    assert oh.rows(oh.polled(oh.branch([entry(clone, n)]), oh.FETCHED_SINCE)) == [
        row("pricing", c0, c1, at(1), mid(n, c0, c1, at(1))),
        row("pricing", c1, x, at(2), mid(n, c1, x, at(2))),
        row("pricing", x, c1, at(3), mid(n, x, c1, at(3))),
    ]


# --- CS2.15: a tip that cannot be read -------------------------------------------------------------


def test_cs2_15_a_movement_whose_earlier_tip_is_gone_is_reported_for_every_service_with_paths(
    tmp_path: Path,
) -> None:
    case = cases.earlier_gone(tmp_path)
    got = holds(case)
    first = [r for r in got if r["at"] == at(1)]
    assert sorted(r["service"] for r in first) == ["pricing", "search", "web"]
    assert all(
        r["pinnable"] == frozenset({"after"}) and r["before"] == case.ids["c0"] for r in first
    )


def test_cs2_15_later_movements_are_reported_as_if_that_one_touched_every_such_service(
    tmp_path: Path,
) -> None:
    case = cases.earlier_gone(tmp_path)
    got = holds(case)
    (search_later,) = [r for r in got if r["service"] == "search" and r["at"] == at(3)]
    assert search_later["before"] == case.ids["c1"]
    assert search_later["pinnable"] == oh.BOTH


def test_cs2_15_the_poll_succeeds_for_every_interval_before_at_and_after_the_lost_tip(
    tmp_path: Path,
) -> None:
    case = cases.earlier_gone(tmp_path)
    assert case.branch is not None
    loaded = oh.branch(case.registry)
    for since, until in ((at(-30), at(1)), (at(1), at(2)), (at(2), at(600)), (at(0), at(4))):
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.branch, since, until)


def test_cs2_15_a_tip_gone_from_the_middle_of_the_log_marks_both_movements_it_ends(
    tmp_path: Path,
) -> None:
    holds(cases.middle_gone(tmp_path))


# --- CS2.16, CS2.17: a monorepo --------------------------------------------------------------------


def test_cs2_16_a_movement_gives_one_change_for_each_service_whose_paths_differ_and_no_other(
    tmp_path: Path,
) -> None:
    case = cases.monorepo(tmp_path)
    got = holds(case)
    per_minute = {m: sorted(r["service"] for r in got if r["at"] == at(m)) for m in range(1, 7)}
    assert per_minute == {
        1: ["pricing", "web"],
        2: ["web"],
        3: ["common", "libs", "web"],
        4: ["pricing-next", "search", "web"],
        5: ["pricing", "web"],
        6: ["web"],
    }


def test_cs2_16_every_change_of_one_movement_carries_the_one_event_id(tmp_path: Path) -> None:
    got = holds(cases.monorepo(tmp_path))
    for minute in range(1, 7):
        assert len({r["id"] for r in got if r["at"] == at(minute)}) == 1
    assert len({r["id"] for r in got}) == 6


def test_cs2_16_a_service_with_no_paths_changes_on_every_movement(tmp_path: Path) -> None:
    got = holds(cases.monorepo(tmp_path))
    assert [r["at"] for r in got if r["service"] == "web"] == [at(m) for m in range(1, 7)]


def test_cs2_16_two_services_with_overlapping_paths_both_change_when_a_shared_file_does(
    tmp_path: Path,
) -> None:
    got = holds(cases.monorepo(tmp_path))
    shared = [r for r in got if r["service"] in ("libs", "common")]
    assert sorted((r["service"], r["at"]) for r in shared) == [("common", at(3)), ("libs", at(3))]


def test_cs2_16_a_directory_whose_name_begins_with_a_service_s_path_is_not_that_service_s(
    tmp_path: Path,
) -> None:
    got = holds(cases.monorepo(tmp_path))
    # services/pricing-v2 changed at the fourth movement; services/pricing did not.
    assert [
        r["service"] for r in got if r["at"] == at(4) and r["service"].startswith("pricing")
    ] == ["pricing-next"]


def test_cs2_16_paths_are_compared_tip_to_tip_not_commit_by_commit(tmp_path: Path) -> None:
    case = cases.monorepo(tmp_path)
    got = holds(case)
    # Between the two tips of the sixth movement, search changed in one commit and was put back
    # in the next.
    assert [r["service"] for r in got if r["at"] == at(6)] == ["web"]
    assert case.ids["c6"] not in {r["after"] for r in got} | {r["before"] for r in got}


def test_cs2_17_a_service_s_before_is_its_own_previous_version_across_movements_that_touched_others(
    tmp_path: Path,
) -> None:
    case = cases.monorepo(tmp_path)
    got = holds(case)
    pricing = [r for r in got if r["service"] == "pricing"]
    assert [(r["before"], r["after"]) for r in pricing] == [
        (case.ids["c0"], case.ids["c1"]),
        (case.ids["c1"], case.ids["c5"]),
    ]
    for service in {r["service"] for r in got}:
        chain = [r for r in got if r["service"] == service]
        for earlier, later in zip(chain, chain[1:]):
            assert later["before"] == earlier["after"]
        assert all(r["before"] is not None and r["before"] != r["after"] for r in chain)


# --- CS2.19: a shallow clone -------------------------------------------------------------------------


def test_cs2_19_a_shallow_clone_fetched_since_reports_exactly_what_a_whole_clone_does(
    tmp_path: Path,
) -> None:
    full, shallow, ids = cases.shallow_pair(tmp_path)
    expected, _ = cases.shallow_rows(ids)
    assert (shallow.dot_git / "shallow").exists() and not shallow.readable(ids["c0"])
    answers = [
        oh.polled(oh.branch([entry(clone, services=cases.SHALLOW_SERVICES)]), oh.FETCHED_SINCE)
        for clone in (full, shallow)
    ]
    assert answers[0] == answers[1]
    assert oh.rows(answers[1]) == ref.ordered(expected)


def test_cs2_19_a_shallow_clone_reports_a_movement_whose_tip_it_dropped_by_cs2_15(
    tmp_path: Path,
) -> None:
    _, shallow, ids = cases.shallow_pair(tmp_path)
    shallow.drop(ids["c1"])
    registered = entry(shallow, services=cases.SHALLOW_SERVICES)
    got = oh.rows(oh.polled(oh.branch([registered]), oh.FETCHED_SINCE))
    assert got == ref.branch([oh.model_of(shallow, registered)])
    first = [r for r in got if r["at"] == at(1)]
    assert sorted(r["service"] for r in first) == ["pricing", "search", "web"]
    assert all(r["pinnable"] == frozenset({"after"}) for r in first)


# --- CS2.20: a commit off the watched branch -------------------------------------------------------


def test_cs2_20_the_branch_source_reports_no_commit_its_watched_ref_never_pointed_at(
    tmp_path: Path,
) -> None:
    r = og.Repo(tmp_path / "pricing-service")
    c0, c1, side, c2 = r.commits(
        [
            Spec({"app.py": "0\n"}),
            Spec({"app.py": "1\n"}, parent=0),
            Spec({"app.py": "side\n"}, parent=0),
            Spec({"app.py": "2\n"}, parent=1),
        ]
    )
    r.move(c0, cases.CREATED)
    r.move(c1, at(1))
    r.move(c2, at(2))
    r.git(
        "update-ref", "refs/remotes/origin/hotfix", side, when=at(1)
    )  # another branch, not watched
    r.git("update-ref", "refs/heads/hotfix", side, when=at(1))
    got = oh.rows(oh.polled(oh.branch([entry(r)])))
    assert {r_["after"] for r_ in got} | {r_["before"] for r_ in got} == {c0, c1, c2}


# --- CS2.21: the same second -----------------------------------------------------------------------


def test_cs2_21_two_repos_moving_in_the_same_second_give_two_changes_with_two_ids_and_two_keys(
    tmp_path: Path,
) -> None:
    case = cases.two_repos(tmp_path)
    holds(case)
    changes = oh.polled(oh.branch(case.registry))
    assert len(changes) == 2 and changes[0].effective_at == changes[1].effective_at == at(1)
    assert len({c.key for c in changes}) == 2 and len({c.sightings[0].id for c in changes}) == 2
    assert list(changes) == sorted(changes, key=lambda c: (c.effective_at, c.key)), (
        "ordered by time, then by key"
    )


def test_cs2_21_two_identical_movements_of_one_ref_in_one_second_have_different_ids(
    tmp_path: Path,
) -> None:
    case = cases.same_second(tmp_path)
    got = holds(case)
    a, b = case.ids["a"], case.ids["b"]
    twice = [r for r in got if (r["before"], r["after"]) == (a, b)]
    assert len(twice) == 2 and twice[0]["at"] == twice[1]["at"] and twice[0]["id"] != twice[1]["id"]
    # After a join the change to b has both events, at the one time (CS1.49).
    joined = pu.join(oh.polled(oh.branch(case.registry)))
    (to_b,) = [c for c in joined.changes if c.after == b]
    assert len(to_b.sightings) == 2


def test_cs2_21_two_watched_refs_of_one_repo_are_two_environments_with_their_own_chains(
    tmp_path: Path,
) -> None:
    got = holds(cases.two_environments(tmp_path))
    assert sorted({r["environment"] for r in got}) == ["production", "staging"]


# --- CS2.22: a recorded service ----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["monorepo", "earlier_gone", "middle_gone"])
def test_cs2_22_a_recorded_service_is_never_reported_whatever_moved(
    name: str, tmp_path: Path
) -> None:
    case = cases.CASES[name](tmp_path)
    got = holds(case)
    assert "billing" in {s["service"] for s in case.registry[0]["services"]}
    assert "billing" not in {r["service"] for r in got}


def test_cs2_22_a_repo_whose_only_service_is_recorded_reports_nothing_and_still_vouches(
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path)
    registry = [entry(case.repos[0], services=[svc("pricing", [], deploys="recorded")])]
    got = oh.intake(oh.branch(registry))
    assert got.error is None and got.changes == () and got.covered == (oh.SINCE, oh.UNTIL)


# --- CS2.23: refusals ------------------------------------------------------------------------


def three_repos(tmp_path: Path) -> tuple[list[dict[str, Any]], list[og.Repo]]:
    repos = []
    for name in ("alpha", "beta", "gamma"):
        r = og.Repo(tmp_path / name)
        c0, c1 = r.commits([Spec({"f": "0\n"}), Spec({"f": "1\n"}, parent=0)])
        r.move(c0, cases.CREATED)
        r.move(c1, at(1))
        repos.append(r)
    return [entry(r, r.path.name, services=[svc(f"{r.path.name}-api")]) for r in repos], repos


def test_cs2_23_three_good_repos_report_three_changes(tmp_path: Path) -> None:
    registry, _ = three_repos(tmp_path)
    assert sorted(c.service for c in oh.polled(oh.branch(registry))) == [
        "alpha-api",
        "beta-api",
        "gamma-api",
    ]


@pytest.mark.parametrize("broken", ["missing", "not-a-repo", "no-ref", "no-log"])
def test_cs2_23_one_repo_s_failure_fails_the_whole_poll(broken: str, tmp_path: Path) -> None:
    registry, repos = three_repos(tmp_path)
    if broken == "missing":
        shutil.rmtree(repos[1].path)
    elif broken == "not-a-repo":
        shutil.rmtree(repos[1].dot_git)
    elif broken == "no-ref":
        repos[1].git("update-ref", "-d", og.WATCHED)
    else:
        repos[1].log_path().unlink()
    got = oh.intake(oh.branch(registry))
    oh.assert_failed(got)
    assert got.refused == ()


def test_refusal_a_missing_git_program_is_an_instrument_error(tmp_path: Path) -> None:
    case = cases.plain(tmp_path / "w")
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    seen = oh.probe(
        tmp_path, oh.BRANCH, {"repos": case.registry}, [oh.poll_call()], env={"PATH": str(empty)}
    )
    assert seen["load_error"] is None, seen["load_error"]
    (result,) = seen["results"]
    assert result["error"] is not None and result["changes"] == [] and result["covered"] is False


def test_refusal_a_git_older_than_2_24_is_an_instrument_error(tmp_path: Path) -> None:
    case = cases.plain(tmp_path / "w")
    log = tmp_path / "git.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log, mode='old')}:{os.environ['PATH']}"
    seen = oh.probe(
        tmp_path, oh.BRANCH, {"repos": case.registry}, [oh.poll_call()], env={"PATH": path}
    )
    assert seen["load_error"] is None, seen["load_error"]
    (result,) = seen["results"]
    assert result["error"] is not None and result["changes"] == [] and result["covered"] is False
    assert og.calls(log), "the source asked the git on the search path"


def test_the_same_poll_through_a_recording_git_gives_what_the_real_git_gives(
    tmp_path: Path,
) -> None:
    # The control for the two tests above: the scripted git, passing every call through, changes nothing.
    case = cases.plain(tmp_path / "w")
    assert case.branch is not None
    log = tmp_path / "git.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log, mode='pass')}:{os.environ['PATH']}"
    seen = oh.probe(
        tmp_path, oh.BRANCH, {"repos": case.registry}, [oh.poll_call()], env={"PATH": path}
    )
    assert seen["load_error"] is None, seen["load_error"]
    (result,) = seen["results"]
    assert result["error"] is None
    assert oh.rows(pu.from_json(text) for text in result["changes"]) == ref.ordered(case.branch)
    assert og.calls(log)


# --- the pin -----------------------------------------------------------------------------------


def test_cs2_branch_pin_names_the_side_s_commit_and_is_none_once_it_cannot_be_read(
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path)
    loaded = oh.branch(case.registry)
    first = oh.polled(loaded)[0]
    c0, c1 = case.ids["c0"], case.ids["c1"]
    assert first.pinnable == oh.BOTH
    assert pu.run_pin(loaded, change=first, side="after") == pu.Pin(
        side="after", kind="commit", ref=c1
    )
    assert pu.run_pin(loaded, change=first, side="before") == pu.Pin(
        side="before", kind="commit", ref=c0
    )
    case.repos[0].drop(c0)
    assert pu.run_pin(loaded, change=first, side="before") is None
    assert pu.run_pin(loaded, change=first, side="after") == pu.Pin(
        side="after", kind="commit", ref=c1
    )


def test_cs2_branch_pin_builds_nothing_and_checks_nothing_out(tmp_path: Path) -> None:
    case = cases.plain(tmp_path)
    loaded = oh.branch(case.registry)
    r = case.repos[0]
    before = (
        sorted(p.name for p in r.path.iterdir()),
        r.git("for-each-ref"),
        r.git("status", "--porcelain"),
    )
    for change in oh.polled(loaded):
        for side in sorted(change.pinnable):
            assert pu.run_pin(loaded, change=change, side=side) is not None
    assert (
        sorted(p.name for p in r.path.iterdir()),
        r.git("for-each-ref"),
        r.git("status", "--porcelain"),
    ) == before
