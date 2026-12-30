"""A setup file whose values are nested so deep that Python gives up reading them.

`check_setup` returns a problem, `core_paths` raises `InvalidMap` and the command ends in exit 1, in
the words for a file that is not TOML.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

DEEP = 5000
NOT_TOML = "the setup file is not TOML"
SETUP = """\
[system]
name = "bot"

[depends.bot]
kind = "agent"
repo = "app"
paths = ["agent"]
version_from = "git"
cited = ["app:agent/main.py:1"]
"""


def lists(depth: int) -> str:
    return "[" * depth + "]" * depth


def tables(depth: int) -> str:
    return "{a = " * depth + "1" + "}" * depth


NESTED: dict[str, Callable[[int], str]] = {
    "lists at the top": lambda depth: f"deep = {lists(depth)}\n{SETUP}",
    "tables at the top": lambda depth: f"deep = {tables(depth)}\n{SETUP}",
    "lists in a table the reader skips": lambda depth: f"{SETUP}\n[other]\ndeep = {lists(depth)}\n",
    "lists in a [depends] table": lambda depth: f"{SETUP}deep = {lists(depth)}\n",
    "lists that are never closed": lambda depth: f"{SETUP}\n[other]\ndeep = {'[' * depth}",
}


@pytest.mark.parametrize("where", NESTED)
def test_the_file_is_refused_as_one_that_is_not_toml(where: str) -> None:
    text = NESTED[where](DEEP)
    for held in (text, text.encode()):
        (problem,) = sysmap.check_setup(held)
        assert (problem.reason, problem.table, problem.key) == ("not_toml", None, None)
        assert problem.sentence == NOT_TOML
        for repo in (None, "app"):
            with pytest.raises(sysmap.InvalidMap) as caught:
                sysmap.core_paths(held, repo=repo)
            assert str(caught.value) == NOT_TOML
    assert sysmap.check_setup("[system\n") == (problem,), "text that is not TOML has the same words"


@pytest.mark.parametrize("where", ["lists at the top", "tables at the top"])
def test_every_depth_is_read_or_refused(where: str) -> None:
    refused = [bool(sysmap.check_setup(NESTED[where](depth))) for depth in range(1, 1200, 7)]
    assert refused == sorted(refused), "from the first depth that is refused, every one is"
    assert not refused[0] and refused[-1]


@pytest.mark.parametrize("where", NESTED)
def test_the_command_refuses_the_file(
    where: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = b.checkout(tmp_path / "app")
    (root / "poisson.toml").write_text(NESTED[where](DEEP))
    monkeypatch.chdir(root)
    ran = c.main(capsys, "downstream", "bot")
    assert (ran.code, ran.out, c.lines(ran.err)[0]) == (1, "", f"error: {NOT_TOML}")
    under = c.main(capsys, *c.with_json(["downstream", "bot"]))
    assert c.check_document("downstream", under)["sentence"] == NOT_TOML
