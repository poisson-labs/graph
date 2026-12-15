"""Properties over generated worlds: GR1.2, GR1.3, GR1.7, GR1.23, GR1.27, GR1.33, GR1.34,
GR1.36 to GR1.39, GR1.42, GR1.51 to GR1.55 and GR1.57, with the slow reference of
`tests/map_reference.py` as the oracle for the whole walk, and oracles written here, independent of
the reference, for the reverse closure, the path as a set comprehension, the strongly connected
components, the per-run count, and the order of the outcome table.

A world is `tests/map_strategies.py`'s: a declaration over every node kind with cycles, evidence
from traces and partners, a batch of spans, up to 300 runs, staleness, and up to six changed items.
`test_the_generated_worlds_hold_every_case` shows that every outcome, reason and status occurs.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M


def needs_the_module() -> Any:
    """Fail before a single world is built when the module is not there."""
    return M()


# --- the generated worlds hold every case ----------------------------------------------------------------------


def test_the_generated_worlds_hold_every_case() -> None:
    seen: Counter[str] = Counter()

    @gen.examples(400)
    @given(gen.worlds())
    def collect(world: dict[str, Any]) -> None:
        m = gen.ref_built(world)
        w = gen.ref_walk(m, world)
        seen.update(f"status:{c['status']}" for c in w["changed"])
        seen.update(f"kind:{c['kind_status']}" for c in w["changed"])
        seen.update(f"outcome:{s['outcome']}/{s['reason']}" for s in w["scenarios"])
        seen.update(f"not_on_map:{n['reason']}" for n in w["not_on_map"])
        seen.update(f"core:{c['how']}" for c in w["core"])
        for flag, there in (
            ("cycles", w["cycles"]),
            ("pending", w["pending"]),
            ("dead_ends", w["dead_ends"]),
            ("folded", any(c["folded_into"] for c in w["changed"])),
            ("async_only", any(c["async_only"] for c in w["changed"])),
            ("via", any(d["via"] for d in w["downstream"])),
            ("through_async", any(d["through_async"] for d in w["downstream"])),
            ("through_stale", any(d["through_stale"] for d in w["downstream"])),
            ("stale_edges", any(e["stale"] for e in m["edges"])),
            ("released", any(e["released"] for e in m["edges"])),
            ("unpinned", m["counts"]["release_unpinned"]),
            ("hashed", m["counts"]["hashed_names"]),
            ("unlisted", m["counts"]["unlisted_rows"]),
            ("partner", any(o["origin"] == "partner" for e in m["edges"] for o in e["origins"])),
            ("two_origins", any(len(e["origins"]) > 1 for e in m["edges"])),
            ("twenty_nodes", len(m["nodes"]) > 20),
            (
                "seen_by_both",
                any(
                    {"trace", "partner"} <= {o["origin"] for o in e["origins"]} for e in m["edges"]
                ),
            ),
        ):
            seen[flag] += bool(there)
        seen.update(f"count:{k}" for k in ref.SPAN_COUNTS if m["counts"][k])
        items, unmatched = ref.changed_from_paths(m, touches=world["touches"], services=[])
        by_paths = ref.walk(
            m, changed=items, unmatched_paths=unmatched, **gen.walk_args(world, "paths")
        )
        seen["outcome:unknown/unmatched_path"] += any(
            s["reason"] == "unmatched_path" for s in by_paths["scenarios"]
        )

    collect()
    wanted = [f"status:{s}" for s in ref.STATUSES] + [
        f"kind:{k}" for k in ("declared", "undeclared", "unexpected", "none")
    ]
    wanted += [
        f"outcome:{o}"
        for o in (
            "reached/None",
            "reached/core",
            "not_seen/None",
            "unknown/no_runs",
            "unknown/too_few_runs",
            "unknown/stale",
            "unknown/not_observed",
            "unknown/undeclared_tool",
            "unknown/stale_map",
            "unknown/dead_end",
            "unknown/unmatched_path",
        )
    ]
    wanted += [
        "not_on_map:no_match",
        "not_on_map:other_environment",
        "core:changed",
        "core:downstream",
        "core:uses",
        "cycles",
        "pending",
        "dead_ends",
        "folded",
        "async_only",
        "via",
        "through_async",
        "through_stale",
        "stale_edges",
        "released",
        "unpinned",
        "hashed",
        "unlisted",
        "partner",
        "two_origins",
        "twenty_nodes",
        "seen_by_both",
    ]
    wanted += [f"count:{k}" for k in ref.SPAN_COUNTS]
    assert [name for name in wanted if not seen[name]] == []


# --- the whole walk against the reference -------------------------------------------------------------------------


@gen.examples(300)
@given(gen.worlds())
def test_the_walk_gives_what_the_reference_gives_on_generated_worlds(world: dict[str, Any]) -> None:
    needs_the_module()
    m = gen.mod_built(world)
    w = gen.mod_walk(m, world)
    mh.same(mh.doc(w), mh.ref_walk_of(m, w))


@gen.examples(40)
@given(gen.worlds(max_tables=40))
def test_the_walk_gives_what_the_reference_gives_on_maps_of_up_to_forty_tables(
    world: dict[str, Any],
) -> None:
    needs_the_module()
    m = gen.mod_built(world)
    w = gen.mod_walk(m, world)
    mh.same(mh.doc(w), mh.ref_walk_of(m, w))


@gen.examples(100)
@given(gen.worlds())
def test_gr1_02_the_same_arguments_give_equal_walks_and_byte_identical_json_on_generated_worlds(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    first, second = (
        gen.mod_walk(gen.mod_built(world), world),
        gen.mod_walk(gen.mod_built(world), world),
    )
    assert (
        first == second
        and mod.to_json(first) == mod.to_json(second)
        and first.id == mh.own_id(mod.to_json(first))
    )


# --- oracles written here ------------------------------------------------------------------------------------------


def by_the_table(
    m: dict[str, Any],
    starts: set[str],
    row: dict[str, Any] | None,
    reaching: int,
    *,
    min_runs: int,
    core_changed_at: Any,
    unmatched: bool,
) -> tuple[str, str | None, int]:
    """The outcome table in its order, for the set that `starts` reach, from the map's document alone."""
    nodes = {n["id"]: n for n in m["nodes"]}
    agent = next(n["id"] for n in m["nodes"] if n["kind"] == "agent")
    down = mh.closure(m, starts)
    edges = {(e["dependent"], e["dependency"], e["relation"]): e for e in m["edges"]}
    path = [key for key in mh.followed(m) if key[1] in down]
    runs = row["runs"] if row else 0
    core = (
        any(nodes[s]["kind"] == "agent" or nodes[s]["core"] for s in starts)
        or any(nodes[n]["core"] for n in down - starts)
        or any(a == agent and r == "uses" for a, _, r in path)
    )
    if core:
        return "reached", "core", runs
    if reaching:
        return "reached", None, reaching
    if not runs:
        return "unknown", "no_runs", 0
    if runs < min_runs:
        return "unknown", "too_few_runs", 0
    if core_changed_at is not None and mh.at(row["since"]) < core_changed_at:
        return "unknown", "stale", 0
    entry = {n for n in down if nodes[n]["kind"] == "tool"} | {
        b for a, b, r in path if a == agent and r != "uses"
    }
    if any(nodes[n]["kind"] not in m["observes"] for n in entry):
        return "unknown", "not_observed", 0
    served = {a for a, _, r in edges if r == "served_by"}
    if any(
        n.startswith("tool:") and n not in served
        for reach in row["reaches"]
        for n in reach["nodes"]
    ):
        return "unknown", "undeclared_tool", 0
    if any(edges[key]["stale"] for key in path):
        return "unknown", "stale_map", 0
    depended_on = {b for _, b, _ in edges}
    if any(edges[key]["class"] == "async" and key[0] not in depended_on for key in path):
        return "unknown", "dead_end", 0
    if unmatched:
        return "unknown", "unmatched_path", 0
    return "not_seen", None, 0


