"""A fake of GitHub's REST API for deployments, served on this machine only (127.0.0.1), for the
tests of the GitHub source (`GitHubSource`).

The source is pointed at it through its own `api` setting, so nothing about how the source makes
its requests is assumed: it may follow the `Link` header or count pages itself, ask for any page
size up to GitHub's 100, filter by environment or not. The fake answers the way GitHub's
REST API documentation says GitHub answers:

- `GET /repos/{owner}/{repo}/deployments`: the repository's deployments, newest first, as JSON
  objects of the documented shape; `per_page` (default 30, at most 100) and `page` (default 1);
  the filters `sha`, `ref`, `task` and `environment`.
- `GET /repos/{owner}/{repo}/deployments/{id}` and `.../deployments/{id}/statuses`, newest first,
  paged the same way; `.../statuses/{status_id}`.
- The same under `/repositories/{repository id}/...`, which is the form GitHub writes in the
  `Link` header of a paged answer.
- A `Link` header on every paged answer with more than one page (`next`, `last`, `first`, `prev`).
- `x-ratelimit-*` headers on every answer.
- `404` with no `Authorization` header, as GitHub answers for a private repository it will not
  confirm; `401` for a token that is not the one it holds (`Authorization: Bearer <token>` or
  `token <token>`); `403` without a `User-Agent`; `404` for a repository or a deployment it does
  not hold.
- Every field of a deployment, a status and their `creator` (a "simple user") that GitHub's
  reference pages list, `performed_via_github_app` included (`null`, as GitHub writes a blank
  field). Checked against those pages on 2026-11-16.

A test can make any one request fail (`Fault`): a status and a body, a rate limit, a redirect, or
a connection closed with no answer. Every request is kept, with its headers.
"""

from __future__ import annotations

import contextlib
import http.server
import json
import socket
import threading
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests import helpers as h

T0 = h.T0
at = h.at


def stamp(when: datetime) -> str:
    """GitHub's time: ISO 8601, to the second, with a `Z`."""
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Status:
    """One deployment status. `id` is GitHub's, unique across the whole fake and rising with time."""

    id: int
    state: str
    created_at: datetime
    description: str = "Deployment finished"
    creator: str = "deploy-bot"
    target_url: str = ""
    log_url: str = ""
    environment_url: str = ""


@dataclass
class Deployment:
    id: int
    sha: str
    environment: str
    created_at: datetime
    statuses: list[Status] = field(default_factory=list)
    ref: str = "main"
    task: str = "deploy"
    description: str = "Deploy request from the pipeline"
    creator: str = "deploy-bot"
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class Fault:
    """How one kind of request is answered instead of the usual answer.

    `where` is `deployments` (a page of the list), `statuses` (a page of one deployment's
    statuses) or `any`; `slug`, `page` and `deployment` narrow it when given. `status` and `body`
    are the answer; `headers` are added. `close` drops the connection with no answer. `times` is
    how many requests it answers (None: all of them).
    """

    where: str = "any"
    slug: str | None = None
    page: int | None = None
    deployment: int | None = None
    status: int = 500
    body: Any = None
    headers: Mapping[str, str] = field(default_factory=dict)
    close: bool = False
    times: int | None = None


@dataclass
class Request:
    path: str
    headers: dict[str, str]

    @property
    def authorization(self) -> str:
        return self.headers.get("authorization", "")


def user(login: str, api: str) -> dict[str, Any]:
    """The documented shape of a "simple user", as a deployment's or a status's `creator`."""
    at_user = f"{api}/users/{login}"
    return {
        "name": None,
        "email": None,
        "login": login,
        "id": 1,
        "node_id": "MDQ6VXNlcjE=",
        "avatar_url": "https://avatars.example.invalid/u/1",
        "gravatar_id": "",
        "url": at_user,
        "html_url": f"https://github.example.invalid/{login}",
        "followers_url": f"{at_user}/followers",
        "following_url": f"{at_user}/following{{/other_user}}",
        "gists_url": f"{at_user}/gists{{/gist_id}}",
        "starred_url": f"{at_user}/starred{{/owner}}{{/repo}}",
        "subscriptions_url": f"{at_user}/subscriptions",
        "organizations_url": f"{at_user}/orgs",
        "repos_url": f"{at_user}/repos",
        "events_url": f"{at_user}/events{{/privacy}}",
        "received_events_url": f"{at_user}/received_events",
        "type": "User",
        "site_admin": False,
        "user_view_type": "public",
    }


