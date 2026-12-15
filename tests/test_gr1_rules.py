"""Edge cases of the system map, each with a hand-written expectation.

A model or a prompt node that nothing joins to the agent is taken as the agent's. It is core, so a
change to it reaches every scenario, and a setup file with no agent table never walks a model or a
prompt change to `no_path`. "Joined" is read here as: the node's own walk reaches a tool, the agent
or a core node. Where it reaches none of them the node is core, whatever its `core` key says.

The rest are smaller cases: a node's unit, in the full and the public form; `deploys` on a further
version; a node named by a second origin; spans the main rules do not place; `publishes` and
`writes`; a whole-repo touch; ties in the order; two models under one request name; the id
`to_json` writes; a node watched whole; and four refusals.

`bad/_good.toml` is the declaration the cases are one edit away from; `earlier-form/*.toml` are
declarations with no agent table.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

GOOD = mh.read("bad/_good.toml")
SCENARIOS = ["booking", "faq", "refund"]
CITED = ["api:app.py:1"]


def built(edit: Any = None, *, system: str | None = None, scenarios: Any = ()) -> Any:
    """The module's map of the good declaration, one edit away."""
    decl = copy.deepcopy(GOOD)
    if edit is not None:
        edit(decl["depends"])
    if system is not None:
        decl["system"]["name"] = system
    decl["scenarios"] = [{"id": s} for s in scenarios]
    return M().from_setup(**mh.args_of(decl))


def refusal(edit: Any = None, *, scenarios: Any = ()) -> str:
    with pytest.raises(mh.invalid()) as refused:
        built(edit, scenarios=scenarios)
    return str(refused.value)


def node(m: Any, node_id: str) -> dict[str, Any]:
    found: list[dict[str, Any]] = [n for n in mh.doc(m)["nodes"] if n["id"] == node_id]
    assert len(found) == 1, node_id
    return found[0]


def today(name: str, edit: Any = None, *, layer: bool = True) -> Any:
    """One of the `earlier-form/` declarations (no agent table), with three scenarios and (unless told not to) their runs."""
    mod = M()
    decl = copy.deepcopy(mh.read(f"earlier-form/{name}"))
    if edit is not None:
        edit(decl["depends"])
    decl["scenarios"] = [{"id": s} for s in SCENARIOS]
    m = mod.from_setup(**mh.args_of(decl, granted=["cs-agents"]))
    if not layer:
        return m
    runs = [("refund", f"2026-11-12T12:0{i}:00Z", ["quote_refund"]) for i in range(3)]
    runs += [("faq", f"2026-11-12T13:0{i}:00Z", []) for i in range(2)]  # "booking" has no run
    return mod.layer(
        m,
        runs=[mod.run_reach(m, scenario=s, at=mh.at(when), tools=tools) for s, when, tools in runs],
        observes=("tool",),
    )


def walk_of(m: Any, name: str, change_kind: str | None) -> dict[str, Any]:
    """The walk of one named change, through the node door."""
    mod = M()
    return mh.doc(
        mod.walk(
            m,
            door="node",
            changed=mod.changed_from_node(m, name=name, change_kind=change_kind),
            min_runs=2,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
    )


def outcomes(w: dict[str, Any]) -> dict[str, list[Any]]:
    return {
        s["scenario"]: [s["outcome"], s["reason"], s["runs"], s["reaching"]] for s in w["scenarios"]
    }


def spans_on(
    m: Any, spans: list[dict[str, Any]], *, origin: str = "trace", source: str = "trace"
) -> Any:
    return M().edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin=origin, source=source
    )


def seen_edges(m: Any, origin: str = "trace") -> list[list[str]]:
    return sorted(
        [e["dependent"], e["dependency"], e["relation"]]
        for e in mh.doc(m)["edges"]
        for o in e["origins"]
        if o["origin"] == origin
    )


def sealed(document: dict[str, Any]) -> str:
    """A document's text with the id its own bytes give."""
    document = dict(document)
    document["id"] = "0" * 16
    text = ref.text_of(document)
    return text.replace('"id": "' + "0" * 16 + '"', f'"id": "{mh.own_id(text)}"', 1)


# --- a model or a prompt that nothing joins to the agent is the agent's -----------------------------------------


