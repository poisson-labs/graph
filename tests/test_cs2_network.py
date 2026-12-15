"""The network, and what an import brings in: CS2.6 and CS2.7.

CS2.6: with every socket call patched to raise, the branch source and the setup source over repos
that name no remote, the pipeline source in both modes and the command without `--to` all work;
a repo that names a remote which cannot be fetched gives an intake with its error set and nothing
vouched for, never the clone's old state as a good poll. A fetch failure is a remote that is a
path which is not there: git runs as its own process, so a patched socket cannot reach it.

CS2.7: in a fresh interpreter (`tests/own_probe.py`).
"""

from __future__ import annotations

import ast
import importlib.util
import shutil
import sys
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
from tests.own_helpers import (
    SECRET,
    SECRET_ENV,
    at,
    body_of,
    decl,
    deploy,
    entry,
    iso,
    line,
    signed,
    spool_of,
)
from tests.test_cs1_imports import NETWORK_MODULES, top


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


#: The core's list, less the two modules `subprocess` itself loads, which open no connection.
NETWORK = tuple(name for name in NETWORK_MODULES if name not in ("select", "selectors"))
OURS = ("poisson_graph", "poisson_graph.git", "poisson_graph.setup", "poisson_graph.otel")
PROMPT = [decl("support-prompt", "prompt", ["prompts/system.md"])]


# --- CS2.6: with no network ----------------------------------------------------------------------------


