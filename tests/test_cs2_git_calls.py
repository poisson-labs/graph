"""How git is run: CS2.40.

Every call the adapter makes to `git` is recorded by a scripted `git` put first on the search path
of a fresh interpreter (`own_git.scripted_git`), which then runs the real one. A ref, an id or a
path that the test chose must come after `--end-of-options` or `--` in every call that names it.
Whether a shell is used is read in-process, from every `subprocess` call the adapter makes.

Two details that CS2.40 does not word are held here too: "prompts turned off" is
`GIT_TERMINAL_PROMPT=0` in the environment of every call, and a remote's name is a name like a
ref's, so it too comes after `--end-of-options`.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_git import Spec
from tests.own_helpers import at, decl, deploy, entry, iso, line, spool_of


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


ODD_REF, ODD_SERVICES, ODD_DECLARED, odd = (
    cases.ODD_REF,
    cases.ODD_SERVICES,
    cases.ODD_DECLARED,
    cases.odd,
)


def chosen(ids: list[str]) -> list[str]:
    """Every ref, id and path of the odd repo: the names a call must put after `--end-of-options` or `--`."""
    paths = [p for s in ODD_SERVICES for p in s["paths"]] + [
        f for d in ODD_DECLARED for f in d["files"]
    ]
    return [ODD_REF, "--upload-pack=x", *ids, *paths]


def assert_names_come_last(calls: list[dict[str, Any]], names: list[str]) -> int:
    named = 0
    for call in calls:
        args = call["args"]
        for position, arg in enumerate(args):
            if any(name in arg for name in names):
                named += 1
                assert any(a in ("--end-of-options", "--") for a in args[:position]), (
                    f"a call to git names a ref, an id or a path before --end-of-options: {args[: position + 1]}"
                )
    return named


def given_to_git(calls: list[dict[str, Any]], name: str) -> bool:
    """Whether any call to git had an argument that is the name or begins with it (`-x^{commit}`)."""
    return any(str(arg).startswith(name) for call in calls for arg in call["args"])


def through_a_recording_git(
    tmp_path: Path, spec: str, settings: dict[str, Any], **more: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    log = tmp_path / f"git-{len(list(tmp_path.glob('git-*')))}.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log)}:{os.environ['PATH']}"
    call = oh.poll_call(more.pop("since", oh.SINCE))
    seen = oh.probe(
        tmp_path, spec, settings, [call], env={"PATH": path, **more.pop("env", {})}, **more
    )
    assert seen["load_error"] is None, seen["load_error"]
    return seen, og.calls(log)


def test_cs2_40_a_branch_named_like_an_option_and_paths_that_begin_with_a_colon_or_a_dash_are_names_to_the_branch_source(
    tmp_path: Path,
) -> None:
    r, registry, ids = odd(tmp_path / "w")
    seen, calls = through_a_recording_git(tmp_path, oh.BRANCH, {"repos": registry}, pins=True)
    (result,) = seen["results"]
    assert result["error"] is None, result["error"]
    got = oh.rows(pu.from_json(text) for text in result["changes"])
    assert got == ref.branch([oh.model_of(r, registry[0])])
    assert sorted((row["service"], row["at"]) for row in got) == [
        ("colon", at(1)),
        ("dash", at(3)),
        ("star", at(3)),
    ], "`a*` is a directory's name, not a pattern: a change under `ab` is not a change under it"
    assert assert_names_come_last(calls, chosen(ids)) > 0
    assert all(pin is not None and "error" not in pin for pin in seen["pins"]) and seen["pins"]


def test_cs2_40_the_same_names_are_names_to_the_setup_source(tmp_path: Path) -> None:
    r, registry, ids = odd(tmp_path / "w")
    seen, calls = through_a_recording_git(tmp_path, oh.SETUP_SOURCE, {"repos": registry}, pins=True)
    (result,) = seen["results"]
    assert result["error"] is None, result["error"]
    got = oh.rows(pu.from_json(text) for text in result["changes"])
    assert got == ref.setup([oh.model_of(r, registry[0])])
    assert sorted((row["service"], row["at"]) for row in got) == [
        ("at-index", at(3)),
        ("colon-prompt", at(1)),
        ("dash-prompt", at(3)),
        ("star-config", at(3)),
    ]
    assert assert_names_come_last(calls, chosen(ids)) > 0


def test_cs2_40_an_id_from_a_report_line_is_a_name_to_the_pipeline_source(tmp_path: Path) -> None:
    r, registry, ids = odd(tmp_path / "w")
    lines = [
        line(ids[1][:12], 5, service="colon", before=ids[0][:12]),
        line(ids[3], 6, service="dash", id="run-2"),
    ]
    settings = {"repos": registry, "spool": str(spool_of(tmp_path / "spool", deploys=lines))}
    seen, calls = through_a_recording_git(tmp_path, oh.PIPELINE, settings, pins=True)
    (result,) = seen["results"]
    assert result["error"] is None, result["error"]
    assert [(c.before, c.after) for c in map(pu.from_json, result["changes"])] == [
        (ids[0], ids[1]),
        (None, ids[3]),
    ]
    assert assert_names_come_last(calls, [*ids, ids[1][:12], ids[0][:12]]) > 0


@pytest.mark.parametrize("bad", ["-0ddba11", "--upload-pack=touch", "-c"])
def test_cs2_40_an_id_on_a_line_that_begins_with_a_dash_is_refused_before_git_runs(
    bad: str, tmp_path: Path
) -> None:
    r, registry, ids = odd(tmp_path / "w")
    settings = {
        "repos": registry,
        "spool": str(spool_of(tmp_path / "spool", deploys=[line(bad, 5, service="colon")])),
    }
    seen, calls = through_a_recording_git(tmp_path, oh.PIPELINE, settings)
    (result,) = seen["results"]
    assert result["error"] is not None and result["changes"] == []
    assert not given_to_git(calls, bad), "git was never given it, alone or with anything after it"


@pytest.mark.parametrize("flag", ["--commit", "--before"])
@pytest.mark.parametrize("bad", ["-x", "--upload-pack=touch", "--output=/tmp/x"])
def test_cs2_40_a_ref_given_to_the_command_that_begins_with_a_dash_is_refused_before_git_runs(
    bad: str, flag: str, tmp_path: Path
) -> None:
    r, _, ids = odd(tmp_path / "w")
    r.branch(ids[3])
    log = tmp_path / "git.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log)}:{os.environ['PATH']}"
    base = ("--service", "colon", "--environment", "production", "--at", iso(at(5)))
    done = deploy(*base, f"{flag}={bad}", cwd=r.path, env={"PATH": path})
    assert done.returncode in (2, 3), oh.said(done)
    assert done.stdout == b""
    assert not given_to_git(og.calls(log), bad), (
        "git was never given it, alone or with anything after it"
    )
    control = deploy(*base, cwd=r.path, env={"PATH": path})
    assert control.returncode == 0 and og.calls(log), (
        "and the same command without it runs git and works"
    )


def test_cs2_40_the_command_puts_what_it_is_given_after_end_of_options(tmp_path: Path) -> None:
    r, _, ids = odd(tmp_path / "w")
    r.branch(ids[3])
    log = tmp_path / "git.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log)}:{os.environ['PATH']}"
    base = ("--service", "colon", "--environment", "production", "--at", iso(at(5)))
    named = "origin/--upload-pack=x"
    done = deploy(*base, "--commit", named, "--before", ids[0][:12], cwd=r.path, env={"PATH": path})
    assert done.returncode == 0, oh.said(done)
    change = oh.the_line(done)
    assert (change.before, change.after) == (ids[0], ids[3])
    assert assert_names_come_last(og.calls(log), [named, "--upload-pack=x", ids[0][:12], *ids]) > 0


def test_cs2_40_a_remote_s_name_that_begins_with_a_dash_never_reaches_git_as_an_option(
    tmp_path: Path,
) -> None:
    r, registry, ids = odd(tmp_path / "w")
    bad = "--upload-pack=touch"
    for spec in (oh.BRANCH, oh.SETUP_SOURCE):
        seen, calls = through_a_recording_git(
            tmp_path, spec, {"repos": [{**registry[0], "fetch": bad}]}
        )
        (result,) = seen["results"]
        assert (
            result["error"] is not None and result["changes"] == [] and result["covered"] is False
        )
        assert any("fetch" in call["args"] for call in calls), (
            "the poll got as far as fetching the remote it was given"
        )
        assert assert_names_come_last(calls, [bad]) > 0


@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_40_every_call_to_git_has_prompts_turned_off(which: str, tmp_path: Path) -> None:
    origin = og.Repo(tmp_path / "origin")
    c0, c1 = origin.commits(
        [Spec({"prompts/system.md": "0\n"}), Spec({"prompts/system.md": "1\n"}, parent=0)]
    )
    origin.branch(c0)
    clone = og.clone(origin, tmp_path / "w" / "pricing-service")
    origin.branch(c1)
    clone.fetch(at(1))
    registered = entry(
        clone, fetch="origin", declared=[decl("support-prompt", "prompt", ["prompts/system.md"])]
    )
    if which == "pipeline":
        lines = [line(c1[:12], 5)]
        settings: dict[str, Any] = {
            "repos": [registered],
            "spool": str(spool_of(tmp_path / "spool", deploys=lines)),
        }
    else:
        settings = {"repos": [registered]}
    spec = {"branch": oh.BRANCH, "setup": oh.SETUP_SOURCE, "pipeline": oh.PIPELINE}[which]
    seen, calls = through_a_recording_git(
        tmp_path, spec, settings, since=oh.FETCHED_SINCE
    )  # a real clone's log begins at its first fetch
    (result,) = seen["results"]
    assert result["error"] is None and len(result["changes"]) == 1
    assert calls and all(call["prompt"] == "0" for call in calls), (
        "GIT_TERMINAL_PROMPT=0 in every call's environment"
    )
    if which != "pipeline":
        assert any("fetch" in call["args"] for call in calls), (
            "the poll fetched the remote the repo names"
        )


def test_cs2_40_every_call_to_git_is_a_list_of_arguments_with_no_shell(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    r, registry, ids = odd(tmp_path)
    spool = spool_of(tmp_path / "spool", deploys=[line(ids[1][:12], 5, service="colon")])
    made: list[tuple[Any, Any]] = []
    real_init = subprocess.Popen.__init__

    def recording_init(self: Any, *rest: Any, **kwargs: Any) -> None:
        args = kwargs["args"] if "args" in kwargs else rest[0]
        made.append((args, kwargs.get("shell", rest[8] if len(rest) > 8 else False)))
        real_init(self, *rest, **kwargs)

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the adapter went through a shell")

    monkeypatch.setattr(subprocess.Popen, "__init__", recording_init)
    for name in ("system", "popen"):
        monkeypatch.setattr(os, name, refuse)
    monkeypatch.setattr(subprocess, "getoutput", refuse)
    monkeypatch.setattr(subprocess, "getstatusoutput", refuse)
    for loaded in (
        oh.branch(registry),
        oh.setup(registry),
        oh.pipeline(registry, spool=str(spool)),
    ):
        for change in oh.polled(loaded):
            for side in sorted(change.pinnable):
                pu.run_pin(loaded, change=change, side=side)
    assert made, "the adapter ran git through subprocess"
    for args, shell in made:
        assert (
            not shell
            and isinstance(args, (list, tuple))
            and all(isinstance(a, (str, bytes, os.PathLike)) for a in args)
        ), args
