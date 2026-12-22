"""The trace detector: a pure function of the observations it is given.

An observation is one fact from an imported span: at this time, in this environment, this
service ran this version, or this request model was answered by this response model. `detect`
reads nothing else: no clock, no file, no environment variable, no network.

The nodes:

- a service: an environment and a service name (after `names`); its version is
  `service.version`; kind `code_deploy`;
- a model: an environment and a request model; its version is the response model that answered
  it; kind `model`. A change of request model is a different node, never a change.

What is dropped, and counted, each observation in one count at most: with no
usable service name, `unnamed`, and it gives no node at all, a model node included; named
and with no environment (none given and no `environment_when_missing`), `no_environment`; named,
with an environment, and with neither a version nor a model pair, `unversioned`. An empty text
counts as none. A name, version, environment or model that is not an identifier is
`sha256:` and the SHA-256 of its UTF-8 text.

When a version has changed: a node's established version starts as its first
observation's, which reports nothing; another version starts a run; once `settle` observations in
a row carry it, it is established and reported, at the time of the run's first observation. Any
other version before then ends the run, and one that is neither the established version nor the
run's starts a run of its own.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from poisson_graph import Change, Scope, Sighting

_ZERO = timedelta(0)
_ALL = "all"
_IDENTIFIER_MAX = 200
_UNKNOWN_SERVICE = "unknown_service"
_SCOPE = Scope(fraction=1.0, random=None)
_BOTH = frozenset({"before", "after"})
_NONE: frozenset[str] = frozenset()


def _is_identifier(value: object) -> bool:
    """The core's identifier: 1 to 200 characters of printable ASCII, no space, no line break."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= _IDENTIFIER_MAX
        and all("\x21" <= ch <= "\x7e" for ch in value)
    )


def _ident(text: str) -> str:
    """An identifier as it stands; anything else as `sha256:` and the hash of its UTF-8 text. A
    lone surrogate is encoded as it stands, as the map hashes a name, so the two hashes agree."""
    if _is_identifier(text):
        return text
    return "sha256:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _given(text: str | None) -> str | None:
    """A fact that is missing or empty is not given."""
    return None if text is None or text == "" else text


@dataclass(frozen=True, kw_only=True)
class Observation:
    """One fact from an imported span. Every field is keyword-only and has no default.
    `at` is the span's start, a timezone-aware time in UTC; a time with no zone, or with another
    offset, is refused."""

    at: datetime
    environment: str | None  # deployment.environment.name
    service_name: str | None  # service.name
    service_version: str | None  # service.version
    request_model: str | None  # gen_ai.request.model
    response_model: str | None  # gen_ai.response.model

    def __post_init__(self) -> None:
        if not isinstance(self.at, datetime):
            raise TypeError("an observation's time is not a datetime")
        if self.at.tzinfo is None or self.at.utcoffset() != _ZERO:
            raise ValueError("an observation's time is not a timezone-aware time in UTC")
        for text in (
            self.environment,
            self.service_name,
            self.service_version,
            self.request_model,
            self.response_model,
        ):
            if text is not None and not isinstance(text, str):
                raise TypeError("an observation's fact is neither text nor None")


@dataclass(frozen=True)
class Detected:
    """What `detect` found: the changes, in the core's order, and the observations it dropped."""

    changes: tuple[Change, ...]
    unnamed: int  # observations with no usable service name
    unversioned: int  # named, with no version and no model pair
    no_environment: int  # dropped for want of an environment


@dataclass(frozen=True)
class Settings:
    settle: int
    environment_when_missing: str | None
    only: frozenset[str] | None  # None: "all"
    names: Mapping[str, str]


def read_settings(*, settle: Any, environment_when_missing: Any, only: Any, names: Any) -> Settings:
    """The settings, checked: refused by `TraceSource` when it is built and by `detect`.
    A refusal is one line and shows no name it was given."""
    if isinstance(settle, bool) or not isinstance(settle, int):
        raise TypeError("settle is not a whole number")
    if settle < 1:
        raise ValueError("settle is not 1 or more")
    if environment_when_missing is not None and not _is_identifier(environment_when_missing):
        raise ValueError("environment_when_missing is neither None nor an identifier")
    chosen: frozenset[str] | None
    if isinstance(only, str):
        if only != _ALL:
            raise ValueError('only is neither "all" nor a list of names')
        chosen = None
    elif isinstance(only, (list, tuple, set, frozenset)):
        if not all(isinstance(name, str) for name in only):
            raise TypeError("only holds something that is not a name")
        # a node is named by the name its change carries: an entry that is not an identifier
        # is hashed as that name is, so a name written as the traces write it is found
        chosen = frozenset(_ident(name) for name in only)
    else:
        raise TypeError('only is neither "all" nor a list of names')
    mapped: dict[str, str] = {}
    if names is not None:
        if not isinstance(names, Mapping):
            raise TypeError("names is not a mapping")
        for given, ours in names.items():
            if not isinstance(given, str) or not _is_identifier(ours):
                raise ValueError("names maps something that is not a name to an identifier")
            mapped[given] = ours
    return Settings(
        settle=settle,
        environment_when_missing=environment_when_missing,
        only=chosen,
        names=mapped,
    )


