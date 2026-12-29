"""The first line of the plain answer: when it says that no scenario was looked at, and where it
is broken in a narrow window.

At a terminal the first line is the verdict word and a sentence made of four counts, the one the
`--json` document holds. Where the map has scenarios and no changed node reaches the agent, no
scenario was looked at, and "0 of 3 scenarios reached, 0 unknown" would read as an all-clear. The
first line says "no scenario was looked at" there. The `--json` document's sentence is as before.

A window too narrow for the line breaks it between two counts, and never between a count and the
word it counts.

The answers are made from a stored worked example, so nothing here starts git.
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from poisson_graph.downstream import _command as command
from poisson_graph.downstream import _plain as lines
from tests.test_downstream_plain_tables import example


def counting(
    connected: bool, changed: int, reached: int, total: int, unknown: int
) -> dict[str, Any]:
    return {
        "connected": connected,
        "changed": changed,
        "reached": reached,
        "total": total,
        "unknown": unknown,
    }


def made(of: dict[str, Any]) -> Any:
    """An answer with these counts, and with a walk that says whether a changed node reaches the
    agent. The first line is read from no other part of it."""
    answer = example(1)
    scenarios = {
        **answer.counts.scenarios,
        **{key: of[key] for key in ("reached", "total", "unknown")},
        "not_seen": 0,
    }
    return dataclasses.replace(
        answer,
        walk=dataclasses.replace(answer.walk, connected=of["connected"]),
        counts=dataclasses.replace(
            answer.counts, changed=of["changed"], connected=of["connected"], scenarios=scenarios
        ),
    )


def first_line(answer: Any, width: int = 200) -> str:
    """The lines above the empty one, joined as they were before they were broken."""
    head = lines.plain(answer, width).split("\n\n")[0].split("\n")
    assert all(later.startswith("  ") and later[2] != " " for later in head[1:]), head
    return " ".join([head[0], *[later[2:] for later in head[1:]]])


def in_json(answer: Any, at_terminal: bool) -> tuple[str, str]:
    document = json.loads(command._written(answer, True, at_terminal))
    return document["verdict"], document["sentence"]


NOT_LOOKED_AT = [
    (counting(False, 0, 0, 1, 0), "0 changed nodes", "0 of 1 scenarios reached, 0 unknown"),
    (counting(False, 1, 0, 3, 0), "1 changed node", "0 of 3 scenarios reached, 0 unknown"),
    (counting(False, 2, 0, 14, 0), "2 changed nodes", "0 of 14 scenarios reached, 0 unknown"),
    (
        counting(False, 1_200, 0, 1_204, 0),
        "1,200 changed nodes",
        "0 of 1,204 scenarios reached, 0 unknown",
    ),
]


@pytest.mark.parametrize(("of", "changed", "rest"), NOT_LOOKED_AT)
def test_where_no_scenario_was_looked_at_the_first_line_says_so_and_the_document_does_not_change(
    of: dict[str, Any], changed: str, rest: str
) -> None:
    answer = made(of)
    assert first_line(answer) == f"answered  {changed}; no scenario was looked at"
    for at_terminal in (True, False):
        assert in_json(answer, at_terminal) == ("answered", f"{changed}; {rest}")


@pytest.mark.parametrize(
    "of",
    [
        counting(True, 1, 0, 3, 0),
        counting(True, 0, 0, 2, 2),
        counting(True, 1, 0, 2, 2),
        counting(True, 1, 1, 2, 0),
        counting(False, 0, 0, 0, 0),
        counting(False, 1, 0, 0, 0),
        counting(True, 1, 0, 0, 0),
    ],
    ids=[
        "every scenario was looked at and none is reached",
        "nothing changed on the map and every scenario is unknown",
        "every scenario is unknown",
        "one is reached",
        "a map with no scenario, nothing changed",
        "a map with no scenario, one changed node with no path to the agent",
        "a map with no scenario, one changed node that reaches the agent",
    ],
)
def test_in_every_other_case_the_first_line_is_the_document_s_sentence(of: dict[str, Any]) -> None:
    answer = made(of)
    nodes = "node" if of["changed"] == 1 else "nodes"
    sentence = (
        f"{of['changed']} changed {nodes}; {of['reached']} of {of['total']} scenarios reached,"
        f" {of['unknown']} unknown"
    )
    assert first_line(answer) == f"answered  {sentence}"
    for at_terminal in (True, False):
        assert in_json(answer, at_terminal) == ("answered", sentence)


# --- a count and its word ---------------------------------------------------------------------------

HELD = [
    (counting(True, 1, 0, 2, 2), ["1 changed node;", "0 of 2 scenarios", "2 unknown"]),
    (counting(True, 0, 0, 14, 14), ["0 changed nodes;", "0 of 14 scenarios", "14 unknown"]),
    (counting(True, 12, 3, 104, 1), ["12 changed nodes;", "3 of 104 scenarios", "1 unknown"]),
    (
        counting(True, 1_200, 1_100, 1_204, 1_000),
        ["1,200 changed nodes;", "1,100 of 1,204 scenarios", "1,000 unknown"],
    ),
    (counting(False, 1, 0, 3, 0), ["1 changed node;"]),
    (counting(False, 1_200, 0, 1_204, 0), ["1,200 changed nodes;"]),
]


@pytest.mark.parametrize("width", range(40, 101))
def test_a_count_of_the_first_line_is_never_parted_from_its_word(width: int) -> None:
    for of, held in HELD:
        answer = made(of)
        head = lines.plain(answer, width).split("\n\n")[0].split("\n")
        for unit in held:
            assert any(unit in line for line in head), f"{unit!r} is parted at {width}: {head}"
        assert all(len(line) <= width for line in head), head
        assert first_line(answer, width) == first_line(answer), "the words differ by width"


def test_the_first_line_is_broken_no_earlier_than_it_has_to_be() -> None:
    first = "answered  1 changed node; 0 of 2 scenarios reached, 2 unknown"
    answer = made(counting(True, 1, 0, 2, 2))
    for width, head in {
        61: [first],
        60: ["answered  1 changed node; 0 of 2 scenarios reached,", "  2 unknown"],
        51: ["answered  1 changed node; 0 of 2 scenarios reached,", "  2 unknown"],
        50: ["answered  1 changed node; 0 of 2 scenarios", "  reached, 2 unknown"],
        42: ["answered  1 changed node; 0 of 2 scenarios", "  reached, 2 unknown"],
        41: ["answered  1 changed node;", "  0 of 2 scenarios reached, 2 unknown"],
        40: ["answered  1 changed node;", "  0 of 2 scenarios reached, 2 unknown"],
    }.items():
        assert lines.plain(answer, width).split("\n\n")[0].split("\n") == head, width
