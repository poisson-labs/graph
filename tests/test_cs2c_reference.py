"""The fixtures of the tests in `test_cs2c_*.py` held to themselves. Needs no adapter.

- Every generated world of `own2c_strategies.crossed_worlds` holds an older deployment that
  succeeds after a newer one, and every one gives another answer when its successes are taken in
  the order their deployments were made: so the property
  in `tests/test_cs2c_properties.py` can catch that mistake in every example, not by chance.
- The fake of `own2c_github` answers as the fake of `own2_github` does, keeps every header line, and
  answers late or never as asked; `Sockets` sees the client's side of a connection only, and
  times a request out where it is told to.
- The fresh interpreter of `own2c_clock.py` reads the moment it is given, however its clock is
  asked, and opens no connection but to 127.0.0.1.
"""

from __future__ import annotations

import http.client
import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_strategies as gen2
from tests import own2c_github as o3
from tests import own2c_strategies as gen3
from tests import own_helpers as oh
from tests import own_reference

PURE = settings(
    max_examples=200,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=list(HealthCheck),
)


# --- the generated worlds -------------------------------------------------------------------------------------


def test_every_crossed_world_holds_an_older_deployment_that_succeeds_after_a_newer_one() -> None:
    @PURE
    @given(crossed=gen3.crossed_worlds())
    def holds(crossed: gen3.Crossed) -> None:
        assert gen2.gh_has_successes_out_of_creation_order(crossed.world)
        p, a, b, x = crossed.world.deployments[-4:]

        def success(d: gen2.Planned) -> int:
            (took,) = [took for state, took in d.statuses if state == "success"]
            return d.created + took

        assert p.created < a.created < b.created < x.created
        assert success(p) < success(b) < success(a) < x.created <= success(x) <= gen3.LAST
        assert all(
            took * 30 <= gen3.LOOKBACK_S
            for d in crossed.world.deployments
            for _, took in d.statuses
        ), "every deploy within lookback"
        assert b.created * 30 < crossed.after_since * 30 - gen3.LOOKBACK_S, (
            "A and B were made before X's interval less the lookback"
        )
        assert all(
            d.created + took < success(p)
            for d in crossed.world.deployments[:-4]
            for _, took in d.statuses
        )
        assert {(d.repo, d.environment) for d in (p, a, b, x)} == {
            (crossed.repo, crossed.environment)
        }
        assert crossed.environment in gen3.MAPPED[crossed.repo]

    holds()


def test_every_crossed_world_gives_another_answer_when_successes_are_taken_in_the_order_their_deployments_were_made() -> (
    None
):
    @PURE
    @given(crossed=gen3.crossed_worlds())
    def holds(crossed: gen3.Crossed) -> None:
        assert gen3.chain(crossed.world, by="success") != gen3.chain(crossed.world, by="made")
        p, a, b, x = crossed.commits
        right = gen3.chain(crossed.world, by="success")
        assert (crossed.repo, crossed.environment, a, x) in {
            (r, e, before, after) for r, e, before, after, _ in right
        }
        assert (crossed.repo, crossed.environment, b, a) in {
            (r, e, before, after) for r, e, before, after, _ in right
        }

    holds()


# --- the fake, and the sockets -----------------------------------------------------------------------------------