def _arrival_free(o: Observation) -> tuple[Any, ...]:
    """The order observations are taken in: their time, then their facts, so that observations
    that share an instant are taken in one fixed order whatever order they arrived in.
    An empty fact sorts as a missing one, which it is."""
    return (
        o.at,
        o.environment or "",
        o.service_name or "",
        o.service_version or "",
        o.request_model or "",
        o.response_model or "",
    )


def _stamp(when: datetime) -> str:
    """The time to the microsecond, written out by hand: no clock or time function is used."""
    w = when.astimezone(UTC)
    return (
        f"{w.year:04d}-{w.month:02d}-{w.day:02d}T{w.hour:02d}:{w.minute:02d}:{w.second:02d}"
        f".{w.microsecond:06d}Z"
    )


def event_id(environment: str, name: str, kind: str, before: str, after: str, at: datetime) -> str:
    """The event id: `ob-` and 16 hexadecimal characters of the SHA-256 of the environment, the
    node's name, the kind, `before`, `after` and the run's first time (to the microsecond), each
    followed by one zero byte. The node is named by the name its change carries."""
    digest = hashlib.sha256()
    for part in (environment, name, kind, before, after, _stamp(at)):
        digest.update(part.encode("utf-8") + b"\x00")
    return "ob-" + digest.hexdigest()[:16]


def _settled(seq: list[tuple[datetime, str]], settle: int) -> list[tuple[str, str, datetime]]:
    """The settling rule over one node's observations in order: each change as (before, after,
    at)."""
    if not seq:
        return []
    established = seq[0][1]
    run: str | None = None
    start: datetime | None = None
    count = 0
    found: list[tuple[str, str, datetime]] = []
    for when, version in seq[1:]:
        if run is not None and version == run:
            count += 1
        elif version == established:
            run, start, count = None, None, 0
            continue
        else:
            run, start, count = version, when, 1
        if count >= settle and run is not None and start is not None:
            found.append((established, run, start))
            established, run, start, count = run, None, None, 0
    return found


def run_detect(observations: Iterable[Any], settings: Settings) -> Detected:
    taken = list(observations)
    if not all(isinstance(o, Observation) for o in taken):
        raise TypeError("detect was given something that is not an Observation")
    unnamed = unversioned = no_environment = 0
    nodes: dict[tuple[str, str, str], list[tuple[datetime, str]]] = {}
    for o in sorted(taken, key=_arrival_free):
        name = _given(o.service_name)
        if name is None or name.startswith(_UNKNOWN_SERVICE):
            unnamed += 1
            continue
        environment = _given(o.environment) or settings.environment_when_missing
        if environment is None:
            no_environment += 1
            continue
        version = _given(o.service_version)
        request, response = _given(o.request_model), _given(o.response_model)
        if version is None and (request is None or response is None):
            unversioned += 1
            continue
        where = _ident(environment)
        if version is not None:
            node = (where, _ident(settings.names.get(name, name)), "code_deploy")
            nodes.setdefault(node, []).append((o.at, _ident(version)))
        if request is not None and response is not None:
            nodes.setdefault((where, _ident(request), "model"), []).append((o.at, _ident(response)))
    changes: list[Change] = []
    for (environment, name, kind), seq in nodes.items():
        if settings.only is not None and name not in settings.only:
            continue
        for before, after, at in _settled(seq, settings.settle):
            changes.append(
                Change(
                    service=name,
                    kind=kind,
                    environment=environment,
                    before=before,
                    after=after,
                    scope=_SCOPE,
                    pinnable=_BOTH if kind == "model" else _NONE,
                    sightings=(
                        Sighting(
                            source="otel",
                            id=event_id(environment, name, kind, before, after, at),
                            effective_at=at,
                            precision="approximate",
                            evidence=None,
                        ),
                    ),
                )
            )
    changes.sort(key=lambda c: (c.effective_at, c.key, c.sightings[0].id))
    return Detected(
        changes=tuple(changes),
        unnamed=unnamed,
        unversioned=unversioned,
        no_environment=no_environment,
    )


def detect(
    observations: Iterable[Observation],
    *,
    settle: int,
    environment_when_missing: str | None,
    only: str | Iterable[str],
    names: Mapping[str, str] | None = None,
) -> Detected:
    """The changes a list of observations shows, and what was dropped.
    The same observations in any order of arrival give the same result (CS2.34)."""
    settings = read_settings(
        settle=settle, environment_when_missing=environment_when_missing, only=only, names=names
    )
    return run_detect(observations, settings)
