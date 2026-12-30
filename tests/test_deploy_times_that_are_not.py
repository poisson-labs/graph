"""`poisson-graph deploy --at` given a time that is not one.

Python reads an offset whose minutes or seconds pass 59, such as `+01:90`, as another offset, and
raises when a time at either end of the calendar has no equal in UTC. Both are a wrong argument, and
no record is made. `downstream` holds its times to the same rule, in words of its own.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

import poisson_graph as pu
from tests import cli2_helpers as c
from tests.own_helpers import Listener
from tests.support.dwn1_kit import build as b
from tests.test_downstream_times_that_are_not import NOT_TIMES, TIMES

DEPLOY = ("deploy", "--service", "pricing", "--environment", "production", "--commit", c.A)
NOT_A_TIME = "error: --at is not an ISO 8601 time"
NO_ZONE = "error: --at has no zone: give it a Z or an offset"
CASES = {
    **NOT_TIMES,
    "90 minutes, and a record until now": "2026-01-01T02:00:00+01:90",
    "an hour after the last day": "9999-12-31T23:59:59-01:00",
    "an hour before the first day": "0001-01-01T00:00:00+01:00",
}


@pytest.fixture(autouse=True)
def _nowhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(c.SECRET_ENV, c.SECRET)


@pytest.fixture(scope="module")
def listener() -> Iterator[Listener]:
    with Listener() as listening:
        yield listening


@pytest.mark.parametrize("case", CASES)
def test_a_time_that_is_not_one_is_a_wrong_argument_and_no_record_is_written(
    case: str, listener: Listener, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    held = tmp_path / "deploys.jsonl"
    to = ("--to", listener.url, "--secret-env", c.SECRET_ENV)
    for more in ((), ("--out", held), to, ("--out", held, *to)):
        words = (*DEPLOY, "--at", CASES[case], *more)
        ran = c.main(capsys, *words)
        assert (ran.code, ran.out) == (2, "")
        assert ran.err.splitlines() == [NOT_A_TIME, "  next: poisson-graph deploy --help"]
        under = c.main(capsys, *c.with_json(words))
        assert (under.code, under.out, under.err) == (2, "", ran.err)
    assert listener.requests == [] and not held.exists()


@pytest.mark.parametrize("given", TIMES)
def test_every_other_time_is_read_as_before(
    given: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    held = tmp_path / "deploys.jsonl"
    ran = c.main(capsys, *DEPLOY, "--at", given, "--out", held)
    assert (ran.code, ran.err) == (0, "")
    assert held.read_text() == ran.out
    (sighting,) = json.loads(ran.out)["sightings"]
    assert sighting["effective_at"] == TIMES[given]
    assert pu.to_json(pu.from_json(ran.out.removesuffix("\n"))) + "\n" == ran.out


@pytest.mark.parametrize("given", ["2026-11-12T10:00:00", "2026-11-12", "20261112T100000"])
def test_a_time_with_no_zone_keeps_its_own_words(
    given: str, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = c.main(capsys, *DEPLOY, "--at", given)
    assert (ran.code, ran.out, ran.err.splitlines()[0]) == (2, "", NO_ZONE)


def test_the_two_subcommands_take_and_refuse_the_same_times(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(b.checkout(tmp_path / "cs-agents", "demo"))
    offsets = [f"{sign}01{colon}{m:02}" for sign in "+-" for colon in (":", "") for m in range(100)]
    # The secret is looked for after the time was taken, and before git is asked anything.
    monkeypatch.delenv(c.SECRET_ENV)
    unset = ("--to", "https://deploys.example.invalid/hook", "--secret-env", c.SECRET_ENV)
    taken = 0
    for offset in offsets:
        at = f"2026-11-12T10:00:00{offset}"
        deployed = c.main(capsys, *DEPLOY, "--at", at, *unset)
        asked = c.main(capsys, "downstream", "pricing", "--here", "cs-agents", "--as-of", at)
        assert (deployed.code, asked.code) in {(1, 0), (2, 2)}, at
        taken += asked.code == 0
    assert taken == 4 * 60
