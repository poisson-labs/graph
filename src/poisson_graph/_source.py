"""The interface a change source implements, how a source is found by name, and the four
functions through which the package calls one.

The four `run_*` functions hold the rules, so that no source is trusted to. A source's exception
is an instrument error: never a change, never "nothing changed". No line written here repeats
the words of a source's exception or shows a value a source returned, because either can hold a
path, a key or a payload; the exception itself stays reachable as the error's `__cause__`.

Nothing here reads a key, a token or an environment variable, and nothing here imports a source
that the caller did not name.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from ._record import (
    KINDS,
    MODES,
    PRECISIONS,
    SIDES,
    Change,
    ChangeError,
    Evidence,
    InstrumentError,
    InvalidChange,
    Pin,
    Rejected,
    UnknownSource,
    change_order,
    is_identifier,
    is_utc,
    precision_rank,
)

# --- what a source says it is ------------------------------------------------------------------


def _info_fault(info: SourceInfo) -> str | None:
    """What is wrong with a `SourceInfo`, in one line, or `None`."""
    if not is_identifier(info.name):
        return "name is not an identifier"
    for field, value, allowed in (("kinds", info.kinds, KINDS), ("modes", info.modes, MODES)):
        if not isinstance(value, (set, frozenset)) or not value:
            return f"{field} is not a non-empty set"
        if not all(isinstance(word, str) and word in allowed for word in value):
            return f"{field} may hold only: {', '.join(sorted(allowed))}"
    if not isinstance(info.precision, str) or info.precision not in PRECISIONS:
        return f"precision is not one of: {', '.join(PRECISIONS)}"
    if not isinstance(info.pins, bool):
        return "pins is not True or False"
    if not isinstance(info.judges, bool):
        return "judges is not True or False"
    return None


@dataclass(frozen=True, kw_only=True)
class SourceInfo:
    """What a source is. Nothing has a default: a source that does not say is refused."""

    name: str
    kinds: frozenset[str]
    modes: frozenset[str]
    precision: str  # the worst precision it will ever report
    pins: bool
    judges: bool

    def __post_init__(self) -> None:
        fault = _info_fault(self)
        if fault is not None:
            raise InvalidChange(f"SourceInfo.{fault}")
        object.__setattr__(self, "kinds", frozenset(self.kinds))
        object.__setattr__(self, "modes", frozenset(self.modes))


class ChangeSource(Protocol):
    """The five methods of a change source. A source implements only those its `describe()`
    declares: `poll` when "poll" is in `modes`, `receive` when "push" is, `pin` when `pins` is
    true, `evidence` when `judges` is true."""

    def describe(self) -> SourceInfo: ...

    def poll(self, *, since: datetime, until: datetime) -> list[Change]: ...

    def receive(self, *, headers: Mapping[str, str], body: bytes) -> list[Change]: ...

    def pin(self, *, change: Change, side: str) -> Pin | None: ...

    def evidence(self, *, change: Change) -> Evidence | None: ...


@dataclass(frozen=True, kw_only=True)
class LoadedSource:
    """A source that was found and described itself correctly. This is what the `run_*`
    functions are given: the checked `SourceInfo` travels with the implementation."""

    info: SourceInfo
    source: object


# --- finding a source by name -----------------------------------------------------------------

_METHOD_FOR_MODE = (("poll", "poll"), ("push", "receive"))


def _missing_method(info: SourceInfo, source: object) -> str | None:
    """The first method the info declares and the source does not have, or `None`."""
    needed = [method for mode, method in _METHOD_FOR_MODE if mode in info.modes]
    if info.pins:
        needed.append("pin")
    if info.judges:
        needed.append("evidence")
    for method in needed:
        if not callable(getattr(source, method, None)):
            return method
    return None


def load_source(spec: str, *, settings: Mapping[str, Any] | None = None) -> LoadedSource:
    """Find a source by its import path, `module:Name`, build it and ask it what it is.

    A class is called with the settings as keyword arguments; an object that already has a
    `describe` is used as it is. `describe()` is called once, here, and never again.

    An `InstrumentError` raised here carries the import path as its `source`: a source that
    failed to load has no name the package can trust.
    """
    if not isinstance(spec, str):
        raise UnknownSource("the source's import path is not text; it must be module:Name")
    module_name, colon, name = spec.partition(":")
    if not colon or not module_name or ":" in name or not all(name.split(".")):
        raise UnknownSource(f"{spec!r} is not an import path of the form module:Name")
    if settings is not None and not isinstance(settings, Mapping):
        raise TypeError("settings must be a mapping of keyword to value, or None")
    given = dict(settings or {})
    if not all(isinstance(keyword, str) for keyword in given):
        raise TypeError("every key of settings must be text: each is passed as a keyword")

    try:
        found: Any = importlib.import_module(module_name)
    except KeyboardInterrupt:
        raise
    except BaseException as failed:
        raise UnknownSource(f"the module of {spec!r} could not be imported") from failed
    for part in name.split("."):
        try:
            found = getattr(found, part)
        except AttributeError:
            raise UnknownSource(f"{spec!r} names something its module does not have") from None

    if isinstance(found, type):
        try:
            found = found(**given)
        except KeyboardInterrupt:
            raise
        except BaseException as failed:
            raise InstrumentError(
                "the source could not be built from its settings; the error it raised is kept "
                "as this error's cause",
                source=spec,
                during="describe",
            ) from failed
    elif given:
        raise UnknownSource(
            f"{spec!r} is an object, not a class, so it cannot be built with settings"
        )
    describe = getattr(found, "describe", None)
    if not callable(describe):
        raise UnknownSource(f"{spec!r} is not a change source: it has no describe()")

    try:
        info = describe()
    except KeyboardInterrupt:
        raise
    except BaseException as failed:
        raise InstrumentError(
            "the source raised while describing itself; the error it raised is kept as this "
            "error's cause",
            source=spec,
            during="describe",
        ) from failed
    if not isinstance(info, SourceInfo):
        raise InstrumentError(
            "the source's describe() did not return a SourceInfo", source=spec, during="describe"
        )
    fault = _info_fault(info)
    if fault is not None:
        raise InstrumentError(
            f"the source described itself wrongly: {fault}", source=spec, during="describe"
        )
    missing = _missing_method(info, found)
    if missing is not None:
        raise InstrumentError(
            f"the source declares what needs {missing}() and has no such method",
            source=spec,
            during="describe",
        )
    return LoadedSource(info=info, source=found)


# --- what one call produced -------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Refused:
    """Something a source returned that the package would not take.

    `invariant` is one of two words: `not_taken` for a returned change that did not fit what
    the source declared or the interval asked for, and `not_verified` for a pushed request
    that failed the source's verification.
    """

    reason: str  # one line, plain words
    invariant: str  # which rule was broken: "not_taken" or "not_verified"


@dataclass(frozen=True, kw_only=True)
class Intake:
    """What one call to a source produced. `covered` is the interval the call vouches for:
    a poll that worked covers what it was asked for; a poll that failed, and any push, covers
    nothing, since a push says what happened and never what did not."""

    source: str
    changes: tuple[Change, ...]
    refused: tuple[Refused, ...]
    error: InstrumentError | None
    covered: tuple[datetime, datetime] | None


class _Headers(Mapping[str, str]):
    """A pushed request's headers: read-only, and looked up without regard to case."""

    __slots__ = ("_by_lower",)

    def __init__(self, headers: Mapping[str, str]) -> None:
        self._by_lower = {name.lower(): (name, value) for name, value in headers.items()}

    def __getitem__(self, name: str) -> str:
        if not isinstance(name, str):
            raise KeyError(name)
        return self._by_lower[name.lower()][1]

    def __iter__(self) -> Iterator[str]:
        return (name for name, _ in self._by_lower.values())

    def __len__(self) -> int:
        return len(self._by_lower)

    def __repr__(self) -> str:
        # Header values are where a signature or a token is: never shown.
        return f"<{len(self)} headers>"


