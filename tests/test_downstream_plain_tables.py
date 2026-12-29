"""The plain answer's own tables against the walk's, and answers that the envelope's reader takes
though no walk makes them.

The plain lines have one sentence for each reason a scenario's outcome is not known, and one pair
of words for each kind of node. A reason or a kind added to the walk and not to those tables would
either be dropped from the lines without a word or end the command, so the tables are held equal
here.

`from_json` checks an envelope's shape, not that its parts agree: it takes a pull-request ask with
no merge base, a node ask with no name. `plain` prints such an answer with the missing part left
out, and never raises.

The answers are read from the stored worked examples, so nothing here starts git.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any

import pytest

from poisson_graph import _map_objects as objects
from poisson_graph.downstream import from_json, to_json
from poisson_graph.downstream import _plain as lines

EXAMPLES = Path(__file__).parent / "fixtures" / "downstream" / "asks" / "worked-examples.json"
JSON_LINE = "  json         add --json, or pipe the output, to get the whole answer"
ID = "0123456789abcdef0123456789abcdef01234567"


def example(number: int) -> Any:
    """One stored answer, by its number in the worked examples."""
    for entry in json.loads(EXAMPLES.read_text()):
        if str(entry["id"]) == str(number):
            return from_json(entry["envelope"])
    raise AssertionError(f"no worked example {number}")


def asked_as(answer: Any, **parts: Any) -> Any:
    return dataclasses.replace(answer, asked=dataclasses.replace(answer.asked, **parts))


def flat(text: str) -> str:
    """The words with every line break and its indent as one space."""
    return re.sub(r"\n +", " ", text)


def line_under(text: str, label: str) -> str:
    found = [line for line in text.split("\n") if line.startswith(f"  {label:<11}  ")]
    assert len(found) == 1, text
    return found[0][15:]


def test_every_reason_an_outcome_is_not_known_for_has_its_sentence() -> None:
    assert tuple(lines._WHY) == objects.UNKNOWN_REASONS


def test_every_kind_of_node_but_a_scenario_has_its_words_in_the_walk_s_order() -> None:
    assert tuple(lines._KIND_WORDS) == tuple(k for k in objects.NODE_KINDS if k != "scenario")


REPO = {
    "repo": "app",
    "declared": True,
    "known": True,
    "holds_node": True,
    "looked_at": True,
    "reason": None,
    "compared_from": ID,
}
UNREAD = {**REPO, "looked_at": False, "reason": "not_a_checkout", "compared_from": None}
PULL = {"ask": "pull_request", "name": None, "repos": (REPO,), "head": ID, "merge_bases": (ID,)}
TREE = {"ask": "working_tree", "name": None, "repos": (REPO,), "since": ID, "home": "app"}
END = "; environment local; as of 2026-11-12T10:00:00Z"


@pytest.mark.parametrize(
    ("parts", "line"),
    [
        (PULL, "the commits of app from 0123456789ab to 0123456789ab"),
        ({**PULL, "merge_bases": None}, "the commits of app to 0123456789ab"),
        ({**PULL, "merge_bases": ()}, "the commits of app to 0123456789ab"),
        ({**PULL, "head": None}, "the commits of app from 0123456789ab"),
        ({**PULL, "repos": ()}, "the commits from 0123456789ab to 0123456789ab"),
        ({**PULL, "repos": (UNREAD,)}, "the commits from 0123456789ab to 0123456789ab"),
        ({**PULL, "repos": (), "head": None, "merge_bases": None}, "the commits"),
        (TREE, "the uncommitted changes in app, and the commits of app since 0123456789ab"),
        (
            {**TREE, "home": None},
            "the uncommitted changes in app, and the commits since 0123456789ab",
        ),
        ({"ask": "node", "name": None}, "the node"),
        ({"ask": "node", "name": None, "change_kind": "config"}, "the node, change kind config"),
        ({"ask": "files", "name": None, "files": None}, "0 files"),
    ],
)
def test_an_answer_no_walk_makes_is_printed_with_the_missing_part_left_out(
    parts: dict[str, Any], line: str
) -> None:
    answer = asked_as(example(1), **parts)
    read = from_json(to_json(answer))
    wide = lines.plain(answer, 200)
    assert line_under(wide, "asked") == line + END
    assert wide.endswith(JSON_LINE + "\n")
    assert lines.plain(read, 200) == wide, "the reader gives another answer back"
    for width in (80, 40, 0):
        assert flat(lines.plain(answer, width)) == flat(wide), "the words differ by width"


def test_a_node_the_map_does_not_list_is_printed_under_its_own_kind_and_not_dropped() -> None:
    answer = example(1)
    ghost = dataclasses.replace(answer.walk.changed[0], node="job:nightly")
    walk = dataclasses.replace(answer.walk, changed=(*answer.walk.changed, ghost))
    got = lines.plain(dataclasses.replace(answer, walk=walk), 200)
    assert line_under(got, "changed") == "1 service: pricing; 1 job: nightly"


ODD_PATHS = (
    "app:docs/a\x1b[31mred.md",
    "app:notes/new\nline.txt",
    "app:src/tab\there.py",
    "app:a\x00b\x7fc\x9bd\u200be/f.py",
    "app:plain/file.py",
    "app:more\r\n\x1b]0;title\x07.md",
)


@pytest.mark.parametrize("width", range(40, 101))
def test_a_name_is_escaped_before_the_lines_are_laid_out(width: int) -> None:
    # Escaped after the layout, a line is as long as its unescaped characters allowed: one past
    # the window for each character whose escape is longer than it looked, or broken early.
    answer = example(1)
    inside = dataclasses.replace(
        answer.walk.input, unmatched_paths=ODD_PATHS, unmatched_count=len(ODD_PATHS)
    )
    walk = dataclasses.replace(answer.walk, input=inside)
    got = lines.plain(dataclasses.replace(answer, walk=walk), width)
    assert all(one.isprintable() for one in got.replace("\n", "")), got
    for odd in (r"a\x1b[31mred.md", r"new\nline.txt", r"tab\there.py", r"a\x00b\x7fc\x9bd\u200be"):
        assert odd in got
    held = got.split("\n")
    first = next(i for i, line in enumerate(held) if line.startswith("  incomplete  "))
    last = next(i for i, line in enumerate(held) if line.strip().startswith("what that reaches"))
    listed = held[first:last]
    assert " ".join(line.strip() for line in listed).count("app:") == len(ODD_PATHS)
    for line, under in zip(listed, listed[1:], strict=False):
        assert len(line) + 1 + len(under.split()[0]) > width, f"broken early:\n{got}"
    for line in listed[1:]:
        assert len(line) <= width or len(line.split()) == 1, f"past the window:\n{got}"
