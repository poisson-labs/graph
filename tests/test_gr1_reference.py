"""The slow reference is held to every case written out by hand, and its own claims are checked.

`tests/map_reference.py` is the oracle the generated tests compare `poisson_graph.map` against.
These tests need no part of `poisson_graph.map`: they check that the reference gives
the demo's two printed documents (`demo/printed-map.json`, `demo/printed-walk.json`), every walk, table
and span batch of the two worked examples, and every further case under `tests/fixtures/map/`; and
that over generated worlds it keeps what brute-force oracles written in `tests/map_helpers.py` say.
They pass before the module exists. A test the reference fails here is a fault in the test tree,
not in the module under test.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen

PLATFORM_WALKS = {c["id"]: c for c in mh.read("platform/walks.json")}
BAD = mh.read("bad/expect.json")
EARLIER_FORM = mh.read("earlier-form/expect.json")


WALKS = {f"{example}-{case['id']}": (example, case) for example, case in mh.walk_cases()}


# --- the demo's two printed documents -----------------------------------------------------------------


def test_the_fixture_of_the_demo_s_map_is_the_printed_document_with_its_real_id() -> None:
    printed, frozen = mh.read("demo/printed-map.json"), mh.read("demo/map.json")
    assert list(frozen) == list(printed)
    assert {**frozen, "id": printed["id"]} == printed
    assert frozen["id"] == mh.own_id((mh.FIX / "demo/map.json").read_text()) != printed["id"]


def test_the_fixture_of_the_demo_s_walk_is_the_printed_document_with_its_real_ids() -> None:
    printed, frozen = mh.read("demo/printed-walk.json"), mh.read("demo/walk-change-set.json")
    assert list(frozen) == list(printed)
    assert {**frozen, "id": printed["id"], "map": printed["map"]} == printed
    assert frozen["map"] == mh.read("demo/map.json")["id"]
    assert frozen["id"] == mh.own_id((mh.FIX / "demo/walk-change-set.json").read_text())


def test_reference_gives_the_demo_s_map_byte_for_byte() -> None:
    assert ref.text_of(mh.ref_map("demo")) == (mh.FIX / "demo/map.json").read_text()


def test_reference_gives_the_demo_s_change_set_walk_byte_for_byte() -> None:
    assert (
        ref.text_of(demo_walk(mh.ref_map("demo")))
        == (mh.FIX / "demo/walk-change-set.json").read_text()
    )


# --- the walks and tables written out by hand ----------------------------------------------------------


@pytest.mark.parametrize("name", sorted(WALKS))
def test_reference_agrees_with_every_walk_written_by_hand(name: str) -> None:
    example, case = WALKS[name]
    m = mh.case_ref_map(example, case)
    for dependent, dependency, relation in case.get("stale_edges", ()):
        assert [
            e["stale"]
            for e in m["edges"]
            if (e["dependent"], e["dependency"], e["relation"]) == (dependent, dependency, relation)
        ] == [True]
    if "stale_edges" in case:
        assert sum(e["stale"] for e in m["edges"]) == len(case["stale_edges"])
    mh.expect_walk(mh.ref_walk(m, case), case["expect"])


def test_reference_makes_the_platform_s_fifteen_edges() -> None:
    m = mh.ref_map("platform")
    assert sorted(
        [e["dependent"], e["dependency"], e["relation"], e["released"]] for e in m["edges"]
    ) == sorted(mh.read("platform/edges.json"))
    assert m["counts"]["release_unpinned"] == 0


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_reference_agrees_with_the_tables_of_versions_pins_and_watched_paths(example: str) -> None:
    m, table = mh.ref_map(example), mh.read(f"{example}/pin.json")
    given_measured = [tuple(pair) for pair in table["measured"]]
    assert ref.versioned(m) == table["versioned"]
    assert [list(p) for p in ref.missing(m, measured=given_measured)] == table["missing"]
    assert ref.pin_nodes(m, measured=given_measured) == table["pin_nodes"]
    assert ref.watched_paths(m) == table["watched_paths"]
    if "missing_without" in table:
        fewer = [pair for pair in given_measured if list(pair) != table["missing_without"]["drop"]]
        assert [list(p) for p in ref.missing(m, measured=fewer)] == table["missing_without"][
            "missing"
        ]


def test_reference_agrees_with_the_thirteen_spans_and_walk_a_after_them() -> None:
    expect = mh.read("platform/after-spans.json")
    spans = [mh.span_ref(s) for s in mh.read("platform/spans.json")]
    m = mh.ref_map("platform")
    after = ref.edges_from_spans(m, spans=spans, origin="trace", source="trace")
    mh.expect_edges(after, expect)
    for dependent, dependency, relation in expect["second_origins"]:
        (e,) = [
            e
            for e in after["edges"]
            if (e["dependent"], e["dependency"], e["relation"]) == (dependent, dependency, relation)
        ]
        assert [o["origin"] for o in e["origins"]] == ["declared", "trace"]
    assert ref.hashed("audit worker") == expect["hashed"]["audit worker"].split(":", 1)[1]
    mh.expect_walk(mh.ref_walk(after, PLATFORM_WALKS["A"]), expect["walk_a"])
    assert (
        ref.edges_from_spans(after, spans=spans, origin="trace", source="trace") == after
    )  # GR1.18: the same batch again changes nothing


@pytest.mark.parametrize("name", mh.names("spans", ".json"))
def test_reference_agrees_with_every_span_case_written_by_hand(name: str) -> None:
    case = mh.read(f"spans/{name}")
    after = ref.edges_from_spans(
        mh.ref_map("platform", edit=mh.with_names(case)),
        spans=[mh.span_ref(s) for s in case["spans"]],
        origin="trace",
        source="trace",
    )
    mh.expect_edges(after, case["expect"])


@pytest.mark.parametrize("name", mh.names("pr", ".json"))
def test_reference_agrees_with_every_pull_request_written_by_hand(name: str) -> None:
    case, m = mh.read(f"pr/{name}"), mh.ref_map("platform")
    items, unmatched = ref.changed_from_paths(m, touches=mh.touches_of(case), services=[])
    assert [[i["name"], i["change_kind"]] for i in items] == case["expect"]["items"]
    assert unmatched == case["expect"]["unmatched"]
    if "connected" in case["expect"]:
        w = ref.walk(
            m,
            door="paths",
            changed=items,
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=unmatched,
            declaration_changed=False,
        )
        assert w["connected"] is case["expect"]["connected"]


def test_reference_reads_the_declaration_every_refusal_is_one_fault_away_from() -> None:
    m = ref.from_setup(**mh.args_of(mh.read("bad/_good.toml")))
    assert len(m["nodes"]) == 12 and m["counts"]["release_unpinned"] == 0


def test_every_refusal_fixture_has_its_expectation_and_the_other_way() -> None:
    assert sorted(BAD) == sorted(
        name[:-5] for name in mh.names("bad", ".toml") if name != "_good.toml"
    )


@pytest.mark.parametrize("name", sorted(BAD))
def test_reference_refuses_every_declaration_that_must_be_refused(name: str) -> None:
    with pytest.raises(ref.Refused) as refused:
        ref.from_setup(**mh.args_of(mh.read(f"bad/{name}.toml")))
    for what in ("table", "key"):
        if BAD[name][what] is not None:
            assert getattr(refused.value, what) == BAD[name][what]


@pytest.mark.parametrize("name", sorted(EARLIER_FORM))
def test_reference_loads_every_table_the_earlier_form_fixtures_hold(name: str) -> None:
    m = ref.from_setup(**mh.args_of(mh.read(f"earlier-form/{name}"), granted=["cs-agents"]))
    assert sorted(n["id"] for n in m["nodes"]) == EARLIER_FORM[name]["nodes"]
    assert (
        sorted([e["dependent"], e["dependency"], e["relation"]] for e in m["edges"])
        == EARLIER_FORM[name]["edges"]
    )
    assert [[v["node"], v["change_kind"], v["source"]] for v in ref.versioned(m)] == EARLIER_FORM[
        name
    ]["versioned"]


# --- the public forms and the receipts --------------------------------------------------------------------


def walk_a(m: dict[str, Any]) -> dict[str, Any]:
    return mh.ref_walk(m, PLATFORM_WALKS["A"])


def demo_walk(m: dict[str, Any]) -> dict[str, Any]:
    printed = mh.read("demo/printed-walk.json")
    return mh.ref_walk(
        m,
        {
            "door": "changes",
            "items": printed["input"]["items"],
            "change_set": printed["input"]["change_set"],
            "min_runs": printed["min_runs"],
            "core_changed_at": printed["core_changed_at"],
        },
    )


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_reference_gives_the_public_forms_and_the_receipt_held_as_fixtures(example: str) -> None:
    m = mh.ref_map(example)
    w, suffix = (demo_walk(m), "") if example == "demo" else (walk_a(m), "-a")
    assert ref.text_of(ref.public_map(m)) == (mh.FIX / f"public/{example}-map.json").read_text()
    assert (
        ref.text_of(ref.public_walk(w, m=m))
        == (mh.FIX / f"public/{example}-walk{suffix}.json").read_text()
    )
    assert (
        ref.text_of(ref.receipt(w, m=m))
        == (mh.FIX / f"public/{example}-receipt{suffix}.json").read_text()
    )


@pytest.mark.parametrize("name", ["demo-map", "demo-walk", "platform-map", "platform-walk-a"])
def test_the_public_fixtures_hold_no_dropped_key_and_no_citation(name: str) -> None:
    text = (mh.FIX / f"public/{name}.json").read_text()
    document = json.loads(text)
    assert document["form"] == "public" and document["id"] == mh.own_id(text) != document["full_id"]
    for key in ('"repo"', '"paths"', '"files"', '"key"', '"cited"', '"unmatched_paths"'):
        assert key not in text, key
    for hidden in (
        "pricing-service",
        "booking-service",
        "python-backend",
        "routes.py",
        "orders-service",
        "services/",
        "uv.lock",
        "rounding.toml",
    ):
        assert hidden not in text, hidden


@pytest.mark.parametrize("name", ["demo-receipt", "platform-receipt-a"])
def test_the_receipt_fixtures_hold_ids_keys_counts_and_closed_words_only(name: str) -> None:
    document = mh.read(f"public/{name}.json")
    assert list(document) == mh.SURFACE["keys"]["receipt"]
    words = {
        *ref.DOORS,
        *ref.STATUSES,
        *ref.OUTCOMES,
        ref.RECEIPT_FORMAT,
        *ref.COUNTS,
        "unmatched_count",
        *document,
    }

    def check(value: Any) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                assert k in words, k
                check(v)
        elif isinstance(value, list):
            for v in value:
                check(v)
        elif isinstance(value, str):
            assert value in words or (
                len(value) == 16 and all(ch in "0123456789abcdef" for ch in value)
            ), value
        else:
            assert value is None or isinstance(value, (bool, int))

    check(document)


# --- the reference against brute force, on generated worlds -----------------------------------------------


@gen.examples(150)
@given(gen.worlds())
def test_reference_downstream_set_is_the_brute_force_closure_and_its_path_the_comprehension(
    world: dict[str, Any],
) -> None:
    m = gen.ref_built(world)
    w = gen.ref_walk(m, world)
    starts = {c["node"] for c in w["changed"]}
    down = mh.closure(m, starts)
    assert {d["node"] for d in w["downstream"]} == down
    path = {(a, b, r) for a, b, r in mh.followed(m) if b in down}
    assert {(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]} == path
    assert w["cycles"] == mh.components(m, down)
    assert w["id"] == mh.own_id(ref.text_of(w)) and m["id"] == mh.own_id(ref.text_of(m))


@gen.examples(150)
@given(gen.worlds())
def test_reference_walk_of_several_items_is_the_union_of_their_single_walks(
    world: dict[str, Any],
) -> None:
    m = gen.ref_built(world)
    w = gen.ref_walk(m, world)
    singles = [
        ref.walk(m, changed=[i], unmatched_paths=[], **gen.walk_args(world)) for i in world["items"]
    ]
    assert {d["node"] for d in w["downstream"]} == {
        d["node"] for s in singles for d in s["downstream"]
    }
    for c in w["changed"]:
        alone = [
            x
            for s in singles
            for x in s["changed"]
            if (x["node"], x["change_kind"]) == (c["node"], c["change_kind"])
        ]
        assert alone and all(
            (x["status"], x["async_only"], x["kind_status"])
            == (c["status"], c["async_only"], c["kind_status"])
            for x in alone
        )


@gen.examples(100)
@given(gen.worlds())
def test_reference_public_forms_are_idempotent_and_hold_no_dropped_key(
    world: dict[str, Any],
) -> None:
    m = gen.ref_built(world)
    w = gen.ref_walk(m, world)
    pm, pw = ref.public_map(m), ref.public_walk(w, m=m)
    assert ref.public_map(pm) == pm and ref.public_walk(pw, m=pm) == pw
    assert pw["map"] == pm["id"] and pm["full_id"] == m["id"] and pw["full_id"] == w["id"]
    for text in (ref.text_of(pm), ref.text_of(pw)):
        for key in ('"repo"', '"paths"', '"files"', '"key"', '"cited"', '"unmatched_paths"'):
            assert key not in text


@gen.examples(40)
@given(gen.worlds(max_tables=40))
def test_reference_ends_on_maps_of_up_to_forty_tables_with_cycles(world: dict[str, Any]) -> None:
    m = gen.ref_built(world)
    w = gen.ref_walk(m, world)
    down = mh.closure(m, {c["node"] for c in w["changed"]})
    assert sorted(d["node"] for d in w["downstream"]) == sorted(
        down
    )  # every node of the closure, each once
    assert w["cycles"] == mh.components(m, down)
