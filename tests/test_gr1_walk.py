"""The walk: GR1.2 to GR1.7, GR1.9, GR1.27 to GR1.37, GR1.40, GR1.41, GR1.46 to GR1.48, GR1.50 to
GR1.58, GR1.65, GR1.71, GR1.76, GR1.77, and what GR1.62 says of the walk's arguments.

Every walk written out by hand is a case of `tests/fixtures/map/<example>/walks.json`: the demo's,
the platform's (A to L) and the lab's, a third, small declaration in which every rule of the walk
has a case. Each case is walked by the module and laid beside its expectation, and beside the
reference's walk of the module's own map. The tests named for an invariant below then say, of
those same walks, what the invariant says.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

import poisson_graph as pu
from tests import map_helpers as mh
from tests import map_reference as ref
from tests import sets_helpers as sh
from tests.map_helpers import M

WALKS = {f"{example}-{case['id']}": (example, case) for example, case in mh.walk_cases()}


def walked(name: str, **over: Any) -> tuple[Any, Any, dict[str, Any]]:
    """A case's map and walk by the module, and the walk as its document."""
    example, case = WALKS[name]
    case = {**case, **over}
    m = mh.case_mod_map(example, case)
    w = mh.mod_walk(m, case)
    return m, w, mh.doc(w)


def items(*names: Any, **more: Any) -> dict[str, Any]:
    """A case of the `changes` door from names, or (name, change kind) pairs."""
    made = [
        {"name": n, "change_kind": "code_deploy", "environment": "production"}
        if isinstance(n, str)
        else {"name": n[0], "change_kind": n[1], "environment": "production"}
        for n in names
    ]
    return {"door": "changes", "items": made, **more}


def nodes_of(w: dict[str, Any]) -> list[str]:
    return [d["node"] for d in w["downstream"]]


def outcomes(w: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    return {s["scenario"]: (s["outcome"], s["reason"], s["reaching"]) for s in w["scenarios"]}


# --- every walk written out by hand -----------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(WALKS))
def test_every_walk_written_by_hand_is_what_the_module_gives(name: str) -> None:
    example, case = WALKS[name]
    m = mh.case_mod_map(example, case)
    for dependent, dependency, relation in case.get("stale_edges", ()):
        assert [
            e.stale
            for e in m.edges
            if (e.dependent, e.dependency, e.relation) == (dependent, dependency, relation)
        ] == [True]
    mh.expect_walk(mh.doc(mh.mod_walk(m, case)), case["expect"])


@pytest.mark.parametrize("name", sorted(WALKS))
def test_every_walk_written_by_hand_is_what_the_reference_gives_of_the_same_map(name: str) -> None:
    m, w, d = walked(name)
    mh.same(d, mh.ref_walk_of(m, w))
    assert (
        d["map"] == mh.doc(m)["id"]
        and d["environment"] == mh.doc(m)["environment"]
        and d["counts"] == mh.doc(m)["counts"]
    )


@pytest.mark.parametrize("name", sorted(n for n, (_, c) in WALKS.items() if c["door"] != "changes"))
def test_the_path_and_node_doors_give_the_items_the_reference_gives(name: str) -> None:
    example, case = WALKS[name]
    m = mh.case_mod_map(example, case)
    got, unmatched = mh.case_changed_mod(m, case)
    want, want_unmatched = mh.case_changed_ref(mh.doc(m), case)
    assert sorted((c.name, c.change_kind or "") for c in got) == sorted(
        (i["name"], i["change_kind"] or "") for i in want
    )
    assert list(unmatched) == want_unmatched
    assert all(
        c.keys == () and c.events == () for c in got
    )  # a pull request and a question supply no key


def test_gr1_02_the_demo_s_change_set_walk_is_the_printed_document_byte_for_byte() -> None:
    printed = mh.read("demo/printed-walk.json")
    case = {
        "door": "changes",
        "items": printed["input"]["items"],
        "change_set": printed["input"]["change_set"],
        "min_runs": printed["min_runs"],
        "core_changed_at": printed["core_changed_at"],
    }
    assert (
        M().to_json(mh.mod_walk(mh.mod_map("demo"), case))
        == (mh.FIX / "demo/walk-change-set.json").read_text()
    )


@pytest.mark.parametrize(
    "name",
    [
        "demo-1",
        "demo-4",
        "platform-A",
        "platform-C",
        "platform-H",
        "lab-deep",
        "lab-folding",
        "lab-direct",
    ],
)
def test_gr1_02_the_same_arguments_give_equal_walks_and_byte_identical_json(name: str) -> None:
    mod = M()
    example, case = WALKS[name]
    first, second = (mh.mod_walk(mh.case_mod_map(example, case), case) for _ in range(2))
    assert (
        first == second
        and hash(first) == hash(second)
        and mod.to_json(first) == mod.to_json(second)
    )
    assert first.id == second.id == mh.doc(first)["id"]


# --- GR1.3, GR1.57, GR1.41: the downstream set and the path -------------------------------------------------------


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_03_the_downstream_set_is_the_reverse_closure_by_brute_force_and_is_closed_under_dependency(
    name: str,
) -> None:
    m, _, w = walked(name)
    d = mh.doc(m)
    down = set(nodes_of(w))
    assert down == mh.closure(d, {c["node"] for c in w["changed"]})
    for dependent, dependency, _ in mh.followed(d):
        assert dependency not in down or dependent in down


def test_gr1_03_a_dependent_three_hops_away_is_in_the_set_and_a_dependency_of_the_changed_node_is_not() -> (
    None
):
    _, _, w = walked("lab-deep")
    assert {"service:back", "service:front", "tool:t_front", "channel:q", "service:worker2"} <= set(
        nodes_of(w)
    )  # one, two, three and more hops
    _, _, back = walked("lab-back")
    assert "service:deep" not in nodes_of(
        back
    )  # back depends on deep; the walk goes against the edge, never along it
    _, _, a = walked("platform-A")
    assert "job:rates-sync" not in nodes_of(a) and "shared:common" not in nodes_of(a)


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_57_the_path_is_exactly_the_map_s_edges_whose_dependency_is_downstream_but_for_released_uses_edges(
    name: str,
) -> None:
    m, _, w = walked(name)
    d = mh.doc(m)
    down = set(nodes_of(w))
    assert {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]} == {
        (a, b, r) for a, b, r in mh.followed(d) if b in down
    }
    own = {c["node"]: mh.closure(d, [c["node"]]) for c in w["changed"]}
    for p in w["path"]:
        assert (
            p["serves"] == sorted(c for c, reached in own.items() if p["dependency"] in reached)
            and p["serves"]
        )


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_41_every_path_edge_is_a_map_edge_with_both_ends_downstream_and_every_downstream_node_is_changed_or_a_path_edge_s_dependent(
    name: str,
) -> None:
    m, _, w = walked(name)
    edges = {(e["dependent"], e["dependency"], e["relation"]) for e in mh.doc(m)["edges"]}
    down, changed = set(nodes_of(w)), {c["node"] for c in w["changed"]}
    for p in w["path"]:
        assert (
            (p["dependent"], p["dependency"], p["relation"]) in edges
            and p["dependent"] in down
            and p["dependency"] in down
        )
    assert down == changed | {p["dependent"] for p in w["path"]}
    for d in w["downstream"]:
        assert d["reached_from"] and set(d["reached_from"]) <= changed


def test_gr1_57_an_edge_to_a_node_already_reached_is_on_the_path() -> None:
    _, _, w = walked("lab-deep")
    path = {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]}
    # side is reached from deep directly and again from worker2: both edges are on the path, not only the first visit's
    assert {
        ("service:side", "service:deep", "calls"),
        ("service:side", "service:worker2", "fed_by"),
    } <= path
    _, _, pong = walked("lab-pong")
    assert {(p["dependent"], p["dependency"]) for p in pong["path"]} >= {
        ("service:ping", "service:pong"),
        ("service:pong", "service:ping"),
    }


# --- GR1.4, GR1.33, GR1.34, GR1.35: each scenario's outcome ---------------------------------------------------------


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_04_every_scenario_of_the_setup_has_exactly_one_outcome_overall_and_for_each_connected_or_dead_end_changed_node(
    name: str,
) -> None:
    mod = M()
    m, _, w = walked(name)
    listed = sorted(n["name"] for n in mh.doc(m)["nodes"] if n["kind"] == "scenario")
    judged = sorted({c["node"] for c in w["changed"] if c["status"] in ("connected", "dead_end")})
    assert [s["scenario"] for s in w["scenarios"]] == (listed if w["connected"] else [])
    for s in w["scenarios"]:
        assert s["outcome"] in mod.OUTCOMES and 0 <= s["reaching"] <= s["runs"]
        assert (
            (s["reason"] in mod.UNKNOWN_REASONS)
            if s["outcome"] == "unknown"
            else s["reason"] in (None, "core")
        )
        assert s["reason"] is None if s["outcome"] == "not_seen" else True
        assert [p["node"] for p in s["per_change"]] == judged
        for p in s["per_change"]:
            assert p["outcome"] in mod.OUTCOMES and 0 <= p["reaching"] <= s["runs"]