TODAY = [
    ("several.toml", "agent-model", "model"),
    ("several.toml", "triage_prompt", "prompt"),
    ("local-stack.toml", "refund-model", "model"),
]


@pytest.mark.parametrize(("file", "name", "kind"), TODAY)
def test_gr1_a_file_in_today_s_form_walks_a_model_change_and_a_prompt_change_to_every_scenario(
    file: str, name: str, kind: str
) -> None:
    m = today(file)
    assert (
        node(m, f"{kind}:{name}")["core"] is True
    )  # no agent table: nothing joins it to the agent
    w = walk_of(m, name, kind)
    mh.expect_walk(
        w,
        {
            "connected": True,
            "changed": [[f"{kind}:{name}", kind, "declared", "connected", False, []]],
            "downstream": [f"{kind}:{name}"],
            "core": [[f"{kind}:{name}", False, "changed"]],
            "scenarios": {
                "booking": ["reached", "core", 0, 0],
                "faq": ["reached", "core", 2, 2],
                "refund": ["reached", "core", 3, 3],
            },
        },
    )
    assert [
        (p["node"], p["outcome"], p["reason"]) for s in w["scenarios"] for p in s["per_change"]
    ] == [(f"{kind}:{name}", "reached", "core")] * 3


@pytest.mark.parametrize(("file", "name", "kind"), TODAY)
def test_gr1_with_no_run_at_all_the_change_still_reaches_every_scenario(
    file: str, name: str, kind: str
) -> None:
    w = walk_of(today(file, layer=False), name, kind)
    assert w["connected"] is True and outcomes(w) == {
        s: ["reached", "core", 0, 0] for s in SCENARIOS
    }


@pytest.mark.parametrize("file", mh.names("earlier-form", ".toml"))
def test_gr1_no_model_or_prompt_change_in_the_earlier_form_fixtures_walks_to_no_path(
    file: str,
) -> None:
    m = today(file)
    for n in mh.doc(m)["nodes"]:
        if n["kind"] in ("model", "prompt"):
            w = walk_of(m, n["name"], n["kind"])
            assert [c["status"] for c in w["changed"]] == ["connected"], n["id"]
            assert w["connected"] is True and {s["outcome"] for s in w["scenarios"]} == {
                "reached"
            }, n["id"]


def joins(d: dict[str, Any]) -> None:
    """Models and prompts joined to the agent in each way the walk knows, and three that nothing joins."""
    d["api"]["calls"], d["api"]["reads"] = ["llm2"], ["greeting2"]  # api serves a tool
    d["llm2"] = {"kind": "model", "version_from": "measurement", "cited": CITED}
    d["greeting2"] = {"kind": "prompt", "version_from": "git", "cited": CITED}
    d["worker"]["calls"] = ["llm3"]  # the worker feeds api, which serves a tool
    d["llm3"] = {"kind": "model", "version_from": "measurement", "cited": CITED}
    d["hub"] = {
        "kind": "service",
        "repo": "api",
        "version_from": "git",
        "core": True,
        "calls": ["llm5"],
        "cited": CITED,
    }
    d["llm5"] = {
        "kind": "model",
        "version_from": "measurement",
        "cited": CITED,
    }  # reaches a core node
    d["lonely"] = {
        "kind": "job",
        "repo": "api",
        "version_from": "git",
        "calls": ["llm4"],
        "cited": CITED,
    }
    d["llm4"] = {
        "kind": "model",
        "version_from": "measurement",
        "cited": CITED,
    }  # called by a job that leads nowhere
    d["free"] = {
        "kind": "model",
        "version_from": "measurement",
        "cited": CITED,
    }  # an end of no edge
    d["aside"] = {"kind": "prompt", "version_from": "git", "cited": CITED}  # an end of no edge


