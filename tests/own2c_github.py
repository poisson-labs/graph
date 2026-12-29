"""Shared pieces for the tests of four rules of the GitHub source: the API version on every
request; no poll that starts more than 90 days back; the lookback bound on `before`; and a
30-second timeout on each request.

What is here:

- `Fake`: the fake GitHub of `tests/own2_github.py`, unchanged, which also keeps
  every request's header lines as they were sent, repeats included, and can answer a request
  late, or not at all until the test ends. A test whose client gave up on an answer counts what
  the fake was sent with `Fake.recorded`.
- `Sockets`: watches every connection the source opens from this process, and the timeout each
  socket has when it connects and each time it reads; and can make a chosen request time out.
- `moved`: the hand-written cases of `tests/own2_cases.py`, moved in time so that they sit in the
  day before the suite runs. The GitHub source refuses a poll that starts more than 90 days before
  its clock, and those cases sit at the suite's zero (12 November 2026); moved, these tests do not
  depend on the date they run on.
- `clock_poll`: polls the GitHub source in a fresh interpreter whose clock reads a moment the test
  chooses (`tests/own2c_clock.py`), for the 90-day limit.
"""

from __future__ import annotations

import contextlib
import copy
import http.server
import json
import socket
import subprocess
import sys
import threading
import time
import weakref
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own_helpers as oh
from tests import own_reference as ref

API_VERSION = "2022-11-28"
TIMEOUT_S = 30.0
NINETY_DAYS = timedelta(days=90)
CLOCK_PROBE = Path(__file__).resolve().parent / "own2c_clock.py"

#: Where the moved cases sit: the minute the suite started, a day back. `SHIFT` takes a time of
#: the hand-written cases (around the suite's zero) to the same time of day here.
HERE = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(days=1)
SHIFT = HERE - gh.T0


def here(minutes: float = 0, seconds: float = 0) -> datetime:
    """`own_helpers.at()`, moved to the day before the suite runs."""
    return oh.at(minutes, seconds) + SHIFT


# --- the fake, with every header line kept, and answers late or never ---------------------------


@dataclass
class Sent:
    """One request as the fake received it: its path and query, and every header line in order."""

    target: str
    lines: list[tuple[str, str]]

    def values(self, name: str) -> list[str]:
        return [v for k, v in self.lines if k.lower() == name.lower()]

    @property
    def kind(self) -> str:
        """Which kind of request: a page of deployments, or a page of one deployment's statuses."""
        path = self.target.split("?", 1)[0]
        return (
            "statuses"
            if path.endswith("/statuses")
            else "deployments"
            if path.endswith("/deployments")
            else "other"
        )


