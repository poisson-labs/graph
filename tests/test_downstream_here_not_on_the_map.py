"""`--here` with a name that is no repo of the map.

Every file of the checkout is then on no node, and the lines at a terminal say why: the map has no
repo of that name, and which it has. Nothing else of the answer changes, and nothing is said where
the name is one of the map's or was not given.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests import plain_helpers as p
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

many = p.many
AGENT = """\
[system]
name = "bot"

[depends.bot]
kind = "agent"
repo = "harbor"
paths = ["agent"]
version_from = "git"
cited = ["harbor:agent/main.py:1"]
"""
SERVICE = """
[depends.pay]
kind = "service"
repo = "bay"
paths = ["pay"]
tools = ["charge"]
version_from = "git"
cited = ["harbor:agent/main.py:1"]
"""
TAIL = "the map has no repo named box, it has: harbor"


@pytest.fixture
def harbor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> r.Repo:
    """A checkout of `harbor` with a commit, a second commit and one uncommitted edit."""
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    repo = world.build(
        "harbor",
        [["write", "poisson.toml", AGENT], ["write", "agent/main.py", "one\n"], ["commit", "a"]],
    )
    repo.write("agent/main.py", "two\n")
    repo.commit("b")
    repo.write("agent/main.py", "three\n")
    p.calm(monkeypatch, repo.root)
    return repo


def left_out(capsys: Any, monkeypatch: pytest.MonkeyPatch, *words: str) -> list[str]:
    """What stands under `incomplete`, unwrapped, but its closing sentence. The whole of what is
    printed is the reference's, and the piped answer says nothing of the tail."""
    monkeypatch.setattr("poisson_graph.downstream._command._width", lambda: p.UNWRAPPED)
    got = p.at_terminal(capsys, monkeypatch, *words)
    piped = p.piped(capsys, *words).out
    assert got.code == 0 and "no repo named" not in piped
    assert got.out == want.expected(json.loads(piped), None)
    return p.page(got.out).under("incomplete")[:-1]


@pytest.mark.parametrize(
    "words",
    [("--file", "agent/main.py"), ("--working-tree",), ("--pr", "--base", "HEAD~1")],
    ids=["file", "working tree", "pull request"],
)
def test_the_line_of_a_file_on_no_node_goes_on_to_say_so(
    words: tuple[str, ...], harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = left_out(capsys, monkeypatch, *words, "--here", "box")
    assert said[0] == f"1 file on no node of the map: box:agent/main.py; {TAIL}"
    assert [line for line in said if "no repo named" in line] == said[:1], "said once"
    for here in ((), ("--here", "harbor")):
        assert left_out(capsys, monkeypatch, *words, *here) == []


def test_with_no_file_changed_the_line_of_the_repo_not_read_does(
    harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    harbor.commit("c")
    said = left_out(capsys, monkeypatch, "--working-tree", "--here", "box")
    assert said == [f"1 repo not read (--repo NAME=PATH): harbor; {TAIL}"]


def test_a_file_of_the_map_s_own_repo_on_no_node_says_nothing_more(
    harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = left_out(capsys, monkeypatch, "--file", "notes.md", "--here", "harbor")
    assert said == ["1 file on no node of the map: harbor:notes.md"]


def test_a_name_given_for_another_repo_is_not_spoken_of(
    harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = left_out(capsys, monkeypatch, "--path", "box:agent/main.py", "--here", "harbor")
    assert said == ["1 file on no node of the map: box:agent/main.py"]


def test_a_node_asked_about_says_nothing_of_the_name(
    harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert left_out(capsys, monkeypatch, "bot", "--here", "box") == []


def test_every_repo_the_map_has_is_named(
    harbor: r.Repo, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    (harbor.root / "poisson.toml").write_text(AGENT + SERVICE)
    said = left_out(capsys, monkeypatch, "--file", "agent/main.py", "--here", "box")
    assert said[0].endswith("; the map has no repo named box, it has: bay, harbor")


def test_a_map_that_names_no_repo_and_one_that_names_many(many: Any) -> None:
    paths = [f"box:docs/{n}.md" for n in range(9)]
    for repos, tail in (
        ([], "the map has no repo named box"),
        (
            [p.repo(f"r{n}") for n in range(10)],
            f"the map has no repo named box, it has: {', '.join(f'r{n}' for n in range(8))}, "
            "and 2 more",
        ),
    ):
        here = p.repo("box", declared=False, holds_node=False)
        asked = {**p.given(9), "home": "box", "home_from": "home", "repos": (here, *repos)}
        answer = p.remade(many, asked=asked, paths=paths)
        lines = p.plain(answer)
        assert lines == want.expected(b.doc(answer), None)
        assert p.page(lines).under("incomplete")[0].endswith(f"/7.md, and 1 more; {tail}")
        for home_from in ("repos", "agent_repo"):
            other = p.remade(answer, asked={"home_from": home_from}, paths=paths)
            assert "no repo named" not in p.plain(other)
