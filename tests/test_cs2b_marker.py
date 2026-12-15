"""The marker test of the GitHub and trace sources: CS2.2 and CS2.39 for the GitHub source and for
the trace source and its detector.

GitHub: a marker is planted in the token, the repository's `owner/name`, a GitHub environment's
name, the API's path, every field of a deployment and of a status that is not a version (its
description, payload, creator, ref, task, target, log and environment URLs), what GitHub says when
it fails and the headers it answers with, the clone's path, every commit's message and author, and
what a scripted `git` writes to its error stream. Traces: in a service name, a version, an
environment, a request model and a response model that are not identifiers, and in names an
OpenTelemetry SDK writes for want of one. No marker may appear in `to_json` of any change, in any
`Pin`, in `to_json(public(c))`, in any log record at any level, in the text of any exception (with
everything chained beneath it), or in anything printed.

The GitHub source is shown its
deployments at dates counted from the day the suite runs, through `own2c_moved`, and what it
returns is moved back before it is compared.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_moved as mv
from tests import own_git as og
from tests import own_helpers as oh
from tests.own2_github import Fault, Ids, deployed
from tests.own_git import Spec
from tests.own_helpers import at, entry, svc


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


M = {
    "token": "MARK7GITHUBTOKEN7Q",
    "owner": "acme-MARK7OWNER7Q",
    "environment": "prod-MARK7GHENV7Q",
    "api": "MARK7APIPATH7Q",
    "description": "MARK7DESCRIPTION7Q",
    "payload": "MARK7PAYLOAD7Q",
    "creator": "MARK7CREATOR7Q",
    "ref": "MARK7REF7Q",
    "task": "deploy:MARK7TASK7Q",
    "target": "MARK7TARGET7Q",
    "log": "MARK7LOG7Q",
    "envurl": "MARK7ENVURL7Q",
    "status": "MARK7STATUSTEXT7Q",
    "path": "MARK7CLONEPATH7Q",
    "message": "MARK7MESSAGE7Q",
    "author": "MARK7AUTHOR7Q",
    "email": "MARK7EMAIL7Q",
    "error": "MARK7ERRORBODY7Q",
    "header": "MARK7HEADER7Q",
    "stderr": "MARK7GITSTDERR7Q",
}


def marked_github(
    tmp_path: Path,
) -> tuple[dict[str, Any], dict[str, list[gh.Deployment]], list[str]]:
    r = og.Repo(tmp_path / f"clones-{M['path']}" / "pricing-service")
    c0, c1, c2 = r.commits(
        [
            Spec(
                {"app.py": f"{n}\n"},
                parent=None if n == 0 else n - 1,
                message=f"{M['message']} {n}",
                author=M["author"],
                email=f"{M['email']}@example.invalid",
            )
            for n in range(3)
        ]
    )
    r.move(c0, at(-20))
    slug = f"{M['owner']}/pricing-service"
    registered = gh.github_entry(
        entry(r, "pricing-service", services=[svc("pricing", deploys="recorded")]),
        slug,
        {"pricing": {M["environment"]: "production"}},
    )
    ids = Ids()

    def made(sha: str, minutes: float) -> gh.Deployment:
        d = deployed(
            ids,
            sha,
            environment=M["environment"],
            created=at(minutes - 0.5),
            ref=f"{M['ref']}/main",
            task=M["task"],
            description=M["description"],
            creator=M["creator"],
            payload={"note": M["payload"], "nested": [M["payload"]]},
            states=[("pending", at(minutes - 0.5)), ("success", at(minutes))],
        )
        for s in d.statuses:
            s.description, s.creator = M["status"], M["creator"]
            s.target_url, s.log_url = (
                f"https://ci.example.invalid/{M['target']}",
                f"https://ci.example.invalid/{M['log']}",
            )
            s.environment_url = f"https://app.example.invalid/{M['envurl']}"
        return d

    return registered, {slug: [made(c1, 1), made(c2, 2)]}, [c0, c1, c2]


def marked_fake(
    repos: dict[str, list[gh.Deployment]], faults: list[Fault] | None = None
) -> gh.FakeGitHub:
    return mv.Fake(repos, token=M["token"], prefix=f"/{M['api']}/api/v3", faults=faults or [])


def everything(loaded: Any, changes: tuple[Any, ...]) -> str:
    pins = [pu.run_pin(loaded, change=c, side=side) for c in changes for side in sorted(c.pinnable)]
    return oh.emitted_by(changes, pins, [repr(pin) for pin in pins])


def failure_text(got: Any) -> str:
    assert got.error is not None and got.changes == ()
    return "\n".join([h.everything_in(got), repr(got), oh.raised_text(got.error)])


# --- CS2.2: what the GitHub source emits ---------------------------------------------------------------------


def test_cs2_02_no_marker_is_in_anything_the_github_source_emits_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, M["token"])
    registered, repos, (c0, c1, c2) = marked_github(tmp_path)
    with marked_fake(repos) as fake, oh.all_logs(monkeypatch) as logs:
        loaded = o2.github([registered], fake)
        changes = mv.polled(loaded)
        text = everything(loaded, changes) + h.everything_in(mv.intake(loaded)) + repr(loaded.info)
    assert [(c.before, c.after, c.environment) for c in changes] == [
        (None, c1, "production"),
        (c1, c2, "production"),
    ]
    assert all(r.authorization.endswith(M["token"]) for r in fake.asked()), (
        "the token was sent, and only to GitHub"
    )
    oh.assert_no_marker(M.values(), text, logs.text(), *capfd.readouterr())


# --- CS2.39, CS2.2: what a GitHub failure says ----------------------------------------------------------------

FAILURES = {
    "a-500-with-a-marked-body": [
        Fault(
            where="deployments",
            status=500,
            body={"message": M["error"]},
            headers={"x-github-request-id": M["header"]},
        )
    ],
    "a-rate-limit-with-a-marked-body": [
        Fault(
            where="deployments",
            status=403,
            body={"message": M["error"]},
            headers={"x-ratelimit-remaining": "0", "x-github-request-id": M["header"]},
        )
    ],
    "statuses-with-a-marked-body": [
        Fault(where="statuses", status=502, body={"message": M["error"], "url": M["api"]})
    ],
    "a-dropped-connection": [Fault(where="statuses", close=True)],
    "an-answer-that-is-not-a-list": [
        Fault(where="deployments", status=200, body={"message": M["error"], "data": [M["payload"]]})
    ],
}


@pytest.mark.parametrize("failure", sorted(FAILURES))
def test_cs2_39_a_github_failure_shows_no_url_no_token_no_body_and_nothing_github_said(
    failure: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, M["token"])
    registered, repos, _ = marked_github(tmp_path)
    with marked_fake(repos, FAILURES[failure]) as fake, oh.all_logs(monkeypatch) as logs:
        got = mv.intake(o2.github([registered], fake))
    oh.assert_no_marker(M.values(), failure_text(got), logs.text(), *capfd.readouterr())


@pytest.mark.parametrize(
    "failure", ["a-port-nothing-listens-on", "a-wrong-token", "an-unknown-repository", "no-token"]
)
def test_cs2_39_a_github_source_that_cannot_reach_or_be_let_in_shows_nothing_marked(
    failure: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, M["token"])
    registered, repos, _ = marked_github(tmp_path)
    with marked_fake(repos) as fake, oh.all_logs(monkeypatch) as logs:
        api = fake.api
        if failure == "a-port-nothing-listens-on":
            api = oh.closed_port_url().rsplit("/", 1)[0] + f"/{M['api']}/api/v3"
        elif failure == "a-wrong-token":
            fake.token = "another-token"
        elif failure == "an-unknown-repository":
            fake.repos = {}
        else:
            monkeypatch.delenv(gh.TOKEN_ENV)
        got = mv.intake(o2.github([registered], api=api))
    oh.assert_no_marker(M.values(), failure_text(got), logs.text(), *capfd.readouterr())


def test_cs2_39_nothing_git_writes_to_its_error_stream_reaches_what_the_github_source_emits(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, M["token"])
    registered, repos, _ = marked_github(tmp_path)
    bin_dir = og.scripted_git(
        tmp_path / "bin", log=tmp_path / "git.log", mode="noisy", marker=M["stderr"]
    )
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    with marked_fake(repos) as fake, oh.all_logs(monkeypatch) as logs:
        loaded = o2.github([registered], fake)
        changes = mv.polled(loaded)
        text = everything(loaded, changes)
    assert og.calls(tmp_path / "git.log"), "the source asked git which commits the clone holds"
    oh.assert_no_marker(M.values(), text, logs.text(), *capfd.readouterr())


def test_cs2_39_a_registry_refused_by_the_github_source_shows_no_path_and_no_slug(
    tmp_path: Path,
) -> None:
    registered, _, _ = marked_github(tmp_path)
    for wrong in (
        {**registered, "github": f"{M['owner']}/pricing service"},
        {**registered, "fetch": None, "watch": [{"ref": "main", "environment": "production"}]},
    ):
        with pytest.raises(ValueError) as refused:
            oh.G().GitHubSource(repos=[wrong], token_env=gh.TOKEN_ENV, lookback_s=60)
        oh.assert_no_marker(M.values(), oh.raised_text(refused.value))


# --- the trace source and its detector -------------------------------------------------------------------------

T = {
    "name": "MARK7SERVICE7Q api",
    "version": "MARK7VERSION7Q release",
    "environment": "MARK7ENV7Q west",
    "request": "MARK7REQUEST7Q model",
    "response": "MARK7RESPONSE7Q snapshot",
    "unknown": "unknown_service:MARK7UNKNOWN7Q",
    "long": "MARK7LONG7Q" + "x" * 300,
    "unversioned": "MARK7UNVERSIONED7Q",
}


TRACE_MARKERS = sorted({m for v in T.values() for m in re.findall(r"MARK7[A-Z]+7Q", v)})


def marked_observations() -> list[Any]:
    return [
        o2.svc_obs(0, T["name"], "v1", T["environment"]),
        o2.svc_obs(1, T["name"], T["version"], T["environment"]),
        o2.svc_obs(2, "pricing", "v1"),
        o2.svc_obs(3, "pricing", T["long"]),
        o2.model_obs(4, T["request"], "snap-1"),
        o2.model_obs(5, T["request"], T["response"]),
        o2.svc_obs(6, T["unknown"], T["version"]),
        o2.svc_obs(7, None, T["version"]),
        o2.svc_obs(8, T["unversioned"], None),
    ]


def test_cs2_02_no_marker_is_in_anything_the_detector_emits_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    obs = marked_observations()
    loaded = o2.trace_source(obs, settle=1)
    with oh.all_logs(monkeypatch) as logs:
        result = o2.detect(obs, settle=1)
        pins = [
            pu.run_pin(loaded, change=c, side=side)
            for c in result.changes
            for side in sorted(c.pinnable)
        ]
    assert (
        len(result.changes) == 3
        and len(pins) == 2
        and (result.unnamed, result.unversioned) == (2, 1)
    )
    assert all(c.service.startswith("sha256:") or c.service == "pricing" for c in result.changes)
    oh.assert_no_marker(
        TRACE_MARKERS,
        oh.emitted_by(result.changes, pins, repr(result)),
        logs.text(),
        *capfd.readouterr(),
    )


def test_cs2_39_the_trace_source_s_failed_poll_shows_nothing_it_was_given(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    loaded = o2.trace_source(marked_observations(), settle=1, names={T["unversioned"]: "named"})
    with oh.all_logs(monkeypatch) as logs:
        got = oh.intake(loaded)
    oh.assert_no_marker(
        TRACE_MARKERS, failure_text(got), logs.text(), *capfd.readouterr(), repr(loaded.info)
    )


def test_cs2_39_a_trace_setting_refused_shows_no_name_it_was_given() -> None:
    for wrong in (
        {"names": {T["name"]: T["name"]}},
        {"environment_when_missing": T["environment"]},
        {"only": T["name"]},
    ):
        with pytest.raises((ValueError, TypeError)) as refused:
            oh.source_class(o2.TRACE)(
                observations=[], settle=1, environment_when_missing=None, only="all", **wrong
            )
        oh.assert_no_marker(TRACE_MARKERS, oh.raised_text(refused.value))