def test_gr1_04_not_seen_carries_its_run_count_and_below_min_runs_a_reach_is_reached_and_no_reach_is_too_few_runs() -> (
    None
):
    _, _, a = walked("platform-A")
    (greeting,) = [s for s in a["scenarios"] if s["scenario"] == "greeting"]
    assert (greeting["outcome"], greeting["reason"], greeting["runs"], greeting["reaching"]) == (
        "not_seen",
        None,
        32,
        0,
    )
    _, _, demo = walked("demo-5")  # 24 runs, below 30, with a reach
    assert outcomes(demo) == {
        "flight_cancellation": ("reached", None, 22),
        "refund_request": ("reached", None, 24),
    }
    _, _, side = walked("lab-side")
    assert outcomes(side)["s_few"] == ("unknown", "too_few_runs", 0) and outcomes(side)[
        "s_few_none"
    ] == ("unknown", "too_few_runs", 0)
    _, _, deep = walked("lab-deep")
    assert outcomes(deep)["s_few"] == (
        "reached",
        None,
        3,
    )  # three runs, each a reach: evidence that it can


def test_gr1_04_one_run_short_of_min_runs_is_too_few_and_exactly_min_runs_is_enough() -> None:
    assert outcomes(walked("lab-min-runs-31")[2])["s_front"] == ("unknown", "too_few_runs", 0)
    assert outcomes(walked("lab-side")[2])["s_front"] == ("not_seen", None, 0)
    assert outcomes(walked("lab-min-runs-3")[2])["s_few_none"] == ("not_seen", None, 0)
    for name in ("lab-min-runs-1", "lab-min-runs-3", "lab-min-runs-31"):
        assert walked(name)[2]["min_runs"] == WALKS[name][1]["min_runs"]


def test_gr1_33_each_outcome_follows_the_documented_table_in_its_order() -> None:
    order = {  # which case shows which rule winning over the next that also holds
        "lab-stale-rows": ("s_few_none", "too_few_runs"),  # 4 before 5
        "lab-rule-5-before-6": ("s_front", "stale"),  # 5 before 6
        "lab-mem": ("s_ghost", "not_observed"),  # 6 before 7
        "lab-rule-6-before-8": ("s_none", "not_observed"),  # 6 before 8
        "lab-rule-7-before-8": ("s_ghost", "undeclared_tool"),  # 7 before 8
        "platform-L": ("refund", "undeclared_tool"),  # 7 before 9
        "lab-rule-8-before-9": ("s_none", "stale_map"),  # 8 before 9
        "lab-rule-9-before-10": ("s_none", "dead_end"),  # 9 before 10
        "lab-pr-side-and-an-uncovered-path": ("s_ghost", "undeclared_tool"),  # 7 before 10
        "lab-only-an-uncovered-path": ("s_few", "too_few_runs"),  # 4 before 10
    }
    for name, (scenario, reason) in order.items():
        got = outcomes(walked(name)[2])[scenario]
        assert got[:2] == ("unknown", reason), (name, got)
    assert outcomes(walked("lab-store")[2])["s_norow"] == (
        "reached",
        "core",
        0,
    )  # 1 before 3: core, though no run was recorded
    assert outcomes(walked("lab-stale-rows")[2])["s_side"] == ("reached", None, 30)  # 2 before 5
    assert outcomes(walked("lab-side")[2])["s_norow"] == ("unknown", "no_runs", 0)  # 3


def test_gr1_33_rule_10_is_applied_to_the_walk_as_a_whole_only() -> None:
    _, _, w = walked("lab-pr-side-and-an-uncovered-path")
    (front,) = [s for s in w["scenarios"] if s["scenario"] == "s_front"]
    assert (front["outcome"], front["reason"]) == ("unknown", "unmatched_path")
    assert [(p["node"], p["outcome"], p["reason"]) for p in front["per_change"]] == [
        ("service:side", "not_seen", None)
    ]


def test_gr1_33_a_row_whose_scenario_the_setup_does_not_list_is_not_classified_and_is_counted() -> (
    None
):
    mod = M()
    m = mh.mod_map("lab", layer=False)
    runs = [
        mod.run_reach(m, scenario=s, at=mh.at("2026-11-12T11:00:00Z"), tools=["t_side"])
        for s in ("s_side", "not_in_the_setup", "nor this one")
    ]
    w = mh.doc(mh.mod_walk(mod.layer(m, runs=runs, observes=("tool",)), items("side", min_runs=1)))
    assert w["counts"]["unlisted_rows"] == 2
    assert len(w["scenarios"]) == 9 and "not_in_the_setup" not in [
        s["scenario"] for s in w["scenarios"]
    ]


def test_gr1_34_reaching_is_the_number_of_runs_whose_signature_meets_the_set_never_a_sum_over_nodes() -> (
    None
):
    printed = mh.read("demo/printed-walk.json")
    _, _, both = walked("demo-5", door="changes", items=printed["input"]["items"])
    by = {s["scenario"]: s for s in both["scenarios"]}
    assert (
        by["flight_cancellation"]["reaching"] == 22
    )  # 13 + 9: the 9 runs that called both tools are counted once, not 22 + 9
    assert by["refund_request"]["reaching"] == 24 == by["refund_request"]["runs"]
    assert {p["node"]: p["reaching"] for p in by["flight_cancellation"]["per_change"]} == {
        "service:booking": 22,
        "service:pricing": 9,
    }
    _, _, a = walked("platform-A")
    assert outcomes(a)["refund"] == ("reached", None, 40)  # not 40 + 6
    _, _, mix = walked("lab-deep")
    assert outcomes(mix)["s_mix"] == (
        "reached",
        None,
        15,
    )  # 10 runs called both of the set's tools and 5 one of them


def test_gr1_35_a_stale_row_with_a_reach_is_reached_and_marked_and_with_none_is_unknown_stale() -> (
    None
):
    _, _, w = walked("lab-stale-rows")
    by = {s["scenario"]: s for s in w["scenarios"]}
    assert (by["s_side"]["outcome"], by["s_side"]["reason"], by["s_side"]["stale"]) == (
        "reached",
        None,
        True,
    )
    assert (by["s_front"]["outcome"], by["s_front"]["reason"], by["s_front"]["stale"]) == (
        "unknown",
        "stale",
        True,
    )
    assert by["s_norow"]["stale"] is False and w["core_changed_at"] == "2026-11-12T11:00:01Z"
    assert "not_seen" not in [s["outcome"] for s in w["scenarios"]]


@pytest.mark.parametrize(
    "core_changed_at,stale",
    [
        (None, False),
        ("2026-11-12T10:59:59Z", False),
        ("2026-11-12T11:00:00Z", False),
        ("2026-11-12T11:00:00.000001Z", True),
        ("2026-11-12T11:30:00Z", True),
        ("2026-11-13T00:00:00Z", True),
    ],
)
def test_gr1_35_a_row_is_stale_exactly_when_core_changed_at_is_not_null_and_the_row_s_since_is_before_it(
    core_changed_at: Any, stale: bool
) -> None:
    _, _, w = walked(
        "lab-side", core_changed_at=core_changed_at
    )  # every row's first run is at 11:00:00
    assert {s["stale"] for s in w["scenarios"] if s["runs"]} == {stale}
    assert outcomes(w)["s_front"][:2] == (("unknown", "stale") if stale else ("not_seen", None))
    assert outcomes(w)["s_side"][:2] == ("reached", None)


# --- GR1.5, GR1.9, GR1.48, GR1.50: what is not on the map -------------------------------------------------------------


def test_gr1_05_a_changed_item_that_matches_no_node_gives_no_changed_node_and_no_scenario_and_never_raises() -> (
    None
):
    _, _, w = walked("demo-4")
    assert (
        w["changed"] == []
        and w["downstream"] == []
        and w["path"] == []
        and w["connected"] is False
        and w["scenarios"] == []
    )
    assert [(n["name"], n["change_kind"], n["reason"], n["nearest"]) for n in w["not_on_map"]] == [
        ("pricng", "code_deploy", "no_match", ["pricing"])
    ]
    for name in (
        "x" * 200,
        "PRICING",
        "tool:quote_refund",
        "service:pricing",
        "scenario:refund_request",
        "refund_request",
    ):
        other = mh.doc(mh.mod_walk(mh.mod_map("demo"), items(name)))
        assert (
            other["changed"] == [] and other["scenarios"] == [] and other["connected"] is False
        ), name
        assert [n["name"] for n in other["not_on_map"]] == [name]


def test_gr1_05_an_unmatched_item_beside_a_matched_one_is_listed_and_the_walk_is_still_classified() -> (
    None
):
    _, _, w = walked("lab-side-and-nope")
    assert (
        [c["node"] for c in w["changed"]] == ["service:side"]
        and w["connected"] is True
        and len(w["scenarios"]) == 9
    )
    assert [(n["name"], n["keys"], n["reason"]) for n in w["not_on_map"]] == [
        ("sied", ["00000000000000bb"], "no_match")
    ]


def test_gr1_09_a_changed_name_that_matches_no_node_is_never_placed_on_the_nearest() -> None:
    for name, near in (
        ("pricng", "service:pricing"),
        ("pricing-svc", "service:pricing"),
        ("Pricing", "service:pricing"),
        ("quote-refund", "tool:quote_refund"),
    ):
        w = mh.doc(mh.mod_walk(mh.mod_map("demo"), items(name)))
        assert w["changed"] == [] and near not in nodes_of(w), name
        assert near.split(":", 1)[1] in w["not_on_map"][0]["nearest"]


