"""Reading the declaration: GR1.1, GR1.8, GR1.11 to GR1.15, GR1.70, GR1.72, GR1.73, GR1.75,
GR1.78, GR1.79 and GR1.80, the refusals of GR1.62, and backward compatibility: every `[depends]`
table written in the earlier form (no agent table) loads unchanged.

The two worked declarations are `tests/fixtures/map/demo/declaration.toml` and
`platform/declaration.toml`. `bad/*.toml` is one declaration per refusal, each one fault away from
`bad/_good.toml`; `bad/expect.json` says, by hand, which table and key each refusal names.
`earlier-form/*.toml` are tables in the earlier form.
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest
from hypothesis import given

import poisson_graph as pu
from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M

BAD = mh.read("bad/expect.json")
EARLIER_FORM = mh.read("earlier-form/expect.json")
GOOD = mh.read("bad/_good.toml")


def made(decl: dict[str, Any], **more: Any) -> dict[str, Any]:
    """The map the module makes of a declaration, as its own document."""
    return mh.doc(M().from_setup(**mh.args_of(decl, **more)))


def good(
    edit: Any = None, *, system: str | None = None, scenarios: Any = None, **more: Any
) -> dict[str, Any]:
    decl = copy.deepcopy(GOOD)
    if edit is not None:
        edit(decl["depends"])
    if system is not None:
        decl["system"]["name"] = system
    if scenarios is not None:
        decl["scenarios"] = [{"id": s} for s in scenarios]
    return made(decl, **more)


def node(m: dict[str, Any], node_id: str) -> dict[str, Any]:
    (found,) = [n for n in m["nodes"] if n["id"] == node_id]
    return found


def edge(m: dict[str, Any], dependent: str, dependency: str, relation: str) -> dict[str, Any]:
    (found,) = [
        e
        for e in m["edges"]
        if (e["dependent"], e["dependency"], e["relation"]) == (dependent, dependency, relation)
    ]
    return found


def cited(e: dict[str, Any]) -> list[list[str]]:
    (declared,) = [o for o in e["origins"] if o["origin"] == "declared"]
    return [[c["end"], c["at"]] for c in declared["cited"]]


# --- the two worked declarations --------------------------------------------------------------------------


def test_gr1_01_the_demo_s_declaration_gives_the_printed_map_byte_for_byte() -> None:
    assert M().to_json(mh.mod_map("demo")) == (mh.FIX / "demo/map.json").read_text()


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_01_every_node_and_edge_of_the_worked_examples_is_what_the_reference_makes(
    example: str,
) -> None:
    args = mh.setup_args(example)
    mh.same(mh.doc(M().from_setup(**args)), ref.from_setup(**args))


@pytest.mark.parametrize("example", ["demo", "platform"])
def test_gr1_01_a_node_has_an_id_a_kind_and_a_name_and_an_edge_two_ends_a_relation_and_a_cited_origin(
    example: str,
) -> None:
    mod, m = M(), mh.doc(mh.mod_map(example))
    assert m["environment"] == "production"
    ids = [n["id"] for n in m["nodes"]]
    assert len(ids) == len(set(ids))
    for n in m["nodes"]:
        assert n["kind"] in mod.NODE_KINDS and n["id"] == f"{n['kind']}:{n['name']}"
        kinds = [v["change_kind"] for v in n["versions"]]
        assert len(kinds) == len(set(kinds)) and all(v["source"] for v in n["versions"])
    for e in m["edges"]:
        assert (
            e["relation"] in mod.RELATIONS
            and e["class"] == mod.CLASS_OF[e["relation"]]
            and e["origins"]
        )
        assert e["dependent"] in ids and e["dependency"] in ids
        for o in e["origins"]:
            assert o["origin"] in mod.ORIGINS
            if o["origin"] == "declared":
                assert o["source"] == "setup" and o["cited_count"] == len(o["cited"]) >= 1
                assert all(c["end"] in mod.ENDS for c in o["cited"])


def test_gr1_01_the_platform_s_declaration_makes_its_fifteen_documented_edges() -> None:
    m = mh.doc(mh.mod_map("platform"))
    assert sorted(
        [e["dependent"], e["dependency"], e["relation"], e["released"]] for e in m["edges"]
    ) == sorted(mh.read("platform/edges.json"))
    assert all(
        e["class"]
        == {
            "served_by": "sync",
            "calls": "sync",
            "reads": "sync",
            "consumes": "async",
            "fed_by": "async",
            "uses": "shared_code",
        }[e["relation"]]
        for e in m["edges"]
    )


def test_gr1_01_the_agent_s_own_edges_carry_citations_like_any_other() -> None:
    m = mh.doc(mh.mod_map("demo"))
    assert cited(edge(m, "agent:cs-agents", "model:agent-model", "calls")) == [
        ["dependent", "cs-agents:python-backend/airline/agents.py:49"]
    ]
    assert cited(edge(m, "tool:faq_lookup_tool", "agent:cs-agents", "served_by")) == [
        ["dependency", "cs-agents:python-backend/airline/tools.py:299"]
    ]


@gen.examples(150)
@given(gen.declarations())
def test_gr1_01_from_setup_gives_what_the_reference_gives_on_generated_declarations(
    args: dict[str, Any],
) -> None:
    mh.same(mh.doc(M().from_setup(**args)), ref.from_setup(**args))


# --- GR1.79, GR1.72 -----------------------------------------------------------------------------------------


def test_gr1_79_from_setup_gives_no_rows_observes_nothing_and_every_count_zero() -> None:
    m = M().from_setup(**mh.setup_args("platform"))
    assert m.form == "full" and m.full_id is None and m.rows == () and m.observes == ()
    assert all(value == 0 for value in mh.plain(m.counts).values())
    assert all(o.origin == "declared" for e in m.edges for o in e.origins) and not any(
        e.stale for e in m.edges
    )


def test_gr1_72_a_declared_node_s_code_is_whether_its_repo_was_granted() -> None:
    m = mh.doc(mh.mod_map("demo"))
    code = {n["id"]: n["code"] for n in m["nodes"]}
    assert code == {
        "agent:cs-agents": True,
        "model:agent-model": False,
        "model:customer-model": False,
        "scenario:flight_cancellation": False,
        "scenario:refund_request": False,
        "service:booking": True,
        "service:pricing": True,
        "tool:faq_lookup_tool": True,
        "tool:get_trip_details": True,
        "tool:issue_compensation": True,
        "tool:quote_refund": True,
    }


def test_gr1_72_a_node_whose_repo_was_not_granted_has_no_code_and_neither_has_the_tool_it_serves() -> (
    None
):
    args = {**mh.setup_args("demo"), "granted": ["cs-agents", "booking-service"]}
    code = {n["id"]: n["code"] for n in mh.doc(M().from_setup(**args))["nodes"]}
    assert code["service:pricing"] is False and code["tool:quote_refund"] is False
    assert code["service:booking"] is True and code["tool:get_trip_details"] is True


def test_gr1_72_a_tool_served_by_several_nodes_has_code_when_any_of_them_has() -> None:
    decl = mh.read("earlier-form/several.toml")
    for granted, expected in ((["pricing-service"], True), (["cs-agents"], True), ([], False)):
        m = made(decl, granted=granted)
        assert node(m, "tool:quote_refund")["code"] is expected, granted
    assert node(made(decl, granted=["pricing-service"]), "tool:lookup_booking")["code"] is False


# --- GR1.11 -------------------------------------------------------------------------------------------------


def shuffled(depends: dict[str, Any], seed: int) -> dict[str, Any]:
    """The same tables in another order: the tables, the keys in each and the names in each list."""
    rng = random.Random(seed)

    def mix(value: Any) -> Any:
        if isinstance(value, dict):
            keys = list(value)
            rng.shuffle(keys)
            return {k: mix(value[k]) for k in keys}
        if isinstance(value, list):
            out = [mix(v) for v in value]
            rng.shuffle(out)
            return out
        return value

    return mix(depends)


@pytest.mark.parametrize("example", ["demo", "platform"])
@pytest.mark.parametrize("seed", range(4))
def test_gr1_11_the_order_of_tables_keys_and_names_never_changes_the_map(
    example: str, seed: int
) -> None:
    mod, args = M(), mh.setup_args(example)
    first = mod.from_setup(**args)
    again = mod.from_setup(
        **{
            **args,
            "depends": shuffled(args["depends"], seed),
            "scenarios": list(reversed(args["scenarios"])),
            "granted": list(reversed(args["granted"])),
        }
    )
    assert again == first and mod.to_json(again) == mod.to_json(first)


@gen.examples(60)
@given(gen.declarations(max_tables=14))
def test_gr1_11_the_order_never_changes_the_map_on_generated_declarations(
    args: dict[str, Any],
) -> None:
    mod = M()
    assert mod.to_json(
        mod.from_setup(**{**args, "depends": shuffled(args["depends"], 7)})
    ) == mod.to_json(mod.from_setup(**args))


# --- the refusals: GR1.8, GR1.12 to GR1.15, GR1.62, GR1.75 ------------------------------------------------


def test_the_declaration_the_refusals_are_cut_from_loads() -> None:
    m = good()
    assert len(m["nodes"]) == 12 and len(m["edges"]) == 10


@pytest.mark.parametrize("name", sorted(BAD))
def test_gr1_62_every_refusal_of_the_declaration_is_invalid_map_and_names_the_table_and_the_key(
    name: str,
) -> None:
    case, decl = BAD[name], mh.read(f"bad/{name}.toml")
    with pytest.raises(mh.invalid()) as refused:
        M().from_setup(**mh.args_of(decl))
    message = str(refused.value)
    for what in ("table", "key"):
        if case[what] is not None:
            assert case[what] in message, (
                f"the refusal does not name the {what} {case[what]}: {message}"
            )
    for hidden in case["hidden"]:
        assert hidden not in message, f"the refusal shows a value: {message}"
    assert isinstance(refused.value, pu.ChangeError)
    assert isinstance(refused.value, ValueError)


def refusal_of(edit: Any) -> str:
    with pytest.raises(mh.invalid()) as refused:
        good(edit)
    return str(refused.value)


@pytest.mark.parametrize(
    "path", ["/abs/libs/core", "libs/../../etc", ""], ids=["absolute", "parent", "empty"]
)
@pytest.mark.parametrize("where", ["paths", "files", "versions.files"])
def test_gr1_08_a_path_that_is_absolute_has_a_parent_part_or_is_empty_is_refused(
    where: str, path: str
) -> None:
    def edit(d: dict[str, Any]) -> None:
        if where == "paths":
            d["lib"]["paths"] = [path]
        elif where == "files":
            d["notes"].update(version_from="setup", files=[path], read="hash")
        else:
            d["api"]["versions"] = {"config": {"from": "setup", "files": [path], "read": "hash"}}

    message = refusal_of(edit)
    assert not path or path not in message


@pytest.mark.parametrize(
    "text",
    [
        "api:app.py",
        "app.py:10",
        "api:app.py:0",
        "api:app.py:-3",
        "api:/srv/app.py:10",
        "api:../app.py:10",
        "api::10",
        "api:app.py:1.5",
        ":app.py:10",
        "https://git.example.com/api/blob/main/app.py#L10",
    ],
)
def test_gr1_08_a_citation_that_is_not_repo_path_line_is_refused(text: str) -> None:
    message = refusal_of(lambda d: d["api"].__setitem__("cited", [text]))
    assert "api" in message and "cited" in message and (len(text) < 12 or text not in message)


def test_gr1_08_a_citation_s_path_may_hold_a_colon_the_repo_ends_at_the_first_and_the_line_starts_after_the_last() -> (
    None
):
    m = good(lambda d: d["api"].__setitem__("cited", ["api:docs/a:b.md:12"]))
    assert cited(edge(m, "tool:lookup", "service:api", "served_by")) == [
        ["dependency", "api:docs/a:b.md:12"]
    ]


def test_gr1_08_every_name_on_a_map_is_an_identifier_and_no_key_holds_a_version() -> None:
    for example in ("demo", "platform"):
        m = mh.doc(mh.mod_map(example))
        for n in m["nodes"]:
            assert all(ref.is_identifier(name) for name in (n["name"], *n["names"]))
            for v in n["versions"]:
                assert list(v) == [
                    "change_kind",
                    "source",
                    "deploys",
                    "files",
                    "read",
                    "key",
                    "how",
                ]


@pytest.mark.parametrize(
    "key,table",
    [
        ("calls", "shop"),
        ("reads", "shop"),
        ("consumes", "worker"),
        ("publishes", "api"),
        ("writes", "worker"),
        ("serves", "api"),
        ("uses", "api"),
        ("uses_release", "api"),
    ],
)
def test_gr1_12_a_name_in_an_edge_key_that_is_no_table_s_is_refused_and_no_node_is_made_for_it(
    key: str, table: str
) -> None:
    message = refusal_of(lambda d: d[table].__setitem__(key, [*d[table].get(key, []), "nobody"]))
    assert table in message and key in message


def test_gr1_13_node_ids_are_unique_and_a_tool_a_table_and_a_scenario_may_share_one_name() -> None:
    def edit(d: dict[str, Any]) -> None:
        d["api"]["tools"] = ["lookup", "notes", "events"]  # tools named like two tables

    m = good(edit, scenarios=["lookup", "notes", "api"])
    ids = [n["id"] for n in m["nodes"]]
    assert len(ids) == len(set(ids))
    for expected in (
        "tool:notes",
        "memory:notes",
        "tool:events",
        "channel:events",
        "scenario:lookup",
        "tool:lookup",
        "scenario:api",
        "service:api",
    ):
        assert expected in ids


def test_gr1_13_a_name_or_alias_held_twice_among_the_tables_is_refused_but_for_an_alias_among_models() -> (
    None
):
    def two_services(d: dict[str, Any]) -> None:
        d["api"]["names"], d["notes"]["names"] = ["backend"], ["backend"]

    refusal_of(two_services)
    refusal_of(lambda d: d["worker"].__setitem__("names", ["api"]))

    def two_models(d: dict[str, Any]) -> None:
        d["llm"]["names"] = ["gpt-x"]
        d["judge"] = {
            "kind": "model",
            "names": ["gpt-x"],
            "version_from": "measurement",
            "cited": ["shop:agent/judge.py:3"],
        }

    m = good(two_models)
    assert node(m, "model:llm")["names"] == ["gpt-x"] == node(m, "model:judge")["names"]

    def model_and_service(d: dict[str, Any]) -> None:
        d["llm"]["names"], d["api"]["names"] = ["gpt-x"], ["gpt-x"]

    refusal_of(model_and_service)


def test_gr1_13_a_second_agent_table_and_a_table_named_as_the_agent_on_another_kind_are_refused() -> (
    None
):
    refusal_of(
        lambda d: d.__setitem__(
            "other",
            {
                "kind": "agent",
                "repo": "shop",
                "version_from": "git",
                "cited": ["shop:agent/main.py:2"],
            },
        )
    )


def test_gr1_14_a_node_carries_one_version_per_change_kind_and_versioned_lists_each_pair_once() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    pairs = [(v.node, v.change_kind) for v in mod.versioned(m)]
    assert len(pairs) == len(set(pairs)) == 11
    rates = node(mh.doc(m), "service:rates")
    assert [(v["change_kind"], v["source"], v["files"], v["read"]) for v in rates["versions"]] == [
        ("code_deploy", "pipeline", [], None),
        ("config", "setup", ["services/rates/config/rounding.toml"], "hash"),
    ]


EXPECTED = {
    "agent": ["prompt", "tool_schema", "config"],
    "service": ["config", "flag"],
    "job": ["config"],
    "channel": ["config"],
    "shared": ["config"],
}
TABLE_OF = {
    "agent": "shop",
    "service": "api",
    "job": "worker",
    "channel": "events",
    "shared": "lib",
}


@pytest.mark.parametrize("kind", sorted(EXPECTED))
def test_gr1_14_a_further_version_is_accepted_for_each_change_kind_the_node_kind_carries_and_refused_for_any_other(
    kind: str,
) -> None:
    table = TABLE_OF[kind]
    for change_kind in sorted(pu.KINDS):

        def edit(d: dict[str, Any], change_kind: str = change_kind) -> None:
            d[table]["versions"] = {change_kind: {"from": "vendor"}}

        if change_kind in EXPECTED[kind]:
            m = good(edit)
            assert change_kind in [v["change_kind"] for v in node(m, f"{kind}:{table}")["versions"]]
        else:
            message = refusal_of(edit)  # its primary kind, or one the node kind does not carry
            assert table in message and "versions" in message


def test_gr1_14_the_primary_change_kind_may_not_appear_under_versions() -> None:
    for table, primary in (
        ("api", "code_deploy"),
        ("shop", "code_deploy"),
        ("lib", "code_deploy"),
        ("worker", "code_deploy"),
    ):
        refusal_of(
            lambda d, table=table, primary=primary: d[table].__setitem__(
                "versions", {primary: {"from": "pipeline"}}
            )
        )


# --- GR1.15: the allowed pairs -------------------------------------------------------------------------------

#: One table of each kind to be an end, beside the agent's. Enough keys on each to load.
KIND_TABLES = {
    "service": {"kind": "service", "version_from": "git", "tools": ["a_tool"]},
    "job": {"kind": "job", "version_from": "git"},
    "channel": {"kind": "channel"},
    "shared": {"kind": "shared", "form": "path", "repo": "mono", "paths": ["libs/x"]},
    "memory": {"kind": "memory", "version_from": "git", "tools": ["m_tool"]},
    "index": {"kind": "index", "version_from": "git", "tools": ["i_tool"]},
    "model": {"kind": "model", "version_from": "measurement"},
    "prompt": {"kind": "prompt", "version_from": "git"},
}
EDGE_KEYS = {
    "calls": ("calls", True),
    "reads": ("reads", True),
    "consumes": ("consumes", True),
    "uses": ("uses", True),
    "uses_release": ("uses", True),
    "publishes": ("fed_by", False),
    "writes": ("fed_by", False),
    "serves": ("served_by", False),
}
#: Which kinds may carry each edge key at all.
MAY_CARRY = {
    "calls": ("agent", "service", "job"),
    "reads": ("agent", "service", "job"),
    "consumes": ("agent", "service", "job"),
    "publishes": ("agent", "service", "job"),
    "writes": ("agent", "service", "job"),
    "serves": ("service",),
    "uses": ("agent", "service", "job", "shared"),
    "uses_release": ("agent", "service", "job", "shared"),
}
#: The allowed pairs, written out again here by hand: relation -> the (dependent kind, dependency kind) pairs allowed.
PAIRS = {
    "served_by": {(a, "service") for a in ("prompt", "index", "memory", "model")},
    "calls": {
        (a, b)
        for a in ("agent", "service", "job")
        for b in ("agent", "service", "model", "memory", "index")
    },
    "reads": {(a, b) for a in ("agent", "service", "job") for b in ("prompt", "index", "memory")},
    "consumes": {(a, "channel") for a in ("agent", "service", "job")},
    "fed_by": {("channel", b) for b in ("agent", "service", "job")}
    | {
        (a, b) for a in ("agent", "service", "memory", "index") for b in ("agent", "service", "job")
    },
    "uses": {(a, "shared") for a in ("agent", "service", "job", "shared")},
}
CASES = [
    (key, a, b)
    for key in EDGE_KEYS
    for a in MAY_CARRY[key]
    for b in ("agent", *KIND_TABLES)
    if not (key == "publishes" and b in ("agent", "service", "memory", "index"))
    and not (key == "writes" and b == "channel")
]
# left out: `publishes` naming a node that is no channel, and `writes` naming a channel. The relation allows the pair either
# makes, but each key refuses it; the edge-case tests of `publishes` and `writes` hold those two cases.


def pair_declaration(key: str, a: str, b: str) -> dict[str, Any]:
    """A declaration whose only edge key is `key` on a table of kind `a`, naming a table of kind `b`."""
    depends: dict[str, Any] = {
        "sys": {"kind": "agent", "repo": "mono", "version_from": "git", "tools": ["agent_tool"]}
    }
    names = {}
    for role, kind in (("from", a), ("to", b)):
        if kind == "agent":
            names[role] = "sys"
        else:
            names[role] = f"{role}-{kind}"
            depends[names[role]] = copy.deepcopy(KIND_TABLES[kind])
    depends[names["from"]][key] = [names["to"]]
    for name, body in depends.items():
        body["cited"] = [f"mono:src/{name}.py:1"]
    return {"system": {"name": "sys"}, "depends": depends}


@pytest.mark.parametrize("key,a,b", CASES, ids=[f"{key}:{a}->{b}" for key, a, b in CASES])
def test_gr1_15_each_pair_of_kinds_in_the_documented_table_is_accepted_and_every_other_is_refused_by_from_setup(
    key: str, a: str, b: str
) -> None:
    relation, declarer_depends = EDGE_KEYS[key]
    dependent, dependency = (a, b) if declarer_depends else (b, a)
    decl = pair_declaration(key, a, b)
    if a == b == "agent":
        with pytest.raises(mh.invalid()):
            made(decl)  # a node that names itself
    elif (dependent, dependency) in PAIRS[relation]:
        m = made(decl)
        names = {"agent": "agent:sys"}
        ends = [names.get(k, f"{k}:{role}-{k}") for role, k in (("from", a), ("to", b))]
        wanted = (ends[0], ends[1]) if declarer_depends else (ends[1], ends[0])
        assert (
            edge(m, wanted[0], wanted[1], relation)["relation"] == relation
        )  # the named node is the dependent for publishes, writes, serves
    else:
        with pytest.raises(mh.invalid()) as refused:
            made(decl)
        assert key in str(refused.value)


def test_gr1_15_a_tool_is_served_by_an_agent_a_service_a_memory_store_or_an_index_and_by_nothing_else() -> (
    None
):
    m = good()
    assert edge(m, "tool:lookup", "service:api", "served_by") and edge(
        m, "tool:recall", "memory:notes", "served_by"
    )
    assert edge(m, "tool:search_docs", "index:docs", "served_by")
    for table in ("worker", "events", "lib"):
        refusal_of(lambda d, table=table: d[table].__setitem__("tools", ["a_tool"]))
    for table in ("llm", "greeting"):
        refusal_of(lambda d, table=table: d[table].__setitem__("tools", ["a_tool"]))
        good(
            lambda d, table=table: d[table].__setitem__("tools", [])
        )  # an empty `tools` is still accepted


def test_gr1_15_publishes_writes_and_serves_make_edges_with_the_named_node_as_the_dependent() -> (
    None
):
    m = mh.doc(mh.mod_map("platform"))
    assert (
        edge(m, "channel:refund-events", "service:tools-svc", "fed_by")["class"] == "async"
    )  # publishes on tools-svc
    assert edge(m, "service:orders", "service:ledger-worker", "fed_by")  # writes on ledger-worker
    assert edge(m, "service:rates", "job:rates-sync", "fed_by")  # writes on rates-sync
    served = good(lambda d: d["api"].__setitem__("serves", ["greeting", "notes", "docs", "llm"]))
    for dependent in ("prompt:greeting", "memory:notes", "index:docs", "model:llm"):
        assert edge(served, dependent, "service:api", "served_by")["class"] == "sync"


def test_a_service_reached_only_from_another_service_serves_no_tool_and_loads() -> None:
    # a service need not serve a tool: it is enough to be an end of at least one edge
    m = mh.doc(mh.mod_map("platform"))
    assert not [
        e
        for e in m["edges"]
        if e["relation"] == "served_by"
        and e["dependency"] in ("service:rates", "service:ledger-worker")
    ]


# --- GR1.75 and GR1.73 ----------------------------------------------------------------------------------------


def test_gr1_75_a_cites_entry_puts_each_citation_on_the_end_its_list_names() -> None:
    m = mh.doc(mh.mod_map("platform"))
    assert cited(edge(m, "tool:refund_quote", "service:tools-svc", "served_by")) == [
        ["dependency", "platform:services/tools/app.py:21"],
        ["dependent", "platform:services/flow/tools.py:88"],
    ]
    assert cited(edge(m, "service:tools-svc", "service:rates", "calls")) == [
        ["dependency", "platform:services/rates/routes.py:9"],
        ["dependent", "platform:services/tools/rates_client.py:14"],
    ]
    one_end = edge(m, "channel:refund-events", "service:tools-svc", "fed_by")
    assert (
        cited(one_end) == [["dependency", "platform:services/tools/events.py:30"]]
        and one_end["unconfirmed"] is False
    )


FALLBACK = [
    ("calls", "service:api", "model:llm", "calls", "dependent"),
    ("reads", "service:api", "prompt:greeting", "reads", "dependent"),
    ("consumes", "service:api", "channel:events", "consumes", "dependent"),
    ("uses", "service:api", "shared:lib", "uses", "dependent"),
    ("uses_release", "job:worker", "shared:lib", "uses", "dependent"),
    ("tools", "tool:lookup", "service:api", "served_by", "dependency"),
    ("serves", "memory:notes", "service:api", "served_by", "dependency"),
    ("publishes", "channel:events", "service:api", "fed_by", "dependency"),
    ("writes", "service:api", "job:worker", "fed_by", "dependency"),
]


@pytest.mark.parametrize(
    "key,dependent,dependency,relation,end", FALLBACK, ids=[row[0] for row in FALLBACK]
)
def test_gr1_75_an_edge_with_no_entry_carries_its_table_s_cited_on_the_declaring_table_s_end(
    key: str, dependent: str, dependency: str, relation: str, end: str
) -> None:
    def edit(d: dict[str, Any]) -> None:
        d["api"].update(calls=["llm"], reads=["greeting"], consumes=["events"], serves=["notes"])
        d["worker"]["uses_release"] = ["lib"]

    m = good(edit)
    declaring = "worker" if key in ("uses_release", "writes") else "api"
    own = {"api": "api:app.py:10", "worker": "api:jobs/worker.py:5"}[declaring]
    assert cited(edge(m, dependent, dependency, relation)) == [[end, own]]
    assert edge(m, dependent, dependency, relation)["unconfirmed"] is False


def test_gr1_75_an_edge_is_unconfirmed_exactly_when_its_entry_says_so() -> None:
    def edit(d: dict[str, Any]) -> None:
        d["api"]["cites"] = {
            "events": {"dependency": ["api:events.py:9"], "unconfirmed": True},
            "lookup": {"dependent": ["shop:agent/tools.py:4"]},
        }

    m = good(edit)
    assert edge(m, "channel:events", "service:api", "fed_by")["unconfirmed"] is True
    assert [e["unconfirmed"] for e in m["edges"]].count(True) == 1
    assert cited(edge(m, "tool:lookup", "service:api", "served_by")) == [
        ["dependent", "shop:agent/tools.py:4"]
    ]


@pytest.mark.parametrize("table", ["shop", "api", "events", "llm", "lib"])
def test_gr1_75_a_table_with_an_empty_cited_the_agent_s_included_is_refused(table: str) -> None:
    for edit in (lambda d: d[table].__setitem__("cited", []), lambda d: d[table].pop("cited")):
        message = refusal_of(edit)
        assert table in message and "cited" in message


def release(cites: Any = None, *, paths: Any = None, repo: str | None = "api") -> dict[str, Any]:
    """`worker` taking `lib` as a released version, with the citations given for that edge."""

    def edit(d: dict[str, Any]) -> None:
        d["worker"]["uses_release"] = ["lib"]
        if cites is not None:
            d["worker"]["cites"] = {"lib": cites}
        if paths is not None:
            d["worker"]["paths"] = paths
        if repo is None:
            del d["worker"]["repo"]
        else:
            d["worker"]["repo"] = repo

    return good(edit)


def test_gr1_73_a_uses_release_entry_with_a_pinning_citation_makes_a_released_uses_edge() -> None:
    for paths in (None, ["jobs"], ["jobs/worker"]):
        m = release({"dependent": ["api:jobs/worker/uv.lock:311"]}, paths=paths)
        e = edge(m, "job:worker", "shared:lib", "uses")
        assert (
            e["released"] is True
            and e["class"] == "shared_code"
            and m["counts"]["release_unpinned"] == 0
        )
    assert mh.doc(mh.mod_map("platform"))["counts"]["release_unpinned"] == 0
    assert (
        edge(mh.doc(mh.mod_map("platform")), "service:orders", "shared:auth-lib", "uses")[
            "released"
        ]
        is True
    )


@pytest.mark.parametrize(
    "why,cites,paths,repo",
    [
        (
            "the citation is on the dependency end only",
            {"dependency": ["api:jobs/worker/uv.lock:311"]},
            None,
            "api",
        ),
        (
            "the citation is in another repo",
            {"dependent": ["shop:jobs/worker/uv.lock:311"]},
            None,
            "api",
        ),
        (
            "the citation is at a path the user's paths do not cover",
            {"dependent": ["api:uv.lock:311"]},
            ["jobs/worker"],
            "api",
        ),
        (
            "the path only shares a prefix with a declared path",
            {"dependent": ["api:jobs/worker2/uv.lock:311"]},
            ["jobs/worker"],
            "api",
        ),
        (
            "the user has no repo of its own",
            {"dependent": ["api:jobs/worker/uv.lock:311"]},
            None,
            None,
        ),
        ("the entry has no citation of its own, only the table's cited", None, None, "api"),
    ],
    ids=["dependency-end", "another-repo", "uncovered-path", "prefix-only", "no-repo", "no-entry"],
)
def test_gr1_73_a_uses_release_entry_without_a_pinning_citation_is_a_plain_uses_edge_and_is_counted(
    why: str, cites: Any, paths: Any, repo: Any
) -> None:
    m = release(cites, paths=paths, repo=repo)
    assert edge(m, "job:worker", "shared:lib", "uses")["released"] is False, why
    assert m["counts"]["release_unpinned"] == 1


# --- GR1.78 and the harness -----------------------------------------------------------------------------------


def test_gr1_78_a_model_the_agent_calls_and_a_prompt_the_agent_reads_are_core_with_no_key_and_not_with_core_false() -> (
    None
):
    m = good()
    assert node(m, "model:llm")["core"] is True and node(m, "prompt:greeting")["core"] is True
    off = good(
        lambda d: (d["llm"].__setitem__("core", False), d["greeting"].__setitem__("core", False))
    )
    assert node(off, "model:llm")["core"] is False and node(off, "prompt:greeting")["core"] is False


def test_gr1_78_any_other_node_is_core_only_with_core_true_and_the_agent_s_exported_core_is_false() -> (
    None
):
    def edit(d: dict[str, Any]) -> None:
        d["api"]["reads"] = ["greeting2"]
        d["api"]["calls"] = ["llm2"]
        d["greeting2"] = {
            "kind": "prompt",
            "version_from": "git",
            "cited": ["api:prompts.py:1"],
        }  # read by a service, not by the agent
        d["llm2"] = {
            "kind": "model",
            "version_from": "measurement",
            "cited": ["api:llm.py:1"],
        }  # called by a service
        d["free"] = {
            "kind": "model",
            "version_from": "measurement",
            "cited": ["api:free.py:1"],
        }  # called by nothing: the agent's

    m = good(edit)
    core = {n["id"]: n["core"] for n in m["nodes"]}
    assert core.pop("model:llm") and core.pop("prompt:greeting") and core.pop("model:free")
    assert not any(core.values()), core
    assert core["agent:shop"] is False
    on = good(lambda d: [d[t].__setitem__("core", True) for t in ("api", "notes", "docs")])
    assert all(node(on, i)["core"] for i in ("service:api", "memory:notes", "index:docs"))
    demo = mh.doc(mh.mod_map("demo"))
    assert (
        node(demo, "model:agent-model")["core"] is True
        and node(demo, "agent:cs-agents")["core"] is False
    )
    assert node(mh.doc(mh.mod_map("platform")), "memory:session-store")["core"] is False


def test_a_harness_node_is_core_and_is_marked_and_one_declared_with_no_core_key_is_core_all_the_same() -> (
    None
):
    demo = mh.doc(mh.mod_map("demo"))
    customer = node(demo, "model:customer-model")
    assert customer["role"] == "harness" and customer["core"] is True
    assert node(demo, "model:agent-model")["role"] is None
    # a harness node is core even with no `core` key, which never under-scopes
    m = good(
        lambda d: d.__setitem__(
            "judge",
            {
                "kind": "model",
                "role": "harness",
                "version_from": "measurement",
                "cited": ["shop:agent/judge.py:1"],
            },
        )
    )
    assert node(m, "model:judge")["core"] is True and node(m, "model:judge")["role"] == "harness"


# --- GR1.70 and GR1.80: names that are not identifiers ----------------------------------------------------------

AUDIT = mh.read("platform/after-spans.json")["hashed"]["audit worker"].rsplit(":", 1)[
    1
]  # the 64 characters alone
HASH_OF = {
    "CS Agents": "sha256:7702a728f7ba7bdb952991df2519281d090c72e6735db93c7e0127c34a56f206",
    "refund request": "sha256:604028f4ff418397c786517167f6086321fa0ef32997d84e0a3b3216b27b52d1",
    "look up order": "sha256:44d6f60ef5aa23c1704e18bfd18ee8d760b8554340aa712467a9d9b57c9c23de",
}


def test_gr1_70_a_scenario_id_a_tool_name_and_a_system_name_that_is_not_an_identifier_is_hashed_never_refused() -> (
    None
):
    def edit(d: dict[str, Any]) -> None:
        d["api"]["tools"] = ["lookup", "look up order", "t" * 201]
        d["agent"] = d.pop("shop")

    m = good(edit, system="CS Agents", scenarios=["refund request", "plain_one", "s" * 201])
    ids = {n["id"] for n in m["nodes"]}
    long_tool, long_scenario = ref.hashed("t" * 201), ref.hashed("s" * 201)
    assert {
        f"agent:{HASH_OF['CS Agents']}",
        f"scenario:{HASH_OF['refund request']}",
        f"tool:{HASH_OF['look up order']}",
        "scenario:plain_one",
        f"tool:{long_tool}",
        f"scenario:{long_scenario}",
    } <= ids
    assert m["system"] == HASH_OF["CS Agents"]
    assert m["counts"]["hashed_names"] == 5
    assert edge(m, f"tool:{HASH_OF['look up order']}", "service:api", "served_by")


def test_gr1_70_the_same_text_gives_the_same_name_through_from_setup_run_reach_and_edges_from_spans() -> (
    None
):
    mod = M()
    m = mod.from_setup(
        **mh.args_of(
            {
                "system": {"name": "audit worker"},
                "depends": {
                    "agent": {
                        "kind": "agent",
                        "repo": "mono",
                        "version_from": "git",
                        "tools": ["audit worker"],
                        "cited": ["mono:a.py:1"],
                    }
                },
                "scenarios": [{"id": "audit worker"}],
            }
        )
    )
    reach = mod.run_reach(
        m,
        scenario="audit worker",
        at=mh.at("2026-11-12T11:00:00Z"),
        tools=["audit worker", "another tool"],
    )
    assert reach.scenario == f"sha256:{AUDIT}" and f"tool:sha256:{AUDIT}" in reach.nodes
    after = mod.edges_from_spans(
        m,
        origin="trace",
        source="trace",
        spans=[
            mh.span_obj(mh.span("a", "front", kind="SERVER")),
            mh.span_obj(mh.span("b", "audit worker", parent="a", kind="SERVER")),
        ],
    )
    d = mh.doc(after)
    # the span's name is the agent's own name, hashed the same way: the edge lands on the agent's node and no node is made
    assert [(e["dependent"], e["dependency"]) for e in d["edges"] if e["relation"] == "calls"] == [
        ("service:front", f"agent:sha256:{AUDIT}")
    ]
    assert d["counts"]["hashed_names"] == 3 and d["counts"]["new_nodes"] == 1


def test_gr1_80_when_the_system_s_name_meets_the_name_rule_the_agent_s_table_must_carry_it() -> (
    None
):
    assert node(good(), "agent:shop")["names"] == []


@pytest.mark.parametrize("system", ["CS Agents", "Shop", "shop/agents", "s" * 65])
def test_gr1_80_when_it_does_not_the_table_takes_any_free_name_which_is_the_agent_s_alias(
    system: str,
) -> None:
    m = good(lambda d: d.__setitem__("the-agent", d.pop("shop")), system=system)
    name = system if ref.is_identifier(system) else HASH_OF[system]
    (agent,) = [n for n in m["nodes"] if n["kind"] == "agent"]
    assert (
        agent["name"] == name and agent["id"] == f"agent:{name}" and agent["names"] == ["the-agent"]
    )
    assert m["system"] == name
    assert edge(m, f"agent:{name}", "model:llm", "calls") and node(m, "model:llm")["core"] is True


# --- tables in the earlier form load unchanged --------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(EARLIER_FORM))
def test_every_depends_table_of_the_earlier_form_fixtures_loads_unchanged(name: str) -> None:
    mod = M()
    m = mod.from_setup(**mh.args_of(mh.read(f"earlier-form/{name}"), granted=["cs-agents"]))
    d = mh.doc(m)
    assert sorted(n["id"] for n in d["nodes"]) == EARLIER_FORM[name]["nodes"]
    assert (
        sorted([e["dependent"], e["dependency"], e["relation"]] for e in d["edges"])
        == EARLIER_FORM[name]["edges"]
    )
    assert [[v.node, v.change_kind, v.source] for v in mod.versioned(m)] == EARLIER_FORM[name][
        "versioned"
    ]
    mh.same(d, ref.from_setup(**mh.args_of(mh.read(f"earlier-form/{name}"), granted=["cs-agents"])))


def test_a_model_and_a_prompt_table_may_still_carry_an_empty_tools_and_a_repo() -> None:
    d = made(mh.read("earlier-form/several.toml"), granted=["cs-agents"])
    assert (
        node(d, "model:agent-model")["repo"] == "cs-agents"
        and node(d, "prompt:triage_prompt")["repo"] == "cs-agents"
    )
    assert node(d, "model:agent-model")["code"] is True


def test_a_declaration_with_no_agent_table_still_has_the_agent_s_node() -> None:
    # exactly one agent per map; none of the `earlier-form/` files has an agent table
    d = made(mh.read("earlier-form/amendment.toml"))
    (agent,) = [n for n in d["nodes"] if n["kind"] == "agent"]
    assert (
        agent["id"] == "agent:cs-agents"
        and agent["versions"] == []
        and agent["core"] is False
        and agent["code"] is False
    )
    assert d["system"] == "cs-agents"


# --- a table's keys: what each default is ---------------------------------------------------------------------------


def test_deploys_left_out_is_branch_when_the_version_is_read_by_git_and_recorded_otherwise() -> (
    None
):
    m = mh.doc(mh.mod_map("platform"))

    def primary(node_id: str) -> dict[str, Any]:
        return node(m, node_id)["versions"][0]

    assert (
        primary("shared:common")["deploys"] == "branch"
        and primary("shared:common")["source"] == "git"
    )  # version_from left out: git
    assert primary("shared:auth-lib")["deploys"] == "recorded"
    assert (
        primary("job:rates-sync")["deploys"] == "branch"
        and primary("service:orders")["deploys"] == "recorded"
    )
    left_out = good(lambda d: d["api"].__setitem__("version_from", "pipeline"))
    assert node(left_out, "service:api")["versions"][0]["deploys"] == "recorded"
    assert node(good(), "service:api")["versions"][0]["deploys"] == "branch"
    said = good(lambda d: d["api"].__setitem__("deploys", "recorded"))
    assert node(said, "service:api")["versions"][0]["deploys"] == "recorded"
    assert node(good(), "model:llm")["versions"][0]["deploys"] is None


def test_how_is_the_documented_default_for_each_versioned_pair_and_run_overrides_it() -> None:
    m = mh.doc(mh.mod_map("platform"))
    how = {(n["id"], v["change_kind"]): v["how"] for n in m["nodes"] for v in n["versions"]}
    assert how == {
        ("agent:support-flow", "code_deploy"): "tree",
        ("job:rates-sync", "code_deploy"): "container",
        ("memory:session-store", "memory"): "outside",
        ("service:ledger-worker", "code_deploy"): "container",
        ("service:orders", "code_deploy"): "container",
        ("service:rates", "code_deploy"): "container",
        ("service:rates", "config"): "container",
        ("service:tools-svc", "code_deploy"): "container",
        ("shared:auth-lib", "code_deploy"): "outside",
        ("shared:common", "code_deploy"): "overlay",
        ("shared:platform-lock", "code_deploy"): "overlay",
    }
    base = good()
    assert (
        node(base, "prompt:greeting")["versions"][0]["how"] == "tree"
    )  # the agent's unit is its only unit
    assert node(base, "model:llm")["versions"][0]["how"] == "snapshot"
    other = good(lambda d: (d["shop"].pop("reads"), d["api"].__setitem__("reads", ["greeting"])))
    assert (
        node(other, "prompt:greeting")["versions"][0]["how"] == "container"
    )  # its only unit is another node's
    both = good(lambda d: d["api"].__setitem__("reads", ["greeting"]))
    assert node(both, "prompt:greeting")["versions"][0]["how"] == "overlay"  # it has several
    flag = good(
        lambda d: d["api"].__setitem__(
            "versions",
            {"flag": {"from": "flags"}, "config": {"from": "configs", "run": "recording"}},
        )
    )
    assert {v["change_kind"]: v["how"] for v in node(flag, "service:api")["versions"]} == {
        "code_deploy": "container",
        "config": "recording",
        "flag": "outside",
    }
    run = good(lambda d: d["api"].__setitem__("run", "recording"))
    assert node(run, "service:api")["versions"][0]["how"] == "recording"


def test_a_node_s_unit_is_its_unit_key_or_its_own_name() -> None:
    m = good(
        lambda d: (
            d["api"].__setitem__("unit", "backend"),
            d["worker"].__setitem__("unit", "backend"),
        )
    )
    units = {n["id"]: n["unit"] for n in m["nodes"]}
    assert units["service:api"] == units["job:worker"] == "backend"
    assert (
        units["agent:shop"] == "shop"
        and units["model:llm"] == "llm"
        and units["memory:notes"] == "notes"
    )
    assert units["tool:lookup"] is None


def test_a_setup_read_primary_version_carries_its_files_read_and_key() -> None:
    m = good(
        lambda d: d["notes"].update(
            version_from="setup",
            files=["config/notes.toml", "config/a.toml"],
            read="id",
            key="store.version",
        )
    )
    (version,) = node(m, "memory:notes")["versions"]
    assert (version["source"], version["files"], version["read"], version["key"]) == (
        "setup",
        ["config/a.toml", "config/notes.toml"],
        "id",
        "store.version",
    )
    session = node(mh.doc(mh.mod_map("platform")), "memory:session-store")["versions"][0]
    assert (session["files"], session["read"], session["key"]) == (
        ["config/session-store.toml"],
        "hash",
        None,
    )
