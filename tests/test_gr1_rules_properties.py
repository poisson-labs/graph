"""Edge cases of the system map, over generated worlds, each against an oracle written here.

No generated model or prompt change walks to `no_path`; a model or a prompt whose reverse closure,
by brute force, holds no tool, no agent and no other core node is core, and its change reaches
every scenario. Also checked: every generated node's unit, every further version's `deploys`, and
the origins a batch of spans gives the nodes its edges name.

Where span names are placed, over batches drawn for it: a map where two models share a request
name and a service has an alias, with span names, remote names and destinations all drawn from
one pool of those names, the aliases, and names no node holds. On it the module gives what the
reference gives; swapping an alias one node alone holds for that node's name changes nothing;
reading a batch again on its own result changes nothing; and renaming one of the two models, so
that the two change places in id order, changes the result only by that name. Each property also
runs its fixed batch, the one written out in `test_gr1_span_placement.py`, as an explicit example.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from hypothesis import example, given
from hypothesis import strategies as st

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M


def needs_the_module() -> Any:
    """Fail before a single world is built when the module is not there."""
    return M()


@gen.examples(120)
@given(gen.worlds())
def test_gr1_no_generated_model_or_prompt_change_walks_to_no_path_and_an_unjoined_one_reaches_every_scenario(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    d = mh.doc(m)
    by_id = {n["id"]: n for n in d["nodes"]}
    for n in d["nodes"]:
        if n["kind"] not in ("model", "prompt"):
            continue
        others = mh.closure(d, [n["id"]]) - {n["id"]}
        joined = any(by_id[o]["kind"] in ("tool", "agent") or by_id[o]["core"] for o in others)
        assert n["core"] or joined, f"{n['id']} is joined to nothing and is not core"
        w = mh.doc(
            mod.walk(
                m,
                changed=mod.changed_from_node(m, name=n["name"], change_kind=n["kind"]),
                unmatched_paths=(),
                **gen.walk_args(world, door="node"),
            )
        )
        (changed,) = [c for c in w["changed"] if c["node"] == n["id"]]
        assert changed["status"] == "connected" and w["connected"] is True, n["id"]
        if n["core"]:
            assert [c["node"] for c in w["core"] if c["how"] == "changed"] == [n["id"]]
            assert all(
                s["outcome"] == "reached" and s["reason"] == "core" and s["reaching"] == s["runs"]
                for s in w["scenarios"]
            ), n["id"]
            assert len(w["scenarios"]) == sum(x["kind"] == "scenario" for x in d["nodes"])


@gen.examples(150)
@given(gen.worlds())
def test_gr1_every_generated_node_s_unit_and_every_further_version_s_deploys_follow_the_rules(
    world: dict[str, Any],
) -> None:
    needs_the_module()
    d = mh.doc(gen.mod_built(world))
    tables = world["args"]["depends"]
    agent_table = next((t for t, body in tables.items() if body["kind"] == "agent"), None)
    for n in d["nodes"]:
        table = agent_table if n["kind"] == "agent" else n["name"]
        has_table = (
            "declared" in n["origins"] and n["kind"] not in ("tool", "scenario") and table in tables
        )
        if not has_table or n["kind"] in ("channel", "shared"):
            assert n["unit"] is None, n["id"]
        else:
            assert n["unit"] == tables[table].get("unit", table), n["id"]
        for v in n["versions"]:
            if v["change_kind"] != ref.PRIMARY[n["kind"]]:
                assert v["deploys"] is None, (n["id"], v["change_kind"])


@gen.examples(150)
@given(gen.worlds())
def test_gr1_a_batch_of_spans_gives_its_origin_to_exactly_the_nodes_its_edges_name(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    before = gen.mod_built(world, upto="merged")
    spans = world["spans"]
    for origin, source in (("trace", "trace"), ("partner", "acme")):
        after = mh.doc(
            mod.edges_from_spans(
                before, spans=[mh.span_obj(s) for s in spans], origin=origin, source=source
            )
        )
        had = {n["id"]: n["origins"] for n in mh.doc(before)["nodes"]}
        was = {(e["dependent"], e["dependency"], e["relation"]): e for e in mh.doc(before)["edges"]}
        named = set()
        for e in after["edges"]:
            mine = [o for o in e["origins"] if (o["origin"], o["source"]) == (origin, source)]
            old = was.get((e["dependent"], e["dependency"], e["relation"]))
            old_mine = (
                [o for o in old["origins"] if (o["origin"], o["source"]) == (origin, source)]
                if old
                else []
            )
            if mine and mine != old_mine:  # this batch stated the edge
                named |= {e["dependent"], e["dependency"]}
        for n in after["nodes"]:
            if n["id"] in named:
                assert origin in n["origins"] and set(n["origins"]) == set(had.get(n["id"], [])) | {
                    origin
                }, n["id"]
            else:
                assert n["origins"] == had[n["id"]], n["id"]
        assert after["counts"]["new_nodes"] == sum(
            "declared" not in n["origins"] for n in after["nodes"]
        )


# --- where span names are placed -------------------------------------------------------------------

SYSTEM = "SYS_FLOW"
PLACING: dict[str, Any] = {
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
    "judge": {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/judge.py:3"]},
    "writer": {"kind": "model", "names": ["gpt-x"], "version_from": "measurement", "cited": ["r0:agent/writer.py:3"]},
}  # fmt: skip
EVENTS = {"kind": "channel", "names": ["events-v1"], "cited": ["api:events.py:1"]}
# Aliases one node alone holds, and that node's name. The models' shared alias is not one of them.
OWN_ALIASES = {"api-v1": "api", "the-agent": SYSTEM}
# Every name and alias of the map, and names no node holds. Destinations come from the same pool.
PLACING_NAMES = [SYSTEM, "the-agent", "api", "api-v1", "worker", "judge", "writer", "gpt-x", "orders", "zed"]  # fmt: skip
CHANNEL_NAMES = ["events", "events-v1"]


def placing_map(channel: bool, *, writer: str = "writer") -> Any:
    """The map the batches are read on; with `writer`, the writer's table under another name."""
    depends = copy.deepcopy(PLACING)
    depends[writer] = depends.pop("writer")
    if channel:
        depends["events"] = copy.deepcopy(EVENTS)
    return M().from_setup(**mh.args_of({"system": {"name": SYSTEM}, "depends": depends}))


