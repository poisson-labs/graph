"""The objects of a change set: the two points, the entries, and the set itself.

Everything here is frozen, built with keywords only, compares by value and can be hashed. An
object that is built wrong is refused with `InvalidChangeSet` where it is built. Each object
checks its own fields and nothing else: what a set lists is worked out by `build`, and a set is
only ever made by `build` or read by `from_json`.

A refusal names the field that was wrong and never shows the value, with one exception: a word
that is itself shaped like an identifier is named, so that a reader meeting a word from a later
version of the format can say which word it was.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ._join import Conflict
from ._record import KINDS, PRECISIONS, Change, ChangeError, is_identifier, is_utc

CHANGE_SET_FORMAT: str = "poisson.change_set/1"
CLOSED_BY: tuple[str, ...] = ("quiet", "longest_wait", "measurement")
HELD_REASONS: tuple[str, ...] = ("straddles_before", "straddles_close", "order_unknown", "late")
GAP_REASONS: tuple[str, ...] = ("not_polled", "error", "push_only")

_ZERO = timedelta(0)


class InvalidChangeSet(ChangeError, ValueError):
    """An object of a change set was built wrong, or a JSON text was refused."""


# --- checks shared by the objects -------------------------------------------------------------


def _identifier(value: object, field: str) -> None:
    if not is_identifier(value):
        raise InvalidChangeSet(
            f"{field} is not an identifier: it must be 1 to 200 characters of printable ASCII "
            "with no space"
        )


def _kind(value: object, field: str) -> None:
    if not isinstance(value, str) or value not in KINDS:
        named = f" ({value})" if is_identifier(value) else ""
        raise InvalidChangeSet(f"{field}{named} is not one of: {', '.join(sorted(KINDS))}")


def _word(value: object, allowed: tuple[str, ...], field: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        named = f" ({value})" if is_identifier(value) else ""
        raise InvalidChangeSet(f"{field}{named} is not one of: {', '.join(allowed)}")


def _time(value: object, field: str) -> datetime:
    """A timezone-aware time with a zero offset, held in UTC. A time with no zone is never read
    as UTC."""
    if not isinstance(value, datetime) or not is_utc(value):
        raise InvalidChangeSet(f"{field} is not a timezone-aware datetime in UTC")
    return value.astimezone(UTC)


def duration_fault(value: object, name: str) -> str | None:
    """What is wrong with a duration the project sets, in one line, or `None`."""
    if not isinstance(value, timedelta):
        return f"{name} is not a timedelta"
    if value <= _ZERO:
        return f"{name} is not more than zero"
    return None


def _entries(value: object, wanted: type, field: str, what: str) -> tuple[object, ...]:
    if not isinstance(value, (tuple, list)):
        raise InvalidChangeSet(f"{field} is not a tuple of {what}")
    if not all(isinstance(item, wanted) for item in value):
        raise InvalidChangeSet(f"{field} holds something that is not a {what}")
    return tuple(value)


def time_text(moment: datetime) -> str:
    """A time as the change record writes it: ISO 8601 with a Z."""
    return moment.replace(tzinfo=None).isoformat() + "Z"


# --- the two points -----------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Measured:
    """One node's version at a measurement."""

    service: str
    kind: str
    version: str

    def __post_init__(self) -> None:
        _identifier(self.service, "Measured.service")
        _kind(self.kind, "Measured.kind")
        _identifier(self.version, "Measured.version")