def _get(
    fake: gh.FakeGitHub, path: str, *headers: tuple[str, str], timeout: float = 30
) -> tuple[int, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", fake.port, timeout=timeout)
    try:
        connection.putrequest("GET", fake.prefix + path, skip_accept_encoding=True)
        for name, value in headers:
            connection.putheader(name, value)
        connection.endheaders()
        answer = connection.getresponse()
        return answer.status, answer.read()
    finally:
        connection.close()


AUTH = ("Authorization", f"Bearer {gh.TOKEN}")
AGENT = ("User-Agent", "a-test")


def test_the_fake_answers_as_the_plain_fake_and_keeps_every_header_line_in_order(
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    path = f"/repos/{cases2.SLUG}/deployments"
    with gh.FakeGitHub(case.repos) as plain, o3.Fake(case.repos) as fake:
        for headers in [(AUTH, AGENT), (AGENT,), (AUTH,), (("Authorization", "Bearer no"), AGENT)]:
            (mine, said), (theirs, told) = _get(fake, path, *headers), _get(plain, path, *headers)
            assert (mine, said.replace(fake.root.encode(), b"<api>")) == (
                theirs,
                told.replace(plain.root.encode(), b"<api>"),
            )
        assert (
            _get(
                fake,
                path,
                AUTH,
                AGENT,
                ("X-GitHub-Api-Version", "2022-11-28"),
                ("X-GitHub-Api-Version", "2026-03-10"),
            )[0]
            == 200
        )
        last = fake.sent[-1]
    assert last.values("x-github-api-version") == ["2022-11-28", "2026-03-10"], (
        "repeats are kept, in order"
    )
    assert last.kind == "deployments" and len(fake.sent) == 5


def test_the_fake_answers_late_and_never_as_it_is_told(tmp_path: Path) -> None:
    case = cases2.basic(tmp_path)
    path = f"/repos/{cases2.SLUG}/deployments"
    with o3.Fake(
        case.repos, late=lambda n, s: 1.0 if n == 0 else 0.0, never=lambda n, s: n == 1
    ) as fake:
        started = time.monotonic()
        assert _get(fake, path, AUTH, AGENT)[0] == 200
        assert time.monotonic() - started >= 1.0
        with pytest.raises(TimeoutError):
            _get(fake, path, AUTH, AGENT, timeout=1)
        # The fake numbers a request when it records it, so the next one waits until this one is in.
        assert len(fake.recorded(2)) == 2
        assert _get(fake, path, AUTH, AGENT)[0] == 200
    with o3.Fake(case.repos, never=lambda n, s: True) as fake:
        connection = http.client.HTTPConnection("127.0.0.1", fake.port, timeout=30)
        connection.request("GET", path, headers=dict([AUTH, AGENT]))
    with pytest.raises((http.client.RemoteDisconnected, ConnectionError)):
        connection.getresponse()  # held until the fake closed, then let go with no answer
    connection.close()


def test_sockets_sees_the_client_side_only_with_its_timeouts_and_times_out_where_it_is_told(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    path = f"/repos/{cases2.SLUG}/deployments"
    sockets = o3.Sockets(monkeypatch)
    with o3.Fake(case.repos) as fake:
        _get(fake, path, AUTH, AGENT, timeout=12.5)
        _get(fake, path, AUTH, AGENT, timeout=7)
        assert [(s.number, s.at_connect) for s in sockets.seen] == [(0, 12.5), (1, 7.0)]
        assert all(s.at_reads and set(s.at_reads) == {s.at_connect} for s in sockets.seen)
        sockets.time_out = {2: "connect", 3: "read"}
        for _ in range(2):
            with pytest.raises(TimeoutError):
                _get(fake, path, AUTH, AGENT)
        assert _get(fake, path, AUTH, AGENT)[0] == 200
        assert len(fake.recorded(4)) == 4, (
            "the connection that timed out at its connect sent nothing"
        )


def test_moved_moves_every_time_and_nothing_else(tmp_path: Path) -> None:
    case = cases2.many(tmp_path)
    moved = o3.moved_case(case)
    assert o3.SHIFT > timedelta(0)
    assert (datetime.now(UTC) - o3.HERE) < timedelta(days=2)
    for d, m in zip(case.repos[cases2.SLUG], moved.repos[cases2.SLUG]):
        assert (m.id, m.sha, m.environment) == (
            d.id,
            d.sha,
            d.environment,
        ) and m.created_at == d.created_at + o3.SHIFT
        assert [(s.id, s.state, s.created_at) for s in m.statuses] == [
            (s.id, s.state, s.created_at + o3.SHIFT) for s in d.statuses
        ]
    assert own_reference.ordered(
        {**r, "at": r["at"] - o3.SHIFT} for r in moved.rows
    ) == own_reference.ordered(case.rows)
    assert moved.notes["since"] == case.notes["since"] + o3.SHIFT
    assert case.repos[cases2.SLUG][0].created_at == oh.at(-150.25), (
        "the case itself is left as it was"
    )


# --- the fresh interpreter's clock ----------------------------------------------------------------------------


def test_the_fresh_interpreter_reads_the_moment_it_is_given_however_its_clock_is_asked(
    tmp_path: Path,
) -> None:
    now = datetime(2027, 2, 10, 14, 0, 0, 500000, tzinfo=UTC)
    now_ns = round(now.timestamp() * 1_000_000) * 1000
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"now_ns": now_ns, "reads": True}))
    done = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(o3.CLOCK_PROBE), str(job)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=oh.clean_environment(TZ="UTC"),
    )
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout.splitlines()[-1])
    stamp = now.timestamp()
    assert (
        seen["time"] == seen["bare"] == seen["realtime"] == stamp
        and seen["time_ns"] == seen["realtime_ns"] == now_ns
    )
    assert seen["now"] == now.isoformat() and seen["utcnow"] == now.isoformat()
    assert seen["now_naive"] == stamp and seen["localtime"] == int(stamp)
    assert seen["today"] == "2027-02-10" and seen["gmtime"] == [2027, 2, 10, 14, 0, 0]
    assert seen["monotonic_moves"] is True, "the monotonic clocks are left alone"


def test_the_fresh_interpreter_opens_no_connection_but_to_this_machine_and_reports_each(
    tmp_path: Path,
) -> None:
    case = cases2.basic(tmp_path)
    with gh.FakeGitHub(case.repos) as fake:
        settings_ = {
            "repos": case.registry,
            "token_env": gh.TOKEN_ENV,
            "lookback_s": gh.LOOKBACK,
            "api": fake.api,
        }
        now = gh.T0 + timedelta(days=1)
        seen = o3.clock_poll(tmp_path, now=now, settings=settings_, polls=[(oh.SINCE, oh.UNTIL)])
        asked = len(fake.asked())
        far = o3.clock_poll(
            tmp_path,
            now=now,
            settings={**settings_, "api": "https://api.github.com"},
            polls=[(oh.SINCE, oh.UNTIL)],
        )
    (result,) = seen["results"]
    assert len(o3.answered(result, oh.SINCE, oh.UNTIL)) == 3
    assert 0 < len(result["connections"]) <= asked and all(
        f"'127.0.0.1', {fake.port}" in c for c in result["connections"]
    )
    (refused,) = far["results"]
    o3.refused(refused)
    assert refused["connections"] and all("api.github.com" in c for c in refused["connections"]), (
        "tried, and stopped"
    )
