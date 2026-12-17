"""Where the names a batch of spans gives are placed, on fixed batches.

- Two service names that land on one node are traffic within that node. A call, a client span's
  remote name or a message link with no destination whose two names are one name, a node's name
  and an alias, two aliases, or the agent table's name and the system's name gives no edge and no
  node and is counted nowhere as a pair, whether or not any node holds the name. This is decided
  for the whole pair of names first: two names that share a holder are inside it, whatever their
  other holders are. The two spans of such a link are each counted in `no_destination`.
- A destination lands only on a channel. A destination that lands on its own service's node, or on
  any node that is not a channel, gives no edge and no node and is counted once in
  `refused_pairs`, on the producer side as on the consumer side.
- A name several nodes hold is placed on every one of them: one sighting gives an edge to each
  holder the relation allows, each edge's origin carrying every sighting, and a sighting with any
  pair of holders refused is counted once, the allowed pairs still giving their edges.
- Where a channel and a node that is not a channel hold one name, a destination is placed on the
  channel and a service name on the other, so a batch read again on its own result gives the
  same map and the same counts.
- Holders are read from the map given only, never from a node the same batch makes, so the order
  the spans arrive in never changes where a name lands.

Every case is a literal batch with the edges, origins, made nodes and six span counts it gives
written out here, and is checked three ways: the module against the written values, the
reference against the written values, and the module against the reference, so none of it
depends on what generated batches happen to hold.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import Any

import pytest

from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

SYSTEM = "SYS_FLOW"
AGENT, API, WORKER = "agent:SYS_FLOW", "service:api", "service:worker"
JUDGE, WRITER, ALPHA, CRITIC = "model:judge", "model:writer", "model:alpha", "model:critic"
ORDERS_CHANNEL, ORDERS_SERVICE = "channel:orders", "service:orders"
T0, T1, T2 = "2026-11-12T11:00:00Z", "2026-11-12T11:01:00Z", "2026-11-12T11:02:00Z"
NEXT_DAY = "2026-11-13T11:00:00Z"
SIX = (
    "other_environment",
    "unnamed",
    "unnamed_remote",
    "no_destination",
    "message_unsided",
    "refused_pairs",
)

# The agent's table is not named as the system is, so the agent's node is `agent:SYS_FLOW` and
# `the-agent` is its alias; `api` has the alias `api-v1`.
FIRST: dict[str, Any] = {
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
JUDGE_TABLE = {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/judge.py:3"]}  # fmt: skip
WRITER_TABLE = {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/writer.py:3"]}  # fmt: skip
CRITIC_TABLE = {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/critic.py:3"]}  # fmt: skip
MAPS: dict[str, dict[str, Any]] = {
    "first": {},
    # two models that share the request name gpt-x
    "models": {"judge": JUDGE_TABLE, "writer": WRITER_TABLE},
    # the same, with the writer's table named alpha, so that it comes before judge in id order
    "renamed": {"alpha": WRITER_TABLE, "judge": JUDGE_TABLE},
    # three models that share gpt-x
    "three": {"judge": JUDGE_TABLE, "writer": WRITER_TABLE, "critic": CRITIC_TABLE},
}

span = mh.span


def built(name: str) -> Any:
    depends = copy.deepcopy(FIRST)
    depends.update(copy.deepcopy(MAPS[name]))
    return M().from_setup(**mh.args_of({"system": {"name": SYSTEM}, "depends": depends}))


def counted(**nonzero: int) -> dict[str, int]:
    """All six span counts: zero but for those named."""
    assert set(nonzero) <= set(SIX)
    return {name: nonzero.get(name, 0) for name in SIX}


def seen(
    dependent: str,
    relation: str,
    dependency: str,
    *,
    count: int = 1,
    first: str = T0,
    last: str = T0,
    by_caller: bool = False,
    bridged: bool = False,
) -> list[Any]:
    """An edge this batch states, with its trace origin."""
    return [dependent, relation, dependency, count, first, last, by_caller, bridged]


def traced(document: dict[str, Any]) -> list[list[Any]]:
    return sorted(
        [
            e["dependent"],
            e["relation"],
            e["dependency"],
            o["count"],
            o["first_seen"],
            o["last_seen"],
            o["named_by_caller"],
            o["through_unnamed"],
        ]
        for e in document["edges"]
        for o in e["origins"]
        if o["origin"] == "trace"
    )


def made(m: Any, document: dict[str, Any]) -> list[str]:
    """The nodes the batch added to the map it was read on."""
    before = {n["id"] for n in mh.doc(m)["nodes"]}
    return sorted(n["id"] for n in document["nodes"] if n["id"] not in before)


def read_both(m: Any, spans: list[dict[str, Any]]) -> tuple[Any, dict[str, Any]]:
    """The module's map after the batch, and the reference's document, given the module's map."""
    got = M().edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
    )
    want = ref.edges_from_spans(
        mh.doc(m), spans=[mh.span_ref(s) for s in spans], origin="trace", source="trace"
    )
    return got, want


