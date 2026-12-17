"""Span names that match nothing, and span names that several nodes hold, on fixed batches.

A service name that matches nothing becomes a node of kind `service`, and a destination that
matches nothing a node of kind `channel`. When the two share a name they are two nodes, so a
producer or a consumer whose destination is its own undeclared service's name gives an edge
between them and refuses nothing. When that name is declared as a service, both ends land on
the declared service, where a destination may not land, and the pair is refused.

Models may share an alias, so one name can be held by several nodes. A refused sighting is
counted once in `refused_pairs`, however many nodes hold the names it gives. A client span whose
remote name is its own, an alias the two models share, is traffic within one node: no edge and no
count.

Each case is checked against the module and against the reference.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

SYSTEM = "SYS_FLOW"

DEPENDS: dict[str, Any] = {
    "the-agent": {
        "kind": "agent",
        "repo": "r0",
        "version_from": "git",
        "paths": ["agent"],
        "tools": [],
        "calls": ["api"],
        "cited": ["r0:src/the-agent/main.py:1"],
    },
    "api": {
        "kind": "service",
        "repo": "api",
        "tools": ["api_tool"],
        "version_from": "git",
        "cited": ["api:app.py:1"],
    },
    "worker": {
        "kind": "service",
        "repo": "worker",
        "tools": ["worker_tool"],
        "version_from": "git",
        "cited": ["worker:app.py:1"],
    },
}
ORDERS = {
    "orders": {
        "kind": "service",
        "repo": "orders",
        "tools": ["orders_tool"],
        "version_from": "git",
        "cited": ["orders:app.py:1"],
    },
}
MODELS = {
    "judge": {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/judge.py:3"]},
    "writer": {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/writer.py:3"]},
}  # fmt: skip

span = mh.span

PRODUCER = [span("a", "orders", kind="PRODUCER", operation="send", destination="orders")]
CONSUMER = [span("a", "orders", kind="CONSUMER", operation="process", destination="orders")]
BOTH = PRODUCER + [
    span("b", "orders", trace="t2", kind="CONSUMER", operation="process", destination="orders")
]
# A client span whose remote name is an alias two models share, and is its own name: inside one node.
SHARED_SELF = [span("a", "gpt-x", kind="CLIENT", remote="gpt-x")]
SHARED_SELF_TWICE = SHARED_SELF + [span("a", "gpt-x", trace="t2", kind="CLIENT", remote="gpt-x")]
# A consumer whose destination is an alias two models share: `consumes` does not allow a model.
SHARED_KINDS = [span("a", "worker", kind="CONSUMER", operation="process", destination="gpt-x")]

FED = [["channel:orders", "service:orders", "fed_by"]]
TAKES = [["service:orders", "channel:orders", "consumes"]]
NONE: list[list[str]] = []
MADE = ["channel:orders", "service:orders"]

UNDECLARED = [
    pytest.param(PRODUCER, FED, MADE, id="producer-to-its-own-name"),
    pytest.param(CONSUMER, TAKES, MADE, id="consumer-of-its-own-name"),
    pytest.param(BOTH, FED + TAKES, MADE, id="producer-and-consumer"),
]
DECLARED = [
    pytest.param(PRODUCER, 1, id="producer-to-its-own-name"),
    pytest.param(CONSUMER, 1, id="consumer-of-its-own-name"),
    pytest.param(BOTH, 2, id="producer-and-consumer"),
]
SHARED = [
    pytest.param(SHARED_SELF, 0, id="one-self-pair"),
    pytest.param(SHARED_SELF_TWICE, 0, id="the-same-self-pair-twice"),
    pytest.param(SHARED_KINDS, 1, id="kinds-the-relation-does-not-allow"),
]


def built(*more: dict[str, Any]) -> Any:
    depends = copy.deepcopy(DEPENDS)
    for one in more:
        depends.update(copy.deepcopy(one))
    return M().from_setup(**mh.args_of({"system": {"name": SYSTEM}, "depends": depends}))


def both(m: Any, spans: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    got = mh.doc(
        M().edges_from_spans(
            m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
        )
    )
    want = ref.edges_from_spans(
        mh.doc(m), spans=[mh.span_ref(s) for s in spans], origin="trace", source="trace"
    )
    return got, want


def traced(document: dict[str, Any]) -> list[list[str]]:
    return sorted(
        [e["dependent"], e["dependency"], e["relation"]]
        for e in document["edges"]
        if any(o["origin"] == "trace" for o in e["origins"])
    )


def added(m: Any, document: dict[str, Any]) -> list[str]:
    before = {n["id"] for n in mh.doc(m)["nodes"]}
    return sorted(n["id"] for n in document["nodes"] if n["id"] not in before)


@pytest.mark.parametrize(("spans", "edges", "nodes"), UNDECLARED)
def test_an_undeclared_service_and_destination_that_share_a_name_are_two_nodes_with_an_edge(
    spans: list[dict[str, Any]], edges: list[list[str]], nodes: list[str]
) -> None:
    m = built()
    got, want = both(m, spans)
    for document in (got, want):
        assert traced(document) == edges
        assert added(m, document) == nodes
        assert document["counts"]["refused_pairs"] == 0
        kinds = {n["id"]: n["kind"] for n in document["nodes"]}
        assert kinds["channel:orders"] == "channel" and kinds["service:orders"] == "service"
    mh.same(got, want)


@pytest.mark.parametrize(("spans", "refused"), DECLARED)
def test_when_the_name_is_declared_as_a_service_both_ends_land_on_it_and_the_pair_is_refused(
    spans: list[dict[str, Any]], refused: int
) -> None:
    m = built(ORDERS)
    got, want = both(m, spans)
    for document in (got, want):
        assert traced(document) == NONE
        assert added(m, document) == []
        assert document["counts"]["refused_pairs"] == refused
    mh.same(got, want)


@pytest.mark.parametrize(("spans", "refused"), SHARED)
def test_a_sighting_of_a_name_several_models_hold_is_counted_once_when_refused_and_not_at_all_inside_one_node(
    spans: list[dict[str, Any]], refused: int
) -> None:
    m = built(MODELS)
    holders = [n["id"] for n in mh.doc(m)["nodes"] if "gpt-x" in n["names"]]
    assert holders == ["model:judge", "model:writer"], "the two models do not share the alias"
    got, want = both(m, spans)
    for document in (got, want):
        assert traced(document) == NONE
        assert added(m, document) == []
        assert document["counts"]["refused_pairs"] == refused
    mh.same(got, want)