@dataclass(frozen=True, kw_only=True)
class BeforePoint:
    """The last measurement before a set: when it was, what names it, and the version each node
    was measured at where that is known. A node not listed is "not known". `measured` is held in
    order of service, then kind, whatever order it was given in."""

    at: datetime
    ref: str
    measured: tuple[Measured, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", _time(self.at, "BeforePoint.at"))
        _identifier(self.ref, "BeforePoint.ref")
        entries = _entries(self.measured, Measured, "BeforePoint.measured", "Measured")
        known = [entry for entry in entries if isinstance(entry, Measured)]
        if len({(entry.service, entry.kind) for entry in known}) != len(known):
            raise InvalidChangeSet("BeforePoint.measured names one service and kind twice")
        ordered = tuple(sorted(known, key=lambda entry: (entry.service, entry.kind)))
        object.__setattr__(self, "measured", ordered)


@dataclass(frozen=True, kw_only=True)
class Close:
    """When a set stopped taking changes, and which rule stopped it. A close by a measurement
    carries neither duration; a close by a rule carries both, as it was closed under them."""

    at: datetime
    by: str
    quiet: timedelta | None
    longest_wait: timedelta | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", _time(self.at, "Close.at"))
        _word(self.by, CLOSED_BY, "Close.by")
        if self.by == "measurement":
            if self.quiet is not None or self.longest_wait is not None:
                raise InvalidChangeSet(
                    "a close by a measurement carries no quiet period and no longest wait"
                )
            return
        for value, name in ((self.quiet, "Close.quiet"), (self.longest_wait, "Close.longest_wait")):
            if value is None:
                raise InvalidChangeSet(f"{name} is not set, and the close is by a rule")
            fault = duration_fault(value, name)
            if fault is not None:
                raise InvalidChangeSet(fault)
        if self.quiet is not None and self.longest_wait is not None:
            if self.longest_wait < self.quiet:
                raise InvalidChangeSet("Close.longest_wait is shorter than Close.quiet")


# --- the entries --------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Step:
    """One arrival of a node at a version: the change, whole, and when this step took effect.
    `late` says the step took effect at or before the before point and was not measured; it has
    no default."""

    change: Change
    at: datetime
    precision: str
    late: bool

    def __post_init__(self) -> None:
        if not isinstance(self.change, Change):
            raise InvalidChangeSet("Step.change is not a Change")
        object.__setattr__(self, "at", _time(self.at, "Step.at"))
        _word(self.precision, PRECISIONS, "Step.precision")
        if not isinstance(self.late, bool):
            raise InvalidChangeSet("Step.late is not True or False")


def _steps(value: object, field: str) -> tuple[Step, ...]:
    entries = _entries(value, Step, field, "Step")
    if not entries:
        raise InvalidChangeSet(f"{field} is empty: a chain has at least one step")
    return tuple(entry for entry in entries if isinstance(entry, Step))


def _versions_between(steps: tuple[Step, ...]) -> tuple[str, ...]:
    return tuple(step.change.after for step in steps[:-1])


@dataclass(frozen=True, kw_only=True)
class Candidate:
    """A node whose chain ends at a different version from the one it was measured at: one
    candidate, from the measured version to the last, with the versions in between listed."""

    service: str
    kind: str
    before: str | None
    after: str
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        _identifier(self.service, "Candidate.service")
        _kind(self.kind, "Candidate.kind")
        if self.before is not None:
            _identifier(self.before, "Candidate.before")
        _identifier(self.after, "Candidate.after")
        object.__setattr__(self, "steps", _steps(self.steps, "Candidate.steps"))

    @property
    def key(self) -> str:
        """The last step's change's key."""
        return self.steps[-1].change.key

    @property
    def at(self) -> datetime:
        """When the last step took effect."""
        return self.steps[-1].at

    @property
    def versions(self) -> tuple[str, ...]:
        """The versions in between: each step's later version except the last."""
        return _versions_between(self.steps)

    @property
    def breaks(self) -> tuple[int, ...]:
        """The positions where the chain does not link: the step's earlier version is known and
        is not the version before it. A change in between was not reported."""
        found = []
        previous = self.before
        for position, step in enumerate(self.steps):
            if step.change.before is not None and step.change.before != previous:
                found.append(position)
            previous = step.change.after
        return tuple(found)

    @property
    def pinnable(self) -> frozenset[str]:
        """The sides that can be asked for a pin, from the chain's two ends only."""
        first, last = self.steps[0].change, self.steps[-1].change
        sides = set()
        if "before" in first.pinnable and first.before == self.before:
            sides.add("before")
        if "after" in last.pinnable:
            sides.add("after")
        return frozenset(sides)

    @property
    def sources(self) -> tuple[str, ...]:
        """Every step's sources, in order, no repeats."""
        return tuple(dict.fromkeys(name for step in self.steps for name in step.change.sources))

    @property
    def late(self) -> bool:
        """Some step took effect at or before the before point and was not measured."""
        return any(step.late for step in self.steps)

    @property
    def approximate(self) -> bool:
        """Some step's time is only approximate."""
        return any(step.precision == "approximate" for step in self.steps)


@dataclass(frozen=True, kw_only=True)
class RolledBack:
    """A node whose chain ends at the version it was measured at. Listed, and not a candidate."""

    service: str
    kind: str
    version: str
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        _identifier(self.service, "RolledBack.service")
        _kind(self.kind, "RolledBack.kind")
        _identifier(self.version, "RolledBack.version")
        object.__setattr__(self, "steps", _steps(self.steps, "RolledBack.steps"))

    @property
    def at(self) -> datetime:
        """When the last step took effect."""
        return self.steps[-1].at

    @property
    def versions(self) -> tuple[str, ...]:
        """The versions in between: each step's later version except the last."""
        return _versions_between(self.steps)


@dataclass(frozen=True, kw_only=True)
class Held:
    """A change the set cannot place, with the reason. Listed, and not a candidate."""

    change: Change
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.change, Change):
            raise InvalidChangeSet("Held.change is not a Change")
        _word(self.reason, HELD_REASONS, "Held.reason")


