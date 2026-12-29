"""How the plain lines are broken, and how the characters in them are written.

A line is broken only between two units: a name, a path, a count with its word, `and N more`, a
scenario with its runs, an option with its placeholder. The same words are printed at every
width. A value's characters that are not printable are written as backslash escapes, first, and
the lines are broken after that, so nothing a name or a path holds can move the terminal's cursor
or colour it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import plain_helpers as p
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

kit, many = p.kit, p.many


def units(answer: Any) -> set[str]:
    """Every unit of the answer's lines, from the reference: what no line may break."""
    out: set[str] = set()
    for _, sentences in want.statements(b.doc(answer)):
        for sentence in sentences:
            out |= {word.replace(want.HELD, " ") for word in sentence.split(" ")}
    return out


def content(line: str) -> str:
    """A line without its indent or its label."""
    return line[15:]


# --- the width ------------------------------------------------------------------------------------


@pytest.mark.parametrize("width", [100, 80, 60, 40])
def test_no_line_is_longer_than_the_width_but_one_that_holds_a_single_unit(
    width: int, kit: p.Kit
) -> None:
    longer = 0
    for asked in kit.asked:
        text = p.plain(asked.answer, width)
        head, _, rest = text.partition("\n\n")
        assert all(len(line) <= width for line in head.splitlines()), asked.name
        whole = units(asked.answer)
        for line in rest.splitlines():
            if len(line) > width:
                assert content(line) in whole, f"{asked.name}: {line!r}"
                longer += 1
    assert (longer > 0) == (width == 40), "the kit's names fit a line of 60 and not all one of 40"


@pytest.mark.parametrize("width", [39, 30, 10, 1, 0])
def test_below_40_columns_the_lines_are_those_of_40(width: int, kit: p.Kit) -> None:
    for asked in kit.asked[::7]:
        assert p.plain(asked.answer, width) == p.plain(asked.answer, 40), asked.name


def test_the_words_are_the_same_at_every_width(kit: p.Kit) -> None:
    for asked in kit.asked:
        words = p.flat(p.plain(asked.answer))
        for width in (120, 100, 80, 60, 48, 40, 10):
            assert p.flat(p.plain(asked.answer, width)) == words, f"{asked.name}, at {width}"


def odd_shapes(kit: p.Kit, many: Any) -> dict[str, Any]:
    """Answers that hold a unit of every sort that has a space in it."""
    nodes = {node.id: node for node in many.map.nodes}
    services = [i for i in nodes if i.startswith("service:")]
    runs = [p.scenario(f"case-{n:02d}", "reached", runs=1_500, reaching=1_200) for n in range(12)]
    return {
        "a long list": p.remade(
            many, walk={"scenarios": tuple(runs), "downstream": tuple(map(p.reached, services))}
        ),
        "too few runs": p.remade(
            many,
            walk={"scenarios": (p.scenario("case-01", "unknown", "too_few_runs", runs=2),)},
            asked={"min_runs": 1_000},
        ),
        "one scenario not looked at": p.remade(
            many, walk={"connected": False, "scenarios": ()}, total=1
        ),
        "merge bases": p.remade(
            kit.answer("history, a pull request from feature"),
            asked={"merge_bases": tuple(f"{n:040x}" for n in range(1, 4))},
        ),
        "everything left out": p.remade(
            many,
            paths=["app:docs/my own notes.md", "app:docs/a b c d e f g h i j k l m n o p.md"],
            asked={
                **p.given(1_200, 1),
                "ask": "working_tree",
                "repos": (p.repo("app"), p.repo("other", looked_at=False)),
            },
        ),
        "files": p.remade(many, asked=p.given(1_200, 2)),
        "a name with spaces": p.remade(many, asked={"name": "look up an order for a person"}),
    }


def test_no_unit_is_ever_broken_across_two_lines(kit: p.Kit, many: Any) -> None:
    held = set()
    for name, answer in odd_shapes(kit, many).items():
        spaced = {unit for unit in units(answer) if " " in unit}
        assert spaced, name
        held |= {" ".join(w for w in unit.split(" ") if not w[:1].isdigit()) for unit in spaced}
        for width in range(40, 121):
            lines = [content(line) for line in p.plain(answer, width).splitlines()]
            for unit in spaced:
                assert any(unit in line for line in lines), f"{name}, at {width}: {unit!r}"
    for words in ("scenario", "runs", "more merge bases", "files", "repo", "tool:", "services:"):
        assert any(words in unit for unit in held), f"no shape holds {words!r}"


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("a long list", "case-00 (1,200 of 1,500 runs),"),
        ("a long list", "and 4 more"),
        ("a long list", "12 scenarios:"),
        ("a long list", "and 1 more"),
        ("too few runs", "1,000 runs"),
        ("one scenario not looked at", "1 scenario"),
        ("merge bases", "2 more merge bases"),
        ("everything left out", "app:docs/my own notes.md"),
        ("everything left out", "app:docs/a b c d e f g h i j k l m n o p.md,"),
        ("everything left out", "(--here NAME,"),
        ("everything left out", "--repo NAME=PATH);"),
        ("everything left out", "(--repo NAME=PATH):"),
        ("files", "1,200 files;"),
        ("a name with spaces", "look up an order for a person;"),
    ],
)
def test_the_units_are(name: str, unit: str, kit: p.Kit, many: Any) -> None:
    """Named one by one, so the reference's own idea of a unit is held too."""
    answer = odd_shapes(kit, many)[name]
    for width in range(40, 121):
        text = p.plain(answer, width)
        assert unit in text, f"at {width}:\n{text}"