class FakeGitHub:
    """The fake API. `repos` maps `owner/name` to its deployments. Start it with `with`."""

    def __init__(
        self,
        repos: Mapping[str, Sequence[Deployment]] | None = None,
        *,
        token: str = "a-github-token-for-the-tests",
        prefix: str = "",
        faults: Sequence[Fault] = (),
    ) -> None:
        self.repos: dict[str, list[Deployment]] = {
            slug: list(deps) for slug, deps in (repos or {}).items()
        }
        self.token = token
        self.prefix = prefix.rstrip("/")
        self.faults = list(faults)
        self.requests: list[Request] = []
        self._lock = threading.Lock()
        self._used: dict[int, int] = {}
        self.remaining = 5000
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
                outer._answer(self)

            def log_message(self, *args: Any) -> None:
                return

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.root = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def api(self) -> str:
        """What the source is given as its `api` setting."""
        return self.root + self.prefix

    def __enter__(self) -> FakeGitHub:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)

    # --- what the tests read -------------------------------------------------------------------

    def asked(self, where: str | None = None) -> list[Request]:
        with self._lock:
            seen = list(self.requests)
        return [r for r in seen if where is None or where in r.path]

    # --- answering ------------------------------------------------------------------------------

    def _ids(self) -> dict[int, str]:
        return {number: slug for number, slug in enumerate(sorted(self.repos), start=1000)}

    def _answer(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        parsed = urllib.parse.urlsplit(handler.path)
        query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
        headers = {k.lower(): v for k, v in handler.headers.items()}
        length = int(headers.get("content-length", "0") or "0")
        if length:
            handler.rfile.read(length)
        with self._lock:
            self.requests.append(Request(path=parsed.path, headers=headers))
        status, body, extra, close = self._route(parsed.path, query, headers)
        if close:
            with contextlib.suppress(OSError):
                handler.connection.shutdown(socket.SHUT_RDWR)
            handler.close_connection = True
            return
        data = b"" if body is None else json.dumps(body).encode("utf-8")
        handler.send_response(status)
        with self._lock:
            self.remaining = max(0, self.remaining - 1)
            remaining = self.remaining
        base = {
            "Content-Type": "application/json; charset=utf-8",
            "Content-Length": str(len(data)),
            "X-GitHub-Api-Version-Selected": "2022-11-28",
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": str(remaining),
            "x-ratelimit-reset": str(int((T0 + timedelta(hours=1)).timestamp())),
            "x-ratelimit-used": str(5000 - remaining),
            "x-ratelimit-resource": "core",
        }
        base.update(extra)
        for name, value in base.items():
            handler.send_header(name, value)
        handler.end_headers()
        if handler.command != "HEAD":
            handler.wfile.write(data)

    def _fault(
        self, where: str, slug: str | None, page: int, deployment: int | None
    ) -> Fault | None:
        with self._lock:
            for number, fault in enumerate(self.faults):
                if fault.where not in ("any", where):
                    continue
                if fault.slug is not None and fault.slug != slug:
                    continue
                if fault.page is not None and fault.page != page:
                    continue
                if fault.deployment is not None and fault.deployment != deployment:
                    continue
                used = self._used.get(number, 0)
                if fault.times is not None and used >= fault.times:
                    continue
                self._used[number] = used + 1
                return fault
        return None

    def _route(
        self,
        path: str,
        query: dict[str, str],
        headers: dict[str, str],
    ) -> tuple[int, Any, dict[str, str], bool]:
        def error(status: int, message: str) -> tuple[int, Any, dict[str, str], bool]:
            return (
                status,
                {
                    "message": message,
                    "documentation_url": "https://docs.github.com/rest",
                    "status": str(status),
                },
                {},
                False,
            )

        if not path.startswith(self.prefix + "/") and self.prefix:
            return error(404, "Not Found")
        rest = path[len(self.prefix) :].strip("/").split("/")
        if not headers.get("user-agent"):
            return error(
                403,
                "Request forbidden by administrative rules. Please make sure your request has a User-Agent header",
            )
        if not headers.get("authorization"):
            return error(404, "Not Found")
        scheme, _, given = headers.get("authorization", "").partition(" ")
        if scheme.lower() not in ("bearer", "token") or given.strip() != self.token:
            return error(401, "Bad credentials")
        # /repos/{owner}/{repo}/... or /repositories/{id}/...
        if len(rest) >= 3 and rest[0] == "repos":
            slug, tail = f"{rest[1]}/{rest[2]}", rest[3:]
        elif len(rest) >= 2 and rest[0] == "repositories" and rest[1].isdigit():
            slug, tail = self._ids().get(int(rest[1]), ""), rest[2:]
        else:
            return error(404, "Not Found")
        if slug not in self.repos:
            return error(404, "Not Found")
        repo_id = {s: n for n, s in self._ids().items()}[slug]
        page, per_page = self._paging(query)
        deployments = self.repos[slug]
        if tail == ["deployments"]:
            fault = self._fault("deployments", slug, page, None)
            if fault is not None:
                return self._faulted(fault)
            chosen = [
                d
                for d in deployments
                if all(
                    query.get(name) in (None, getattr(d, name))
                    for name in ("sha", "ref", "task", "environment")
                )
            ]
            chosen.sort(key=lambda d: (d.created_at, d.id), reverse=True)
            items = [self._deployment(slug, d) for d in chosen]
            return self._paged(
                items, page, per_page, query, f"{self.api}/repositories/{repo_id}/deployments"
            )
        if len(tail) >= 2 and tail[0] == "deployments" and tail[1].isdigit():
            found = [d for d in deployments if d.id == int(tail[1])]
            if not found:
                return error(404, "Not Found")
            d = found[0]
            if len(tail) == 2:
                return 200, self._deployment(slug, d), {}, False
            if tail[2:] == ["statuses"]:
                fault = self._fault("statuses", slug, page, d.id)
                if fault is not None:
                    return self._faulted(fault)
                statuses = sorted(d.statuses, key=lambda s: (s.created_at, s.id), reverse=True)
                items = [self._status(slug, d, s) for s in statuses]
                return self._paged(
                    items,
                    page,
                    per_page,
                    query,
                    f"{self.api}/repositories/{repo_id}/deployments/{d.id}/statuses",
                )
            if len(tail) == 4 and tail[2] == "statuses" and tail[3].isdigit():
                matched = [s for s in d.statuses if s.id == int(tail[3])]
                if matched:
                    return 200, self._status(slug, d, matched[0]), {}, False
            return error(404, "Not Found")
        return error(404, "Not Found")

    def _faulted(self, fault: Fault) -> tuple[int, Any, dict[str, str], bool]:
        body = fault.body if fault.body is not None else {"message": "Server Error"}
        return fault.status, body, dict(fault.headers), fault.close

    @staticmethod
    def _paging(query: Mapping[str, str]) -> tuple[int, int]:
        def number(name: str, default: int) -> int:
            try:
                value = int(query.get(name, default))
            except ValueError:
                return default
            return value if value >= 1 else default

        return number("page", 1), min(number("per_page", 30), 100)

    def _paged(
        self,
        items: list[Any],
        page: int,
        per_page: int,
        query: Mapping[str, str],
        link_base: str,
    ) -> tuple[int, Any, dict[str, str], bool]:
        pages = max(1, -(-len(items) // per_page))
        shown = items[(page - 1) * per_page : page * per_page]
        extra: dict[str, str] = {}
        if pages > 1:

            def url(number: int) -> str:
                kept = {k: v for k, v in query.items() if k != "page"}
                kept["page"] = str(number)
                return f"{link_base}?{urllib.parse.urlencode(kept)}"

            links = []
            if page < pages:
                links += [f'<{url(page + 1)}>; rel="next"', f'<{url(pages)}>; rel="last"']
            if page > 1:
                links += [f'<{url(1)}>; rel="first"', f'<{url(page - 1)}>; rel="prev"']
            extra["Link"] = ", ".join(links)
        return 200, shown, extra, False

    def _deployment(self, slug: str, d: Deployment) -> dict[str, Any]:
        base = f"{self.api}/repos/{slug}"
        return {
            "url": f"{base}/deployments/{d.id}",
            "id": d.id,
            "node_id": f"MDEwOkRlcGxveW1lbnR7{d.id}",
            "sha": d.sha,
            "ref": d.ref,
            "task": d.task,
            "payload": dict(d.payload),
            "original_environment": d.environment,
            "environment": d.environment,
            "description": d.description,
            "creator": user(d.creator, self.api),
            "created_at": stamp(d.created_at),
            "updated_at": stamp(max([d.created_at, *[s.created_at for s in d.statuses]])),
            "statuses_url": f"{base}/deployments/{d.id}/statuses",
            "repository_url": base,
            "transient_environment": False,
            "production_environment": d.environment == "production",
            "performed_via_github_app": None,
        }

    def _status(self, slug: str, d: Deployment, s: Status) -> dict[str, Any]:
        base = f"{self.api}/repos/{slug}"
        return {
            "url": f"{base}/deployments/{d.id}/statuses/{s.id}",
            "id": s.id,
            "node_id": f"MDE2OkRlcGxveW1lbnRTdGF0dXN7{s.id}",
            "state": s.state,
            "creator": user(s.creator, self.api),
            "description": s.description,
            "environment": d.environment,
            "target_url": s.target_url,
            "created_at": stamp(s.created_at),
            "updated_at": stamp(s.created_at),
            "deployment_url": f"{base}/deployments/{d.id}",
            "repository_url": base,
            "environment_url": s.environment_url,
            "log_url": s.log_url,
            "performed_via_github_app": None,
        }


# --- building deployments -------------------------------------------------------------------------


class Ids:
    """Hands out GitHub's ids: deployments and statuses each count up, as GitHub's do."""

    def __init__(self, deployment: int = 4100, status: int = 91000) -> None:
        self._deployment = deployment
        self._status = status

    def deployment(self) -> int:
        self._deployment += 1
        return self._deployment

    def status(self) -> int:
        self._status += 1
        return self._status


def deployed(
    ids: Ids,
    sha: str,
    *,
    environment: str = "production",
    created: datetime,
    states: Sequence[tuple[str, datetime]] = (),
    **more: Any,
) -> Deployment:
    """A deployment created at `created`, with its statuses in the order given."""
    d = Deployment(
        id=ids.deployment(), sha=sha, environment=environment, created_at=created, **more
    )
    d.statuses = [Status(id=ids.status(), state=state, created_at=when) for state, when in states]
    return d


def succeeded(
    ids: Ids,
    sha: str,
    minutes: float,
    *,
    environment: str = "production",
    took: float = 0.5,
    superseded: float | None = None,
    **more: Any,
) -> Deployment:
    """A deployment created `took` minutes before it succeeded at `minutes`: pending, in progress,
    success; then, when `superseded` is given, marked inactive at that minute, as GitHub marks an
    older deployment once a newer one to the same environment succeeds."""
    states = [
        ("pending", at(minutes - took)),
        ("in_progress", at(minutes - took / 2)),
        ("success", at(minutes)),
    ]
    if superseded is not None:
        states.append(("inactive", at(superseded)))
    return deployed(
        ids, sha, environment=environment, created=at(minutes - took), states=states, **more
    )


def success_id(d: Deployment, nth: int = 0) -> str:
    """`gh-<deployment id>-<status id>` of the deployment's nth `success` status."""
    return f"gh-{d.id}-{[s for s in d.statuses if s.state == 'success'][nth].id}"


# --- the registry ---------------------------------------------------------------------------------

TOKEN_ENV = "POISSON_TEST_GITHUB_TOKEN"
TOKEN = "a-github-token-for-the-tests"
LOOKBACK = 6 * 3600  # long enough for every deployment the fixtures make


def github_entry(
    base: Mapping[str, Any], slug: str, environments: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
    """A registered repo with its `github` key, and each named service's `github_environments`."""
    made = dict(base)
    made["github"] = slug
    made["services"] = [
        {**s, "github_environments": dict(environments[s["service"]])}
        if s["service"] in environments
        else dict(s)
        for s in base["services"]
    ]
    return made


# --- the network ----------------------------------------------------------------------------------


def only_this_machine(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Let a connection reach 127.0.0.1 and nowhere else, and look no name up. Every attempt at
    anything else is refused and added to the list returned."""
    attempts: list[str] = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def local(host: Any) -> bool:
        return host in ("127.0.0.1", b"127.0.0.1")

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not local(host):
            attempts.append(f"a lookup of {host!r}")
            raise OSError("this test allows no name to be looked up")
        return real_getaddrinfo(host, *args, **kwargs)

    def connect(self: socket.socket, address: Any) -> Any:
        if not (isinstance(address, tuple) and local(address[0])):
            attempts.append(f"a connection to {address!r}")
            raise OSError("this test allows no connection beyond this machine")
        return real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> Any:
        if not (isinstance(address, tuple) and local(address[0])):
            attempts.append(f"a connection to {address!r}")
            raise OSError("this test allows no connection beyond this machine")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    for name in ("gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        monkeypatch.setattr(
            socket, name, lambda *a, **k: (_ for _ in ()).throw(OSError("no lookup")), raising=False
        )
    return attempts
