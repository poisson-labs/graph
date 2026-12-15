"""A real SIGINT, sent to the `poisson-graph` command while it waits.

The command is started in a fresh interpreter, a stand-in makes it wait (a package that loads
slowly, a `git` that sleeps, a listener that never answers, a pipe nobody reads), and the test
sends SIGINT once the wait is reached. Each time:

- the command exits 130, and is not ended by the signal;
- the last line of standard error is the `stopped  interrupted: ...` line for that moment, and it
  is the only line unless a delivery had already failed;
- plain, standard output holds nothing, or the report line where `deploy` had already printed it;
- under `--json`, standard output is exactly one stop document, whose sentence is the `stopped`
  line's words, with the record and what was delivered once the record was made.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

FULL = [*c.DEPLOY, "--commit", c.A, "--before", c.B, "--id", "run-7"]
SECRET = ["--secret-env", c.SECRET_ENV]
STOPPED = "stopped  "


@pytest.fixture
def empty(tmp_path: Path) -> Path:
    folder = tmp_path / "empty"
    folder.mkdir()
    return folder


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    repo = og.Repo(tmp_path / "pricing-service")
    _first, second = repo.commits([Spec({"app.py": "a\n"}), Spec({"app.py": "b\n"}, parent=0)])
    repo.branch(second)
    return repo.path


def stop_document(verb: str, sentence: str) -> str:
    return f'{{"schema": "poisson-graph.{verb}/1", "verdict": "stopped", "sentence": "{sentence}", "next": []}}\n'


def check_stop(verb: str, ran: c.Ran, sentence: str, *, as_json: bool) -> None:
    assert ran.code == 130, f"exit {ran.code}; standard error: {ran.err[-300:]!r}"
    assert c.check_lines(ran.err) == [STOPPED + sentence]
    assert "KeyboardInterrupt" not in ran.err and "poisson-graph: interrupted" not in ran.err
    if as_json:
        assert ran.out == stop_document(verb, sentence)
        c.check_document(verb, ran)
    else:
        assert ran.out == ""


# --- before a verb's own code runs -------------------------------------------------------------------

LOADING = [
    ("deploy", list(FULL), c.STOPPED_NOTHING_REPORTED),
    ("downstream", ["downstream", "pricing", "--here", "cs-agents"], c.STOPPED_NOTHING_WRITTEN),
]


@pytest.mark.parametrize("launcher", ["python -m", "script"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("verb,words,sentence", LOADING, ids=["deploy", "downstream"])
def test_sigint_while_the_dispatcher_loads_a_package_exits_130_with_the_verb_s_line_for_nothing_yet(
    verb: str,
    words: list[str],
    sentence: str,
    as_json: bool,
    launcher: str,
    empty: Path,
    tmp_path: Path,
) -> None:
    env = c.sabotage(tmp_path, "slow-import", {})
    ran = c.interrupt(
        c.with_json(words) if as_json else words, empty, env, tmp_path / "ready", launcher=launcher
    )
    check_stop(verb, ran, sentence, as_json=as_json)


@pytest.mark.parametrize(
    "words",
    [
        ["downstream", "pricing", "--here", "cs-agents", "--json"],
        ["downstream", "--here", "cs-agents", "--json", "pricing"],
        ["downstream", "--json", "--", "pricing"],
        ["downstream", "--debug", "--json", "pricing"],
        ["--debug", "downstream", "pricing", "--json"],
        [*FULL, "--json"],
        ["deploy", "--json", "--service", "pricing"],
        ["deploy", "--out", "deploys.jsonl", "--json", "--no-such-flag"],
    ],
    ids=lambda w: " ".join(w[:6]),
)
def test_json_is_honoured_wherever_it_stands_as_a_flag_when_the_interrupt_comes_before_the_words_are_parsed(
    words: list[str], empty: Path, tmp_path: Path
) -> None:
    verb = "deploy" if "deploy" in words[:2] else "downstream"
    ran = c.interrupt(words, empty, c.sabotage(tmp_path, "slow-import", {}), tmp_path / "ready")
    check_stop(
        verb,
        ran,
        c.STOPPED_NOTHING_REPORTED if verb == "deploy" else c.STOPPED_NOTHING_WRITTEN,
        as_json=True,
    )


@pytest.mark.parametrize(
    "words",
    [
        ["downstream", "--", "--json"],
        ["downstream", "--file", "--json"],
        ["downstream", "pricing", "--setup", "--json"],
        ["downstream", "--here", "cs-agents", "--", "pricing", "--json"],
        ["deploy", "--service", "--json", "--environment", "production"],
        [*FULL, "--out", "--json"],
        [*FULL, "--", "--json"],
        ["downstream", "pricing", "--jso"],
    ],
    ids=lambda w: " ".join(w[-4:]),
)
def test_where_json_is_not_a_flag_an_interrupt_before_the_parse_prints_no_document(
    words: list[str], empty: Path, tmp_path: Path
) -> None:
    ran = c.interrupt(words, empty, c.sabotage(tmp_path, "slow-import", {}), tmp_path / "ready")
    check_stop(
        words[0],
        ran,
        c.STOPPED_NOTHING_REPORTED if words[0] == "deploy" else c.STOPPED_NOTHING_WRITTEN,
        as_json=False,
    )


# --- deploy, before the record is made ----------------------------------------------------------------


@pytest.mark.parametrize("launcher", ["python -m", "script"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_sigint_while_deploy_waits_on_git_exits_130_and_nothing_was_reported(
    as_json: bool, launcher: str, checkout: Path, tmp_path: Path
) -> None:
    out = tmp_path / "deploys.jsonl"
    with oh.Listener() as listener:
        words = [*c.DEPLOY, "--out", out, "--to", listener.url, *SECRET]
        env = c.stand_in_git(tmp_path, {c.SECRET_ENV: c.SECRET})
        ran = c.interrupt(
            c.with_json(words) if as_json else words,
            checkout,
            env,
            tmp_path / "ready",
            launcher=launcher,
        )
        assert listener.requests == []
    assert not out.exists()
    check_stop("deploy", ran, c.STOPPED_NOTHING_REPORTED, as_json=as_json)


# --- deploy, after the record is made -----------------------------------------------------------------


@pytest.mark.parametrize("launcher", ["python -m", "script"])
@pytest.mark.parametrize(
    "out_state", [None, True, False], ids=["no --out", "--out written", "--out failed"]
)
def test_sigint_while_deploy_waits_on_the_post_keeps_the_report_line_and_says_delivery_did_not_finish(
    out_state: bool | None, launcher: str, empty: Path, tmp_path: Path
) -> None:
    line = c.process(FULL, empty).out
    assert line.count("\n") == 1
    got: dict[bool, c.Ran] = {}
    for as_json in (False, True):
        ready = tmp_path / f"ready-{as_json}"
        out = tmp_path / f"deploys-{as_json}.jsonl"
        with c.Hanging(ready) as listener:
            words: list[Any] = [*FULL, "--to", listener.url, *SECRET]
            if out_state is not None:
                words += ["--out", out if out_state else tmp_path]
            ran = c.interrupt(
                c.with_json(words) if as_json else words,
                empty,
                {c.SECRET_ENV: c.SECRET},
                ready,
                launcher=launcher,
            )
            assert listener.bodies == [line.encode()], (
                "the request the command was waiting on is the report line"
            )
        got[as_json] = ran
        assert ran.code == 130, ran.err
        want = ([c.OUT_FAILED] if out_state is False else []) + [STOPPED + c.STOPPED_AFTER_RECORD]
        assert c.check_lines(ran.err) == want
        assert out.exists() is (out_state is True) and (not out.exists() or out.read_text() == line)
    plain, under = got[False], got[True]
    assert plain.out == line, "plain, standard output is the report line and nothing more"
    assert plain.err == under.err
    document = c.check_document("deploy", under)
    assert list(document) == ["schema", "verdict", "sentence", "next", "delivered", "record"]
    assert (
        document["verdict"] == "stopped"
        and document["sentence"] == c.STOPPED_AFTER_RECORD
        and "nothing was reported" not in under.out
    )
    assert document["delivered"] == {"out": out_state, "to": False}
    assert c.inner(under.out[:-1], "record") + "\n" == line
    assert under.out.count("\n") == 1 and under.out.count(line[:-1]) == 1, (
        "one document, and the report line on no line of its own"
    )


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_a_delivery_that_had_not_started_when_the_command_stopped_is_false_never_null(
    as_json: bool, empty: Path, tmp_path: Path
) -> None:
    """`--out` names a pipe nobody reads, so the command waits in opening it, with `--to` not begun."""
    line = c.process(FULL, empty).out
    pipe = tmp_path / "nobody-reads"
    os.mkfifo(pipe)
    with oh.Listener() as listener:
        words = [*FULL, "--out", pipe, "--to", listener.url, *SECRET]
        env = c.sabotage(
            tmp_path, "ready-on-open", {c.SECRET_ENV: c.SECRET, f"{c.READY}_ON": str(pipe)}
        )
        ran = c.interrupt(c.with_json(words) if as_json else words, empty, env, tmp_path / "ready")
        assert listener.requests == [], "the POST had begun"
    assert ran.code == 130 and c.check_lines(ran.err) == [STOPPED + c.STOPPED_AFTER_RECORD]
    if as_json:
        document = c.check_document("deploy", ran)
        assert document["delivered"] == {"out": False, "to": False}
        assert c.inner(ran.out[:-1], "record") + "\n" == line
    else:
        assert ran.out == line


# --- downstream ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("launcher", ["python -m", "script"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize(
    "ask", [["--working-tree"], ["--pr", "--base", "HEAD"]], ids=["working tree", "pull request"]
)
def test_sigint_while_downstream_waits_on_git_exits_130_and_nothing_was_written(
    ask: list[str], as_json: bool, launcher: str, tmp_path: Path
) -> None:
    world = r.World(tmp_path / "world")
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]])
    before = r.tree_state(app.root)
    words = ["downstream", *ask, "--here", "app"]
    ran = c.interrupt(
        c.with_json(words) if as_json else words,
        app.root,
        c.stand_in_git(tmp_path, {}),
        tmp_path / "ready",
        launcher=launcher,
    )
    check_stop("downstream", ran, c.STOPPED_NOTHING_WRITTEN, as_json=as_json)
    assert r.changed_between(before, r.tree_state(app.root)) == []
    assert b.FIX.is_dir()
