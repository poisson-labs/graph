"""An answer's map, walk and receipt name one map: the one written beside them.

A stored map may hold a field this version does not know. It is read, and it is written without the
field, so its id changes. The walk and the receipt of an answer then name the id of the map as the
answer writes it. The same holds for an answer that is read back and written again.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D

STORED = b.stored_map()


def _in_document(document: dict[str, Any]) -> None:
    document["made_by"] = {"name": "a later version", "parts": [1, 2.5, None]}


def _in_a_node(document: dict[str, Any]) -> None:
    document["nodes"][0]["colour"] = "red"


def _in_an_edge(document: dict[str, Any]) -> None:
    document["edges"][-1]["weight"] = 3


UNKNOWN: dict[str, Callable[[dict[str, Any]], None]] = {
    "in the document": _in_document,
    "in a node": _in_a_node,
    "in an edge": _in_an_edge,
}
ASKS: dict[str, Callable[[], Any]] = {
    "node": lambda: b.node("rates"),
    "files": lambda: b.files(pairs=[("platform", "services/orders/main.py"), ("other", "x.py")]),
}


def named(text: str) -> dict[str, str]:
    """The ids an envelope's three documents carry and name, read from its own text. Each document's
    id is checked to be its own."""
    raw = ref.raw_values(text)
    walk, receipt = json.loads(raw["walk"]), json.loads(raw["receipt"])
    return {
        "map": ref.id_of(raw["map"]),
        "walk's map": walk["map"],
        "receipt's map": receipt["map"],
        "walk": ref.id_of(raw["walk"]),
        "receipt's walk": receipt["walk"],
        "receipt": ref.id_of(raw["receipt"]),
    }


def one_map(text: str) -> str:
    """The one id the three documents give the map."""
    ids = named(text)
    assert ids["map"] == ids["walk's map"] == ids["receipt's map"]
    assert ids["walk"] == ids["receipt's walk"]
    return ids["map"]


@pytest.mark.parametrize("ask", ASKS)
@pytest.mark.parametrize("where", UNKNOWN)
def test_an_answer_from_a_stored_map_with_an_unknown_field_is_read_back(
    where: str, ask: str, tmp_path: Path
) -> None:
    text = ref.resealed(STORED, UNKNOWN[where])
    stored = tmp_path / "map.json"
    stored.write_text(text)
    answer = b.ask(ASKS[ask](), map_file=stored)
    written = D().to_json(answer)
    assert one_map(written) == answer.map.id == answer.walk.map != ref.id_of(text)
    back = D().from_json(written)
    assert back == answer and back.map.id == answer.map.id and D().to_json(back) == written

    stored.write_text(STORED)
    plain = b.ask(ASKS[ask](), map_file=stored)
    assert answer == plain and written == D().to_json(plain)
    assert one_map(written) == ref.id_of(STORED), "a map written as we write it keeps its id"


def test_the_command_s_answer_from_such_a_map_is_read_back(tmp_path: Path) -> None:
    stored = tmp_path / "map.json"
    stored.write_text(ref.resealed(STORED, _in_document))
    done = b.command("rates", "--map", stored, "--min-runs", "30", cwd=tmp_path)
    assert (done.returncode, done.stderr) == (0, b"")
    text = done.stdout.decode().removesuffix("\n")
    assert one_map(text) == D().from_json(text).map.id
    words = c.with_json(["downstream", "rates", "--map", stored, "--min-runs", "30"])
    under = c.process(words, tmp_path)
    assert c.check_document("downstream", under)["answer"] == json.loads(text)


@pytest.mark.parametrize("where", UNKNOWN)
def test_a_map_read_and_written_on_its_own_carries_the_id_it_was_read_with(where: str) -> None:
    text = ref.resealed(STORED, UNKNOWN[where])
    read = sysmap.from_json(text)
    assert read.id == ref.id_of(text)
    assert sysmap.to_json(read) == STORED


def _envelope(part: str, tmp_path: Path) -> str:
    """An envelope another version could have written: a field this one does not know, in one of
    its three documents, and every id right."""
    stored = tmp_path / "map.json"
    stored.write_text(STORED)
    text = D().to_json(b.ask(b.node("rates"), map_file=stored))
    raw = ref.raw_values(text)
    m, walk, receipt = raw["map"], raw["walk"], raw["receipt"]
    if part == "map":
        m = ref.resealed(m, _in_a_node)
    walk = ref.resealed(
        walk,
        lambda d: d.update(map=ref.id_of(m), **({"later": [1]} if part == "walk" else {})),
    )
    receipt = ref.resealed(
        receipt,
        lambda d: d.update(
            map=ref.id_of(m), walk=ref.id_of(walk), **({"later": 1} if part == "receipt" else {})
        ),
    )
    made: str = ref.rebuild(text, map=m, walk=walk, receipt=receipt)
    return made


@pytest.mark.parametrize("part", ["map", "walk", "receipt"])
def test_an_answer_read_with_an_unknown_field_in_a_part_can_be_written_and_read_again(
    part: str, tmp_path: Path
) -> None:
    text = _envelope(part, tmp_path)
    read = D().from_json(text)
    assert read.id == ref.id_of(text) and read.map.id == named(text)["map"]
    written = D().to_json(read)
    assert one_map(written) == ref.id_of(STORED)
    again = D().from_json(written)
    assert again.map == read.map and D().to_json(again) == written
    assert (json.loads(again.receipt).get("later") == 1) is (part == "receipt")