def check(
    m: Any,
    spans: list[dict[str, Any]],
    edges: list[list[Any]],
    nodes: list[str],
    counts: dict[str, int],
) -> Any:
    """The batch on `m`, against the written values by the module and by the reference, and the
    module against the reference. Returns the module's map."""
    got, want = read_both(m, spans)
    for document in (mh.doc(got), want):
        assert traced(document) == sorted(edges)
        assert made(m, document) == sorted(nodes)
        assert {name: document["counts"][name] for name in SIX} == counts
        assert not any(e["dependent"] == e["dependency"] for e in document["edges"])
    mh.same(mh.doc(got), want)
    return got


# --- the batches ------------------------------------------------------------------------------------

SAME_NAME_CALL = [span("a", "api", kind="SERVER"), span("b", "api", parent="a", kind="SERVER")]
ALIAS_CALL = [span("a", "api", kind="SERVER"), span("b", "api-v1", parent="a", kind="SERVER")]
AGENT_NAMES = [span("a", "the-agent", kind="SERVER"), span("b", SYSTEM, parent="a", kind="SERVER")]
AGENT_NAMES_TWICE = AGENT_NAMES + [
    span("a", "the-agent", trace="t2", kind="SERVER"),
    span("b", SYSTEM, trace="t2", parent="a", kind="SERVER"),
]
THROUGH_NAMELESS = [
    span("a", "api", kind="SERVER"),
    span("x", None, parent="a"),
    span("b", "api-v1", parent="x", kind="SERVER"),
]
OWN_REMOTE = [
    span("a", "api", kind="CLIENT", remote="api"),
    span("c", "api", trace="t2", kind="CLIENT", remote="api-v1"),
]
UNDECLARED_SELF = [span("a", "zed", kind="CLIENT", remote="zed")]
LINKED_SAME = [
    span("a", "api", kind="PRODUCER", operation="send"),
    span("b", "api", trace="t2", kind="CONSUMER", operation="process", links=[["t1", "a"]]),
]
LINKED_ALIAS = [
    span("a", "api", kind="PRODUCER", operation="send"),
    span("b", "api-v1", trace="t2", kind="CONSUMER", operation="process", links=[["t1", "a"]]),
]
LINKED_INSIDE_AND_REAL = LINKED_ALIAS + [
    span("c", "worker", trace="t3", kind="CONSUMER", operation="process", links=[["t1", "a"]])
]
OWN_DESTINATION = [span("a", "api", kind="PRODUCER", operation="send", destination="api-v1")]
SHARED_ONE = [span("a", "api", kind="CLIENT", remote="gpt-x")]
SHARED_TWO = SHARED_ONE + [span("a", "api", trace="t2", kind="CLIENT", remote="gpt-x", at=T1)]
SHARED_CHILD = [span("a", "api", kind="SERVER"), span("b", "gpt-x", parent="a", kind="SERVER")]
SHARED_CALLER = [span("a", "gpt-x", kind="SERVER"), span("b", "worker", parent="a", kind="SERVER")]
SHARED_SELF = [span("a", "gpt-x", kind="CLIENT", remote="gpt-x")]
SHARED_DESTINATION = [
    span("a", "worker", kind="CONSUMER", operation="process", destination="gpt-x")
]
OTHER_SERVICE_DESTINATION = [
    span("a", "api", kind="PRODUCER", operation="send", destination="worker")
]
SHARING_A_HOLDER = [
    span("a", "judge", kind="SERVER"),
    span("b", "gpt-x", parent="a", kind="SERVER"),
]
ORDERS_PRODUCER = [span("a", "orders", kind="PRODUCER", operation="send", destination="orders")]
ORDERS_PRODUCER_NEXT_DAY = [
    span("a", "orders", kind="PRODUCER", operation="send", destination="orders", at=NEXT_DAY)
]
ORDERS_CONSUMER = [span("a", "orders", kind="CONSUMER", operation="process", destination="orders")]
ORDERS_CALL = [span("a", "api", kind="SERVER"), span("b", "orders", parent="a", kind="SERVER")]
API_CALLS_WORKER = [span("a", "api", kind="SERVER"), span("b", "worker", parent="a", kind="SERVER")]

