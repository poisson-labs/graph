"""Where `poisson-graph downstream` prints its plain lines, and where it prints JSON.

- Standard output is a terminal and `--json` is not given as a flag: the plain lines.
- `--json` given as a flag: the command document, wherever the output goes.
- Otherwise: the envelope and a newline, byte for byte as before.

The exit code is the same in every form, and nothing in the environment changes any of them. At a
terminal the command writes no file, opens no connection, starts no program but git, and loads
nothing but the standard library and this package, though Rich may be installed beside it.

These tests run in this process, with a stand-in for the terminal. The same at a real
pseudo-terminal is in `test_downstream_plain_terminal.py`.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests import plain_helpers as p
from tests import test_cli2_rows as rows
from tests import test_cli2_sealed as sealed

kit = p.kit
ENVIRONMENT = {
    "NO_COLOR": "1",
    "CI": "true",
    "TERM": "dumb",
    "FORCE_COLOR": "1",
    "COLUMNS": "20",
    "LINES": "5",
}


def envelope(out: str) -> dict[str, Any]:
    assert out.endswith("\n") and out.count("\n") == 1, f"not exactly one line: {out[:200]!r}"
    document: dict[str, Any] = json.loads(out)
    assert document["schema"] == "poisson.downstream/1"
    return document


@pytest.fixture
def app(kit: p.Kit, monkeypatch: pytest.MonkeyPatch) -> Path:
    p.calm(monkeypatch, kit.trio["app"])
    return kit.trio["app"]


# --- a terminal, and what is none ------------------------------------------------------------------


def test_at_a_terminal_the_plain_lines_are_printed_and_in_a_pipe_the_envelope(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    words = ["pricing", "--here", "app"]
    got = p.at_terminal(capsys, monkeypatch, *words)
    assert got.out.startswith("answered  1 changed node; ") and "{" not in got.out
    assert (got.code, got.err) == (0, "")
    envelope(p.piped(capsys, *words).out)


class Bare:
    """A stream with no `isatty` at all."""

    def __init__(self) -> None:
        self.held: list[str] = []

    def write(self, text: str) -> int:
        self.held.append(text)
        return len(text)

    def flush(self) -> None: ...

    def text(self) -> str:
        return "".join(self.held)


def raising(error: type[Exception]) -> Any:
    class Broken(Bare):
        def isatty(self) -> bool:
            raise error("no answer")

    return Broken()


def never() -> Any:
    class File(Bare):
        def isatty(self) -> bool:
            return False

    return File()


@pytest.mark.parametrize(
    "stream",
    [
        lambda: raising(ValueError),
        lambda: raising(OSError),
        lambda: raising(AttributeError),
        Bare,
        never,
    ],
    ids=["ValueError", "OSError", "AttributeError", "no isatty", "isatty is false"],
)
def test_a_stream_that_does_not_say_it_is_a_terminal_gets_the_envelope(
    stream: Any, app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    got = p.at_terminal(capsys, monkeypatch, "pricing", "--here", "app", stream=stream())
    assert (got.code, got.err) == (0, "")
    assert got.out == p.piped(capsys, "pricing", "--here", "app").out
    envelope(got.out)


@pytest.mark.parametrize("name", ["stdin", "stderr", "__stdout__", "__stderr__"])
def test_no_other_stream_is_asked(
    name: str, app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    words = ["pricing", "--here", "app"]
    plain, piped = p.at_terminal(capsys, monkeypatch, *words), p.piped(capsys, *words)
    with monkeypatch.context() as patched:
        patched.setattr(sys, name, p.StandIn())
        code = c.cli().main(["downstream", *words])
        assert (code, capsys.readouterr().out) == (0, piped.out), "a terminal it does not write to"
    with monkeypatch.context() as patched:
        patched.setattr(sys, name, never())
        assert p.at_terminal(capsys, monkeypatch, *words).out == plain.out


@pytest.mark.parametrize(
    ("words", "asked"),
    [
        (["--", "--json"], "the node --json"),
        (["--here", "app", "--", "--json"], "the node --json"),
        (["--file", "--json", "--here", "app"], "1 file"),
        (["pricing", "--environment", "--json"], None),
    ],
)
def test_json_as_a_name_or_an_option_s_value_is_not_the_flag(
    words: list[str],
    asked: str | None,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got = p.at_terminal(capsys, monkeypatch, *words)
    assert "poisson-graph.downstream/1" not in got.out
    if asked is not None:
        assert got.code == 0
        assert f"\n  asked        {asked}; environment local\n" in got.out


# --- the document at a terminal ---------------------------------------------------------------------


def test_with_json_a_terminal_gets_the_bytes_a_pipe_gets(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for asked in kit.asked:
        p.calm(monkeypatch, asked.cwd)
        for words in (["--json", *asked.words], [*asked.words, "--json"]):
            here, there = p.at_terminal(capsys, monkeypatch, *words), p.piped(capsys, *words)
            assert here == there, asked.name
            document, _ = c.one_document(here.out)
            assert document["schema"] == "poisson-graph.downstream/1"


# --- a pipe is as it was ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def made(kit: p.Kit) -> sealed.Made:
    return kit.made


def test_what_a_pipe_gets_has_its_stored_digest_with_standard_error_at_a_terminal(
    made: sealed.Made, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    wanted = sealed.stored()["plain"]
    differing = []
    for name, verb, words, cwd in made.all():
        if verb != "downstream":
            continue
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stderr", p.StandIn())
            got = sealed.plain(capsys, monkeypatch, verb, words, cwd)
        assert got.code == 0, name
        if sealed.digest(got.out) != wanted[name]:
            differing.append(name)
    assert differing == []


def test_an_answer_is_the_same_envelope_after_its_plain_lines_were_printed(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    words = ["pricing", "--here", "app"]
    before = p.piped(capsys, *words)
    p.at_terminal(capsys, monkeypatch, *words)
    assert p.piped(capsys, *words) == before


# --- the exit codes ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def places(tmp_path_factory: pytest.TempPathFactory) -> Iterator[rows.Places]:
    built = rows.Places(tmp_path_factory.mktemp("rows"))
    yield built
    built.close()


HERE = [
    name
    for name, row in rows.ROWS.items()
    if row.verb == "downstream" and row.sabotage is None and row.cwd != "partial"
]


@pytest.mark.parametrize("name", HERE)
def test_the_exit_code_at_a_terminal_is_the_exit_code_in_a_pipe(
    name: str,
    places: rows.Places,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = rows.ROWS[name]
    words = [places.fill(word) for word in row.args[1:]]
    p.calm(monkeypatch, places.cwd[row.cwd])
    for key, value in row.env.items():
        monkeypatch.setenv(key, places.fill(value))
    for more in ([], ["--json"]):
        there = p.piped(capsys, *more, *words)
        here = p.at_terminal(capsys, monkeypatch, *more, *words)
        assert here.code == there.code == row.code, here.err
        if row.plain != "line" or more:
            assert here.out == there.out and here.err == there.err
        else:
            assert here.out.split("  ")[0] == row.verdict and here.err == ""


@pytest.mark.parametrize(
    ("raised", "code"), [(KeyboardInterrupt, 130), (RuntimeError, 3)], ids=["Ctrl-C", "a failure"]
)
def test_an_interrupt_and_a_failure_end_the_same_way_at_a_terminal(
    raised: type[BaseException],
    code: int,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def stop(*_: Any, **__: Any) -> Any:
        raise raised()

    monkeypatch.setattr(tomllib, "load", stop)
    monkeypatch.setattr(tomllib, "loads", stop)
    for more in ([], ["--json"]):
        there = p.piped(capsys, "pricing", "--here", "app", *more)
        here = p.at_terminal(capsys, monkeypatch, "pricing", "--here", "app", *more)
        assert here == there and here.code == code


# --- the environment --------------------------------------------------------------------------------


@pytest.mark.parametrize("names", [*[[name] for name in ENVIRONMENT], list(ENVIRONMENT)], ids=str)
def test_nothing_in_the_environment_changes_either_form(
    names: list[str],
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    words = ["pricing", "--here", "app"]
    for name in ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    plain, piped = p.at_terminal(capsys, monkeypatch, *words), p.piped(capsys, *words)
    for name in names:
        monkeypatch.setenv(name, ENVIRONMENT[name])
    assert p.at_terminal(capsys, monkeypatch, *words) == plain
    assert p.piped(capsys, *words) == piped


@pytest.mark.parametrize("option", ["--plain", "--no-plain"])
def test_there_is_no_option_that_picks_the_form(
    option: str, app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    words = ["pricing", "--here", "app", option]
    for got in (p.piped(capsys, *words), p.at_terminal(capsys, monkeypatch, *words)):
        assert (got.code, got.out) == (2, "")
        assert got.err.startswith("error: an option given is not one of downstream's")


# --- the width --------------------------------------------------------------------------------------


class Measured(p.StandIn):
    """A stand-in with a descriptor, for a size to be read from."""

    def fileno(self) -> int:  # type: ignore[override]
        return 987


def test_the_width_is_read_at_every_run_from_standard_output(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    sizes: dict[Any, int] = {}

    def size(descriptor: int = 1) -> os.terminal_size:
        if descriptor not in sizes:
            raise OSError("not a terminal")
        return os.terminal_size((sizes[descriptor], 24))

    monkeypatch.setattr(os, "get_terminal_size", size)
    words = ["pricing", "--here", "app"]
    seen = []
    for columns in (100, 60, 100, 45):
        sizes[987] = columns
        got = p.at_terminal(capsys, monkeypatch, *words, stream=Measured())
        longest = max(map(len, got.out.splitlines()))
        assert columns - 25 < longest <= columns, f"{longest} characters at {columns} columns"
        seen.append(got.out)
    assert seen[0] == seen[2] and len(set(seen)) == 3
    sizes.clear()
    unread = p.at_terminal(capsys, monkeypatch, *words, stream=Measured())
    assert unread == p.at_terminal(capsys, monkeypatch, *words), "a size that cannot be read is 80"


# --- what it touches -------------------------------------------------------------------------------


@pytest.mark.parametrize("rich", [False, True], ids=["Rich absent", "Rich installed"])
@pytest.mark.parametrize(
    "words",
    [
        ["pricing", "--here", "app"],
        ["pricng", "--here", "app"],
        ["--working-tree", "--here", "app"],
        ["--file", "notes.md", "--here", "app"],
    ],
    ids=lambda words: words[0],
)
def test_at_a_terminal_it_writes_nothing_opens_no_connection_and_loads_only_its_own(
    words: list[str], rich: bool, kit: p.Kit, tmp_path: Path
) -> None:
    got = p.watched(words, kit.trio["app"], tmp_path, rich=rich)
    p.check_watched(got)
    assert got["out"].split("  ")[0] in ("answered", "no match")
    if words[0] == "--working-tree":
        assert got["programs"], "the control: the git reads are seen"


def test_the_control_a_file_a_connection_and_a_module_are_seen(kit: p.Kit, tmp_path: Path) -> None:
    code = "import rich, socket\nopen('left-behind', 'w').close()\nsocket.create_connection(('127.0.0.1', 9), 0.1)\n"
    got = p.watched(["pricing", "--here", "app"], tmp_path, tmp_path, rich=True, instead=code)
    assert any("left-behind" in line for line in got["touched"])
    assert any(line.startswith("socket.connect") for line in got["touched"])
    assert "rich" in got["modules"]


def test_the_stand_in_is_a_text_stream_with_no_descriptor() -> None:
    stream = p.StandIn()
    assert isinstance(stream, io.TextIOBase) and stream.isatty()
    assert not hasattr(stream, "fileno")
