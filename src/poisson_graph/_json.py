"""The JSON form of a change, and the public form.

A change is one JSON object on one line. Its first key is `schema`; the keys are written in a
fixed order, so equal changes give the same bytes. A file of changes is JSON Lines.

`public(change)` is the only form that may leave the customer's side: it is the change with
every source's findings (`Evidence.detail`) emptied and everything else kept.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from ._record import (
    CHANGE_FORMAT,
    Change,
    Evidence,
    InvalidChange,
    NewerFormat,
    Scope,
    Sighting,
    detail_as_plain,
)

_FORMAT_NAME, _, _MAJOR_TEXT = CHANGE_FORMAT.partition("/")
_MAJOR = int(_MAJOR_TEXT)
_SCHEMA = re.compile(re.escape(_FORMAT_NAME) + r"/([0-9]+)")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")


def _time_text(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat() + "Z"


def to_json(change: Change) -> str:
    """The change as one line of JSON, the same bytes for equal changes."""
    if not isinstance(change, Change):
        raise TypeError("to_json takes a Change")
    document = {
        "schema": CHANGE_FORMAT,
        "key": change.key,
        "service": change.service,
        "kind": change.kind,
        "environment": change.environment,
        "before": change.before,
        "after": change.after,
        "scope": {"fraction": change.scope.fraction, "random": change.scope.random},
        "pinnable": sorted(change.pinnable),
        "sightings": [
            {
                "source": sighting.source,
                "id": sighting.id,
                "effective_at": _time_text(sighting.effective_at),
                "precision": sighting.precision,
                "evidence": None
                if sighting.evidence is None
                else {
                    "word": sighting.evidence.word,
                    "detail": detail_as_plain(sighting.evidence),
                },
            }
            for sighting in change.sightings
        ],
    }
    # ASCII only, so no character of a finding can end the line a change is written on.
    return json.dumps(document, ensure_ascii=True, allow_nan=False)


def _field(holder: dict[str, Any], name: str, where: str) -> Any:
    if name not in holder:
        raise InvalidChange(f"{where} has no {name}")
    return holder[name]


def _read_time(value: Any) -> datetime:
    if not isinstance(value, str) or _TIME.fullmatch(value) is None:
        raise InvalidChange("a sighting's effective_at is not an ISO 8601 time in UTC with a Z")
    try:
        return datetime.fromisoformat(value[:-1]).replace(tzinfo=UTC)
    except ValueError as failed:
        raise InvalidChange("a sighting's effective_at is not a time") from failed


def _read_sighting(value: Any) -> Sighting:
    if not isinstance(value, dict):
        raise InvalidChange("a sighting is not a JSON object")
    judged = _field(value, "evidence", "a sighting")
    if judged is None:
        evidence = None
    elif isinstance(judged, dict):
        evidence = Evidence(
            word=_field(judged, "word", "a sighting's evidence"),
            detail=_field(judged, "detail", "a sighting's evidence"),
        )
    else:
        raise InvalidChange("a sighting's evidence is not a JSON object or null")
    return Sighting(
        source=_field(value, "source", "a sighting"),
        id=_field(value, "id", "a sighting"),
        effective_at=_read_time(_field(value, "effective_at", "a sighting")),
        precision=_field(value, "precision", "a sighting"),
        evidence=evidence,
    )


def from_json(text: str) -> Change:
    """Read one change. A key this version does not know is ignored at every level; a kind it
    does not know is refused; a newer major is refused before anything else is read."""
    if not isinstance(text, str):
        raise InvalidChange("a change is read from text")
    try:
        document = json.loads(text)
    except (ValueError, RecursionError) as failed:
        raise InvalidChange("the text is not one JSON object") from failed
    if not isinstance(document, dict):
        raise InvalidChange("the text is not one JSON object")

    schema = _field(document, "schema", "the change")
    matched = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if matched is None:
        raise InvalidChange(f"schema is not {_FORMAT_NAME}/<n>")
    try:
        major = int(matched.group(1))
    except ValueError:  # more digits than Python reads
        raise InvalidChange(f"schema is not {_FORMAT_NAME}/<n>") from None
    if major > _MAJOR:
        raise NewerFormat(
            f"the change is written in format {_FORMAT_NAME}/{major}, "
            f"and this reader knows {_FORMAT_NAME}/{_MAJOR}"
        )
    if schema != CHANGE_FORMAT:
        raise InvalidChange(f"schema is not a format this reader knows ({CHANGE_FORMAT})")

    scope = _field(document, "scope", "the change")
    if not isinstance(scope, dict):
        raise InvalidChange("scope is not a JSON object")
    pinnable = _field(document, "pinnable", "the change")
    if not isinstance(pinnable, list) or not all(isinstance(side, str) for side in pinnable):
        raise InvalidChange("pinnable is not a list of sides")
    sightings = _field(document, "sightings", "the change")
    if not isinstance(sightings, list):
        raise InvalidChange("sightings is not a list")

    change = Change(
        service=_field(document, "service", "the change"),
        kind=_field(document, "kind", "the change"),
        environment=_field(document, "environment", "the change"),
        before=_field(document, "before", "the change"),
        after=_field(document, "after", "the change"),
        scope=Scope(
            fraction=_field(scope, "fraction", "scope"),
            random=_field(scope, "random", "scope"),
        ),
        pinnable=frozenset(pinnable),
        sightings=tuple(_read_sighting(sighting) for sighting in sightings),
    )
    if _field(document, "key", "the change") != change.key:
        raise InvalidChange("key is not the one computed from environment, service, kind, after")
    return change


def public(change: Change) -> Change:
    """The change with every `Evidence.detail` emptied: the only form that may cross from the
    customer's side to anything else."""
    if not isinstance(change, Change):
        raise TypeError("public takes a Change")
    return Change(
        service=change.service,
        kind=change.kind,
        environment=change.environment,
        before=change.before,
        after=change.after,
        scope=change.scope,
        pinnable=change.pinnable,
        sightings=tuple(
            sighting
            if sighting.evidence is None
            else Sighting(
                source=sighting.source,
                id=sighting.id,
                effective_at=sighting.effective_at,
                precision=sighting.precision,
                evidence=Evidence(word=sighting.evidence.word, detail={}),
            )
            for sighting in change.sightings
        ),
    )