def nearest_by_the_rule(m: dict[str, Any], name: str) -> list[str]:
    """The nearest names, by brute force with the suite's own Levenshtein."""

    def norm(text: str) -> str:
        return "".join(ch for ch in text.lower() if ch not in "-_.")

    kept = {}
    for n in m["nodes"]:
        if n["kind"] == "scenario":
            continue
        for written in (n["name"], *n["names"]):
            a, b = norm(name), norm(written)
            distance = mh.levenshtein(a, b)
            if distance <= 2 or (a and b and (a in b or b in a)):
                kept[written] = distance
    return [w for w, _ in sorted(kept.items(), key=lambda pair: (pair[1], pair[0]))][:3]


ASKED = [
    "pricng",
    "pricing-svc",
    "PRICING",
    "quote.refund",
    "gpt4.1mini",
    "claude",
    "tools",
    "lookup",
    "booking_service",
    "zzzzzzzz",
    "li",
    "lib",
    "s",
    "side",
    "sied",
    "worker3",
    "island-2",
    "T_FRONT",
    "own",
    "refund",
    "---",
    "a",
    "ping-pong",
    "lock.file",
    "sim_model",
]


@pytest.mark.parametrize("example", ["demo", "platform", "lab"])
def test_gr1_48_nearest_follows_the_documented_rule(example: str) -> None:
    mod, m = M(), mh.mod_map(example)
    d = mh.doc(m)
    for name in ASKED:
        got = mod.nearest(m, name=name)
        assert isinstance(got, tuple) and list(got) == nearest_by_the_rule(d, name) == ref.nearest(
            d, name=name
        ), name
        assert len(got) <= 3 and len(set(got)) == len(got)
        assert mod.nearest(m, name=name) == got


def test_gr1_48_the_names_are_ranked_by_distance_then_by_the_name_as_written_and_scenarios_are_not_searched() -> (
    None
):
    mod, m = M(), mh.mod_map("lab")
    assert mod.nearest(m, name="sied") == ("side", "sim")
    assert mod.nearest(m, name="li") == (
        "lab",
        "liba",
        "libb",
    )  # nine names tie at distance 2: the first three as written
    assert mod.nearest(m, name="lib") == ("lab", "liba", "libb")  # four names tie at distance 1
    assert mod.nearest(m, name="libaa") == (
        "liba",
        "libb",
        "libc",
    )  # distance 1 before distance 2, whatever the names' order
    assert mod.nearest(m, name="s_front") == (
        "front",
        "t_front",
    )  # a scenario's own name is not offered; containment keeps `front`
    assert mod.nearest(m, name="GPT_X") == (
        "gpt-x",
    )  # an alias, as written, once though two nodes hold it
    assert mod.nearest(M().from_setup(**mh.setup_args("demo")), name="pricng") == ("pricing",)


def test_gr1_50_a_walk_s_environment_is_its_map_s_and_an_item_of_another_environment_is_not_placed() -> (
    None
):
    m, w, d = walked("demo-9")
    assert w.environment == m.environment == "production" and d["environment"] == "production"
    assert d["changed"] == [] and d["connected"] is False
    assert [(n["name"], n["reason"], n["nearest"]) for n in d["not_on_map"]] == [
        ("pricing", "other_environment", [])
    ]
    none = mh.doc(
        mh.mod_walk(
            mh.mod_map("demo"),
            {
                "door": "changes",
                "items": [{"name": "pricing", "change_kind": "code_deploy", "environment": None}],
            },
        )
    )
    assert [c["node"] for c in none["changed"]] == ["service:pricing"] and none["not_on_map"] == []
    staging = M().from_setup(**{**mh.setup_args("demo"), "environment": "staging"})
    assert (
        mh.doc(
            mh.mod_walk(
                staging,
                {
                    "door": "changes",
                    "items": [
                        {"name": "pricing", "change_kind": "code_deploy", "environment": "staging"}
                    ],
                },
            )
        )["environment"]
        == "staging"
    )
    assert (
        mh.doc(mh.mod_walk(staging, items("pricing")))["changed"] == []
    )  # a production deploy never walks a staging map


# --- GR1.6, GR1.46, GR1.58: core ----------------------------------------------------------------------------------------------

CORE_CASES = {
    "demo-1": [["model:agent-model", False, "changed"]],
    "demo-2": [["model:customer-model", True, "changed"]],
    "demo-6": [["agent:cs-agents", False, "changed"]],
    "lab-store": [["prompt:sp", False, "downstream"]],
    "lab-lock": [["agent:lab", False, "uses"]],
    "platform-C": [["agent:support-flow", False, "uses"]],
    "lab-agent-and-lock": [["agent:lab", False, "changed"], ["agent:lab", False, "uses"]],
    "lab-gpt-x": [["model:llm", False, "changed"]],
    "lab-agent-prompt": [["agent:lab", False, "changed"]],
    "lab-pr-agent-path": [["agent:lab", False, "changed"]],
}


@pytest.mark.parametrize("name", sorted(CORE_CASES))
def test_gr1_06_every_scenario_is_reached_with_reason_core_and_reaching_equal_to_runs_when_a_row_of_the_documented_table_holds(
    name: str,
) -> None:
    _, _, w = walked(name)
    assert [[c["node"], c["harness"], c["how"]] for c in w["core"]] == CORE_CASES[name]
    assert w["scenarios"] and all(
        (s["outcome"], s["reason"]) == ("reached", "core") and s["reaching"] == s["runs"]
        for s in w["scenarios"]
    )


@pytest.mark.parametrize(
    "name",
    [
        "lab-mem",
        "lab-nightly",
        "lab-p2",
        "lab-llm2",
        "lab-idx",
        "lab-direct",
        "platform-G",
        "lab-mem-observed",
    ],
)
def test_gr1_06_when_the_agent_is_downstream_and_none_of_the_four_rows_holds_no_scenario_s_reason_is_core(
    name: str,
) -> None:
    m, _, w = walked(name)
    agent = next(n["id"] for n in mh.doc(m)["nodes"] if n["kind"] == "agent")
    assert agent in nodes_of(w) and w["core"] == []
    assert "core" not in [s["reason"] for s in w["scenarios"]] and "core" not in [
        p["reason"] for s in w["scenarios"] for p in s["per_change"]
    ]


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_06_a_scenario_s_reason_is_core_exactly_when_the_walk_s_core_list_is_not_empty(
    name: str,
) -> None:
    _, _, w = walked(name)
    reasons = {s["reason"] for s in w["scenarios"]}
    if w["connected"]:
        assert w["scenarios"]
        assert (reasons == {"core"}) is bool(w["core"]) and ("core" in reasons) is bool(w["core"])


def test_gr1_46_a_model_change_is_placed_on_a_model_node_by_its_request_model_s_name() -> None:
    _, _, w = walked("demo-1")
    assert [(c["node"], c["kind_status"]) for c in w["changed"]] == [
        ("model:agent-model", "declared")
    ]
    assert outcomes(w) == {
        "flight_cancellation": ("reached", "core", 24),
        "refund_request": ("reached", "core", 24),
    }
    by_name = mh.doc(mh.mod_walk(mh.mod_map("demo"), items(("agent-model", "model"))))
    assert nodes_of(by_name) == nodes_of(w)


def test_gr1_58_a_harness_node_s_core_entry_is_marked_and_core_is_sorted() -> None:
    assert [(c["node"], c["harness"]) for c in walked("demo-2")[2]["core"]] == [
        ("model:customer-model", True)
    ]
    assert [(c["node"], c["harness"]) for c in walked("demo-3")[2]["core"]] == [
        ("model:agent-model", False),
        ("model:customer-model", True),
    ]
    assert [(c["node"], c["harness"], c["how"]) for c in walked("lab-both-models")[2]["core"]] == [
        ("model:llm", False, "changed"),
        ("model:sim", True, "changed"),
    ]


def test_gr1_58_via_is_set_on_exactly_the_nodes_that_directly_use_a_downstream_shared_node_and_holds_every_one() -> (
    None
):
    _, _, a = walked("lab-liba")
    assert {d["node"]: d["via"] for d in a["downstream"] if d["via"]} == {
        "service:front": ["shared:liba", "shared:libb"],
        "service:back": ["shared:liba"],
        "shared:libb": ["shared:liba"],
    }
    _, _, c = walked("platform-C")
    assert sorted(d["node"] for d in c["downstream"] if d["via"]) == [
        "agent:support-flow",
        "service:ledger-worker",
        "service:rates",
        "service:tools-svc",
    ]
    both = mh.doc(mh.mod_walk(mh.mod_map("platform"), items("common", "platform-lock")))
    via = {d["node"]: d["via"] for d in both["downstream"] if d["via"]}
    assert (
        via["service:tools-svc"]
        == via["service:rates"]
        == ["shared:common", "shared:platform-lock"]
    )
    assert via["agent:support-flow"] == via["service:ledger-worker"] == ["shared:platform-lock"]
    _, _, e = walked("lab-libc")
    assert [d["via"] for d in e["downstream"]] == [
        []
    ]  # the released user is pending, not downstream, and has no via
    assert all(d["via"] == [] for d in walked("lab-deep")[2]["downstream"])


# --- GR1.7: cycles -------------------------------------------------------------------------------------------------------------