def test_gr1_a_node_whose_walk_reaches_a_tool_the_agent_or_a_core_node_is_not_taken_and_any_other_is() -> (
    None
):
    m = built(joins, scenarios=SCENARIOS)
    core = sorted(n["id"] for n in mh.doc(m)["nodes"] if n["core"])
    assert core == [
        "model:free",
        "model:llm",
        "model:llm4",
        "prompt:aside",
        "prompt:greeting",
        "service:hub",
    ]
    for name, kind in (("llm4", "model"), ("free", "model"), ("aside", "prompt")):
        w = walk_of(m, name, kind)
        assert [(c["node"], c["status"]) for c in w["changed"]] == [(f"{kind}:{name}", "connected")]
        assert [[c["node"], c["harness"], c["how"]] for c in w["core"]] == [
            [f"{kind}:{name}", False, "changed"]
        ]
        assert outcomes(w) == {s: ["reached", "core", 0, 0] for s in SCENARIOS}, name
    lonely = walk_of(m, "lonely", "code_deploy")  # a job is not taken: it has no path, as before
    assert [(c["node"], c["status"]) for c in lonely["changed"]] == [
        ("job:lonely", "no_path")
    ] and lonely["connected"] is False


def test_gr1_core_false_does_not_untake_a_model_or_a_prompt_that_nothing_joins() -> None:
    def edit(d: dict[str, Any]) -> None:
        d["free"] = {"kind": "model", "version_from": "measurement", "core": False, "cited": CITED}
        d["aside"] = {"kind": "prompt", "version_from": "git", "core": False, "cited": CITED}

    m = built(edit, scenarios=SCENARIOS)
    assert node(m, "model:free")["core"] is True and node(m, "prompt:aside")["core"] is True
    assert outcomes(walk_of(m, "free", "model")) == {
        s: ["reached", "core", 0, 0] for s in SCENARIOS
    }


def test_gr1_an_edge_that_joins_the_node_narrows_what_its_change_reaches() -> None:
    def alone(d: dict[str, Any]) -> None:
        d["rerank"] = {
            "kind": "model",
            "version_from": "model-pins",
            "cited": ["cs-agents:poisson.toml:20"],
        }

    def joined(d: dict[str, Any]) -> None:
        alone(d)
        d["pricing"]["calls"] = ["rerank"]  # the service that serves quote_refund calls it

    wide, narrow = today("several.toml", alone), today("several.toml", joined)
    assert (
        node(wide, "model:rerank")["core"] is True and node(narrow, "model:rerank")["core"] is False
    )
    assert outcomes(walk_of(wide, "rerank", "model")) == {
        "booking": ["reached", "core", 0, 0],
        "faq": ["reached", "core", 2, 2],
        "refund": ["reached", "core", 3, 3],
    }
    w = walk_of(narrow, "rerank", "model")
    assert [d["node"] for d in w["downstream"]] == [
        "model:rerank",
        "service:pricing",
        "tool:quote_refund",
    ] and w["core"] == []
    assert outcomes(w) == {
        "booking": ["unknown", "no_runs", 0, 0],
        "faq": ["not_seen", None, 2, 0],
        "refund": ["reached", None, 3, 3],
    }


def test_gr1_from_setup_gives_what_the_reference_gives_for_today_s_files_and_the_joined_and_unjoined() -> (
    None
):
    for file in mh.names("earlier-form", ".toml"):
        args = mh.args_of(mh.read(f"earlier-form/{file}"), granted=["cs-agents"])
        mh.same(mh.doc(M().from_setup(**args)), ref.from_setup(**args))
    decl = copy.deepcopy(GOOD)
    joins(decl["depends"])
    mh.same(mh.doc(M().from_setup(**mh.args_of(decl))), ref.from_setup(**mh.args_of(decl)))


# --- a node's unit ----------------------------------------------------------------------------------------------


def test_gr1_a_channel_a_shared_node_a_tool_and_a_scenario_carry_no_unit_and_a_table_s_default_is_its_name() -> (
    None
):
    units = {n["id"]: n["unit"] for n in mh.doc(built(scenarios=["s1"]))["nodes"]}
    assert units == {
        "agent:shop": "shop",
        "model:llm": "llm",
        "prompt:greeting": "greeting",
        "service:api": "api",
        "job:worker": "worker",
        "memory:notes": "notes",
        "index:docs": "docs",
        "channel:events": None,
        "shared:lib": None,
        "tool:lookup": None,
        "tool:recall": None,
        "tool:search_docs": None,
        "scenario:s1": None,
    }


