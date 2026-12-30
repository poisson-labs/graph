"""The plain lines at a terminal whose encoding lacks a character of a name.

Such a character is written as a backslash escape, which is longer than it. The names are escaped
first and the lines are wrapped after that, so no line is wider than the terminal but one that holds
a single name. Where the encoding has every character the lines are those of UTF-8.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from poisson_graph.downstream import _command
from tests import plain_helpers as p
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b

many = p.many
WIDTHS = (40, 60, 80, 100)
PATHS = [f"app:d\xe9p\xf4t/caf\xe9-{n}/\u65e5\u672c.md" for n in range(12)]


def written(
    answer: Any, encoding: str, width: int, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, str]:
    """What the command writes at a terminal of this encoding and width, and what the reference
    says it is when each name is escaped for the encoding before the lines are broken."""

    def escaped(text: str, plain: Any = want.escaped) -> str:
        held: str = plain(text).encode(encoding, "backslashreplace").decode(encoding)
        return held

    stream = p.StandIn(encoding=encoding)
    with monkeypatch.context() as patched:
        patched.setattr(sys, "stdout", stream)
        patched.setattr(_command, "_width", lambda: width)
        patched.setattr(want, "escaped", escaped)
        return _command._written(answer, False, True), want.expected(b.doc(answer), width)


@pytest.fixture
def named(many: Any) -> Any:
    """An answer with names outside ASCII in what was asked, left out and near by."""
    asked = {**p.given(len(PATHS)), "environment": "pr\xe9prod"}
    return p.remade(many, asked=asked, paths=PATHS)


@pytest.mark.parametrize("encoding", ["ascii", "latin-1", "cp1252", "utf-8"])
@pytest.mark.parametrize("width", WIDTHS)
def test_names_are_escaped_before_the_lines_are_broken(
    width: int, encoding: str, named: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    got, expected = written(named, encoding, width, monkeypatch)
    assert got == expected
    for line in got.splitlines():
        assert len(line) <= width or " " not in line[15:], line
    assert ("\\u65e5" in got) is (encoding != "utf-8")


@pytest.mark.parametrize("width", WIDTHS)
def test_in_utf_8_every_line_is_the_one_the_lines_give_alone(
    width: int, named: Any, many: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for answer in (named, many):
        assert written(answer, "utf-8", width, monkeypatch)[0] == p.plain(answer, width)


def test_a_real_terminal_that_writes_ascii_alone_is_not_overrun(tmp_path: Path) -> None:
    root = tmp_path / "app"
    b.checkout(root)
    (root / "poisson.toml").write_text(
        '[system]\nname = "bot"\n\n[depends.bot]\nkind = "agent"\nrepo = "app"\n'
        'paths = ["agent"]\nversion_from = "git"\ncited = ["app:agent/main.py:1"]\n'
    )
    words = [part for n in range(4) for part in ("--file", f"\xe9\xe8-{n}.md")]
    ran = p.on_pty(words, root, columns=40, env={"PYTHONIOENCODING": "ascii"})
    assert ran.code == 0
    lines = ran.out.splitlines()
    assert r"app:\xe9\xe8-0.md," in ran.out and max(map(len, lines)) <= 40, lines
