"""The GitHub source, `poisson_upstream_git:GitHubSource` (CS2 §8).

For each registered repo with a `github` key (`owner/name`), it reads the repo's deployments and
their statuses from GitHub's REST API, with the token in the environment variable `token_env`
names, read at the moment of each poll and never kept (CS2.11).

**The event** is one deployment status whose state is `success`, at that status's time,
`exact`. In each GitHub environment the successes are taken in the order of their time, and of
GitHub's status id where two share a second (ruling S7). Each one's `before` is the commit of the
success just before it in that environment, or `None` when there is none. A success whose commit
equals the one just before it changed nothing and reports nothing (CS1.5). Each service of the
repo whose `github_environments` has the deployment's environment as a key gets one change, under
the environment that key maps to; a GitHub environment no service lists reports nothing.

**What is read.** Every page of the repo's deployments, by the `Link` header GitHub gives, since
nothing here relies on the order GitHub lists them in (ruling 6 of 2026-11-17). The statuses,
every page, of each deployment created back to `since` less `lookback_s` (how long a deploy may
take), and then of older deployments, newest made first, until the success just before the
interval's first one in each environment is found, or no older deployment could have one. Only a
success that came within `lookback_s` of its deployment's making, counted from the deployment's
`created_at` and exactly `lookback_s` included, is ever taken as `before` (ruling F1); a slower
deploy is outside what this source promises (ruling F2). Every request names the REST API version
2022-11-28 (ruling L2) and has a 30-second timeout (ruling 4 of 2026-11-18).

**Refusals**, each an instrument error for the whole poll, with nothing from any list kept
(CS2.24): a poll whose interval starts more than 90 days before this machine's clock, since GitHub
keeps statuses no longer (ruling L5), and then nothing is asked; the token's variable unset or
empty (S12), and then nothing is asked; no network; any
answer that is not a 2xx, a redirect (never followed, S9) and a rate limit included; a 2xx that is
not a list (S10); a page that could not be read; a `sha` that is not one commit (S8). A clone the
source cannot find or read offers nothing to pin, and the poll still succeeds (S11).

Nothing GitHub answers, no URL, no token and no header is put in an exception, a log line or a
change (§4.6, CS2.39): a failure is one plain line of this module's own. The network library is
imported when a poll asks GitHub something, never when the module is imported (CS2.7).
"""

from __future__ import annotations

import ipaddress
import json
import math
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit

from poisson_upstream import Change, Pin, Scope, Sighting, SourceInfo

from ._branch import commit_pin
from ._git import HEX, SHORTEST, Clone, Failed, guarded, is_full_id
from ._registry import Refusal, Repo, is_identifier, read_registry

INFO = SourceInfo(
    name="github",
    kinds=frozenset({"code_deploy"}),
    modes=frozenset({"poll"}),
    precision="exact",
    pins=True,
    judges=False,
)
UNKNOWN_SCOPE = Scope(fraction=1.0, random=None)
PER_PAGE = 100  # GitHub's largest page
TIMEOUT_S = 30
USER_AGENT = "poisson-upstream"
API_VERSION = "2022-11-28"  # the REST API version this source was written against (ruling L2)
KEPT = timedelta(days=90)  # how long GitHub keeps a deployment's statuses (ruling L5)

#: `owner/name`: GitHub's own characters, one slash, no `.` or `..` part (ruling S13).
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\Z")
_NAME = re.compile(r"[A-Za-z0-9._-]+\Z")
_LINK = re.compile(r'<([^>]*)>\s*;\s*rel="?([^";]*)"?')


def _is_slug(value: object) -> bool:
    if not isinstance(value, str) or value.count("/") != 1:
        return False
    owner, name = value.split("/")
    return bool(_OWNER.match(owner)) and bool(_NAME.match(name)) and name not in (".", "..")


def _is_local(host: str) -> bool:
    """Whether a host, as it is written, is this machine: no name is looked up."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class Api:
    """Where GitHub's REST API is: `https`, or plain `http` to this machine only (ruling S15)."""

    scheme: str
    host: str
    port: int | None
    path: str  # with no slash at its end

    @property
    def origin(self) -> tuple[str, str, int]:
        return _origin(self.scheme, self.host, self.port)


def _origin(scheme: str, host: str, port: int | None) -> tuple[str, str, int]:
    """A scheme, a host and a port, the port written out when the URL left it to the scheme."""
    return (scheme, host, port if port is not None else (443 if scheme == "https" else 80))