NONE: list[list[Any]] = []
ZERO = counted()
BY_CALLER = {"by_caller": True}

CASES = [
    pytest.param("first", SAME_NAME_CALL, NONE, [], ZERO, id="same-name-a-call"),
    pytest.param("first", ALIAS_CALL, NONE, [], ZERO, id="an-alias-a-call"),
    pytest.param("first", AGENT_NAMES, NONE, [], ZERO, id="the-agent-s-two-names"),
    pytest.param("first", AGENT_NAMES_TWICE, NONE, [], ZERO, id="the-agent-s-two-names-in-two-traces"),
    pytest.param("first", THROUGH_NAMELESS, NONE, [], counted(unnamed=1), id="an-alias-through-a-nameless-span"),
    pytest.param("first", OWN_REMOTE, NONE, [], ZERO, id="its-own-remote-name"),
    pytest.param("first", UNDECLARED_SELF, NONE, [], ZERO, id="an-undeclared-service-naming-itself"),
    pytest.param("first", LINKED_SAME, NONE, [], counted(no_destination=2), id="a-linked-pair-same-name"),
    pytest.param("first", LINKED_ALIAS, NONE, [], counted(no_destination=2), id="a-linked-pair-an-alias"),
    pytest.param(
        "first", LINKED_INSIDE_AND_REAL, [seen(WORKER, "fed_by", API)], [], counted(no_destination=1),
        id="a-linked-pair-inside-one-node-and-a-real-one",
    ),
    pytest.param("first", OWN_DESTINATION, NONE, [], counted(refused_pairs=1), id="a-destination-on-its-own-node"),
    pytest.param(
        "models", SHARED_ONE,
        [seen(API, "calls", JUDGE, **BY_CALLER), seen(API, "calls", WRITER, **BY_CALLER)], [], ZERO,
        id="a-shared-alias-one-sighting",
    ),
    pytest.param(
        "models", SHARED_TWO,
        [
            seen(API, "calls", JUDGE, count=2, first=T0, last=T1, **BY_CALLER),
            seen(API, "calls", WRITER, count=2, first=T0, last=T1, **BY_CALLER),
        ],
        [], ZERO, id="a-shared-alias-two-sightings",
    ),
    pytest.param(
        "models", SHARED_CHILD, [seen(API, "calls", JUDGE), seen(API, "calls", WRITER)], [], ZERO,
        id="a-shared-alias-a-child-span",
    ),
    pytest.param("models", SHARED_CALLER, NONE, [], counted(refused_pairs=1), id="a-shared-alias-as-the-caller"),
    pytest.param("models", SHARED_SELF, NONE, [], ZERO, id="a-shared-alias-naming-itself"),
    pytest.param("models", SHARED_DESTINATION, NONE, [], counted(refused_pairs=1), id="a-shared-alias-as-a-destination"),
    pytest.param(
        "renamed", SHARED_ONE,
        [seen(API, "calls", ALPHA, **BY_CALLER), seen(API, "calls", JUDGE, **BY_CALLER)], [], ZERO,
        id="a-table-renamed",
    ),
    pytest.param(
        "first", OTHER_SERVICE_DESTINATION, NONE, [], counted(refused_pairs=1),
        id="a-destination-named-as-another-service",
    ),
    pytest.param("models", SHARING_A_HOLDER, NONE, [], ZERO, id="a-pair-of-names-sharing-a-holder"),
]  # fmt: skip


@pytest.mark.parametrize(("which", "spans", "edges", "nodes", "counts"), CASES)
def test_gr1_82_to_89_each_fixed_batch_gives_the_edges_origins_nodes_and_six_counts_written_here(
    which: str,
    spans: list[dict[str, Any]],
    edges: list[list[Any]],
    nodes: list[str],
    counts: dict[str, int],
) -> None:
    m = built(which)
    check(m, spans, edges, nodes, counts)


