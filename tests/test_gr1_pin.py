"""The lists other tools take from a map: `versioned` (GR1.14), `missing` (GR1.16), `pin_nodes` (GR1.17) and
`watched_paths` (GR1.63).

`demo/pin.json` and `platform/pin.json` are the tables of the two worked examples, written out by hand:
what a measurement recorded, and what `versioned`, `missing`, `pin_nodes` and `watched_paths` give.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M

GOOD = mh.read("bad/_good.toml")


def table(example: str) -> dict[str, Any]:
    return mh.read(f"{example}/pin.json")


def measured_of(example: str, *, drop: Any = None) -> list[Any]:
    return mh.measured(*(tuple(pair) for pair in table(example)["measured"] if pair != drop))


def good(edit: Any = None) -> Any:
    decl = copy.deepcopy(GOOD)
    if edit is not None:
        edit(decl["depends"])
    return M().from_setup(**mh.args_of(decl, granted=["shop", "api"]))


def pins(m: Any, *pairs: tuple[str, str]) -> list[list[Any]]:
    return [
        [p.service, p.kind, p.how, list(p.units)]
        for p in M().pin_nodes(m, measured=mh.measured(*pairs))
    ]


# --- the tables, as written --------------------------------------------------------------------------------------


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_14_versioned_lists_every_versioned_pair_once_sorted_with_its_source_and_every_name_the_node_answers_to(
    example: str,
) -> None:
    got = M().versioned(mh.mod_map(example))
    assert isinstance(got, tuple) and [mh.plain(v) for v in got] == table(example)["versioned"]
    assert [(v.node, v.change_kind) for v in got] == sorted((v.node, v.change_kind) for v in got)


def test_gr1_14_a_tool_a_scenario_and_a_channel_with_no_version_give_no_pair_and_a_harness_model_is_listed() -> (
    None
):
    got = M().versioned(mh.mod_map("platform"))
    assert not [v for v in got if v.node.split(":")[0] in ("tool", "scenario", "channel")]
    assert "model:customer-model" in [v.node for v in M().versioned(mh.mod_map("demo"))]


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_16_missing_is_empty_when_every_versioned_pair_has_a_measured_record(
    example: str,
) -> None:
    assert M().missing(mh.mod_map(example), measured=measured_of(example)) == ()


def test_gr1_16_a_measured_record_under_a_model_s_request_name_covers_that_model_s_pair() -> None:
    mod, m = M(), mh.mod_map("demo")
    drop = table("demo")["missing_without"]
    assert mod.missing(m, measured=measured_of("demo", drop=drop["drop"])) == tuple(
        tuple(pair) for pair in drop["missing"]
    )
    by_node_name = mh.measured(
        ("cs-agents", "code_deploy"),
        ("agent-model", "model"),
        ("customer-model", "model"),
        ("booking", "code_deploy"),
        ("pricing", "code_deploy"),
    )
    assert mod.missing(m, measured=by_node_name) == ()  # the node's own name covers it too


def test_gr1_16_missing_lists_the_uncovered_pairs_by_node_id_and_change_kind_sorted_and_reads_the_change_kind() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    assert len(mod.missing(m, measured=[])) == 11 and list(mod.missing(m, measured=[])) == [
        (v["node"], v["change_kind"]) for v in table("platform")["versioned"]
    ]
    only_code = measured_of("platform", drop=["rates", "config"])
    assert mod.missing(m, measured=only_code) == (
        ("service:rates", "config"),
    )  # rates' code is measured; its config is another pair
    wrong_kind = [
        *measured_of("platform", drop=["rates", "config"]),
        *mh.measured(("rates", "flag"), ("rates-sync", "config"), ("nobody", "config")),
    ]
    assert mod.missing(m, measured=wrong_kind) == (("service:rates", "config"),)
    assert mod.missing(m, measured=measured_of("platform", drop=["session-store", "memory"])) == (
        ("memory:session-store", "memory"),
    )
    assert mod.missing(
        m,
        measured=[
            *mh.measured(("session-store", "code_deploy")),
            *measured_of("platform", drop=["session-store", "memory"]),
        ],
    ) == (("memory:session-store", "memory"),)


def test_gr1_16_when_two_model_nodes_share_a_request_name_one_measured_version_covers_both_pairs() -> (
    None
):
    mod, m = M(), mh.mod_map("lab")
    without = [
        (v.node, v.change_kind)
        for v in mod.versioned(m)
        if v.node not in ("model:llm", "model:llm2")
    ]
    rest = mh.measured(*((node.split(":", 1)[1], kind) for node, kind in without))
    assert mod.missing(m, measured=rest) == (("model:llm", "model"), ("model:llm2", "model"))
    assert mod.missing(m, measured=[*rest, *mh.measured(("gpt-x", "model"))]) == ()


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_17_pin_nodes_gives_the_documented_entries(example: str) -> None:
    got = M().pin_nodes(mh.mod_map(example), measured=measured_of(example))
    assert isinstance(got, tuple) and [mh.plain(p) for p in got] == table(example)["pin_nodes"]
    assert [(p.service, p.kind) for p in got] == sorted((p.service, p.kind) for p in got)
    assert all(isinstance(p.units, tuple) for p in got)


def test_gr1_17_an_entry_is_under_the_measured_record_s_name_or_the_node_s_own_when_none_covers_it() -> (
    None
):
    m = mh.mod_map("demo")
    measured = [["gpt-4.1-mini", "model", "snapshot", ["agent-model"]]]
    unmeasured = [["agent-model", "model", "snapshot", ["agent-model"]]]
    rest = [
        ["booking", "code_deploy", "container", ["booking"]],
        ["cs-agents", "code_deploy", "tree", ["cs-agents"]],
        ["pricing", "code_deploy", "container", ["pricing"]],
    ]
    assert pins(m, ("gpt-4.1-mini", "model")) == sorted(rest + measured)
    assert pins(m) == sorted(rest + unmeasured)
    assert pins(m, ("gpt-4.1-mini", "model"), ("agent-model", "model")) == sorted(
        rest + measured + unmeasured
    )  # one entry for each record that covers it
    assert pins(m, ("gpt-4.1-mini", "code_deploy")) == sorted(
        rest + unmeasured
    )  # a record of another kind covers nothing


def test_gr1_17_a_harness_node_gives_nothing() -> None:
    assert not [
        p
        for p in pins(mh.mod_map("demo"), ("claude-sonnet-5-5", "model"))
        if p[0] in ("customer-model", "claude-sonnet-5-5")
    ]
    assert not [
        p for p in pins(mh.mod_map("lab"), ("sim-model", "model")) if p[0] in ("sim", "sim-model")
    ]


def test_gr1_17_a_node_with_no_versioned_pair_other_than_a_tool_a_scenario_or_a_harness_node_gives_one_outside_entry_with_no_units() -> (
    None
):
    got = pins(mh.mod_map("platform"))
    assert [
        "refund-events",
        "config",
        "outside",
        [],
    ] in got  # a channel: under its own name, as config
    assert not [
        p
        for p in got
        if p[0] in ("refund_quote", "order_status", "refund", "order_lookup", "greeting")
    ]
    mod, m = M(), mh.mod_map("platform")
    seen = mod.merge(
        m,
        edges=[mh.edge_obj(mh.seen_edge("service:tools-svc", "service:tax-api", "calls"))],
        nodes=[mh.node_obj(mh.seen_node("service", "tax-api"))],
    )
    assert ["tax-api", "code_deploy", "outside", []] in pins(
        seen
    )  # a service seen only in traces: its primary change kind


def test_gr1_17_a_shared_node_s_units_are_every_user_s_through_edges_that_are_not_released_transitively() -> (
    None
):
    got = {(p[0], p[1]): p[2:] for p in pins(mh.mod_map("platform"))}
    assert got[("platform-lock", "code_deploy")] == [
        "overlay",
        ["ledger-worker", "rates", "support-flow", "tools-svc"],
    ]  # four units, not one
    assert got[("common", "code_deploy")] == ["overlay", ["rates", "tools-svc"]]
    assert got[("auth-lib", "code_deploy")] == ["outside", []]  # its only user is released
    lab = {(p[0], p[1]): p[2:] for p in pins(mh.mod_map("lab"))}
    assert lab[("liba", "code_deploy")] == [
        "overlay",
        ["back", "front"],
    ]  # front uses it directly and through libb; libb itself has no unit
    assert lab[("libb", "code_deploy")] == ["overlay", ["front"]]
    assert lab[("libc", "code_deploy")] == ["outside", []] and lab[("lock", "code_deploy")] == [
        "overlay",
        ["lab"],
    ]


def test_gr1_17_a_prompt_s_units_are_its_readers_or_the_agent_s() -> None:
    lab = {(p[0], p[1]): p[2:] for p in pins(mh.mod_map("lab"))}
    assert lab[("sp", "prompt")] == ["tree", ["lab"]] and lab[("p2", "prompt")] == ["tree", ["lab"]]
    by_service = good(
        lambda d: (d["shop"].pop("reads"), d["api"].__setitem__("reads", ["greeting"]))
    )
    assert ["greeting", "prompt", "container", ["api"]] in pins(by_service)
    both = good(lambda d: d["api"].__setitem__("reads", ["greeting"]))
    assert ["greeting", "prompt", "overlay", ["api", "shop"]] in pins(both)
    nobody = good(lambda d: d["shop"].pop("reads"))
    assert ["greeting", "prompt", "tree", ["shop"]] in pins(
        nobody
    )  # read by no node: the agent's unit


def test_gr1_17_the_how_and_units_of_each_kind_are_the_documented_ones() -> None:
    def edit(d: dict[str, Any]) -> None:
        d["api"]["versions"] = {"config": {"from": "configs"}, "flag": {"from": "flags"}}
        d["api"]["unit"] = "backend"
        d["events"]["versions"] = {"config": {"from": "broker"}}

    got = {(p[0], p[1]): p[2:] for p in pins(good(edit))}
    assert got == {
        ("api", "code_deploy"): ["container", ["backend"]],
        ("api", "config"): ["container", ["backend"]],
        ("api", "flag"): ["outside", []],
        ("docs", "index"): ["outside", []],
        ("events", "config"): ["outside", []],
        ("greeting", "prompt"): ["tree", ["shop"]],
        ("lib", "code_deploy"): ["overlay", ["backend", "shop"]],
        ("llm", "model"): ["snapshot", ["llm"]],
        ("notes", "memory"): ["outside", []],
        ("shop", "code_deploy"): ["tree", ["shop"]],
        ("worker", "code_deploy"): ["container", ["worker"]],
    }


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_63_watched_paths_gives_the_documented_entries(example: str) -> None:
    got = M().watched_paths(mh.mod_map(example))
    assert isinstance(got, tuple) and [mh.plain(w) for w in got] == table(example)["watched_paths"]
    assert [w.name for w in got] == sorted(w.name for w in got)


def test_gr1_63_a_node_s_paths_are_its_own_and_those_of_every_same_repo_shared_node_it_uses_transitively() -> (
    None
):
    lab = {
        w.name: (w.repo, list(w.paths), w.whole, w.deploys)
        for w in M().watched_paths(mh.mod_map("lab"))
    }
    assert lab == {
        "back": ("mono", ["libs/a", "services/back"], False, "branch"),
        "front": (
            "mono",
            ["libs/a", "libs/b", "services/front"],
            False,
            "branch",
        ),  # liba directly and through libb; libc is released
        "lab": ("mono", ["agent", "uv.lock"], False, "branch"),
        "liba": ("mono", ["libs/a"], False, "branch"),
        "libb": ("mono", ["libs/a", "libs/b"], False, "branch"),
        "libc": ("libc-repo", [], True, "recorded"),
        "lock": ("mono", ["uv.lock"], False, "branch"),
        "side": ("mono", ["services/side"], False, "branch"),
    }
    platform = {w.name: list(w.paths) for w in M().watched_paths(mh.mod_map("platform"))}
    assert platform["rates"] == [
        "libs/common",
        "services/rates",
        "uv.lock",
    ]  # the same-repo shared path is there


def test_gr1_63_a_node_with_no_paths_is_whole_and_stays_so_and_a_shared_node_in_another_repo_adds_no_path() -> (
    None
):
    def edit(d: dict[str, Any]) -> None:
        d["api"]["paths"] = ["services/api"]  # api and lib are both in repo `api`
        d["worker"]["uses"] = ["lib"]  # worker has no paths: whole

    got = {w.name: (w.repo, list(w.paths), w.whole) for w in M().watched_paths(good(edit))}
    assert got == {
        "api": ("api", ["libs/core", "services/api"], False),
        "lib": ("api", ["libs/core"], False),
        "shop": ("shop", [], True),
        "worker": ("api", [], True),
    }  # shop uses lib too, from another repo: nothing added, and it stays whole
    narrow = {
        w.name: list(w.paths)
        for w in M().watched_paths(good(lambda d: d["shop"].__setitem__("paths", ["agent"])))
    }
    assert narrow["shop"] == ["agent"]  # a shared node in another repo adds no path
    assert not [
        w
        for w in M().watched_paths(good())
        if w.name in ("llm", "greeting", "notes", "docs", "events")
    ]  # only agents, services, jobs and shared nodes


def test_gr1_63_every_shared_node_with_a_repo_has_an_entry_under_its_own_name_and_a_node_with_no_repo_has_none() -> (
    None
):
    names = [w.name for w in M().watched_paths(mh.mod_map("platform"))]
    assert {"common", "platform-lock", "auth-lib"} <= set(names) and len(names) == 9
    lab = [w.name for w in M().watched_paths(mh.mod_map("lab"))]
    assert (
        {"liba", "libb", "libc", "lock"} <= set(lab) and "deep" not in lab and "worker" not in lab
    )  # declared with no repo
    by = {w.name: w.deploys for w in M().watched_paths(mh.mod_map("platform"))}
    assert by["common"] == by["platform-lock"] == "branch" and by["auth-lib"] == "recorded"


@gen.examples(120)
@given(gen.declarations(max_tables=16))
def test_gr1_16_17_63_the_lists_are_what_the_reference_gives_on_generated_declarations(
    args: dict[str, Any],
) -> None:
    mod = M()
    m = mod.from_setup(**args)
    d = mh.doc(m)
    pairs = ref.versioned(d)
    assert [mh.plain(v) for v in mod.versioned(m)] == pairs
    shared = {
        name
        for p in pairs
        for name in p["names"]
        if sum(name in q["names"] and q["change_kind"] == p["change_kind"] for q in pairs) > 1
    }
    some = [
        (p["names"][i % len(p["names"])], p["change_kind"])
        for i, p in enumerate(pairs)
        if i % 3 and not set(p["names"]) & shared
    ]
    some += [("nobody", "config"), *[(p["names"][0], "flag") for p in pairs[:2]]]
    assert list(mod.missing(m, measured=mh.measured(*some))) == ref.missing(d, measured=some)
    assert list(mod.missing(m, measured=[])) == [(p["node"], p["change_kind"]) for p in pairs]
    assert [mh.plain(p) for p in mod.pin_nodes(m, measured=mh.measured(*some))] == ref.pin_nodes(
        d, measured=some
    )
    assert [mh.plain(w) for w in mod.watched_paths(m)] == ref.watched_paths(d)
