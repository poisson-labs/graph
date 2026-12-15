"""The trace source and its detector: CS2.4, CS2.32 to CS2.36, their objects, the
event id and what each change carries.

`detect` is a pure function of the observations it is given. `TraceSource` loads and
describes itself, and every poll of it is an instrument error until Trace keeps the facts it reads
(CS2.35).
"""

from __future__ import annotations

import builtins
import dataclasses
import datetime as dt
import io
import os
import random
import sys
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own2_cases as cases2
from tests import own2_helpers as o2
from tests import own2_reference as ref2
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own2_helpers import model_obs, svc_obs
from tests.own_helpers import at
from tests.test_cs2_load import _NoEnvironment


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def run(case: cases2.TraceCase) -> Any:
    return o2.detect(case.observations, **case.settings)


# --- the hand-written cases ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(cases2.TRACE_CASES))
def test_cs2_detect_gives_what_each_hand_written_case_states(name: str) -> None:
    case = cases2.TRACE_CASES[name]()
    got = o2.found(run(case))
    assert list(got.rows) == ref2.ordered(case.rows)
    assert (got.unnamed, got.unversioned, got.no_environment) == (
        case.unnamed,
        case.unversioned,
        case.no_environment,
    )


def test_cs2_detect_s_changes_are_in_cs1_s_order_and_each_carries_one_approximate_otel_sighting() -> (
    None
):
    result = run(cases2.labels())
    assert isinstance(result.changes, tuple) and len(result.changes) == 3
    assert list(result.changes) == sorted(result.changes, key=lambda c: (c.effective_at, c.key))
    for change in result.changes:
        assert isinstance(change, pu.Change) and len(change.sightings) == 1
        s = change.sightings[0]
        assert (s.source, s.precision, s.evidence) == ("otel", "approximate", None)
        assert change.scope == pu.Scope(fraction=1.0, random=None)
        assert pu.from_json(pu.to_json(change)) == change


# --- CS2.4 ------------------------------------------------------------------------------------------------


def test_cs2_04_a_model_change_is_the_response_model_moving_under_an_unchanged_request_model() -> (
    None
):
    (change,) = run(cases2.response_model()).changes
    assert (change.kind, change.service, change.environment) == ("model", "gpt-4o", "production")
    assert (change.before, change.after) == ("gpt-4o-2024-08-06", "gpt-4o-2024-11-20")
    assert change.effective_at == at(4)


def test_cs2_04_a_change_of_request_model_reports_nothing() -> None:
    assert run(cases2.request_model()).changes == ()
    # One span asks for gpt-a and is answered by snap-1, the next asks for gpt-b and is answered by snap-2.
    flipping = [
        model_obs(n, "gpt-a" if n % 2 == 0 else "gpt-b", "snap-1" if n % 2 == 0 else "snap-2")
        for n in range(8)
    ]
    assert o2.detect(flipping, settle=1).changes == ()


def test_cs2_04_a_request_model_always_answered_by_one_response_model_reports_nothing() -> None:
    same = [
        model_obs(n, "gpt-4o", "gpt-4o-2024-08-06", environment=("production", "staging")[n % 2])
        for n in range(10)
    ]
    assert o2.detect(same, settle=1).changes == ()


def test_cs2_04_a_service_s_version_and_a_model_on_one_span_are_two_nodes() -> None:
    obs = [
        svc_obs(n, "pricing", v, request_model="gpt-4o", response_model=r)
        for n, (v, r) in enumerate([("v1", "snap-a"), ("v2", "snap-a"), ("v2", "snap-b")])
    ]
    got = {
        (c.kind, c.service, c.before, c.after, c.effective_at)
        for c in o2.detect(obs, settle=1).changes
    }
    assert got == {
        ("code_deploy", "pricing", "v1", "v2", at(1)),
        ("model", "gpt-4o", "snap-a", "snap-b", at(2)),
    }


# --- CS2.32 -------------------------------------------------------------------------------------------------


