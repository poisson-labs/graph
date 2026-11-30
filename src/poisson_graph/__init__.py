"""Poisson Graph: what changed under your agent, from every change source.

One frozen change record, the interface a change source implements, how a source is found by
its import path, how reports of the same change become one record, and the JSON form.
`is_identifier` is the rule every name in a record follows, so a caller can check a name before
building one. The kit an
adapter author runs against their own source is `poisson_graph.testing`; it is not imported
here.

The core is the standard library only. It makes no network call, reads no key and no
environment variable, and imports no source it was not asked for by name.
"""

from __future__ import annotations

from ._join import Conflict, Joined, join
from ._json import from_json, public, to_json
from ._record import (
    CHANGE_FORMAT,
    CHANGE_SOURCE_INTERFACE_VERSION,
    KINDS,
    PIN_KINDS,
    PRECISIONS,
    SIDES,
    Change,
    ChangeError,
    Evidence,
    InstrumentError,
    InvalidChange,
    NewerFormat,
    Pin,
    Rejected,
    Scope,
    Sighting,
    UnknownSource,
    is_identifier,
)
from ._source import (
    ChangeSource,
    Intake,
    LoadedSource,
    Refused,
    SourceInfo,
    load_source,
    run_evidence,
    run_pin,
    run_poll,
    run_receive,
)

__all__ = [
    "CHANGE_FORMAT",
    "CHANGE_SOURCE_INTERFACE_VERSION",
    "KINDS",
    "PIN_KINDS",
    "PRECISIONS",
    "SIDES",
    "Change",
    "ChangeError",
    "ChangeSource",
    "Conflict",
    "Evidence",
    "InstrumentError",
    "Intake",
    "InvalidChange",
    "Joined",
    "LoadedSource",
    "NewerFormat",
    "Pin",
    "Rejected",
    "Refused",
    "Scope",
    "Sighting",
    "SourceInfo",
    "UnknownSource",
    "from_json",
    "is_identifier",
    "join",
    "load_source",
    "public",
    "run_evidence",
    "run_pin",
    "run_poll",
    "run_receive",
    "to_json",
]
