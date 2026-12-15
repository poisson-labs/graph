"""Shared builders for the tests of the built-in sources: the branch source, the pipeline source
with `poisson-graph deploy`, and the setup source.

The adapter's modules are reached through `G()` and `SU()`, imports made when a test runs and
never when a test module is imported, so a missing module fails the test that needs it and nothing
fails at collection. Everything of the core is reached through `poisson_graph`.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import http.server
import importlib
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import traceback
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own_git as og
from tests import own_reference as ref

GIT = "poisson_graph.git"
SETUP = "poisson_graph.setup"
BRANCH = f"{GIT}:BranchSource"
PIPELINE = f"{GIT}:PipelineSource"
SETUP_SOURCE = f"{SETUP}:SetupSource"
ROOT = Path(__file__).resolve().parent.parent
PROBE = Path(__file__).resolve().parent / "own_probe.py"
SURFACE = json.loads((h.FIXTURES / "own_surface.json").read_text())

at = h.at
BOTH = ref.BOTH
#: The interval the hand-written cases are polled over: every movement of every case is inside it.
SINCE, UNTIL = at(-30), at(600)
#: Where a poll of a real clone starts: the time of the first entry in its log of the remote
#: branch, which in every fixture is a fetch one minute after the suite's zero. A fresh clone keeps
#: no entry for the branch's creation, so a poll that reaches back before its log's oldest entry is
#: an instrument error.
FETCHED_SINCE = at(1)
SECRET_ENV = "POISSON_TEST_PUSH_SECRET"
HASH_KEY_ENV = "POISSON_TEST_HASH_KEY"
SECRET = "push-secret-for-the-tests"


def G() -> Any:
    """`poisson_graph.git`, imported when a test asks for it."""
    return importlib.import_module(GIT)


def SU() -> Any:
    """`poisson_graph.setup`, imported when a test asks for it."""
    return importlib.import_module(SETUP)


def source_class(spec: str) -> Any:
    module, name = spec.split(":")
    return getattr(importlib.import_module(module), name)


def hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep this machine's own git configuration and repositories out of every git the adapter runs."""
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    for name in (SECRET_ENV, HASH_KEY_ENV):
        monkeypatch.delenv(name, raising=False)


# --- the registry --------------------------------------------------------------------------


def svc(
    service: str = "pricing", paths: Sequence[str] = (), deploys: str = "branch"
) -> dict[str, Any]:
    return {"service": service, "paths": list(paths), "deploys": deploys}


def decl(
    service: str, kind: str, files: Sequence[str], read: str = "hash", key: str | None = None
) -> dict[str, Any]:
    entry: dict[str, Any] = {"service": service, "kind": kind, "files": list(files), "read": read}
    if key is not None:
        entry["key"] = key
    return entry


