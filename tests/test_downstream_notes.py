"""The one line `poisson-graph downstream` may write to standard error beside an answer.

Two asks can match nothing and still be answered: a name that is no node, and files of which one
is on no node or in no repo the command was told of. At a terminal the plain lines say so. Where
they are not printed (a pipe, a file, `--json`), standard error holds one `note:` that says where
in the answer to look, and names nothing. No other answer writes anything there.
"""

from __future__ import annotations

import errno
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests import plain_helpers as p
from tests import test_cli2_rows as rows

kit = p.kit
NAME = "note: the name matches no node on the map; the nearest names are in the answer, under walk.not_on_map\n"
FILES = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced\n"


def due(out: str) -> str:
    """What the envelope says standard error should hold."""
    document = json.loads(out)
    asked = document["asked"]
    if asked["ask"] == "node" and document["walk"]["not_on_map"]:
        return NAME
    if asked["ask"] == "files" and (document["counts"]["unmatched_paths"] or asked["unplaced"]):
        return FILES
    return ""


def test_the_note_is_there_exactly_when_the_plain_lines_are_not_and_the_ask_matched_nothing(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = {NAME: 0, FILES: 0, "": 0}
    for asked in kit.asked:
        p.calm(monkeypatch, asked.cwd)
        pipe = p.piped(capsys, *asked.words)
        note = due(pipe.out)
        assert (pipe.code, pipe.err) == (0, note), asked.name
        assert p.piped(capsys, *asked.words, "--json").err == note, asked.name
        assert p.at_terminal(capsys, monkeypatch, *asked.words, "--json").err == note, asked.name
        plain = p.at_terminal(capsys, monkeypatch, *asked.words)
        assert (plain.code, plain.err) == (0, ""), asked.name
        seen[note] += 1
    assert seen[NAME] >= 11 and seen[FILES] >= 22 and seen[""] > 100, seen


@pytest.fixture
def app(kit: p.Kit, monkeypatch: pytest.MonkeyPatch) -> Path:
    p.calm(monkeypatch, kit.trio["app"])
    return kit.trio["app"]


@pytest.mark.parametrize("at", [0, 1, 3], ids=["first", "in the middle", "last"])
@pytest.mark.parametrize(
    ("words", "note"),
    [(["pricng", "--here", "app"], NAME), (["--file", "notes.md", "--here", "app"], FILES)],
    ids=["a name", "a file"],
)
def test_the_note_is_written_wherever_json_stands_among_the_words(
    words: list[str],
    note: str,
    at: int,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if words[0] == "--file" and at == 1:
        at = 2
    typed = [*words[:at], "--json", *words[at:]] if at < 3 else [*words, "--json"]
    for got in (p.piped(capsys, *typed), p.at_terminal(capsys, monkeypatch, *typed)):
        assert (got.code, got.err) == (0, note)
        assert json.loads(got.out)["schema"] == "poisson-graph.downstream/1"


def test_the_note_on_a_name_holds_neither_the_name_nor_a_nearest_one(
    app: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    got = p.piped(capsys, "pricng", "--here", "app")
    assert got.err == NAME
    nearest = [name for one in json.loads(got.out)["walk"]["not_on_map"] for name in one["nearest"]]
    assert "pricing" in nearest
    assert not any(name in got.err for name in ["pricng", *nearest])


PLACED = ["pricing-service:svc/app.py", "app:agent/main.py", "booking-service:svc/app.py"]


@pytest.mark.parametrize(
    ("words", "note"),
    [
        (["--file", "notes.md"], FILES),
        (["--file", "../stray.py"], FILES),
        (["--file", "notes.md", "--file", "notes.md"], FILES),
        (
            ["--path", PLACED[0], "--file", "notes.md", "--file", "../stray.py"],
            FILES,
        ),
        ([word for path in PLACED for word in ("--path", path)], ""),
        (["--path", PLACED[0], "--path", "nobody:x.py"], FILES),
    ],
    ids=[
        "on no node",
        "in no known repo",
        "on no node, given twice",
        "one of each of three",
        "three on nodes",
        "in a repo the map does not name",
    ],
)
def test_the_note_on_files_is_one_sentence_for_one_and_for_several(
    words: list[str],
    note: str,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got = p.piped(capsys, *words, "--here", "app")
    assert (got.code, got.err) == (0, note)
    assert not any(ch.isdigit() for ch in got.err)
    counts = json.loads(got.out)["counts"]
    assert bool(note) == bool(counts["unmatched_paths"] or counts["files"]["repo_unknown"])
    plain = p.at_terminal(capsys, monkeypatch, *words, "--here", "app")
    assert (plain.code, plain.err) == (0, "")
    assert ("incomplete" in p.page(plain.out).labels) == bool(note)


def test_the_working_tree_and_a_pull_request_write_no_note_whatever_is_on_no_node(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    unmatched = set()
    for asked in kit.asked:
        if asked.answer.asked.ask not in ("working_tree", "pull_request"):
            continue
        p.calm(monkeypatch, asked.cwd)
        assert p.piped(capsys, *asked.words).err == "", asked.name
        if asked.answer.walk.input.unmatched_paths:
            unmatched.add(asked.answer.asked.ask)
    assert unmatched == {"working_tree", "pull_request"}


# --- after standard output, or not at all -----------------------------------------------------------


class Gone(p.StandIn):
    """A terminal that went away: every write fails."""

    def write(self, text: str) -> int:
        raise OSError(errno.EIO, "Input/output error")


class NotATerminal(Gone):
    def isatty(self) -> bool:
        return False


ASKS = [
    ["pricing", "--here", "app"],
    ["pricng", "--here", "app"],
    ["--file", "notes.md", "--here", "app"],
    ["--working-tree", "--here", "app"],
]


@pytest.mark.parametrize("stream", [Gone, NotATerminal], ids=["a terminal", "a pipe"])
@pytest.mark.parametrize("more", [[], ["--json"]], ids=["plain", "json"])
@pytest.mark.parametrize("words", ASKS, ids=lambda words: words[0])
def test_where_standard_output_cannot_be_written_that_is_the_one_line(
    words: list[str],
    more: list[str],
    stream: Any,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got = p.at_terminal(capsys, monkeypatch, *words, *more, stream=stream())
    assert (got.code, got.out) == (3, "")
    assert got.err == "error: standard output could not be written\n"


def test_the_note_is_written_after_the_answer(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    order: list[str] = []

    class Noted(p.StandIn):
        def __init__(self, name: str) -> None:
            super().__init__()
            self.stream = name

        def isatty(self) -> bool:
            return False

        def write(self, text: str) -> int:
            if text:
                order.append(self.stream)
            return super().write(text)

    for words in ASKS[1:3]:
        order.clear()
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stdout", Noted("out"))
            patched.setattr(sys, "stderr", Noted("err"))
            assert c.cli().main(["downstream", *words]) == 0
        assert set(order) == {"out", "err"} and order == sorted(order, reverse=True), order


# --- every other answer -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def places(tmp_path_factory: pytest.TempPathFactory) -> Iterator[rows.Places]:
    built = rows.Places(tmp_path_factory.mktemp("rows"))
    yield built
    built.close()


NOTED = {
    "downstream: files by repo and path": FILES,
    "downstream: a file nobody holds": FILES,
    "downstream: a name that matches no node": NAME,
    "downstream: a scenario's name is no node": NAME,
}
ANSWERED = [
    name
    for name, row in rows.ROWS.items()
    if row.verb == "downstream" and row.code == 0 and row.plain == "line" and row.sabotage is None
]


@pytest.mark.parametrize("name", ANSWERED)
def test_every_answered_row_writes_its_note_or_nothing(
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
    assert p.piped(capsys, *words).err == NOTED.get(name, "")
    assert p.at_terminal(capsys, monkeypatch, *words).err == ""


def test_the_four_rows_that_carry_a_note_are_rows() -> None:
    assert set(NOTED) <= set(ANSWERED) and len(ANSWERED) > len(NOTED)
