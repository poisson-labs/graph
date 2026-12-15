"""The GitHub source under four of its rules:

- **The API version**: every request the GitHub source makes names the API version it was
  written against, 2022-11-28, in the `X-GitHub-Api-Version` header.
- **The 90-day limit**: the GitHub source refuses, as an instrument error, a poll whose
  interval starts more than 90 days back, and nothing is asked of GitHub. These tests run the
  source in a fresh interpreter whose clock reads a moment the test sets (`tests/own2c_clock.py`).
- **The lookback bound on `before`**: the deploy just before a poll's interval is looked for only
  among deployments that succeeded within `lookback_s` of being made.
- **The timeout**: each GitHub request has a 30-second timeout, and a timeout is an
  instrument error. This is per request, separate from the orchestrator's time limit around a
  whole poll.

The in-process tests use the hand-written cases of `own2_cases` moved to the day before the suite
runs (`own2c_github.moved_case`), so that they hold whatever date they run on. Every test lets a
connection reach 127.0.0.1 and nothing else, and looks no name up.
"""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_github as o3
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own2_github import Fault, Ids, deployed, success_id
from tests.own2_helpers import gh_row
from tests.own2c_github import NINETY_DAYS, here
from tests.own_helpers import at


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return gh.only_this_machine(monkeypatch)


# --- the API version on every request -----------------------------------------------------------------------


def _many(tmp_path: Path) -> cases2.GHCase:
    return o3.moved_case(cases2.many(tmp_path))


#: Each poll: (the case, the `since` and `lookback_s` it is polled with, a fault, a wrong token,
#: the api's path, whether the poll works, the request kinds it must make).
VERSION_POLLS: dict[str, dict[str, Any]] = {
    # 131 deployments on two pages; 131 lists of statuses, the last on two pages.
    "every-page-of-deployments-and-of-statuses": {"case": "many", "prefix": "/api/v3"},
    # The interval's earlier success is found by reading the statuses of an older deployment.
    "the-walk-back-to-the-success-before-the-interval": {
        "case": "many",
        "since": -20,
        "lookback_s": 60,
    },
    "two-repos": {"case": "two_repos"},
    "a-poll-that-fails-on-a-later-page-of-statuses": {
        "case": "many",
        "fault": Fault(where="statuses", page=2, status=500),
        "works": False,
    },
    "a-request-github-refuses-for-its-token": {
        "case": "basic",
        "token": "not-the-token",
        "works": False,
    },
}


