"""Shared builders for the tests of change sets.

`poisson_graph.sets` is reached through `S()`, an import made when a test runs, never when a
module is imported, so a missing module fails the test that needs it and nothing fails at
collection. Everything of the change record is reached through `poisson_graph`.

Among the rules the suite holds the module to: a step carries `late`; an approximate change near
a precise step of its node is placed by its versions (CS4.53); an approximate change is late
only after the anchor (CS4.54); and a tie at one instant is settled by its links or not at all.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import poisson_graph as pu
from tests import helpers as h
from tests import sets_reference as ref

SETS = "poisson_graph.sets"
FIXTURES = Path(__file__).parent / "fixtures"
SURFACE = json.loads((FIXTURES / "sets_surface.json").read_text())

T0 = h.T0
ENV = "production"
#: The inputs the project sets. None has a default; these are the suite's.
QUIET = timedelta(minutes=10)
LONGEST = timedelta(minutes=30)
WIDTH = timedelta(minutes=2)
B0 = T0
C0 = T0 + timedelta(minutes=30)

Node = tuple[str, str]
PRICING: Node = ("pricing", "code_deploy")
SEARCH: Node = ("search", "code_deploy")
PRICING_CONFIG: Node = ("pricing", "config")


def S() -> Any:
    """`poisson_graph.sets`, imported when a test asks for it."""
    return importlib.import_module(SETS)


def at(minutes: float = 0, seconds: float = 0) -> datetime:
    return h.at(minutes, seconds)


def invalid() -> tuple[type[BaseException], ...]:
    """A change-set object built with a wrong value."""
    return (S().InvalidChangeSet,)


def bad_call() -> tuple[type[BaseException], ...]:
    """An object built with a missing keyword or a positional argument."""
    return (TypeError, S().InvalidChangeSet)


# --- CS1 records ------------------------------------------------------------------------------


def ch(
    before: str | None,
    after: str,
    minutes: float,
    *,
    node: Node = PRICING,
    precision: str = "exact",
    source: str = "git",
    id: str | None = None,
    environment: str = ENV,
    pinnable: Iterable[str] = (),
    evidence: Any = None,
    seconds: float = 0,
) -> Any:
    """One source's report of one change, with one sighting. The id names the event: by default
    the source, the version and the time, so two reports of one event share it and two events
    never do."""
    when = at(minutes, seconds)
    event = id if id is not None else f"{source}-{after}-{int((when - T0).total_seconds())}"
    return h.change(
        service=node[0],
        kind=node[1],
        environment=environment,
        before=before,
        after=after,
        pinnable=pinnable,
        source=source,
        id=event,
        when=when,
        precision=precision,
        evidence=evidence,
    )


def approx(before: str | None, after: str, minutes: float, **kwargs: Any) -> Any:
    return ch(before, after, minutes, precision="approximate", **kwargs)


# --- CS4 objects --------------------------------------------------------------------------------


def measured(versions: Mapping[Node, str] | None = None) -> tuple[Any, ...]:
    sets = S()
    return tuple(
        sets.Measured(service=service, kind=kind, version=version)
        for (service, kind), version in sorted((versions or {}).items())
    )


def before_point(
    versions: Mapping[Node, str] | None = None, *, when: datetime = B0, ref_: str = "run-0"
) -> Any:
    return S().BeforePoint(at=when, ref=ref_, measured=measured(versions))


def by_measurement(when: datetime = C0) -> Any:
    return S().Close(at=when, by="measurement", quiet=None, longest_wait=None)


def build(
    changes: Iterable[Any],
    *,
    before: Any = None,
    close: Any = None,
    environment: str = ENV,
    width: timedelta = WIDTH,
    intakes: Iterable[Any] = (),
    sources: Iterable[Any] = (),
) -> Any:
    return S().build(
        list(changes),
        environment=environment,
        before=before_point() if before is None else before,
        close=by_measurement() if close is None else close,
        approximate_within=width,
        intakes=list(intakes),
        sources=list(sources),
    )


def close_time(
    changes: Iterable[Any],
    *,
    before: Any = None,
    environment: str = ENV,
    quiet: timedelta = QUIET,
    longest_wait: timedelta = LONGEST,
) -> Any:
    return S().close_time(
        list(changes),
        environment=environment,
        before=before_point() if before is None else before,
        quiet=quiet,
        longest_wait=longest_wait,
    )


def versions_of(before: Any) -> dict[Node, str]:
    return {(m.service, m.kind): m.version for m in before.measured}


# --- the plain form, shared with the reference ---------------------------------------------------


step_tuple = ref.step_tuple


def summary(change_set: Any) -> dict[str, Any]:
    """A set in the plain form `tests.sets_reference.build` returns, read only through the
    public fields and derived fields of its objects."""
    return {
        "candidates": tuple(
            {
                "service": c.service,
                "kind": c.kind,
                "before": c.before,
                "after": c.after,
                "steps": tuple(step_tuple(s) for s in c.steps),
                "key": c.key,
                "at": c.at,
                "versions": tuple(c.versions),
                "breaks": tuple(c.breaks),
                "pinnable": frozenset(c.pinnable),
                "sources": tuple(c.sources),
                "late": c.late,
                "approximate": c.approximate,
            }
            for c in change_set.candidates
        ),
        "rolled_back": tuple(
            {
                "service": r.service,
                "kind": r.kind,
                "version": r.version,
                "steps": tuple(step_tuple(s) for s in r.steps),
                "at": r.at,
                "versions": tuple(r.versions),
            }
            for r in change_set.rolled_back
        ),
        "held": tuple((held.change.key, held.reason) for held in change_set.held),
        "conflicts": tuple(
            (c.key, c.field, tuple(c.values), tuple(c.sources)) for c in change_set.conflicts
        ),
    }


def listed(result: Mapping[str, Any]) -> dict[str, Any]:
    """What a set lists, without where every other change went."""
    return {k: result[k] for k in ("candidates", "rolled_back", "held", "conflicts")}


def reference(
    changes: Iterable[Any],
    *,
    before: Mapping[Node, str] | None = None,
    before_at: datetime = B0,
    close_at: datetime = C0,
    environment: str = ENV,
    width: timedelta = WIDTH,
) -> dict[str, Any]:
    return ref.build(
        list(changes),
        environment=environment,
        before_at=before_at,
        measured=dict(before or {}),
        close_at=close_at,
        width=width,
    )


def matches(actual: Mapping[str, Any], expected: Mapping[str, Any]) -> None:
    """Every entry `expected` names is there, in that order, with the values it gives; nothing
    else is listed. An expected entry may name only some fields."""
    for part in ("candidates", "rolled_back"):
        got = actual[part]
        want = expected.get(part, ())
        assert len(got) == len(want), f"{part}: {len(got)} listed, {len(want)} expected:\n{got}"
        for g, w in zip(got, want):
            for name, value in w.items():
                assert g[name] == value, (
                    f"{part} {g['service']}/{g['kind']}: {name} is {g[name]!r}, expected {value!r}"
                )
    assert tuple(actual["held"]) == tuple(expected.get("held", ())), f"held: {actual['held']}"


def steps(
    *entries: tuple[Any, float] | tuple[Any, float, str] | tuple[Any, float, str, bool],
) -> tuple[Any, ...]:
    """Expected steps: (change, minutes[, precision[, late]])."""
    out = []
    for entry in entries:
        change, minutes = entry[0], entry[1]
        precision = entry[2] if len(entry) > 2 else "exact"
        late = entry[3] if len(entry) > 3 else False
        out.append((change.key, at(minutes), precision, late))
    return tuple(out)


# --- the id, written out independently -----------------------------------------------------------


def time_text(moment: datetime) -> str:
    """A time as the change record writes it: ISO 8601 with a Z."""
    return moment.replace(tzinfo=None).isoformat() + "Z"


def expected_id(change_set: Any) -> str:
    digest = hashlib.sha256()

    def put(text: str) -> None:
        digest.update(text.encode("utf-8") + b"\x00")

    put("poisson.change_set/1")
    put(change_set.environment)
    put(time_text(change_set.before.at))
    put(change_set.before.ref)
    put(time_text(change_set.close.at))
    put(change_set.close.by)
    for c in change_set.candidates:
        for part in ("c", c.service, c.kind, c.before or "", c.after):
            put(part)
        for s in c.steps:
            put(s.change.key)
            put(time_text(s.at))
    for r in change_set.rolled_back:
        for part in ("r", r.service, r.kind, r.version):
            put(part)
        for s in r.steps:
            put(s.change.key)
            put(time_text(s.at))
    for held in change_set.held:
        for part in ("h", held.change.key, held.reason):
            put(part)
    return digest.hexdigest()[:16]


# --- running one set after another ---------------------------------------------------------------

#: The most sets one history is cut into.
MOST = 12


def run_sets(changes: list[Any], before: Any, *, width: timedelta) -> list[Any]:
    """Cut a history into sets the way a caller would: ask when the set closes, build it, take
    the next before point from it; every change is given to every call."""
    sets = S()
    out = []
    point = before
    while len(out) < MOST:
        closing = sets.close_time(
            list(changes),
            environment=ENV,
            before=point,
            quiet=QUIET,
            longest_wait=LONGEST,
        )
        if closing is None:
            break
        made = sets.build(
            list(changes),
            environment=ENV,
            before=point,
            close=closing,
            approximate_within=width,
            intakes=[],
            sources=[],
        )
        out.append(made)
        point = sets.next_before(made)
    return out


def run_reference(
    changes: list[Any],
    measured_at_start: Mapping[Node, str],
    *,
    width: timedelta,
) -> list[tuple[datetime, dict[Node, str], tuple[datetime, str], dict[str, Any]]]:
    """The same, in the reference: (before_at, measured, (close_at, by), result) for each set."""
    out = []
    point_at, versions = B0, dict(measured_at_start)
    while len(out) < MOST:
        closing = ref.close_time(
            changes,
            environment=ENV,
            before_at=point_at,
            measured=versions,
            quiet=QUIET,
            longest_wait=LONGEST,
        )
        if closing is None:
            break
        result = ref.build(
            changes,
            environment=ENV,
            before_at=point_at,
            measured=versions,
            close_at=closing[0],
            width=width,
        )
        out.append((point_at, dict(versions), closing, result))
        versions = ref.next_measured(result, versions, changes)
        point_at = closing[0]
    return out


def intake(
    source: str,
    *,
    covered: tuple[datetime, datetime] | None = None,
    error: str | None = None,
    refused: Iterable[str] = (),
    changes: Iterable[Any] = (),
) -> Any:
    """An intake as CS1's `run_*` would give it, built directly so the tests choose every field."""
    return pu.Intake(
        source=source,
        changes=tuple(changes),
        refused=tuple(pu.Refused(reason=r, invariant="not_taken") for r in refused),
        error=None if error is None else pu.InstrumentError(error, source=source, during="poll"),
        covered=covered,
    )


def source_info(name: str, *, modes: Iterable[str] = ("poll",)) -> Any:
    return pu.SourceInfo(
        name=name,
        kinds=frozenset({"code_deploy", "config"}),
        modes=frozenset(modes),
        precision="approximate",
        pins=False,
        judges=True,
    )
