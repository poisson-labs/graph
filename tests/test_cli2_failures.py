"""What the `poisson-graph` command does when something fails that no case of its own names, when
its standard output cannot be written, and when a word of the command line is not UTF-8 text.

- A failure nothing names exits 3 with one `error:` line that holds the exception's class and none
  of its words, and no traceback. With `--debug`, before or after the verb, the traceback follows.
  Under `--json` one failure document is printed; for `deploy` after the record was made it holds
  the record and what was delivered.
- With standard output closed, or its reader gone, each verb exits 3 where it would have exited 0,
  with one line and no traceback; `deploy` has still made its deliveries. Where the case's own
  code is 1, 3 or 130, the code and the lines are the case's own.
- A word that is not UTF-8 text, in any position, exits 2 with nothing on standard output.
"""

from __future__ import annotations

import json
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
WITH_SECRET = {c.SECRET_ENV: c.SECRET}
LINE = c.UNEXPECTED.format("RuntimeError")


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


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    _, repos = b.demo_checkouts(tmp_path / "demo")
    return repos["cs-agents"]


def with_debug(words: list[Any], where: str) -> list[Any]:
    return (
        ["--debug", *words]
        if where == "before the verb"
        else [words[0], "--debug", *words[1:]]
        if where == "after the verb"
        else [*words, "--debug"]
    )


# --- a failure nothing names ----------------------------------------------------------------------------

UNNAMED = [
    ("deploy: git", "broken-git", [*c.DEPLOY], "checkout"),
    ("deploy: its package", "broken-import", list(FULL), "empty"),
    (
        "downstream: the setup file",
        "broken-toml",
        ["downstream", "pricing", "--here", "cs-agents"],
        "demo",
    ),
    (
        "downstream: git",
        "broken-git",
        ["downstream", "--working-tree", "--here", "cs-agents"],
        "demo",
    ),
    (
        "downstream: its package",
        "broken-import",
        ["downstream", "pricing", "--here", "cs-agents"],
        "demo",
    ),
]


