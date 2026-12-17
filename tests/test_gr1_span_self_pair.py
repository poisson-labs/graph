"""A span pair whose two ends land on one node, on fixed batches.

Such a pair gives no edge and no node. Two service names that land on one node, from a call, a
client span's remote name or a message link with no destination, are traffic within that node:
they are counted nowhere as a pair, whether they are the same name, the system's name and the
agent table's name, or a name and an alias. The two spans of such a link are each counted in
`no_destination`, as a message span with no destination that pairs with nothing is. A destination
that lands on its own service's node is different: a destination lands only on a channel, so the
pair is of kinds the relation does not allow and its sighting is counted in `refused_pairs`. Each
case is checked against the module and against the reference, so it does not depend on what the
generated batches happen to hold.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

# The agent's table is not named as the system is, so the agent's node is `agent:SYS_FLOW` and
# `the-agent` is one of its aliases.
SYSTEM, AGENT, API = "SYS_FLOW", "agent:SYS_FLOW", "service:api"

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
        "names": ["api-v1"],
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

span = mh.span

# An agent span whose child span names the agent's own system (the case first seen).
OWN_SYSTEM = [span("a", "the-agent", kind="SERVER"), span("b", SYSTEM, parent="a", kind="SERVER")]
# The same pair, seen in two traces of one batch.
TWICE = OWN_SYSTEM + [
    span("a", "the-agent", trace="t2", kind="SERVER"),
    span("b", SYSTEM, trace="t2", parent="a", kind="SERVER"),
]
# A service span whose child span names one of the service's aliases.
ALIAS = [span("a", "api", kind="SERVER"), span("b", "api-v1", parent="a", kind="SERVER")]
# A client span whose remote name is its own service's, and one whose remote name is its alias.
OWN_REMOTE = [span("a", "api", kind="CLIENT", remote="api")]
ALIAS_REMOTE = [span("a", "api", kind="CLIENT", remote="api-v1")]
# A producer whose destination is its own service's alias: a destination lands only on a channel.
OWN_DESTINATION = [span("a", "api", kind="PRODUCER", operation="send", destination="api-v1")]
# A consumer linked to a producer with no destination, the two named for one service.
LINKED = [
    span("a", "api", kind="PRODUCER", operation="send"),
    span("b", "api-v1", trace="t2", kind="CONSUMER", operation="process", links=[["t1", "a"]]),
]
# Two different nodes of kinds the relation allows: an edge, nothing refused.
ALLOWED = [span("a", "the-agent", kind="SERVER"), span("b", "api", parent="a", kind="SERVER")]
# A consumer whose destination is a service's name: `consumes` does not allow a service there.
KINDS = [span("a", "worker", kind="CONSUMER", operation="process", destination="api")]

NONE: list[list[str]] = []
CASES = [
    pytest.param(OWN_SYSTEM, NONE, {"refused_pairs": 0}, id="child-names-the-agent-s-system"),
    pytest.param(TWICE, NONE, {"refused_pairs": 0}, id="the-same-pair-twice-in-one-batch"),
    pytest.param(ALIAS, NONE, {"refused_pairs": 0}, id="child-names-an-alias"),
    pytest.param(OWN_REMOTE, NONE, {"refused_pairs": 0, "unnamed_remote": 0}, id="remote-name-is-its-own"),
    pytest.param(ALIAS_REMOTE, NONE, {"refused_pairs": 0, "unnamed_remote": 0}, id="remote-name-is-its-alias"),
    pytest.param(OWN_DESTINATION, NONE, {"refused_pairs": 1}, id="destination-is-its-own-alias"),
    pytest.param(LINKED, NONE, {"refused_pairs": 0, "no_destination": 2}, id="linked-pair-on-one-node"),
    pytest.param(ALLOWED, [[AGENT, API, "calls"]], {"refused_pairs": 0}, id="two-nodes-of-allowed-kinds"),
    pytest.param(KINDS, NONE, {"refused_pairs": 1}, id="kinds-the-relation-does-not-allow"),
]  # fmt: skip


def built() -> Any:
    return M().from_setup(
        **mh.args_of({"system": {"name": SYSTEM}, "depends": copy.deepcopy(DEPENDS)})
    )


def traced(document: dict[str, Any]) -> list[list[str]]:
    return sorted(
        [e["dependent"], e["dependency"], e["relation"]]
        for e in document["edges"]
        if any(o["origin"] == "trace" for o in e["origins"])
    )


@pytest.mark.parametrize(("spans", "edges", "counts"), CASES)
def test_a_pair_on_one_node_gives_no_edge_and_no_node_and_is_refused_only_when_its_kinds_are(
    spans: list[dict[str, Any]], edges: list[list[str]], counts: dict[str, int]
) -> None:
    m = built()
    got = mh.doc(
        M().edges_from_spans(
            m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
        )
    )
    want = ref.edges_from_spans(
        mh.doc(m), spans=[mh.span_ref(s) for s in spans], origin="trace", source="trace"
    )
    for document in (got, want):
        assert traced(document) == edges
        assert {name: document["counts"][name] for name in counts} == counts
        assert not any(e["dependent"] == e["dependency"] for e in document["edges"])
        if not edges:  # a refused pair makes no node
            assert [n["id"] for n in document["nodes"]] == [n["id"] for n in mh.doc(m)["nodes"]]
    mh.same(got, want)


def test_the_agent_s_table_name_and_the_system_s_name_are_one_node() -> None:
    nodes = {n["id"]: n for n in mh.doc(built())["nodes"]}
    assert "the-agent" in nodes[AGENT]["names"] and "api-v1" in nodes[API]["names"]
