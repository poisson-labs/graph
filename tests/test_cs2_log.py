"""A log that is not whole, and how far back a poll may reach, for the branch source and the setup
source, which read the same log.

- Where a log with an entry missing from its middle would give a service a `before` equal to
  its `after`, `before` is the movement's own earlier tip.
- A log that is there and holds no entry is an instrument error, like a ref with no log.
- A poll whose `since` is earlier than the oldest entry of a watched ref's log is an instrument
  error and vouches for nothing; unless that oldest entry is the one that created the ref, in
  which case the log is whole and the poll goes ahead.

Every log here is made not whole by git itself: `git reflog delete` for one entry, `git reflog
expire` for the older ones or for all (`own_git.Repo.forget`, `expire`, `empty`). An expiry made
with git's `--rewrite` option leaves an oldest entry that reads as a creation; such a log is read
as whole, and one test holds that.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_cases import CREATED
from tests.own_git import Spec
from tests.own_helpers import at, decl, entry, svc


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


SOURCES = {"branch": (oh.branch, ref.branch), "setup": (oh.setup, ref.setup)}
BOTH = pytest.mark.parametrize("which", sorted(SOURCES))


def moved(
    root: Path,
    name: str = "pricing-service",
    *,
    moves: int = 4,
    watch: Any = ((og.WATCHED, "production"),),
) -> tuple[og.Repo, list[str], dict[str, Any]]:
    """A repo whose watched refs are created at its first commit and move to each of the others in
    turn, one a minute. Its one service is the whole repo, and its one declared prompt changes at
    every commit, so both sources report one change at every movement."""
    r = og.Repo(root / name)
    ids = r.commits(
        [
            Spec(
                {"app.py": f"v{n}\n", "prompts/system.md": f"You are an agent. Version {n}.\n"},
                parent=None if n == 0 else n - 1,
            )
            for n in range(moves + 1)
        ]
    )
    for watched, _ in watch:
        r.move(ids[0], CREATED, ref=watched)
        for minute, tip in enumerate(ids[1:], start=1):
            r.move(tip, at(minute), ref=watched)
    registered = entry(
        r,
        name,
        watch=watch,
        services=[svc(f"{name}-api")],
        declared=[decl(f"{name}-prompt", "prompt", ["prompts/system.md"])],
    )
    return r, ids, registered


def expected(which: str, *pairs: tuple[og.Repo, dict[str, Any]]) -> list[ref.Row]:
    """What the reference gives for the logs as they now stand."""
    return SOURCES[which][1]([oh.model_of(repo, registered) for repo, registered in pairs])


def times(changes: Any) -> list[datetime]:
    return sorted({c.effective_at for c in changes})


# --- a log that holds no entry ----------------------------------------------------------------


@BOTH
def test_cs2_empty_log_a_log_that_is_there_and_holds_no_entry_is_an_instrument_error_never_nothing_moved(
    which: str, tmp_path: Path
) -> None:
    r, ids, registered = moved(tmp_path)
    loaded = SOURCES[which][0]([registered])
    assert times(oh.polled(loaded)) == [at(1), at(2), at(3), at(4)], (
        "the control: the log as git wrote it is polled"
    )
    r.empty()
    assert r.git("rev-parse", og.WATCHED) == ids[4], (
        "the ref itself is still there, and so is its log's file"
    )
    got = oh.intake(loaded)
    oh.assert_failed(got)
    assert got.refused == ()


@BOTH
def test_cs2_empty_log_a_log_that_holds_no_entry_fails_a_poll_over_any_interval(
    which: str, tmp_path: Path
) -> None:
    r, _, registered = moved(tmp_path)
    r.empty()
    loaded = SOURCES[which][0]([registered])
    now = datetime.now(UTC).replace(microsecond=0)
    for since, until in (
        (at(100), at(200)),
        (at(4), at(5)),
        (CREATED - timedelta(days=2), CREATED - timedelta(days=1)),
        (now - timedelta(hours=1), now + timedelta(hours=1)),
    ):
        oh.assert_failed(oh.intake(loaded, since, until))


@BOTH
def test_cs2_empty_log_one_repo_whose_log_holds_no_entry_fails_the_whole_poll(
    which: str, tmp_path: Path
) -> None:
    (_, _, good_entry), (bad, _, bad_entry) = moved(tmp_path, "alpha"), moved(tmp_path, "beta")
    loaded = SOURCES[which][0]([good_entry, bad_entry])
    assert len(oh.polled(loaded)) == 8
    bad.empty()
    oh.assert_failed(oh.intake(loaded))


# --- how far back a poll may reach -----------------------------------------------------------


def expired(root: Path, name: str = "pricing-service") -> tuple[og.Repo, list[str], dict[str, Any]]:
    """The same history with every entry of its log older than three minutes past the suite's
    zero expired by git: the creation and the first two movements are gone, and the oldest entry
    left is the movement from the third commit to the fourth."""
    r, ids, registered = moved(root, name)
    r.expire(at(3))
    assert r.entries() == [(ids[2], ids[3], at(3)), (ids[3], ids[4], at(4))], (
        "the oldest entry keeps its own earlier tip"
    )
    return r, ids, registered


@BOTH
@pytest.mark.parametrize(
    "since",
    [oh.SINCE, CREATED, at(1), at(2), at(2, 59), at(3) - timedelta(microseconds=1)],
    ids=[
        "long-before",
        "at-the-creation-that-expired",
        "at-an-entry-that-expired",
        "a-minute-before",
        "a-second-before",
        "a-microsecond-before",
    ],
)
def test_cs2_log_start_a_poll_that_starts_before_the_oldest_entry_of_a_log_is_an_instrument_error(
    since: datetime,
    which: str,
    tmp_path: Path,
) -> None:
    _, _, registered = expired(tmp_path)
    got = oh.intake(SOURCES[which][0]([registered]), since, oh.UNTIL)
    oh.assert_failed(got)
    assert got.refused == ()


@BOTH
def test_cs2_log_start_it_is_an_error_whatever_the_interval_holds_and_never_an_empty_poll_that_vouches(
    which: str, tmp_path: Path
) -> None:
    _, _, registered = expired(tmp_path)
    loaded = SOURCES[which][0]([registered])
    # An interval that ends before the oldest entry, so no movement the log still holds is in it:
    # the clone cannot say nothing moved then, and does not.
    for since, until in ((oh.SINCE, at(0)), (at(0), at(2)), (at(2), at(3)), (at(2, 30), at(100))):
        oh.assert_failed(oh.intake(loaded, since, until))


@BOTH
def test_cs2_log_start_a_poll_that_starts_at_or_after_the_oldest_entry_goes_ahead(
    which: str, tmp_path: Path
) -> None:
    r, ids, registered = expired(tmp_path)
    loaded = SOURCES[which][0]([registered])
    rows = expected(which, (r, registered))
    assert [row["at"] for row in rows] == [at(3), at(4)]
    for since in (at(3), at(3, 1), at(4), at(5), at(100)):
        assert oh.rows(oh.polled(loaded, since, at(200))) == ref.inside(rows, since, at(200)), since
    # At exactly the oldest entry's time that entry's own movement is reported, with its own earlier tip.
    first = oh.polled(loaded, at(3), at(4))
    assert times(first) == [at(3)]
    if which == "branch":
        assert [(c.before, c.after) for c in first] == [(ids[2], ids[3])]
    assert oh.polled(loaded, at(5), at(200)) == ()


@BOTH
def test_cs2_log_start_a_log_whose_oldest_entry_created_the_ref_is_whole_and_a_poll_may_start_long_before_it(
    which: str, tmp_path: Path
) -> None:
    r, _, registered = moved(tmp_path)
    assert r.entries()[0][0] is None and r.entries()[0][2] == CREATED, (
        "the oldest entry is the one that created the ref"
    )
    loaded = SOURCES[which][0]([registered])
    rows = expected(which, (r, registered))
    assert len(rows) == 4
    for since in (
        CREATED,
        CREATED - timedelta(seconds=1),
        CREATED - timedelta(days=1),
        CREATED - timedelta(days=3650),
    ):
        assert oh.rows(oh.polled(loaded, since, oh.UNTIL)) == rows, since
    # Before the ref existed nothing of it moved: an interval that ends before its creation is an
    # empty poll that vouches.
    quiet = oh.intake(loaded, CREATED - timedelta(days=2), CREATED - timedelta(days=1))
    assert quiet.error is None and quiet.changes == () and quiet.covered is not None


@BOTH
def test_cs2_log_start_a_real_clone_s_log_begins_at_its_first_fetch_and_a_poll_from_before_it_is_an_instrument_error(
    which: str, tmp_path: Path
) -> None:
    origin = og.Repo(tmp_path / "origin")
    c0, c1, c2 = origin.commits(
        [
            Spec({"prompts/system.md": "0\n"}),
            Spec({"prompts/system.md": "1\n"}, parent=0),
            Spec({"prompts/system.md": "2\n"}, parent=1),
        ]
    )
    origin.branch(c0)
    clone = og.clone(origin, tmp_path / "pricing-service")
    origin.branch(c1)
    clone.fetch(at(1))
    origin.branch(c2)
    clone.fetch(at(2))
    assert clone.entries() == [(c0, c1, at(1)), (c1, c2, at(2))], (
        "git keeps no entry for the creation of a clone's remote branch"
    )
    registered = entry(clone, declared=[decl("support-prompt", "prompt", ["prompts/system.md"])])
    loaded = SOURCES[which][0]([registered])
    for since in (oh.SINCE, at(0), at(1) - timedelta(seconds=1)):
        oh.assert_failed(oh.intake(loaded, since, oh.UNTIL))
    assert times(oh.polled(loaded, at(1), oh.UNTIL)) == [at(1), at(2)]
    assert times(oh.polled(loaded, at(2), oh.UNTIL)) == [at(2)]


@BOTH
def test_cs2_log_start_one_repo_whose_log_does_not_reach_back_fails_the_whole_poll(
    which: str, tmp_path: Path
) -> None:
    (whole, _, whole_entry), (short, _, short_entry) = (
        moved(tmp_path, "alpha"),
        expired(tmp_path, "beta"),
    )
    for registry in ([whole_entry, short_entry], [short_entry, whole_entry]):
        loaded = SOURCES[which][0](registry)
        oh.assert_failed(oh.intake(loaded))
        oh.assert_failed(oh.intake(loaded, at(2), oh.UNTIL))
        rows = expected(which, (whole, whole_entry), (short, short_entry))
        assert oh.rows(oh.polled(loaded, at(3), oh.UNTIL)) == ref.inside(rows, at(3), oh.UNTIL)
        assert len(oh.polled(loaded, at(3), oh.UNTIL)) == 4
    assert times(oh.polled(SOURCES[which][0]([whole_entry]))) == [at(1), at(2), at(3), at(4)], (
        "the whole log alone is polled from any time"
    )


@BOTH
def test_cs2_log_start_one_watched_ref_of_two_whose_log_does_not_reach_back_fails_the_poll(
    which: str, tmp_path: Path
) -> None:
    watch = ((og.WATCHED, "production"), (og.STAGING, "staging"))
    r, _, registered = moved(tmp_path, watch=watch)
    loaded = SOURCES[which][0]([registered])
    assert len(oh.polled(loaded)) == 8
    r.expire(at(3), ref=og.STAGING)
    assert r.entries()[0][0] is None and r.entries(og.STAGING)[0][0] is not None
    oh.assert_failed(oh.intake(loaded))
    got = oh.polled(loaded, at(3), oh.UNTIL)
    assert sorted((c.environment, c.effective_at) for c in got) == [
        ("production", at(3)),
        ("production", at(4)),
        ("staging", at(3)),
        ("staging", at(4)),
    ]


@BOTH
@pytest.mark.parametrize("broken", ["holds-no-entry", "does-not-reach-back"])
def test_cs2_empty_log_and_log_start_the_failure_shows_no_path_and_nothing_the_log_holds(
    broken: str,
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # CS2.39 for these two failures: a marker in the clone's path and in what the log says of a movement.
    marker = "MARK7LOG7Q"
    r, ids, registered = moved(tmp_path / f"clones-{marker}")
    r.move(ids[2], at(5), message=f"fetch origin: {marker}")
    if broken == "holds-no-entry":
        r.empty()
    else:
        r.expire(at(3))
        assert marker in r.log_path().read_text()
    with oh.all_logs(monkeypatch) as logs:
        got = oh.intake(SOURCES[which][0]([registered]))
    oh.assert_failed(got)
    oh.assert_no_marker([marker], oh.raised_text(got.error), logs.text(), oh.h.everything_in(got))


@BOTH
def test_cs2_rewritten_log_a_log_trimmed_with_git_s_rewrite_option_is_read_as_whole(
    which: str, tmp_path: Path
) -> None:
    # `git reflog expire --rewrite` leaves an oldest entry with no earlier
    # commit, which reads exactly as the entry that created the ref: the clone cannot tell, so the
    # log is read as whole, a poll may start before that entry, and the entry reports nothing.
    r, ids, registered = moved(tmp_path)
    stamp = str(int(at(3).timestamp()))
    r.git(
        "reflog",
        "expire",
        "--rewrite",
        f"--expire={stamp}",
        f"--expire-unreachable={stamp}",
        og.WATCHED,
    )
    assert r.entries() == [(None, ids[3], at(3)), (ids[3], ids[4], at(4))]
    loaded = SOURCES[which][0]([registered])
    rows = expected(which, (r, registered))
    for since in (oh.SINCE, CREATED - timedelta(days=1), at(2), at(3), at(4)):
        assert oh.rows(oh.polled(loaded, since, oh.UNTIL)) == rows, since
    assert times(oh.polled(loaded)) == [at(4)]


def test_the_reference_says_how_far_back_each_log_reaches(tmp_path: Path) -> None:
    # Needs no adapter: how far back a log reaches as the reference holds it, on the logs git makes.
    whole, _, _ = moved(tmp_path, "alpha")
    short, _, _ = expired(tmp_path, "beta")
    none, _, _ = moved(tmp_path, "gamma")
    none.empty()
    assert all(
        ref.reaches(whole.entries(), since)
        for since in (CREATED - timedelta(days=3650), CREATED, at(0), at(100))
    )
    assert [
        ref.reaches(short.entries(), since)
        for since in (oh.SINCE, at(2, 59), at(3), at(3, 1), at(100))
    ] == [False, False, True, True, True]
    assert not any(ref.reaches(none.entries(), since) for since in (oh.SINCE, at(3), at(100)))


# --- an entry missing from the middle of a log ----------------------------------------------


def test_cs2_log_gap_where_the_rule_would_give_a_before_equal_to_after_before_is_the_movement_s_own_earlier_tip(
    tmp_path: Path,
) -> None:
    case = cases.middle_missing(tmp_path)
    assert case.branch is not None
    c1, c2, c3 = case.ids["c1"], case.ids["c2"], case.ids["c3"]
    assert [(old, new) for old, new, _ in case.repos[0].entries()[1:]] == [
        (case.ids["c0"], c1),
        (c2, c1),
        (c1, c3),
        (c2, case.ids["c0"]),
    ], "the two entries that took the ref to c2 are gone, and the rest are as git wrote them"
    got = oh.rows(oh.polled(oh.branch(case.registry)))
    assert got == ref.ordered(case.branch)
    third = [r for r in got if r["at"] == at(3)]
    assert sorted(r["service"] for r in third) == ["pricing", "web"]
    assert all((r["before"], r["after"]) == (c2, c1) for r in third), "never c1 to c1"
    assert all(r["before"] != r["after"] and r["before"] is not None for r in got)
    # Where the rule gives something else, it stands: the service's last version the log knows of.
    assert all(r["before"] == c3 for r in got if r["at"] == at(6))
    assert "search" not in {r["service"] for r in got}


def test_cs2_log_gap_a_log_with_an_entry_missing_from_its_middle_is_polled_over_any_interval(
    tmp_path: Path,
) -> None:
    case = cases.middle_missing(tmp_path)
    assert case.branch is not None
    loaded = oh.branch(case.registry)
    for since, until in (
        (oh.SINCE, at(2)),
        (at(2), at(3)),
        (at(3), at(4)),
        (at(2), at(5)),
        (at(5), at(6)),
        (at(5), oh.UNTIL),
    ):
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.branch, since, until), (
            since,
            until,
        )
    # The missing entries' own times hold nothing: the log does not say what moved then.
    assert oh.polled(loaded, at(2), at(3)) == () and oh.polled(loaded, at(5), at(6)) == ()


def test_cs2_log_gap_each_change_is_pinned_at_the_commits_it_names(tmp_path: Path) -> None:
    case = cases.middle_missing(tmp_path)
    loaded = oh.branch(case.registry)
    (change,) = [c for c in oh.polled(loaded, at(3), at(4)) if c.service == "pricing"]
    assert change.pinnable == oh.BOTH
    assert pu.run_pin(loaded, change=change, side="before") == pu.Pin(
        side="before", kind="commit", ref=case.ids["c2"]
    )
    assert pu.run_pin(loaded, change=change, side="after") == pu.Pin(
        side="after", kind="commit", ref=case.ids["c1"]
    )


def test_cs2_log_gap_the_setup_source_reads_each_remaining_movement_at_its_own_two_tips(
    tmp_path: Path,
) -> None:
    r, ids, registered = moved(tmp_path, moves=5)
    r.forget(at(2))
    r.forget(at(4))
    assert [(old, new) for old, new, _ in r.entries()[1:]] == [
        (ids[0], ids[1]),
        (ids[2], ids[3]),
        (ids[4], ids[5]),
    ]
    got = oh.rows(oh.polled(oh.setup([registered])))
    assert got == expected("setup", (r, registered))

    def version(n: int) -> str:
        return cases.sha(f"You are an agent. Version {n}.\n".encode())

    assert [(row["at"], row["before"], row["after"]) for row in got] == [
        (at(1), version(0), version(1)),
        (at(3), version(2), version(3)),
        (at(5), version(4), version(5)),
    ]