@pytest.mark.parametrize("poll", sorted(VERSION_POLLS))
def test_api_version_every_request_to_github_names_api_version_2022_11_28(
    poll: str,
    local: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    how = VERSION_POLLS[poll]
    case = o3.moved_case(cases2.GH_CASES[how["case"]](tmp_path))
    since = here(how["since"]) if "since" in how else o3.since_of(case)
    if "token" in how:
        monkeypatch.setenv(gh.TOKEN_ENV, how["token"])
    faults = [how["fault"]] if "fault" in how else []
    with o3.Fake(case.repos, faults=faults, prefix=how.get("prefix", "")) as fake:
        loaded = o2.github(case.registry, fake, lookback_s=how.get("lookback_s", gh.LOOKBACK))
        got = oh.intake(loaded, since, o3.UNTIL)
        if how.get("works", True):
            assert got.error is None, f"the poll failed: {got.error}"
            assert oh.rows(got.changes) == ref.inside(case.rows, since, o3.UNTIL)
        else:
            oh.assert_failed(got)
        sent = list(fake.sent)
    assert sent, "GitHub was asked"
    for request in sent:
        assert request.values("X-GitHub-Api-Version") == [o3.API_VERSION], (
            f"a request for {request.kind} names API version {request.values('X-GitHub-Api-Version')}"
        )
    if how["case"] == "many" and how.get("works", True):
        assert {r.kind for r in sent} == {"deployments", "statuses"}
        assert any("page=2" in r.target for r in sent if r.kind == "deployments"), (
            "a later page of deployments"
        )
        assert any("page=2" in r.target for r in sent if r.kind == "statuses"), (
            "a later page of statuses"
        )
    assert local == []


# --- no poll that starts more than 90 days back -------------------------------------------------------------

#: The moment the fresh interpreter's clock reads: 90 days after the suite's zero, at which the
#: `basic` case deploys at 2, 3 and 4 minutes.
NOW = gh.T0 + NINETY_DAYS


def _settings(
    case: cases2.GHCase, fake: gh.FakeGitHub, lookback_s: float = gh.LOOKBACK
) -> dict[str, Any]:
    return {
        "repos": case.registry,
        "token_env": gh.TOKEN_ENV,
        "lookback_s": lookback_s,
        "api": fake.api,
    }


@pytest.mark.parametrize(
    "fraction", [timedelta(0), timedelta(seconds=0.5)], ids=["on-the-second", "half-a-second-past"]
)
def test_90_days_a_poll_that_starts_exactly_90_days_back_is_answered_and_one_second_further_back_is_refused(
    fraction: timedelta,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    now = NOW + fraction
    edge, until = now - NINETY_DAYS, at(10) + fraction
    with o3.Fake(case.repos) as fake:
        settings = _settings(case, fake)
        (too_far,) = o3.clock_poll(
            tmp_path, now=now, settings=settings, polls=[(edge - timedelta(seconds=1), until)]
        )["results"]
        o3.refused(too_far)
        assert too_far["connections"] == [] and fake.sent == [], "nothing is asked of GitHub"
        (on_the_edge,) = o3.clock_poll(tmp_path, now=now, settings=settings, polls=[(edge, until)])[
            "results"
        ]
        changes = o3.answered(on_the_edge, edge, until)
        assert oh.rows(changes) == ref.inside(case.rows, edge, until) and len(changes) == 3
        assert fake.sent, "an answered poll asks GitHub"


def test_90_days_the_90_days_are_counted_from_the_start_of_the_interval_and_from_nothing_else(
    tmp_path: Path,
) -> None:
    """Not from `since` less `lookback_s`, which the source also reads back to, and not from
    `until`: a poll that starts 90 days back is answered with a lookback of six hours and when it
    ends 89 days back; one that starts a second further back is refused however soon it ends."""
    case = cases2.basic(tmp_path)
    edge = NOW - NINETY_DAYS
    with o3.Fake(case.repos) as fake:
        polls = [
            (edge, edge + timedelta(seconds=1)),
            (edge, NOW - timedelta(days=89)),
            (edge, NOW + timedelta(days=1)),
        ]
        for lookback_s in (0, gh.LOOKBACK, 7 * 24 * 3600):
            seen = o3.clock_poll(
                tmp_path, now=NOW, settings=_settings(case, fake, lookback_s), polls=polls
            )
            for (since, until), result in zip(polls, seen["results"]):
                o3.answered(result, since, until)
        shortly = [
            (edge - timedelta(seconds=1), edge),
            (edge - timedelta(seconds=1), edge - timedelta(microseconds=1)),
        ]
        asked = len(fake.sent)
        for result in o3.clock_poll(
            tmp_path, now=NOW, settings=_settings(case, fake, 0), polls=shortly
        )["results"]:
            o3.refused(result)
            assert result["connections"] == []
        assert len(fake.sent) == asked


@pytest.mark.parametrize(
    "back",
    [
        NINETY_DAYS + timedelta(seconds=1),
        NINETY_DAYS + timedelta(minutes=1),
        timedelta(days=91),
        timedelta(days=365),
    ],
    ids=["90-days-and-a-second", "90-days-and-a-minute", "91-days", "a-year"],
)
@pytest.mark.parametrize("reach", ["an-hour", "to-now"])
def test_90_days_a_poll_that_starts_more_than_90_days_back_is_an_instrument_error_and_nothing_is_asked_of_github(
    back: timedelta,
    reach: str,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    since = NOW - back
    until = since + timedelta(hours=1) if reach == "an-hour" else NOW
    with o3.Fake(case.repos) as fake:
        (result,) = o3.clock_poll(
            tmp_path, now=NOW, settings=_settings(case, fake), polls=[(since, until)]
        )["results"]
        o3.refused(result)
        assert result["connections"] == [], "no connection is opened"
        assert fake.sent == [], "nothing is asked of GitHub"


def test_90_days_the_source_refuses_such_a_poll_whatever_its_registry_holds(tmp_path: Path) -> None:
    """A registry with no repo GitHub is asked about: the poll that starts 90 days back is answered,
    with nothing in it; the one that starts a second further back is refused all the same."""
    case = cases2.two_repos(tmp_path)
    plain = [case.registry[2]]  # docs-site: registered with no `github` key
    assert "github" not in plain[0]
    edge = NOW - NINETY_DAYS
    with o3.Fake(case.repos) as fake:
        settings = {
            "repos": plain,
            "token_env": gh.TOKEN_ENV,
            "lookback_s": gh.LOOKBACK,
            "api": fake.api,
        }
        answered, too_far = o3.clock_poll(
            tmp_path,
            now=NOW,
            settings=settings,
            polls=[(edge, NOW), (edge - timedelta(seconds=1), NOW)],
        )["results"]
        assert o3.answered(answered, edge, NOW) == ()
        o3.refused(too_far)
        assert fake.sent == [] and answered["connections"] == too_far["connections"] == []


# --- `before` among deployments that succeeded within `lookback_s` --------------------------------------------

#: Ten minutes: how long a deploy may take in these cases.
LOOKBACK_S = 600


def _lookback_case(tmp_path: Path, scenario: str) -> tuple[cases2.GHCase, str]:
    """A clone of five commits; an interval from minute 100 to 200 holding one success, of `c4`;
    and before it, by scenario, the success that must be its `before`. Every deployment that
    succeeds does so within ten minutes of being made."""
    r, (c0, c1, c2, c3, c4) = cases2.clone_with(tmp_path, 5)
    ids = Ids()
    made: list[gh.Deployment] = []
    # Three and a half days back, the last success before a run of 150 deployments that never
    # succeed: the deployments fill two pages, and the success is on the second.
    made.append(
        deployed(
            ids, c1, created=at(-5000), states=[("pending", at(-5000)), ("success", at(-4995))]
        )
    )
    for n in range(150):
        made.append(
            deployed(
                ids,
                c2,
                created=at(-4900 + 20 * n),
                states=[("pending", at(-4900 + 20 * n)), ("failure", at(-4899 + 20 * n))],
            )
        )
    expected = c1
    if scenario == "made-in-one-order-succeeded-in-the-other":
        # Both made more than ten minutes before the interval: made A then B, B succeeded first.
        made.append(
            deployed(ids, c2, created=at(50), states=[("pending", at(50)), ("success", at(59))])
        )
        made.append(
            deployed(ids, c3, created=at(52), states=[("pending", at(52)), ("success", at(55))])
        )
        expected = c2
    inside = deployed(ids, c4, created=at(150), states=[("pending", at(150)), ("success", at(152))])
    made.append(inside)
    case = cases2.GHCase(
        registry=[cases2.registered(r, cases2.PROD)],
        repos={cases2.SLUG: made},
        ids={"c4": c4},
        clones=[r],
        rows=[gh_row("pricing", expected, c4, 152, success_id(inside))],
    )
    return o3.moved_case(case), expected


@pytest.mark.parametrize(
    "scenario", ["the-last-success-is-days-back", "made-in-one-order-succeeded-in-the-other"]
)
def test_lookback_before_is_the_latest_success_among_deployments_that_succeeded_within_lookback_however_far_back(
    scenario: str,
    local: list[str],
    tmp_path: Path,
) -> None:
    case, expected = _lookback_case(tmp_path, scenario)
    with o3.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake, lookback_s=LOOKBACK_S)
        (change,) = oh.polled(loaded, here(100), here(200))
    assert change.before == expected
    assert oh.rows([change]) == case.rows
    assert local == []


def test_lookback_a_deployment_that_took_longer_than_lookback_to_succeed_is_not_taken_as_before(
    local: list[str], tmp_path: Path
) -> None:
    """Made at minute 20, it succeeds at 60: forty minutes, more than the ten of `lookback_s`. A
    deployment made at 40 succeeded at 45, more than ten minutes after the slow one was made. The
    deploy just before the interval is looked for only among deployments that succeeded within
    `lookback_s` of being made, so it is the one of minute 45, though the slow one succeeded
    later."""
    r, (c0, c1, c2, c3) = cases2.clone_with(tmp_path, 4)
    ids = Ids()
    slow = deployed(
        ids,
        c2,
        created=at(20),
        states=[("pending", at(20)), ("in_progress", at(30)), ("success", at(60))],
    )
    quick = deployed(ids, c1, created=at(40), states=[("pending", at(40)), ("success", at(45))])
    inside = deployed(ids, c3, created=at(150), states=[("pending", at(150)), ("success", at(152))])
    repos = o3.moved({cases2.SLUG: [slow, quick, inside]})
    with o3.Fake(repos) as fake:
        loaded = o2.github([cases2.registered(r, cases2.PROD)], fake, lookback_s=LOOKBACK_S)
        (change,) = oh.polled(loaded, here(100), here(200))
    assert (change.before, change.after) == (c1, c3)
    assert change.sightings[0].id == success_id(inside)
    assert local == []


# --- a 30-second timeout on each request, a timeout an instrument error ----------------------------------------


def test_timeout_every_request_to_github_is_made_with_a_30_second_timeout(
    local: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sockets = o3.Sockets(monkeypatch)
    case = _many(tmp_path)
    with o3.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake, lookback_s=60)
        assert len(oh.polled(loaded, here(-20), o3.UNTIL)) == 1
        assert len(oh.polled(loaded, o3.since_of(case), o3.UNTIL)) == 131
        sent = len(fake.sent)
    assert sockets.seen and sent >= 134
    for seen in sockets.seen:
        assert seen.address[0] == "127.0.0.1"
        assert seen.at_connect == o3.TIMEOUT_S, (
            f"a connection was opened with a timeout of {seen.at_connect}"
        )
        assert seen.at_reads and all(
            t is not None and 0 < t <= o3.TIMEOUT_S for t in seen.at_reads
        ), seen.at_reads
    assert local == []


@pytest.mark.parametrize("where", ["connect", "read"])
@pytest.mark.parametrize(
    "which", ["the-first", "the-second", "the-third", "the-middle", "the-last"]
)
def test_timeout_a_request_that_times_out_is_an_instrument_error_and_nothing_from_the_poll_is_kept(
    which: str,
    where: str,
    local: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sockets = o3.Sockets(monkeypatch)
    case = _many(tmp_path)
    with o3.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        assert len(oh.polled(loaded, o3.since_of(case), o3.UNTIL)) == 131, (
            "the control: every success is reported"
        )
        opened = len(sockets.seen)
        number = {
            "the-first": 0,
            "the-second": 1,
            "the-third": 2,
            "the-middle": opened // 2,
            "the-last": opened - 1,
        }[which]
        sockets.seen.clear()
        sockets.time_out = {number: where}
        got = oh.intake(loaded, o3.since_of(case), o3.UNTIL)
    assert len(sockets.seen) > number, "the request that was to time out was made"
    oh.assert_failed(got)
    assert got.refused == ()
    assert local == []


def test_timeout_a_github_that_never_answers_is_an_instrument_error_once_30_seconds_have_passed(
    local: list[str], tmp_path: Path
) -> None:
    """A real wait: GitHub takes the first request and never answers it."""
    case = o3.moved_case(cases2.basic(tmp_path))
    result: list[Any] = []
    with o3.Fake(case.repos, never=lambda number, sent: number == 0) as fake:
        loaded = o2.github(case.registry, fake)
        started = time.monotonic()
        polling = threading.Thread(
            target=lambda: result.append(oh.intake(loaded, o3.SINCE, o3.UNTIL)), daemon=True
        )
        polling.start()
        polling.join(timeout=75)
        waited = time.monotonic() - started
        stuck = polling.is_alive()
    polling.join(timeout=30)  # the fake is closed: a poll with no timeout is let go
    assert not stuck, "the poll was still waiting for GitHub after 75 seconds"
    assert 29 <= waited <= 70, f"the poll ended after {waited:.1f} seconds"
    (got,) = result
    oh.assert_failed(got)
    assert local == []


def test_timeout_the_timeout_is_per_request_a_poll_whose_requests_take_longer_than_30_seconds_together_is_answered(
    local: list[str],
    tmp_path: Path,
) -> None:
    """The first request is answered after 25 seconds, within its 30; each of the 133 others after
    a tenth of a second. Asked one after another, the poll's requests take more than 30 seconds
    together, which is the orchestrator's to bound, not the source's."""
    case = _many(tmp_path)
    with o3.Fake(case.repos, late=lambda number, sent: 25.0 if number == 0 else 0.1) as fake:
        loaded = o2.github(case.registry, fake)
        changes = oh.polled(loaded, o3.since_of(case), o3.UNTIL)
        sent = len(fake.sent)
    assert sent >= 134
    assert oh.rows(changes) == ref.ordered(case.rows)
    assert local == []