@pytest.mark.parametrize("system", ["Shop Flow", "SHOP_FLOW"])
def test_gr1_the_agent_whose_system_name_breaks_the_name_rule_has_its_table_s_name_for_its_unit(
    system: str,
) -> None:
    (agent,) = [n for n in mh.doc(built(system=system))["nodes"] if n["kind"] == "agent"]
    assert (
        agent["name"] == ref.name_of(system)
        and agent["names"] == ["shop"]
        and agent["unit"] == "shop"
    )

    def edit(d: dict[str, Any]) -> None:
        d["shop"]["unit"] = "edge-pool"

    (agent,) = [n for n in mh.doc(built(edit, system=system))["nodes"] if n["kind"] == "agent"]
    assert agent["unit"] == "edge-pool"  # a unit key is kept as written


def test_gr1_a_node_with_no_table_has_no_unit() -> None:
    mod = M()
    amendment = mod.from_setup(**mh.args_of(mh.read("earlier-form/amendment.toml")))
    assert node(amendment, "agent:cs-agents")["unit"] is None  # the agent with no table
    m = spans_on(built(), [mh.span("s1", "api"), mh.span("s2", "billing", parent="s1")])
    assert node(m, "service:billing")["unit"] is None  # seen in a trace only
    m = built(scenarios=["s1"])
    m = mod.layer(
        m,
        runs=[
            mod.run_reach(m, scenario="s1", at=mh.at("2026-11-12T12:00:00Z"), tools=["ghost_tool"])
        ],
        observes=("tool",),
    )
    assert node(m, "tool:ghost_tool")["unit"] is None  # a tool the runs called and no table serves


# --- a unit in the public form ----------------------------------------------------------------------------------


def unit_of_api(unit: str) -> Any:
    def edit(d: dict[str, Any]) -> None:
        d["api"]["unit"] = unit

    return edit


def test_gr1_a_unit_that_is_no_node_s_name_is_kept_in_the_public_form_when_it_is_plain() -> None:
    mod = M()
    public = mh.doc(mod.public_map(built(unit_of_api("pool-a"))))
    assert {n["id"]: n["unit"] for n in public["nodes"]}["service:api"] == "pool-a"
    public = mh.doc(
        mod.public_map(built(unit_of_api("worker")))
    )  # a declared node's name: kept, as that name is
    assert {n["id"]: n["unit"] for n in public["nodes"]}["service:api"] == "worker"


def test_gr1_a_unit_that_is_the_name_of_a_node_the_public_form_hashes_is_hashed_with_it() -> None:
    mod = M()
    m = spans_on(
        built(unit_of_api("billing")), [mh.span("s1", "api"), mh.span("s2", "billing", parent="s1")]
    )
    assert node(m, "service:api")["unit"] == "billing" and node(m, "service:billing")[
        "origins"
    ] == ["trace"]
    public = mh.doc(mod.public_map(m))
    hidden = ref.hashed("billing")
    units = {n["id"]: n["unit"] for n in public["nodes"]}
    assert units["service:api"] == hidden and f"service:{hidden}" in units
    assert '"billing"' not in mod.to_json(mod.public_map(m))


def test_gr1_a_unit_that_is_not_plain_is_hashed_in_the_public_form() -> None:
    mod = M()
    document = mh.doc(built())
    for n in document["nodes"]:
        if n["id"] == "service:api":
            n["unit"] = "Pool_A"  # an identifier a person could not have declared
    public = mh.doc(mod.public_map(mod.from_json(sealed(document))))
    assert {n["id"]: n["unit"] for n in public["nodes"]}["service:api"] == ref.hashed("Pool_A")


# --- deploys on a further version -------------------------------------------------------------------------------


@pytest.mark.parametrize("deploys", [None, "branch", "recorded"])
def test_gr1_a_further_version_carries_no_deploys_whatever_the_table_says(
    deploys: str | None,
) -> None:
    def edit(d: dict[str, Any]) -> None:
        d["api"]["versions"] = {
            "config": {"from": "setup", "files": ["config/api.toml"], "read": "hash"},
            "flag": {"from": "flags"},
        }
        if deploys is not None:
            d["api"]["deploys"] = deploys

    versions = {
        v["change_kind"]: v["deploys"] for v in node(built(edit), "service:api")["versions"]
    }
    assert versions == {"code_deploy": deploys or "branch", "config": None, "flag": None}