@pytest.mark.parametrize("label,what,words,where", UNNAMED, ids=[u[0] for u in UNNAMED])
def test_a_failure_nothing_names_exits_3_with_one_line_no_traceback_and_under_json_one_failure_document(
    label: str,
    what: str,
    words: list[Any],
    where: str,
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    cwd = request.getfixturevalue(where)
    verb = words[0]
    plain = c.both(words, cwd, env=c.sabotage(tmp_path, what, {}))
    assert (plain.code, plain.out, plain.err) == (3, "", LINE + "\n")
    under = c.both(c.with_json(words), cwd, env=c.sabotage(tmp_path, what, {}))
    assert under.code == 3 and under.err == plain.err
    assert (
        under.out
        == json.dumps(
            {
                "schema": c.SCHEMAS[verb],
                "verdict": "failed",
                "sentence": c.FAILED_SENTENCE.format("RuntimeError"),
                "next": [],
            },
            separators=(", ", ": "),
        )
        + "\n"
    )
    c.check_document(verb, under)
    assert c.MARK not in plain.err + under.err + under.out, "the exception's own words were printed"


@pytest.mark.parametrize("place", ["before the verb", "after the verb", "last"])
@pytest.mark.parametrize("label,what,words,where", UNNAMED, ids=[u[0] for u in UNNAMED])
def test_with_debug_before_or_after_the_verb_the_traceback_follows_the_line_and_the_exit_code_is_still_3(
    label: str,
    what: str,
    words: list[Any],
    where: str,
    place: str,
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    cwd = request.getfixturevalue(where)
    for as_json in (False, True):
        given = with_debug(c.with_json(words) if as_json else words, place)
        got = c.both(given, cwd, env=c.sabotage(tmp_path, what, {}))
        assert got.code == 3
        lines = got.err.splitlines()
        assert lines[0] == LINE and lines[1] == "Traceback (most recent call last):", got.err[:300]
        assert lines[-1] == f"RuntimeError: {c.MARK}"
        assert not any(line.startswith("poisson-graph") for line in lines)
        if as_json:
            assert c.one_document(got.out)[0]["verdict"] == "failed"
        else:
            assert got.out == ""


@pytest.mark.parametrize(
    "out_state", [None, True, False], ids=["no --out", "--out written", "--out failed"]
)
def test_a_failure_after_the_record_was_made_keeps_the_line_and_the_document_holds_the_record_and_what_was_delivered(
    out_state: bool | None, empty: Path, tmp_path: Path
) -> None:
    """The signing of the body fails, after `--out` was done: the report was made and is kept."""
    line = c.process(FULL, empty).out
    for as_json in (False, True):
        out = tmp_path / f"deploys-{as_json}.jsonl"
        with oh.Listener() as listener:
            words: list[Any] = [*FULL, "--to", listener.url, *SECRET]
            if out_state is not None:
                words += ["--out", out if out_state else tmp_path]
            got = c.both(
                c.with_json(words) if as_json else words,
                empty,
                env=c.sabotage(tmp_path, "broken-hmac", dict(WITH_SECRET)),
            )
            assert listener.requests == []
        assert got.code == 3
        assert c.lines(got.err) == ([c.OUT_FAILED] if out_state is False else []) + [LINE]
        if out_state:
            assert out.read_text() == line + line, (
                "each of the two launchers appended the line once"
            )
        if not as_json:
            assert got.out == line, "the report line is kept on plain standard output"
            continue
        document, text = c.one_document(got.out)
        assert list(document) == ["schema", "verdict", "sentence", "next", "delivered", "record"]
        assert (document["verdict"], document["sentence"], document["next"]) == (
            "failed",
            c.FAILED_SENTENCE.format("RuntimeError"),
            [],
        )
        assert document["delivered"] == {"out": out_state, "to": False}
        assert c.inner(text, "record") + "\n" == line and c.MARK not in got.out


def test_a_failure_before_the_record_is_made_has_no_record_and_no_delivered(
    checkout: Path, tmp_path: Path
) -> None:
    out = tmp_path / "deploys.jsonl"
    got = c.process(
        c.with_json([*c.DEPLOY, "--out", out]), checkout, env=c.sabotage(tmp_path, "broken-git", {})
    )
    assert got.code == 3 and list(c.check_document("deploy", got)) == [
        "schema",
        "verdict",
        "sentence",
        "next",
    ]
    assert not out.exists()


def test_with_no_verb_a_failure_prints_no_document(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import poisson_graph.cli as cli

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError(c.MARK)

    monkeypatch.setattr("importlib.metadata.version", broken)
    monkeypatch.setattr("importlib.metadata.distribution", broken)
    for words in (["--version"], ["--version", "--json"]):
        got = c.main(capsys, *words)
        assert got.code != 0, (
            f"{words}: the version is not read from the installed metadata when it is asked for"
        )
        assert (got.code, got.out, got.err) == (3, "", LINE + "\n"), words
    assert cli


# --- a standard output that cannot be written --------------------------------------------------------------


def gone(words: list[Any], cwd: Path, env: dict[str, str] | None = None) -> list[tuple[int, str]]:
    """The command with its reader gone, by both launchers, and with standard output closed."""
    return [
        c.reader_gone(words, cwd, env=env),
        c.reader_gone(words, cwd, env=env, launcher="script"),
        c.closed_output(words, cwd, env=env),
    ]


@pytest.mark.parametrize("more", [(), ("--json",), ("--debug",)], ids=["plain", "json", "debug"])
@pytest.mark.parametrize(
    "ask",
    [["pricing"], ["pricng"], ["--file", "/nowhere/at/all.py"]],
    ids=["a node", "no match", "a file"],
)
def test_downstream_with_its_standard_output_gone_exits_3_with_one_line(
    ask: list[str], more: tuple[str, ...], demo: Path
) -> None:
    words = ["downstream", *ask, "--here", "cs-agents", *more]
    assert c.process(words, demo).code == 0
    for code, err in gone(words, demo):
        assert (code, err) == (3, c.STDOUT_GONE + "\n")


@pytest.mark.parametrize("more", [(), ("--json",), ("--debug",)], ids=["plain", "json", "debug"])
def test_deploy_with_its_standard_output_gone_exits_3_having_still_appended_and_sent(
    more: tuple[str, ...], empty: Path, tmp_path: Path
) -> None:
    line = c.process(FULL, empty).out
    out = tmp_path / "deploys.jsonl"
    with oh.Listener() as listener:
        words = [*FULL, *more, "--out", out, "--to", listener.url, *SECRET]
        results = gone(words, empty, dict(WITH_SECRET))
        assert [request["body"] for request in listener.requests] == [line.encode()] * 3, (
            "the POST was not sent each time"
        )
    assert out.read_text() == line * 3, "the file was not appended to each time"
    for code, err in results:
        assert (code, err) == (3, c.STDOUT_GONE + "\n")
    for code, err in gone([*FULL, *more], empty):
        assert (code, err) == (3, c.STDOUT_GONE + "\n")


@pytest.mark.parametrize("more", [(), ("--json",)], ids=["plain", "json"])
def test_where_the_case_s_own_code_is_1_or_3_a_standard_output_that_is_gone_changes_neither_the_code_nor_the_lines(
    more: tuple[str, ...], empty: Path, demo: Path, tmp_path: Path
) -> None:
    cases: list[tuple[list[Any], Path, int, dict[str, str]]] = [
        ([*c.DEPLOY, *more, "--commit", "main"], empty, 1, {}),
        ([*FULL, *more, "--to", oh.closed_port_url(), *SECRET], empty, 1, {}),
        ([*FULL, *more, "--to", oh.closed_port_url(), *SECRET], empty, 3, dict(WITH_SECRET)),
        ([*FULL, *more, "--out", tmp_path], empty, 3, {}),
        (["downstream", "pricing", *more, "--setup", tmp_path / "missing.toml"], demo, 1, {}),
        (["downstream", "pricing", *more, "--no-such-flag"], demo, 2, {}),
        ([*FULL, *more, "--before", c.A, "--commit", c.A], empty, 0, {}),
    ]
    for words, cwd, want, env in cases:
        usual = c.process(words, cwd, env=env)
        assert usual.code == want, (words, usual.err)
        for code, err in gone(words, cwd, env):
            if want == 0 and "--json" in more:
                assert (code, err) == (3, usual.err + c.STDOUT_GONE + "\n"), (
                    "a document that could not be printed"
                )
            else:
                assert (code, err) == (usual.code, usual.err), words
            assert (
                "Traceback" not in err
                and "Exception ignored" not in err
                and "BrokenPipe" not in err
            )


def test_an_unexpected_failure_with_standard_output_gone_is_still_the_failure_s_own_line(
    demo: Path, tmp_path: Path
) -> None:
    for more in ((), ("--json",)):
        for code, err in gone(
            ["downstream", "pricing", *more, "--here", "cs-agents"],
            demo,
            c.sabotage(tmp_path, "broken-toml", {}),
        ):
            assert (code, err) == (3, LINE + "\n")


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_an_interrupt_with_standard_output_gone_is_still_130_with_the_stopped_line(
    as_json: bool, tmp_path: Path
) -> None:
    world = r.World(tmp_path / "world")
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]])
    words = ["downstream", "--working-tree", "--here", "app", *(["--json"] if as_json else [])]
    read_end, write_end = os.pipe()
    os.close(read_end)
    env = c.stand_in_git(tmp_path, {})
    ready = tmp_path / "ready"
    full = c.clean_environment(
        GIT_CEILING_DIRECTORIES=str(app.root.parent), **{c.READY: str(ready)}
    )
    full.update(env)
    import signal
    import subprocess
    import time

    started = subprocess.Popen(
        [*c.LAUNCHERS["python -m"](), *words],
        cwd=app.root,
        env=full,
        stdin=subprocess.DEVNULL,
        stdout=write_end,
        stderr=subprocess.PIPE,
    )
    os.close(write_end)
    try:
        deadline = time.monotonic() + 60
        while not ready.exists():
            assert started.poll() is None and time.monotonic() < deadline, (
                "the command never reached the wait"
            )
            time.sleep(0.05)
        os.kill(started.pid, signal.SIGINT)
        _, err = started.communicate(timeout=30)
    finally:
        if started.poll() is None:
            started.kill()
            started.communicate()
        c._end_own_sleeper(ready)
    assert (started.returncode, err.decode()) == (130, f"stopped  {c.STOPPED_NOTHING_WRITTEN}\n")