def test_gr1_07_a_cycle_is_walked_once_and_reported_once_as_its_sorted_strongly_connected_component() -> (
    None
):
    assert walked("lab-pong")[2]["cycles"] == [["service:ping", "service:pong"]]
    assert walked("lab-mem")[2]["cycles"] == [["agent:lab", "memory:mem"]]
    assert walked("lab-nightly")[2]["cycles"] == [["agent:lab", "memory:mem"]]
    assert walked("lab-deep")[2]["cycles"] == [] and walked("platform-A")[2]["cycles"] == []
    both = mh.doc(mh.mod_walk(mh.mod_map("lab"), items("pong", ("mem", "memory"), "ping")))
    assert both["cycles"] == [["agent:lab", "memory:mem"], ["service:ping", "service:pong"]]
    assert len(nodes_of(both)) == len(set(nodes_of(both)))


def ring(n: int) -> Any:
    """`n` services in a ring, each calling the next, with one tool on the first: a cycle of length `n`."""
    depends: dict[str, Any] = {
        "sys": {"kind": "agent", "repo": "mono", "version_from": "git", "cited": ["mono:a.py:1"]}
    }
    for i in range(n):
        depends[f"s{i}"] = {
            "kind": "service",
            "version_from": "git",
            "calls": [f"s{(i + 1) % n}"],
            "cited": [f"mono:s{i}.py:1"],
        }
    depends["s0"]["tools"] = ["ring_tool"]
    return M().from_setup(**mh.args_of({"system": {"name": "sys"}, "depends": depends}))


@pytest.mark.parametrize("n", [2, 3, 5, 12])
def test_gr1_07_a_cycle_of_any_length_ends_the_walk_and_is_reported_once(n: int) -> None:
    m = ring(n)
    for start in ("s0", f"s{n - 1}"):
        w = mh.doc(mh.mod_walk(m, items(start)))
        assert nodes_of(w) == sorted([*(f"service:s{i}" for i in range(n)), "tool:ring_tool"])
        assert w["cycles"] == [sorted(f"service:s{i}" for i in range(n))]
        assert len(w["path"]) == n + 1
    every = mh.doc(mh.mod_walk(m, items(*(f"s{i}" for i in range(n)))))
    assert every["cycles"] == [sorted(f"service:s{i}" for i in range(n))]


# --- GR1.27, GR1.28, GR1.77: the path door -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", mh.names("pr", ".json"))
def test_gr1_28_every_pull_request_gives_the_items_and_the_unmatched_paths_written_by_hand(
    name: str,
) -> None:
    mod, case, m = M(), mh.read(f"pr/{name}"), mh.mod_map("platform")
    changed, unmatched = mod.changed_from_paths(
        m, touches=[mh.touch_obj(t) for t in mh.touches_of(case)], services=[]
    )
    assert sorted([c.name, c.change_kind] for c in changed) == case["expect"]["items"]
    assert (
        list(unmatched) == case["expect"]["unmatched"]
        and isinstance(changed, tuple)
        and isinstance(unmatched, tuple)
    )
    w = mh.doc(
        mod.walk(
            m,
            door="paths",
            changed=changed,
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=unmatched,
            declaration_changed=False,
        )
    )
    assert (
        w["input"]["unmatched_paths"] == case["expect"]["unmatched"]
        and w["input"]["unmatched_count"] == len(unmatched)
        and w["input"]["door"] == "paths"
    )
    if "connected" in case["expect"]:
        assert w["connected"] is case["expect"]["connected"]


def test_gr1_28_a_declared_path_covers_itself_and_what_is_under_it_and_nothing_that_only_shares_its_first_letters() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")

    def gives(
        *paths: str, repo: str = "platform", renamed_from: Any = ()
    ) -> tuple[list[list[str]], list[str]]:
        changed, unmatched = mod.changed_from_paths(
            m,
            services=[],
            touches=[
                mh.touch_obj(
                    {
                        "repo": repo,
                        "paths": list(paths),
                        "renamed_from": list(renamed_from),
                        "whole": False,
                    }
                )
            ],
        )
        return sorted([c.name, c.change_kind] for c in changed), list(unmatched)

    common = [["common", "code_deploy"]]
    assert (
        gives("libs/common/money.py") == (common, [])
        and gives("libs/common") == (common, [])
        and gives("libs/common/a/b/c.py") == (common, [])
    )
    assert gives("libs/commonly.py") == ([], ["platform:libs/commonly.py"])
    assert gives("libs/common.py") == ([], ["platform:libs/common.py"]) and gives("libs") == (
        [],
        ["platform:libs"],
    )
    assert gives("uv.lock.bak") == ([], ["platform:uv.lock.bak"]) and gives("docs/uv.lock") == (
        [],
        ["platform:docs/uv.lock"],
    )
    assert gives("libs/common/money.py", repo="orders-service") == (
        [["orders", "code_deploy"]],
        [],
    )  # that repo's node has no paths: every path is its code
    assert gives("new.py", renamed_from=["libs/common/old.py"]) == (
        common,
        ["platform:new.py"],
    )  # looked up at both its paths
    assert gives("libs/common/new.py", renamed_from=["old.py"]) == (common, ["platform:old.py"])
    assert gives("b.md", "a.md") == ([], ["platform:a.md", "platform:b.md"])


def test_gr1_28_a_service_name_the_pull_request_states_is_taken_as_that_node_s_primary_change_kind() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    changed, unmatched = mod.changed_from_paths(m, touches=[], services=["rates", "session-store"])
    assert (
        sorted([c.name, c.change_kind] for c in changed)
        == [["rates", "code_deploy"], ["session-store", "memory"]]
        and unmatched == ()
    )
    w = mh.doc(
        mod.walk(
            m,
            door="paths",
            changed=changed,
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=unmatched,
            declaration_changed=False,
        )
    )
    assert [c["node"] for c in w["changed"]] == ["memory:session-store", "service:rates"]


def as_changes(w: dict[str, Any]) -> dict[str, Any]:
    """The `changes` door's case with one change per item the path door gave, of the same name and change kind."""
    return {
        "door": "changes",
        "items": [
            {"name": i["name"], "change_kind": i["change_kind"], "environment": "production"}
            for i in w["input"]["items"]
        ],
        "min_runs": w["min_runs"],
        "core_changed_at": w["core_changed_at"],
    }


def shape(w: dict[str, Any]) -> dict[str, Any]:
    return {
        "changed": [
            (c["node"], c["change_kind"], c["status"], c["async_only"]) for c in w["changed"]
        ],
        "downstream": w["downstream"],
        "path": w["path"],
        "core": w["core"],
        "pending": w["pending"],
        "dead_ends": w["dead_ends"],
        "scenarios": w["scenarios"],
    }


@pytest.mark.parametrize(
    "name", ["demo-5", "demo-6", "platform-B", "platform-C", "platform-I", "lab-pr-agent-path"]
)
def test_gr1_27_a_pull_request_with_no_unmatched_path_walks_as_the_changes_its_door_gave(
    name: str,
) -> None:
    m, _, p = walked(name)
    assert p["input"]["unmatched_paths"] == [] and p["input"]["door"] == "paths"
    by_changes = mh.doc(mh.mod_walk(m, as_changes(p)))
    assert shape(by_changes) == shape(
        p
    )  # (a): the same changed nodes, downstream set, path, statuses and scenario outcomes


def test_gr1_27_the_shared_fan_out_is_the_same_whichever_door_the_change_came_in_by() -> None:
    m, _, b = walked("platform-B")
    one = mh.doc(mh.mod_walk(m, items("common")))
    assert nodes_of(one) == nodes_of(b) and {"service:tools-svc", "service:rates"} <= set(
        nodes_of(b)
    )
    with_users = mh.doc(mh.mod_walk(m, items("common", "tools-svc", "rates")))
    touched = lambda w: sorted({c["node"] for c in w["changed"]} | set(nodes_of(w)))  # noqa: E731
    assert touched(with_users) == touched(one)  # (b): the set of nodes changed or downstream
    assert outcomes(with_users) == outcomes(
        one
    )  # and every scenario's outcome for the walk as a whole
    m_c, _, c = walked("platform-C")
    agent_too = mh.doc(mh.mod_walk(m_c, items("platform-lock", "support-flow", "ledger-worker")))
    assert touched(agent_too) == touched(c) and outcomes(agent_too) == outcomes(c)


def test_gr1_77_a_whole_repo_gives_every_node_of_it_at_every_version_read_from_it_and_no_unmatched_path() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    case = mh.read("pr/whole.json")
    changed, unmatched = mod.changed_from_paths(
        m,
        touches=[
            mh.touch_obj(
                {
                    "repo": "platform",
                    "paths": ["Makefile", "never/seen.txt"],
                    "renamed_from": ["x"],
                    "whole": True,
                }
            )
        ],
        services=[],
    )
    assert (
        sorted([c.name, c.change_kind] for c in changed) == case["expect"]["items"]
        and unmatched == ()
    )
    other, unmatched = mod.changed_from_paths(
        m,
        touches=[
            mh.touch_obj({"repo": "auth-lib", "paths": [], "renamed_from": [], "whole": True})
        ],
        services=[],
    )
    assert [[c.name, c.change_kind] for c in other] == [
        ["auth-lib", "code_deploy"]
    ] and unmatched == ()


