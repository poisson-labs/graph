"""The help and the version on a standard output that cannot be written, a `--debug` before the
subcommand in `poisson_graph.git.main`, and an interrupt or a failure in a subcommand's first
lines.

- Every way of asking for the help or the version exits 3 with one `error:` line when standard
  output cannot be written, as `downstream --help` does, by both launchers and with standard
  output closed; with a standard output that can be written each exits 0.
- `poisson_graph.git.main` takes a `--debug` before the subcommand as the command does.
- An interrupt, or a failure no case names, that comes after the command has handed the words
  to a subcommand and before that subcommand's own handlers are in place still ends with the
  subcommand's own `stopped` line or `error:` line, and under `--json` its document.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c

ASKS = [
    ["--help"],
    ["-h"],
    ["--version"],
    ["--debug", "--help"],
    ["--debug", "--version"],
    ["deploy", "--help"],
    ["deploy", "-h"],
    ["deploy", "--json", "--help"],
    ["--debug", "deploy", "--help"],
    ["downstream", "--help"],
    ["downstream", "-h"],
    ["--debug", "downstream", "--help"],
]
REPORT = [*c.DEPLOY, "--commit", c.A, "--id", "run-7"]


@pytest.fixture
def empty(tmp_path: Path) -> Path:
    folder = tmp_path / "empty"
    folder.mkdir()
    return folder


@pytest.mark.parametrize("words", ASKS, ids=[" ".join(words) for words in ASKS])
def test_the_help_and_the_version_exit_3_with_one_line_when_standard_output_cannot_be_written(
    words: list[str], empty: Path
) -> None:
    usual = c.process(words, empty)
    assert (usual.code, usual.err) == (0, "") and usual.out.endswith("\n")
    for code, err in (
        c.reader_gone(words, empty),
        c.reader_gone(words, empty, launcher="script"),
        c.closed_output(words, empty),
    ):
        assert (code, err) == (3, c.STDOUT_GONE + "\n"), words


# --- --debug before the subcommand, in poisson_graph.git.main ---------------------------------------


def git_main(capsys: pytest.CaptureFixture[str], *args: str) -> c.Ran:
    capsys.readouterr()
    code = importlib.import_module("poisson_graph.git").main(list(args))
    captured = capsys.readouterr()
    return c.Ran(code, captured.out, captured.err)


def test_git_main_takes_debug_before_the_subcommand_as_the_command_does(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, empty: Path
) -> None:
    monkeypatch.chdir(empty)
    for words in (["deploy", *REPORT[1:]], ["downstream", "--help"], ["deploy", "--help"]):
        after = c.main(capsys, *words, "--debug")
        for before in (
            c.main(capsys, "--debug", *words),
            git_main(capsys, "--debug", *words),
            git_main(capsys, *words, "--debug"),
        ):
            assert before == after, words
        assert after.code == 0 and after.err == "" and after.out


def test_git_main_with_debug_before_the_subcommand_prints_the_traceback_after_a_failure(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, empty: Path
) -> None:
    monkeypatch.chdir(empty)
    deploy = importlib.import_module("poisson_graph.git._command")

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError(c.MARK)

    monkeypatch.setattr(deploy, "to_json", broken)
    got = git_main(capsys, "--debug", *REPORT)
    assert got.code == 3 and got.out == ""
    assert got.err.startswith(c.UNEXPECTED.format("RuntimeError") + "\n") and "Traceback" in got.err


# --- an interrupt or a failure before a subcommand's own handlers are in place --------------------------


def in_deploy_s_first_lines(monkeypatch: pytest.MonkeyPatch, raised: BaseException) -> None:
    """`deploy` is interrupted, or fails, as it sets up its run, before its own handlers."""
    deploy = importlib.import_module("poisson_graph.git._command")

    class Broken:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            raise raised

    monkeypatch.setattr(deploy, "_Run", Broken)


def in_downstream_s_first_lines(monkeypatch: pytest.MonkeyPatch, raised: BaseException) -> None:
    """`downstream` is interrupted, or fails, as it reads its flags, before its own handlers. The
    walk is the same one the command uses to end the run, so only its first call is broken."""
    lines = c.documents()
    walk = lines.flags
    calls = []

    def first_broken(verb: str, words: Any) -> Any:
        calls.append(verb)
        if len(calls) == 1:
            raise raised
        return walk(verb, words)

    monkeypatch.setattr(lines, "flags", first_broken)


WINDOWS = [
    pytest.param(
        "deploy", REPORT, in_deploy_s_first_lines, c.STOPPED_NOTHING_REPORTED, id="deploy"
    ),
    pytest.param(
        "downstream",
        ["downstream", "pricing", "--here", "cs-agents"],
        in_downstream_s_first_lines,
        c.STOPPED_NOTHING_WRITTEN,
        id="downstream",
    ),
]


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize(("verb", "words", "breaking", "sentence"), WINDOWS)
def test_an_interrupt_in_a_subcommand_s_first_lines_ends_with_its_stopped_line(
    verb: str,
    words: list[str],
    breaking: Any,
    sentence: str,
    as_json: bool,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    empty: Path,
) -> None:
    monkeypatch.chdir(empty)
    breaking(monkeypatch, KeyboardInterrupt())
    got = c.main(capsys, *(c.with_json(words) if as_json else words))
    assert got.code == 130
    assert got.err == f"stopped  {sentence}\n"
    if as_json:
        assert (
            got.out
            == f'{{"schema": "{c.SCHEMAS[verb]}", "verdict": "stopped", "sentence": "{sentence}", "next": []}}\n'
        )
        c.check_document(verb, got)
    else:
        assert got.out == ""


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize(("verb", "words", "breaking", "sentence"), WINDOWS)
def test_a_failure_in_a_subcommand_s_first_lines_ends_with_its_error_line(
    verb: str,
    words: list[str],
    breaking: Any,
    sentence: str,
    as_json: bool,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    empty: Path,
) -> None:
    monkeypatch.chdir(empty)
    breaking(monkeypatch, RuntimeError(c.MARK))
    got = c.main(capsys, *(c.with_json(words) if as_json else words))
    assert got.code == 3
    assert got.err == c.UNEXPECTED.format("RuntimeError") + "\n"
    assert c.MARK not in got.err + got.out
    if as_json:
        document = c.check_document(verb, got)
        assert document["verdict"] == "failed" and document["sentence"] == c.FAILED_SENTENCE.format(
            "RuntimeError"
        )
    else:
        assert got.out == ""