# --- a node named by a second origin gains it -------------------------------------------------------------------


TRACE = [mh.span("s1", "api"), mh.span("s2", "billing", parent="s1")]
PARTNER = [mh.span("p1", "worker", trace="t2"), mh.span("p2", "billing", trace="t2", parent="p1")]


def origins_of(m: Any) -> dict[str, list[str]]:
    return {n["id"]: n["origins"] for n in mh.doc(m)["nodes"]}


def test_gr1_a_declared_node_an_edge_of_a_batch_names_gains_the_batch_s_origin_and_no_other_node_does() -> (
    None
):
    before = built()
    after = spans_on(before, TRACE)
    assert seen_edges(after) == [["service:api", "service:billing", "calls"]]
    want = {i: ["declared"] for i in origins_of(before)}
    want.update({"service:api": ["declared", "trace"], "service:billing": ["trace"]})
    assert origins_of(after) == want
    assert (
        mh.doc(after)["counts"]["new_nodes"] == 1
    )  # the count is of nodes that are not declared, as before


def test_gr1_a_second_origin_is_added_beside_the_first_and_removing_the_partner_s_leaves_the_trace_s() -> (
    None
):
    traced = spans_on(built(), TRACE)
    both = spans_on(traced, PARTNER, origin="partner", source="acme")
    assert seen_edges(both, "partner") == [["job:worker", "service:billing", "calls"]]
    got = origins_of(both)
    assert got["service:billing"] == ["partner", "trace"] and got["job:worker"] == [
        "declared",
        "partner",
    ]
    assert got["service:api"] == ["declared", "trace"]
    stripped = mh.without_partner(mh.doc(both))
    assert (
        stripped["nodes"] == mh.doc(traced)["nodes"]
        and stripped["edges"] == mh.doc(traced)["edges"]
    )
    only_partner = spans_on(built(), PARTNER, origin="partner", source="acme")
    assert "service:billing" not in {
        n["id"] for n in mh.without_partner(mh.doc(only_partner))["nodes"]
    }


def test_gr1_a_refused_pair_names_no_node_and_merge_gives_a_stated_node_the_origin_too() -> None:
    refused = spans_on(
        built(), [mh.span("c1", "billing", destination="api", operation="process")]
    )  # a consumer of a service's name
    assert mh.doc(refused)["counts"]["refused_pairs"] == 1 and origins_of(refused) == origins_of(
        built()
    )
    merged = M().merge(
        built(), edges=[], nodes=[mh.node_obj(mh.seen_node("service", "api", origin="partner"))]
    )
    assert origins_of(merged)["service:api"] == ["declared", "partner"]


def test_gr1_edges_from_spans_gives_what_the_reference_gives_origins_and_all() -> None:
    m = built()
    for batch, origin, source in ((TRACE, "trace", "trace"), (PARTNER, "partner", "acme")):
        got = spans_on(m, batch, origin=origin, source=source)
        mh.same(
            mh.doc(got),
            ref.edges_from_spans(
                mh.doc(m), spans=[mh.span_ref(s) for s in batch], origin=origin, source=source
            ),
        )
        m = got


# --- three spans the main rules do not place --------------------------------------------------------------------


def counts_after(spans: list[dict[str, Any]]) -> dict[str, int]:
    after = mh.doc(spans_on(built(), spans))
    assert sorted(n["id"] for n in after["nodes"]) == sorted(
        n["id"] for n in mh.doc(built())["nodes"]
    ), "a node was made"
    assert seen_edges(spans_on(built(), spans)) == [], "an edge was made"
    return {k: v for k, v in after["counts"].items() if k in ref.SPAN_COUNTS and v}


def test_gr1_a_message_span_with_neither_a_side_nor_a_destination_is_counted_in_no_destination() -> (
    None
):
    assert counts_after([mh.span("m1", "api", operation="settle")]) == {"no_destination": 1}
    assert counts_after(
        [
            mh.span("m1", "api", operation="settle"),
            mh.span("m2", "worker", operation="settle", trace="t2"),
        ]
    ) == {"no_destination": 2}
    assert counts_after([mh.span("m1", "api", operation="settle", destination="events")]) == {
        "message_unsided": 1
    }  # with one, it is unsided