def check_outcomes(
    m: Any, w: dict[str, Any], reaches: list[Any], *, min_runs: int, core_changed_at: Any
) -> None:
    d = mh.doc(m)
    repos = {n["repo"] for n in d["nodes"] if n["repo"]}
    unmatched = any(p.split(":", 1)[0] in repos for p in w["input"]["unmatched_paths"])
    rows = {r["scenario"]: r for r in d["scenarios"]}
    starts = {c["node"] for c in w["changed"]}

    def count(scenario: str, among: set[str]) -> int:
        return sum(
            1 for x in reaches if x.scenario == scenario and x.nodes & among
        )  # run by run: never a sum over nodes

    for s in w["scenarios"]:
        row = rows.get(s["scenario"])
        want = by_the_table(
            d,
            starts,
            row,
            count(s["scenario"], mh.closure(d, starts)),
            min_runs=min_runs,
            core_changed_at=core_changed_at,
            unmatched=unmatched,
        )
        assert (s["outcome"], s["reason"], s["reaching"]) == want, (s["scenario"], want)
        assert s["reaching"] <= s["runs"] == (row["runs"] if row else 0)
        for p in s["per_change"]:
            own = by_the_table(
                d,
                {p["node"]},
                row,
                count(s["scenario"], mh.closure(d, [p["node"]])),
                min_runs=min_runs,
                core_changed_at=core_changed_at,
                unmatched=False,
            )
            assert (p["outcome"], p["reason"], p["reaching"]) == own, (
                s["scenario"],
                p["node"],
                own,
            )