def test_cs2_06_the_branch_and_setup_sources_work_with_every_socket_call_patched_to_raise(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    mono, declared = cases.monorepo(tmp_path / "a"), cases.declared(tmp_path / "b")
    assert mono.branch is not None and declared.setup is not None
    attempts = oh.no_sockets(monkeypatch)
    by_branch, by_setup = oh.branch(mono.registry), oh.setup(declared.registry)
    assert oh.rows(oh.polled(by_branch)) == ref.ordered(mono.branch)
    assert oh.rows(oh.polled(by_setup)) == ref.ordered(declared.setup)
    for loaded in (by_branch, by_setup):
        for change in oh.polled(loaded):
            for side in sorted(change.pinnable):
                assert pu.run_pin(loaded, change=change, side=side) is not None
    assert attempts == []


def test_cs2_06_the_pipeline_source_works_in_both_modes_with_every_socket_call_patched_to_raise(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path)
    lines = [
        line(case.ids["c1"][:12], 5, before=case.ids["c0"]),
        line(case.ids["c2"], 6, id="run-2"),
    ]
    monkeypatch.setenv(SECRET_ENV, SECRET)
    attempts = oh.no_sockets(monkeypatch)
    loaded = oh.pipeline(
        case.registry, secret_env=SECRET_ENV, spool=str(spool_of(tmp_path / "spool", deploys=lines))
    )
    body = body_of(*lines)
    assert len(oh.polled(loaded)) == 2 and oh.received(loaded, body) == oh.polled(loaded)
    oh.assert_rejected(pu.run_receive(loaded, headers=signed(body, "another"), body=body))
    assert attempts == []


def test_cs2_06_the_command_without_to_works_with_every_socket_call_patched_to_raise(
    tmp_path: Path,
) -> None:
    case = cases.plain(tmp_path / "w")
    case.repos[0].branch(case.ids["c2"])
    socket_log, out = tmp_path / "sockets.log", tmp_path / "deploys.jsonl"
    done = deploy(
        "--service",
        "pricing",
        "--environment",
        "production",
        "--at",
        iso(at(5)),
        "--before",
        "HEAD~1",
        "--out",
        str(out),
        cwd=case.repos[0].path,
        socket_log=socket_log,
    )
    assert done.returncode == 0, oh.said(done)
    assert oh.the_line(done).after == case.ids["c2"] and out.read_bytes() == done.stdout
    assert not socket_log.exists()


def fetched(tmp_path: Path) -> tuple[og.Repo, og.Repo, dict[str, Any], tuple[str, str, str]]:
    """A real clone of a real repository on this disk, registered with its remote named, that
    already holds one movement of its own. Its log begins at that movement, so every poll of it
    starts there (`oh.FETCHED_SINCE`)."""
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
    return origin, clone, entry(clone, fetch="origin", declared=PROMPT), (c0, c1, c2)


SOURCES = {"branch": oh.branch, "setup": oh.setup}


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_06_a_repo_that_names_a_remote_is_fetched_at_every_poll(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    origin, clone, registered, (c0, c1, c2) = fetched(tmp_path)
    oh.no_sockets(monkeypatch)  # the remote is a folder on this disk
    loaded = SOURCES[which]([registered])
    assert [
        (c.before is not None, c.effective_at) for c in oh.polled(loaded, oh.FETCHED_SINCE)
    ] == [(True, at(1))]
    origin.branch(c2)  # pushed; nobody has fetched the clone
    started = datetime.now(UTC).replace(microsecond=0)
    changes = oh.polled(loaded, oh.FETCHED_SINCE, started + timedelta(hours=1))
    assert len(changes) == 2 and clone.entries()[-1][:2] == (c1, c2), "the poll itself fetched"
    (new,) = [c for c in changes if c.effective_at != at(1)]
    assert (
        started - timedelta(seconds=2)
        <= new.effective_at
        <= datetime.now(UTC) + timedelta(seconds=2)
    )
    if which == "branch":
        assert (new.before, new.after) == (c1, c2)


def remote_removed(origin: og.Repo, clone: og.Repo) -> str:
    shutil.rmtree(origin.path)
    return "origin"


def remote_points_nowhere(origin: og.Repo, clone: og.Repo) -> str:
    clone.git("remote", "set-url", "origin", str(origin.path.parent / "no-such-remote"))
    return "origin"


def remote_not_named_in_the_clone(origin: og.Repo, clone: og.Repo) -> str:
    return "upstream"


FETCH_FAILURES = {
    "the-remote-was-removed": remote_removed,
    "the-remote-is-a-path-that-is-not-there": remote_points_nowhere,
    "the-clone-has-no-such-remote": remote_not_named_in_the_clone,
}


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize("failure", sorted(FETCH_FAILURES))
def test_cs2_06_a_fetch_that_fails_is_an_instrument_error_never_the_clone_s_old_state_as_a_good_poll(
    failure: str,
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    origin, clone, registered, _ = fetched(tmp_path)
    oh.no_sockets(monkeypatch)
    # With no remote named, the clone as it stands holds a change in the interval.
    assert len(oh.polled(SOURCES[which]([{**registered, "fetch": None}]), oh.FETCHED_SINCE)) == 1
    remote = FETCH_FAILURES[failure](origin, clone)
    got = oh.intake(SOURCES[which]([{**registered, "fetch": remote}]), oh.FETCHED_SINCE)
    oh.assert_failed(got)
    assert got.refused == ()
    assert len(clone.entries()) == 1, "the clone still holds its old state"


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_06_one_repo_whose_fetch_fails_fails_the_poll_for_the_repos_that_need_none(
    which: str, tmp_path: Path
) -> None:
    origin, clone, registered, _ = fetched(tmp_path / "remote")
    # The other repo declares a node of its own name: one node declared in two repos is refused.
    registered = {
        **registered,
        "declared": [decl("pricing-prompt", "prompt", ["prompts/system.md"])],
    }
    local = cases.declared(tmp_path / "local")
    assert len(oh.polled(SOURCES[which](local.registry))) > 0
    both = SOURCES[which]([*local.registry, registered])
    assert len(oh.polled(both, oh.FETCHED_SINCE)) > 0, (
        "with the remote there, the two repos are polled together"
    )
    shutil.rmtree(origin.path)
    oh.assert_failed(oh.intake(both, oh.FETCHED_SINCE))


# --- CS2.7: what an import brings in -------------------------------------------------------------------


def probed(which: str, tmp_path: Path) -> dict[str, Any]:
    case = cases.marked(tmp_path / "w")
    lines = [line(case.ids["c1"][:12], 1, service="agent", before=case.ids["c0"])]
    body = body_of(*lines)
    spec, settings, calls = {
        "branch": (oh.BRANCH, {}, [oh.poll_call()]),
        "setup": (oh.SETUP_SOURCE, {}, [oh.poll_call()]),
        "pipeline": (
            oh.PIPELINE,
            {"secret_env": SECRET_ENV, "spool": str(spool_of(tmp_path / "spool", deploys=lines))},
            [oh.poll_call(), oh.receive_call(body, signed(body))],
        ),
    }[which]
    seen = oh.probe(
        tmp_path,
        spec,
        {"repos": case.registry, **settings},
        calls,
        env={SECRET_ENV: SECRET},
        pins=True,
    )
    assert seen["import_error"] is None, seen["import_error"]
    assert seen["load_error"] is None, seen["load_error"]
    assert all(result["error"] is None and result["changes"] for result in seen["results"]), seen[
        "results"
    ]
    return seen


@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_07_after_an_import_and_a_call_only_the_standard_library_and_our_own_modules_are_loaded(
    which: str, tmp_path: Path
) -> None:
    seen = probed(which, tmp_path)
    stdlib = set(seen["stdlib"])
    for stage in ("after_import", "after_calls"):
        strangers = [
            name for name in seen[stage] if top(name) not in stdlib and top(name) not in OURS
        ]
        assert strangers == [], stage
    assert any(
        top(name) in ("poisson_graph.git", "poisson_graph.setup") for name in seen["after_import"]
    )
    assert not any(top(name) == "tests" for name in seen["after_calls"])


@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_07_no_partner_s_module_is_needed_or_looked_for(which: str, tmp_path: Path) -> None:
    seen = probed(which, tmp_path)
    assert seen["looked_for"] == []
    partners = ("hub", "datadog", "ddtrace", "sentry", "ldclient", "launchdarkly")
    assert [name for name in seen["after_calls"] if top(name).lower().startswith(partners)] == []


@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_07_importing_a_module_loads_no_network_library(which: str, tmp_path: Path) -> None:
    seen = probed(which, tmp_path)
    assert [name for name in seen["after_import"] if name in NETWORK] == []


@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_07_importing_a_module_loads_neither_the_kit_nor_change_sets(
    which: str, tmp_path: Path
) -> None:
    seen = probed(which, tmp_path)
    assert (
        "poisson_graph.testing" not in seen["after_calls"]
        and "poisson_graph.sets" not in seen["after_calls"]
    )


def files_of(module: str) -> list[Path]:
    found = importlib.util.find_spec(module)
    assert found is not None and found.origin is not None, f"{module} is not there to be read"
    origin = Path(found.origin)
    return sorted(origin.parent.rglob("*.py")) if origin.name == "__init__.py" else [origin]


def imported_names(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module)
    return names


@pytest.mark.parametrize("module", ["poisson_graph.git", "poisson_graph.setup"])
def test_cs2_07_no_file_of_a_module_imports_anything_but_the_standard_library_and_what_is_allowed(
    module: str,
) -> None:
    allowed = {
        "poisson_graph.git": ("poisson_graph", "poisson_graph.git"),
        "poisson_graph.setup": ("poisson_graph", "poisson_graph.git", "poisson_graph.setup"),
    }[module]
    for path in files_of(module):
        for name in imported_names(path):
            assert top(name) in sys.stdlib_module_names or top(name) in allowed, (
                f"{path.name} imports {name}"
            )
            assert name not in ("poisson_graph.testing", "poisson_graph.sets"), (
                f"{path.name} imports {name}"
            )