# --- a word that is not UTF-8 text ---------------------------------------------------------------------------

NOT_TEXT = [
    [b"\xff"],
    [b"deploy\xff"],
    ["--debug", b"\xff"],
    [b"\xff", "--help"],
    ["--help", b"\xff"],
    ["--version", b"\xfe"],
    ["deploy", "--service", b"pric\xff", "--environment", "production"],
    [*c.DEPLOY, "--commit", c.A, "--id", b"run-\xff"],
    [*c.DEPLOY, "--commit", c.A, "--out", b"deploys-\xff.jsonl"],
    [*c.DEPLOY, "--commit", c.A, "--to", b"http://127.0.0.1:9/\xff", "--secret-env", c.SECRET_ENV],
    [*c.DEPLOY, "--commit", c.A, "--secret-env", b"NAME\xff"],
    ["deploy", "--help", b"\xff"],
    ["deploy", b"--no-such-\xff"],
    [*c.DEPLOY, "--commit", b"\xc3\x28"],
    ["downstream", b"caf\xe9", "--here", "cs-agents"],
    ["downstream", "--file", b"docs/\xff.md", "--here", "cs-agents"],
    ["downstream", "--path", b"pricing-service:app/\xff.py", "--here", "cs-agents"],
    ["downstream", "pricing", "--here", b"cs-\xff"],
    ["downstream", "pricing", "--repo", b"pricing-service=/tmp/\xff"],
    ["downstream", "pricing", "--setup", b"\xff.toml"],
    ["downstream", "pricing", "--layer", b"\xff.json", "--here", "cs-agents"],
    ["downstream", "--working-tree", "--since", b"\xff", "--here", "cs-agents"],
    ["downstream", "--", b"\xff"],
    ["downstream", "--help", b"\xff"],
    ["downstream", "pricing", "--here", "cs-agents", b"\xed\xa0\x80"],
]


