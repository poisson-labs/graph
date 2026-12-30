"""What `poisson-graph downstream` prints at a terminal, held as whole screens.

Two folders: the one the README's first run makes, built from the README's own commands and its
own `poisson.toml`; and a pair of repos where one edited file is on a node and the other is on
none. In the second, `order_status` reads as not reached while an edit to the agent's own tools
was never placed, so what was left out must stand first.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests import plain_helpers as p

FIRST_RUN = """\
answered  1 changed node; 0 of 2 scenarios reached, 2 unknown

  asked        the node pricing; environment local
  changed      1 service: pricing
  reaches      1 tool: quote_refund
  not known    2 scenarios: order_status, refund_request
               no run of them is recorded yet, so whether the change reaches
               them is not known
  json         add --json, or pipe the output, to get the whole answer
"""

MISSPELLED = """\
no match  the name matches no node on the map

  asked        the node pricng; environment local
  nearest      pricing
  on the map   1 agent: support-agent; 1 service: pricing; 2 tools:
               lookup_order, quote_refund
  json         add --json, or pipe the output, to get the whole answer
"""

ON_NO_NODE = """\
answered  0 changed nodes; 0 of 2 scenarios reached, 2 unknown

  incomplete   1 file on no node of the map: support-agent:services/audit/app.py
               what that reaches is not known, so the lines below are not the
               whole answer
  asked        1 file; environment local
  changed      nothing on the map
  not known    2 scenarios: order_status, refund_request
               no run of them is recorded yet, so whether the change reaches
               them is not known
  json         add --json, or pipe the output, to get the whole answer
"""

IN_NO_KNOWN_REPO = """\
answered  0 changed nodes; no scenario was looked at

  incomplete   1 file in no repo this command was told of (--here NAME,
               --repo NAME=PATH); the map's repos: support-agent
               what that reaches is not known, so the lines below are not the
               whole answer
  asked        1 file; environment local
  changed      nothing on the map
  scenarios    none of the 2 was looked at: no changed node reaches the agent on
               this map today
  json         add --json, or pipe the output, to get the whole answer
"""

RECORDED_RUNS = """\
answered  1 changed node; 1 of 2 scenarios reached, 0 unknown

  asked        the node pricing; environment local
  changed      1 service: pricing
  reaches      1 tool: quote_refund
  reached      1 scenario: refund_request (31 of 42 runs)
  not reached  1 scenario: order_status (0 of 40 runs)
               none of its recorded runs called what changed on the map or
               anything it reaches
  json         add --json, or pipe the output, to get the whole answer
"""

ONE_COVERED_ONE_NOT = """\
answered  1 changed node; 1 of 2 scenarios reached, 0 unknown

  incomplete   1 file on no node of the map: agents:agent/tools.py; the map has
               no repo named agents, it has: pricing-service
               what that reaches is not known, so the lines below are not the
               whole answer
  asked        the uncommitted changes in agents, pricing-service; environment
               local
  changed      1 service: pricing
  reaches      1 tool: quote_refund
  reached      1 scenario: refund_request (31 of 42 runs)
  not reached  1 scenario: order_status (0 of 40 runs)
               none of its recorded runs called what changed on the map or
               anything it reaches
  json         add --json, or pipe the output, to get the whole answer
"""

ONE_COVERED_ONE_NOT_AT_48 = """\
answered  1 changed node; 1 of 2 scenarios
  reached, 0 unknown

  incomplete   1 file on no node of the map:
               agents:agent/tools.py; the map
               has no repo named agents, it has:
               pricing-service
               what that reaches is not known,
               so the lines below are not the
               whole answer
  asked        the uncommitted changes in
               agents, pricing-service;
               environment local
  changed      1 service: pricing
  reaches      1 tool: quote_refund
  reached      1 scenario:
               refund_request (31 of 42 runs)
  not reached  1 scenario:
               order_status (0 of 40 runs)
               none of its recorded runs called
               what changed on the map or
               anything it reaches
  json         add --json, or pipe the output,
               to get the whole answer
