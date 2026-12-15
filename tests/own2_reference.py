"""The slow reference for the GitHub source and the trace detector: what each must report, worked
out from plain values and never from the adapter.

GitHub: for each registered repo with a `github` key, every `success` status of every deployment
is one event. In each GitHub environment the successes are taken in the order of their time, and
of their status id where two share a second. Each one's `before` is the `sha` of the success just
before it in that environment, or `None` when there is none. A success whose `sha` equals the one
just before it changed nothing and reports nothing (CS1.5). Each service of the repo whose
`github_environments` has the deployment's environment as a key gets one change.

Traces: `detect`'s rules, written out again. How the event id's bytes are made is the adapter's
own, so the reference leaves the id out and the tests hold its shape and what it must tell apart.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from tests import own2_github as gh
from tests import own_reference as ref

Row = ref.Row
FULL = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
SHORT = re.compile(r"^[0-9a-f]{4,63}$")


class Fails(Exception):
    """What the reference raises where a poll must be an instrument error."""


# --- GitHub ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GitHubRepo:
    name: str  # the registered name
    slug: str  # owner/name
    services: tuple[tuple[str, Mapping[str, str]], ...]  # (service, github_environments)
    deployments: tuple[gh.Deployment, ...]
    readable: frozenset[str]  # the commits the clone can read
    known: tuple[str, ...] = ()  # every commit of the clone, to resolve a short id against


def resolved(sha: str, repo: GitHubRepo) -> str:
    """A full id as it stands; a short id to the one commit of the clone it begins; else a failure."""
    if FULL.match(sha):
        return sha
    if SHORT.match(sha):
        matches = [c for c in repo.known if c.startswith(sha) and c in repo.readable]
        if len(matches) == 1:
            return matches[0]
    raise Fails(f"a deployment's sha is not one commit: {sha!r}")


def github_rows(repos: Iterable[GitHubRepo]) -> list[Row]:
    rows: list[Row] = []
    for repo in repos:
        events: dict[str, list[tuple[datetime, int, gh.Deployment]]] = {}
        for d in repo.deployments:
            for s in d.statuses:
                if s.state == "success":
                    events.setdefault(d.environment, []).append((s.created_at, s.id, d))
        for environment, seen in events.items():
            listed = [
                (name, mapped[environment])
                for name, mapped in repo.services
                if environment in mapped
            ]
            previous: str | None = None
            for when, status_id, d in sorted(seen, key=lambda e: (e[0], e[1])):
                after = resolved(d.sha, repo)
                if after == previous:
                    continue
                for service, ours in listed:
                    sides = {
                        side
                        for side, sha in (("before", previous), ("after", after))
                        if sha in repo.readable
                    }
                    rows.append(
                        ref.row(
                            service,
                            previous,
                            after,
                            when,
                            f"gh-{d.id}-{status_id}",
                            environment=ours,
                            pinnable=sides,
                            source="github",
                            precision="exact",
                        )
                    )
                previous = after
    return ref.ordered(rows)


# --- traces ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Obs:
    """An observation as plain values, the same six facts as `Observation`."""

    at: datetime
    environment: str | None = None
    service_name: str | None = None
    service_version: str | None = None
    request_model: str | None = None
    response_model: str | None = None


@dataclass(frozen=True)
class Found:
    rows: tuple[Row, ...]  # each row's "id" is None: the reference leaves the id's bytes out
    unnamed: int
    unversioned: int
    no_environment: int


def is_identifier(text: str) -> bool:
    return ref.is_identifier(text)


def ident(text: str) -> str:
    """An identifier as it stands; anything else as `sha256:` and the hash of its UTF-8 text."""
    return (
        text
        if is_identifier(text)
        else "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    )


def given(text: str | None) -> str | None:
    """A fact that is missing or empty is not given."""
    return None if text is None or text == "" else text


def nameless(name: str | None) -> bool:
    return name is None or name == "" or name.startswith("unknown_service")


def settled(seq: Sequence[tuple[datetime, str]], settle: int) -> list[tuple[str, str, datetime]]:
    """The changes of one node over its observations in time order, as (before, after, at)."""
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
        if count >= settle:
            assert start is not None
            found.append((established, run, start))
            established, run, start, count = run, None, None, 0
    return found


def detect(
    observations: Iterable[Obs],
    *,
    settle: int,
    environment_when_missing: str | None,
    only: str | Sequence[str],
    names: Mapping[str, str] | None = None,
    order: Callable[[Obs], Any] | None = None,
) -> Found:
    """The reference detector. Each observation is counted in at most one of the three counts:
    with no usable name it is `unnamed`; named and with no environment, `no_environment`; named,
    with an environment and with neither a version nor a model pair, `unversioned`. A nameless
    observation gives no node at all, a model node included (CS2.33)."""
    names = dict(names or {})
    unnamed = unversioned = no_environment = 0
    nodes: dict[tuple[str, str, str], list[tuple[datetime, str]]] = {}
    for o in sorted(observations, key=order or (lambda o: o.at)):
        if nameless(o.service_name):
            unnamed += 1
            continue
        environment = given(o.environment) or environment_when_missing
        if environment is None:
            no_environment += 1
            continue
        version = given(o.service_version)
        request, response = given(o.request_model), given(o.response_model)
        paired = request is not None and response is not None
        if version is None and not paired:
            unversioned += 1
            continue
        if version is not None:
            assert o.service_name is not None
            name = names.get(o.service_name, o.service_name)
            nodes.setdefault((ident(environment), ident(name), "code_deploy"), []).append(
                (o.at, ident(version))
            )
        if paired:
            assert request is not None and response is not None
            nodes.setdefault((ident(environment), ident(request), "model"), []).append(
                (o.at, ident(response))
            )
    rows: list[Row] = []
    for (environment, name, kind), seq in nodes.items():
        if only != "all" and name not in only:
            continue
        for before, after, when in settled(seq, settle):
            rows.append(
                ref.row(
                    name,
                    before,
                    after,
                    when,
                    None,
                    kind=kind,
                    environment=environment,  # type: ignore[arg-type]
                    pinnable=ref.BOTH if kind == "model" else (),
                    source="otel",
                    precision="approximate",
                )
            )
    return Found(
        rows=tuple(ordered(rows)),
        unnamed=unnamed,
        unversioned=unversioned,
        no_environment=no_environment,
    )


def ordered(rows: Iterable[Row]) -> list[Row]:
    """CS1's order of changes (the time, then the key); the id is left out of the reference."""
    return sorted(rows, key=lambda r: (r["at"], ref.key_of(r)))


def without_ids(rows: Iterable[Row]) -> list[Row]:
    return [{**r, "id": None} for r in rows]
