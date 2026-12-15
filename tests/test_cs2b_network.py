"""The network, what an import brings in, how git is run, and the agent's language, for the GitHub
and trace sources: CS2.6, CS2.7, CS2.40 and CS2.43.

CS2.6: with every socket call patched to raise, `detect` works, and the GitHub source gives an
intake with its error set and nothing vouched for, never an empty intake. CS2.7: in a fresh
interpreter (`tests/own2_probe.py`), against the fake GitHub on this machine. CS2.40: through a
scripted `git` that records every call (`tests/own_git.py`).

The GitHub source is shown its
deployments at dates counted from the day the suite runs, through `own2c_moved`, and what it
returns is moved back before it is compared.
"""

from __future__ import annotations

import os
import subprocess
import sys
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
from tests.own2_github import Ids, succeeded
from tests.own_helpers import at
from tests.test_cs1_imports import NETWORK_MODULES
from tests.test_cs2_git_calls import assert_names_come_last, given_to_git
from tests.test_cs2_network import NETWORK, files_of, imported_names, top
from tests.test_cs2_surface import agent_repo, python, typescript


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)


# --- CS2.6 ------------------------------------------------------------------------------------------------


def test_cs2_06_the_github_source_with_no_network_is_an_instrument_error_never_an_empty_intake(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        assert len(mv.polled(loaded)) == 3, "the control: with the network, it reports"
        with monkeypatch.context() as patched:
            attempts = oh.no_sockets(patched)
            got = mv.intake(loaded)
    oh.assert_failed(got)
    assert got.refused == () and attempts, "it tried, and was refused"


def test_cs2_06_the_github_source_at_its_default_api_with_no_network_is_an_instrument_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    attempts = oh.no_sockets(monkeypatch)
    oh.assert_failed(mv.intake(o2.github(case.registry)))
    assert attempts


def test_cs2_06_the_detector_works_and_the_trace_source_fails_as_it_always_does_with_every_socket_call_patched_to_raise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = cases2.alias()
    expected = o2.detect(case.observations, **case.settings)
    attempts = oh.no_sockets(monkeypatch)
    assert o2.detect(case.observations, **case.settings) == expected and len(expected.changes) == 3
    oh.assert_failed(oh.intake(o2.trace_source(case.observations, **case.settings)))
    assert attempts == []


# --- CS2.7 ------------------------------------------------------------------------------------------------


def github_probe(
    tmp_path: Path, fake: gh.FakeGitHub, case: cases2.GHCase, **more: Any
) -> dict[str, Any]:
    job = {
        "module": "poisson_graph.git",
        "spec": o2.GITHUB,
        "pins": True,
        "polls": [mv.poll_window()],
        "settings": {
            "repos": case.registry,
            "token_env": gh.TOKEN_ENV,
            "lookback_s": gh.LOOKBACK,
            "api": fake.api,
        },
    }
    seen = o2.probe(tmp_path, job, env={gh.TOKEN_ENV: gh.TOKEN}, **more)
    assert seen["import_error"] is None and seen["load_error"] is None, (
        seen["import_error"],
        seen["load_error"],
    )
    assert [len(r["changes"]) for r in seen["results"]] == [3] and seen["results"][0][
        "error"
    ] is None
    return seen


def trace_probe(tmp_path: Path) -> dict[str, Any]:
    case = cases2.alias()
    settings = {"settle": 2, "environment_when_missing": None, "only": "all"}
    job = {
        "module": "poisson_graph.otel",
        "spec": o2.TRACE,
        "polls": [o2.poll_window()],
        "settings": {"observations": o2.obs_json(case.observations), **settings},
        "detect": {"observations": o2.obs_json(case.observations), **settings},
    }
    seen = o2.probe(tmp_path, job)
    assert seen["import_error"] is None and seen["load_error"] is None, (
        seen["import_error"],
        seen["load_error"],
    )
    assert seen["results"][0]["error"] is not None and not seen["results"][0]["covered"]
    assert len(seen["detected"]) == 3
    return seen


def probed(which: str, tmp_path: Path) -> dict[str, Any]:
    if which == "otel":
        return trace_probe(tmp_path)
    case = cases2.basic(tmp_path / "w")
    with mv.Fake(case.repos) as fake:
        return github_probe(tmp_path, fake, case)


@pytest.mark.parametrize("which", ["github", "otel"])
def test_cs2_07_after_an_import_and_a_call_only_the_standard_library_and_our_own_modules_are_loaded(
    which: str, tmp_path: Path
) -> None:
    seen = probed(which, tmp_path)
    stdlib = set(seen["stdlib"])
    for stage in ("after_import", "after_calls"):
        assert [n for n in seen[stage] if top(n) not in stdlib and top(n) not in o2.OURS] == [], (
            stage
        )
    assert not any(top(n) == "tests" for n in seen["after_calls"])
    expected = {"github": "poisson_graph.git", "otel": "poisson_graph.otel"}[which]
    assert any(top(n) == expected for n in seen["after_import"])


@pytest.mark.parametrize("which", ["github", "otel"])
def test_cs2_07_no_partner_s_module_is_needed_or_looked_for_by_the_github_and_trace_sources(
    which: str, tmp_path: Path
) -> None:
    seen = probed(which, tmp_path)
    assert seen["looked_for"] == []
    partners = ("hub", "datadog", "ddtrace", "sentry", "ldclient", "launchdarkly")
    assert [n for n in seen["after_calls"] if top(n).lower().startswith(partners)] == []


@pytest.mark.parametrize("which", ["github", "otel"])
def test_cs2_07_importing_the_github_or_trace_module_loads_no_network_library(
    which: str, tmp_path: Path
) -> None:
    seen = probed(which, tmp_path)
    assert [n for n in seen["after_import"] if n in NETWORK] == []
    assert (
        "poisson_graph.testing" not in seen["after_calls"]
        and "poisson_graph.sets" not in seen["after_calls"]
    )


def test_cs2_07_the_trace_module_loads_no_network_library_even_once_it_is_used(
    tmp_path: Path,
) -> None:
    seen = trace_probe(tmp_path)
    assert [n for n in seen["after_calls"] if n in NETWORK_MODULES] == []
    assert not any(
        top(n) in ("subprocess", "poisson_graph.git", "poisson_graph.setup")
        for n in seen["after_calls"]
    )


def test_cs2_07_no_file_of_the_trace_module_imports_anything_but_the_standard_library_and_the_core() -> (
    None
):
    o2.OT()
    for path in files_of("poisson_graph.otel"):
        for name in imported_names(path):
            assert top(name) in sys.stdlib_module_names or top(name) == "poisson_graph", (
                f"{path.name} imports {name}"
            )
            assert name not in ("poisson_graph.testing", "poisson_graph.sets"), (
                f"{path.name} imports {name}"
            )
            assert top(name) not in ("socket", "ssl", "http", "urllib", "subprocess"), (
                f"{path.name} imports {name}"
            )


# --- CS2.40 -----------------------------------------------------------------------------------------------


def recorded(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    log = tmp_path / "git.log"
    bin_dir = og.scripted_git(tmp_path / "bin", log=log)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def test_cs2_40_the_github_source_puts_every_commit_after_end_of_options_with_prompts_turned_off(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    r, (c0, c1, c2) = cases2.clone_with(tmp_path, 3)
    short = c1[:12]  # GitHub may name a commit by a short id, which the source asks git to resolve
    log = recorded(monkeypatch, tmp_path)
    ids = Ids()
    with mv.Fake({cases2.SLUG: [succeeded(ids, short, 1), succeeded(ids, c2, 2)]}) as fake:
        loaded = o2.github([cases2.registered(r, cases2.PROD)], fake)
        changes = mv.polled(loaded)
        for change in changes:
            for side in sorted(change.pinnable):
                pu.run_pin(loaded, change=change, side=side)
    assert [(c.before, c.after) for c in changes] == [(None, c1), (c1, c2)]
    calls = og.calls(log)
    assert calls and all(call["prompt"] == "0" for call in calls)
    # A full id is given to git on its standard input, which the scripted git does not record; the
    # short id is an argument, and must come after --end-of-options or --.
    assert assert_names_come_last(calls, [short]) > 0


@pytest.mark.parametrize("bad", ["--upload-pack=touch", "-x", "--output=/tmp/x"])
def test_cs2_40_a_sha_from_github_that_begins_with_a_dash_never_reaches_git(
    bad: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    r, (c0, c1) = cases2.clone_with(tmp_path, 2)
    log = recorded(monkeypatch, tmp_path)
    ids = Ids()
    with mv.Fake({cases2.SLUG: [succeeded(ids, c1, 1), succeeded(ids, bad, 2)]}) as fake:
        oh.assert_failed(mv.intake(o2.github([cases2.registered(r, cases2.PROD)], fake)))
    assert not given_to_git(og.calls(log), bad)


def test_cs2_40_the_github_source_runs_git_as_a_list_of_arguments_with_no_shell(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases2.off_branch(tmp_path)
    made: list[tuple[Any, Any]] = []
    real_init = subprocess.Popen.__init__

    def recording_init(self: Any, *rest: Any, **kwargs: Any) -> None:
        args = kwargs["args"] if "args" in kwargs else rest[0]
        made.append((args, kwargs.get("shell", rest[8] if len(rest) > 8 else False)))
        real_init(self, *rest, **kwargs)

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the adapter went through a shell")

    with mv.Fake(case.repos) as fake:
        monkeypatch.setattr(subprocess.Popen, "__init__", recording_init)
        for name in ("system", "popen"):
            monkeypatch.setattr(os, name, refuse)
        loaded = o2.github(case.registry, fake)
        for change in mv.polled(loaded):
            for side in sorted(change.pinnable):
                pu.run_pin(loaded, change=change, side=side)
    assert made
    for args, shell in made:
        assert not shell and isinstance(args, (list, tuple)), args


# --- CS2.43 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("language", [typescript, python], ids=["typescript", "python"])
def test_cs2_43_the_github_source_imports_parses_and_runs_no_file_of_a_watched_repo(
    language: Any, tmp_path: Path
) -> None:
    sentinel = tmp_path / "a-file-of-the-repo-was-run"
    r, ids = agent_repo(tmp_path, language, sentinel)
    registered = gh.github_entry(
        oh.entry(r, "support-agent", services=[oh.svc("support-agent", deploys="recorded")]),
        "acme/support-agent",
        {"support-agent": {"production": "production"}},
    )
    made = Ids()
    case = cases2.GHCase(
        registry=[registered],
        repos={
            "acme/support-agent": [
                succeeded(made, ids[1], 1),
                succeeded(made, ids[2], 2),
                succeeded(made, ids[4], 3),
            ]
        },
        ids={},
        rows=[],
    )
    with mv.Fake(case.repos) as fake:
        seen = github_probe(
            tmp_path, fake, case, cwd=r.path
        )  # run from inside the agent's own checkout
    assert not any(
        n.split(".")[0] in ("agent", "setup", "conftest", "sitecustomize", "git")
        for n in seen["after_calls"]
    )
    assert (
        all(pin is not None and pin[1] == "commit" for pin in seen["pins"])
        and len(seen["pins"]) == 5
    )
    assert not sentinel.exists()


def test_cs2_43_the_github_source_gives_a_typescript_agent_s_repo_what_it_gives_a_python_one(
    tmp_path: Path,
) -> None:
    answers = {}
    for name, language in (("typescript", typescript), ("python", python)):
        r, ids = agent_repo(tmp_path / name, language, tmp_path / "sentinel")
        registered = gh.github_entry(
            oh.entry(r, "support-agent", services=[oh.svc("support-agent", deploys="recorded")]),
            "acme/support-agent",
            {"support-agent": {"production": "production"}},
        )
        made = Ids()
        with mv.Fake(
            {"acme/support-agent": [succeeded(made, ids[1], 1), succeeded(made, ids[3], 2)]}
        ) as fake:
            changes = mv.polled(o2.github([registered], fake))
        answers[name] = [
            (
                ids.index(c.after),
                None if c.before is None else ids.index(c.before),
                c.effective_at,
                c.pinnable,
                c.sightings[0].id,
            )
            for c in changes
        ]
    assert (
        answers["typescript"]
        == answers["python"]
        == [
            (1, None, at(1), frozenset({"after"}), answers["python"][0][4]),
            (3, 1, at(2), oh.BOTH, answers["python"][1][4]),
        ]
    )