def test_gr1_a_client_message_span_with_no_remote_name_is_not_counted_in_unnamed_remote() -> None:
    assert counts_after([mh.span("m1", "api", kind="CLIENT", operation="send")]) == {
        "no_destination": 1
    }
    assert counts_after([mh.span("m1", "api", kind="CLIENT", operation="settle")]) == {
        "no_destination": 1
    }
    assert counts_after([mh.span("c1", "api", kind="CLIENT")]) == {
        "unnamed_remote": 1
    }  # a client span that is no message span
    sent = spans_on(
        built(), [mh.span("m1", "api", kind="CLIENT", operation="send", destination="events")]
    )
    assert mh.doc(sent)["counts"]["unnamed_remote"] == 0 and seen_edges(sent) == [
        ["channel:events", "service:api", "fed_by"]
    ]


def test_gr1_a_span_of_another_environment_is_as_if_it_were_not_in_the_batch() -> None:
    assert counts_after(
        [mh.span("a1", "api", environment="staging"), mh.span("a2", "billing", parent="a1")]
    ) == {"other_environment": 1}
    here = spans_on(built(), [mh.span("a1", "api"), mh.span("a2", "billing", parent="a1")])
    assert seen_edges(here) == [
        ["service:api", "service:billing", "calls"]
    ]  # the same two, both of this environment
    bridge = [
        mh.span("b0", "api"),
        mh.span("b1", None, parent="b0", environment="staging"),
        mh.span("b2", "billing", parent="b1"),
    ]
    assert counts_after(bridge) == {
        "other_environment": 1
    }  # not counted as nameless, and no bridge


# --- publishes and writes ---------------------------------------------------------------------------------------


def test_gr1_publishes_names_channels_only_and_writes_never_names_a_channel() -> None:
    def publishes_a_service(d: dict[str, Any]) -> None:
        d["api"]["publishes"] = ["events", "notes"]

    def writes_a_channel(d: dict[str, Any]) -> None:
        d["worker"]["writes"] = ["api", "events"]

    message = refusal(publishes_a_service)
    assert "api" in message and "publishes" in message and "notes" not in message
    message = refusal(writes_a_channel)
    assert "worker" in message and "writes" in message and "events" not in message


def test_gr1_writes_to_a_service_a_memory_and_an_index_and_publishes_to_a_channel_load() -> None:
    def edit(d: dict[str, Any]) -> None:
        d["worker"]["writes"] = ["api", "notes", "docs"]
        d["worker"]["publishes"] = ["events"]

    edges = sorted(
        [e["dependent"], e["relation"]]
        for e in mh.doc(built(edit))["edges"]
        if e["dependency"] == "job:worker"
    )
    assert edges == [
        ["channel:events", "fed_by"],
        ["index:docs", "fed_by"],
        ["memory:notes", "fed_by"],
        ["service:api", "fed_by"],
    ]


# --- a whole-repo touch -----------------------------------------------------------------------------------------


def test_gr1_a_whole_repo_touch_gives_a_node_only_at_the_versions_read_from_the_repo_s_files() -> (
    None
):
    def edit(d: dict[str, Any]) -> None:
        d["llm"]["repo"] = "shop"  # a model with a repo, measured: read elsewhere
        d["docs"]["version_from"] = "docs-builds"  # an index read from a build record
        d["shop"]["versions"] = {
            "config": {"from": "setup", "files": ["agent/config.toml"], "read": "hash"},
            "tool_schema": {"from": "schemas"},
        }
        d["api"]["version_from"] = "registry"  # its code is still its code
        d["api"]["versions"] = {"flag": {"from": "flags"}}

    mod, m = M(), built(edit)

    def whole(repo: str) -> list[list[Any]]:
        changed, unmatched = mod.changed_from_paths(
            m,
            touches=[mh.touch_obj({"repo": repo, "paths": [], "renamed_from": [], "whole": True})],
            services=[],
        )
        assert unmatched == ()
        return sorted([c.name, c.change_kind] for c in changed)

    assert whole("shop") == [
        ["greeting", "prompt"],
        ["notes", "memory"],
        ["shop", "code_deploy"],
        ["shop", "config"],
    ]
    assert whole("api") == [
        ["api", "code_deploy"],
        ["lib", "code_deploy"],
        ["worker", "code_deploy"],
    ]
    every = sorted([v["node"], v["change_kind"]] for v in mh.plain(mod.versioned(m)))
    assert (
        ["model:llm", "model"] in every
        and ["agent:shop", "tool_schema"] in every
        and ["service:api", "flag"] in every
    )