def test_cs2_32_a_model_alias_that_flips_back_and_forth_is_three_events_and_join_keeps_three_sightings() -> (
    None
):
    changes = run(cases2.alias()).changes
    assert [(c.before, c.after) for c in changes] == [
        ("snap-x", "snap-y"),
        ("snap-y", "snap-x"),
        ("snap-x", "snap-y"),
    ]
    assert len({c.sightings[0].id for c in changes}) == 3
    assert changes[0].key == changes[2].key != changes[1].key
    joined = pu.join(changes)
    assert sum(len(c.sightings) for c in joined.changes) == 3 and len(joined.changes) == 2
    to_y = [c for c in joined.changes if c.after == "snap-y"][0]
    assert [s.effective_at for s in to_y.sightings] == [at(2), at(6)]


def test_cs2_32_a_flip_shorter_than_settle_gives_no_change_and_every_interleaved_span_of_a_canary_is_not_a_flip() -> (
    None
):
    assert run(cases2.short_flips()).changes == ()
    (only,) = run(cases2.canary()).changes
    assert (only.before, only.after, only.effective_at) == ("v1", "v2", at(6))


def test_cs2_32_with_settle_1_every_flip_is_a_change() -> None:
    assert [(c.before, c.after) for c in run(cases2.every_flip()).changes] == [
        ("snap-x", "snap-y"),
        ("snap-y", "snap-x"),
        ("snap-x", "snap-y"),
    ]


@pytest.mark.parametrize("settle", [1, 2, 3, 4])
def test_cs2_32_a_version_is_established_once_it_holds_for_settle_observations_in_a_row(
    settle: int,
) -> None:
    for held in range(1, 6):
        obs = (
            [svc_obs(0, "pricing", "v1")]
            + [svc_obs(1 + n, "pricing", "v2") for n in range(held)]
            + [svc_obs(9, "pricing", "v1")]
        )
        changes = o2.detect(obs, settle=settle).changes
        if held >= settle:
            assert [(c.before, c.after, c.effective_at) for c in changes] == [
                ("v1", "v2", at(1)),
                *([("v2", "v1", at(9))] if settle == 1 else []),
            ]
        else:
            assert changes == (), "the run ended before it reached settle"


def test_cs2_32_a_third_version_ends_a_run_and_starts_its_own() -> None:
    obs = [svc_obs(n, "pricing", v) for n, v in enumerate(["v1", "v2", "v3", "v3", "v2", "v2"])]
    assert [(c.before, c.after, c.effective_at) for c in o2.detect(obs, settle=2).changes] == [
        ("v1", "v3", at(2)),
        ("v3", "v2", at(4)),
    ]


# --- CS2.33 -------------------------------------------------------------------------------------------------


def test_cs2_33_a_span_with_no_service_name_is_counted_given_to_no_node_and_changes_no_other_result() -> (
    None
):
    case = cases2.nameless()
    with_them = run(case)
    named = [o for o in case.observations if not ref2.nameless(o.service_name)]
    without = o2.detect(named, **case.settings)
    assert with_them.changes == without.changes, "the same changes, ids and all"
    assert with_them.unnamed == 7 and without.unnamed == 0
    assert all(c.service == "pricing" for c in with_them.changes)


def test_cs2_33_nameless_spans_between_a_service_s_own_never_end_or_extend_its_run() -> None:
    named = [svc_obs(n, "pricing", v) for n, v in enumerate(["v1", "v2", "v2", "v1"])]
    nameless = [svc_obs(n + 0.5, None, "v2") for n in range(4)] + [
        svc_obs(n + 0.6, "unknown_service", "v1") for n in range(4)
    ]
    for settle in (1, 2, 3):
        assert (
            o2.detect(named + nameless, settle=settle).changes
            == o2.detect(named, settle=settle).changes
        )


