"""The JSON form of a change set, and the public form.

A set is one JSON object. Its first key is `schema`, then `id`, then the set's fields in order;
each object inside is written in its own field order, so equal sets give the same bytes. Each
embedded change is the object the change record's own `to_json` writes, whole, with its own
`schema` key. Fields that are worked out from others are not written, except `id`.

`public(change_set)` is the only form that may leave the customer's side: every embedded change
has its source's findings emptied, and nothing else is altered.
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from . import _json as _change_json
from ._join import Conflict
from ._record import Change, InvalidChange, NewerFormat
from ._sets_objects import (
    CHANGE_SET_FORMAT,
    BeforePoint,
    Candidate,
    ChangeSet,
    Close,
    Gap,
    Held,
    InvalidChangeSet,
    Measured,
    Refusals,
    RolledBack,
    Step,
    time_text,
)

_FORMAT_NAME, _, _MAJOR_TEXT = CHANGE_SET_FORMAT.partition("/")
_MAJOR = int(_MAJOR_TEXT)
_SCHEMA = re.compile(re.escape(_FORMAT_NAME) + r"/([0-9]+)")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
_SECOND = timedelta(seconds=1)


# --- writing ------------------------------------------------------------------------------------


def _seconds(duration: timedelta | None) -> int | float | None:
    """A duration as a number of seconds: a whole number when it is one."""
    if duration is None:
        return None
    if duration % _SECOND == timedelta(0):
        return duration // _SECOND
    return duration.total_seconds()


def _change_document(change: Change) -> Any:
    """The change exactly as its own `to_json` writes it, keys in that order."""
    return json.loads(_change_json.to_json(change))


def _steps_document(steps: tuple[Step, ...]) -> list[dict[str, Any]]:
    return [
        {
            "change": _change_document(step.change),
            "at": time_text(step.at),
            "precision": step.precision,
            "late": step.late,
        }
        for step in steps
    ]


def to_json(change_set: ChangeSet) -> str:
    """The set as one line of JSON, the same bytes for equal sets."""
    if not isinstance(change_set, ChangeSet):
        raise TypeError("to_json takes a ChangeSet")
    before, close = change_set.before, change_set.close
    document = {
        "schema": CHANGE_SET_FORMAT,
        "id": change_set.id,
        "environment": change_set.environment,
        "before": {
            "at": time_text(before.at),
            "ref": before.ref,
            "measured": [
                {"service": entry.service, "kind": entry.kind, "version": entry.version}
                for entry in before.measured
            ],
        },
        "close": {
            "at": time_text(close.at),
            "by": close.by,
            "quiet": _seconds(close.quiet),
            "longest_wait": _seconds(close.longest_wait),
        },
        "candidates": [
            {
                "service": entry.service,
                "kind": entry.kind,
                "before": entry.before,
                "after": entry.after,
                "steps": _steps_document(entry.steps),
            }
            for entry in change_set.candidates
        ],
        "rolled_back": [
            {
                "service": entry.service,
                "kind": entry.kind,
                "version": entry.version,
                "steps": _steps_document(entry.steps),
            }
            for entry in change_set.rolled_back
        ],
        "held": [
            {"change": _change_document(entry.change), "reason": entry.reason}
            for entry in change_set.held
        ],
        "gaps": [
            {
                "source": gap.source,
                "since": time_text(gap.since),
                "until": time_text(gap.until),
                "why": gap.why,
            }
            for gap in change_set.gaps
        ],
        "refusals": [
            {"source": entry.source, "count": entry.count} for entry in change_set.refusals
        ],
        "conflicts": [
            {
                "key": conflict.key,
                "field": conflict.field,
                "values": list(conflict.values),
                "sources": list(conflict.sources),
            }
            for conflict in change_set.conflicts
        ],
    }
    # ASCII only, as the change record is written, so no character of a finding can end the line.
    return json.dumps(document, ensure_ascii=True, allow_nan=False)


# --- reading ------------------------------------------------------------------------------------


def _field(holder: dict[str, Any], name: str, where: str) -> Any:
    """A field this version writes must be there, the ones that may be null included: a missing
    field never means "not known"."""
    if name not in holder:
        raise InvalidChangeSet(f"{where} has no {name}")
    return holder[name]


def _object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidChangeSet(f"{where} is not a JSON object")
    return value


def _objects(holder: dict[str, Any], name: str, where: str) -> list[dict[str, Any]]:
    value = _field(holder, name, where)
    if not isinstance(value, list):
        raise InvalidChangeSet(f"{name} is not a list")
    return [_object(item, f"an entry of {name}") for item in value]


def _read_time(value: Any, where: str) -> datetime:
    if not isinstance(value, str) or _TIME.fullmatch(value) is None:
        raise InvalidChangeSet(f"{where} is not an ISO 8601 time in UTC with a Z")
    try:
        return datetime.fromisoformat(value[:-1]).replace(tzinfo=UTC)
    except ValueError as failed:
        raise InvalidChangeSet(f"{where} is not a time") from failed


def _read_duration(value: Any, where: str) -> timedelta | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InvalidChangeSet(f"{where} is not a number of seconds")
    try:
        return timedelta(seconds=value)
    except OverflowError as failed:
        raise InvalidChangeSet(f"{where} is not a number of seconds") from failed


def _read_change(value: Any, where: str) -> Change:
    """An embedded change, read by the change record's own reader. What that reader refuses is
    refused here; a change written in a newer major of its format raises `NewerFormat`."""
    try:
        return _change_json.from_json(json.dumps(_object(value, where)))
    except InvalidChange as failed:
        raise InvalidChangeSet(f"{where} is refused: {failed}") from failed


def _read_steps(holder: dict[str, Any], where: str) -> tuple[Step, ...]:
    return tuple(
        Step(
            change=_read_change(_field(step, "change", "a step"), "a step's change"),
            at=_read_time(_field(step, "at", "a step"), "a step's at"),
            precision=_field(step, "precision", "a step"),
            late=_field(step, "late", "a step"),
        )
        for step in _objects(holder, "steps", where)
    )


def _read_words(holder: dict[str, Any], name: str, where: str) -> tuple[str, ...]:
    value = _field(holder, name, where)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise InvalidChangeSet(f"{where}'s {name} is not a list of text")
    return tuple(value)


def _read_conflict(holder: dict[str, Any]) -> Conflict:
    key = _field(holder, "key", "a conflict")
    field = _field(holder, "field", "a conflict")
    if not isinstance(key, str) or not isinstance(field, str):
        raise InvalidChangeSet("a conflict's key or field is not text")
    return Conflict(
        key=key,
        field=field,
        values=_read_words(holder, "values", "a conflict"),
        sources=_read_words(holder, "sources", "a conflict"),
    )


def from_json(text: str) -> ChangeSet:
    """Read one set. A key this version does not know is ignored at every level; a word it does
    not know is refused, naming the word; a newer major is refused before anything else is
    read; and the `id` must be the one computed from the rest."""
    if not isinstance(text, str):
        raise InvalidChangeSet("a change set is read from text")
    try:
        document = json.loads(text)
    except (ValueError, RecursionError) as failed:
        raise InvalidChangeSet("the text is not one JSON object") from failed
    if not isinstance(document, dict):
        raise InvalidChangeSet("the text is not one JSON object")

    schema = _field(document, "schema", "the set")
    matched = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if matched is None:
        raise InvalidChangeSet(f"schema is not {_FORMAT_NAME}/<n>")
    try:
        major = int(matched.group(1))
    except ValueError:  # more digits than Python reads
        raise InvalidChangeSet(f"schema is not {_FORMAT_NAME}/<n>") from None
    if major > _MAJOR:
        raise NewerFormat(
            f"the set is written in format {_FORMAT_NAME}/{major}, "
            f"and this reader knows {_FORMAT_NAME}/{_MAJOR}"
        )
    if schema != CHANGE_SET_FORMAT:
        raise InvalidChangeSet(f"schema is not a format this reader knows ({CHANGE_SET_FORMAT})")

    before = _object(_field(document, "before", "the set"), "before")
    close = _object(_field(document, "close", "the set"), "close")
    change_set = ChangeSet(
        environment=_field(document, "environment", "the set"),
        before=BeforePoint(
            at=_read_time(_field(before, "at", "before"), "before's at"),
            ref=_field(before, "ref", "before"),
            measured=tuple(
                Measured(
                    service=_field(entry, "service", "a measured version"),
                    kind=_field(entry, "kind", "a measured version"),
                    version=_field(entry, "version", "a measured version"),
                )
                for entry in _objects(before, "measured", "before")
            ),
        ),
        close=Close(
            at=_read_time(_field(close, "at", "close"), "close's at"),
            by=_field(close, "by", "close"),
            quiet=_read_duration(_field(close, "quiet", "close"), "close's quiet"),
            longest_wait=_read_duration(
                _field(close, "longest_wait", "close"), "close's longest_wait"
            ),
        ),
        candidates=tuple(
            Candidate(
                service=_field(entry, "service", "a candidate"),
                kind=_field(entry, "kind", "a candidate"),
                before=_field(entry, "before", "a candidate"),
                after=_field(entry, "after", "a candidate"),
                steps=_read_steps(entry, "a candidate"),
            )
            for entry in _objects(document, "candidates", "the set")
        ),
        rolled_back=tuple(
            RolledBack(
                service=_field(entry, "service", "a rolled-back entry"),
                kind=_field(entry, "kind", "a rolled-back entry"),
                version=_field(entry, "version", "a rolled-back entry"),
                steps=_read_steps(entry, "a rolled-back entry"),
            )
            for entry in _objects(document, "rolled_back", "the set")
        ),
        held=tuple(
            Held(
                change=_read_change(_field(entry, "change", "a held entry"), "a held change"),
                reason=_field(entry, "reason", "a held entry"),
            )
            for entry in _objects(document, "held", "the set")
        ),
        gaps=tuple(
            Gap(
                source=_field(entry, "source", "a gap"),
                since=_read_time(_field(entry, "since", "a gap"), "a gap's since"),
                until=_read_time(_field(entry, "until", "a gap"), "a gap's until"),
                why=_field(entry, "why", "a gap"),
            )
            for entry in _objects(document, "gaps", "the set")
        ),
        refusals=tuple(
            Refusals(
                source=_field(entry, "source", "a refusal count"),
                count=_field(entry, "count", "a refusal count"),
            )
            for entry in _objects(document, "refusals", "the set")
        ),
        conflicts=tuple(
            _read_conflict(entry) for entry in _objects(document, "conflicts", "the set")
        ),
    )
    if _field(document, "id", "the set") != change_set.id:
        raise InvalidChangeSet("id is not the one computed from what the set lists")
    return change_set


# --- the form that may leave --------------------------------------------------------------------


def _public_steps(steps: tuple[Step, ...]) -> tuple[Step, ...]:
    return tuple(
        Step(
            change=_change_json.public(step.change),
            at=step.at,
            precision=step.precision,
            late=step.late,
        )
        for step in steps
    )


def public(change_set: ChangeSet) -> ChangeSet:
    """The set with every embedded change passed through the change record's `public`, and
    nothing else altered: the only form that may cross from the customer's side to anything
    else. It keeps the set's id."""
    if not isinstance(change_set, ChangeSet):
        raise TypeError("public takes a ChangeSet")
    return ChangeSet(
        environment=change_set.environment,
        before=change_set.before,
        close=change_set.close,
        candidates=tuple(
            Candidate(
                service=entry.service,
                kind=entry.kind,
                before=entry.before,
                after=entry.after,
                steps=_public_steps(entry.steps),
            )
            for entry in change_set.candidates
        ),
        rolled_back=tuple(
            RolledBack(
                service=entry.service,
                kind=entry.kind,
                version=entry.version,
                steps=_public_steps(entry.steps),
            )
            for entry in change_set.rolled_back
        ),
        held=tuple(
            Held(change=_change_json.public(entry.change), reason=entry.reason)
            for entry in change_set.held
        ),
        gaps=change_set.gaps,
        refusals=change_set.refusals,
        conflicts=change_set.conflicts,
    )
