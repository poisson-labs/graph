"""The change record: the constants, the errors, and the five objects a source builds.

Everything here is frozen, built with keywords only, and compares by value. A record that is
built wrong is refused with `InvalidChange` where it is built, so a `Change` that exists is valid.

A refusal names the field that was wrong and never shows the value, with one exception: a kind
that is itself shaped like an identifier is named, because a reader that cannot name what moved
cannot act on it. Anything else a careless source hands in could be a prompt, a path or a key.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any

CHANGE_SOURCE_INTERFACE_VERSION: int = 1
CHANGE_FORMAT: str = "poisson.change/1"
KINDS: frozenset[str] = frozenset(
    {"code_deploy", "model", "prompt", "tool_schema", "index", "memory", "flag", "config"}
)
PRECISIONS: tuple[str, ...] = ("exact", "minute", "approximate")  # best first
SIDES: tuple[str, ...] = ("before", "after")
PIN_KINDS: frozenset[str] = frozenset(
    {"image", "commit", "snapshot", "variant", "hash", "recording"}
)

MODES: frozenset[str] = frozenset({"poll", "push"})
DURING: tuple[str, ...] = ("describe", "poll", "receive", "pin", "evidence")

_IDENTIFIER_MAX = 200
_ZERO = timedelta(0)


# --- errors --------------------------------------------------------------------------------


class ChangeError(Exception):
    """The base of every error this package raises."""


class InvalidChange(ChangeError, ValueError):
    """A record was built wrong."""


class InstrumentError(ChangeError):
    """A source misbehaved: it raised, returned the wrong shape, or described itself wrongly.

    It says the measurement of changes has a hole. It says nothing about the agent. Its one line
    is this package's own: it never repeats the words of the source's exception and never shows
    what the source returned. The exception the source raised, when there was one, is this
    error's `__cause__`.
    """

    def __init__(self, line: str, *, source: str, during: str) -> None:
        super().__init__(line)
        self.source = source
        self.during = during

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, InstrumentError):
            return NotImplemented
        return (self.args, self.source, self.during) == (other.args, other.source, other.during)

    def __hash__(self) -> int:
        return hash((self.args, self.source, self.during))

    def __reduce__(self) -> tuple[Any, ...]:
        return (_rebuild_instrument_error, (self.args[0], self.source, self.during))


def _rebuild_instrument_error(line: str, source: str, during: str) -> InstrumentError:
    return InstrumentError(line, source=source, during=during)


class Rejected(ChangeError):
    """What a source raises from `receive` for a pushed request that fails verification."""


class UnknownSource(ChangeError):
    """A source could not be found by the import path it was named by."""


class NewerFormat(ChangeError):
    """A change was written in a major version of the format this reader does not know."""


# --- checks shared by the objects -------------------------------------------------------------


def is_identifier(value: object) -> bool:
    """1 to 200 characters of printable ASCII: no space, no line break, no control character."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= _IDENTIFIER_MAX
        and all("\x21" <= ch <= "\x7e" for ch in value)
    )


def _require_identifier(value: object, field: str) -> None:
    if not is_identifier(value):
        raise InvalidChange(
            f"{field} is not an identifier: it must be 1 to {_IDENTIFIER_MAX} characters of "
            "printable ASCII with no space (hash a value that does not fit)"
        )


def is_utc(value: object) -> bool:
    """A timezone-aware datetime whose offset is zero. A naive one is never read as UTC."""
    return isinstance(value, datetime) and value.utcoffset() == _ZERO


def _set_of_words(value: object, allowed: AbstractSet[str], field: str) -> frozenset[str]:
    if not isinstance(value, AbstractSet):
        raise InvalidChange(f"{field} is not a set")
    if not all(isinstance(word, str) and word in allowed for word in value):
        raise InvalidChange(f"{field} may hold only: {', '.join(sorted(allowed))}")
    return frozenset(value)


def precision_rank(precision: str) -> int:
    return PRECISIONS.index(precision)