def read_api(api: object) -> Api:
    """S14: an `http` or `https` URL. A refusal does not repeat it: its path may hold anything."""
    if not isinstance(api, str):
        raise TypeError("api is not a URL")
    try:
        parts = urlsplit(api)
        port = parts.port
        host = parts.hostname or ""
    except ValueError:
        raise ValueError("api is not a URL") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        raise ValueError("api is not an http or https URL")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise ValueError("api holds a user, a query or a fragment, which it may not")
    if scheme == "http" and not _is_local(host):
        raise ValueError("api is plain http to a machine other than this one")
    return Api(scheme=scheme, host=host, port=port, path=parts.path.rstrip("/"))


@dataclass(frozen=True)
class Watched:
    """A registered repo GitHub is asked about, and how its GitHub environments map to ours."""

    repo: Repo
    slug: str
    mapped: tuple[tuple[str, str, str], ...]  # (GitHub environment, service, our environment)

    @property
    def environments(self) -> frozenset[str]:
        return frozenset(github for github, _, _ in self.mapped)


def _watched(repo: Repo) -> Watched | None:
    """S13: the repo's `github` and its services' `github_environments`, checked. A refusal
    names the repo by its registered name and shows neither the slug nor an environment's name."""
    if repo.github is None:
        if any(service.github_environments is not None for service in repo.services):
            _check_environments(repo)
        return None
    if not _is_slug(repo.github):
        raise Refusal(f"repo {repo.name}: github is not owner/name")
    return Watched(repo=repo, slug=repo.github, mapped=_check_environments(repo))


def _check_environments(repo: Repo) -> tuple[tuple[str, str, str], ...]:
    mapped: list[tuple[str, str, str]] = []
    for service in repo.services:
        given = service.github_environments
        if given is None:
            continue
        if not isinstance(given, Mapping):
            raise Refusal(
                f"repo {repo.name}: the service {service.service} has github_environments that"
                " are not a mapping"
            )
        for github, ours in given.items():
            if not isinstance(github, str) or github == "" or not is_identifier(ours):
                raise Refusal(
                    f"repo {repo.name}: the service {service.service} maps a GitHub environment"
                    " that is not a name, or maps one to a name that is not an identifier"
                )
            mapped.append((github, service.service, ours))
    return tuple(mapped)


def _read_lookback(lookback_s: object) -> float:
    """S14: a finite number of seconds, 0 or more, and not a bool."""
    if isinstance(lookback_s, bool) or not isinstance(lookback_s, (int, float)):
        raise TypeError("lookback_s is not a number of seconds")
    if not math.isfinite(lookback_s) or lookback_s < 0:
        raise ValueError("lookback_s is not a finite number of seconds, 0 or more")
    return float(lookback_s)


def _read_token_env(token_env: object) -> str:
    """S14: a non-empty name."""
    if not isinstance(token_env, str):
        raise TypeError("token_env is not the name of an environment variable")
    if token_env == "" or "=" in token_env or "\x00" in token_env:
        raise ValueError("token_env is not the name of an environment variable")
    return token_env


# --- what GitHub answered ---------------------------------------------------------------------


@dataclass(frozen=True)
class Deployment:
    id: int
    sha: str
    environment: str
    created_at: datetime


@dataclass(frozen=True)
class Success:
    at: datetime
    status_id: int
    deployment: Deployment

    @property
    def order(self) -> tuple[datetime, int]:
        return (self.at, self.status_id)


def _number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Failed("GitHub answered with an id that is not a number")
    return value


def _time(value: object) -> datetime:
    if not isinstance(value, str):
        raise Failed("GitHub answered with a time that could not be read")
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        raise Failed("GitHub answered with a time that could not be read") from None
    if when.tzinfo is None:
        raise Failed("GitHub answered with a time that names no zone")
    return when.astimezone(UTC)


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise Failed("GitHub answered with a field that is not text where text was due")
    return value


def _deployment(item: object) -> Deployment:
    if not isinstance(item, Mapping):
        raise Failed("GitHub answered with a deployment that is not an object")
    return Deployment(
        id=_number(item.get("id")),
        sha=_text(item.get("sha")),
        environment=_text(item.get("environment")),
        created_at=_time(item.get("created_at")),
    )


def _successes(items: Sequence[object], deployment: Deployment) -> list[Success]:
    found: list[Success] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise Failed("GitHub answered with a status that is not an object")
        status_id = _number(item.get("id"))
        state = _text(item.get("state"))
        when = _time(item.get("created_at"))
        if state == "success":
            found.append(Success(at=when, status_id=status_id, deployment=deployment))
    return found


