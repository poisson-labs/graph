"""Edges from spans: one batch gives one map in every Python process and in every order given.

Two spans that share a trace id, a span id and a start time and differ elsewhere are ordered by
every field, and a field that is missing sorts after one that is given, so the span that says
more is the one kept.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from poisson_graph._map_objects import SpanFacts
from tests import map_reference as ref
from tests.map_helpers import same
from tests.public_form_helpers import T1, doc, full_map, span

ROOT = Path(__file__).parent.parent
SEEDS = range(8)

_FIELDS = (
    "trace_id",
    "span_id",
    "parent_id",
    "service",
    "namespace",
    "environment",
    "span_kind",
    "remote_service",
    "destination",
    "operation",
    "at",
)  # fmt: skip


def _parents() -> list[SpanFacts]:
    """Two spans a tied span may hang from or link to, in two services."""
    return [
        span(span_id="pa", service="bot", span_kind="SERVER"),
        span(span_id="pb", service="ledger", span_kind="SERVER"),
    ]


def _producers() -> list[SpanFacts]:
    return [
        span(span_id="pa", service="bot", span_kind="PRODUCER"),
        span(span_id="pb", service="ledger", span_kind="PRODUCER"),
    ]


#: Two spans of one trace id, span id and start time that differ in one field, each given.
TIES: dict[str, list[SpanFacts]] = {
    "parent_id": [
        *_parents(),
        span(span_kind="SERVER", parent_id="pa"),
        span(span_kind="SERVER", parent_id="pb"),
    ],
    "service": [
        span(service="api", remote_service="ledger"),
        span(service="bot", remote_service="ledger"),
    ],
    "namespace": [
        span(namespace="east", remote_service="ledger"),
        span(namespace="west", remote_service="ledger"),
    ],
    "environment": [
        span(environment="production", remote_service="ledger"),
        span(environment="staging", remote_service="payments"),
    ],
    "span_kind": [
        span(span_kind="CLIENT", remote_service="ledger"),
        span(span_kind="SERVER", remote_service="ledger"),
    ],
    "remote_service": [span(remote_service="ledger"), span(remote_service="payments")],
    "destination": [
        span(span_kind="PRODUCER", destination="orders", operation="send"),
        span(span_kind="PRODUCER", destination="refunds", operation="send"),
    ],
    "operation": [
        span(span_kind="PRODUCER", destination="orders", operation="send"),
        span(span_kind="PRODUCER", destination="orders", operation="receive"),
    ],
    "links": [
        *_producers(),
        span(span_kind="CONSUMER", links=(("t1", "pa"),)),
        span(span_kind="CONSUMER", links=(("t1", "pb"),)),
    ],
}

#: A span with one field given, and the same span with that field missing; then the given span
#: alone, which is the map the batch must give.
MISSING: dict[str, tuple[list[SpanFacts], list[SpanFacts]]] = {
    "parent_id": (
        [*_parents(), span(span_kind="SERVER", parent_id="pb"), span(span_kind="SERVER")],
        [*_parents(), span(span_kind="SERVER", parent_id="pb")],
    ),
    "service": (
        [span(service="bot", remote_service="ledger"), span(service=None, remote_service="ledger")],
        [span(service="bot", remote_service="ledger")],
    ),
    "namespace": (
        [span(namespace="east", remote_service="ledger"), span(remote_service="ledger")],
        [span(namespace="east", remote_service="ledger")],
    ),
    "environment": (
        [span(environment="production", remote_service="ledger"), span(environment=None)],
        [span(environment="production", remote_service="ledger")],
    ),
    "span_kind": (
        [
            span(span_kind="CLIENT", remote_service="ledger"),
            span(span_kind=None, remote_service="ledger"),
        ],
        [span(span_kind="CLIENT", remote_service="ledger")],
    ),
    "remote_service": (
        [span(remote_service="ledger"), span(remote_service=None)],
        [span(remote_service="ledger")],
    ),
    "destination": (
        [
            span(span_kind="PRODUCER", destination="orders", operation="send"),
            span(span_kind="PRODUCER", destination=None, operation="send"),
        ],
        [span(span_kind="PRODUCER", destination="orders", operation="send")],
    ),
    "operation": (
        [
            span(span_kind="PRODUCER", destination="orders", operation="receive"),
            span(span_kind="PRODUCER", destination="orders", operation=None),
        ],
        [span(span_kind="PRODUCER", destination="orders", operation="receive")],
    ),
    "links": (
        [
            *_producers(),
            span(span_kind="CONSUMER", links=(("t1", "pb"),)),
            span(span_kind="CONSUMER"),
        ],
        [*_producers(), span(span_kind="CONSUMER", links=(("t1", "pb"),))],
    ),
}

#: Batches with no tie: an exact duplicate, and two spans of one id whose times differ.
CONTROLS: dict[str, list[SpanFacts]] = {
    "exact-duplicate": [span(remote_service="ledger"), span(remote_service="ledger")],
    "another-time": [
        span(remote_service="ledger"),
        span(remote_service="payments", at=T1.replace(second=1)),
    ],
}


def batches() -> dict[str, list[SpanFacts]]:
    """Every batch these tests read, by name."""
    out = {f"tie:{name}": spans for name, spans in TIES.items()}
    out |= {f"missing:{name}": both for name, (both, _) in MISSING.items()}
    out |= {f"alone:{name}": alone for name, (_, alone) in MISSING.items()}
    return out | {f"control:{name}": spans for name, spans in CONTROLS.items()}


def map_text(spans: list[SpanFacts]) -> str:
    return sysmap.to_json(
        sysmap.edges_from_spans(full_map(), spans=spans, origin="trace", source="trace")
    )


_SCRIPT = """
import json
from tests.test_span_order import batches, map_text
print(json.dumps({
    name: [map_text(spans), map_text(spans[::-1])] for name, spans in batches().items()
}))
"""


def _in_a_process(seed: int) -> dict[str, list[str]]:
    said = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=ROOT,
        env={**os.environ, "PYTHONHASHSEED": str(seed)},
        capture_output=True,
        text=True,
        check=True,
    )
    result: dict[str, list[str]] = json.loads(said.stdout)
    return result


_SEEN: dict[str, set[str]] = {}


def _maps(name: str) -> set[str]:
    """The maps one batch gave, in both orders, in eight Python processes of different hash seeds."""
    if not _SEEN:
        for seed in SEEDS:
            for case, texts in _in_a_process(seed).items():
                _SEEN.setdefault(case, set()).update(texts)
    return _SEEN[name]


@pytest.mark.parametrize("field", sorted(TIES))
def test_two_spans_tied_but_for_one_field_give_one_map_in_every_process_and_order(
    field: str,
) -> None:
    maps = _maps(f"tie:{field}")
    assert len(maps) == 1, f"the same batch gave {len(maps)} maps"


@pytest.mark.parametrize("field", sorted(MISSING))
def test_of_two_tied_spans_the_one_that_gives_a_field_is_kept(field: str) -> None:
    maps = _maps(f"missing:{field}")
    assert maps == _maps(f"alone:{field}"), "the span with the field missing was kept"


@pytest.mark.parametrize("case", sorted(CONTROLS))
def test_spans_that_do_not_tie_give_one_map_in_every_process(case: str) -> None:
    assert len(_maps(f"control:{case}")) == 1


@pytest.mark.parametrize("case", ["remote_service", "service", "operation"])
def test_two_spans_of_one_id_and_time_give_one_map_in_this_process_either_way(case: str) -> None:
    spans = TIES[case]
    assert map_text(spans) == map_text(spans[::-1])


def _facts(s: SpanFacts) -> dict[str, Any]:
    return {name: getattr(s, name) for name in _FIELDS} | {"links": [list(x) for x in s.links]}


@pytest.mark.parametrize("name", sorted(batches()))
def test_every_batch_gives_the_map_the_reference_gives(name: str) -> None:
    spans = batches()[name]
    m = full_map()
    after = sysmap.edges_from_spans(m, spans=spans, origin="trace", source="trace")
    for order in (spans, spans[::-1]):
        want = ref.edges_from_spans(
            doc(m), spans=[_facts(s) for s in order], origin="trace", source="trace"
        )
        same(doc(after), want)


def test_a_span_of_another_environment_given_twice_is_counted_as_the_reference_counts_it() -> None:
    m = full_map()
    elsewhere = span(environment="staging", remote_service="ledger")
    after = sysmap.edges_from_spans(m, spans=[elsewhere, elsewhere], origin="trace", source="trace")
    want = ref.edges_from_spans(
        doc(m), spans=[_facts(elsewhere), _facts(elsewhere)], origin="trace", source="trace"
    )
    assert after.counts.other_environment == want["counts"]["other_environment"] == 1


def test_two_spans_of_another_environment_with_one_id_are_each_counted() -> None:
    m = full_map()
    pair = [
        span(environment="staging", remote_service="ledger"),
        span(environment="staging", remote_service="payments"),
    ]
    after = sysmap.edges_from_spans(m, spans=pair, origin="trace", source="trace")
    want = ref.edges_from_spans(
        doc(m), spans=[_facts(s) for s in pair], origin="trace", source="trace"
    )
    assert after.counts.other_environment == want["counts"]["other_environment"] == 2


def test_a_span_of_this_environment_given_twice_is_counted_once_by_both() -> None:
    m = full_map()
    lone = span(remote_service=None)
    after = sysmap.edges_from_spans(m, spans=[lone, lone], origin="trace", source="trace")
    want = ref.edges_from_spans(
        doc(m), spans=[_facts(lone), _facts(lone)], origin="trace", source="trace"
    )
    assert after.counts.unnamed_remote == want["counts"]["unnamed_remote"] == 1