def entry(
    repo: og.Repo | Path | str,
    name: str = "pricing-service",
    *,
    fetch: str | None = None,
    watch: Sequence[tuple[str, str]] = ((og.WATCHED, "production"),),
    services: Sequence[Mapping[str, Any]] | None = None,
    declared: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """One registered repo, with every required key given in full."""
    path = repo.path if isinstance(repo, og.Repo) else repo
    return {
        "name": name,
        "path": str(path),
        "fetch": fetch,
        "watch": [{"ref": r, "environment": e} for r, e in watch],
        "services": [dict(s) for s in ([svc()] if services is None else services)],
        "declared": [dict(d) for d in declared],
    }


def as_services(services: Iterable[Mapping[str, Any]]) -> tuple[ref.Service, ...]:
    return tuple(
        ref.Service(service=s["service"], paths=tuple(s["paths"]), deploys=s["deploys"])
        for s in services
    )


def as_declared(declared: Iterable[Mapping[str, Any]]) -> tuple[ref.Declared, ...]:
    return tuple(
        ref.Declared(
            service=d["service"],
            kind=d["kind"],
            files=tuple(d["files"]),
            read=d["read"],
            key=d.get("key"),
        )
        for d in declared
    )


def model_of(repo: og.Repo, registered: Mapping[str, Any]) -> ref.Model:
    """The reference's model of one registered repo, read from the same entry the source is given."""
    return repo.model(
        registered["name"],
        services=as_services(registered["services"]),
        declared=as_declared(registered["declared"]),
        watches=[(w["ref"], w["environment"]) for w in registered["watch"]],
    )


# --- loading and calling ----------------------------------------------------------------------------


def branch(repos: Sequence[Mapping[str, Any]]) -> Any:
    return pu.load_source(BRANCH, settings={"repos": list(repos)})


def setup(repos: Sequence[Mapping[str, Any]], **settings: Any) -> Any:
    return pu.load_source(SETUP_SOURCE, settings={"repos": list(repos), **settings})


def pipeline(repos: Sequence[Mapping[str, Any]], **settings: Any) -> Any:
    return pu.load_source(PIPELINE, settings={"repos": list(repos), **settings})


def intake(loaded: Any, since: datetime = SINCE, until: datetime = UNTIL) -> Any:
    return pu.run_poll(loaded, since=since, until=until)


def polled(loaded: Any, since: datetime = SINCE, until: datetime = UNTIL) -> tuple[Any, ...]:
    """The changes of a poll that worked: no error, nothing refused, the interval vouched for."""
    got = intake(loaded, since, until)
    assert got.error is None, f"the poll failed: {got.error}"
    assert got.refused == (), f"the core refused what the source returned: {got.refused}"
    assert got.covered == (since, until)
    return tuple(got.changes)


def assert_failed(got: Any) -> None:
    """An instrument error for the whole call: never an empty intake with no error (CS1.23)."""
    assert got.error is not None, "the call gave an intake with no error"
    assert got.changes == ()
    assert got.covered is None


def row_of(change: Any) -> ref.Row:
    assert len(change.sightings) == 1, "a change straight from one source has exactly one sighting"
    s = change.sightings[0]
    assert s.evidence is None, "no source of this module carries a judgement (CS2.44)"
    assert (change.scope.fraction, change.scope.random) == (1.0, None) or s.source == "pipeline"
    return ref.row(
        change.service,
        change.before,
        change.after,
        s.effective_at,
        s.id,
        kind=change.kind,
        environment=change.environment,
        pinnable=change.pinnable,
        source=s.source,
        precision=s.precision,
    )


def rows(changes: Iterable[Any]) -> list[ref.Row]:
    return ref.ordered(row_of(c) for c in changes)


def mid(
    name: str, old: str, new: str, when: datetime, ordinal: int = 0, *, ref_: str = og.WATCHED
) -> str:
    """A movement's event id, written out independently of the adapter."""
    return ref.movement_id(name, ref_, old, new, when, ordinal)


# --- report lines and pushes -------------------------------------------------------------------


def line(
    after: str,
    minutes: float = 5,
    *,
    service: str = "pricing",
    environment: str = "production",
    before: str | None = None,
    id: str = "run-1",
    scope: Any = None,
    pinnable: Iterable[str] = (),
    **said: Any,
) -> str:
    """One report line as the command writes it: the core's own record, one sighting, one line."""
    said.setdefault("source", "pipeline")
    said.setdefault("when", at(minutes))
    change = h.change(
        service=service,
        environment=environment,
        before=before,
        after=after,
        scope=scope,
        pinnable=pinnable,
        id=id,
        **said,
    )
    text: str = pu.to_json(change)
    assert "\n" not in text
    return text


def body_of(*lines: str) -> bytes:
    return "".join(text + "\n" for text in lines).encode("utf-8")


def signature(body: bytes, secret: str | bytes = SECRET) -> str:
    """The signature header's value, written out independently of the adapter."""
    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    return "v1=" + hmac.new(key, body, hashlib.sha256).hexdigest()


def signed(body: bytes, secret: str | bytes = SECRET) -> dict[str, str]:
    return {"Poisson-Signature": signature(body, secret)}


def received(loaded: Any, body: bytes, headers: Mapping[str, str] | None = None) -> tuple[Any, ...]:
    """The changes of a signed push that was taken."""
    got = pu.run_receive(loaded, headers=signed(body) if headers is None else headers, body=body)
    assert got.error is None, f"the push failed: {got.error}"
    assert got.refused == (), f"the push was not taken: {got.refused}"
    return tuple(got.changes)


def assert_rejected(got: Any) -> None:
    """A push that failed verification (CS1.27): no change, no error, one line that says so."""
    assert got.changes == () and got.error is None
    assert [r.invariant for r in got.refused] == ["not_verified"]
    assert h.REJECTED_WORD in got.refused[0].reason


def spool_of(directory: Path, **files: Sequence[str]) -> Path:
    """A spool directory holding the named `.jsonl` files, each a list of report lines."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, lines in files.items():
        (directory / f"{name}.jsonl").write_text("".join(text + "\n" for text in lines))
    return directory


def deploy_row(
    after: str,
    minutes: float = 5,
    *,
    service: str = "pricing",
    before: str | None = None,
    id: str = "run-1",
    pinnable: Iterable[str] = (),
    environment: str = "production",
) -> ref.Row:
    return ref.row(
        service,
        before,
        after,
        at(minutes),
        id,
        environment=environment,
        pinnable=pinnable,
        source="pipeline",
        precision="exact",
    )


# --- everything a call wrote ------------------------------------------------------------------------


class Logs:
    """Every log record made while it is open, at every level, from every logger."""

    def __init__(self) -> None:
        self.records: list[logging.LogRecord] = []

    def text(self) -> str:
        parts: list[str] = []
        for record in self.records:
            try:
                parts.append(record.getMessage())
            except Exception:  # noqa: BLE001 - a record that cannot be formatted is searched raw
                pass
            parts.append(repr(record.__dict__))
            if record.exc_info and record.exc_info[1] is not None:
                parts.append(raised_text(record.exc_info[1]))
        return "\n".join(parts)


@contextlib.contextmanager
def all_logs(monkeypatch: pytest.MonkeyPatch) -> Iterator[Logs]:
    logs = Logs()
    call = logging.Logger.callHandlers

    def record_then_call(self: logging.Logger, record: logging.LogRecord) -> None:
        logs.records.append(record)
        call(self, record)

    with monkeypatch.context() as patched:
        patched.setattr(logging.Logger, "callHandlers", record_then_call)
        patched.setattr(logging.Logger, "isEnabledFor", lambda self, level: True)
        yield logs


def chain(error: BaseException) -> list[BaseException]:
    """The exception and every exception a traceback of it would show beneath it."""
    seen: list[BaseException] = []
    todo: list[BaseException | None] = [error]
    while todo:
        current = todo.pop()
        if current is None or any(current is s for s in seen):
            continue
        seen.append(current)
        todo.append(current.__cause__)
        if not current.__suppress_context__:
            todo.append(current.__context__)
    return seen


def raised_text(error: BaseException) -> str:
    """Everything an exception shows: its traceback as printed, and every text reachable from it
    and from each exception chained beneath it."""
    parts = ["".join(traceback.format_exception(error))]
    parts += [h.everything_in(e) for e in chain(error)]
    return "\n".join(parts)


def emitted_by(changes: Iterable[Any], *more: Any) -> str:
    """Everything that may leave for a list of changes: each as JSON, each in its public form, and
    whatever else the caller holds (pins, intakes, text)."""
    parts: list[str] = []
    for change in changes:
        parts += [pu.to_json(change), pu.to_json(pu.public(change)), h.everything_in(change)]
    parts += [h.everything_in(thing) for thing in more]
    return "\n".join(parts)


def assert_no_marker(markers: Iterable[str], *texts: str) -> None:
    for text in texts:
        for marker in markers:
            assert marker not in text, f"the marker {marker!r} is in what the adapter emitted"


# --- sockets ----------------------------------------------------------------------------------------


def no_sockets(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Patch every socket call to raise, and return the list each attempt is added to."""
    attempts: list[str] = []

    def refuse(*args: Any, **kwargs: Any) -> Any:
        attempts.append("a socket call")
        raise OSError("this test allows no connection")

    class NoSocket:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            refuse()

    monkeypatch.setattr(socket, "socket", NoSocket)
    for name in (
        "create_connection",
        "create_server",
        "getaddrinfo",
        "gethostbyname",
        "socketpair",
        "fromfd",
    ):
        monkeypatch.setattr(socket, name, refuse, raising=False)
    return attempts


# --- the command ------------------------------------------------------------------------------------

RUNNER = """
import sys
{guard}
from poisson_graph.cli import main
sys.exit(main())
"""

GUARD = """
import socket
def _refuse(*args, **kwargs):
    open({log!r}, "a").write("a socket call\\n")
    raise OSError("this test allows no connection")
class _NoSocket:
    def __init__(self, *args, **kwargs):
        _refuse()
socket.socket = _NoSocket
for _name in ("create_connection", "create_server", "getaddrinfo", "gethostbyname", "socketpair"):
    setattr(socket, _name, _refuse)
"""


def clean_environment(**extra: str) -> dict[str, str]:
    """What a subprocess of the suite runs under: the search path, a home that is not this user's,
    no git configuration of this machine's, and what the test adds."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.devnull,
        "LC_ALL": "C",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    env.update(extra)
    return env


def deploy(
    *args: str, cwd: Path, env: Mapping[str, str] | None = None, socket_log: Path | None = None
) -> Any:
    """Run `poisson-graph deploy` with the arguments, as its console script would: the package's
    `main`, called with no argument, its answer the exit code. `socket_log` patches every socket
    call to raise and to leave a line in that file."""
    guard = "" if socket_log is None else GUARD.format(log=str(socket_log))
    full = clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **dict(env or {}))
    return subprocess.run(
        [sys.executable, "-I", "-c", RUNNER.format(guard=guard), "deploy", *args],
        cwd=cwd,
        env=full,
        capture_output=True,
        timeout=120,
        check=False,
    )


def said(done: Any) -> str:
    """Everything a run of the command printed, on both streams."""
    return (
        done.stdout.decode("utf-8", errors="replace")
        + "\n"
        + done.stderr.decode("utf-8", errors="replace")
    )


def the_line(done: Any) -> Any:
    """The one change on the command's standard output: exactly one line and a newline (CS2.37)."""
    out = done.stdout.decode("utf-8")
    assert out.endswith("\n") and out.count("\n") == 1, (
        f"standard output is not exactly one line: {out!r}"
    )
    return pu.from_json(out[:-1])


def iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


class Listener:
    """A listener on this machine only (127.0.0.1), for the command's `--to`. It keeps every
    request it was sent and answers each with `status`."""

    def __init__(self, status: int = 204) -> None:
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - the name http.server looks for
                length = int(self.headers.get("Content-Length", "0"))
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": self.rfile.read(length),
                    }
                )
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                return

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/deploys"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Listener:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