# --- Scope ---------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Scope:
    """Who got the change. `fraction` is in (0, 1]; `random` says whether the fraction was
    chosen at random, and `None` means not known. Neither has a default."""

    fraction: float
    random: bool | None

    def __post_init__(self) -> None:
        fraction = self.fraction
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)):
            raise InvalidChange("Scope.fraction is not a number")
        if not 0 < fraction <= 1:  # a NaN fails every comparison, so it is refused here too
            raise InvalidChange("Scope.fraction is not in (0, 1]")
        if self.random is not None and not isinstance(self.random, bool):
            raise InvalidChange("Scope.random is not True, False or None")
        if fraction == 1 and self.random is True:
            raise InvalidChange("Scope: all traffic is not a random split")
        # One spelling of each number, so equal scopes are written as the same bytes.
        object.__setattr__(self, "fraction", float(fraction))


# --- Evidence ------------------------------------------------------------------------------


class _FrozenList(tuple[Any, ...]):
    """A JSON list inside `Evidence.detail`, held so that it cannot be changed."""

    __slots__ = ()


def _thaw(value: Any) -> Any:
    """`detail` as plain dicts and lists, keys in sorted order. Raises `InvalidChange` for
    anything that JSON would not give back as it was."""
    if value is None or type(value) in (str, bool, int, float):
        return value
    if isinstance(value, Mapping):
        if not all(type(key) is str for key in value):
            raise InvalidChange("Evidence.detail has a key that is not text")
        return {key: _thaw(value[key]) for key in sorted(value)}
    if type(value) is list or isinstance(value, _FrozenList):
        return [_thaw(item) for item in value]
    raise InvalidChange("Evidence.detail holds a value JSON would not give back as it was")


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return _FrozenList(_freeze(item) for item in value)
    return value


@dataclass(frozen=True, kw_only=True, eq=False)
class Evidence:
    """A source's own judgement, kept as data. `word` is the source's one word for it and is all
    that may leave the customer's side; `detail` is the source's findings, verbatim, and never
    leaves in the public form."""

    word: str
    detail: Mapping[str, Any]

    def __post_init__(self) -> None:
        _require_identifier(self.word, "Evidence.word")
        if not isinstance(self.detail, Mapping):
            raise InvalidChange("Evidence.detail is not a mapping")
        try:
            plain = _thaw(self.detail)
            text = json.dumps(plain, allow_nan=False, sort_keys=True)
            survived = json.loads(text) == plain
        except InvalidChange:
            raise
        except (TypeError, ValueError, RecursionError) as failed:
            raise InvalidChange("Evidence.detail does not survive JSON") from failed
        if not survived:
            raise InvalidChange("Evidence.detail does not read back from JSON as it was")
        # A private copy that cannot be changed, and its text, which is what two details are
        # compared by: the order a mapping was built in is not part of what it says.
        object.__setattr__(self, "detail", _freeze(plain))
        object.__setattr__(self, "_text", text)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Evidence):
            return NotImplemented
        return evidence_order(self) == evidence_order(other)

    def __hash__(self) -> int:
        return hash(evidence_order(self))


def evidence_order(evidence: Evidence) -> tuple[str, str]:
    """The word, then the detail as JSON text with its keys sorted."""
    text: str = evidence.__dict__["_text"]
    return (evidence.word, text)


def detail_as_plain(evidence: Evidence) -> Any:
    """The findings as plain dicts and lists with sorted keys, for writing."""
    return _thaw(evidence.detail)


# --- Sighting ------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Sighting:
    """One source's report of one change. `id` is the source's id for the event (this deploy,
    this push), never the version. `effective_at` and `precision` have no default."""

    source: str
    id: str
    effective_at: datetime
    precision: str
    evidence: Evidence | None

    def __post_init__(self) -> None:
        _require_identifier(self.source, "Sighting.source")
        _require_identifier(self.id, "Sighting.id")
        if not is_utc(self.effective_at):
            raise InvalidChange(
                "Sighting.effective_at is not a timezone-aware datetime in UTC (a time with no "
                "zone is never read as UTC)"
            )
        if not isinstance(self.precision, str) or self.precision not in PRECISIONS:
            raise InvalidChange(f"Sighting.precision is not one of: {', '.join(PRECISIONS)}")
        if self.evidence is not None and not isinstance(self.evidence, Evidence):
            raise InvalidChange("Sighting.evidence is not an Evidence or None")
        object.__setattr__(self, "effective_at", self.effective_at.astimezone(UTC))


