"""A setup file whose `repo` is no text, such as `repo = ["app"]`.

It is a refusal of the declaration, whatever is asked and whether or not the home checkout is named:
exit 1, with the command's document under `--json`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

SETUP = """\
[system]
name = "bot"

[depends.bot]
kind = "agent"
repo = {agent}
paths = ["agent"]
version_from = "git"
cited = ["app:agent/main.py:1"]

[depends.pay]
kind = "service"
repo = {service}
paths = ["pay"]
tools = ["charge"]
version_from = "git"
cited = ["app:agent/main.py:1"]
"""
REPOS = {
    "a list": '["app"]',
    "a table": '{name = "app"}',
    "a list in a list": '[["app"]]',
    "a number": "7",
    "true": "true",
    "a date": "2026-01-01",
}
WORDS: dict[str, tuple[str, ...]] = {
    "node": ("pay",),
    "file": ("--file", "pay/x.py"),
    "working tree": ("--working-tree",),
    "pull request": ("--pr", "--base", "HEAD"),
}
LINE = (
    "the declaration was refused: [depends.{}], repo: the repo's name does not meet the name rule"
)


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> r.Repo:
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    repo = world.new("app")
    monkeypatch.chdir(repo.root)
    return repo


def refused(capsys: pytest.CaptureFixture[str], table: str, *words: str) -> None:
    ran = c.main(capsys, "downstream", *words)
    line = LINE.format(table)
    assert (ran.code, ran.out, c.lines(ran.err)[0]) == (1, "", f"error: {line}")
    under = c.main(capsys, *c.with_json(["downstream", *words]))
    document = c.check_document("downstream", under)
    assert (under.code, document["verdict"], document["class"]) == (1, "refused", "InvalidMap")
    assert document["sentence"] == line


@pytest.mark.parametrize("here", [(), ("--here", "app")], ids=["no name", "a name"])
@pytest.mark.parametrize("ask", WORDS)
@pytest.mark.parametrize("repo", REPOS)
def test_the_declaration_is_refused(
    repo: str, ask: str, here: tuple[str, ...], checkout: r.Repo, capsys: Any
) -> None:
    checkout.write("poisson.toml", SETUP.format(agent=REPOS[repo], service='"app"'))
    checkout.commit("base")
    refused(capsys, "bot", *WORDS[ask], *here)


@pytest.mark.parametrize("ask", WORDS)
def test_so_is_one_whose_other_table_s_repo_is_a_list(
    ask: str, checkout: r.Repo, capsys: Any
) -> None:
    checkout.write("poisson.toml", SETUP.format(agent='"app"', service='["app"]'))
    checkout.commit("base")
    refused(capsys, "pay", *WORDS[ask])


def test_the_function_raises_what_the_map_raises(tmp_path: Path) -> None:
    text = SETUP.format(agent='["app"]', service='"app"')
    setup = b.checkout(tmp_path / "app") / "poisson.toml"
    setup.write_text(text)
    with pytest.raises(sysmap.InvalidMap) as caught:
        b.ask(b.node("pay"), setup=setup)
    assert [str(caught.value)] == [problem.sentence for problem in sysmap.check_setup(text)]


@pytest.mark.parametrize("agent", ['"app"', '"other"'], ids=["one repo", "two repos"])
def test_the_home_checkout_is_still_named_by_the_one_repo_of_every_table(
    agent: str, tmp_path: Path
) -> None:
    setup = b.checkout(tmp_path / "app") / "poisson.toml"
    setup.write_text(SETUP.format(agent=agent, service='"app"'))
    asked = b.ask(b.node("pay"), setup=setup).asked
    expected = ("app", "agent_repo") if agent == '"app"' else (None, None)
    assert (asked.home, asked.home_from) == expected
