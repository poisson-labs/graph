"""Run in a fresh interpreter by the tests of the GitHub source's 90-day limit, started with `-I`:
set the clock to a moment the job names, load the GitHub source by its import path, poll it over
each interval the job gives, and print one line of JSON saying what was seen.

The GitHub source refuses a poll whose interval starts more than 90 days back, so
the source reads a clock, and its tests must set that clock to the second. Before anything else is
imported, this script:

- makes `datetime` its pure-Python form (the module's C accelerator `_datetime` is not loaded),
  whose `now`, `utcnow` and `today` read `time.time()`;
- sets `time.time`, `time.time_ns`, `time.clock_gettime` and `time.clock_gettime_ns` for the
  wall clock (`CLOCK_REALTIME`), and `time.gmtime`, `time.localtime`, `time.ctime`,
  `time.asctime` and `time.strftime` when they are given no time, to the moment the job names.

So the clock reads that moment however a source asks for it: `datetime.now(UTC)`,
`datetime.utcnow()`, `date.today()`, `time.time()`, `time.time_ns()` or `time.gmtime()`, imported
either way (`import time` or `from time import time`). The monotonic clocks are left alone: they
tell no date, and a socket's timeout runs on them.

It lets a connection reach 127.0.0.1 and nowhere else, looks no name up, and records every
connection it is asked to open, the fake GitHub's included.

    python -I tests/own2c_clock.py job.json

The job: `now_ns` (the clock, in nanoseconds since the epoch), `spec` and `settings` (the source),
`polls` (each `[since, until]`, ISO 8601). With `reads` set, it loads no source and prints the
clock as each way of asking reads it, for the fixtures' own test.
"""

from __future__ import annotations

import sys

sys.modules["_datetime"] = None  # type: ignore[assignment]  # datetime in pure Python, which reads time.time()

import json  # noqa: E402
import socket  # noqa: E402
import time  # noqa: E402
from typing import Any  # noqa: E402

JOB = json.loads(open(sys.argv[1]).read())
NOW_NS: int = JOB["now_ns"]
NOW = NOW_NS / 1_000_000_000

_gmtime, _localtime, _ctime, _asctime, _strftime = (
    time.gmtime,
    time.localtime,
    time.ctime,
    time.asctime,
    time.strftime,
)
_clock_gettime, _clock_gettime_ns = time.clock_gettime, time.clock_gettime_ns


def _frozen_time() -> float:
    return NOW


def _frozen_time_ns() -> int:
    return NOW_NS


def _clock(clock: int) -> float:
    return NOW if clock == time.CLOCK_REALTIME else _clock_gettime(clock)


def _clock_ns(clock: int) -> int:
    return NOW_NS if clock == time.CLOCK_REALTIME else _clock_gettime_ns(clock)


def _gm(secs: Any = None) -> time.struct_time:
    return _gmtime(NOW if secs is None else secs)


def _local(secs: Any = None) -> time.struct_time:
    return _localtime(NOW if secs is None else secs)


def _c(secs: Any = None) -> str:
    return _ctime(NOW if secs is None else secs)


def _asc(t: Any = None) -> str:
    return _asctime(_localtime(NOW) if t is None else t)


def _strf(format: str, t: Any = None) -> str:
    return _strftime(format, _localtime(NOW) if t is None else t)


time.time = _frozen_time
time.time_ns = _frozen_time_ns
time.clock_gettime = _clock
time.clock_gettime_ns = _clock_ns
time.gmtime = _gm
time.localtime = _local
time.ctime = _c
time.asctime = _asc
time.strftime = _strf

import datetime as dt  # noqa: E402

CONNECTIONS: list[str] = []
_connect, _connect_ex, _getaddrinfo = (
    socket.socket.connect,
    socket.socket.connect_ex,
    socket.getaddrinfo,
)


def _local_host(host: Any) -> bool:
    return host in ("127.0.0.1", b"127.0.0.1")


def _guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    if not _local_host(host):
        CONNECTIONS.append(f"a lookup of {host!r}")
        raise OSError("this probe allows no name to be looked up")
    return _getaddrinfo(host, *args, **kwargs)


def _guarded_connect(self: socket.socket, address: Any) -> Any:
    CONNECTIONS.append(f"a connection to {address!r}")
    if not (isinstance(address, tuple) and _local_host(address[0])):
        raise OSError("this probe allows no connection beyond this machine")
    return _connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: Any) -> Any:
    CONNECTIONS.append(f"a connection to {address!r}")
    if not (isinstance(address, tuple) and _local_host(address[0])):
        raise OSError("this probe allows no connection beyond this machine")
    return _connect_ex(self, address)


socket.getaddrinfo = _guarded_getaddrinfo
socket.socket.connect = _guarded_connect  # type: ignore[method-assign,assignment]
socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign,assignment]


def reads() -> dict[str, Any]:
    from time import time as bare_time

    sooner = time.monotonic()
    time.sleep(0.01)
    return {
        "time": time.time(),
        "time_ns": time.time_ns(),
        "bare": bare_time(),
        "realtime": time.clock_gettime(time.CLOCK_REALTIME),
        "realtime_ns": time.clock_gettime_ns(time.CLOCK_REALTIME),
        "now": dt.datetime.now(dt.UTC).isoformat(),
        "now_naive": dt.datetime.now().timestamp(),
        "utcnow": dt.datetime.utcnow().replace(tzinfo=dt.UTC).isoformat(),
        "today": dt.date.today().isoformat(),
        "gmtime": list(time.gmtime())[:6],
        "localtime": time.mktime(time.localtime()),
        "monotonic_moves": time.monotonic() > sooner,
    }


def main() -> None:
    if JOB.get("reads"):
        print(json.dumps(reads()))
        return
    out: dict[str, Any] = {
        "clock": {
            "pure_datetime": "_datetime" not in sys.modules or sys.modules["_datetime"] is None,
            "time_ns": time.time_ns(),
            "datetime_now": dt.datetime.now(dt.UTC).isoformat(),
        },
        "results": [],
    }
    import poisson_graph as pu

    loaded = pu.load_source(JOB["spec"], settings=JOB["settings"])
    for since, until in JOB["polls"]:
        before = len(CONNECTIONS)
        got = pu.run_poll(
            loaded, since=dt.datetime.fromisoformat(since), until=dt.datetime.fromisoformat(until)
        )
        out["results"].append(
            {
                "error": got.error is not None,
                "covered": None
                if got.covered is None
                else [got.covered[0].isoformat(), got.covered[1].isoformat()],
                "refused": len(got.refused),
                "changes": [pu.to_json(c) for c in got.changes],
                "connections": CONNECTIONS[before:],
            }
        )
    print(json.dumps(out))


if __name__ == "__main__":
    main()