@st.composite
def placing_batches(draw: Any) -> dict[str, Any]:
    """A map (with or without a declared channel that has an alias) and a batch of spans whose
    names, remote names and destinations are drawn from one pool."""
    channel = draw(st.booleans())
    pool = PLACING_NAMES + (CHANNEL_NAMES if channel else [])
    # the shared alias and the names that may call it come up more often than the rest
    callees = ["gpt-x", "gpt-x", "judge", "writer", *pool]
    callers = ["api", "api-v1", "the-agent", "worker", *pool]
    # a message's service name and its destination are drawn from one pool, where a name no node
    # holds comes up as often as a declared one
    messages = ["orders", "orders", "zed", *pool]
    nameless = [None, "unknown_service"]
    spans: list[dict[str, Any]] = []
    for t in range(draw(st.integers(1, 3))):
        mine: list[dict[str, Any]] = []
        for i in range(draw(st.integers(1, 6))):
            parent = (
                draw(st.sampled_from(mine))["span_id"] if mine and not gen.chance(draw, 4) else None
            )
            shape = draw(
                st.sampled_from(
                    ["plain", "plain", "client", "client", "producer", "consumer", "sideless"]
                )
            )
            # a call's names lean to the callers and the shared alias
            names = (callees if parent else callers) if shape in ("plain", "client") else messages
            service = (
                draw(st.sampled_from(nameless))
                if gen.chance(draw, 6)
                else draw(st.sampled_from(names))
            )
            s = mh.span(
                f"s{t}-{i}",
                service,
                trace=f"tr{t}",
                parent=parent,
                kind=draw(st.sampled_from(["SERVER", "INTERNAL"])),
                at=gen.text(gen.minutes(300 + len(spans) + len(mine))),
            )
            if shape == "client":
                s["span_kind"] = "CLIENT"
                s["remote_service"] = draw(st.sampled_from([None, *callees]))
            elif shape in ("producer", "consumer"):
                operation = draw(
                    st.sampled_from(
                        {
                            "producer": ["send", "create", None],
                            "consumer": ["process", "receive", None],
                        }[shape]
                    )
                )
                s["span_kind"] = (
                    shape.upper()
                    if operation is None
                    else draw(st.sampled_from([shape.upper(), "INTERNAL"]))
                )
                s["operation"] = operation
                s["destination"] = None if gen.chance(draw, 3) else draw(st.sampled_from(messages))
                if shape == "consumer":
                    producers = [
                        p
                        for p in spans + mine
                        if p["operation"] in ("send", "create") or p["span_kind"] == "PRODUCER"
                    ]
                    s["links"] = [
                        [p["trace_id"], p["span_id"]] for p in gen.some(draw, producers, 2)
                    ]
            elif shape == "sideless":
                s.update(
                    operation="settle", destination=draw(st.sampled_from(messages)), span_kind=None
                )
            mine.append(s)
        spans.extend(mine)
    return {"channel": channel, "spans": spans}


def fixed(*spans: dict[str, Any]) -> dict[str, Any]:
    """A fixed batch of `test_gr1_span_placement.py`, on the map with no channel."""
    return {"channel": False, "spans": list(spans)}


