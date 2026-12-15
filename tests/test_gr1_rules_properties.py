"""Edge cases of the system map, over generated worlds, each against an oracle written here.

No generated model or prompt change walks to `no_path`; a model or a prompt whose reverse closure,
by brute force, holds no tool, no agent and no other core node is core, and its change reaches
every scenario. Also checked: every generated node's unit, every further version's `deploys`, and
the origins a batch of spans gives the nodes its edges name.
"""

from __future__ import annotations

from typing import Any

from hypothesis import given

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
