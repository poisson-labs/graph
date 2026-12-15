"""The oracle and the fixtures of the GitHub and trace tests, held to themselves. None of these needs the
adapter, so they pass before it is built:

- the slow reference (`tests/own2_reference.py`) gives what every hand-written case
  (`tests/own2_cases.py`) states;
- the fake GitHub (`tests/own2_github.py`) answers as GitHub's documentation says GitHub answers;
- the reftable fixtures (`tests/own2_reftable.py`) make real reftable repositories, whose logs are
  the logs the files-format twins hold, read by a reader held to git's own trace;
- the generated histories hold every case they must (`tests/own2_strategies.py`).
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from hypothesis import find, settings

from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_reference as ref2
from tests import own2_reftable as rt
from tests import own2_strategies as gen2
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_git import Spec
from tests.own_helpers import at


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


# --- the reference against the hand-written cases --------------------------------------------------


@pytest.mark.parametrize("name", sorted(cases2.GH_CASES))
def test_the_github_reference_gives_what_each_hand_written_case_states(
    name: str, tmp_path: Path
) -> None:
    case = cases2.GH_CASES[name](tmp_path)
    assert ref2.github_rows(case.model()) == ref.ordered(case.rows)


@pytest.mark.parametrize("name", sorted(cases2.TRACE_CASES))
def test_the_trace_reference_gives_what_each_hand_written_case_states(name: str) -> None:
    case = cases2.TRACE_CASES[name]()
    found = ref2.detect(
        case.observations, **{"environment_when_missing": None, "only": "all", **case.settings}
    )
    assert list(found.rows) == ref2.ordered(case.rows)
    assert (found.unnamed, found.unversioned, found.no_environment) == (
        case.unnamed,
        case.unversioned,
        case.no_environment,
    )


def test_the_trace_reference_s_counts_and_nodes_are_what_the_rules_give() -> None:
    # One observation of each kind, each counted in one count at most.
    obs = [
        ref2.Obs(at=at(0), service_name=None, environment=None),  # nameless first: unnamed
        ref2.Obs(
            at=at(1), service_name="a", environment=None, service_version="v1"
        ),  # no environment
        ref2.Obs(at=at(2), service_name="a", environment="production"),  # unversioned
        ref2.Obs(
            at=at(3),
            service_name="a",
            environment="production",
            request_model="m",
            response_model="r",
        ),  # a pair
    ]
    found = ref2.detect(obs, settle=1, environment_when_missing=None, only="all")
    assert (found.unnamed, found.no_environment, found.unversioned, found.rows) == (1, 1, 1, ())


def test_the_github_reference_resolves_a_short_sha_only_to_one_commit_the_clone_holds() -> None:
    repo = ref2.GitHubRepo(
        name="r",
        slug="a/r",
        services=(),
        deployments=(),
        readable=frozenset({"ab" + "1" * 38, "ab" + "2" * 38}),
        known=("ab" + "1" * 38, "ab" + "2" * 38),
    )
    assert ref2.resolved("ab11", repo) == "ab" + "1" * 38
    assert ref2.resolved("ab" + "3" * 38, repo) == "ab" + "3" * 38, "a full id is taken as given"
    for bad in ("ab", "abc", "zz11", "AB11", "-ab11", "AB" + "1" * 38):
        with pytest.raises(ref2.Fails):
            ref2.resolved(bad, repo)


# --- the fake GitHub, against GitHub's documentation ----------------------------------------------


def get(
    url: str, token: str | None = gh.TOKEN, agent: str | None = "poisson-graph-tests"
) -> tuple[int, Any, dict[str, str]]:
    request = urllib.request.Request(url)
    if token is not None:
        request.add_header("Authorization", f"Bearer {token}")
    if agent is not None:
        request.add_header("User-Agent", agent)
    else:
        request.remove_header("User-agent")
    opener = urllib.request.build_opener()
    opener.addheaders = []
    try:
        with opener.open(request, timeout=30) as answer:
            return (
                answer.status,
                json.loads(answer.read()),
                {k.lower(): v for k, v in answer.headers.items()},
            )
    except urllib.error.HTTPError as failed:
        return (
            failed.code,
            json.loads(failed.read() or b"null"),
            {k.lower(): v for k, v in failed.headers.items()},
        )


DEPLOYMENT_KEYS = {
    "url",
    "id",
    "node_id",
    "sha",
    "ref",
    "task",
    "payload",
    "original_environment",
    "environment",
    "description",
    "creator",
    "created_at",
    "updated_at",
    "statuses_url",
    "repository_url",
    "transient_environment",
    "production_environment",
    "performed_via_github_app",
}
STATUS_KEYS = {
    "url",
    "id",
    "node_id",
    "state",
    "creator",
    "description",
    "environment",
    "target_url",
    "created_at",
    "updated_at",
    "deployment_url",
    "repository_url",
    "environment_url",
    "log_url",
    "performed_via_github_app",
}
USER_KEYS = {  # a "simple user", less `starred_at`, which GitHub writes only when listing who starred
    "name",
    "email",
    "login",
    "id",
    "node_id",
    "avatar_url",
    "gravatar_id",
    "url",
    "html_url",
    "followers_url",
    "following_url",
    "gists_url",
    "starred_url",
    "subscriptions_url",
    "organizations_url",
    "repos_url",
    "events_url",
    "received_events_url",
    "type",
    "site_admin",
    "user_view_type",
}


def test_the_fake_answers_with_the_documented_shapes_newest_first(tmp_path: Path) -> None:
    case = cases2.basic(tmp_path)
    with gh.FakeGitHub(case.repos) as fake:
        status, deployments, headers = get(f"{fake.api}/repos/{cases2.SLUG}/deployments")
        assert status == 200 and headers["content-type"].startswith("application/json")
        assert {
            "x-ratelimit-limit",
            "x-ratelimit-remaining",
            "x-ratelimit-reset",
            "x-ratelimit-used",
            "x-ratelimit-resource",
        } <= set(headers)
        assert [set(d) for d in deployments] == [DEPLOYMENT_KEYS] * 4
        assert [set(d["creator"]) for d in deployments] == [USER_KEYS] * 4
        assert [d["created_at"] for d in deployments] == sorted(
            (d["created_at"] for d in deployments), reverse=True
        )
        assert all(
            d["created_at"].endswith("Z") and len(d["created_at"]) == 20 for d in deployments
        )
        first = deployments[-1]
        status, statuses, _ = get(first["statuses_url"])
        assert status == 200 and [set(s) for s in statuses] == [STATUS_KEYS] * 4
        assert [set(s["creator"]) for s in statuses] == [USER_KEYS] * 4
        assert [s["state"] for s in statuses] == ["inactive", "success", "in_progress", "pending"]
        assert [s["id"] for s in statuses] == sorted((s["id"] for s in statuses), reverse=True)
        assert (
            get(f"{fake.api}/repos/{cases2.SLUG}/deployments?environment=staging")[1][0][
                "environment"
            ]
            == "staging"
        )
        assert (
            get(f"{fake.api}/repos/{cases2.SLUG}/deployments/{first['id']}")[1]["sha"]
            == first["sha"]
        )


def test_the_fake_pages_as_github_does_and_its_link_header_names_the_next_page(
    tmp_path: Path,
) -> None:
    case = cases2.many(tmp_path)
    with gh.FakeGitHub(case.repos) as fake:
        url: str | None = f"{fake.api}/repos/{cases2.SLUG}/deployments"
        seen: list[int] = []
        sizes = []
        while url:
            status, page, headers = get(url)
            assert status == 200
            sizes.append(len(page))
            seen += [d["id"] for d in page]
            links = dict(
                reversed(part.split("; ")) for part in headers.get("link", "").split(", ") if part
            )
            url = links.get('rel="next"', "").strip("<>") or None
            if url:
                assert "/repositories/" in url, (
                    "GitHub writes the repository's number in a Link header"
                )
        assert sizes == [30, 30, 30, 30, 11] and len(set(seen)) == 131
        assert len(get(f"{fake.api}/repos/{cases2.SLUG}/deployments?per_page=500")[1]) == 100, (
            "at most 100 a page"
        )
        last = case.repos[cases2.SLUG][-1]
        statuses = get(
            f"{fake.api}/repos/{cases2.SLUG}/deployments/{last.id}/statuses?per_page=100&page=2"
        )[1]
        assert [s["state"] for s in statuses][-2:] == ["success", "pending"] and len(statuses) == 20


def test_the_fake_asks_for_a_token_and_a_user_agent_and_knows_only_its_repositories(
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    with gh.FakeGitHub(case.repos) as fake:
        # GitHub: with no token, "404 Not Found or 403 Forbidden", and 404 for a private repository
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments", token=None)[0] == 404
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments", token="another")[0] == 401
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments", agent=None)[0] == 403
        assert get(f"{fake.api}/repos/acme/elsewhere/deployments")[0] == 404
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments/1/statuses")[0] == 404


def test_the_fake_fails_the_request_it_is_told_to_and_no_other(tmp_path: Path) -> None:
    case = cases2.many(tmp_path)
    faults = [
        gh.Fault(where="deployments", page=2, status=502),
        gh.Fault(
            where="statuses",
            status=403,
            times=1,
            headers={"x-ratelimit-remaining": "0"},
            body={"message": "API rate limit exceeded"},
        ),
    ]
    with gh.FakeGitHub(case.repos, faults=faults, prefix="/api/v3") as fake:
        assert fake.api.endswith("/api/v3")
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments")[0] == 200
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments?page=2")[0] == 502
        one = case.repos[cases2.SLUG][0].id
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments/{one}/statuses")[0] == 403
        assert get(f"{fake.api}/repos/{cases2.SLUG}/deployments/{one}/statuses")[0] == 200
        assert get(f"{fake.root}/repos/{cases2.SLUG}/deployments")[0] == 404, (
            "nothing is served outside the prefix"
        )
    with gh.FakeGitHub(case.repos, faults=[gh.Fault(where="deployments", close=True)]) as fake:
        with pytest.raises((urllib.error.URLError, ConnectionError, OSError)):
            get(f"{fake.api}/repos/{cases2.SLUG}/deployments")


# --- the reftable fixtures -------------------------------------------------------------------------


def test_reftable_this_machine_s_git_makes_reftable_repositories(tmp_path: Path) -> None:
    rt.needs_reftable_git()
    assert rt.makes_reftable(tmp_path / "probe")
    assert not (tmp_path / "probe" / ".git" / "logs").exists()


def _logs(path: Path, ref_name: str = og.WATCHED) -> list[og.ref_entry]:
    return rt.entries(path / ".git", ref_name)


def test_reftable_the_fixture_s_reader_reads_what_git_s_own_trace_shows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with rt.reftable_git(monkeypatch):
        r = og.Repo(tmp_path / "r")
        ids = r.commits([Spec({"a": f"{n}\n"}, parent=None if n == 0 else n - 1) for n in range(5)])
        r.move(ids[0], at(0))
        for minute, tip in enumerate((ids[1], ids[2], ids[1], ids[3], ids[4]), start=1):
            r.move(tip, at(minute))
        assert rt.is_reftable(r.path)
        assert _logs(r.path) == rt.traced(r.path, og.WATCHED) and len(_logs(r.path)) == 6
        r.forget(at(2))
        assert _logs(r.path) == rt.traced(r.path, og.WATCHED) and len(_logs(r.path)) == 5
        r.expire(at(3))
        assert _logs(r.path) == rt.traced(r.path, og.WATCHED) and [e[2] for e in _logs(r.path)] == [
            at(3),
            at(4),
            at(5),
        ]
        r.git("reflog", "expire", "--rewrite", f"--expire={int(at(4).timestamp())}", og.WATCHED)
        assert _logs(r.path) == rt.traced(r.path, og.WATCHED)
        r.empty()
        assert _logs(r.path) == rt.traced(r.path, og.WATCHED) == []


@pytest.mark.parametrize("name", sorted(set(cases.CASES) - {"equal_tips"}))
def test_reftable_each_hand_written_case_made_in_a_reftable_holds_the_log_its_files_twin_holds(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    files = cases.CASES[name](tmp_path / "files")
    with rt.reftable_git(monkeypatch):
        table = cases.CASES[name](tmp_path / "reftable")
        assert all(rt.is_reftable(r.path) for r in table.repos)
        assert not any((r.dot_git / "logs").exists() for r in table.repos)
        assert table.ids == files.ids, "the same commits"
        for twin, original, registered in zip(table.repos, files.repos, table.registry):
            for watched in registered["watch"]:
                assert twin.entries(watched["ref"]) == original.entries(watched["ref"]) != []
                if not twin.gone():  # git's own walk of a log stops at a commit it cannot read
                    assert twin.entries(watched["ref"]) == rt.traced(twin.path, watched["ref"])
            assert twin.gone() == original.gone()
        assert [m.entries for m in table.models()] == [m.entries for m in files.models()]


def test_reftable_an_entry_whose_two_tips_are_equal_cannot_be_made_in_a_reftable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Why `equal_tips` has no reftable twin: git writes no such entry in either format, and a
    # reftable cannot be edited by hand the way a log file can.
    with rt.reftable_git(monkeypatch):
        r = og.Repo(tmp_path / "r")
        c0 = r.commit({"a": "0\n"})
        r.move(c0, at(0))
        r.git("update-ref", "--create-reflog", "-m", "same", og.WATCHED, c0, when=at(1))
        r.git(
            "update-ref",
            "--stdin",
            "-m",
            "same",
            data=f"update {og.WATCHED} {c0} {c0}\n".encode(),
            when=at(2),
        )
        assert [e[2] for e in r.entries()] == [at(0)]


def test_reftable_git_s_own_migration_keeps_every_entry_and_may_lose_its_earlier_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Why the fixtures never make a reftable by migrating a files-format repository: git 2.48's
    # `git refs migrate` writes every entry with no earlier commit. A later git keeps them; the
    # fixtures need no change either way.
    rt.files_only(monkeypatch)
    case = cases.plain(tmp_path)
    r = case.repos[0]
    before = r.entries()
    assert [e[0] for e in before] == [None, case.ids["c0"], case.ids["c1"]]
    r.git("refs", "migrate", "--ref-format=reftable", ok=False)
    if not rt.is_reftable(r.path):
        pytest.skip("this machine's git has no `git refs migrate`")
    after = rt.entries(r.dot_git, og.WATCHED)
    assert [(e[1], e[2]) for e in after] == [(e[1], e[2]) for e in before]
    earlier = [e[0] for e in after]
    assert earlier in ([None, None, None], [e[0] for e in before]), (
        "git 2.48 migrates every entry as a creation; a later git keeps each earlier commit"
    )


def test_reftable_a_reftable_clone_keeps_a_creation_entry_for_its_remote_branch_and_a_files_one_does_not(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def made(root: Path) -> tuple[og.Repo, list[str]]:
        origin = og.Repo(root / "origin")
        c0, c1 = origin.commits([Spec({"a": "0\n"}), Spec({"a": "1\n"}, parent=0)])
        origin.branch(c0)
        clone = og.clone(origin, root / "clone")
        origin.branch(c1)
        clone.fetch(at(1))
        return clone, [c0, c1]

    rt.files_only(monkeypatch)
    files, (c0, c1) = made(tmp_path / "files")
    assert files.entries() == [(c0, c1, at(1))]
    with rt.reftable_git(monkeypatch, when=at(0)):
        table, ids = made(tmp_path / "reftable")
        assert rt.is_reftable(table.path) and ids == [c0, c1]
        assert (
            table.entries()
            == [(None, c0, at(0)), (c0, c1, at(1))]
            == rt.traced(table.path, og.WATCHED)
        )


def test_reftable_git_s_rewrite_option_keeps_the_oldest_entry_s_earlier_commit_in_a_reftable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # In the files format `git reflog expire --rewrite` leaves the oldest entry with no earlier
    # commit (`test_git_s_own_expiry_leaves_the_oldest_entry_its_earlier_tip_and_its_rewrite_option_does_not`).
    # In a reftable it keeps it.
    with rt.reftable_git(monkeypatch):
        r = og.Repo(tmp_path / "r")
        c0, c1, c2 = r.commits(
            [Spec({"a": "0\n"}), Spec({"a": "1\n"}, parent=0), Spec({"a": "2\n"}, parent=1)]
        )
        r.move(c0, at(0))
        r.move(c1, at(1))
        r.move(c2, at(2))
        r.git(
            "reflog",
            "expire",
            "--rewrite",
            f"--expire={int(at(1).timestamp())}",
            f"--expire-unreachable={int(at(1).timestamp())}",
            og.WATCHED,
        )
        assert r.entries() == [(c0, c1, at(1)), (c1, c2, at(2))] == rt.traced(r.path, og.WATCHED)


def test_reftable_the_fixtures_make_the_files_format_when_told_to_whatever_git_would_choose(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r = og.Repo(tmp_path / "r")
    assert not rt.is_reftable(r.path)
    assert not (r.dot_git / "reftable").exists()
    if rt.git_version() >= (2, 44):  # the first git that can say which format a repository is in
        done = subprocess.run(
            [og.REAL_GIT, "rev-parse", "--show-ref-format"],
            cwd=r.path,
            env=og.environment(),
            capture_output=True,
            check=False,
        )
        assert done.stdout.decode().strip() == "files"


# --- the generated histories hold every case ---------------------------------------------------------


@pytest.mark.parametrize("case", sorted(gen2.GH_CASES))
def test_the_generated_deployments_hold_every_case(case: str) -> None:
    found = find(
        gen2.gh_worlds(),
        gen2.GH_CASES[case],
        settings=settings(max_examples=5000, database=None, derandomize=True, deadline=None),
    )
    assert gen2.GH_CASES[case](found)


@pytest.mark.parametrize("case", sorted(gen2.TRACE_CASES))
def test_the_generated_observations_hold_every_case(case: str) -> None:
    found = find(
        gen2.trace_worlds(),
        gen2.TRACE_CASES[case],
        settings=settings(max_examples=5000, database=None, derandomize=True, deadline=None),
    )
    assert gen2.TRACE_CASES[case](found)


def test_the_generated_deployments_are_built_and_read_by_the_reference(tmp_path: Path) -> None:
    import random

    chooser = random.Random(7)
    for n in range(6):
        planned = [
            gen2.Planned(
                repo=chooser.randrange(2),
                environment=chooser.choice(gen2.GH_ENVIRONMENTS),
                commit=chooser.randrange(gen2.POOL),
                created=chooser.randrange(17),
                statuses=tuple(
                    sorted(
                        ((chooser.choice(gen2.STATE_POOL), chooser.randrange(7)) for _ in range(3)),
                        key=lambda s: s[1],
                    )
                ),
            )
            for _ in range(10)
        ]
        built = gen2.gh_build(gen2.GHWorld(deployments=tuple(planned)), tmp_path / str(n))
        rows = ref2.github_rows(built.model())
        assert all(r["source"] == "github" and r["before"] != r["after"] for r in rows)
