"""A stored map with a citation whose line has more digits than Python turns into a number, 4,300.

`map.from_json` refuses it with `InvalidMap`, in the words it has for every citation that is not
`repo:path:line`, and so does everything that reads a stored map through it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D

LIMIT = 4300
STORED = b.stored_map()
REFUSED = "a citation.at is not repo:path:line"
LINES = {
    "one digit past it": "9" * (LIMIT + 1),
    "a line of 1 behind zeros": "0" * LIMIT + "1",
    "far past it": "1" * 50_000,
}


def cited(line: str, which: int = 0) -> str:
    """The stored map with that line in one of its citations, sealed again."""

    def edit(document: dict[str, Any]) -> None:
        held = [e for edge in document["edges"] for o in edge["origins"] for e in o["cited"]]
        repo_and_path = held[which]["at"].rpartition(":")[0]
        held[which]["at"] = f"{repo_and_path}:{line}"

    return ref.resealed(STORED, edit)


@pytest.mark.parametrize("which", [0, -1], ids=["the first", "the last"])
@pytest.mark.parametrize("line", LINES)
def test_the_reader_refuses_the_map_in_the_words_it_has(line: str, which: int) -> None:
    with pytest.raises(sysmap.InvalidMap) as caught:
        sysmap.from_json(cited(LINES[line], which))
    assert str(caught.value) == REFUSED
    with pytest.raises(sysmap.InvalidMap) as today:
        sysmap.from_json(cited("one", which))
    assert str(today.value) == REFUSED, "a line that is no number has the same words"


def test_the_longest_line_that_is_read_is_read_as_before() -> None:
    text = cited("1" * LIMIT)
    assert sysmap.to_json(sysmap.from_json(text)) == text


def test_an_answer_that_holds_such_a_map_is_refused(tmp_path: Path) -> None:
    stored = tmp_path / "map.json"
    stored.write_text(STORED)
    written = D().to_json(b.ask(b.node("rates"), map_file=stored))
    held = ref.raw_values(written)["map"]
    own = json.loads(written)["id"]
    blank = written.replace(f'"id": "{own}"', '"id": ""', 1)
    assert blank.count(held) == 1 and ref.seal(blank) == written
    for line in (*LINES.values(), "one"):
        with pytest.raises(sysmap.InvalidMap) as caught:
            D().from_json(ref.seal(blank.replace(held, cited(line))))
        assert str(caught.value) == REFUSED


@pytest.mark.parametrize("line", LINES)
def test_the_command_refuses_the_file(
    line: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stored = tmp_path / "map.json"
    stored.write_text(cited(LINES[line]))
    ran = c.main(capsys, "downstream", "rates", "--map", stored)
    stored.write_text(cited("one"))
    today = c.main(capsys, "downstream", "rates", "--map", stored)
    assert (ran.code, ran.out) == (1, "") and ran == today
    stored.write_text(cited(LINES[line]))
    under = c.main(capsys, *c.with_json(["downstream", "rates", "--map", stored]))
    document = c.check_document("downstream", under)
    assert document["verdict"] == "refused" and json.dumps(document).count("9" * 20) == 0
