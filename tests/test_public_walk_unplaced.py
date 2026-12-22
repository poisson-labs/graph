"""The public walk and an item on no node: an item whose public name the public map holds would
read as placed beside it, so `public_walk` refuses such a walk with `public_map`'s sentence."""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

import poisson_graph.map as sysmap
from poisson_graph._map_objects import Changed
from tests import map_reference as ref
from tests.public_form_helpers import doc, full_map, sha, walk_of, with_remote

SENTENCE = (
    "a name and its own hash are both on the map, and the public form would write the two as "
    "one name"
)


def _receipts(w: Any, m: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    full = json.loads(sysmap.receipt(w, m=m))
    public = json.loads(sysmap.receipt(sysmap.public_walk(w, m=m), m=sysmap.public_map(m)))
    return full, public


def _walk(m: Any, items: list[Changed]) -> Any:
    return sysmap.walk(
        m,
        door="node",
        changed=items,
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=[],
        declaration_changed=False,
    )


# --- refused -------------------------------------------------------------------------------------


def test_an_item_on_no_node_whose_hash_the_map_holds_as_a_name_is_refused() -> None:
    m = with_remote(full_map(), sha("Billing"))
    w = walk_of(m, "Billing")
    assert [n.name for n in w.not_on_map] == ["Billing"]
    with pytest.raises(sysmap.InvalidMap) as raised:
        sysmap.public_walk(w, m=m)
    assert str(raised.value) == SENTENCE
    assert "Billing" not in str(raised.value) and sha("Billing") not in str(raised.value)


def test_an_item_on_no_node_written_as_the_hash_of_a_name_the_public_map_hashes_is_refused() -> (
    None
):
    # the map holds Ledger, which the public form writes as its hash; the item is that hash
    m = with_remote(full_map(), "Ledger")
    w = walk_of(m, sha("Ledger"))
    assert [n.name for n in w.not_on_map] == [sha("Ledger")]
    with pytest.raises(sysmap.InvalidMap, match="a name and its own hash are both on the map"):
        sysmap.public_walk(w, m=m)


def test_the_refusal_holds_beside_an_item_that_is_placed() -> None:
    m = with_remote(full_map(), sha("Billing"))
    with pytest.raises(sysmap.InvalidMap):
        sysmap.public_walk(walk_of(m, "api", "Billing"), m=m)


def test_the_reference_refuses_the_same_walk() -> None:
    m = with_remote(full_map(), sha("Billing"))
    w = walk_of(m, "Billing")
    with pytest.raises(ref.Refused):
        ref.public_walk(doc(w), m=doc(m))


# --- taken, as before ----------------------------------------------------------------------------


def test_an_item_on_the_node_that_holds_the_hash_is_taken() -> None:
    m = with_remote(full_map(), sha("Billing"))
    w = walk_of(m, sha("Billing"))
    assert w.not_on_map == ()
    full, public = _receipts(w, m)
    assert full == public


def test_two_items_on_no_node_that_become_one_are_taken() -> None:
    m = full_map()
    w = walk_of(m, "Billing", sha("Billing"))
    assert len(w.not_on_map) == 2
    public = sysmap.public_walk(w, m=m)
    assert [i.name for i in public.input.items] == [sha("Billing")]
    assert {n.name for n in public.not_on_map} == {sha("Billing")}


def test_an_item_on_no_node_whose_hash_the_map_does_not_hold_is_taken() -> None:
    m = with_remote(full_map(), sha("Billing"))
    w = walk_of(m, "Payments")
    full, public = _receipts(w, m)
    assert full == public and full["not_on_map"] == 1


def test_an_item_of_another_environment_is_taken() -> None:
    m = with_remote(full_map(), sha("Billing"))
    other = Changed(name="api", change_kind=None, environment="staging", keys=(), events=())
    full, public = _receipts(_walk(m, [other]), m)
    assert full == public and full["not_on_map"] == 1


def test_a_walk_of_a_declared_name_is_taken() -> None:
    m = full_map()
    full, public = _receipts(walk_of(m, "api"), m)
    assert full == public


# --- one receipt -----------------------------------------------------------------------------------

_REMOTES = ["Ledger", "billing service", "payments", sha("Billing"), sha("api"), sha("x")]
_ITEMS = ["api", "bot", "lookup", "Billing", "Ledger", "payments", "x", "nothing"]
_ITEMS = _ITEMS + [sha(name) for name in _ITEMS + ["Ledger", "billing service"]]


@st.composite
def _pairs(draw: st.DrawFn) -> tuple[Any, list[Changed]]:
    m = full_map()
    for remote in draw(st.lists(st.sampled_from(_REMOTES), max_size=3, unique=True)):
        m = with_remote(m, remote)
    names = draw(st.lists(st.sampled_from(_ITEMS), min_size=1, max_size=4, unique=True))
    items = [
        Changed(
            name=name,
            change_kind=None,
            environment=draw(st.sampled_from([None, "production", "staging"])),
            keys=(f"k-{i}",),
            events=(),
        )
        for i, name in enumerate(names)
    ]
    return m, items


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_pairs())
def test_a_full_pair_and_its_public_pair_give_one_receipt_whenever_a_public_pair_can_be_made(
    pair: tuple[Any, list[Changed]],
) -> None:
    m, items = pair
    w = _walk(m, items)
    try:
        public_m = sysmap.public_map(m)
        public_w = sysmap.public_walk(w, m=m)
    except sysmap.InvalidMap as refused:
        assert str(refused) == SENTENCE
        return
    # two items the public form writes as one are one item of the public walk
    assume(len(public_w.input.items) == len(w.input.items))
    assert sysmap.receipt(w, m=m) == sysmap.receipt(public_w, m=public_m)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_pairs())
def test_the_public_walk_refuses_what_the_reference_refuses(
    pair: tuple[Any, list[Changed]],
) -> None:
    m, items = pair
    w = _walk(m, items)
    try:
        sysmap.public_map(m)
    except sysmap.InvalidMap:
        return  # the reference does not judge a map the public form cannot write
    try:
        sysmap.public_walk(w, m=m)
        code_refused = False
    except sysmap.InvalidMap:
        code_refused = True
    try:
        ref.public_walk(doc(w), m=doc(m))
        ref_refused = False
    except ref.Refused:
        ref_refused = True
    assert code_refused == ref_refused