def closed_port_url() -> str:
    """A URL on this machine that nothing listens on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}/deploys"


# --- a fresh interpreter ------------------------------------------------------------------------------


def probe(
    tmp_path: Path,
    spec: str,
    settings: Mapping[str, Any],
    calls: Sequence[Mapping[str, Any]] = (),
    *,
    env: Mapping[str, str] | None = None,
    pins: bool = False,
) -> dict[str, Any]:
    """Load a source and call it in a fresh interpreter (`tests/own_probe.py`), and return what it
    saw: the modules loaded, each call's changes and error, every log record, what was printed."""
    job = tmp_path / f"job-{len(list(tmp_path.glob('job-*')))}.json"
    job.write_text(
        json.dumps({"spec": spec, "settings": dict(settings), "calls": list(calls), "pins": pins})
    )
    done = subprocess.run(
        [sys.executable, "-I", str(PROBE), str(job)],
        cwd=tmp_path,
        env=clean_environment(GIT_CEILING_DIRECTORIES=str(tmp_path.parent), **dict(env or {})),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    seen: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    seen["printed"] = "\n".join(done.stdout.splitlines()[:-1]) + "\n" + done.stderr
    return seen


def poll_call(since: datetime = SINCE, until: datetime = UNTIL) -> dict[str, Any]:
    return {"poll": [since.isoformat(), until.isoformat()]}


def receive_call(body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
    return {"receive": {"headers": dict(headers), "body": base64.b64encode(body).decode()}}


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)