span = mh.span
# a shared alias, one sighting
SHARED_ONE = fixed(span("a", "api", kind="CLIENT", remote="gpt-x"))
# a pair of names sharing a holder
SHARING_A_HOLDER = fixed(
    span("a", "judge", kind="SERVER"), span("b", "gpt-x", parent="a", kind="SERVER")
)
# an alias, a call; the agent's two names
ALIAS_CALL = fixed(span("a", "api", kind="SERVER"), span("b", "api-v1", parent="a", kind="SERVER"))
AGENT_NAMES = fixed(
    span("a", "the-agent", kind="SERVER"), span("b", SYSTEM, parent="a", kind="SERVER")
)
# a service and a channel of one name
ORDERS_PRODUCER = fixed(
    span("a", "orders", kind="PRODUCER", operation="send", destination="orders")
)
# an undeclared name as a destination and as a service
ORDERS_BOTH = fixed(
    span("p", "api", trace="t1", kind="PRODUCER", operation="send", destination="orders"),
    span("a", "api", trace="t2", kind="SERVER"),
    span("b", "orders", trace="t2", parent="a", kind="SERVER"),
)


def by_module(m: Any, spans: list[dict[str, Any]]) -> Any:
    return M().edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
    )


def by_reference(m: Any, spans: list[dict[str, Any]]) -> dict[str, Any]:
    return ref.edges_from_spans(
        mh.doc(m), spans=[mh.span_ref(s) for s in spans], origin="trace", source="trace"
    )


@gen.examples(200)
@given(placing_batches())
@example(SHARED_ONE)
@example(SHARING_A_HOLDER)
@example(ORDERS_BOTH)
def test_gr1_82_to_89_on_maps_where_models_share_a_name_the_module_gives_what_the_reference_gives(
    case: dict[str, Any],
) -> None:
    m = placing_map(case["channel"])
    after = by_module(m, case["spans"])
    mh.same(mh.doc(after), by_reference(m, case["spans"]))
    turned = by_module(m, list(reversed(case["spans"])))
    assert M().to_json(turned) == M().to_json(after)  # whatever order the spans come in
    assert not any(e["dependent"] == e["dependency"] for e in mh.doc(after)["edges"])


def swapped(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every alias one node alone holds replaced by that node's name, as a service and as a remote."""
    return [
        {
            **s,
            "service": OWN_ALIASES.get(s["service"], s["service"]),
            "remote_service": OWN_ALIASES.get(s["remote_service"], s["remote_service"]),
        }
        for s in spans
    ]


@gen.examples(200)
@given(placing_batches())
@example(ALIAS_CALL)
@example(AGENT_NAMES)
def test_gr1_82_swapping_an_alias_one_node_holds_for_its_name_changes_no_node_no_edge_and_no_count(
    case: dict[str, Any],
) -> None:
    m = placing_map(case["channel"])
    spans, other = case["spans"], swapped(case["spans"])
    mh.same(mh.doc(by_module(m, other)), mh.doc(by_module(m, spans)))
    mh.same(by_reference(m, other), by_reference(m, spans))


@gen.examples(200)
@given(placing_batches())
@example(ORDERS_PRODUCER)
def test_gr1_88_a_batch_read_again_on_its_own_result_gives_the_same_nodes_edges_origins_and_counts(
    case: dict[str, Any],
) -> None:
    m = placing_map(case["channel"])
    after = by_module(m, case["spans"])
    again = by_module(after, case["spans"])
    mh.same(mh.doc(again), mh.doc(after))
    mh.same(by_reference(after, case["spans"]), mh.doc(after))


def renamed_back(document: Any, old: str, new: str) -> Any:
    """A document with every text `old` or `model:old` read as `new` or `model:new`."""
    if isinstance(document, dict):
        return {k: renamed_back(v, old, new) for k, v in document.items()}
    if isinstance(document, list):
        return [renamed_back(v, old, new) for v in document]
    return (
        {old: new, f"model:{old}": f"model:{new}"}.get(document, document)
        if isinstance(document, str)
        else document
    )


def as_sets(document: dict[str, Any]) -> dict[str, Any]:
    """A map document with its own id left out and its nodes and edges in no order."""
    out = {k: v for k, v in document.items() if k not in ("id", "nodes", "edges")}
    out["nodes"] = sorted(json.dumps(n, sort_keys=True) for n in document["nodes"])
    out["edges"] = sorted(json.dumps(e, sort_keys=True) for e in document["edges"])
    return out


@gen.examples(200)
@given(placing_batches())
@example(SHARED_ONE)
def test_gr1_87_renaming_a_model_that_shares_a_name_so_the_two_change_places_changes_the_map_by_that_name_only(
    case: dict[str, Any],
) -> None:
    spans = case["spans"]
    m, alpha = placing_map(case["channel"]), placing_map(case["channel"], writer="alpha")
    assert [n.id for n in alpha.nodes if n.kind == "model"] == ["model:alpha", "model:judge"]
    spans_alpha = [
        {
            k: (
                "alpha"
                if k in ("service", "remote_service", "destination") and v == "writer"
                else v
            )
            for k, v in s.items()
        }
        for s in spans
    ]
    want = as_sets(mh.doc(by_module(m, spans)))
    assert as_sets(renamed_back(mh.doc(by_module(alpha, spans_alpha)), "alpha", "writer")) == want
    assert as_sets(renamed_back(by_reference(alpha, spans_alpha), "alpha", "writer")) == as_sets(
        by_reference(m, spans)
    )