"""

A_REPO_NOT_READ = """\
answered  0 changed nodes; no scenario was looked at

  incomplete   1 file on no node of the map: agents:agent/tools.py; the map has
               no repo named agents, it has: pricing-service
               1 repo not read (--repo NAME=PATH): pricing-service
               what that reaches is not known, so the lines below are not the
               whole answer
  asked        the uncommitted changes in agents; environment local
  changed      nothing on the map
  scenarios    none of the 2 was looked at: no changed node reaches the agent on
               this map today
  json         add --json, or pipe the output, to get the whole answer
"""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    made = p.first_run(tmp_path / "work")
    p.calm(monkeypatch, made)
    return made


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> p.TwoRepos:
    made = p.TwoRepos(tmp_path / "work")
    p.calm(monkeypatch, made.agents.root)
    return made


@pytest.mark.parametrize(
    ("words", "screen"),
    [
        (["pricing"], FIRST_RUN),
        (["pricng"], MISSPELLED),
        (["--file", "services/audit/app.py"], ON_NO_NODE),
        (["--file", "{outside}"], IN_NO_KNOWN_REPO),
    ],
    ids=["a node", "a misspelled name", "a file on no node", "a file in no known repo"],
)
def test_in_the_readme_s_first_run_the_screen_is(
    words: list[str],
    screen: str,
    folder: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outside = folder.parent / "elsewhere" / "app.py"
    got = p.at_terminal(capsys, monkeypatch, *[w.format(outside=outside) for w in words])
    assert got.out == screen
    assert (got.code, got.err) == (0, "")


def test_with_82_recorded_runs_the_screen_names_a_scenario_reached_and_one_not(
    folder: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    p.record_runs(folder, "support-agent")
    got = p.at_terminal(capsys, monkeypatch, "pricing")
    assert got.out == RECORDED_RUNS
    assert (got.code, got.err) == (0, "")


def test_where_one_edited_file_is_on_a_node_and_one_on_none_what_was_left_out_stands_first(
    two: p.TwoRepos, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    got = p.at_terminal(capsys, monkeypatch, "--working-tree", *two.both)
    assert got.out == ONE_COVERED_ONE_NOT
    assert (got.code, got.err) == (0, "")
    labels = p.page(got.out).labels
    assert labels[0] == "incomplete" and labels.index("not reached") > 0


def test_the_same_screen_at_48_columns(two: p.TwoRepos) -> None:
    from tests.support.dwn1_kit import build as b

    answer = b.ask(
        b.tree(),
        setup=two.agents.root / "poisson.toml",
        home="agents",
        repos={"pricing-service": two.pricing.root},
        layer=two.agents.root / ".poisson" / "graph" / "layer.json",
        as_of=b.at("1970-01-01T00:00:00Z"),
    )
    assert p.plain(answer, 48) == ONE_COVERED_ONE_NOT_AT_48
    assert p.plain(answer, 80) == ONE_COVERED_ONE_NOT


def test_where_a_repo_was_not_read_the_screen_names_it_before_anything_else(
    two: p.TwoRepos, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    got = p.at_terminal(capsys, monkeypatch, "--working-tree", *two.home)
    assert got.out == A_REPO_NOT_READ
    assert (got.code, got.err) == (0, "")


def test_the_readme_s_block_is_what_the_command_prints_for_the_commands_above_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    section = p.readme("## A first run")
    opening = "At a terminal it prints the answer in plain lines:\n\n"
    assert opening in section, "the first run does not show what a terminal prints"
    before, _, after = section.partition(opening)
    shown = re.match(r"(?:(?:    .*)?\n)+", after)
    assert shown is not None, "no indented block follows"
    block = "\n".join(line[4:] for line in shown[0].rstrip("\n").split("\n")) + "\n"
    commands = [line for line in p.typed(before) if line.startswith("poisson-graph ")]
    assert commands == ["poisson-graph downstream pricing"]
    folder = p.first_run(tmp_path / "work")
    p.calm(monkeypatch, folder)
    got = p.at_terminal(capsys, monkeypatch, *commands[0].split()[2:])
    assert block == got.out