class Fake(gh.FakeGitHub):
    """The fake GitHub of `own2_github`, unchanged in how it answers, and also:

    - `sent`: every request's header lines, as the fake received them;
    - `late`: given the request's number (0 for the first) and what was sent, how many seconds to
      wait before answering it;
    - `never`: given the same, whether to answer it not at all. Such a request is held until the
      fake is closed, and then its connection is closed with no answer.

    A request is recorded before it is answered, so a client that has its answer can count `sent`
    at once. A client that gave up waiting goes on while its request may not be recorded yet: its
    requests are counted with `recorded`.
    """

    def __init__(
        self,
        repos: Mapping[str, Sequence[gh.Deployment]] | None = None,
        *,
        late: Callable[[int, Sent], float] | None = None,
        never: Callable[[int, Sent], bool] | None = None,
        **more: Any,
    ) -> None:
        super().__init__(repos, **more)
        self.sent: list[Sent] = []
        self._late = late
        self._never = never
        self._closing = threading.Event()

    def recorded(self, count: int, limit: float = 10.0) -> list[Sent]:
        """The requests recorded, as soon as there are `count` of them. After `limit` seconds, the
        ones there are, so that a request that was never sent is still found missing."""
        deadline = time.monotonic() + limit
        while True:
            with self._lock:
                sent = list(self.sent)
            if len(sent) >= count or time.monotonic() >= deadline:
                return sent
            time.sleep(0.01)

    def _answer(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        made = Sent(target=handler.path, lines=[(k, v) for k, v in handler.headers.items()])
        with self._lock:
            number = len(self.sent)
            self.sent.append(made)
        if self._never is not None and self._never(number, made):
            self._closing.wait()
            with contextlib.suppress(OSError):
                handler.connection.shutdown(socket.SHUT_RDWR)
            handler.close_connection = True
            return
        if self._late is not None:
            wait = self._late(number, made)
            if wait > 0:
                time.sleep(wait)
        super()._answer(handler)

    def __enter__(self) -> Fake:
        super().__enter__()
        return self

    def __exit__(self, *exc: object) -> None:
        self._closing.set()
        super().__exit__(*exc)


# --- the sockets the source opens -------------------------------------------------------------


@dataclass
class Seen:
    """One connection the source opened: where to, its timeout when it connected, and its timeout
    at each read."""

    number: int
    address: Any
    at_connect: float | None
    at_reads: list[float | None] = field(default_factory=list)


class Sockets:
    """Every connection a socket of this process opens, with its timeouts. The fake's own sockets
    are accepted, never connected, so they are not among them. `time_out` makes the connections
    whose number (0 for the first) it names time out: at the connect, or at their first read."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seen: list[Seen] = []
        self.time_out: dict[int, str] = {}
        self._mine: weakref.WeakKeyDictionary[socket.socket, Seen] = weakref.WeakKeyDictionary()
        connect, recv_into, recv = (
            socket.socket.connect,
            socket.socket.recv_into,
            socket.socket.recv,
        )
        outer = self

        def connecting(sock: socket.socket, address: Any) -> Any:
            number = len(outer.seen)
            seen = Seen(number=number, address=address, at_connect=sock.gettimeout())
            outer.seen.append(seen)
            outer._mine[sock] = seen
            if outer.time_out.get(number) == "connect":
                raise TimeoutError("timed out")
            return connect(sock, address)

        def reading(read: Any) -> Any:
            def wrapped(sock: socket.socket, *args: Any, **kwargs: Any) -> Any:
                seen = outer._mine.get(sock)
                if seen is not None:
                    seen.at_reads.append(sock.gettimeout())
                    if outer.time_out.get(seen.number) == "read":
                        raise TimeoutError("timed out")
                return read(sock, *args, **kwargs)

            return wrapped

        monkeypatch.setattr(socket.socket, "connect", connecting)
        monkeypatch.setattr(socket.socket, "recv_into", reading(recv_into))
        monkeypatch.setattr(socket.socket, "recv", reading(recv))


# --- the hand-written cases, moved to the day before the suite runs ------------------------------


def moved(repos: Mapping[str, Sequence[gh.Deployment]]) -> dict[str, list[gh.Deployment]]:
    """What the fake holds, every deployment's and status's time moved by `SHIFT`; ids and
    commits as they were."""
    out: dict[str, list[gh.Deployment]] = {}
    for slug, deployments in repos.items():
        made = []
        for d in deployments:
            d2 = copy.deepcopy(d)
            d2.created_at = d.created_at + SHIFT
            for s in d2.statuses:
                s.created_at = s.created_at + SHIFT
            made.append(d2)
        out[slug] = made
    return out


def moved_rows(rows: Sequence[ref.Row]) -> list[ref.Row]:
    return ref.ordered({**r, "at": r["at"] + SHIFT} for r in rows)


def moved_case(case: cases2.GHCase) -> cases2.GHCase:
    """A hand-written case of `own2_cases`, moved: what the fake holds, the rows, and its
    `since` note."""
    notes = dict(case.notes)
    if "since" in notes:
        notes["since"] = notes["since"] + SHIFT
    return cases2.GHCase(
        registry=case.registry,
        repos=moved(case.repos),
        ids=case.ids,
        rows=moved_rows(case.rows),
        clones=case.clones,
        notes=notes,
    )


SINCE, UNTIL = oh.SINCE + SHIFT, oh.UNTIL + SHIFT


def since_of(case: cases2.GHCase) -> datetime:
    return case.notes.get("since", SINCE)  # type: ignore[no-any-return]


# --- a fresh interpreter with a clock the test sets -------------------------------------------


def clock_poll(
    tmp_path: Path,
    *,
    now: datetime,
    settings: Mapping[str, Any],
    polls: Sequence[tuple[datetime, datetime]],
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Load the GitHub source in a fresh interpreter whose clock reads `now`, poll it over each
    interval, and return what it saw: the clock as the interpreter read it, each poll's intake
    (its error as a flag, `covered`, its changes as CS1 JSON), and every connection it opened."""
    job = {
        "now_ns": round(now.timestamp() * 1_000_000) * 1000,
        "spec": o2.GITHUB,
        "settings": dict(settings),
        "polls": [[since.isoformat(), until.isoformat()] for since, until in polls],
    }
    path = tmp_path / f"clock-{len(list(tmp_path.glob('clock-*')))}.json"
    path.write_text(json.dumps(job))
    full = oh.clean_environment(
        GIT_CEILING_DIRECTORIES=str(tmp_path.parent), **{gh.TOKEN_ENV: gh.TOKEN, **dict(env or {})}
    )
    done = subprocess.run(
        [sys.executable, "-I", str(CLOCK_PROBE), str(path)],
        cwd=tmp_path,
        env=full,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    seen: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    assert seen["clock"]["pure_datetime"] is True, "datetime is in pure Python, reading time.time()"
    assert seen["clock"]["time_ns"] == job["now_ns"], (
        "the fresh interpreter's clock reads the moment the test set"
    )
    assert seen["clock"]["datetime_now"] == now.astimezone(UTC).isoformat(), (
        "datetime's clock reads it too"
    )
    for result in seen["results"]:
        result["changes"] = tuple(pu.from_json(text) for text in result["changes"])
    return seen


def refused(result: Mapping[str, Any]) -> None:
    """A poll refused as an instrument error: an error, nothing vouched for, no change."""
    assert result["error"], "the poll gave an intake with no error"
    assert result["covered"] is None and result["changes"] == ()


def answered(result: Mapping[str, Any], since: datetime, until: datetime) -> tuple[Any, ...]:
    """A poll that worked: no error, nothing refused by the core, the interval vouched for."""
    assert not result["error"], f"the poll failed: {result['error']}"
    assert result["refused"] == 0
    assert result["covered"] == [since.isoformat(), until.isoformat()]
    return tuple(result["changes"])