# --- CS2.34 -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(cases2.TRACE_CASES))
def test_cs2_34_the_same_observations_in_any_order_of_arrival_give_the_same_result(
    name: str,
) -> None:
    case = cases2.TRACE_CASES[name]()
    first = run(case)
    chooser = random.Random(name)
    for _ in range(6):
        shuffled = list(case.observations)
        chooser.shuffle(shuffled)
        again = o2.detect(shuffled, **case.settings)
        assert (again.changes, again.unnamed, again.unversioned, again.no_environment) == (
            first.changes,
            first.unnamed,
            first.unversioned,
            first.no_environment,
        )


def test_cs2_34_observations_that_share_a_time_give_one_result_whatever_their_order() -> None:
    tied = [svc_obs(1, "pricing", v) for v in ("v2", "v3", "v2")] + [
        svc_obs(0, "pricing", "v1"),
        svc_obs(2, "pricing", "v3"),
    ]
    results = set()
    for seed in range(12):
        shuffled = list(tied)
        random.Random(seed).shuffle(shuffled)
        results.add(o2.detect(shuffled, settle=1).changes)
    assert len(results) == 1


def test_cs2_34_the_first_observation_of_a_node_reports_nothing() -> None:
    assert o2.detect([svc_obs(0, "pricing", "v7")], settle=1).changes == ()
    assert o2.detect([model_obs(0, "gpt-4o", "snap-1")], settle=1).changes == ()
    assert o2.detect([], settle=1).changes == ()


def test_cs2_34_detect_reads_no_clock_no_file_and_no_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = cases2.labels()
    expected = run(case)
    o2.OT()

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("detect reached outside its arguments")

    class NoClock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return refuse()

        @classmethod
        def utcnow(cls) -> Any:
            return refuse()

        @classmethod
        def today(cls) -> Any:
            return refuse()

    obs = o2.observations(case.observations)
    clocks = (
        "time",
        "time_ns",
        "monotonic",
        "monotonic_ns",
        "perf_counter",
        "perf_counter_ns",
        "localtime",
        "gmtime",
    )
    real_clocks = [getattr(time, name) for name in clocks]
    own_modules = [
        module
        for name, module in sorted(sys.modules.items())
        if name == o2.OTEL or name.startswith(o2.OTEL + ".")
    ]
    assert any(vars(module).get("detect") is not None for module in own_modules)
    with monkeypatch.context() as patched:
        for name in clocks:
            patched.setattr(time, name, refuse)
        patched.setattr(dt, "datetime", NoClock)
        # The names the detector's own modules bound when they were imported: a `datetime` or a
        # clock function taken by `from ... import` is not reached by patching the module it came from.
        for module in own_modules:
            for name, value in list(vars(module).items()):
                if value is datetime:
                    patched.setattr(module, name, NoClock)
                elif any(value is clock for clock in real_clocks):
                    patched.setattr(module, name, refuse)
        patched.setattr(builtins, "open", refuse)
        patched.setattr(io, "open", refuse)
        patched.setattr(os, "open", refuse)
        patched.setattr(os, "stat", refuse)
        patched.setattr(os, "listdir", refuse)
        patched.setattr(os, "scandir", refuse)
        patched.setattr(os, "getenv", refuse)
        patched.setattr(os, "environ", _NoEnvironment())
        got = o2.OT().detect(
            obs, **{"environment_when_missing": None, "only": "all", **case.settings}
        )
    assert got == expected


# --- CS2.35 -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "window", [(oh.SINCE, oh.UNTIL), (at(0), at(1)), (at(-10_000), at(10_000)), (at(5), at(5, 1))]
)
def test_cs2_35_every_poll_of_the_trace_source_is_an_instrument_error_never_an_empty_intake(
    window: Any,
) -> None:
    case = cases2.alias()
    loaded = o2.trace_source(case.observations, **case.settings)
    got = pu.run_poll(loaded, since=window[0], until=window[1])
    oh.assert_failed(got)
    assert got.refused == () and got.error.during == "poll"  # type: ignore[union-attr]
    empty = o2.trace_source([], settle=1)
    oh.assert_failed(pu.run_poll(empty, since=window[0], until=window[1]))