@dataclass(frozen=True, kw_only=True)
class Gap:
    """A source vouched for nothing in [since, until). It holds a name, two times and a word,
    and nothing of an error's text or a refusal's reason."""

    source: str
    since: datetime
    until: datetime
    why: str

    def __post_init__(self) -> None:
        _identifier(self.source, "Gap.source")
        object.__setattr__(self, "since", _time(self.since, "Gap.since"))
        object.__setattr__(self, "until", _time(self.until, "Gap.until"))
        _word(self.why, GAP_REASONS, "Gap.why")
        if self.since >= self.until:
            raise InvalidChangeSet("Gap.since is not before Gap.until")


@dataclass(frozen=True, kw_only=True)
class Refusals:
    """How many records from one source's intakes were refused: changes that were reported and
    are not in the set."""

    source: str
    count: int

    def __post_init__(self) -> None:
        _identifier(self.source, "Refusals.source")
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise InvalidChangeSet("Refusals.count is not an integer of 1 or more")


# --- the set ------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ChangeSet:
    """The candidate changes between two measurements, as one frozen value. Made by `build`,
    read by `from_json`."""

    environment: str
    before: BeforePoint
    close: Close
    candidates: tuple[Candidate, ...]
    rolled_back: tuple[RolledBack, ...]
    held: tuple[Held, ...]
    gaps: tuple[Gap, ...]
    refusals: tuple[Refusals, ...]
    conflicts: tuple[Conflict, ...]

    def __post_init__(self) -> None:
        _identifier(self.environment, "ChangeSet.environment")
        if not isinstance(self.before, BeforePoint):
            raise InvalidChangeSet("ChangeSet.before is not a BeforePoint")
        if not isinstance(self.close, Close):
            raise InvalidChangeSet("ChangeSet.close is not a Close")
        if self.close.at <= self.before.at:
            raise InvalidChangeSet("ChangeSet.close is not after ChangeSet.before")
        for field, wanted in (
            ("candidates", Candidate),
            ("rolled_back", RolledBack),
            ("held", Held),
            ("gaps", Gap),
            ("refusals", Refusals),
            ("conflicts", Conflict),
        ):
            given = getattr(self, field)
            entries = _entries(given, wanted, f"ChangeSet.{field}", wanted.__name__)
            object.__setattr__(self, field, entries)
        listed = [step.change for entry in self.candidates for step in entry.steps]
        listed += [step.change for entry in self.rolled_back for step in entry.steps]
        listed += [entry.change for entry in self.held]
        if not all(change.environment == self.environment for change in listed):
            raise InvalidChangeSet("a set never mixes environments: a change of another one")
        object.__setattr__(self, "_id", _set_id(self))

    @property
    def id(self) -> str:
        """What a check records as the thing it tested: the two points and what the set lists.
        It does not depend on which sources saw a change, on evidence, on gaps, refusals or
        conflicts, or on the order anything arrived in."""
        found: str = self.__dict__["_id"]
        return found

    @property
    def empty(self) -> bool:
        """No candidate."""
        return not self.candidates


def _set_id(change_set: ChangeSet) -> str:
    """The first 16 hexadecimal characters of the SHA-256 of the fields the id covers, each
    followed by one zero byte."""
    parts = [
        CHANGE_SET_FORMAT,
        change_set.environment,
        time_text(change_set.before.at),
        change_set.before.ref,
        time_text(change_set.close.at),
        change_set.close.by,
    ]
    for candidate in change_set.candidates:
        parts += ["c", candidate.service, candidate.kind, candidate.before or "", candidate.after]
        for step in candidate.steps:
            parts += [step.change.key, time_text(step.at)]
    for rolled in change_set.rolled_back:
        parts += ["r", rolled.service, rolled.kind, rolled.version]
        for step in rolled.steps:
            parts += [step.change.key, time_text(step.at)]
    for held in change_set.held:
        parts += ["h", held.change.key, held.reason]
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8") + b"\x00")
    return digest.hexdigest()[:16]