# --- ties in the order ------------------------------------------------------------------------------------------


def test_gr1_items_and_unplaced_entries_that_tie_as_far_as_the_kind_are_ordered_by_the_rest_of_the_record() -> (
    None
):
    mod, m = M(), built()
    tied: list[dict[str, Any]] = [
        {
            "name": "api",
            "change_kind": "code_deploy",
            "environment": mh.ENV,
            "keys": ["k0"],
            "events": ["e0"],
        },
        {
            "name": "api",
            "change_kind": "code_deploy",
            "environment": None,
            "keys": ["k2"],
            "events": ["e1"],
        },
        {
            "name": "api",
            "change_kind": "code_deploy",
            "environment": None,
            "keys": ["k1"],
            "events": ["e9"],
        },
        {
            "name": "api",
            "change_kind": "code_deploy",
            "environment": None,
            "keys": ["k1"],
            "events": ["e2"],
        },
        {
            "name": "zzzzzzzz",
            "change_kind": "code_deploy",
            "environment": "staging",
            "keys": ["k8"],
            "events": [],
        },
        {
            "name": "zzzzzzzz",
            "change_kind": "code_deploy",
            "environment": None,
            "keys": ["k7"],
            "events": [],
        },
    ]
    want = [
        ["api", None, ["k1"], ["e2"]],
        ["api", None, ["k1"], ["e9"]],
        ["api", None, ["k2"], ["e1"]],
        ["api", mh.ENV, ["k0"], ["e0"]],
        ["zzzzzzzz", None, ["k7"], []],
        ["zzzzzzzz", "staging", ["k8"], []],
    ]
    texts = set()
    for order in (tied, tied[::-1], tied[3:] + tied[:3]):
        w = mod.walk(
            m,
            door="changes",
            changed=[mh.changed_obj(i) for i in order],
            min_runs=2,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
        d = mh.doc(w)
        assert [
            [i["name"], i["environment"], i["keys"], i["events"]] for i in d["input"]["items"]
        ] == want
        assert [[n["name"], n["reason"], n["keys"]] for n in d["not_on_map"]] == [
            ["zzzzzzzz", "no_match", ["k7"]],
            ["zzzzzzzz", "other_environment", ["k8"]],
        ]
        texts.add(mod.to_json(w))
    assert len(texts) == 1


# --- two models under one request name --------------------------------------------------------------------------


def test_gr1_two_models_that_share_a_request_name_measured_once_give_two_entries_under_that_name() -> (
    None
):
    def edit(d: dict[str, Any]) -> None:
        d["llm"]["names"] = ["gpt-x"]
        d["llm2"] = {
            "kind": "model",
            "version_from": "measurement",
            "names": ["gpt-x"],
            "cited": CITED,
        }
        d["shop"]["calls"] = ["llm", "llm2"]

    mod, m = M(), built(edit)
    pins = [
        p
        for p in mh.plain(mod.pin_nodes(m, measured=mh.measured(("gpt-x", "model"))))
        if p["kind"] == "model"
    ]
    assert pins == [
        {"service": "gpt-x", "kind": "model", "how": "snapshot", "units": ["llm"]},
        {"service": "gpt-x", "kind": "model", "how": "snapshot", "units": ["llm2"]},
    ]
    assert (
        mod.missing(
            m,
            measured=mh.measured(
                ("gpt-x", "model"),
                ("shop", "code_deploy"),
                ("greeting", "prompt"),
                ("api", "code_deploy"),
                ("worker", "code_deploy"),
                ("lib", "code_deploy"),
                ("notes", "memory"),
                ("docs", "index"),
            ),
        )
        == ()
    )


# --- the id to_json writes for an object read with unknown keys -------------------------------------------------


@pytest.mark.parametrize("which", ["map", "walk"])
def test_gr1_to_json_writes_the_id_of_the_bytes_it_writes_and_the_object_keeps_the_id_it_was_read_with(
    which: str,
) -> None:
    mod = M()
    m = today("several.toml")
    x = (
        m
        if which == "map"
        else mod.walk(
            m,
            door="node",
            changed=mod.changed_from_node(m, name="pricing", change_kind="code_deploy"),
            min_runs=2,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
    )
    document = mh.doc(x)
    document["later_addition"] = {"any": ["thing"]}
    text = sealed(document)
    read_id = json.loads(text)["id"]
    assert read_id != document["id"] and read_id == mh.own_id(text)
    back = mod.from_json(text)
    assert back.id == read_id  # the id of the text it was read from
    written = mod.to_json(back)
    assert "later_addition" not in written and written == mod.to_json(x)
    assert json.loads(written)["id"] == mh.own_id(written) == x.id != back.id
    assert mod.from_json(written).id == x.id


# --- watched whole through a shared node with no paths ----------------------------------------------------------


def test_gr1_a_node_with_paths_that_uses_a_same_repo_shared_node_with_none_is_watched_whole() -> (
    None
):
    def with_paths(d: dict[str, Any]) -> None:
        d["api"]["paths"], d["shop"]["paths"] = ["app"], ["agent"]

    def lib_whole(d: dict[str, Any]) -> None:
        with_paths(d)
        del d["lib"]["paths"]

    mod = M()
    watched = {
        w["name"]: [w["paths"], w["whole"]] for w in mh.plain(mod.watched_paths(built(with_paths)))
    }
    assert (
        watched["api"] == [["app", "libs/core"], False]
        and watched["shop"] == [["agent"], False]
        and watched["lib"] == [["libs/core"], False]
    )
    watched = {
        w["name"]: [w["paths"], w["whole"]] for w in mh.plain(mod.watched_paths(built(lib_whole)))
    }
    assert watched["api"] == [[], True] and watched["lib"] == [[], True]
    assert watched["shop"] == [
        ["agent"],
        False,
    ]  # the shared node is in another repo: it adds nothing here


# --- four further refusals --------------------------------------------------------------------------------------


def test_gr1_an_unknown_key_inside_a_cites_or_a_versions_entry_is_refused() -> None:
    def cites(d: dict[str, Any]) -> None:
        d["api"]["cites"] = {
            "lookup": {"dependency": ["api:app.py:11"], "remark": "planted-remark"}
        }

    def versions(d: dict[str, Any]) -> None:
        d["api"]["versions"] = {"config": {"from": "flags", "owner": "planted-owner"}}

    message = refusal(cites)
    assert "api" in message and "cites" in message and "planted-remark" not in message
    message = refusal(versions)
    assert "api" in message and "versions" in message and "planted-owner" not in message


def test_gr1_a_cites_name_that_is_a_table_s_but_that_this_table_has_no_edge_to_is_refused() -> None:
    def no_edge(d: dict[str, Any]) -> None:
        d["api"]["cites"] = {"notes": {"dependency": ["api:app.py:11"]}}

    def an_edge(d: dict[str, Any]) -> None:
        d["api"]["cites"] = {
            "events": {"dependency": ["api:app.py:11"]},
            "lookup": {"dependency": ["api:app.py:12"]},
        }

    message = refusal(no_edge)
    assert "api" in message and "cites" in message
    assert len(mh.doc(built(an_edge))["edges"]) == len(
        mh.doc(built())["edges"]
    )  # a table it publishes to, and one of its tools: both load


def test_gr1_an_alias_that_is_not_an_identifier_and_a_scenario_listed_twice_are_refused() -> None:
    def alias(d: dict[str, Any]) -> None:
        d["api"]["names"] = ["two words"]

    message = refusal(alias)
    assert "api" in message and "names" in message and "two words" not in message
    message = refusal(scenarios=["refund-flow", "faq", "refund-flow"])
    assert "refund-flow" not in message
    assert (
        len(
            [
                n
                for n in mh.doc(built(scenarios=["refund-flow", "faq"]))["nodes"]
                if n["kind"] == "scenario"
            ]
        )
        == 2
    )