def test_cs2_35_the_trace_source_raises_from_poll_itself() -> None:
    loaded = o2.trace_source(cases2.alias().observations, settle=2)
    with pytest.raises(Exception) as raised:  # noqa: PT011 - any exception: CS1 makes it an instrument error
        loaded.source.poll(since=oh.SINCE, until=oh.UNTIL)
    assert not isinstance(raised.value, pu.Rejected)


# --- CS2.36 -------------------------------------------------------------------------------------------------


def test_cs2_36_a_service_change_offers_nothing_to_pin_and_a_model_change_offers_both_sides_as_snapshots() -> (
    None
):
    case = cases2.unversioned()
    loaded = o2.trace_source(case.observations, **case.settings)
    service, model = run(case).changes
    assert (service.kind, service.pinnable) == ("code_deploy", frozenset())
    assert (model.kind, model.pinnable) == ("model", ref.BOTH)
    assert pu.run_pin(loaded, change=model, side="before") == pu.Pin(
        side="before", kind="snapshot", ref="snap-a"
    )
    assert pu.run_pin(loaded, change=model, side="after") == pu.Pin(
        side="after", kind="snapshot", ref="snap-b"
    )
    for side in ("before", "after"):
        assert loaded.source.pin(change=service, side=side) is None
        with pytest.raises(ValueError):
            pu.run_pin(loaded, change=service, side=side)


def test_cs2_36_a_model_change_s_snapshot_is_the_version_the_change_carries_hashed_or_not() -> None:
    case = cases2.labels()
    loaded = o2.trace_source(case.observations, **case.settings)
    (model,) = [c for c in run(case).changes if c.kind == "model"]
    assert pu.run_pin(loaded, change=model, side="after") == pu.Pin(
        side="after", kind="snapshot", ref=cases2.sha("snap b")
    )


# --- the event id -----------------------------------------------------------------------------------------


def ids_of(obs: list[ref2.Obs], **settings: Any) -> list[str]:
    settings.setdefault("settle", 1)
    return [c.sightings[0].id for c in o2.detect(obs, **settings).changes]


def test_cs2_41_the_event_id_is_ob_and_16_hexadecimal_characters_and_never_the_version() -> None:
    for name, make in cases2.TRACE_CASES.items():
        for change in run(make()).changes:
            assert o2.ID.match(change.sightings[0].id), name
            assert change.sightings[0].id not in (change.after, change.before)


def test_the_event_id_is_the_same_for_the_same_event_whatever_else_is_observed() -> None:
    base = [svc_obs(0, "pricing", "v1"), svc_obs(1, "pricing", "v2")]
    noise = [
        svc_obs(0.5, "search", "s1"),
        svc_obs(2, "search", "s2"),
        model_obs(3, "gpt-4o", "a"),
        svc_obs(4, "pricing", "v3"),
    ]
    assert ids_of(base) == ids_of(base) == ids_of(base + noise)[:1]
    assert ids_of(base + noise)[:1] == [
        c.sightings[0].id for c in o2.detect(noise + base, settle=1).changes if c.after == "v2"
    ]


DIFFERENT = {
    "the-environment": (
        [svc_obs(0, "pricing", "v1", "staging"), svc_obs(1, "pricing", "v2", "staging")]
    ),
    "the-node-s-name": ([svc_obs(0, "search", "v1"), svc_obs(1, "search", "v2")]),
    "the-kind": ([model_obs(0, "pricing", "v1"), model_obs(1, "pricing", "v2")]),
    "before": ([svc_obs(0, "pricing", "v0"), svc_obs(1, "pricing", "v2")]),
    "after": ([svc_obs(0, "pricing", "v1"), svc_obs(1, "pricing", "v3")]),
    "the-run-s-first-time": (
        [
            svc_obs(0, "pricing", "v1"),
            ref2.Obs(
                at=at(1) + timedelta(seconds=1),
                environment="production",
                service_name="pricing",
                service_version="v2",
            ),
        ]
    ),
}


