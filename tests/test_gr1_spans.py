"""Edges from spans and from partners, and how evidence combines: GR1.18 to GR1.23, GR1.66 to GR1.69,
and what GR1.70 and GR1.74 say of `edges_from_spans` and `merge`.

`tests/fixtures/map/platform/spans.json` is the platform example's batch of thirteen spans, and
`platform/after-spans.json` what the batch gives. `spans/*.json` are further batches on the
platform's map, each with what it gives written out by hand.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given

from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.map_helpers import M

SPANS = mh.read("platform/spans.json")
AFTER = mh.read("platform/after-spans.json")
T1, T2, T3 = "2026-11-12T12:00:00Z", "2026-11-12T13:00:00Z", "2026-11-12T14:00:00Z"
AG, TS, RT = "agent:support-flow", "service:tools-svc", "service:rates"


def read_spans(
    m: Any, spans: list[dict[str, Any]], *, origin: str = "trace", source: str = "trace"
) -> Any:
    return M().edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin=origin, source=source
    )


with_names = mh.with_names


def merged(m: Any, *edges: dict[str, Any], nodes: Any = ()) -> Any:
    return M().merge(
        m, edges=[mh.edge_obj(e) for e in edges], nodes=[mh.node_obj(n) for n in nodes]
    )


def origins(m: Any, dependent: str, dependency: str, relation: str) -> list[dict[str, Any]]:
    (e,) = [
        e
        for e in mh.doc(m)["edges"]
        if (e["dependent"], e["dependency"], e["relation"]) == (dependent, dependency, relation)
    ]
    return e["origins"]


# --- the thirteen spans ----------------------------------------------------------------------------------------


def test_the_thirteen_example_spans_give_the_documented_edges_nodes_and_counts() -> None:
    after = mh.doc(read_spans(mh.mod_map("platform"), SPANS))
    mh.expect_edges(after, AFTER)
    for dependent, dependency, relation in AFTER["second_origins"]:
        assert [
            o["origin"]
            for o in origins(
                read_spans(mh.mod_map("platform"), SPANS), dependent, dependency, relation
            )
        ] == ["declared", "trace"]


def test_the_thirteen_spans_give_what_the_reference_gives() -> None:
    m = mh.mod_map("platform")
    mh.same(
        mh.doc(read_spans(m, SPANS)),
        ref.edges_from_spans(
            mh.doc(m), spans=[mh.span_ref(s) for s in SPANS], origin="trace", source="trace"
        ),
    )


def test_walk_a_after_the_spans_reads_not_observed_where_it_read_not_seen() -> None:
    case = mh.read("platform/walks.json")[0]
    before, after = mh.mod_map("platform"), read_spans(mh.mod_map("platform"), SPANS)
    mh.expect_walk(
        mh.doc(mh.mod_walk(before, case)),
        {
            "scenarios": {
                "refund": ["reached", None, 40, 40],
                "order_lookup": ["reached", None, 36, 36],
                "greeting": ["not_seen", None, 32, 0],
            }
        },
    )
    mh.expect_walk(mh.doc(mh.mod_walk(after, case)), AFTER["walk_a"])


@pytest.mark.parametrize("name", mh.names("spans", ".json"))
def test_every_span_case_gives_the_edges_nodes_and_counts_written_by_hand(name: str) -> None:
    case = mh.read(f"spans/{name}")
    m = mh.mod_map("platform", edit=with_names(case))
    after = read_spans(m, case["spans"])
    mh.expect_edges(mh.doc(after), case["expect"])
    assert not any(e["dependent"] == e["dependency"] for e in mh.doc(after)["edges"])


@pytest.mark.parametrize(
    "name", [n for n in mh.names("spans", ".json") if n != "send-and-receive-of-kind-client.json"]
)
def test_every_span_case_gives_what_the_reference_gives(name: str) -> None:
    case = mh.read(f"spans/{name}")
    m = mh.mod_map("platform", edit=with_names(case))
    mh.same(
        mh.doc(read_spans(m, case["spans"])),
        ref.edges_from_spans(
            mh.doc(m), spans=[mh.span_ref(s) for s in case["spans"]], origin="trace", source="trace"
        ),
    )


# --- GR1.19 -----------------------------------------------------------------------------------------------------


def test_gr1_19_a_span_under_another_service_s_span_gives_one_calls_edge_and_the_same_service_gives_none() -> (
    None
):
    m = mh.mod_map("platform")
    after = mh.doc(
        read_spans(
            m,
            [
                mh.span("a", "support-flow", kind="SERVER"),
                mh.span("b", "tools-svc", parent="a", kind="SERVER"),
                mh.span("c", "tools-svc", parent="b"),
                mh.span("d", "tools-svc", parent="a", kind="SERVER"),
            ],
        )
    )
    mh.expect_edges(after, {"edges": [[AG, TS, "calls", False, False]], "new_nodes": []})
    (seen,) = [
        o
        for o in origins(
            read_spans(m, [mh.span("a", "support-flow"), mh.span("b", "tools-svc", parent="a")]),
            AG,
            TS,
            "calls",
        )
        if o["origin"] == "trace"
    ]
    assert seen["source"] == "trace" and seen["as_of"] is None and seen["cited_count"] == 0


def test_gr1_19_a_client_span_with_a_remote_name_and_no_named_child_gives_a_calls_edge_marked_named_by_caller() -> (
    None
):
    m = mh.mod_map("platform")
    named = mh.doc(read_spans(m, [mh.span("a", "tools-svc", kind="CLIENT", remote="tax-api")]))
    mh.expect_edges(
        named,
        {
            "edges": [[TS, "service:tax-api", "calls", True, False]],
            "new_nodes": ["service:tax-api"],
            "counts": {"unnamed_remote": 0},
        },
    )
    neither = mh.doc(read_spans(m, [mh.span("a", "tools-svc", kind="CLIENT")]))
    mh.expect_edges(neither, {"edges": [], "new_nodes": [], "counts": {"unnamed_remote": 1}})
    nameless_child = mh.doc(
        read_spans(
            m,
            [
                mh.span("a", "tools-svc", kind="CLIENT", remote="tax-api"),
                mh.span("b", None, parent="a"),
            ],
        )
    )
    mh.expect_edges(
        nameless_child,
        {"edges": [[TS, "service:tax-api", "calls", True, False]], "counts": {"unnamed": 1}},
    )


def test_gr1_19_a_new_node_from_a_span_has_no_code_and_the_origin_given() -> None:
    after = mh.doc(
        read_spans(
            mh.mod_map("platform"),
            [mh.span("a", "tools-svc", kind="CLIENT", remote="tax-api")],
            origin="partner",
            source="hub",
        )
    )
    (made,) = [n for n in after["nodes"] if n["id"] == "service:tax-api"]
    assert (
        made["code"] is False
        and made["core"] is False
        and made["versions"] == []
        and made["origins"] == ["partner"]
        and made["names"] == []
    )
    (seen,) = [
        o
        for o in origins(
            read_spans(
                mh.mod_map("platform"),
                [mh.span("a", "tools-svc", kind="CLIENT", remote="tax-api")],
                origin="partner",
                source="hub",
            ),
            TS,
            "service:tax-api",
            "calls",
        )
    ]
    assert (seen["origin"], seen["source"]) == ("partner", "hub")


# --- GR1.20, GR1.66 ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "service", [None, "", "unknown_service", "unknown_service:bash", "unknown_service:python"]
)
def test_gr1_20_a_span_with_no_usable_service_name_gives_no_node_is_given_to_no_service_and_is_counted_once(
    service: Any,
) -> None:
    m = mh.mod_map("platform")
    for spans in (
        [mh.span("a", "support-flow", kind="SERVER"), mh.span("b", service, parent="a")],  # a child
        [
            mh.span("a", service, kind="SERVER"),
            mh.span("b", "tools-svc", parent="a", kind="SERVER"),
        ],  # a parent
        [mh.span("a", service)],
    ):  # alone
        after = mh.doc(read_spans(m, spans))
        mh.expect_edges(after, {"edges": [], "new_nodes": [], "counts": {"unnamed": 1}})
    both = mh.doc(
        read_spans(
            m,
            [
                mh.span("a", "support-flow", kind="SERVER"),
                mh.span("b", service, parent="a"),
                mh.span("c", "tools-svc", parent="b"),
            ],
        )
    )
    mh.expect_edges(
        both, {"edges": [[AG, TS, "calls", False, True]], "new_nodes": [], "counts": {"unnamed": 1}}
    )


def test_gr1_20_removing_a_nameless_span_with_no_named_ancestor_or_no_named_descendant_changes_no_edge() -> (
    None
):
    m = mh.mod_map("platform")
    named = [
        mh.span("a", "support-flow", kind="SERVER"),
        mh.span("b", "tools-svc", parent="a", kind="SERVER"),
        mh.span("c", "rates", parent="b", kind="SERVER"),
    ]
    leaf, root = mh.span("x", None, parent="c"), mh.span("y", "unknown_service", trace="t9")
    under_root = mh.span("z", "orders", trace="t9", parent="y", kind="SERVER")
    with_them, without = (
        mh.doc(read_spans(m, [*named, leaf, root, under_root])),
        mh.doc(read_spans(m, [*named, under_root])),
    )
    assert with_them["edges"] == without["edges"] and with_them["nodes"] == without["nodes"]
    assert (with_them["counts"]["unnamed"], without["counts"]["unnamed"]) == (2, 0)


def test_gr1_66_a_direct_sighting_of_the_same_edge_from_the_same_source_clears_through_unnamed() -> (
    None
):
    m = mh.mod_map("platform")
    bridged = [
        mh.span("a", "support-flow", kind="SERVER", at=T1),
        mh.span("b", None, parent="a", at=T1),
        mh.span("c", "tools-svc", parent="b", at=T1),
    ]
    direct = [
        mh.span("a", "support-flow", trace="t2", kind="SERVER", at=T2),
        mh.span("c", "tools-svc", trace="t2", parent="a", at=T2),
    ]
    first = read_spans(m, bridged)
    assert [o["through_unnamed"] for o in origins(first, AG, TS, "calls")] == [True]
    second = read_spans(first, direct)
    (o,) = origins(second, AG, TS, "calls")
    assert o["through_unnamed"] is False and (o["first_seen"], o["last_seen"]) == (T1, T2)
    other_source = read_spans(first, direct, source="otel")
    assert sorted(
        (o["source"], o["through_unnamed"]) for o in origins(other_source, AG, TS, "calls")
    ) == [("otel", False), ("trace", True)]


# --- GR1.21, GR1.67 ----------------------------------------------------------------------------------------------

SIDES = [
    ("create", "INTERNAL", "producer"),
    ("send", "CONSUMER", "producer"),
    ("send", "CLIENT", "producer"),
    ("receive", "PRODUCER", "consumer"),
    ("process", "INTERNAL", "consumer"),
    ("receive", "CLIENT", "consumer"),
    ("settle", "CONSUMER", None),
    ("ack", "PRODUCER", None),
    (None, "PRODUCER", "producer"),
    (None, "CONSUMER", "consumer"),
    (None, "INTERNAL", None),
    (None, "SERVER", None),
]


@pytest.mark.parametrize("operation,kind,side", SIDES, ids=[f"{o}-{k}" for o, k, _ in SIDES])
def test_gr1_21_a_message_span_s_side_is_the_operation_s_when_present_and_the_span_kind_s_only_when_absent(
    operation: Any, kind: str, side: Any
) -> None:
    after = mh.doc(
        read_spans(
            mh.mod_map("platform"),
            [
                mh.span(
                    "a", "tools-svc", kind=kind, operation=operation, destination="refund-events"
                )
            ],
        )
    )
    channel = "channel:refund-events"
    expect = {
        "producer": [[channel, TS, "fed_by", False, False]],
        "consumer": [[TS, channel, "consumes", False, False]],
        None: [],
    }[side]
    mh.expect_edges(
        after,
        {
            "edges": expect,
            "new_nodes": [],
            "counts": {"message_unsided": 0 if side else 1, "no_destination": 0},
        },
    )


def test_gr1_21_no_calls_edge_is_made_between_two_spans_where_either_is_a_message_span() -> None:
    m = mh.mod_map("platform")
    spans = [
        mh.span("a", "support-flow", kind="SERVER"),
        mh.span(
            "b",
            "tools-svc",
            parent="a",
            kind="PRODUCER",
            operation="send",
            destination="refund-events",
        ),  # a message span under another service
        mh.span(
            "c",
            "ledger-worker",
            parent="b",
            kind="CONSUMER",
            operation="process",
            destination="refund-events",
        ),  # its consumer, parented
        mh.span("d", "orders", parent="c", kind="SERVER"),
    ]  # a plain span under a message span
    after = mh.doc(read_spans(m, spans))
    assert [
        e
        for e in after["edges"]
        if e["relation"] == "calls" and any(o["origin"] == "trace" for o in e["origins"])
    ] == []
    mh.expect_edges(
        after,
        {
            "edges": [
                ["channel:refund-events", TS, "fed_by", False, False],
                ["service:ledger-worker", "channel:refund-events", "consumes", False, False],
            ]
        },
    )


def test_gr1_21_a_destination_that_matches_nothing_becomes_a_channel_node() -> None:
    after = mh.doc(
        read_spans(
            mh.mod_map("platform"),
            [
                mh.span(
                    "a", "tools-svc", kind="PRODUCER", operation="send", destination="audit-events"
                )
            ],
        )
    )
    mh.expect_edges(
        after,
        {
            "edges": [["channel:audit-events", TS, "fed_by", False, False]],
            "new_nodes": ["channel:audit-events"],
        },
    )
    (made,) = [n for n in after["nodes"] if n["id"] == "channel:audit-events"]
    assert made["kind"] == "channel" and made["code"] is False and made["origins"] == ["trace"]


def test_gr1_67_a_pair_with_no_destination_gives_one_direct_edge_and_no_channel_and_neither_span_is_counted() -> (
    None
):
    m = mh.mod_map("platform")
    for tie in ({"links": [["t1", "a"]], "trace": "t2"}, {"parent": "a"}):
        after = mh.doc(
            read_spans(
                m,
                [
                    mh.span("a", "tools-svc", kind="PRODUCER", operation="send"),
                    mh.span("b", "ledger-worker", kind="CONSUMER", operation="process", **tie),
                ],
            )
        )
        mh.expect_edges(
            after,
            {
                "edges": [["service:ledger-worker", TS, "fed_by", False, False]],
                "new_nodes": [],
                "counts": {"no_destination": 0, "message_unsided": 0},
            },
        )
        assert not [
            n for n in after["nodes"] if n["kind"] == "channel" and "declared" not in n["origins"]
        ]
    alone = mh.doc(
        read_spans(
            m,
            [
                mh.span("a", "tools-svc", kind="PRODUCER", operation="send"),
                mh.span("b", "ledger-worker", trace="t2", kind="CONSUMER", operation="process"),
            ],
        )
    )
    mh.expect_edges(alone, {"edges": [], "new_nodes": [], "counts": {"no_destination": 2}})
    nameless = mh.doc(
        read_spans(
            m,
            [
                mh.span("a", None, kind="PRODUCER", operation="send"),
                mh.span(
                    "b",
                    "ledger-worker",
                    trace="t2",
                    kind="CONSUMER",
                    operation="process",
                    links=[["t1", "a"]],
                ),
            ],
        )
    )
    mh.expect_edges(
        nameless, {"edges": [], "new_nodes": [], "counts": {"no_destination": 1, "unnamed": 1}}
    )


# --- GR1.22, GR1.68, GR1.69, GR1.70 -------------------------------------------------------------------------------


def test_gr1_22_a_seen_name_is_never_placed_on_a_declared_node_it_merely_resembles() -> None:
    m = mh.mod_map("platform")
    by_partner = mh.doc(
        merged(
            m,
            mh.seen_edge(AG, "service:Tools-Svc", "calls", origin="partner", source="hub"),
            nodes=[mh.seen_node("service", "Tools-Svc", origin="partner")],
        )
    )
    assert by_partner["counts"]["new_nodes"] == 1 and not [
        e for e in by_partner["edges"] if e["dependency"] == TS and e["relation"] == "calls"
    ]


def test_gr1_69_a_span_of_another_environment_makes_no_node_and_no_edge_and_the_counts_are_the_last_call_s() -> (
    None
):
    m = mh.mod_map("platform")
    staging = [
        mh.span("a", "tools-svc", kind="SERVER", environment="staging"),
        mh.span("b", "brand-new", parent="a", kind="SERVER", environment="staging"),
        mh.span(
            "c",
            "tools-svc",
            trace="t2",
            kind="PRODUCER",
            operation="send",
            destination="staging-events",
            environment="staging",
        ),
    ]
    first = read_spans(m, staging)
    mh.expect_edges(
        mh.doc(first),
        {
            "edges": [],
            "new_nodes": [],
            "counts": {"other_environment": 3, "unnamed": 0, "no_destination": 0},
        },
    )
    assert mh.doc(first)["edges"] == mh.doc(m)["edges"]
    second = read_spans(
        first,
        [
            mh.span("a", "support-flow", kind="SERVER", environment=None),
            mh.span("b", "tools-svc", parent="a", kind="SERVER", environment=None),
            mh.span("c", None, parent="b"),
        ],
    )
    mh.expect_edges(
        mh.doc(second),
        {
            "edges": [[AG, TS, "calls", False, False]],
            "counts": {"other_environment": 0, "unnamed": 1},
        },
    )


def test_gr1_70_a_service_name_and_a_destination_that_is_not_an_identifier_is_hashed_and_counted() -> (
    None
):
    m = mh.mod_map("platform")
    after = mh.doc(
        read_spans(
            m,
            [
                mh.span(
                    "a",
                    "audit worker",
                    kind="PRODUCER",
                    operation="send",
                    destination="refund events eu",
                )
            ],
        )
    )
    audit, queue = AFTER["hashed"]["audit worker"], "channel:" + ref.hashed("refund events eu")
    mh.expect_edges(
        after, {"edges": [[queue, audit, "fed_by", False, False]], "new_nodes": [audit, queue]}
    )
    assert after["counts"]["hashed_names"] == 2 and after["counts"]["new_nodes"] == 2


# --- GR1.18: merge ----------------------------------------------------------------------------------------------------


def test_gr1_18_an_edge_stated_by_two_origins_is_one_edge_with_both() -> None:
    m = mh.mod_map("platform")
    after = merged(
        m,
        mh.seen_edge(TS, RT, "calls", count=4, first=T1, last=T2),
        mh.seen_edge(TS, RT, "calls", origin="partner", source="hub", count=2, first=T2, last=T3),
    )
    assert len(mh.doc(after)["edges"]) == len(mh.doc(m)["edges"])
    assert [(o["origin"], o["source"], o["count"]) for o in origins(after, TS, RT, "calls")] == [
        ("declared", "setup", None),
        ("partner", "hub", 2),
        ("trace", "trace", 4),
    ]


def test_gr1_18_the_same_origin_and_source_stated_twice_combine_earlier_later_larger_and_a_mark_only_if_both() -> (
    None
):
    m = mh.mod_map("platform")
    a = mh.seen_edge(AG, TS, "calls", count=4, first=T2, last=T2, by_caller=True, bridged=True)
    b = mh.seen_edge(AG, TS, "calls", count=9, first=T1, last=T3, by_caller=True, bridged=False)
    for order in ((a, b), (b, a)):
        (o,) = origins(merged(merged(m, order[0]), order[1]), AG, TS, "calls")
        assert (
            o["first_seen"],
            o["last_seen"],
            o["count"],
            o["named_by_caller"],
            o["through_unnamed"],
        ) == (T1, T3, 9, True, False)
    (once,) = origins(merged(m, a, b), AG, TS, "calls")
    assert (
        once["first_seen"],
        once["last_seen"],
        once["count"],
        once["named_by_caller"],
        once["through_unnamed"],
    ) == (T1, T3, 9, True, False)
    (later,) = origins(
        merged(
            merged(m, a),
            mh.seen_edge(AG, TS, "calls", count=1, first=T3, last=T3, by_caller=True, bridged=True),
        ),
        AG,
        TS,
        "calls",
    )
    assert (later["first_seen"], later["last_seen"], later["count"], later["through_unnamed"]) == (
        T2,
        T3,
        4,
        True,
    )  # a second batch moves last_seen forward


def test_gr1_18_a_second_batch_of_spans_from_one_source_moves_last_seen_forward() -> None:
    m = mh.mod_map("platform")
    batch = lambda when: [
        mh.span("a", "support-flow", kind="SERVER", at=when),
        mh.span("b", "tools-svc", parent="a", kind="SERVER", at=when),
    ]  # noqa: E731
    (o,) = origins(read_spans(read_spans(m, batch(T1)), batch(T3)), AG, TS, "calls")
    assert (o["first_seen"], o["last_seen"]) == (T1, T3)
    (back,) = origins(read_spans(read_spans(m, batch(T3)), batch(T1)), AG, TS, "calls")
    assert (back["first_seen"], back["last_seen"]) == (T1, T3)


def test_gr1_18_merge_is_idempotent_and_commutative() -> None:
    mod, m = M(), mh.mod_map("platform")
    a = [
        mh.seen_edge(AG, TS, "calls", count=3, first=T1, last=T2),
        mh.seen_edge(TS, "service:tax-api", "calls", by_caller=True),
    ]
    b = [
        mh.seen_edge(AG, TS, "calls", origin="partner", source="hub", count=1, first=T3, last=T3),
        mh.seen_edge("channel:q", TS, "fed_by", origin="partner", source="hub"),
    ]
    nodes_a, nodes_b = (
        [mh.seen_node("service", "tax-api")],
        [mh.seen_node("channel", "q", origin="partner")],
    )
    once = merged(m, *a, nodes=nodes_a)
    assert merged(once, *a, nodes=nodes_a) == once and mod.to_json(
        merged(once, *a, nodes=nodes_a)
    ) == mod.to_json(once)
    ab, ba = (
        merged(merged(m, *a, nodes=nodes_a), *b, nodes=nodes_b),
        merged(merged(m, *b, nodes=nodes_b), *a, nodes=nodes_a),
    )
    assert ab == ba and mod.to_json(ab) == mod.to_json(ba)
    together = merged(m, *a, *b, nodes=[*nodes_a, *nodes_b])
    assert mod.to_json(together) == mod.to_json(ab)


def test_gr1_18_a_trace_or_partner_origin_never_changes_a_declared_origin() -> None:
    m = mh.mod_map("platform")
    before = [o for o in origins(m, TS, RT, "calls") if o["origin"] == "declared"]
    after = merged(
        m,
        mh.seen_edge(TS, RT, "calls", count=7, first=T1, last=T3, by_caller=True, bridged=True),
        mh.seen_edge(TS, RT, "calls", origin="partner", source="setup", count=1),
    )  # a partner that calls itself "setup" is another origin
    assert [o for o in origins(after, TS, RT, "calls") if o["origin"] == "declared"] == before
    assert before[0]["cited_count"] == 2 and len(before[0]["cited"]) == 2
    spans_after = read_spans(m, SPANS)
    assert [o for o in origins(spans_after, TS, RT, "calls") if o["origin"] == "declared"] == before


def test_gr1_18_merge_refuses_a_declared_edge_or_node_an_end_that_is_no_node_and_a_pair_the_table_does_not_allow() -> (
    None
):
    m, d = mh.mod_map("platform"), mh.doc(mh.mod_map("platform"))
    declared_edge = next(e for e in d["edges"] if e["relation"] == "calls")
    declared_node = next(n for n in d["nodes"] if n["id"] == RT)
    with pytest.raises(mh.invalid()):
        merged(m, declared_edge)
    with pytest.raises(mh.invalid()):
        merged(m, nodes=[{**declared_node, "id": "service:other", "name": "other"}])
    with pytest.raises(mh.invalid()):
        merged(m, mh.seen_edge(TS, "service:nobody", "calls"))
    merged(
        m, mh.seen_edge(TS, "service:nobody", "calls"), nodes=[mh.seen_node("service", "nobody")]
    )
    for dependent, dependency, relation in (
        (TS, "channel:refund-events", "calls"),
        ("scenario:refund", TS, "calls"),
        (TS, "scenario:refund", "calls"),
        ("tool:refund_quote", "job:rates-sync", "served_by"),
        (RT, "service:orders", "uses"),
        ("channel:refund-events", RT, "consumes"),
    ):
        with pytest.raises(mh.invalid()):
            merged(m, mh.seen_edge(dependent, dependency, relation))


#: The table of allowed pairs again, by hand, for merge: relation -> the dependent kinds and the dependency kinds of each row.
ROWS = [
    ("served_by", ("tool",), ("agent", "service", "memory", "index")),
    ("served_by", ("prompt", "index", "memory", "model"), ("service",)),
    ("calls", ("agent", "service", "job"), ("agent", "service", "model", "memory", "index")),
    ("reads", ("agent", "service", "job"), ("prompt", "index", "memory")),
    ("consumes", ("agent", "service", "job"), ("channel",)),
    ("fed_by", ("channel",), ("agent", "service", "job")),
    ("fed_by", ("agent", "service", "memory", "index"), ("agent", "service", "job")),
    ("uses", ("agent", "service", "job", "shared"), ("shared",)),
]
ONE_OF = {
    "agent": "agent:shop",
    "service": "service:api",
    "job": "job:worker",
    "channel": "channel:events",
    "shared": "shared:lib",
    "memory": "memory:notes",
    "index": "index:docs",
    "model": "model:llm",
    "prompt": "prompt:greeting",
    "tool": "tool:lookup",
    "scenario": "scenario:s1",
}
#: A second node of each kind, seen and not declared, for the pairs of one kind with itself. A system has one agent.
SECOND = {
    "agent": None,
    "service": "service:api2",
    "job": "job:worker2",
    "channel": "channel:events2",
    "shared": "shared:lib2",
    "memory": "memory:notes2",
    "index": "index:docs2",
    "model": "model:llm2",
    "prompt": "prompt:greeting2",
    "tool": "tool:lookup2",
    "scenario": "scenario:s2",
}


@pytest.mark.parametrize("relation", ["served_by", "calls", "reads", "consumes", "fed_by", "uses"])
def test_gr1_15_merge_accepts_each_pair_of_kinds_in_the_documented_table_and_refuses_every_other(
    relation: str,
) -> None:
    decl = mh.read("bad/_good.toml")
    decl["scenarios"] = [{"id": "s1"}]
    m = M().from_setup(**mh.args_of(decl))
    extra = [
        mh.seen_node(*second.split(":", 1)) for second in SECOND.values() if second is not None
    ]
    allowed_pairs = {
        (a, b)
        for r, dependents, dependencies in ROWS
        if r == relation
        for a in dependents
        for b in dependencies
    }
    for a in ONE_OF:
        for b in ONE_OF:
            dependent, dependency = ONE_OF[a], ONE_OF[b]
            if a == b:
                if SECOND[a] is None:
                    continue
                dependency = SECOND[a]
            stated = mh.seen_edge(dependent, dependency, relation, origin="partner", source="hub")
            if (a, b) in allowed_pairs:
                assert any(
                    (e["dependent"], e["dependency"], e["relation"])
                    == (dependent, dependency, relation)
                    for e in mh.doc(merged(m, stated, nodes=extra))["edges"]
                )
            else:
                with pytest.raises(mh.invalid()):
                    merged(m, stated, nodes=extra)
    with pytest.raises(mh.invalid()):
        merged(
            m, mh.seen_edge("service:api", "service:api", "calls")
        )  # an edge from a node to itself


# --- GR1.23 -------------------------------------------------------------------------------------------------------------


def test_gr1_23_with_every_partner_origin_removed_the_map_and_every_walk_over_it_is_the_one_with_no_partner() -> (
    None
):
    mod, m = M(), mh.mod_map("platform")
    trace_only = merged(m, mh.seen_edge(AG, TS, "calls", count=3, first=T1, last=T2))
    with_partner = merged(
        trace_only,
        mh.seen_edge(AG, TS, "calls", origin="partner", source="hub", count=5, first=T1, last=T3),
        mh.seen_edge(RT, "service:fx", "calls", origin="partner", source="hub"),
        mh.seen_edge(AG, "service:orders", "calls", origin="partner", source="datadog"),
        nodes=[mh.seen_node("service", "fx", origin="partner")],
    )
    stripped = mod.from_json(ref.text_of(mh.without_partner(mh.doc(with_partner))))
    mh.same(mh.doc(stripped), mh.doc(trace_only))
    for case in mh.read("platform/walks.json"):
        if "declaration" in case or "touched" in case:
            continue
        a, b = mh.doc(mh.mod_walk(stripped, case)), mh.doc(mh.mod_walk(trace_only, case))
        assert {**a, "id": "", "map": ""} == {**b, "id": "", "map": ""}
    changed = mh.doc(
        mh.mod_walk(with_partner, mh.read("platform/walks.json")[5])
    )  # walk F: with the partner's edge the agent is downstream of orders
    assert "agent:support-flow" in [d["node"] for d in changed["downstream"]]


@gen.examples(100)
@given(gen.worlds())
def test_gr1_18_merge_gives_what_the_reference_gives_and_is_commutative_and_idempotent_on_generated_evidence(
    world: dict[str, Any],
) -> None:
    mod = M()
    m = gen.mod_built(world, "setup")
    before, built = m, m
    for batch in world["batches"]:
        edges, nodes = (
            [mh.edge_obj(e) for e in batch["edges"]],
            [mh.node_obj(n) for n in batch["nodes"]],
        )
        after = mod.merge(built, edges=edges, nodes=nodes)
        mh.same(mh.doc(after), ref.merge(mh.doc(built), edges=batch["edges"], nodes=batch["nodes"]))
        assert mod.to_json(mod.merge(after, edges=edges, nodes=nodes)) == mod.to_json(after)
        built = after
    backwards = before
    for batch in reversed(world["batches"]):
        backwards = mod.merge(
            backwards,
            edges=[mh.edge_obj(e) for e in batch["edges"]],
            nodes=[mh.node_obj(n) for n in batch["nodes"]],
        )
    mh.same(mh.doc(backwards), mh.doc(built))


@gen.examples(150)
@given(gen.worlds())
def test_gr1_19_to_22_edges_from_spans_gives_what_the_reference_gives_on_generated_batches(
    world: dict[str, Any],
) -> None:
    mod = M()
    m = gen.mod_built(world, "merged")
    spans = world["spans"] or [mh.span("only", "x0")]
    after = mod.edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
    )
    mh.same(
        mh.doc(after),
        ref.edges_from_spans(
            mh.doc(m), spans=[mh.span_ref(s) for s in spans], origin="trace", source="trace"
        ),
    )
    again = mod.edges_from_spans(
        after, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
    )
    assert mod.to_json(again) == mod.to_json(after)  # the same batch twice gives the same map
    turned = mod.edges_from_spans(
        m, spans=[mh.span_obj(s) for s in reversed(spans)], origin="trace", source="trace"
    )
    assert mod.to_json(turned) == mod.to_json(after)  # whatever order the spans come in
    assert not any(e["dependent"] == e["dependency"] for e in mh.doc(after)["edges"])