# --- calling a source -------------------------------------------------------------------------


def _loaded(source: object) -> LoadedSource:
    if not isinstance(source, LoadedSource):
        raise TypeError("a run_* function is given the LoadedSource that load_source returned")
    return source


def _fail(
    loaded: LoadedSource, during: str, line: str, cause: BaseException | None = None
) -> InstrumentError:
    error = InstrumentError(line, source=loaded.info.name, during=during)
    error.__cause__ = cause
    return error


def _ask(loaded: LoadedSource, method: str, **keywords: Any) -> tuple[Any, InstrumentError | None]:
    """Call one method of the source. Anything it raises but a `KeyboardInterrupt` comes back
    as an instrument error (`Rejected` is passed up for `receive` to read)."""
    try:
        return getattr(loaded.source, method)(**keywords), None
    except (KeyboardInterrupt, Rejected):
        raise
    except BaseException as raised:
        line = (
            f"the source raised during {method}; the error it raised is kept as this error's "
            "cause"
        )
        return None, _fail(loaded, method, line, raised)


def _refusal(
    info: SourceInfo, change: Change, window: tuple[datetime, datetime] | None
) -> str | None:
    """Why a returned change is not taken, in one line that shows none of its values, or
    `None` when it is."""
    if change.kind not in info.kinds:
        return f"a change of a kind the source did not declare ({change.kind}) was not taken"
    if len(change.sightings) != 1:
        return "a change that did not have exactly one sighting was not taken"
    sighting = change.sightings[0]
    if sighting.source != info.name:
        return "a change whose sighting names another source was not taken"
    if precision_rank(sighting.precision) < precision_rank(info.precision):
        return (
            f"a change timed more precisely ({sighting.precision}) than the source declared "
            f"({info.precision}) was not taken"
        )
    if window is not None and not window[0] <= change.effective_at < window[1]:
        return "a change that took effect outside the interval asked for was not taken"
    if sighting.evidence is not None and not info.judges:
        return "a change carrying evidence from a source that does not judge was not taken"
    if change.pinnable and not info.pins:
        return "a change offering a side to pin from a source that does not pin was not taken"
    return None