@pytest.mark.parametrize(
    "words",
    NOT_TEXT,
    ids=lambda w: " ".join(x if isinstance(x, str) else repr(x)[2:-1] for x in w[-3:]),
)
def test_a_word_that_is_not_utf_8_text_in_any_position_exits_2_with_two_lines_and_nothing_on_standard_output(
    words: list[Any], demo: Path
) -> None:
    verb = words[0] if words[0] in c.VERBS else None
    variants = [words]
    if verb is not None:
        variants += [
            [verb, "--json", *words[1:]],
            [*words, "--json"],
            [verb, "--debug", "--json", *words[1:]],
        ]
    for given in variants:
        got = c.both(given, demo, env=dict(WITH_SECRET))
        assert (got.code, got.out) == (2, ""), f"exit {got.code}: {got.err[-200:]!r}"
        assert c.check_lines(got.err) == c.NOT_UTF8
        assert c.LONE not in got.err and "\\udc" not in got.out + got.err and "\\xff" not in got.err
    assert not any(name.startswith("deploys-") for name in os.listdir(demo))


def test_text_that_is_utf_8_beyond_ascii_is_taken_and_no_document_holds_a_lone_surrogate(
    demo: Path,
) -> None:
    for words in (
        ["downstream", "café", "--here", "cs-agents"],
        ["downstream", "日本語", "--here", "cs-agents"],
        ["downstream", "--file", "docs/é.md", "--here", "cs-agents"],
    ):
        plain = c.both(words, demo)
        under = c.both(c.with_json(words), demo)
        assert plain.code == under.code == 0, plain.err
        document = c.check_document("downstream", under)
        assert c.inner(under.out[:-1], "answer") + "\n" == plain.out
        assert under.out.isascii() and document["answer"] == json.loads(plain.out)
