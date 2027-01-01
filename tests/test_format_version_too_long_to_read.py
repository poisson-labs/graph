"""A change or a change set whose format version has more digits than Python turns into a number,
4,300.

Each reader refuses it in the words it has for every `schema` that is not its own format, as the
readers of the map, the answer and the run layer do. A version that can be read as a number is
answered as before.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import sets_helpers as sh

LIMIT = 4300
TOO_LONG = {
    "one digit past it": "9" * (LIMIT + 1),
    "a version of 1 behind zeros": "0" * LIMIT + "1",
    "far past it": "1" * 50_000,
}


def read_change(schema: str) -> Any:
    return pu.from_json(json.dumps({**json.loads(pu.to_json(h.change())), "schema": schema}))


def a_set() -> Any:
    first = sh.ch("v0", "v1", 5)
    return sh.build([first], before=sh.before_point({sh.PRICING: "v0"}))


def read_set(schema: str) -> Any:
    return sh.S().from_json(json.dumps({**json.loads(sh.S().to_json(a_set())), "schema": schema}))


#: A reader, its format's name, the error it refuses with, and what it calls the document.
READERS: dict[str, tuple[Callable[[str], Any], str, Callable[[], type[Exception]], str]] = {
    "a change": (read_change, "poisson.change", lambda: pu.InvalidChange, "the change"),
    "a change set": (read_set, "poisson.change_set", lambda: sh.S().InvalidChangeSet, "the set"),
}


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("version", TOO_LONG)
def test_a_version_too_long_to_read_is_refused_in_the_words_of_a_schema_that_is_not_one(
    version: str, reader: str
) -> None:
    assert sys.get_int_max_str_digits() == LIMIT
    read, name, refusal, _ = READERS[reader]
    with pytest.raises(refusal()) as caught:
        read(f"{name}/{TOO_LONG[version]}")
    assert type(caught.value) is refusal()
    assert str(caught.value) == f"schema is not {name}/<n>"
    with pytest.raises(refusal()) as today:
        read(f"{name}/one")
    assert str(today.value) == str(caught.value), "a version that is no number has the same words"


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("version", ["2", "9" * LIMIT, "0" * (LIMIT - 1) + "2"])
def test_a_newer_version_that_can_be_read_is_answered_as_before(version: str, reader: str) -> None:
    read, name, _, what = READERS[reader]
    with pytest.raises(pu.NewerFormat) as caught:
        read(f"{name}/{version}")
    assert str(caught.value) == (
        f"{what} is written in format {name}/{version.lstrip('0')}, and this reader knows {name}/1"
    )


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("version", ["0", "01", "0" * (LIMIT - 1) + "1"])
def test_an_older_or_padded_version_is_answered_as_before(version: str, reader: str) -> None:
    read, name, refusal, _ = READERS[reader]
    with pytest.raises(refusal()) as caught:
        read(f"{name}/{version}")
    assert str(caught.value) == f"schema is not a format this reader knows ({name}/1)"


def test_the_version_each_reader_knows_is_still_read() -> None:
    assert read_change("poisson.change/1") == h.change()
    assert read_set("poisson.change_set/1") == a_set()


@pytest.mark.parametrize("version", TOO_LONG)
def test_a_set_that_holds_such_a_change_is_refused(version: str) -> None:
    document = json.loads(sh.S().to_json(a_set()))
    step = document["candidates"][0]["steps"][0]
    step["change"]["schema"] = f"poisson.change/{TOO_LONG[version]}"
    with pytest.raises(sh.S().InvalidChangeSet) as caught:
        sh.S().from_json(json.dumps(document))
    assert str(caught.value) == "a step's change is refused: schema is not poisson.change/<n>"