def sighting_order(sighting: Sighting) -> tuple[int, datetime, str, str]:
    """Better precision first, then earlier, then source, then id."""
    return (
        precision_rank(sighting.precision),
        sighting.effective_at,
        sighting.source,
        sighting.id,
    )


# --- Pin -----------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Pin:
    """How one side of a change can be reproduced."""

    side: str
    kind: str
    ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.side, str) or self.side not in SIDES:
            raise InvalidChange(f"Pin.side is not one of: {', '.join(SIDES)}")
        if not isinstance(self.kind, str) or self.kind not in PIN_KINDS:
            raise InvalidChange(f"Pin.kind is not one of: {', '.join(sorted(PIN_KINDS))}")
        _require_identifier(self.ref, "Pin.ref")


# --- Change --------------------------------------------------------------------------------


def change_key(*, environment: str, service: str, kind: str, after: str) -> str:
    """The first 16 hexadecimal characters of the SHA-256 of environment, service, kind and
    after, each followed by one zero byte."""
    digest = hashlib.sha256()
    for part in (environment, service, kind, after):
        digest.update(part.encode("utf-8") + b"\x00")
    return digest.hexdigest()[:16]


@dataclass(frozen=True, kw_only=True)
class Change:
    """One thing that moved, with every sighting of it.

    A change straight from one source has exactly one sighting. `pinnable` has no default, so
    no change is treated as pinnable unless a source said so. Sightings are held in order,
    whatever order they were given in.
    """

    service: str
    kind: str
    environment: str
    before: str | None
    after: str
    scope: Scope
    pinnable: frozenset[str]
    sightings: tuple[Sighting, ...]

    def __post_init__(self) -> None:
        _require_identifier(self.service, "service")
        if not isinstance(self.kind, str) or self.kind not in KINDS:
            named = f" ({self.kind})" if is_identifier(self.kind) else ""
            raise InvalidChange(f"kind{named} is not one of: {', '.join(sorted(KINDS))}")
        _require_identifier(self.environment, "environment")
        if self.before is not None:
            _require_identifier(self.before, "before")
        _require_identifier(self.after, "after")
        if self.before == self.after:
            raise InvalidChange("before and after are the same: nothing changed")
        if not isinstance(self.scope, Scope):
            raise InvalidChange("scope is not a Scope")
        pinnable = _set_of_words(self.pinnable, frozenset(SIDES), "pinnable")
        if "before" in pinnable and self.before is None:
            raise InvalidChange("pinnable holds before, and before is not known")
        if not isinstance(self.sightings, (tuple, list)):
            raise InvalidChange("sightings is not a tuple of Sighting")
        if not self.sightings:
            raise InvalidChange("sightings is empty: a change has at least one sighting")
        if not all(isinstance(sighting, Sighting) for sighting in self.sightings):
            raise InvalidChange("sightings holds something that is not a Sighting")
        if len({(s.source, s.id) for s in self.sightings}) != len(self.sightings):
            raise InvalidChange("two sightings share both source and id")
        object.__setattr__(self, "pinnable", pinnable)
        object.__setattr__(self, "sightings", tuple(sorted(self.sightings, key=sighting_order)))
        object.__setattr__(
            self,
            "_key",
            change_key(
                environment=self.environment, service=self.service, kind=self.kind, after=self.after
            ),
        )

    @property
    def key(self) -> str:
        """The change's own id: the same whoever saw it and whenever."""
        key: str = self.__dict__["_key"]
        return key

    @property
    def effective_at(self) -> datetime:
        """The best sighting's time."""
        return self.sightings[0].effective_at

    @property
    def precision(self) -> str:
        """The best sighting's precision."""
        return self.sightings[0].precision

    @property
    def sources(self) -> tuple[str, ...]:
        """The sightings' source names, in order, no repeats."""
        return tuple(dict.fromkeys(sighting.source for sighting in self.sightings))


def change_order(change: Change) -> tuple[Any, ...]:
    """The order of changes in any tuple the package returns: effective time, then key. What
    follows the key only settles two changes that tie on both."""
    return (
        change.effective_at,
        change.key,
        change.environment,
        change.service,
        change.kind,
        change.after,
        tuple(sighting_order(sighting) for sighting in change.sightings),
    )
