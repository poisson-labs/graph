"""Shared builders for the frozen tests of the change record and the source interface (CS1).

Everything here reaches `poisson_upstream` through attribute lookups made when a test runs, never
when a module is imported, so a missing name fails the test that needs it and nothing fails at
collection.

Readings this suite was frozen under. Each was raised to Taylor as a yes/no and ruled yes on
2026-11-12; they are in the spec's "Rulings, 2026-11-12, on Session A's yes/nos" and in the session
record (vault, change-attribution/log/cs1-a/README.md). The lines each one rests on:

- `handle`: the `run_*` functions and `check_source` are given the `LoadedSource` that
  `load_source` returned, not the bare implementation (the spec says both; CS1.16 forbids a
  second `describe()`, so the checked `SourceInfo` has to travel with the source).
- `REJECTED_WORD`: the one line a failed verification leaves says "verification".
"""

from __future__ import annotations

import hashlib
import importlib
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import poisson_upstream as pu

FIXTURES = Path(__file__).parent / "fixtures"
SURFACE = json.loads((FIXTURES / "public_surface.json").read_text())

#: 14:00:00 UTC on the day the spec's own example is dated.
T0 = datetime(2026, 11, 12, 14, 0, 0, tzinfo=UTC)
RANK = {"exact": 0, "minute": 1, "approximate": 2}
ALL_KINDS = frozenset(SURFACE["kinds"])
BOTH = frozenset({"before", "after"})
NONE = frozenset()
REJECTED_WORD = "verification"

OUTSIDE = "tests.outside.sources"


def at(minutes: float = 0, seconds: float = 0) -> datetime:
    return T0 + timedelta(minutes=minutes, seconds=seconds)


def kit() -> Any:
    """`poisson_upstream.testing`, imported when a test asks for it (CS1.48 keeps it out of the core)."""
    return importlib.import_module("poisson_upstream.testing")


# --- what "refused" means for a constructor ------------------------------------------------


def invalid() -> tuple[type[BaseException], ...]:
    """A record built with a wrong value: `InvalidChange` (spec section 5, Errors)."""
    return (pu.InvalidChange,)


def bad_call() -> tuple[type[BaseException], ...]:
    """A record built with a missing keyword or a positional argument."""
    return (TypeError, pu.InvalidChange)


FROZEN = (AttributeError, TypeError)


# --- builders ------------------------------------------------------------------------------


def unknown_scope() -> Any:
    """The scope a source uses when it does not know (CS1.34)."""
    return pu.Scope(fraction=1.0, random=None)


def sighting(
    *,
    source: str = "acme",
    id: str = "e1",
    when: datetime | None = None,
    precision: str = "exact",
    evidence: Any = None,
) -> Any:
    return pu.Sighting(
        source=source,
        id=id,
        effective_at=T0 if when is None else when,
        precision=precision,
        evidence=evidence,
    )


def change(
    *,
    service: str = "pricing",
    kind: str = "code_deploy",
    environment: str = "production",
    before: str | None = "c0",
    after: str = "c1",
    scope: Any = None,
    pinnable: Iterable[str] = (),
    sightings: tuple[Any, ...] | None = None,
    source: str = "acme",
    id: str = "e1",
    when: datetime | None = None,
    precision: str = "exact",
    evidence: Any = None,
) -> Any:
    """One change with one sighting, unless `sightings` is given."""
    if sightings is None:
        sightings = (
            sighting(source=source, id=id, when=when, precision=precision, evidence=evidence),
        )
    return pu.Change(
        service=service,
        kind=kind,
        environment=environment,
        before=before,
        after=after,
        scope=unknown_scope() if scope is None else scope,
        pinnable=frozenset(pinnable),
        sightings=sightings,
    )


def expected_key(*, environment: str, service: str, kind: str, after: str) -> str:
    """Spec section 4.4, written out independently of the package."""
    digest = hashlib.sha256()
    for part in (environment, service, kind, after):
        digest.update(part.encode("utf-8") + b"\x00")
    return digest.hexdigest()[:16]


def sighting_order(s: Any) -> tuple[int, datetime, str, str]:
    """Section 7.4: better precision, then earlier, then source, then id."""
    return (RANK[s.precision], s.effective_at, s.source, s.id)


def change_order(c: Any) -> tuple[datetime, str]:
    """Section 7.4: effective time, then key."""
    return (c.effective_at, c.key)


def in_order(changes: Iterable[Any]) -> tuple[Any, ...]:
    return tuple(sorted(changes, key=change_order))


# --- sources --------------------------------------------------------------------------------


def load(name: str = "Fake", /, **settings: Any) -> Any:
    """Load a test-tree source by its import path, through the front door."""
    return pu.load_source(f"{OUTSIDE}:{name}", settings=settings)


def handle(loaded: Any) -> Any:
    """What a `run_*` function is given for a loaded source. One line, so one ruling moves it."""
    return loaded


def run_poll(loaded: Any, *, since: datetime | None = None, until: datetime | None = None) -> Any:
    return pu.run_poll(
        handle(loaded),
        since=at(-60) if since is None else since,
        until=at(60) if until is None else until,
    )


def run_receive(loaded: Any, *, headers: Mapping[str, str] | None = None, body: bytes = b"{}") -> Any:
    return pu.run_receive(handle(loaded), headers={} if headers is None else headers, body=body)


def run_pin(loaded: Any, *, change: Any, side: str) -> Any:
    return pu.run_pin(handle(loaded), change=change, side=side)


def run_evidence(loaded: Any, *, change: Any) -> Any:
    return pu.run_evidence(handle(loaded), change=change)


def called(calls: list[tuple[str, dict[str, Any]]], method: str) -> int:
    return sum(1 for name, _ in calls if name == method)


# --- looking inside what the module emits ---------------------------------------------------


def public_attrs(obj: Any) -> list[str]:
    return sorted(n for n in dir(obj) if not n.startswith("_"))


def plain(value: Any) -> Any:
    """A mapping or sequence of any read-only kind, as plain dicts and lists."""
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def everything_in(obj: Any, _seen: set[int] | None = None) -> str:
    """Every piece of text reachable from an object the module emitted: its `repr` and `str`, and
    the same for each of its public attributes, the items of its containers and an exception's
    arguments, all the way down. The marker tests search this.

    It does not follow `__cause__` or `__context__`: the exception a source raised is the
    source's own object, not something the module wrote.
    """
    seen = set() if _seen is None else _seen
    if id(obj) in seen:
        return ""
    seen.add(id(obj))
    parts = [repr(obj), str(obj)]
    if isinstance(obj, (str, bytes, int, float, bool, datetime)) or obj is None:
        return "\n".join(parts)
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            parts.append(everything_in(k, seen))
            parts.append(everything_in(v, seen))
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            parts.append(everything_in(item, seen))
    else:
        if isinstance(obj, BaseException):
            parts.append(everything_in(obj.args, seen))
        for name in public_attrs(obj):
            try:
                value = getattr(obj, name)
            except Exception:  # noqa: BLE001 - a property that raises has nothing to show
                continue
            if callable(value):
                continue
            parts.append(everything_in(value, seen))
    return "\n".join(parts)


def assert_absent(markers: Iterable[str], *emitted: Any) -> None:
    for thing in emitted:
        text = everything_in(thing)
        for marker in markers:
            assert marker not in text, f"marker {marker!r} found in what the module emitted"


def one_line(text: Any) -> bool:
    return isinstance(text, str) and text.strip() != "" and "\n" not in text and "\r" not in text