def test_gr1_77_a_path_a_version_s_files_hold_gives_an_item_of_that_version_s_change_kind() -> None:
    _, _, i = walked("platform-I")
    assert [[x["name"], x["change_kind"]] for x in i["input"]["items"]] == [
        ["rates", "code_deploy"],
        ["rates", "config"],
    ]
    assert [(c["node"], c["change_kind"], c["status"]) for c in i["changed"]] == [
        ("service:rates", "code_deploy", "connected"),
        ("service:rates", "config", "connected"),
    ]
    mod, m = M(), mh.mod_map("platform")
    changed, unmatched = mod.changed_from_paths(
        m,
        touches=[
            mh.touch_obj(
                {
                    "repo": "platform",
                    "paths": ["config/session-store.toml"],
                    "renamed_from": [],
                    "whole": False,
                }
            )
        ],
        services=[],
    )
    assert [[c.name, c.change_kind] for c in changed] == [
        ["session-store", "memory"]
    ] and unmatched == ()  # a primary version's files give the primary kind


@pytest.mark.parametrize("flag", [True, False])
def test_gr1_77_walk_writes_declaration_changed_as_it_was_given(flag: bool) -> None:
    _, w, d = walked("platform-B", declaration_changed=flag)
    assert d["input"]["declaration_changed"] is flag and w.input.declaration_changed is flag
    _, _, other = walked("platform-B", declaration_changed=not flag)
    assert shape(other) == shape(d) and other["id"] != d["id"]


# --- GR1.29, GR1.30: shared code and async ------------------------------------------------------------------------------------------


def test_gr1_29_a_change_to_a_shared_node_reaches_every_user_through_uses_edges_that_are_not_released_transitively() -> (
    None
):
    _, _, a = walked("lab-liba")
    assert {"shared:libb", "service:front", "service:back", "tool:t_front"} <= set(
        nodes_of(a)
    )  # libb uses liba; front uses libb
    _, _, b = walked("platform-B")
    assert {"service:tools-svc", "service:rates", "tool:refund_quote", "tool:order_status"} <= set(
        nodes_of(b)
    )


def test_gr1_29_a_user_through_a_released_edge_only_is_pending_with_what_it_waits_on_and_not_downstream() -> (
    None
):
    _, _, e = walked("platform-E")
    assert e["pending"] == [{"node": "service:orders", "waits_on": ["shared:auth-lib"]}]
    assert nodes_of(e) == ["shared:auth-lib"] and e["path"] == [] and e["connected"] is False
    _, _, c = walked("lab-libc")
    assert c["pending"] == [
        {"node": "service:front", "waits_on": ["shared:libc"]}
    ] and "service:front" not in nodes_of(c)
    assert "tool:t_front" not in nodes_of(c)


def test_gr1_29_a_node_both_pending_and_reached_another_way_is_downstream_only() -> None:
    _, _, w = walked("lab-libc-and-back")
    assert w["pending"] == [] and "service:front" in nodes_of(w)
    assert {d["node"]: d["reached_from"] for d in w["downstream"]}["service:front"] == [
        "service:back"
    ]
    assert not [
        p for p in w["path"] if p["dependency"] == "shared:libc"
    ]  # the released edge is not on the path


@pytest.mark.parametrize(
    "name,through",
    [
        (
            "platform-A",
            [
                "channel:refund-events",
                "service:ledger-worker",
                "service:orders",
                "tool:order_status",
            ],
        ),
        (
            "lab-deep",
            ["channel:q", "service:worker", "service:worker2"],
        ),  # side has a sync route as well as the queue's
        (
            "lab-back",
            ["channel:q", "service:side", "service:worker", "service:worker2", "tool:t_side"],
        ),
        (
            "lab-liba",
            ["channel:q", "service:side", "service:worker", "service:worker2", "tool:t_side"],
        ),  # shared_code and sync edges are no async edge
        ("lab-side", []),
        ("demo-1", []),
    ],
)
def test_gr1_30_a_node_is_through_async_exactly_when_every_route_to_it_crosses_an_async_edge_and_a_changed_node_never_is(
    name: str, through: list[str]
) -> None:
    _, _, w = walked(name)
    assert [d["node"] for d in w["downstream"] if d["through_async"]] == through
    changed = {c["node"] for c in w["changed"]}
    assert not any(d["through_async"] for d in w["downstream"] if d["node"] in changed)


def test_gr1_30_a_changed_node_reached_from_another_only_through_an_async_edge_is_still_not_through_async() -> (
    None
):
    w = mh.doc(mh.mod_walk(mh.mod_map("lab"), items("front", "worker2")))
    by = {d["node"]: d for d in w["downstream"]}
    assert by["service:worker2"]["through_async"] is False and by["service:worker2"][
        "reached_from"
    ] == ["service:front", "service:worker2"]
    assert by["service:side"]["through_async"] is True and by["channel:q"]["through_async"] is True


# --- GR1.31, GR1.47, GR1.71, GR1.76: placing --------------------------------------------------------------------------------------------


def test_gr1_31_a_change_that_matches_a_node_is_always_walked_and_its_kind_status_says_how_its_kind_stands() -> (
    None
):
    m = mh.mod_map("demo")
    declared = mh.doc(mh.mod_walk(m, items(("pricing", "code_deploy"))))
    for kind, status in (
        ("code_deploy", "declared"),
        ("flag", "undeclared"),
        ("config", "undeclared"),
        ("prompt", "unexpected"),
        ("model", "unexpected"),
        ("memory", "unexpected"),
        ("index", "unexpected"),
        ("tool_schema", "unexpected"),
        (None, "none"),
    ):
        w = mh.doc(mh.mod_walk(m, items(("pricing", kind))))
        assert [
            (c["node"], c["change_kind"], c["kind_status"], c["status"]) for c in w["changed"]
        ] == [("service:pricing", kind, status, "connected")], kind
        assert (
            w["not_on_map"] == []
            and w["downstream"] == declared["downstream"]
            and w["path"] == declared["path"]
        )
        assert outcomes(w) == outcomes(declared)


EXPECTED = {
    "agent": ["code_deploy", "prompt", "tool_schema", "config"],
    "service": ["code_deploy", "config", "flag"],
    "job": ["code_deploy", "config"],
    "channel": ["config"],
    "shared": ["code_deploy", "config"],
    "memory": ["memory"],
    "index": ["index"],
    "model": ["model"],
    "prompt": ["prompt"],
    "tool": ["tool_schema"],
}
A_NODE = {
    "agent": "lab",
    "service": "side",
    "job": "nightly",
    "channel": "q",
    "shared": "liba",
    "memory": "mem",
    "index": "idx",
    "model": "llm2",
    "prompt": "p2",
    "tool": "t_side",
}


@pytest.mark.parametrize("kind", sorted(EXPECTED))
def test_gr1_31_a_kind_the_node_kind_does_not_list_is_unexpected_and_one_it_lists_with_no_source_is_undeclared(
    kind: str,
) -> None:
    m = mh.mod_map("lab")
    has = {v.change_kind for n in m.nodes if n.id == f"{kind}:{A_NODE[kind]}" for v in n.versions}
    for change_kind in sorted(pu.KINDS):
        (c,) = mh.doc(mh.mod_walk(m, items((A_NODE[kind], change_kind))))["changed"]
        want = (
            "declared"
            if change_kind in has
            else "undeclared"
            if change_kind in EXPECTED[kind]
            else "unexpected"
        )
        assert (c["node"], c["kind_status"]) == (f"{kind}:{A_NODE[kind]}", want), change_kind