@pytest.mark.parametrize("part", sorted(DIFFERENT))
def test_the_event_id_differs_when_any_part_of_the_event_differs(part: str) -> None:
    base = ids_of([svc_obs(0, "pricing", "v1"), svc_obs(1, "pricing", "v2")])
    other = ids_of(DIFFERENT[part])
    assert len(base) == len(other) == 1 and base != other


def test_the_event_id_names_the_node_by_the_name_the_change_carries() -> None:
    obs = [svc_obs(0, "pricing-svc", "v1"), svc_obs(1, "pricing-svc", "v2")]
    mapped = o2.detect(obs, settle=1, names={"pricing-svc": "pricing"}).changes
    direct = o2.detect([svc_obs(0, "pricing", "v1"), svc_obs(1, "pricing", "v2")], settle=1).changes
    assert mapped == direct


# --- the objects ------------------------------------------------------------------------------------------


def test_observation_is_frozen_keyword_only_and_compares_by_value() -> None:
    Obs = o2.OT().Observation
    fields = (
        "at",
        "environment",
        "service_name",
        "service_version",
        "request_model",
        "response_model",
    )
    one = Obs(
        at=at(0),
        environment="production",
        service_name="pricing",
        service_version="v1",
        request_model=None,
        response_model=None,
    )
    if dataclasses.is_dataclass(Obs):
        assert tuple(f.name for f in dataclasses.fields(Obs)) == fields
    assert all(hasattr(one, name) for name in fields)
    same = Obs(
        at=at(0),
        environment="production",
        service_name="pricing",
        service_version="v1",
        request_model=None,
        response_model=None,
    )
    assert one == same and hash(one) == hash(same)
    with pytest.raises(h.FROZEN):
        one.service_version = "v2"  # type: ignore[misc]
    with pytest.raises(TypeError):
        Obs(at(0), "production", "pricing", "v1", None, None)


@pytest.mark.parametrize(
    "when",
    [
        datetime(2026, 11, 12, 14, 0),
        datetime(2026, 11, 12, 16, 0, tzinfo=timezone(timedelta(hours=2))),
    ],
    ids=["naive", "not-utc"],
)
def test_observation_refuses_a_time_that_is_not_utc(when: datetime) -> None:
    with pytest.raises((ValueError, TypeError)):
        o2.OT().Observation(
            at=when,
            environment=None,
            service_name="pricing",
            service_version="v1",
            request_model=None,
            response_model=None,
        )


def test_detected_is_frozen_and_holds_the_changes_and_the_three_counts() -> None:
    result = run(cases2.nameless())
    assert isinstance(result, o2.OT().Detected)
    assert (result.unnamed, result.unversioned, result.no_environment) == (7, 0, 0)
    assert all(
        isinstance(n, int) and not isinstance(n, bool)
        for n in (result.unnamed, result.unversioned, result.no_environment)
    )
    with pytest.raises(h.FROZEN):
        result.unnamed = 0  # type: ignore[misc]


def test_detect_takes_any_iterable_of_observations_once() -> None:
    case = cases2.alias()
    made = o2.observations(case.observations)
    expected = o2.OT().detect(made, settle=2, environment_when_missing=None, only="all")
    assert (
        o2.OT().detect(iter(made), settle=2, environment_when_missing=None, only="all") == expected
    )
    assert (
        o2.OT().detect(tuple(made), settle=2, environment_when_missing=None, only="all", names=None)
        == expected
    )


def test_the_times_of_observations_are_kept_to_the_microsecond() -> None:
    first = at(1) + timedelta(microseconds=250)
    obs = [
        svc_obs(0, "pricing", "v1"),
        ref2.Obs(at=first, environment="production", service_name="pricing", service_version="v2"),
    ]
    (change,) = o2.detect(obs, settle=1).changes
    assert change.effective_at == first and change.effective_at.tzinfo is not None
    assert change.effective_at.astimezone(UTC) == first
