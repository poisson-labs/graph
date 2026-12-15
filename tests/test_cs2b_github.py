"""The GitHub source, against a fake of GitHub's API on this machine (`tests/own2_github.py`):
what it reports, where the time and the earlier state come from, what it offers to pin, and every
refusal. CS2.3, CS2.5, CS2.18, CS2.20, CS2.21, CS2.23, CS2.24 and CS2.25 for this source.

Every test lets a connection reach 127.0.0.1 and nothing else, and looks no name up
(`own2_github.only_this_machine`).

The GitHub source is shown these
cases at dates counted from the day the suite runs, through `own2c_moved` (its fake, its polls),
and what it returns is moved back before it is compared.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_moved as mv
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own2_github import Fault, Ids, succeeded, success_id
from tests.own2_helpers import gh_row
from tests.own_git import Spec
from tests.own_helpers import UNTIL, at, entry, svc


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


@pytest.fixture(autouse=True)
def local(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return gh.only_this_machine(monkeypatch)


def since_of(case: cases2.GHCase) -> Any:
    return case.notes.get("since", oh.SINCE)


# --- what it reports ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(cases2.GH_CASES))
def test_cs2_github_reports_each_success_as_the_hand_written_case_states(
    name: str, local: list[str], tmp_path: Path
) -> None:
    case = cases2.GH_CASES[name](tmp_path)
    with mv.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        assert oh.rows(mv.polled(loaded, since_of(case), UNTIL)) == ref.ordered(case.rows)
    assert local == [], "no connection beyond this machine and no name looked up"


@pytest.mark.parametrize("name", ["basic", "rollback", "mapping", "slow", "same_commit"])
def test_cs2_github_reports_only_the_successes_inside_the_interval(
    name: str, tmp_path: Path
) -> None:
    case = cases2.GH_CASES[name](tmp_path)
    with mv.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        for since, until in [
            (at(0), at(2)),
            (at(2), at(4)),
            (at(1), at(3.5)),
            (at(4), at(4) + oh.minutes(0.01)),
            (at(7), at(9)),
        ]:
            assert oh.rows(mv.polled(loaded, since, until)) == ref.inside(case.rows, since, until)


def test_cs2_github_a_deployment_that_never_succeeds_reports_nothing_whatever_its_statuses(
    tmp_path: Path,
) -> None:
    r, (c0, c1) = cases2.clone_with(tmp_path, 2)
    ids = Ids()
    never = [
        gh.deployed(ids, c1, created=at(1), states=states)
        for states in (
            [],
            [("pending", at(1))],
            [("queued", at(1)), ("in_progress", at(2))],
            [("pending", at(1)), ("failure", at(2))],
            [("error", at(2))],
            [("in_progress", at(1)), ("inactive", at(3))],
        )
    ]
    with mv.Fake({cases2.SLUG: never}) as fake:
        assert mv.polled(o2.github([cases2.registered(r, cases2.PROD)], fake)) == ()
        assert fake.asked("/statuses"), "each deployment's statuses were read"


def test_cs2_github_a_rollback_is_a_new_deployment_of_an_older_commit_and_its_own_event(
    tmp_path: Path,
) -> None:
    case = cases2.rollback(tmp_path)
    with mv.Fake(case.repos) as fake:
        changes = mv.polled(o2.github(case.registry, fake))
    a, b = case.ids["a"], case.ids["b"]
    assert [(c.before, c.after) for c in changes] == [(None, a), (a, b), (b, a), (a, b)]
    assert len({c.sightings[0].id for c in changes}) == 4


# --- CS2.5: exact, at the status's time ----------------------------------------------------------------


def test_cs2_05_the_github_source_reports_exact_and_only_exact_at_the_time_of_the_success(
    tmp_path: Path,
) -> None:
    r, (c0, c1) = cases2.clone_with(tmp_path, 2)  # each commit dated a year before
    ids = Ids()
    d = gh.deployed(
        ids,
        c1,
        created=at(-3),
        states=[("pending", at(-3)), ("in_progress", at(-1)), ("success", at(2, 17))],
    )
    with mv.Fake({cases2.SLUG: [d]}) as fake:
        loaded = o2.github([cases2.registered(r, cases2.PROD)], fake)
        (change,) = mv.polled(loaded)
    assert loaded.info.precision == "exact" and change.precision == "exact"
    assert [s.precision for s in change.sightings] == ["exact"]
    assert change.effective_at == at(2, 17), (
        "the success's time: never the commit's date, never the deployment's"
    )
    assert (
        change.effective_at.tzinfo is not None
        and change.effective_at.utcoffset().total_seconds() == 0
    )  # type: ignore[union-attr]


# --- CS2.20, CS2.21, CS2.23 -----------------------------------------------------------------------------


def test_cs2_20_a_deploy_of_a_commit_on_no_watched_ref_is_reported_with_that_commit_as_after(
    tmp_path: Path,
) -> None:
    case = cases2.off_branch(tmp_path)
    with mv.Fake(case.repos) as fake:
        changes = mv.polled(o2.github(case.registry, fake))
    assert [c.after for c in changes] == [case.ids["side"], case.ids["elsewhere"], case.ids["c1"]]
    assert (
        changes[0].pinnable == {"after"}
        and changes[1].pinnable == {"before"}
        and changes[2].pinnable == {"after"}
    )


def test_cs2_21_two_repos_deploying_in_the_same_second_give_two_changes_with_two_ids_and_two_keys(
    tmp_path: Path,
) -> None:
    case = cases2.two_repos(tmp_path)
    with mv.Fake(case.repos) as fake:
        got = mv.intake(o2.github(case.registry, fake))
        asked = fake.asked()
    assert got.error is None and len(got.changes) == 2
    first, second = got.changes
    assert first.effective_at == second.effective_at == at(2)
    assert first.sightings[0].id != second.sightings[0].id and first.key != second.key
    assert [c.key for c in got.changes] == sorted(c.key for c in got.changes), (
        "CS1's order: the time, then the key"
    )
    assert not any("docs-site" in r.path for r in asked), (
        "a repo with no `github` key is never asked about"
    )


@pytest.mark.parametrize("which", [0, 1, 2])
def test_cs2_23_one_repo_github_cannot_answer_for_fails_the_whole_poll(
    which: int, tmp_path: Path
) -> None:
    case = cases2.two_repos(tmp_path)
    third, _ = cases2.clone_with(tmp_path / "third", 2, "billing-service")
    registry = [
        *case.registry[:2],
        cases2.registered(
            third,
            {"billing": {"production": "production"}},
            name="billing-service",
            slug="acme/billing-service",
            services=[svc("billing", deploys="recorded")],
        ),
    ]
    repos = {**case.repos, "acme/billing-service": []}
    with mv.Fake(repos) as fake:
        assert len(mv.polled(o2.github(registry, fake))) == 2
    gone = ["acme/pricing-service", "acme/search-service", "acme/billing-service"][which]
    del repos[gone]  # GitHub answers 404 for it
    with mv.Fake(repos) as fake:
        oh.assert_failed(mv.intake(o2.github(registry, fake)))


# --- CS2.24: never part of a list -------------------------------------------------------------------------

#: The first deployment `own2_cases.many` makes: GitHub numbers them from 4101, as `own2_github.Ids` does.
OLDEST = 4101
PARTIAL = {
    "the-second-page-of-deployments-is-a-500": Fault(where="deployments", page=2, status=500),
    "the-second-page-of-deployments-is-a-502": Fault(where="deployments", page=2, status=502),
    "the-second-page-of-deployments-drops-the-connection": Fault(
        where="deployments", page=2, close=True
    ),
    "the-second-page-of-deployments-is-not-a-list": Fault(
        where="deployments", page=2, status=200, body={"message": "busy"}
    ),
    "one-deployment-s-statuses-are-a-500": Fault(where="statuses", deployment=OLDEST, status=500),
    "every-deployment-s-statuses-are-a-404": Fault(where="statuses", status=404),
    "the-second-page-of-one-deployment-s-statuses-is-a-500": Fault(
        where="statuses", page=2, status=500
    ),
    "one-deployment-s-statuses-drop-the-connection": Fault(
        where="statuses", deployment=OLDEST, close=True
    ),
}


@pytest.mark.parametrize("fault", sorted(PARTIAL))
def test_cs2_24_a_list_github_could_not_answer_whole_is_an_instrument_error_and_nothing_from_it_is_kept(
    fault: str,
    tmp_path: Path,
) -> None:
    case = cases2.many(tmp_path)
    assert case.repos[cases2.SLUG][0].id == OLDEST
    since = since_of(case)
    with mv.Fake(case.repos) as fake:
        assert len(mv.polled(o2.github(case.registry, fake), since)) == 131, (
            "the control: whole, every success is reported"
        )
    with mv.Fake(case.repos, faults=[PARTIAL[fault]]) as fake:
        loaded = o2.github(case.registry, fake)
        got = mv.intake(loaded, since)
        oh.assert_failed(got)
        assert got.refused == ()
        # The same poll over an interval that holds only the first page's successes fails too.
        oh.assert_failed(mv.intake(loaded, at(-25), UNTIL))


def test_cs2_24_a_page_that_fails_for_the_second_repo_fails_the_first_repo_s_changes_too(
    tmp_path: Path,
) -> None:
    case = cases2.two_repos(tmp_path)
    with mv.Fake(
        case.repos, faults=[Fault(where="deployments", slug="acme/search-service", status=500)]
    ) as fake:
        oh.assert_failed(mv.intake(o2.github(case.registry, fake)))


# --- every other answer that is not a 2xx --------------------------------------------------------------


def refusing(status: int, **headers: str) -> Fault:
    return Fault(where="deployments", status=status, headers=headers, body={"message": "no"})


NOT_2XX = {
    "rate-limited-403": refusing(403, **{"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"}),
    "rate-limited-429": refusing(429, **{"retry-after": "1"}),
    "secondary-rate-limit-403": refusing(403, **{"retry-after": "1"}),
    "server-error-500": refusing(500),
    "not-found-404": refusing(404),
    "unprocessable-422": refusing(422),
}


@pytest.mark.parametrize("answer", sorted(NOT_2XX))
def test_cs2_github_an_answer_that_is_not_a_good_list_is_an_instrument_error(
    answer: str, tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos, faults=[NOT_2XX[answer]]) as fake:
        oh.assert_failed(mv.intake(o2.github(case.registry, fake)))


def test_cs2_github_a_redirect_is_an_instrument_error_and_is_never_followed(tmp_path: Path) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos) as elsewhere:
        moved = Fault(
            where="deployments",
            status=301,
            headers={"Location": f"{elsewhere.api}/repos/{cases2.SLUG}/deployments"},
        )
        with mv.Fake(case.repos, faults=[moved]) as fake:
            oh.assert_failed(mv.intake(o2.github(case.registry, fake)))
        assert elsewhere.asked() == [], "the token was never sent where the redirect pointed"


def test_cs2_github_a_wrong_token_is_an_instrument_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, "not-the-token")
    with mv.Fake(case.repos) as fake:
        oh.assert_failed(mv.intake(o2.github(case.registry, fake)))


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_cs2_github_the_token_s_variable_unset_or_empty_is_an_instrument_error_and_nothing_is_asked(
    value: str | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    if value is None:
        monkeypatch.delenv(gh.TOKEN_ENV)
    else:
        monkeypatch.setenv(gh.TOKEN_ENV, value)
    with mv.Fake(case.repos) as fake:
        oh.assert_failed(mv.intake(o2.github(case.registry, fake)))
        assert fake.asked() == []


def test_cs2_github_every_request_carries_the_token_and_a_user_agent_and_goes_to_the_api_given(
    tmp_path: Path,
) -> None:
    case = cases2.many(tmp_path)
    with mv.Fake(case.repos, prefix="/api/v3") as fake:
        assert len(mv.polled(o2.github(case.registry, fake), since_of(case))) == 131
        asked = fake.asked()
    assert asked and all(r.path.startswith("/api/v3/") for r in asked), "under the api's own path"
    assert all(
        r.authorization.split(" ", 1)[1] == gh.TOKEN and r.headers.get("user-agent") for r in asked
    )


def test_cs2_github_a_plain_http_api_that_is_not_this_machine_is_never_asked(
    local: list[str], tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    try:
        loaded = o2.github(case.registry, api="http://github.example.invalid")
    except (ValueError, TypeError, pu.InstrumentError):
        pass  # refused when built
    else:
        oh.assert_failed(mv.intake(loaded))
    assert local == [], "nothing was looked up and nothing was sent"


# --- what it offers to pin -------------------------------------------------------------------------------


def test_cs2_github_pin_names_the_side_s_commit_and_is_none_once_it_cannot_be_read(
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        changes = mv.polled(loaded)
        pins = [(c.after, pu.run_pin(loaded, change=c, side="after")) for c in changes]
        assert all(pin == pu.Pin(side="after", kind="commit", ref=after) for after, pin in pins)
        last = changes[-1]
        assert pu.run_pin(loaded, change=last, side="before") == pu.Pin(
            side="before", kind="commit", ref=case.ids["c1"]
        )
        case.clones[0].drop(case.ids["c1"])
        assert pu.run_pin(loaded, change=last, side="before") is None
        assert mv.polled(loaded)[-1].pinnable == {"after"}, (
            "a side the clone can no longer read is not offered"
        )


def test_cs2_github_a_clone_that_is_not_there_offers_nothing_to_pin_and_the_poll_succeeds(
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    shutil.rmtree(case.clones[0].path)
    with mv.Fake(case.repos) as fake:
        changes = mv.polled(o2.github(case.registry, fake))
    assert [(c.before, c.after) for c in changes] == [
        (r["before"], r["after"]) for r in ref.ordered(case.rows)
    ]
    assert all(c.pinnable == frozenset() for c in changes)


# --- CS2.18: never a short id -----------------------------------------------------------------------------


def test_cs2_18_a_short_sha_from_github_is_resolved_to_the_one_commit_the_clone_holds(
    tmp_path: Path,
) -> None:
    r, (c0, c1, c2) = cases2.clone_with(tmp_path, 3)
    ids = Ids()
    d1, d2 = succeeded(ids, c1[:12], 1), succeeded(ids, c2, 2)
    with mv.Fake({cases2.SLUG: [d1, d2]}) as fake:
        changes = mv.polled(o2.github([cases2.registered(r, cases2.PROD)], fake))
    assert [(c.before, c.after) for c in changes] == [(None, c1), (c1, c2)]


@pytest.mark.parametrize(
    "bad", ["none", "ambiguous", "capitals", "a-branch-name", "an-option", "too-short"]
)
def test_cs2_18_a_sha_from_github_that_is_not_one_commit_is_an_instrument_error(
    bad: str, tmp_path: Path
) -> None:
    r, (c0, c1) = cases2.clone_with(tmp_path, 2)
    sha = {
        "none": "0123456789ab",
        "capitals": c1.upper(),
        "a-branch-name": "main",
        "an-option": "--upload-pack=touch",
        "too-short": c1[:3],
    }.get(bad)
    if bad == "ambiguous":
        sha = r.ambiguous_prefix()
    ids = Ids()
    with mv.Fake({cases2.SLUG: [succeeded(ids, c1, 1), succeeded(ids, sha, 2)]}) as fake:  # type: ignore[arg-type]
        oh.assert_failed(mv.intake(o2.github([cases2.registered(r, cases2.PROD)], fake)))


# --- CS2.3: a GitHub deployment and the branch's movement of one commit join ---------------------------


def test_cs2_03_a_github_deployment_and_the_branch_s_commit_join_into_one_change_the_exact_sighting_first(
    tmp_path: Path,
) -> None:
    r = og.Repo(tmp_path / cases2.NAME)
    c0, c1, c2 = r.commits(
        [
            Spec({"app.py": "0\n"}),
            Spec({"app.py": "1\n"}, parent=0),
            Spec({"app.py": "2\n"}, parent=1),
        ]
    )
    r.move(c0, at(-20))
    r.move(c1, at(1))
    r.move(c2, at(3))
    registry = [
        gh.github_entry(
            entry(r, cases2.NAME, services=[svc("pricing", deploys="branch")]),
            cases2.SLUG,
            {"pricing": {"production": "production"}},
        )
    ]
    ids = Ids()
    first, second = succeeded(ids, c1, 1.5), succeeded(ids, c2, 3.5)
    with mv.Fake({cases2.SLUG: [first, second]}) as fake:
        by_github = mv.polled(o2.github(registry, fake))
    by_branch = oh.polled(oh.branch(registry))
    assert [c.before for c in by_github] == [None, c1] and [c.before for c in by_branch] == [c0, c1]
    joined = pu.join([*by_github, *by_branch])
    assert joined.conflicts == ()
    one, two = joined.changes
    assert [s.source for s in one.sightings] == ["github", "git"] and one.sources == (
        "github",
        "git",
    )
    assert (
        one.precision == "exact"
        and one.effective_at == at(1.5)
        and one.sightings[0].id == success_id(first)
    )
    assert one.before == c0, "the branch's earlier state where GitHub gave none"
    assert one.pinnable == ref.BOTH, "the union of what the two sources can pin"
    assert (two.before, two.after, two.effective_at) == (c1, c2, at(3.5))


# --- CS2.25 -----------------------------------------------------------------------------------------------


def test_cs2_25_a_deploy_a_rollback_and_a_redeploy_of_one_version_are_three_sightings(
    tmp_path: Path,
) -> None:
    r, (a, b) = cases2.clone_with(tmp_path, 2)
    ids = Ids()
    deployments = [
        succeeded(ids, a, 0.5),
        succeeded(ids, b, 1),
        succeeded(ids, a, 2),
        succeeded(ids, b, 3),
    ]
    with mv.Fake({cases2.SLUG: deployments}) as fake:
        changes = mv.polled(o2.github([cases2.registered(r, cases2.PROD)], fake), at(0.75), UNTIL)
    assert [(c.after, c.effective_at) for c in changes] == [(b, at(1)), (a, at(2)), (b, at(3))]
    assert len({c.sightings[0].id for c in changes}) == 3
    joined = pu.join(changes)
    to_b = [c for c in joined.changes if c.after == b]
    assert len(joined.changes) == 2 and len(to_b) == 1
    assert [s.effective_at for s in to_b[0].sightings] == [at(1), at(3)], (
        "two sightings, each with its own time (CS1.49)"
    )


def test_cs2_github_s_rows_carry_the_documented_event_id(tmp_path: Path) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos) as fake:
        changes = mv.polled(o2.github(case.registry, fake))
    deployments = {d.id: d for d in case.repos[cases2.SLUG]}
    for c in changes:
        prefix, deployment, status = c.sightings[0].id.split("-")
        assert prefix == "gh" and int(deployment) in deployments
        assert [s.state for s in deployments[int(deployment)].statuses if s.id == int(status)] == [
            "success"
        ]
    assert gh_row(
        "pricing",
        None,
        case.ids["c1"],
        2,
        success_id(case.repos[cases2.SLUG][0]),
        pinnable={"after"},
    ) == oh.row_of(changes[0])