def test_a_scenario_with_its_runs_stands_whole_on_a_line_longer_than_the_width(many: Any) -> None:
    entries = (p.scenario("refund_request", "reached", runs=42, reaching=31),)
    lines = p.plain(p.remade(many, walk={"scenarios": entries}), 40).splitlines()
    whole = " " * 15 + "refund_request (31 of 42 runs)"
    assert whole in lines and len(whole) == 45
    assert lines[lines.index(whole) - 1] == "  reached      1 scenario:"


def test_a_long_path_stands_whole_on_a_line_of_its_own(many: Any) -> None:
    path = "app:" + "d/" * 41 + "f.py"
    assert len(path) == 90
    for width in (40, 80):
        lines = p.plain(p.remade(many, paths=[path, "app:z.py"]), width).splitlines()
        assert f"{' ' * 15}{path}," in lines
        assert lines[lines.index(f"{' ' * 15}{path},") + 1].startswith(f"{' ' * 15}app:z.py")


@pytest.mark.parametrize("width", [40, 80])
def test_the_first_unit_stands_on_its_label_s_line_though_it_is_wider(
    width: int, kit: p.Kit
) -> None:
    long = "n" * 90
    answer = p.remade(kit.answer("demo/poisson.toml no such node"), nearest=[long, "pricing"])
    lines = p.plain(answer, width).splitlines()
    assert f"  nearest      {long}," in lines
    assert f"{' ' * 15}pricing" in lines


# --- the characters -------------------------------------------------------------------------------


def safe(text: str) -> None:
    for ch in text:
        assert ch == "\n" or not (ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F), repr(ch)


ODD_NAMES = [
    ("a\x1b[31mred", r"a\x1b[31mred"),
    ("ring\x07", r"ring\x07"),
    ("over\rwritten", r"over\rwritten"),
    ("a\ttab", r"a\ttab"),
    ("line\nbreak", r"line\nbreak"),
    ("turned\u202eround", r"turned\u202eround"),
    ("gone\x7f", r"gone\x7f"),
    ("c1\x9b31m", r"c1\x9b31m"),
    ("no\xa0break", r"no\xa0break"),
    ("back\\slash", "back\\slash"),
    ("caf\xe9 \u65e5\u672c", "caf\xe9 \u65e5\u672c"),
    ("\ufffd.py", "\ufffd.py"),
]


@pytest.mark.parametrize(("name", "printed"), ODD_NAMES, ids=[ascii(n) for n, _ in ODD_NAMES])
def test_a_name_is_shown_with_what_is_not_printable_as_its_escape(
    name: str,
    printed: str,
    kit: p.Kit,
    many: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p.calm(monkeypatch, kit.trio["app"])
    got = p.at_terminal(capsys, monkeypatch, name, "--here", "app")
    assert (got.code, got.err) == (0, "")
    assert f"  asked        the node {printed}; environment local\n" in got.out
    safe(got.out)
    made = p.plain(p.remade(many, asked={"name": name}, paths=[f"app:{name}"]))
    assert p.page(made).under("asked") == [f"the node {printed}; environment local"]
    assert p.page(made).under("incomplete")[0] == f"1 file on no node of the map: app:{printed}"
    safe(made)


def test_all_the_odd_characters_together_reach_a_terminal_as_escapes(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    p.calm(monkeypatch, kit.trio["app"])
    name = "x\x1b[2J\x07\r\ty\u202ez"
    got = p.at_terminal(capsys, monkeypatch, name, "--here", "app")
    assert (got.code, got.err) == (0, "")
    assert got.out.startswith("no match  the name matches no node on the map\n\n")
    assert r"the node x\x1b[2J\x07\r\ty\u202ez;" in got.out
    safe(got.out)


def test_half_a_surrogate_pair_in_a_path_is_shown_and_never_raises(many: Any) -> None:
    text = p.plain(p.remade(many, paths=["app:bad\udc80name"]), 80)
    assert r"app:bad\udc80name" in text
    text.encode("utf-8")


def test_a_path_that_is_not_utf_8_is_shown_as_the_answer_holds_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = r.World(tmp_path).build(
        "app",
        [["setup", "more/trio.toml"], ["index_raw", "6e6f7465ff2e6d64"], ["commit", "a"]],
    )
    app.settle()
    p.calm(monkeypatch, app.root)
    got = p.at_terminal(capsys, monkeypatch, "--working-tree", "--here", "app")
    assert "1 file on no node of the map: app:note\ufffd.md\n" in got.out, got


@pytest.mark.parametrize(
    ("encoding", "name", "printed"),
    [
        ("ascii", "caf\xe9", r"caf\xe9"),
        ("ascii", "\u65e5\u672c", r"\u65e5\u672c"),
        ("ascii", "\U0001f600", r"\U0001f600"),
        ("latin-1", "caf\xe9 \u65e5", "caf\xe9 \\u65e5"),
        ("utf-8", "caf\xe9 \u65e5", "caf\xe9 \u65e5"),
    ],
)
def test_a_character_the_terminal_s_encoding_cannot_write_is_written_as_its_escape(
    encoding: str,
    name: str,
    printed: str,
    kit: p.Kit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p.calm(monkeypatch, kit.trio["app"])
    got = p.at_terminal(
        capsys, monkeypatch, name, "--here", "app", stream=p.StandIn(encoding=encoding)
    )
    assert (got.code, got.err) == (0, "")
    assert f"  asked        the node {printed}; environment local\n" in got.out


def test_a_name_that_grows_past_the_width_when_it_is_escaped_stands_whole_on_one_line(
    many: Any,
) -> None:
    name = "\x1b" * 30
    lines = p.plain(p.remade(many, asked={"name": name}), 80).splitlines()
    at = lines.index("  asked        the node")
    assert lines[at + 1] == " " * 15 + r"\x1b" * 30 + ";"
    assert lines[at + 2] == " " * 15 + "environment local"