def test_gr1_47_changed_from_node_gives_one_item_for_each_change_kind_the_node_has_a_source_for_each_with_no_key() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    got = mod.changed_from_node(m, name="rates", change_kind=None)
    assert isinstance(got, tuple) and sorted((c.name, c.change_kind, c.keys) for c in got) == [
        ("rates", "code_deploy", ()),
        ("rates", "config", ()),
    ]
    asked = mh.doc(
        mod.walk(
            m,
            door="node",
            changed=got,
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
    )
    assert asked["input"]["door"] == "node" and [c["keys"] for c in asked["changed"]] == [[], []]
    for kind in ("code_deploy", "config"):
        assert nodes_of(mh.doc(mh.mod_walk(m, items(("rates", kind))))) == nodes_of(asked)
        (one,) = mod.changed_from_node(m, name="rates", change_kind=kind)
        assert (one.name, one.change_kind, one.keys) == ("rates", kind, ())
    assert nodes_of(walked("demo-11")[2]) == nodes_of(
        mh.doc(mh.mod_walk(mh.mod_map("demo"), items("pricing")))
    )


def test_gr1_71_changed_from_node_for_a_node_with_no_version_source_gives_one_item_with_no_change_kind() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    for name, node in (
        ("refund-events", "channel:refund-events"),
        ("refund_quote", "tool:refund_quote"),
    ):
        (only,) = mod.changed_from_node(m, name=name, change_kind=None)
        assert (only.name, only.change_kind) == (name, None)
        w = mh.doc(
            mod.walk(
                m,
                door="node",
                changed=[only],
                min_runs=30,
                core_changed_at=None,
                change_set=None,
                unmatched_paths=(),
                declaration_changed=False,
            )
        )
        assert [(c["node"], c["change_kind"], c["kind_status"]) for c in w["changed"]] == [
            (node, None, "none")
        ]
    seen = mod.merge(
        m,
        edges=[mh.edge_obj(mh.seen_edge("service:tools-svc", "service:tax-api", "calls"))],
        nodes=[mh.node_obj(mh.seen_node("service", "tax-api"))],
    )
    (only,) = mod.changed_from_node(
        seen, name="tax-api", change_kind=None
    )  # a service seen only in traces
    assert (only.name, only.change_kind) == ("tax-api", None)


def test_gr1_71_changed_from_node_for_a_name_that_matches_no_node_gives_one_item_the_walk_lists_as_not_on_the_map() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    (only,) = mod.changed_from_node(m, name="ratez", change_kind=None)
    assert only.name == "ratez"
    w = mh.doc(
        mod.walk(
            m,
            door="node",
            changed=[only],
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
    )
    assert w["changed"] == [] and [
        (n["name"], n["reason"], n["nearest"]) for n in w["not_on_map"]
    ] == [("ratez", "no_match", ["rates"])]


def test_gr1_76_a_changed_item_is_placed_on_every_node_other_than_a_scenario_that_holds_its_name() -> (
    None
):
    _, _, models = walked("lab-gpt-x")
    assert [(c["node"], c["keys"]) for c in models["changed"]] == [
        ("model:llm", ["00000000000000aa"]),
        ("model:llm2", ["00000000000000aa"]),
    ]
    _, _, both = walked("lab-direct")
    assert [(c["node"], c["kind_status"]) for c in both["changed"]] == [
        ("service:direct", "declared"),
        ("tool:direct", "unexpected"),
    ]
    named = mh.doc(
        mh.mod_walk(mh.mod_map("lab"), items("s_side", "side"))
    )  # a scenario's name places nothing
    assert [c["node"] for c in named["changed"]] == ["service:side"] and [
        n["name"] for n in named["not_on_map"]
    ] == ["s_side"]


# --- GR1.32, GR1.51 to GR1.56: connected, and the blind spots ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "demo-4",
        "demo-9",
        "demo-10",
        "platform-E",
        "platform-K",
        "lab-libc",
        "lab-island",
        "lab-worker",
    ],
)
def test_gr1_32_a_walk_with_no_connected_or_dead_end_changed_node_and_no_unmatched_path_in_a_mapped_repo_is_not_connected(
    name: str,
) -> None:
    _, w, d = walked(name)
    assert (
        d["connected"] is False
        and w.connected is False
        and d["scenarios"] == []
        and w.scenarios == ()
    )
    assert not [c for c in d["changed"] if c["status"] in ("connected", "dead_end")]


@pytest.mark.parametrize("name", sorted(WALKS))
def test_gr1_32_a_walk_is_connected_exactly_when_the_rule_says(name: str) -> None:
    m, _, w = walked(name)
    repos = {n["repo"] for n in mh.doc(m)["nodes"] if n["repo"]}
    by_path = any(p.split(":", 1)[0] in repos for p in w["input"]["unmatched_paths"])
    assert w["connected"] is (
        any(c["status"] in ("connected", "dead_end") for c in w["changed"]) or by_path
    )
    assert bool(w["scenarios"]) is w["connected"]


@pytest.mark.parametrize(
    "name", ["lab-mem", "lab-nightly", "lab-p2", "lab-llm2", "lab-idx", "lab-direct", "platform-G"]
)
def test_gr1_51_a_change_that_reaches_the_agent_only_through_a_node_the_layer_cannot_observe_gives_unknown_never_not_seen(
    name: str,
) -> None:
    _, _, w = walked(name)
    assert "not_seen" not in [s["outcome"] for s in w["scenarios"]]
    enough = [s for s in w["scenarios"] if s["runs"] >= 30 and s["outcome"] != "reached"]
    assert enough and all(
        (s["outcome"], s["reason"]) == ("unknown", "not_observed") for s in enough
    )


def test_gr1_51_where_the_layer_can_hold_the_entry_node_its_absence_is_read_as_evidence() -> None:
    m, _, w = walked("lab-mem-observed")
    assert m.observes == ("memory", "tool") and outcomes(w)["s_front"] == ("not_seen", None, 0)
    assert outcomes(walked("lab-mem")[2])["s_front"] == ("unknown", "not_observed", 0)


@pytest.mark.parametrize("name", sorted(n for n in WALKS if n.startswith("lab-")))
def test_gr1_52_a_scenario_whose_runs_reached_an_undeclared_tool_is_never_not_seen_for_any_change(
    name: str,
) -> None:
    _, _, w = walked(name)
    if w["connected"]:
        (ghost,) = [s for s in w["scenarios"] if s["scenario"] == "s_ghost"]
        assert ghost["outcome"] in ("reached", "unknown") and all(
            p["outcome"] in ("reached", "unknown") for p in ghost["per_change"]
        )


def test_gr1_52_once_the_tool_is_declared_the_same_scenario_can_read_not_seen() -> None:
    assert outcomes(walked("lab-side")[2])["s_ghost"] == ("unknown", "undeclared_tool", 0)
    declared = mh.mod_map(
        "lab", edit=lambda d: d["ping"].__setitem__("tools", ["t_ping", "ghost_tool"])
    )
    assert outcomes(mh.doc(mh.mod_walk(declared, items("side"))))["s_ghost"] == (
        "not_seen",
        None,
        0,
    )
    _, _, walk_l = walked("platform-L")
    assert outcomes(walk_l)["refund"] == ("unknown", "undeclared_tool", 0)


@pytest.mark.parametrize(
    "name", ["platform-J", "lab-rule-7-before-8", "lab-rule-8-before-9", "lab-rule-6-before-8"]
)
def test_gr1_53_when_an_edge_of_the_path_is_stale_no_scenario_is_not_seen(name: str) -> None:
    m, _, w = walked(name)
    stale = {(e.dependent, e.dependency, e.relation) for e in m.edges if e.stale}
    assert stale & {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]}
    assert "not_seen" not in [s["outcome"] for s in w["scenarios"]] and "not_seen" not in [
        p["outcome"] for s in w["scenarios"] for p in s["per_change"]
    ]


def test_gr1_53_a_stale_edge_off_the_path_leaves_not_seen_standing() -> None:
    _, case = WALKS["lab-side"]
    m = M().mark_stale(
        mh.mod_map("lab"),
        touched={"mono": [("services/ping.py", mh.at("2026-11-12T10:30:00Z"))]},
        changed_at={},
    )
    assert [e.dependent for e in m.edges if e.stale]
    assert outcomes(mh.doc(mh.mod_walk(m, case)))["s_front"] == ("not_seen", None, 0)


def test_gr1_54_dead_ends_lists_exactly_the_nodes_reached_through_an_async_path_edge_that_nothing_depends_on() -> (
    None
):
    for name, dead in (
        ("lab-deep", ["service:worker"]),
        ("lab-q", ["service:worker"]),
        ("platform-L", ["service:ledger-worker"]),
        ("platform-A", []),
        ("platform-K", []),
        ("lab-worker", []),
        ("lab-worker2", []),
        ("lab-nightly", []),
    ):
        m, _, w = walked(name)
        assert w["dead_ends"] == dead, name
        d = mh.doc(m)
        depended_on = {e["dependency"] for e in d["edges"]}
        by_async = {
            p["dependent"]
            for p in w["path"]
            if next(
                e["class"]
                for e in d["edges"]
                if (e["dependent"], e["dependency"], e["relation"])
                == (p["dependent"], p["dependency"], p["relation"])
            )
            == "async"
        }
        assert w["dead_ends"] == sorted(by_async - depended_on)


def test_gr1_54_a_changed_node_whose_set_holds_a_dead_end_and_no_tool_core_node_or_agent_is_dead_end_and_the_walk_is_connected() -> (
    None
):
    _, _, walk_l = walked("platform-L")
    assert [(c["node"], c["status"]) for c in walk_l["changed"]] == [
        ("service:tools-svc", "dead_end")
    ] and walk_l["connected"] is True
    assert outcomes(walk_l) == {
        "refund": ("unknown", "undeclared_tool", 0),
        "order_lookup": ("unknown", "dead_end", 0),
        "greeting": ("unknown", "dead_end", 0),
    }
    assert [[p["node"] for p in s["per_change"]] for s in walk_l["scenarios"]] == [
        ["service:tools-svc"]
    ] * 3
    for name in ("lab-deep", "lab-q", "lab-back", "lab-rule-9-before-10"):
        assert "not_seen" not in [s["outcome"] for s in walked(name)[2]["scenarios"]], name
    _, _, k = walked("platform-K")
    assert [(c["node"], c["status"]) for c in k["changed"]] == [
        ("service:ledger-worker", "no_path")
    ]  # not reached through an async edge: not a dead end


@pytest.mark.parametrize(
    "name",
    [
        "platform-H",
        "lab-only-an-uncovered-path",
        "lab-pr-side-and-an-uncovered-path",
        "lab-rule-9-before-10",
    ],
)
def test_gr1_55_an_unmatched_path_in_a_repo_that_holds_a_node_makes_the_walk_connected_and_no_scenario_not_seen(
    name: str,
) -> None:
    m, _, w = walked(name)
    assert (
        w["connected"] is True
        and w["input"]["unmatched_count"] == len(w["input"]["unmatched_paths"]) >= 1
    )
    assert len(w["scenarios"]) == sum(n["kind"] == "scenario" for n in mh.doc(m)["nodes"])
    assert "not_seen" not in [s["outcome"] for s in w["scenarios"]]


