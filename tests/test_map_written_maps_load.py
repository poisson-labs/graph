"""Every map and walk this package makes loads again with the id it was written with.

The objects refuse what is built wrong, and nothing the package builds is: these properties run
its own builders, stage by stage, in the full and the public form.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

import poisson_graph.map as sysmap
from tests import map_helpers as mh
from tests import map_strategies as gen
from tests.public_form_helpers import full_map

STAGES = ("setup", "merged", "spans", "layer", "stale")


def _loads(x: Any) -> None:
    text = sysmap.to_json(x)
    read = sysmap.from_json(text)
    assert read == x
    assert read.id == x.id == mh.own_id(text)
    assert sysmap.to_json(read) == text


@gen.examples(120)
@given(gen.worlds())
def test_the_map_of_every_builder_and_its_public_form_load_with_the_same_id(
    world: dict[str, Any],
) -> None:
    for stage in STAGES:
        m = gen.mod_built(world, stage)
        _loads(m)
        _loads(sysmap.public_map(m))
        assert sum(1 for n in m.nodes if n.kind == "agent") == 1


@gen.examples(80)
@given(gen.worlds())
def test_the_walk_of_a_built_map_and_its_public_form_load_with_the_same_id(
    world: dict[str, Any],
) -> None:
    m = gen.mod_built(world)
    w = gen.mod_walk(m, world)
    _loads(w)
    _loads(sysmap.public_walk(w, m=m))


@gen.examples(80)
@given(gen.worlds())
def test_watched_paths_builds_its_entries_for_every_built_map(world: dict[str, Any]) -> None:
    for entry in sysmap.watched_paths(gen.mod_built(world)):
        assert not (entry.whole and entry.paths)


times = st.datetimes(datetime(2026, 1, 1), datetime(2026, 12, 31), timezones=st.just(UTC))


@gen.examples(150)
@given(st.lists(st.lists(times, min_size=1, max_size=4), min_size=1, max_size=5))
def test_batches_of_spans_at_any_times_combine_into_an_origin_that_loads(
    batches: list[list[datetime]],
) -> None:
    m = full_map()
    for number, moments in enumerate(batches):
        spans = [
            mh.span_obj(
                mh.span(
                    f"s{i}",
                    "api",
                    trace=f"t{number}",
                    kind="CLIENT",
                    remote="far",
                    at=at.isoformat(),
                )
            )
            for i, at in enumerate(moments)
        ]
        m = sysmap.edges_from_spans(m, spans=spans, origin="trace", source="trace")
    (seen,) = [o for e in m.edges for o in e.origins if o.origin == "trace"]
    every = [at for moments in batches for at in moments]
    assert (seen.first_seen, seen.last_seen) == (min(every), max(every))
    _loads(m)


@gen.examples(150)
@given(st.lists(st.tuples(times, st.sets(st.sampled_from(["lookup", "ghost"]))), max_size=12))
def test_a_layer_of_any_runs_has_a_row_that_loads(runs: list[tuple[datetime, set[str]]]) -> None:
    m = full_map()
    given_runs = [
        sysmap.run_reach(m, scenario="refund", at=at, tools=sorted(tools)) for at, tools in runs
    ]
    layered = sysmap.layer(m, runs=given_runs, observes=["tool"])
    assert sum(row.runs for row in layered.rows) == len(runs)
    _loads(layered)
    _loads(sysmap.public_map(layered))
