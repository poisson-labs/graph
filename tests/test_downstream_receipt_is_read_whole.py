"""`from_json` reads an answer's receipt by its format: every key there, each of its own kind.

The receipt is embedded as its own text and given back as that text, so a part of it that is
missing or wrong would reach whoever reads it. Every id in these texts is right, so that nothing but
the receipt's own shape can be what is refused.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D

KEYS = (
    *("schema", "id", "walk", "map", "change_set", "door", "keys", "connected", "statuses"),
    *("not_on_map", "outcomes", "nodes", "edges", "scenarios", "counts"),
)
STATUSES = ("connected", "dead_end", "pending_only", "no_path")
OUTCOMES = ("reached", "not_seen", "unknown")
COUNTS = (
    *("other_environment", "unnamed", "unnamed_remote", "no_destination", "message_unsided"),
    *("refused_pairs", "release_unpinned", "new_nodes", "hashed_names", "unlisted_rows"),
    "unmatched_count",
)
COUNTERS = ("not_on_map", "nodes", "edges", "scenarios")
NOT_COUNTS = (None, True, -1, 1.0, "1", [1])


@pytest.fixture(scope="module")
def text(tmp_path_factory: pytest.TempPathFactory) -> str:
    setup, repos = b.demo_checkouts(tmp_path_factory.mktemp("receipt"))
    layer = b.FIX / "demo" / "layer.json"
    made: str = D().to_json(b.ask(b.node("pricing"), setup=setup, repos=repos, layer=layer))
    return made


def with_receipt(text: str, edit: Callable[[dict[str, Any]], Any]) -> str:
    """The envelope with its receipt changed, the receipt's id and the envelope's made right."""
    made: str = ref.rebuild(text, receipt=ref.resealed(ref.raw_values(text)["receipt"], edit))
    return made


def refused(text: str) -> str:
    with pytest.raises(sysmap.InvalidMap) as caught:
        D().from_json(text)
    return str(caught.value)


def test_the_receipt_holds_the_keys_named_here(text: str) -> None:
    receipt = json.loads(ref.raw_values(text)["receipt"])
    held = [tuple(receipt), *(tuple(receipt[key]) for key in ("statuses", "outcomes", "counts"))]
    assert held == [KEYS, STATUSES, OUTCOMES, COUNTS]
    assert D().to_json(D().from_json(with_receipt(text, lambda _: None))) == text


@pytest.mark.parametrize("key", [key for key in KEYS if key not in ("schema", "id")])
def test_a_receipt_with_a_key_missing_is_refused(key: str, text: str) -> None:
    said = refused(with_receipt(text, lambda held: held.pop(key)))
    assert said == f"the receipt has no {key}"


@pytest.mark.parametrize(
    ("group", "key"),
    [
        *[("statuses", key) for key in STATUSES],
        *[("outcomes", key) for key in OUTCOMES],
        *[("counts", key) for key in COUNTS],
    ],
)
def test_so_is_one_with_a_count_missing_or_that_is_no_count(
    group: str, key: str, text: str
) -> None:
    said = refused(with_receipt(text, lambda held: held[group].pop(key)))
    assert said == f"the receipt's {group} has no {key}"
    for value in NOT_COUNTS:
        said = refused(with_receipt(text, lambda held, v=value: held[group].update({key: v})))
        assert said == f"the receipt's {group}.{key} is not a count"


@pytest.mark.parametrize("key", COUNTERS)
def test_so_is_one_whose_number_is_no_count(key: str, text: str) -> None:
    for value in NOT_COUNTS:
        said = refused(with_receipt(text, lambda held, v=value: held.update({key: v})))
        assert said == f"the receipt's {key} is not a count"


@pytest.mark.parametrize("door", ["not_a_door", "", "Node", None, 1, ["node"], {"node": 1}])
def test_an_unknown_door_is_refused(door: Any, text: str) -> None:
    said = refused(with_receipt(text, lambda held: held.update(door=door)))
    assert said == "the receipt's door is not a word this format knows"


@pytest.mark.parametrize(
    ("key", "values"),
    [
        ("change_set", (1, True, ["0123456789abcdef"])),
        ("keys", (None, "k", {"k": 1}, [1], [None])),
        ("connected", (None, 0, 1, "true")),
        ("statuses", (None, [], 4)),
        ("outcomes", (None, [], 3)),
        ("counts", (None, [], 11)),
        ("walk", (None, "0" * 16)),
        ("map", (None, "0" * 16)),
    ],
)
def test_a_value_of_another_kind_is_refused(key: str, values: Any, text: str) -> None:
    for value in values:
        refused(with_receipt(text, lambda held, v=value: held.update({key: v})))


def test_a_key_the_format_does_not_have_is_ignored(text: str) -> None:
    def add(held: dict[str, Any]) -> None:
        held["later"] = {"a": None}
        for group in ("statuses", "outcomes", "counts"):
            held[group]["later"] = "x"

    changed = with_receipt(text, add)
    assert D().from_json(changed).receipt == ref.raw_values(changed)["receipt"]