def test_gr1_55_an_unmatched_path_in_a_repo_that_holds_no_node_changes_nothing_but_the_list_and_the_count() -> (
    None
):
    _, _, w = walked("lab-pr-in-an-unmapped-repo")
    _, _, alone = walked("lab-side")
    assert (
        w["input"]["unmatched_paths"] == ["website:index.html"]
        and w["input"]["unmatched_count"] == 1
    )
    assert shape(w) == shape(alone)
    mod, m = M(), mh.mod_map("lab")
    only = mh.doc(
        mod.walk(
            m,
            door="paths",
            changed=[],
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=["website:index.html"],
            declaration_changed=False,
        )
    )
    assert only["connected"] is False and only["scenarios"] == []


STATUS = {
    "lab-deep": ("connected", False),
    "lab-side": ("connected", False),
    "lab-nightly": ("connected", True),
    "lab-worker2": ("connected", True),
    "lab-q": ("connected", True),
    "platform-D": ("connected", True),
    "platform-A": ("connected", False),
    "platform-L": ("dead_end", False),
    "platform-E": ("pending_only", False),
    "lab-libc": ("pending_only", False),
    "platform-K": ("no_path", False),
    "lab-island": ("no_path", False),
    "lab-worker": ("no_path", False),
    "lab-sim": ("connected", False),
    "lab-tool-schema": ("connected", False),
    "lab-mem": ("connected", False),
}


@pytest.mark.parametrize("name", sorted(STATUS))
def test_gr1_56_each_changed_node_carries_one_status_by_the_documented_table_and_async_only_exactly_when_it_says(
    name: str,
) -> None:
    _, _, w = walked(name)
    assert {(c["status"], c["async_only"]) for c in w["changed"]} == {STATUS[name]}


def test_gr1_56_the_status_is_the_same_for_every_change_kind_of_one_node_and_is_each_node_s_own() -> (
    None
):
    _, _, i = walked("platform-I")
    assert [(c["change_kind"], c["status"]) for c in i["changed"]] == [
        ("code_deploy", "connected"),
        ("config", "connected"),
    ]
    _, _, w = walked(
        "lab-libc-and-back"
    )  # the union is connected; libc's own set is still only pending
    assert [(c["node"], c["status"]) for c in w["changed"]] == [
        ("service:back", "connected"),
        ("shared:libc", "pending_only"),
    ]
    mixed = mh.doc(
        mh.mod_walk(mh.mod_map("lab"), items("island", "side", "worker", ("q", "config"), "libc"))
    )
    assert [(c["node"], c["status"], c["async_only"]) for c in mixed["changed"]] == [
        ("channel:q", "connected", True),
        ("service:island", "no_path", False),
        ("service:side", "connected", False),
        ("service:worker", "no_path", False),
        ("shared:libc", "pending_only", False),
    ]
    assert [[p["node"] for p in s["per_change"]] for s in mixed["scenarios"]] == [
        ["channel:q", "service:side"]
    ] * 9  # exactly the connected and dead-end ones


def test_gr1_56_a_tool_a_core_node_and_the_agent_are_never_async_only() -> None:
    for name in ("lab-sim", "lab-tool-schema", "lab-agent-prompt", "lab-gpt-x", "demo-12"):
        assert not any(c["async_only"] for c in walked(name)[2]["changed"]), name


# --- GR1.37, GR1.40, GR1.65: several changes in one walk --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "demo-3",
        "lab-side-and-pong",
        "lab-direct",
        "lab-folding",
        "lab-libc-and-back",
        "lab-both-models",
        "lab-agent-and-lock",
        "lab-gpt-x",
        "lab-side-and-nope",
    ],
)
def test_gr1_37_the_walk_of_several_changed_items_is_the_union_of_their_single_walks(
    name: str,
) -> None:
    example, case = WALKS[name]
    m = mh.case_mod_map(example, case)
    w = mh.doc(mh.mod_walk(m, case))
    singles = {
        c["node"]: mh.doc(
            mh.mod_walk(
                m,
                {
                    **case,
                    "items": [
                        {
                            "name": c["node"].split(":", 1)[1],
                            "change_kind": c["change_kind"],
                            "environment": "production",
                        }
                    ],
                },
            )
        )
        for c in w["changed"]
        if c["node"] not in ("model:llm2", "tool:direct")
    }  # a name two nodes hold cannot be walked alone by its name
    assert set(nodes_of(w)) >= {n for s in singles.values() for n in nodes_of(s)}
    for node, single in singles.items():
        if len(single["changed"]) != 1:
            continue
        (alone,) = single["changed"]
        (here,) = [
            c for c in w["changed"] if (c["node"], c["change_kind"]) == (node, alone["change_kind"])
        ]
        assert (here["status"], here["async_only"], here["kind_status"]) == (
            alone["status"],
            alone["async_only"],
            alone["kind_status"],
        )
        for d in w["downstream"]:
            assert (node in d["reached_from"]) is (d["node"] in nodes_of(single))
        for p in w["path"]:
            assert (node in p["serves"]) is (
                [p["dependent"], p["dependency"], p["relation"]]
                in [[q["dependent"], q["dependency"], q["relation"]] for q in single["path"]]
            )
        for s in w["scenarios"]:
            mine = [p for p in s["per_change"] if p["node"] == node]
            (theirs,) = [x for x in single["scenarios"] if x["scenario"] == s["scenario"]] or [None]
            if mine:
                assert theirs is not None and (
                    mine[0]["outcome"],
                    mine[0]["reason"],
                    mine[0]["reaching"],
                ) == (theirs["outcome"], theirs["reason"], theirs["reaching"])


def test_gr1_37_each_changed_node_s_per_change_entry_is_its_own_outcome_never_the_union_s() -> None:
    _, _, two = walked("lab-side-and-pong")
    (ping,) = [s for s in two["scenarios"] if s["scenario"] == "s_ping"]
    assert [(p["node"], p["outcome"]) for p in ping["per_change"]] == [
        ("service:pong", "reached"),
        ("service:side", "not_seen"),
    ] and ping["outcome"] == "reached"


def test_gr1_40_a_walk_document_holds_every_documented_key_and_each_changed_node_s_keys_are_its_items() -> (
    None
):
    K = mh.SURFACE["keys"]
    case = {
        "door": "changes",
        "change_set": "c41f0a2e9b7d3355",
        "items": [
            {
                "name": "side",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c2"],
                "events": ["e2"],
            },
            {
                "name": "side",
                "change_kind": "code_deploy",
                "environment": None,
                "keys": ["00000000000000c1"],
                "events": ["e1"],
            },
            {
                "name": "side",
                "change_kind": "config",
                "environment": "production",
                "keys": ["00000000000000c3"],
            },
            {
                "name": "gpt-x",
                "change_kind": "model",
                "environment": "production",
                "keys": ["00000000000000c4"],
            },
            {
                "name": "nope",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c5"],
            },
            {
                "name": "libc",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c6"],
            },
        ],
    }
    w = mh.doc(mh.mod_walk(mh.mod_map("lab"), case))
    assert list(w) == K["walk"] and list(w["input"]) == K["input"]
    for part, key in (
        ("changed", "changed"),
        ("downstream", "downstream"),
        ("path", "path"),
        ("core", "core"),
        ("pending", "pending"),
        ("scenarios", "scenario"),
        ("not_on_map", "not_on_map"),
    ):
        assert w[part] and all(list(entry) == K[key] for entry in w[part]), part
    assert all(list(i) == K["item"] for i in w["input"]["items"]) and all(
        list(p) == K["per_change"] for s in w["scenarios"] for p in s["per_change"]
    )
    assert list(w["counts"]) == mh.SURFACE["fields"]["Counts"]
    assert {(c["node"], c["change_kind"]): c["keys"] for c in w["changed"]} == {
        ("service:side", "code_deploy"): ["00000000000000c1", "00000000000000c2"],
        ("service:side", "config"): ["00000000000000c3"],
        ("model:llm", "model"): ["00000000000000c4"],
        ("model:llm2", "model"): ["00000000000000c4"],
        ("shared:libc", "code_deploy"): ["00000000000000c6"],
    }
    assert [(n["name"], n["keys"]) for n in w["not_on_map"]] == [("nope", ["00000000000000c5"])]
    assert (
        w["input"]["change_set"] == "c41f0a2e9b7d3355"
        and w["min_runs"] == 30
        and w["core_changed_at"] is None
        and len(w["input"]["items"]) == 6
    )


def test_gr1_65_a_changed_node_is_folded_into_the_changed_shared_nodes_it_uses_where_an_item_on_each_shares_an_event_id() -> (
    None
):
    _, _, w = walked("lab-folding")
    assert {c["node"]: c["folded_into"] for c in w["changed"]} == {
        "service:back": [],
        "service:front": ["shared:liba", "shared:libb"],
        "service:side": [],
        "shared:liba": [],
        "shared:libb": ["shared:liba"],
    }
    assert all(c["folded_into"] == [] for c in walked("lab-folding-no-shared-event")[2]["changed"])
    assert all(
        c["folded_into"] == [] for c in walked("lab-folding-through-a-released-edge")[2]["changed"]
    )


