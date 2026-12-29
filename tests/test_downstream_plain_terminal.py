"""The plain lines at a real pseudo-terminal: which stream decides, how wide the lines are, what
the run touches, and which characters reach the terminal.

Each test starts the command as a child of its own. There is no pseudo-terminal on Windows, so
this file is not collected there; the same is held on every system with a stand-in stream by the
other files on the plain lines.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from tests import plain_helpers as p
from tests.support.dwn1_kit import repos as r

__test__ = sys.platform != "win32"

ENVIRONMENT = {
    "NO_COLOR": "1",
    "CI": "true",
    "TERM": "dumb",
    "FORCE_COLOR": "1",
    "COLUMNS": "20",
    "LINES": "5",
}
WORDS = ["pricing", "--here", "app"]


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return p.trio(r.World(tmp_path_factory.mktemp("three")))["app"]


def is_envelope(out: str) -> bool:
    if not out.startswith("{"):
        return False
    assert out.endswith("\n") and out.count("\n") == 1
    return bool(json.loads(out)["schema"] == "poisson.downstream/1")


@pytest.mark.parametrize(
    ("terminals", "plain"),
    [
        (("out",), True),
        (("err",), False),
        (("out", "err"), True),
        ((), False),
        (("in",), False),
    ],
    ids=[
        "standard output",
        "standard error",
        "standard output and standard error",
        "none",
        "standard input",
    ],
)
def test_the_form_goes_by_standard_output_and_by_no_other_stream(
    terminals: tuple[str, ...], plain: bool, app: Path
) -> None:
    got = p.on_pty(WORDS, app, terminals=terminals)
    assert (got.code, got.err) == (0, "")
    if plain:
        assert got.out.startswith("answered  1 changed node; ") and "{" not in got.out
    else:
        assert is_envelope(got.out)


def test_with_json_the_terminal_gets_the_bytes_the_pipe_gets(app: Path) -> None:
    here, there = (p.on_pty([*WORDS, "--json"], app, terminals=t) for t in (("out",), ()))
    assert here == there and here.code == 0
    assert json.loads(here.out)["schema"] == "poisson-graph.downstream/1"


@pytest.mark.parametrize(
    ("words", "code"),
    [
        (WORDS, 0),
        (["pricng", "--here", "app"], 0),
        (["--file", "notes.md", "--here", "app"], 0),
        (["pricing", "--banana"], 2),
        (["pricing", "--setup", "missing.toml"], 1),
    ],
    ids=["a node", "no such node", "a file on no node", "a wrong option", "no such setup file"],
)
def test_the_exit_code_is_the_one_a_pipe_gets(words: list[str], code: int, app: Path) -> None:
    here, there = (p.on_pty(words, app, terminals=t) for t in (("out", "err"), ()))
    assert here.code == there.code == code
    if code:
        assert (here.out, there.out) == ("", "") and here.err == there.err
    else:
        assert here.err == "" and is_envelope(there.out)


@pytest.mark.parametrize("names", [*[[name] for name in ENVIRONMENT], list(ENVIRONMENT)], ids=str)
def test_nothing_in_the_environment_changes_either_form(names: list[str], app: Path) -> None:
    env = {name: ENVIRONMENT[name] for name in names}
    for terminals in (("out",), ()):
        without = p.on_pty(WORDS, app, terminals=terminals)
        assert p.on_pty(WORDS, app, terminals=terminals, env=env) == without


@pytest.fixture(scope="module")
def two(tmp_path_factory: pytest.TempPathFactory) -> p.TwoRepos:
    return p.TwoRepos(tmp_path_factory.mktemp("two"))


def test_the_lines_are_as_wide_as_the_terminal(two: p.TwoRepos) -> None:
    words = ["--working-tree", *two.home]
    texts: dict[int, str] = {}
    for columns in (100, 80, 60, 40, 30, 10):
        got = p.on_pty(words, two.agents.root, columns=columns)
        assert (got.code, got.err) == (0, "")
        texts[columns] = got.out
        if columns >= 60:
            longest = max(map(len, got.out.splitlines()))
            assert columns - 25 < longest <= columns, f"{longest} characters at {columns}"
    assert len({p.flat(text) for text in texts.values()}) == 1, "the words differ with the width"
    assert len({texts[columns] for columns in (100, 80, 60, 40)}) == 4
    assert texts[30] == texts[40] == texts[10]


def test_a_scenario_stands_whole_with_its_runs_at_40_columns(two: p.TwoRepos) -> None:
    words = ["--path", "pricing-service:app/pricing.py", *two.home]
    lines = p.on_pty(words, two.agents.root, columns=40).out.splitlines()
    whole = " " * 15 + "refund_request (31 of 42 runs)"
    assert whole in lines and len(whole) == 45
    others = [line for line in lines if len(line) > 40]
    assert all(" (" in line and line.startswith(" " * 15) for line in others), others


def test_the_width_is_the_terminal_s_and_not_that_of_another_stream(app: Path) -> None:
    wide = p.on_pty(WORDS, app, columns=60)
    widths = {"out": 60, "err": 100, "in": 120}
    every = p.on_pty(WORDS, app, columns=widths, terminals=widths)
    assert wide == every
    assert wide.out != p.on_pty(WORDS, app, columns=100).out, "the widths tell the streams apart"


@pytest.mark.parametrize("rich", [False, True], ids=["Rich absent", "Rich installed"])
def test_it_writes_nothing_opens_no_connection_and_loads_only_its_own(
    rich: bool, app: Path, tmp_path: Path
) -> None:
    got = p.watched(["--working-tree", "--here", "app"], app, tmp_path, rich=rich, pseudo=True)
    p.check_watched(got)
    assert got["out"].startswith("answered  ") and got["programs"]


def test_a_file_s_name_cannot_move_the_cursor_or_colour_the_terminal(tmp_path: Path) -> None:
    app = p.trio(r.World(tmp_path))["app"]
    (app / "two\nlines\x1b[31m.md").write_text("1\n")
    got = p.on_pty(["--working-tree", "--here", "app"], app)
    assert (got.code, got.err) == (0, "")
    assert r"1 file on no node of the map: app:two\nlines\x1b[31m.md" + "\n" in got.out
    held(got.out)


def test_a_name_s_control_characters_reach_the_terminal_as_escapes(app: Path) -> None:
    got = p.on_pty(["x\x1b[2J\x07\r\ty\u202ez", "--here", "app"], app)
    assert (got.code, got.err) == (0, "")
    assert r"the node x\x1b[2J\x07\r\ty\u202ez;" in got.out
    held(got.out)


def held(text: Any) -> None:
    bad = [ch for ch in text if ch != "\n" and (ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F)]
    assert bad == []


def test_a_terminal_that_can_write_ascii_alone_gets_the_escape_of_another_character(
    app: Path,
) -> None:
    env = {"PYTHONIOENCODING": "ascii"}
    got = p.on_pty(["caf\xe9", "--here", "app"], app, env=env)
    assert (got.code, got.err) == (0, "")
    assert r"  asked        the node caf\xe9; environment local" + "\n" in got.out