def test_the_maps_hold_the_names_the_cases_rest_on() -> None:
    def holders(which: str, name: str) -> list[str]:
        return sorted(
            n["id"] for n in mh.doc(built(which))["nodes"] if name in (n["name"], *n["names"])
        )

    assert holders("first", "api-v1") == [API]
    assert holders("first", "the-agent") == [AGENT]
    assert holders("first", "orders") == [] and holders("first", "zed") == []
    assert holders("models", "gpt-x") == [JUDGE, WRITER]
    assert holders("renamed", "gpt-x") == [ALPHA, JUDGE]
    assert holders("three", "gpt-x") == [CRITIC, JUDGE, WRITER]


# --- GR1.87: the walk from each holder ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "changed"),
    [("judge", [JUDGE]), ("writer", [WRITER]), ("gpt-x", [JUDGE, WRITER])],
    ids=["judge", "writer", "gpt-x"],
)
def test_gr1_87_after_one_sighting_of_a_shared_alias_the_caller_is_downstream_of_each_holder(
    name: str, changed: list[str]
) -> None:
    mod = M()
    after = check(
        built("models"),
        SHARED_ONE,
        [seen(API, "calls", JUDGE, **BY_CALLER), seen(API, "calls", WRITER, **BY_CALLER)],
        [],
        ZERO,
    )
    w = mod.walk(
        after,
        changed=mod.changed_from_node(after, name=name, change_kind=None),
        unmatched_paths=(),
        door="node",
        min_runs=mh.MIN_RUNS,
        core_changed_at=None,
        change_set=None,
        declaration_changed=False,
    )
    d = mh.doc(w)
    assert sorted(c["node"] for c in d["changed"]) == changed
    # the downstream set holds the changed nodes too
    assert [x["node"] for x in d["downstream"]] == sorted([*changed, AGENT, API, "tool:api_tool"])
    mh.same(d, mh.ref_walk_of(after, w))


# --- GR1.88: a service and a channel of one name, read again ----------------------------------------------


FED_BY_ORDERS = seen(ORDERS_CHANNEL, "fed_by", ORDERS_SERVICE)
AFTER_FIRST_READ = [
    pytest.param(
        ORDERS_PRODUCER_NEXT_DAY,
        [seen(ORDERS_CHANNEL, "fed_by", ORDERS_SERVICE, count=1, first=T0, last=NEXT_DAY)],
        id="the-same-span-a-day-later",
    ),
    pytest.param(
        ORDERS_CONSUMER,
        [FED_BY_ORDERS, seen(ORDERS_SERVICE, "consumes", ORDERS_CHANNEL)],
        id="then-a-consumer",
    ),
    pytest.param(
        ORDERS_CALL, [FED_BY_ORDERS, seen(API, "calls", ORDERS_SERVICE)], id="then-a-call"
    ),
]


@pytest.mark.parametrize(("spans", "edges"), AFTER_FIRST_READ)
def test_gr1_88_a_service_and_a_channel_of_one_name_read_again_on_the_first_read_s_result(
    spans: list[dict[str, Any]], edges: list[list[Any]]
) -> None:
    m = built("first")
    first = check(m, ORDERS_PRODUCER, [FED_BY_ORDERS], [ORDERS_CHANNEL, ORDERS_SERVICE], ZERO)
    check(first, spans, edges, [], ZERO)


# --- GR1.86: two kinds that are not channels on one name, through merge, a stored map and directly --------


def with_prompt_worker(door: str) -> Any:
    """The first map with `prompt:worker` beside `service:worker`: `from_setup` refuses such a
    map, but `merge`, a stored map read back and a map built directly do not check names."""
    mod, m = M(), built("first")
    prompt = mh.node_obj(mh.seen_node("prompt", "worker", origin="partner"))
    merged = mod.merge(m, edges=[], nodes=[prompt])
    if door == "merge":
        return merged
    if door == "from_json":
        return mod.from_json(mod.to_json(merged))
    return dataclasses.replace(m, nodes=tuple(sorted((*m.nodes, prompt), key=lambda n: n.id)))


@pytest.mark.parametrize("door", ["merge", "from_json", "built-directly"])
def test_gr1_86_a_sighting_with_one_pair_of_holders_refused_still_gives_the_allowed_pair_s_edge(
    door: str,
) -> None:
    m = with_prompt_worker(door)
    held = [n["id"] for n in mh.doc(m)["nodes"] if n["name"] == "worker"]
    assert held == ["prompt:worker", WORKER], "the map does not hold the two nodes of one name"
    check(m, API_CALLS_WORKER, [seen(API, "calls", WORKER)], [], counted(refused_pairs=1))