@gen.examples(300)
@given(gen.worlds())
def test_gr1_03_07_57_the_downstream_set_the_path_and_the_cycles_are_what_brute_force_gives(
    world: dict[str, Any],
) -> None:
    needs_the_module()
    m = gen.mod_built(world)
    d, w = mh.doc(m), mh.doc(gen.mod_walk(m, world))
    starts = {c["node"] for c in w["changed"]}
    down = mh.closure(d, starts)
    assert {x["node"] for x in w["downstream"]} == down  # GR1.3
    assert {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]} == {
        key for key in mh.followed(d) if key[1] in down
    }  # GR1.57
    own = {c: mh.closure(d, [c]) for c in starts}
    assert all(
        p["serves"] == sorted(c for c in starts if p["dependency"] in own[c]) for p in w["path"]
    )
    assert all(
        x["reached_from"] == sorted(c for c in starts if x["node"] in own[c])
        for x in w["downstream"]
    )
    assert w["cycles"] == mh.components(d, down)  # GR1.7


@gen.examples(300)
@given(gen.worlds())
def test_gr1_33_34_every_outcome_follows_the_table_in_its_order_and_reaching_is_a_count_of_runs(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    before = gen.mod_built(world, "spans")
    reaches = [mod.run_reach(before, **r) for r in world["runs"]]
    m = gen.mod_built(world)
    check_outcomes(
        m,
        mh.doc(gen.mod_walk(m, world)),
        reaches,
        min_runs=world["min_runs"],
        core_changed_at=world["core_changed_at"],
    )
    changed, unmatched = mod.changed_from_paths(
        m, touches=[mh.touch_obj(t) for t in world["touches"]], services=[]
    )
    by_paths = mod.walk(
        m, changed=changed, unmatched_paths=unmatched, **gen.walk_args(world, "paths")
    )  # the door that can leave a path unmatched
    check_outcomes(
        m,
        mh.doc(by_paths),
        reaches,
        min_runs=world["min_runs"],
        core_changed_at=world["core_changed_at"],
    )


@gen.examples(200)
@given(gen.worlds())
def test_gr1_51_to_55_not_seen_is_never_given_where_the_map_is_known_to_be_blind(
    world: dict[str, Any],
) -> None:
    needs_the_module()
    m = gen.mod_built(world)
    d, w = mh.doc(m), mh.doc(gen.mod_walk(m, world))
    nodes = {n["id"]: n for n in d["nodes"]}
    edges = {(e["dependent"], e["dependency"], e["relation"]): e for e in d["edges"]}
    agent = next(i for i, n in nodes.items() if n["kind"] == "agent")
    served = {a for a, _, r in edges if r == "served_by"}
    rows = {r["scenario"]: r for r in d["scenarios"]}
    depended_on = {b for _, b, _ in edges}

    def blind(starts: set[str], scenario: str) -> list[str]:
        down = mh.closure(d, starts)
        path = [key for key in mh.followed(d) if key[1] in down]
        entry = {n for n in down if nodes[n]["kind"] == "tool"} | {
            b for a, b, r in path if a == agent and r != "uses"
        }
        return [
            name
            for name, holds in (
                (
                    "an entry node the layer cannot observe",
                    any(nodes[n]["kind"] not in d["observes"] for n in entry),
                ),  # GR1.51
                (
                    "a tool the runs called that nothing serves",
                    any(
                        n.startswith("tool:") and n not in served
                        for x in rows[scenario]["reaches"]
                        for n in x["nodes"]
                    ),
                ),  # GR1.52
                ("a stale edge on the path", any(edges[key]["stale"] for key in path)),  # GR1.53
                (
                    "a dead end",
                    any(
                        edges[key]["class"] == "async" and key[0] not in depended_on for key in path
                    ),
                ),
            )
            if holds
        ]  # GR1.54

    for s in w["scenarios"]:
        if s["outcome"] == "not_seen":
            assert (
                blind({c["node"] for c in w["changed"]}, s["scenario"]) == []
                and s["runs"] >= world["min_runs"]
                and not s["stale"]
            )
        for p in s["per_change"]:
            if p["outcome"] == "not_seen":
                assert blind({p["node"]}, s["scenario"]) == []


# --- GR1.36, GR1.37, GR1.38 ------------------------------------------------------------------------------------------


@gen.examples(150)
@given(gen.worlds(), st.data())
def test_gr1_36_adding_an_edge_never_removes_a_downstream_node_and_never_turns_reached_into_another_outcome(
    world: dict[str, Any], data: Any
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    d = mh.doc(m)
    kinds = {n["id"]: n["kind"] for n in d["nodes"]}
    have = {(e["dependent"], e["dependency"], e["relation"]) for e in d["edges"]}
    possible = sorted(
        (a, b, r)
        for a in kinds
        for b in kinds
        for r in ref.RELATIONS
        if a != b and ref.allowed(r, kinds[a], kinds[b]) and (a, b, r) not in have
    )
    if not possible:
        return
    a, b, relation = data.draw(st.sampled_from(possible))
    more = mod.mark_stale(
        mod.merge(
            m,
            edges=[mh.edge_obj(mh.seen_edge(a, b, relation, origin="partner", source="hub"))],
            nodes=[],
        ),
        touched=world["touched"],
        changed_at=world["changed_at"],
    )
    before, after = mh.doc(gen.mod_walk(m, world)), mh.doc(gen.mod_walk(more, world))
    assert {x["node"] for x in before["downstream"]} <= {x["node"] for x in after["downstream"]}
    assert {(p["dependent"], p["dependency"], p["relation"]) for p in before["path"]} <= {
        (p["dependent"], p["dependency"], p["relation"]) for p in after["path"]
    }
    then = {s["scenario"]: s for s in after["scenarios"]}
    for s in before["scenarios"]:
        if s["outcome"] == "reached":
            assert (
                then[s["scenario"]]["outcome"] == "reached"
                and then[s["scenario"]]["reaching"] >= s["reaching"]
            )
    assert after["connected"] or not before["connected"]


@gen.examples(150)
@given(gen.worlds())
def test_gr1_36_a_run_that_reached_more_nodes_never_turns_reached_into_another_outcome(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world, "spans")
    every_tool = gen.raw_tools(world["args"])
    extra = [
        {"scenario": s, "at": gen.minutes(181), "tools": every_tool}
        for s in world["args"]["scenarios"]
    ]

    def walked(runs: list[dict[str, Any]]) -> dict[str, Any]:
        layered = mod.layer(
            m, runs=[mod.run_reach(m, **r) for r in runs], observes=tuple(world["observes"])
        )
        return mh.doc(
            gen.mod_walk(
                mod.mark_stale(layered, touched=world["touched"], changed_at=world["changed_at"]),
                world,
            )
        )

    before, after = walked(world["runs"]), walked(world["runs"] + extra)
    assert before["downstream"] == after["downstream"] and before["path"] == after["path"]
    then = {s["scenario"]: s for s in after["scenarios"]}
    for s in before["scenarios"]:
        if s["outcome"] == "reached":
            assert (
                then[s["scenario"]]["outcome"] == "reached"
                and then[s["scenario"]]["reaching"] >= s["reaching"]
            )


@gen.examples(150)
@given(gen.worlds())
def test_gr1_37_the_walk_of_several_changed_items_is_the_union_of_their_single_walks(
    world: dict[str, Any],
) -> None:
    needs_the_module()
    m = gen.mod_built(world)
    w = mh.doc(gen.mod_walk(m, world))
    singles = [mh.doc(gen.mod_walk(m, world, [i])) for i in world["items"]]
    assert {x["node"] for x in w["downstream"]} == {
        x["node"] for s in singles for x in s["downstream"]
    }
    union_path = {
        (p["dependent"], p["dependency"], p["relation"]) for s in singles for p in s["path"]
    }
    assert {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]} == union_path
    for x in w["downstream"]:
        assert x["reached_from"] == sorted(
            {
                c
                for s in singles
                for y in s["downstream"]
                if y["node"] == x["node"]
                for c in y["reached_from"]
            }
        )
    for p in w["path"]:
        assert p["serves"] == sorted(
            {
                c
                for s in singles
                for q in s["path"]
                if (q["dependent"], q["dependency"], q["relation"])
                == (p["dependent"], p["dependency"], p["relation"])
                for c in q["serves"]
            }
        )
    alone = {(c["node"], c["change_kind"]): c for s in singles for c in s["changed"]}
    assert sorted(alone, key=lambda k: (k[0], k[1] is not None, k[1] or "")) == [
        (c["node"], c["change_kind"]) for c in w["changed"]
    ]
    for c in w["changed"]:
        single = alone[(c["node"], c["change_kind"])]
        assert (c["status"], c["async_only"], c["kind_status"]) == (
            single["status"],
            single["async_only"],
            single["kind_status"],
        )
    assert sorted(
        (n["name"], str(n["change_kind"]), n["reason"]) for n in w["not_on_map"]
    ) == sorted(
        {(n["name"], str(n["change_kind"]), n["reason"]) for s in singles for n in s["not_on_map"]}
    )
    for single in singles:
        if len({c["node"] for c in single["changed"]}) != 1:
            continue  # a name two nodes hold has no single walk of one node
        node = single["changed"][0]["node"]
        theirs = {
            s["scenario"]: (s["outcome"], s["reason"], s["reaching"]) for s in single["scenarios"]
        }
        for s in w["scenarios"]:
            mine = [
                (p["outcome"], p["reason"], p["reaching"])
                for p in s["per_change"]
                if p["node"] == node
            ]
            assert mine == ([theirs[s["scenario"]]] if theirs else [])


@gen.examples(150)
@given(gen.worlds(), st.randoms(use_true_random=False))
def test_gr1_38_no_order_of_items_tables_evidence_spans_or_runs_changes_a_walk_s_bytes(
    world: dict[str, Any], rng: Any
) -> None:
    mod = needs_the_module()
    text = mod.to_json(gen.mod_walk(gen.mod_built(world), world))

    def mixed(values: list[Any]) -> list[Any]:
        out = list(values)
        rng.shuffle(out)
        return out

    depends = world["args"]["depends"]
    other = {
        **world,
        "items": mixed(world["items"]),
        "runs": mixed(world["runs"]),
        "spans": mixed(world["spans"]),
        "batches": [
            {"edges": mixed(b["edges"]), "nodes": mixed(b["nodes"])} for b in world["batches"]
        ],
        "args": {
            **world["args"],
            "depends": {
                name: {
                    key: (mixed(v) if isinstance(v, list) else v)
                    for key, v in mixed(list(depends[name].items()))
                }
                for name in mixed(list(depends))
            },
            "scenarios": mixed(world["args"]["scenarios"]),
            "granted": mixed(world["args"]["granted"]),
        },
    }
    assert mod.to_json(gen.mod_walk(gen.mod_built(other), other)) == text


# --- GR1.27: the two doors ----------------------------------------------------------------------------------------------


@gen.examples(200)
@given(gen.worlds())
def test_gr1_27_28_the_path_door_gives_what_the_reference_gives_and_agrees_with_the_changes_door(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    d = mh.doc(m)
    changed, unmatched = mod.changed_from_paths(
        m, touches=[mh.touch_obj(t) for t in world["touches"]], services=[]
    )
    want, want_unmatched = ref.changed_from_paths(d, touches=world["touches"], services=[])
    assert sorted((c.name, c.change_kind or "") for c in changed) == sorted(
        (i["name"], i["change_kind"] or "") for i in want
    )
    assert list(unmatched) == want_unmatched == sorted(set(unmatched))
    p = mod.walk(m, changed=changed, unmatched_paths=unmatched, **gen.walk_args(world, "paths"))
    mh.same(mh.doc(p), mh.ref_walk_of(m, p))
    pd = mh.doc(p)
    assert pd["input"]["unmatched_paths"] == want_unmatched and pd["input"][
        "unmatched_count"
    ] == len(want_unmatched)
    if not unmatched:
        same_changes = [ref.item(c.name, c.change_kind, environment=gen.ENV) for c in changed]
        c = mh.doc(gen.mod_walk(m, world, same_changes))
        for key in (
            "downstream",
            "path",
            "core",
            "pending",
            "dead_ends",
            "scenarios",
            "cycles",
            "connected",
        ):
            assert c[key] == pd[key], key
        assert [
            (x["node"], x["change_kind"], x["status"], x["async_only"]) for x in c["changed"]
        ] == [(x["node"], x["change_kind"], x["status"], x["async_only"]) for x in pd["changed"]]
        shared = {x["node"] for x in pd["changed"] if x["node"].startswith("shared:")}
        users = sorted(
            {
                e["dependent"]
                for e in d["edges"]
                if e["relation"] == "uses" and not e["released"] and e["dependency"] in shared
            }
            - shared
        )
        taken = {(i["name"], i["change_kind"]) for i in same_changes}
        added = [
            ref.item(u.split(":", 1)[1], "code_deploy", environment=gen.ENV)
            for u in users
            if not ref.is_hash(u.split(":", 1)[1])
        ]
        added = [i for i in added if (i["name"], i["change_kind"]) not in taken]
        if added:  # (b): a change on a node that uses a changed shared node
            both = mh.doc(gen.mod_walk(m, world, same_changes + added))
            touched = lambda x: (
                {y["node"] for y in x["changed"]} | {y["node"] for y in x["downstream"]}
            )  # noqa: E731
            assert touched(both) == touched(c)
            assert [
                (s["scenario"], s["outcome"], s["reason"], s["reaching"]) for s in both["scenarios"]
            ] == [(s["scenario"], s["outcome"], s["reason"], s["reaching"]) for s in c["scenarios"]]


@gen.examples(150)
@given(gen.worlds())
def test_gr1_47_71_the_node_door_gives_what_the_reference_gives(world: dict[str, Any]) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    d = mh.doc(m)
    for name in sorted({i["name"] for i in world["items"]}):
        got = mod.changed_from_node(m, name=name, change_kind=None)
        want = ref.changed_from_node(d, name=name, change_kind=None)
        assert sorted((c.name, c.change_kind or "") for c in got) == sorted(
            (i["name"], i["change_kind"] or "") for i in want
        ) and all(c.keys == () for c in got)
        asked = mod.walk(m, changed=got, unmatched_paths=(), **gen.walk_args(world, "node"))
        mh.same(mh.doc(asked), mh.ref_walk_of(m, asked))
        assert tuple(mod.nearest(m, name=name)) == tuple(ref.nearest(d, name=name))


# --- GR1.23: partners -----------------------------------------------------------------------------------------------------


@gen.examples(120)
@given(gen.worlds())
def test_gr1_23_with_every_partner_origin_removed_the_map_and_every_walk_over_it_is_the_one_with_no_partner(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    base = gen.mod_built(world, "setup")

    def merged(m: Any, batches: list[dict[str, Any]]) -> Any:
        for b in batches:
            m = mod.merge(
                m,
                edges=[mh.edge_obj(e) for e in b["edges"]],
                nodes=[mh.node_obj(n) for n in b["nodes"]],
            )
        return m

    def is_partner(b: dict[str, Any]) -> bool:
        return any(o["origin"] == "partner" for e in b["edges"] for o in e["origins"]) or any(
            "partner" in n["origins"] for n in b["nodes"]
        )

    ours = [b for b in world["batches"] if not is_partner(b)]
    theirs = [b for b in world["batches"] if is_partner(b)]
    without = merged(base, ours)
    with_partner = merged(without, theirs)  # the partner's evidence arrives after our own
    stripped = mod.from_json(ref.text_of(mh.without_partner(mh.doc(with_partner))))
    mh.same(mh.doc(stripped), mh.doc(without))
    a, b = mh.doc(gen.mod_walk(stripped, world)), mh.doc(gen.mod_walk(without, world))
    assert {**a, "id": "", "map": ""} == {**b, "id": "", "map": ""}


# --- GR1.39, GR1.42: the export --------------------------------------------------------------------------------------------


@gen.examples(150)
@given(gen.worlds())
def test_gr1_39_a_generated_map_and_walk_read_back_as_they_were_written_and_carry_the_id_of_their_text(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    w = gen.mod_walk(m, world)
    for x in (m, w):
        text = mod.to_json(x)
        back = mod.from_json(text)
        assert (
            back == x and mod.to_json(back) == text and x.id == mh.own_id(text) and text.isascii()
        )
    assert mod.check_pair(m, walk=w) is None


@gen.examples(150)
@given(gen.worlds())
def test_gr1_42_59_the_public_forms_are_what_the_reference_gives_are_idempotent_and_show_no_undeclared_name(
    world: dict[str, Any],
) -> None:
    mod = needs_the_module()
    m = gen.mod_built(world)
    w = gen.mod_walk(m, world)
    pm, pw = mod.public_map(m), mod.public_walk(w, m=m)
    d, x = mh.doc(m), mh.doc(w)
    mh.same(mh.doc(pm), ref.public_map(d))
    mh.same(mh.doc(pw), {**ref.public_walk(x, m=d), "map": pm.id})
    assert (
        mod.public_map(pm) == pm
        and mod.public_walk(pw, m=pm) == pw
        and mod.from_json(mod.to_json(pm)) == pm
        and mod.from_json(mod.to_json(pw)) == pw
    )
    assert (
        pm.id == mh.own_id(mod.to_json(pm))
        and pm.full_id == m.id
        and pw.full_id == w.id
        and pw.map == pm.id
    )
    declared = {d["system"], d["environment"]} | {
        name for n in d["nodes"] if "declared" in n["origins"] for name in (n["name"], *n["names"])
    }
    declared |= {o["source"] for e in d["edges"] for o in e["origins"]}
    undeclared = (
        {name for n in d["nodes"] for name in (n["name"], *n["names"])}
        | {i["name"] for i in x["input"]["items"]}
        | {r["scenario"] for r in d["scenarios"]}
    )
    for name in undeclared - declared:
        if not ref.is_hash(name) and len(name) > 3:
            for text in (mod.to_json(pm), mod.to_json(pw)):
                assert f'"{name}"' not in text and f':{name}"' not in text, name
    receipt = mod.receipt(w, m=m)
    assert receipt == ref.text_of(ref.receipt(x, m=d))
