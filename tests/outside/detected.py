"""A test-only change source, written outside the adapter and found by import path: the trace
source as it will be once Trace keeps the facts it reads (CS2 §10.1), standing in for it until
then (§10.2).

Its `poll` is the adapter's own `detect` over a list of observations, and its `pin` is the
adapter's own `TraceSource.pin`. Nothing of the rules is written here, so CS1's kit run over it
checks the adapter's rules (CS2.1), while every poll of the adapter's `TraceSource` itself is an
instrument error (CS2.35).

Written by the second pass's Session A; Session B changes none.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import poisson_upstream as pu


def _otel() -> Any:
    return importlib.import_module("poisson_upstream_otel")


class DetectedSource:
    def __init__(
        self,
        *,
        observations: Iterable[Any],
        settle: int,
        environment_when_missing: str | None,
        only: Any,
        names: Mapping[str, str] | None = None,
    ) -> None:
        self._observations = tuple(observations)
        self._settings = {"settle": settle, "environment_when_missing": environment_when_missing, "only": only, "names": names}
        self._trace = _otel().TraceSource(observations=self._observations, **self._settings)

    def describe(self) -> pu.SourceInfo:
        return self._trace.describe()

    def poll(self, *, since: datetime, until: datetime) -> list[pu.Change]:
        found = _otel().detect(self._observations, **self._settings)
        return [c for c in found.changes if since <= c.effective_at < until]

    def pin(self, *, change: pu.Change, side: str) -> pu.Pin | None:
        return self._trace.pin(change=change, side=side)  # type: ignore[no-any-return]