def _take(
    loaded: LoadedSource,
    during: str,
    answer: Any,
    window: tuple[datetime, datetime] | None,
) -> Intake:
    """Turn a source's answer into an intake: the whole answer is refused when it is the wrong
    shape, and each change is then checked on its own."""
    info = loaded.info
    if not isinstance(answer, list):
        error = _fail(loaded, during, f"the source's {during} did not return a list")
        return Intake(source=info.name, changes=(), refused=(), error=error, covered=None)
    if not all(isinstance(item, Change) for item in answer):
        line = f"the source's {during} returned a list holding something that is not a Change"
        error = _fail(loaded, during, line)
        return Intake(source=info.name, changes=(), refused=(), error=error, covered=None)
    kept: list[Change] = []
    refused: list[Refused] = []
    for change in answer:
        reason = _refusal(info, change, window)
        if reason is None:
            kept.append(change)
        else:
            refused.append(Refused(reason=reason, invariant="not_taken"))
    return Intake(
        source=info.name,
        changes=tuple(sorted(kept, key=change_order)),
        refused=tuple(refused),
        error=None,
        covered=window,
    )


def run_poll(source: LoadedSource, *, since: datetime, until: datetime) -> Intake:
    """Ask a source for every change that took effect in `[since, until)`."""
    loaded = _loaded(source)
    for name, moment in (("since", since), ("until", until)):
        if not is_utc(moment):
            raise ValueError(f"{name} is not a timezone-aware datetime in UTC")
    if since >= until:
        raise ValueError("the interval does not run forward: since must be before until")
    if "poll" not in loaded.info.modes:
        raise ChangeError(f"the source {loaded.info.name} does not poll, so it was not polled")
    try:
        answer, error = _ask(loaded, "poll", since=since, until=until)
    except Rejected as raised:  # a rejection has no meaning outside receive
        error = _fail(loaded, "poll", "the source raised Rejected during poll", raised)
    if error is not None:
        return Intake(source=loaded.info.name, changes=(), refused=(), error=error, covered=None)
    return _take(loaded, "poll", answer, (since, until))


def run_receive(source: LoadedSource, *, headers: Mapping[str, str], body: bytes) -> Intake:
    """Hand a pushed request to a source. The body is passed as the exact bytes given and is
    never decoded here; a request that fails the source's verification leaves one line and
    nothing of itself."""
    loaded = _loaded(source)
    if not isinstance(headers, Mapping):
        raise TypeError("headers must be a mapping of header name to value")
    if not all(isinstance(name, str) for name in headers):
        raise TypeError("every header name must be text")
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise TypeError("body must be bytes")
    name = loaded.info.name
    if "push" not in loaded.info.modes:
        raise ChangeError(f"the source {name} takes no push, so it was not handed one")
    try:
        answer, error = _ask(loaded, "receive", headers=_Headers(headers), body=bytes(body))
    except Rejected:
        rejected = Refused(
            reason="the request failed verification and nothing of it was kept",
            invariant="not_verified",
        )
        return Intake(source=name, changes=(), refused=(rejected,), error=None, covered=None)
    if error is not None:
        return Intake(source=name, changes=(), refused=(), error=error, covered=None)
    return _take(loaded, "receive", answer, None)


def run_pin(source: LoadedSource, *, change: Change, side: str) -> Pin | None:
    """Ask a source how one side of a change can be reproduced. `None` means it cannot be, or
    that the source does not pin at all, in which case it is never asked."""
    loaded = _loaded(source)
    if not isinstance(change, Change):
        raise TypeError("change must be a Change")
    if not isinstance(side, str) or side not in SIDES:
        raise ValueError(f"side must be one of: {', '.join(SIDES)}")
    if not loaded.info.pins:
        return None
    if side not in change.pinnable:
        raise ValueError(f"no source says the {side} side of this change can be pinned")
    try:
        answer, error = _ask(loaded, "pin", change=change, side=side)
    except Rejected as raised:
        error = _fail(loaded, "pin", "the source raised Rejected during pin", raised)
    if error is not None:
        raise error
    if answer is None:
        return None
    if not isinstance(answer, Pin):
        raise _fail(loaded, "pin", "the source's pin did not return a Pin or None")
    if answer.side != side:
        raise _fail(loaded, "pin", "the source's pin returned a Pin for the side not asked for")
    return answer


def run_evidence(source: LoadedSource, *, change: Change) -> Evidence | None:
    """Ask a source for its current judgement on a change. `None` means it has none yet, or
    that the source does not judge at all, in which case it is never asked."""
    loaded = _loaded(source)
    if not isinstance(change, Change):
        raise TypeError("change must be a Change")
    if not loaded.info.judges:
        return None
    try:
        answer, error = _ask(loaded, "evidence", change=change)
    except Rejected as raised:
        error = _fail(loaded, "evidence", "the source raised Rejected during evidence", raised)
    if error is not None:
        raise error
    if answer is not None and not isinstance(answer, Evidence):
        line = "the source's evidence did not return an Evidence or None"
        raise _fail(loaded, "evidence", line)
    return answer