# --- an undeclared name as a destination and as a service, in every order ----------------------------------


def test_an_undeclared_name_as_a_destination_and_as_a_service_lands_the_same_in_all_four_orders() -> (
    None
):
    m = built("first")
    results = []
    for producer_trace, call_trace in (("t1", "t2"), ("t2", "t1")):
        producer = span(
            "p",
            "api",
            trace=producer_trace,
            kind="PRODUCER",
            operation="send",
            destination="orders",
        )
        caller = span("a", "api", trace=call_trace, kind="SERVER")
        callee = span("b", "orders", trace=call_trace, parent="a", kind="SERVER")
        for batch in ([producer, caller, callee], [caller, callee, producer]):
            got = check(
                m,
                batch,
                [seen(ORDERS_CHANNEL, "fed_by", API), seen(API, "calls", ORDERS_SERVICE)],
                [ORDERS_CHANNEL, ORDERS_SERVICE],
                ZERO,
            )
            results.append(M().to_json(got))
    assert len(results) == 4 and len(set(results)) == 1


# --- further cases of the same invariants ------------------------------------------------------------------


@pytest.mark.parametrize(
    "spans",
    [
        OWN_DESTINATION,
        [span("a", "api", kind="CONSUMER", operation="process", destination="api-v1")],
        [span("a", "api", kind="PRODUCER", operation="send", destination="api")],
        [span("a", "api", kind="CONSUMER", operation="process", destination="api")],
    ],
    ids=["producer-alias", "consumer-alias", "producer-name", "consumer-name"],
)
def test_gr1_84_a_destination_on_its_own_service_s_node_is_refused_and_counted_once(
    spans: list[dict[str, Any]],
) -> None:
    check(built("first"), spans, NONE, [], counted(refused_pairs=1))


@pytest.mark.parametrize(
    "spans",
    [
        OTHER_SERVICE_DESTINATION,
        [span("a", "api", kind="CONSUMER", operation="process", destination="worker")],
        [span("a", "worker", kind="PRODUCER", operation="send", destination="the-agent")],
        [span("a", "api", kind="PRODUCER", operation="send", destination="gpt-x")],
    ],
    ids=["producer-service", "consumer-service", "producer-the-agent", "producer-shared-alias"],
)
def test_gr1_89_a_destination_on_a_node_that_is_not_a_channel_is_refused_on_either_side(
    spans: list[dict[str, Any]],
) -> None:
    check(built("models"), spans, NONE, [], counted(refused_pairs=1))


def test_gr1_85_n_sightings_of_a_name_k_models_share_give_k_edges_each_carrying_all_n() -> None:
    spans = [
        span("a", "api", kind="CLIENT", remote="gpt-x", at=T0),
        span("a", "api", trace="t2", kind="CLIENT", remote="gpt-x", at=T1),
        span("a", "api", trace="t3", kind="SERVER", at=T2),
        span("b", "gpt-x", trace="t3", parent="a", kind="SERVER", at=T2),
    ]
    edges = [
        seen(API, "calls", model, count=3, first=T0, last=T2) for model in (CRITIC, JUDGE, WRITER)
    ]
    check(built("three"), spans, edges, [], ZERO)


def test_gr1_86_a_refused_sighting_is_counted_once_however_many_models_hold_the_name() -> None:
    spans = (
        SHARED_DESTINATION
        + [span("a", "gpt-x", trace="t2", kind="SERVER")]
        + [span("b", "worker", trace="t2", parent="a", kind="SERVER")]
    )
    check(built("three"), spans, NONE, [], counted(refused_pairs=2))


def test_gr1_82_two_service_names_that_are_both_names_of_one_channel_are_inside_it() -> None:
    m = M().from_setup(
        **mh.args_of(
            {
                "system": {"name": SYSTEM},
                "depends": {
                    **copy.deepcopy(FIRST),
                    "events": {
                        "kind": "channel",
                        "names": ["events-v1"],
                        "cited": ["api:events.py:1"],
                    },
                },
            }
        )
    )
    spans = [span("a", "events-v1", kind="SERVER"), span("b", "events", parent="a", kind="SERVER")]
    check(m, spans, NONE, [], ZERO)
