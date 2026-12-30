"""A setup file with a number of more digits than Python turns into a number, 4,300.

`check_setup` returns a problem and `core_paths` raises `InvalidMap`, for a citation's line and for
any number in the file, as they do for every other file Graph's reader refuses.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

LIMIT = 4300
SETUP = """\
[system]
name = "bot"

[depends.bot]
kind = "agent"
repo = "app"
paths = ["agent"]
version_from = "git"
cited = ["app:agent/main.py:1"]

[depends.pay]
kind = "service"
repo = "app"
paths = ["pay"]
version_from = "git"
cited = ["app:agent/main.py:1"]
"""
TOOLS = 'tools = ["charge"]\n'
GOOD = SETUP + TOOLS
CITED = (
    "[depends.pay], cited: the first entry of cited is not repo:path:line with a relative path and "
    "a line from 1"
)
NOT_TOML = "the setup file is not TOML"


def cited(line: str) -> str:
    head, _, tail = GOOD.rpartition('main.py:1"')
    return f'{head}main.py:{line}"{tail}'


LINES = {
    "nines": "9" * (LIMIT + 1),
    "a line of 1 behind zeros": "0" * LIMIT + "1",
    "far past it": "1" * 50_000,
}
NUMBERS = {
    "at the top": lambda digits: f"number = {digits}\n{GOOD}",
    "below zero": lambda digits: f"number = -{digits}\n{GOOD}",
    "in a table the reader skips": lambda digits: f"{GOOD}\n[other]\nnumber = [1, {digits}]\n",
    "in a [depends] table": lambda digits: f"{GOOD}number = {digits}\n",
}


def answered(text: str) -> tuple[sysmap.SetupProblem, str]:
    """The one problem `check_setup` gives, and the words of what `core_paths` raises, for the
    text and for its bytes."""
    given = []
    for held in (text, text.encode()):
        (problem,) = sysmap.check_setup(held)
        for repo in (None, "app"):
            with pytest.raises(sysmap.InvalidMap) as caught:
                sysmap.core_paths(held, repo=repo)
            given.append((problem, str(caught.value)))
    assert given == [given[0]] * 4
    return given[0]


def test_python_s_limit_is_the_one_named_here() -> None:
    assert sys.get_int_max_str_digits() == LIMIT
    assert sysmap.check_setup(GOOD) == ()


@pytest.mark.parametrize("line", LINES)
def test_a_citation_s_line_is_the_table_s_problem(line: str) -> None:
    problem, said = answered(cited(LINES[line]))
    assert said == problem.sentence == CITED
    assert (problem.reason, problem.table, problem.key) == ("depends", "pay", "cited")
    assert answered(cited("0")) == (problem, said), "a line of 0 is refused in the same words"


@pytest.mark.parametrize("where", NUMBERS)
def test_a_number_anywhere_in_the_file_is_the_file_s_problem(where: str) -> None:
    problem, said = answered(NUMBERS[where]("1" * (LIMIT + 1)))
    assert said == problem.sentence == NOT_TOML
    assert (problem.table, problem.key) == (None, None)
    assert answered("[system\n") == (problem, said), "text that is not TOML has the same words"


def test_the_longest_number_that_is_read_is_read_as_before() -> None:
    longest = "1" * LIMIT
    assert sysmap.check_setup(cited(longest)) == ()
    assert sysmap.check_setup(NUMBERS["at the top"](longest)) == ()


@pytest.mark.parametrize(
    ("text", "line"),
    [
        (cited(LINES["nines"]), f"the declaration was refused: {CITED}"),
        (NUMBERS["at the top"]("1" * (LIMIT + 1)), NOT_TOML),
    ],
    ids=["a citation's line", "a number"],
)
def test_the_command_refuses_the_file(
    text: str,
    line: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = b.checkout(tmp_path / "app")
    (root / "poisson.toml").write_text(text)
    monkeypatch.chdir(root)
    ran = c.main(capsys, "downstream", "pay")
    assert (ran.code, ran.out, c.lines(ran.err)[0]) == (1, "", f"error: {line}")
    under = c.main(capsys, *c.with_json(["downstream", "pay"]))
    assert c.check_document("downstream", under)["sentence"] == line