def test_gr1_65_one_movement_reported_on_a_shared_node_and_its_users_folds_the_users_into_it() -> (
    None
):
    def moved(name: str, event: str) -> dict[str, Any]:
        return {
            "name": name,
            "change_kind": "code_deploy",
            "environment": "production",
            "events": [event],
        }

    m = mh.mod_map("platform")
    w = mh.doc(
        mh.mod_walk(
            m,
            {
                "door": "changes",
                "items": [
                    moved("common", "mv-1"),
                    moved("tools-svc", "mv-1"),
                    moved("rates", "mv-1"),
                    moved("orders", "mv-1"),
                ],
            },
        )
    )
    assert {c["node"]: c["folded_into"] for c in w["changed"]} == {
        "service:orders": [],
        "service:rates": ["shared:common"],
        "service:tools-svc": ["shared:common"],
        "shared:common": [],
    }
    own = mh.doc(
        mh.mod_walk(
            m,
            {
                "door": "changes",
                "items": [
                    moved("common", "mv-1"),
                    moved("tools-svc", "mv-2"),
                    moved("rates", "mv-1"),
                ],
            },
        )
    )
    assert {c["node"]: c["folded_into"] for c in own["changed"]} == {
        "service:rates": ["shared:common"],
        "service:tools-svc": [],
        "shared:common": [],
    }


def test_gr1_65_folding_is_by_the_items_placed_with_that_change_kind() -> None:
    # A node changed twice, its code with the shared node's movement and its config on its own: only the first is folded.
    # Folding is per (node, change kind): a change with a different event id stays its own, so no change loses its own arm.
    m = mh.mod_map("platform")
    w = mh.doc(
        mh.mod_walk(
            m,
            {
                "door": "changes",
                "items": [
                    {
                        "name": "common",
                        "change_kind": "code_deploy",
                        "environment": "production",
                        "events": ["mv-1"],
                    },
                    {
                        "name": "rates",
                        "change_kind": "code_deploy",
                        "environment": "production",
                        "events": ["mv-1"],
                    },
                    {
                        "name": "rates",
                        "change_kind": "config",
                        "environment": "production",
                        "events": ["cfg-7"],
                    },
                ],
            },
        )
    )
    assert [(c["node"], c["change_kind"], c["folded_into"]) for c in w["changed"]] == [
        ("service:rates", "code_deploy", ["shared:common"]),
        ("service:rates", "config", []),
        ("shared:common", "code_deploy", []),
    ]


# --- changed_from_changes -------------------------------------------------------------------------------------------------------------------------------


def test_changed_from_changes_gives_one_record_per_change_with_its_service_kind_environment_key_and_sighting_ids() -> (
    None
):
    mod = M()
    one = sh.ch("v0", "v1", 5, source="git", id="mv-b")
    joined = pu.join(
        [
            sh.ch("v1", "v2", 9, source="git", id="mv-z"),
            sh.ch("v1", "v2", 9, source="hub", id="dep-a"),
        ]
    ).changes[0]
    staging = sh.ch("s0", "s1", 7, node=("search", "config"), environment="staging", id="mv-s")
    got = mod.changed_from_changes([one, joined, staging])
    assert isinstance(got, tuple) and len(got) == 3
    by = {(c.name, c.change_kind, c.keys): c for c in got}
    assert (
        by[("pricing", "code_deploy", (one.key,))].events == ("mv-b",)
        and by[("pricing", "code_deploy", (one.key,))].environment == "production"
    )
    assert by[("pricing", "code_deploy", (joined.key,))].events == ("dep-a", "mv-z")
    assert by[("search", "config", (staging.key,))].environment == "staging"
    assert mod.changed_from_changes([]) == ()


def test_changed_from_changes_takes_a_candidate_as_its_last_step_s_key_and_every_step_s_sighting_ids() -> (
    None
):
    mod, sets = M(), sh.S()
    first, second = sh.ch("v0", "v1", 5, id="mv-2"), sh.ch("v1", "v2", 9, id="mv-1")
    candidate = sets.Candidate(
        service="pricing",
        kind="code_deploy",
        before="v0",
        after="v2",
        steps=(
            sets.Step(change=first, at=sh.at(5), precision="exact", late=False),
            sets.Step(change=second, at=sh.at(9), precision="exact", late=False),
        ),
    )
    (got,) = mod.changed_from_changes([candidate])
    assert (got.name, got.change_kind, got.environment, got.keys, got.events) == (
        "pricing",
        "code_deploy",
        "production",
        (second.key,),
        ("mv-1", "mv-2"),
    )
    built = sh.build([first, second])
    assert [c.keys for c in mod.changed_from_changes(built.candidates)] == [
        (built.candidates[0].key,)
    ]
    assert mh.items_of(mod.changed_from_changes([candidate, first])) == ref.sort_items(
        ref.changed_from_changes([candidate, first])
    )


def test_a_walk_from_cs1_changes_carries_their_keys_to_the_changed_nodes() -> None:
    mod, m = M(), mh.mod_map("demo")
    planted, decoy = (
        sh.ch("p0", "p1", 5, id="mv-1"),
        sh.ch("b0", "b1", 6, node=("booking", "code_deploy"), id="mv-2"),
    )
    w = mh.doc(
        mod.walk(
            m,
            door="changes",
            changed=mod.changed_from_changes([planted, decoy]),
            min_runs=30,
            core_changed_at=None,
            change_set="c41f0a2e9b7d3355",
            unmatched_paths=(),
            declaration_changed=False,
        )
    )
    assert {c["node"]: c["keys"] for c in w["changed"]} == {
        "service:pricing": [planted.key],
        "service:booking": [decoy.key],
    }
    assert w["input"]["change_set"] == "c41f0a2e9b7d3355"


# --- GR1.62: the walk's arguments ----------------------------------------------------------------------------------------------------------------------------


class Untouched:
    """An iterable that fails the test if anything reads it."""

    def __iter__(self) -> Any:
        raise AssertionError("an argument was read before every argument was checked")


def call(**over: Any) -> Any:
    args = {
        "door": "changes",
        "changed": [],
        "min_runs": 30,
        "core_changed_at": None,
        "change_set": None,
        "unmatched_paths": (),
        "declaration_changed": False,
    }
    return M().walk(mh.mod_map("demo"), **{**args, **over})


@pytest.mark.parametrize("min_runs", [0, -1, -30])
def test_gr1_62_min_runs_below_one_is_a_value_error_raised_before_anything_is_read(
    min_runs: int,
) -> None:
    with pytest.raises(ValueError):
        call(min_runs=min_runs, changed=Untouched())
    assert call(min_runs=1).min_runs == 1


@pytest.mark.parametrize("door", ["change", "path", "nodes", "Changes", ""])
def test_gr1_62_a_door_that_is_not_one_of_the_doors_is_a_value_error_raised_before_anything_is_read(
    door: str,
) -> None:
    with pytest.raises(ValueError):
        call(door=door, changed=Untouched())
    for known in M().DOORS:
        assert call(door=known).input.door == known


@pytest.mark.parametrize(
    "over",
    [
        {"min_runs": 30.0},
        {"min_runs": "30"},
        {"min_runs": None},
        {"door": 3},
        {"door": None},
        {"core_changed_at": "2026-11-12T09:00:00Z"},
        {"core_changed_at": 0},
        {"declaration_changed": "no"},
        {"change_set": 7},
    ],
    ids=[
        "float",
        "text",
        "none",
        "door-int",
        "door-none",
        "time-text",
        "time-int",
        "flag-text",
        "set-int",
    ],
)
def test_gr1_62_a_wrong_type_is_a_type_error_raised_before_anything_is_read(
    over: dict[str, Any],
) -> None:
    with pytest.raises(TypeError):
        call(**over, changed=Untouched())


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 11, 12, 9, 0),
        datetime(2026, 11, 12, 9, 0, tzinfo=timezone(timedelta(hours=-5))),
    ],
    ids=["naive", "offset"],
)
def test_gr1_62_a_time_that_is_not_timezone_aware_utc_is_a_value_error(moment: datetime) -> None:
    with pytest.raises(ValueError):
        call(core_changed_at=moment, changed=Untouched())


def test_gr1_62_an_origin_that_is_not_trace_or_partner_is_a_value_error_raised_before_anything_is_read() -> (
    None
):
    mod, m = M(), mh.mod_map("demo")
    for origin in ("declared", "seen", "Trace", ""):
        with pytest.raises(ValueError):
            mod.edges_from_spans(m, spans=Untouched(), origin=origin, source="trace")
    with pytest.raises(TypeError):
        mod.edges_from_spans(m, spans=Untouched(), origin=None, source="trace")
    with pytest.raises(ValueError):
        mod.layer(m, runs=Untouched(), observes=("tool", "nothing"))


def test_gr1_62_a_walk_takes_its_map_first_and_everything_else_by_keyword() -> None:
    mod, m = M(), mh.mod_map("demo")
    with pytest.raises(TypeError):
        mod.walk(m, "changes", [], 30, None, None, (), False)
    with pytest.raises(TypeError):
        mod.walk(
            m,
            door="changes",
            changed=[],
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )  # min_runs has no default
    with pytest.raises(TypeError):
        mod.walk(
            {"nodes": []},
            door="changes",
            changed=[],
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
