"""The trace source, `poisson_upstream_otel:TraceSource` (CS2 §10), the passive path.

It reads only what Trace keeps (§10.1). Until Trace keeps the six facts of an `Observation` for
the spans it imports, the source loads and describes itself, and every `poll` raises, which CS1
turns into an instrument error with one plain line: never an empty intake (§10.2, CS2.35). The
rules it will apply are `detect`'s, built and tested now. Until Trace rules the form it keeps
observations in, the source is given a list of `Observation`s (ruling S27).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from poisson_upstream import Change, Pin, SourceInfo

from ._detect import Observation, read_settings

INFO = SourceInfo(
    name="otel",
    kinds=frozenset({"code_deploy", "model"}),
    modes=frozenset({"poll"}),
    precision="approximate",
    pins=True,
    judges=False,
)


class NotYetRead(Exception):
    """Every poll, until Trace keeps the facts this source reads."""


class TraceSource:
    """Versions seen on imported traces: a service's new `service.version`, and a response model
    that moved under an unchanged request model, at approximate times."""

    def __init__(
        self,
        *,
        observations: Iterable[Observation],
        settle: int,
        environment_when_missing: str | None,
        only: str | Iterable[str],
        names: Mapping[str, str] | None = None,
    ) -> None:
        self._settings = read_settings(
            settle=settle,
            environment_when_missing=environment_when_missing,
            only=only,
            names=names,
        )
        taken = tuple(observations)
        if not all(isinstance(o, Observation) for o in taken):
            raise TypeError("observations holds something that is not an Observation")
        self._observations = taken

    def describe(self) -> SourceInfo:
        return INFO

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        raise NotYetRead(
            "Trace does not yet keep service versions and models for the spans it imports, so"
            " the trace source cannot read them"
        )

    def pin(self, *, change: Change, side: str) -> Pin | None:
        """§10.6: a model change's side is the response model the provider said answered, as a
        `snapshot`; a service change offers nothing (CS2.36)."""
        if change.kind != "model":
            return None
        ref: Any = change.before if side == "before" else change.after
        if side not in ("before", "after") or ref is None:
            return None
        return Pin(side=side, kind="snapshot", ref=ref)