class Asker:
    """Asks GitHub for whole lists, one request at a time, each on a connection of its own."""

    def __init__(self, api: Api, token: str) -> None:
        self.api = api
        self.token = token

    def _get(self, path_and_query: str) -> tuple[int, bytes, str | None]:
        import http.client  # here, and never when the module is imported (CS2.7)

        connection: http.client.HTTPConnection
        if self.api.scheme == "https":
            import ssl

            connection = http.client.HTTPSConnection(
                self.api.host,
                self.api.port,
                timeout=TIMEOUT_S,
                context=ssl.create_default_context(),
            )
        else:
            connection = http.client.HTTPConnection(self.api.host, self.api.port, timeout=TIMEOUT_S)
        failed = False
        status, body, link = 0, b"", None
        try:
            connection.request(
                "GET",
                path_and_query,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "User-Agent": USER_AGENT,
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": API_VERSION,
                },
            )
            answer = connection.getresponse()
            status, body, link = answer.status, answer.read(), answer.getheader("Link")
        except Exception:  # noqa: BLE001 - whatever it was, its words are not repeated
            failed = True
        finally:
            connection.close()
        if failed:
            raise Failed("GitHub could not be reached, or did not answer whole")
        return status, body, link

    def _next(self, link: str | None) -> str | None:
        """The `next` page the `Link` header names, which must be under the API it was given, so
        the token is never sent anywhere else."""
        if not link:
            return None
        for target, rel in _LINK.findall(link):
            assert isinstance(target, str) and isinstance(rel, str)
            if "next" not in rel.split():
                continue
            try:
                parts = urlsplit(target)
                port = parts.port
            except ValueError:
                raise Failed("GitHub named a next page that is not a URL") from None
            same = _origin(parts.scheme.lower(), parts.hostname or "", port) == self.api.origin
            if not same or not parts.path.startswith(self.api.path + "/"):
                raise Failed("GitHub named a next page outside the API this source was given")
            return parts.path + (f"?{parts.query}" if parts.query else "")
        return None

    def whole_list(self, path: str, what: str) -> list[object]:
        """Every page of a list. Any page that is not a 2xx answer holding a JSON list fails the
        whole list (CS2.24); a redirect is never followed (S9)."""
        items: list[object] = []
        asked: set[str] = set()
        at: str | None = f"{self.api.path}{path}?{urlencode({'per_page': PER_PAGE})}"
        while at is not None:
            if at in asked:
                raise Failed(f"GitHub named a page of {what} twice")
            asked.add(at)
            status, body, link = self._get(at)
            if not 200 <= status < 300:
                raise Failed(f"GitHub answered a request for {what} with something but success")
            try:
                page = json.loads(body)
            except ValueError:
                page = None
            if not isinstance(page, list):
                raise Failed(f"GitHub answered a request for {what} with something but a list")
            items += page
            at = self._next(link)
        return items


