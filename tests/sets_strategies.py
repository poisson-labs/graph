"""Generated change histories for the property tests of change sets (CS4.1, CS4.21, CS4.27,
CS4.39, CS4.40, CS4.41, CS4.46, CS4.47, CS4.54).

There are a few nodes, versions from a small pool so chains, repeats and returns to an earlier
version are common, times from a coarse grid so ties are common, all three precisions, and
`before` of `None` on some. Four kinds of history are here by construction as well as by chance
(`tests/test_cs4_properties.py` checks they occur):

- ties on time: precise times are drawn from a five-minute grid;
- a rollback and a re-apply inside one set: the pool has four versions, and a version reported
  twice is two events with their own ids, so it comes back as two steps;
- supersede chains across sources: each report's source is drawn, and `chained()` builds one
  version after another from different sources;
- approximate changes straddling a close: approximate times are drawn off the grid, near every
  minute a quiet period can end on.

A late sighting of a change in a set already built is not generated here: the CS4.40 and CS4.41
tests of `tests/test_cs4_properties.py` add one to a generated history themselves.

Every event has its own id, so `join` never folds two events into one sighting. Approximate times
carry a seconds part drawn per change, so two approximate changes of one node rarely share a time.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from hypothesis import strategies as st

from tests import sets_helpers as sh

NODES = [sh.PRICING, sh.SEARCH, sh.PRICING_CONFIG]
VERSIONS = ["v0", "v1", "v2", "v3"]
SOURCES = ["git", "hub", "otel", "deploy"]
GRID = list(range(-20, 95, 5))  # minutes from 14:00; the first before point is at 0
WIDTH = timedelta(minutes=4)  # under half the quiet period, so no uncertainty crosses a whole set


def _sightings_of(
    draw: Any, index: int, minute: int, approximate: bool
) -> list[tuple[str, str, datetime, str]]:
    """One or two sources reporting one event: (source, id, time, precision)."""
    first = draw(st.sampled_from(SOURCES))
    out = []
    if approximate:
        offset = draw(st.integers(min_value=-270, max_value=270))
        out.append((first, f"{first}-e{index}", sh.at(minute, offset), "approximate"))
    else:
        out.append(
            (first, f"{first}-e{index}", sh.at(minute), draw(st.sampled_from(["exact", "minute"])))
        )
    if draw(st.integers(min_value=0, max_value=3)) == 0:
        second = draw(st.sampled_from([s for s in SOURCES if s != first]))
        if approximate:
            when, precision = out[0][2], "approximate"
        else:
            skew = draw(
                st.sampled_from([0, 0, 0, 5])
            )  # mostly the same instant; sometimes a source's skew
            when, precision = (
                sh.at(minute + skew),
                draw(st.sampled_from(["exact", "minute", "approximate"])),
            )
        out.append((second, f"{second}-e{index}", when, precision))
    return out


@st.composite
def event(draw: Any, index: int) -> list[Any]:
    """One thing that moved, as each source that saw it reported it: one CS1 change per report."""
    node = draw(st.sampled_from(NODES))
    after = draw(st.sampled_from(VERSIONS))
    before = draw(st.sampled_from([None, *[v for v in VERSIONS if v != after]]))
    approximate = draw(st.integers(min_value=0, max_value=3)) == 0
    minute = draw(st.sampled_from(GRID))
    env = draw(st.sampled_from([sh.ENV] * 6 + ["staging"]))
    sides = set(draw(st.sets(st.sampled_from(["before", "after"]))))
    if before is None:
        sides.discard("before")
    reports = []
    for source, event_id, when, precision in _sightings_of(draw, index, minute, approximate):
        reports.append(
            sh.h.change(
                service=node[0],
                kind=node[1],
                environment=env,
                before=before,
                after=after,
                pinnable=sides,
                source=source,
                id=event_id,
                when=when,
                precision=precision,
            )
        )
    return reports


@st.composite
def chained(draw: Any, start: int) -> list[Any]:
    """A run of versions one after another on one node, each reported by a different source:
    a supersede chain across sources, sometimes returning to a version it left."""
    node = draw(st.sampled_from(NODES))
    length = draw(st.integers(min_value=2, max_value=4))
    versions = [draw(st.sampled_from(VERSIONS))]
    for _ in range(length):
        versions.append(draw(st.sampled_from([v for v in VERSIONS if v != versions[-1]])))
    minute = draw(st.sampled_from(GRID))
    reports = []
    for i, (b, a) in enumerate(zip(versions, versions[1:])):
        source = SOURCES[(start + i) % len(SOURCES)]
        minute += draw(st.sampled_from([0, 5, 5, 10]))
        reports.append(
            sh.h.change(
                service=node[0],
                kind=node[1],
                environment=sh.ENV,
                before=b,
                after=a,
                pinnable=frozenset({"after"}),
                source=source,
                id=f"{source}-c{start + i}",
                when=sh.at(minute),
                precision="exact",
            )
        )
    return reports


@st.composite
def history(draw: Any) -> list[Any]:
    """Every report the caller holds: some single events, sometimes a chain."""
    count = draw(st.integers(min_value=0, max_value=9))
    reports: list[Any] = []
    for i in range(count):
        reports.extend(draw(event(i)))
    if draw(st.booleans()):
        reports.extend(draw(chained(100)))
    return reports


@st.composite
def measured_at_start(draw: Any) -> dict[tuple[str, str], str]:
    """What the first before point knows: nothing, or some nodes' versions."""
    out = {}
    for node in NODES:
        if draw(st.booleans()):
            out[node] = draw(st.sampled_from(VERSIONS))
    return out


@st.composite
def one_set(draw: Any) -> dict[str, Any]:
    """Inputs for one set closed by a measurement: a history, a before point and a close."""
    reports = draw(history())
    known = draw(measured_at_start())
    close_minute = draw(st.sampled_from([15, 25, 30, 45, 60]))
    return {"changes": reports, "measured": known, "close_at": sh.at(close_minute)}


def every_case_listed(reports: list[Any]) -> dict[str, bool]:
    """Which kinds of history a list of reports holds (checked to occur)."""
    by_key: dict[str, list[Any]] = {}
    for r in reports:
        by_key.setdefault(r.key, []).append(r)
    precise_times: dict[tuple[str, str, str], list[datetime]] = {}
    for r in reports:
        for s in r.sightings:
            if s.precision != "approximate":
                precise_times.setdefault((r.environment, r.service, r.kind), []).append(
                    s.effective_at
                )
    ties = any(len(t) != len(set(t)) for t in precise_times.values())
    reapplied = any(
        len({s.effective_at for r in group for s in r.sightings}) > 1 for group in by_key.values()
    )
    across_sources = any(
        a.after == b.before
        and a.sightings[0].source != b.sightings[0].source
        and (a.service, a.kind) == (b.service, b.kind)
        for a in reports
        for b in reports
    )
    approximate = any(all(s.precision == "approximate" for s in r.sightings) for r in reports)
    return {
        "ties": ties,
        "reapplied": reapplied,
        "across_sources": across_sources,
        "approximate": approximate,
    }
