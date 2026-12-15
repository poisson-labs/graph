"""The scenario layer and staleness: GR1.24, GR1.25, GR1.26, GR1.64, GR1.74 and GR1.79.

`run_reach` and `layer` take plain values: a run's scenario, its time and the names of the
tools it called. `mark_stale` takes what was touched and when, and when each node last changed.
The run records of the two worked examples are `demo/runs.json` and `platform/runs.json`,
written to give exactly the rows these tests expect.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from hypothesis import given

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M

T = mh.at("2026-11-12T11:00:00Z")
AS_OF = mh.at("2026-11-12T10:00:00Z")
TS, RT, AG = "service:tools-svc", "service:rates", "agent:support-flow"


def run(m: Any, scenario: str, tools: list[str], minute: int = 0) -> Any:
    return M().run_reach(m, scenario=scenario, at=T + timedelta(minutes=minute), tools=tools)


def layered(m: Any, runs: list[Any], observes: Any = ("tool",)) -> Any:
    return M().layer(m, runs=runs, observes=observes)


# --- GR1.64: run_reach ----------------------------------------------------------------------------------------


def test_gr1_64_run_reach_gives_the_id_of_the_tool_node_that_holds_each_name_and_otherwise_tool_and_the_name() -> (
    None
):
    m = mh.mod_map("demo", layer=False)
    reach = run(
        m, "refund_request", ["quote_refund", "get_trip_details", "quote_refund", "never_declared"]
    )
    assert reach.nodes == frozenset(
        {"tool:quote_refund", "tool:get_trip_details", "tool:never_declared"}
    )
    assert reach.scenario == "refund_request" and reach.at == T
    assert run(m, "refund_request", []).nodes == frozenset()
    assert run(m, "not a declared scenario", []).scenario == ref.hashed("not a declared scenario")
    assert run(m, "x", ["look up order"]).nodes == frozenset(
        {"tool:" + ref.hashed("look up order")}
    )


def test_gr1_64_run_reach_refuses_a_time_that_is_not_utc() -> None:
    from datetime import datetime, timezone

    m = mh.mod_map("demo", layer=False)
    for bad in (
        datetime(2026, 11, 12, 11, 0),
        datetime(2026, 11, 12, 11, 0, tzinfo=timezone(timedelta(hours=1))),
    ):
        with pytest.raises(ValueError):
            M().run_reach(m, scenario="refund_request", at=bad, tools=[])
    with pytest.raises(TypeError):
        M().run_reach(m, scenario="refund_request", at="2026-11-12T11:00:00Z", tools=[])


# --- GR1.25, GR1.26, GR1.79: layer ------------------------------------------------------------------------------


def test_gr1_25_the_demo_s_run_records_give_the_printed_rows() -> None:
    rows = {r["scenario"]: r for r in mh.doc(mh.mod_map("demo"))["scenarios"]}
    assert rows == {r["scenario"]: r for r in mh.read("demo/printed-map.json")["scenarios"]}
    assert [(r["nodes"], r["runs"]) for r in rows["flight_cancellation"]["reaches"]] == [
        (["tool:faq_lookup_tool"], 2),
        (["tool:get_trip_details"], 13),
        (["tool:get_trip_details", "tool:quote_refund"], 9),
    ]


def test_gr1_25_the_platform_s_run_records_give_the_documented_rows() -> None:
    rows = {
        r["scenario"]: [(x["nodes"], x["runs"]) for x in r["reaches"]]
        for r in mh.doc(mh.mod_map("platform"))["scenarios"]
    }
    assert rows == {
        "refund": [(["tool:order_status", "tool:refund_quote"], 6), (["tool:refund_quote"], 34)],
        "order_lookup": [(["tool:order_status"], 36)],
        "greeting": [([], 32)],
    }
    assert {r["scenario"]: r["runs"] for r in mh.doc(mh.mod_map("platform"))["scenarios"]} == {
        "refund": 40,
        "order_lookup": 36,
        "greeting": 32,
    }


def test_gr1_25_layer_counts_each_run_once_in_the_signature_of_exactly_the_nodes_it_reached() -> (
    None
):
    m = mh.mod_map("demo", layer=False)
    runs = [
        run(m, "refund_request", ["quote_refund", "get_trip_details"], 5),
        run(m, "refund_request", ["get_trip_details", "quote_refund"], 1),
        run(m, "refund_request", ["quote_refund"], 9),
        run(m, "refund_request", [], 3),
        run(m, "refund_request", [], 2),
        run(m, "flight_cancellation", ["get_trip_details"], 7),
    ]
    d = mh.doc(layered(m, runs))
    refund, flight = (
        next(r for r in d["scenarios"] if r["scenario"] == s)
        for s in ("refund_request", "flight_cancellation")
    )
    assert [(x["nodes"], x["runs"]) for x in refund["reaches"]] == [
        ([], 2),
        (["tool:get_trip_details", "tool:quote_refund"], 2),
        (["tool:quote_refund"], 1),
    ]
    assert refund["runs"] == 5 == sum(x["runs"] for x in refund["reaches"])
    assert (refund["since"], refund["last_at"]) == ("2026-11-12T11:01:00Z", "2026-11-12T11:09:00Z")
    assert (flight["runs"], flight["since"], flight["last_at"]) == (
        1,
        "2026-11-12T11:07:00Z",
        "2026-11-12T11:07:00Z",
    )


def test_gr1_25_layer_replaces_the_rows_and_a_scenario_with_no_run_has_no_row() -> None:
    m = mh.mod_map("demo")
    again = layered(m, [run(m, "refund_request", ["quote_refund"])])
    assert [(r.scenario, r.runs) for r in again.rows] == [("refund_request", 1)]
    assert layered(m, []).rows == ()


def test_gr1_26_a_tool_the_map_lacks_becomes_a_tool_node_of_origin_trace_with_no_code_and_no_edge() -> (
    None
):
    m = mh.mod_map("demo", layer=False)
    before = mh.doc(m)
    after = mh.doc(
        layered(
            m,
            [
                run(m, "refund_request", ["quote_refund", "ghost_tool"]),
                run(m, "refund_request", ["ghost_tool"]),
            ],
        )
    )
    (ghost,) = [n for n in after["nodes"] if n["id"] == "tool:ghost_tool"]
    assert (ghost["kind"], ghost["code"], ghost["core"], ghost["origins"], ghost["versions"]) == (
        "tool",
        False,
        False,
        ["trace"],
        [],
    )
    assert after["edges"] == before["edges"]
    assert [n for n in after["nodes"] if n["id"] != "tool:ghost_tool"] == before["nodes"]
    assert after["counts"]["new_nodes"] == 1


def test_gr1_26_rows_of_a_scenario_the_setup_does_not_list_are_kept_and_counted() -> None:
    m = mh.mod_map("demo", layer=False)
    after = mh.doc(
        layered(
            m,
            [
                run(m, "refund_request", []),
                run(m, "not_in_the_setup", ["quote_refund"]),
                run(m, "another one", []),
            ],
        )
    )
    assert after["counts"]["unlisted_rows"] == 2 and len(after["scenarios"]) == 3
    assert not [
        n
        for n in after["nodes"]
        if n["kind"] == "scenario" and n["name"] not in ("refund_request", "flight_cancellation")
    ]


def test_gr1_79_layer_sets_observes_to_what_it_was_given_in_node_kinds_order_and_refuses_a_word_outside() -> (
    None
):
    mod, m = M(), mh.mod_map("demo", layer=False)
    assert m.observes == ()
    assert layered(m, [], ("tool",)).observes == ("tool",)
    assert layered(m, [], ["tool", "service", "memory", "agent"]).observes == (
        "agent",
        "service",
        "memory",
        "tool",
    )
    assert mh.doc(layered(m, [], ("memory", "tool")))["observes"] == ["memory", "tool"]
    for bad in (("tools",), ("tool", "database"), ("Tool",)):
        with pytest.raises(ValueError):
            layered(m, [], bad)
    assert mod.NODE_KINDS.index("memory") < mod.NODE_KINDS.index("tool")


@gen.examples(120)
@given(gen.worlds())
def test_gr1_25_layer_gives_what_the_reference_gives_and_a_brute_force_count_on_generated_runs(
    world: dict[str, Any],
) -> None:
    mod = M()
    m = gen.mod_built(world, "spans")
    reaches = [mod.run_reach(m, **r) for r in world["runs"]]
    assert [mh.plain(x) for x in reaches] == [
        {**x, "at": ref.time_text(x["at"])}
        for x in (ref.run_reach(mh.doc(m), **r) for r in world["runs"])
    ]
    after = mod.layer(m, runs=reaches, observes=tuple(world["observes"]))
    d = mh.doc(after)
    mh.same(
        d,
        ref.layer(
            mh.doc(m),
            runs=[ref.run_reach(mh.doc(m), **r) for r in world["runs"]],
            observes=world["observes"],
        ),
    )
    for row in d["scenarios"]:
        mine = [x for x in reaches if x.scenario == row["scenario"]]
        assert row["runs"] == len(mine) == sum(x["runs"] for x in row["reaches"])
        for reach in row["reaches"]:
            assert reach["runs"] == sum(
                1 for x in mine if sorted(x.nodes) == reach["nodes"]
            )  # counted per run, by brute force
        assert (row["since"], row["last_at"]) == (
            ref.time_text(min(x.at for x in mine)),
            ref.time_text(max(x.at for x in mine)),
        )
    turned = mod.layer(m, runs=list(reversed(reaches)), observes=tuple(reversed(world["observes"])))
    assert mod.to_json(turned) == mod.to_json(after)


# --- GR1.24, GR1.74: mark_stale -----------------------------------------------------------------------------------


def stale_edges(m: Any) -> list[list[str]]:
    return sorted(
        [e["dependent"], e["dependency"], e["relation"]] for e in mh.doc(m)["edges"] if e["stale"]
    )


def marked(
    m: Any,
    touched: dict[str, list[tuple[str, Any]]] | None = None,
    changed_at: dict[str, Any] | None = None,
) -> Any:
    return M().mark_stale(m, touched=touched or {}, changed_at=changed_at or {})


E3 = [TS, RT, "calls"]


def test_gr1_24_a_declared_origin_is_stale_exactly_when_a_cited_file_was_touched_after_its_as_of() -> (
    None
):
    m = mh.mod_map("platform")
    after = AS_OF + timedelta(minutes=30)
    assert stale_edges(marked(m, {"platform": [("services/tools/rates_client.py", after)]})) == [
        E3
    ]  # the dependent end's file
    assert stale_edges(marked(m, {"platform": [("services/rates/routes.py", after)]})) == sorted(
        [E3, [RT, "shared:common", "uses"], [RT, "shared:platform-lock", "uses"]]
    )  # the dependency end's file; rates' own table cites it too, for its two uses edges
    assert (
        stale_edges(marked(m, {"platform": [("services/tools/rates_client.py", AS_OF)]})) == []
    )  # at the confirmation, not after
    assert (
        stale_edges(
            marked(m, {"platform": [("services/tools/rates_client.py", AS_OF - timedelta(days=1))]})
        )
        == []
    )
    assert stale_edges(
        marked(
            m,
            {
                "platform": [
                    ("services/tools/rates_client.py", AS_OF - timedelta(days=1)),
                    ("services/tools/rates_client.py", after),
                ]
            },
        )
    ) == [E3]
    assert (
        stale_edges(
            marked(
                m,
                {
                    "platform": [
                        ("services/tools/other_client.py", after),
                        ("services/tools", after),
                        ("README.md", after),
                    ]
                },
            )
        )
        == []
    )  # an uncited file
    assert (
        stale_edges(marked(m, {"orders-service": [("services/tools/rates_client.py", after)]}))
        == []
    )  # the same path in another repo
    assert stale_edges(marked(m)) == []


def test_gr1_24_a_touched_file_marks_the_edge_that_cites_it_and_no_other() -> None:
    m = mh.mod_map("platform")
    got = stale_edges(
        marked(m, {"platform": [("services/tools/events.py", AS_OF + timedelta(seconds=1))]})
    )
    assert (
        got == sorted([["channel:refund-events", TS, "fed_by"]])
    )  # tools-svc's cites.refund-events; the channel's own table cites it too, and has no edge of its own


def test_gr1_24_a_trace_or_partner_origin_is_stale_exactly_when_its_last_seen_is_before_the_last_change_to_either_end() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    seen_at = "2026-11-12T12:00:00Z"
    m = mod.merge(
        m,
        edges=[
            mh.edge_obj(mh.seen_edge(AG, TS, "calls", first="2026-11-12T11:00:00Z", last=seen_at))
        ],
        nodes=[],
    )
    edge = [AG, TS, "calls"]
    for end in (AG, TS):
        assert stale_edges(marked(m, changed_at={end: mh.at(seen_at) + timedelta(seconds=1)})) == [
            edge
        ]
        assert stale_edges(marked(m, changed_at={end: mh.at(seen_at)})) == []
        assert (
            stale_edges(marked(m, changed_at={end: mh.at("2026-11-12T11:30:00Z")})) == []
        )  # after first_seen, before last_seen
    assert (
        stale_edges(
            marked(
                m,
                changed_at={
                    RT: mh.at("2026-11-13T00:00:00Z"),
                    "service:orders": mh.at("2026-11-13T00:00:00Z"),
                },
            )
        )
        == []
    )  # neither end
    assert (
        stale_edges(marked(m, changed_at={"tools-svc": mh.at("2026-11-13T00:00:00Z")})) == []
    )  # read by node id, not by name


def test_gr1_24_an_edge_is_stale_only_when_every_one_of_its_origins_is() -> None:
    mod, m = M(), mh.mod_map("platform")
    m = mod.merge(
        m, edges=[mh.edge_obj(mh.seen_edge(TS, RT, "calls", last="2026-11-12T12:00:00Z"))], nodes=[]
    )
    touched = {"platform": [("services/tools/rates_client.py", AS_OF + timedelta(minutes=30))]}
    later = {RT: mh.at("2026-11-12T13:00:00Z")}
    assert (
        stale_edges(marked(m, touched)) == []
    )  # the declared origin is stale, the trace origin is not
    assert stale_edges(marked(m, None, later)) == []  # the other way round
    assert stale_edges(marked(m, touched, later)) == [E3]  # both


def test_gr1_24_a_stale_edge_is_walked_marking_edges_stale_leaves_the_downstream_set_and_the_path_unchanged() -> (
    None
):
    cases = {c["id"]: c for c in mh.read("platform/walks.json")}
    m = mh.mod_map("platform")
    every = marked(
        m,
        {
            "platform": [
                (c["at"].split(":", 1)[1].rsplit(":", 1)[0], AS_OF + timedelta(hours=1))
                for e in mh.doc(m)["edges"]
                for o in e["origins"]
                for c in o["cited"]
                if c["at"].startswith("platform:")
            ]
        },
    )
    assert len(stale_edges(every)) >= 13
    for name in ("A", "B", "C", "D", "F", "G"):
        fresh, stale = mh.doc(mh.mod_walk(m, cases[name])), mh.doc(mh.mod_walk(every, cases[name]))
        assert [d["node"] for d in stale["downstream"]] == [
            d["node"] for d in fresh["downstream"]
        ], name
        assert stale["path"] == fresh["path"] and stale["changed"] == fresh["changed"], name
    j = cases["J"]
    mh.expect_walk(
        mh.doc(
            mh.mod_walk(
                marked(m, {r: [(p, mh.at(t)) for p, t in v] for r, v in j["touched"].items()}), j
            )
        ),
        j["expect"],
    )


def test_gr1_74_mark_stale_computes_the_mark_afresh_is_idempotent_and_reads_changed_at_by_node_id() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    touched = {"platform": [("services/tools/rates_client.py", AS_OF + timedelta(minutes=30))]}
    once = marked(m, touched)
    assert mod.to_json(marked(once, touched)) == mod.to_json(once) and marked(once, touched) == once
    assert (
        stale_edges(marked(once)) == []
    )  # afresh: with nothing touched, nothing is stale any longer
    assert mod.to_json(marked(once)) == mod.to_json(marked(m))
    assert mh.doc(once)["id"] != mh.doc(m)["id"]  # the mark is part of the map's state


def test_gr1_74_merge_edges_from_spans_and_layer_each_return_a_map_on_which_no_edge_is_stale() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    stale = marked(
        m,
        {
            "platform": [
                ("services/tools/rates_client.py", AS_OF + timedelta(minutes=30)),
                ("services/tools/events.py", AS_OF + timedelta(minutes=30)),
            ]
        },
    )
    assert len(stale_edges(stale)) == 2
    assert stale_edges(mod.merge(stale, edges=[], nodes=[])) == []
    assert (
        stale_edges(mod.merge(stale, edges=[mh.edge_obj(mh.seen_edge(AG, TS, "calls"))], nodes=[]))
        == []
    )
    assert stale_edges(mod.edges_from_spans(stale, spans=[], origin="trace", source="trace")) == []
    assert (
        stale_edges(
            mod.edges_from_spans(
                stale,
                spans=[mh.span_obj(s) for s in mh.read("platform/spans.json")],
                origin="trace",
                source="trace",
            )
        )
        == []
    )
    assert stale_edges(mod.layer(stale, runs=[], observes=("tool",))) == []


@gen.examples(120)
@given(gen.worlds())
def test_gr1_24_mark_stale_gives_what_the_reference_gives_and_never_shrinks_a_walk_on_generated_maps(
    world: dict[str, Any],
) -> None:
    mod = M()
    m = gen.mod_built(world, "layer")
    after = mod.mark_stale(m, touched=world["touched"], changed_at=world["changed_at"])
    mh.same(
        mh.doc(after),
        ref.mark_stale(mh.doc(m), touched=world["touched"], changed_at=world["changed_at"]),
    )
    assert mod.to_json(
        mod.mark_stale(after, touched=world["touched"], changed_at=world["changed_at"])
    ) == mod.to_json(after)
    fresh, stale = mh.doc(gen.mod_walk(m, world)), mh.doc(gen.mod_walk(after, world))
    assert [d["node"] for d in stale["downstream"]] == [d["node"] for d in fresh["downstream"]]
    assert (
        stale["path"] == fresh["path"]
        and stale["changed"] == fresh["changed"]
        and stale["core"] == fresh["core"]
    )
    for a, b in zip(fresh["scenarios"], stale["scenarios"]):
        if a["outcome"] == "reached":
            assert b["outcome"] == "reached"  # staleness never turns reached into anything else
        if b["outcome"] == "not_seen":
            assert a["outcome"] == "not_seen"  # and never yields not_seen