class GitHubSource:
    """Deploys GitHub records as successful deployment statuses, at exact times."""

    def __init__(
        self,
        *,
        repos: Any,
        token_env: str,
        lookback_s: float,
        api: str = "https://api.github.com",
    ) -> None:
        self._repos = read_registry(repos)  # every defect of §4.1, as every source (ruling 3)
        self._watched = tuple(w for w in (_watched(repo) for repo in self._repos) if w is not None)
        self._token_env = _read_token_env(token_env)
        self._lookback = timedelta(seconds=_read_lookback(lookback_s))
        self._api = read_api(api)

    def describe(self) -> SourceInfo:
        return INFO

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        return guarded(lambda: self._poll(since, until))

    def pin(self, *, change: Change, side: str) -> Pin | None:
        """§5.4, as for the branch and pipeline sources: the side's commit, when the clone of the
        repo that registers the service holds it at the moment of asking."""
        return guarded(lambda: commit_pin(self._repos, change, side))

    def _poll(self, since: datetime, until: datetime) -> list[Change]:
        # L5: GitHub keeps statuses for 90 days, so an interval that starts further back than that
        # from this machine's clock cannot be answered whole. Refused before anything is asked.
        if since < datetime.now(UTC) - KEPT:
            raise Failed("the poll starts more than 90 days back, beyond what GitHub keeps")
        token = os.environ.get(self._token_env)  # at the moment of use; never kept
        if not token:
            raise Failed("the variable named for the GitHub token is unset or empty")
        asker = Asker(self._api, token)
        found: list[Change] = []
        for watched in self._watched:  # one repo's failure fails the whole poll
            found += self._repo_changes(asker, watched, since, until)
        found.sort(key=lambda c: (c.effective_at, c.key, c.sightings[0].id))
        return found

    def _repo_changes(
        self, asker: Asker, watched: Watched, since: datetime, until: datetime
    ) -> list[Change]:
        listed = asker.whole_list(f"/repos/{watched.slug}/deployments", "deployments")
        deployments: dict[int, Deployment] = {}
        for item in listed:
            d = _deployment(item)
            deployments.setdefault(d.id, d)
        relevant = [d for d in deployments.values() if d.environment in watched.environments]
        lower = since - self._lookback
        recent = sorted((d for d in relevant if d.created_at >= lower), key=lambda d: d.id)
        older = sorted(
            (d for d in relevant if d.created_at < lower),
            key=lambda d: (d.created_at, d.id),
            reverse=True,
        )

        def successes_of(d: Deployment) -> list[Success]:
            path = f"/repos/{watched.slug}/deployments/{d.id}/statuses"
            items = asker.whole_list(path, "statuses")
            return _successes(items, d)

        by_environment: dict[str, list[Success]] = {}
        for d in recent:
            for s in successes_of(d):
                by_environment.setdefault(d.environment, []).append(s)
        older_read: dict[int, list[Success]] = {}
        clone = Clone(watched.repo)
        resolved: dict[str, str] = {}
        events: list[tuple[Success, str | None, str]] = []
        for environment in sorted(by_environment):
            seen = sorted(by_environment[environment], key=lambda s: s.order)
            inside = [s for s in seen if since <= s.at < until]
            if not inside:
                continue
            first = inside[0].order
            earlier = [s for s in seen if s.order < first and self._quick(s)]
            best = earlier[-1] if earlier else None
            for d in older:
                if d.environment != environment:
                    continue
                if best is not None and d.created_at + self._lookback < best.at:
                    break  # no deployment made this early can have succeeded later than `best`
                if d.id not in older_read:
                    older_read[d.id] = successes_of(d)
                for s in older_read[d.id]:
                    if not self._quick(s):
                        continue  # F1: slower than lookback_s, never `before`
                    if s.order < first and (best is None or s.order > best.order):
                        best = s
            previous = None if best is None else self._full(best.deployment.sha, clone, resolved)
            for s in inside:
                after = self._full(s.deployment.sha, clone, resolved)
                if after != previous:
                    events.append((s, previous, after))
                previous = after
        if not events:
            return []
        try:
            readable = clone.readable(
                {sha for _, before, after in events for sha in (before, after) if sha}
            )
        except Failed:
            readable = set()  # a clone that cannot be read offers nothing to pin (S11)
        found: list[Change] = []
        for s, before, after in events:
            pinnable = frozenset(
                side for side, sha in (("before", before), ("after", after)) if sha in readable
            )
            for github, service, ours in watched.mapped:
                if github != s.deployment.environment:
                    continue
                found.append(
                    Change(
                        service=service,
                        kind="code_deploy",
                        environment=ours,
                        before=before,
                        after=after,
                        scope=UNKNOWN_SCOPE,
                        pinnable=pinnable,
                        sightings=(
                            Sighting(
                                source="github",
                                id=f"gh-{s.deployment.id}-{s.status_id}",
                                effective_at=s.at,
                                precision="exact",
                                evidence=None,
                            ),
                        ),
                    )
                )
        return found

    def _quick(self, s: Success) -> bool:
        """F1 and ruling 1 of 2026-11-18 (Session A's last four): a success that came within
        `lookback_s` of its deployment's making, exactly `lookback_s` included."""
        return s.at - s.deployment.created_at <= self._lookback

    @staticmethod
    def _full(sha: str, clone: Clone, resolved: dict[str, str]) -> str:
        """S8: a full id as it stands, even one the clone does not hold; a short id to the one
        commit of the clone it names. Anything else, capitals included, fails the poll, and
        nothing that is not lowercase hexadecimal ever reaches git (CS2.40)."""
        if is_full_id(sha):
            return sha
        if sha not in resolved:
            found = None
            if HEX.match(sha) and len(sha) >= SHORTEST:
                found = clone.resolve_short(sha)
            if found is None:
                raise Failed("GitHub named a deployed commit that is not exactly one commit")
            resolved[sha] = found
        return resolved[sha]
