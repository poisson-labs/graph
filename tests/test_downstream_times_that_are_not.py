"""`--as-of` and `--core-changed-at` given a time that is not one.

Python reads an offset whose minutes or seconds pass 59, such as `+01:90`, as another offset, and
raises when a time at either end of the calendar has no equal in UTC. Both are a wrong argument.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

OPTIONS = ("--as-of", "--core-changed-at")
NOT_TIMES = {
    "90 minutes": "2026-11-12T10:00:00+01:90",
    "60 minutes": "2026-11-12T10:00:00+01:60",
    "90 minutes, west": "2026-11-12T10:00:00-01:90",
    "90 minutes, no colon": "2026-11-12T10:00:00+0190",
    "90 minutes, short form": "20261112T100000-0190",
    "60 seconds": "2026-11-12T10:00:00+01:00:60",
    "60 seconds, no colon": "2026-11-12T10:00:00+010060",
    "75 seconds and a part": "2026-11-12T10:00:00+01:00:75.500000",
    "before the first day": "0001-01-01T00:00:00+00:01",
    "after the last day": "9999-12-31T23:59:59-00:01",
}
#: A time that is one, and the same time in UTC.
TIMES = {
    "2026-11-12T10:00:00+01:59": "2026-11-12T08:01:00Z",
    "2026-11-12T10:00:00-0130": "2026-11-12T11:30:00Z",
    "2026-11-12T10:00:00+02": "2026-11-12T08:00:00Z",
    "2026-11-12T10:00:00+00:00:59": "2026-11-12T09:59:01Z",
    "2026-11-12T10:59:59Z": "2026-11-12T10:59:59Z",
    "20261112T105959Z": "2026-11-12T10:59:59Z",
    "0001-01-01T00:01:00+00:01": "0001-01-01T00:00:00Z",
    "9999-12-31T23:58:59-00:01": "9999-12-31T23:59:59Z",
}


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = b.checkout(tmp_path / "cs-agents", "demo")
    monkeypatch.chdir(home)
    return home


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize("case", NOT_TIMES)
def test_a_time_that_is_not_one_is_a_wrong_argument(
    case: str, option: str, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    words = ("downstream", "pricing", "--here", "cs-agents", option, NOT_TIMES[case])
    ran = c.main(capsys, *words)
    assert (ran.code, ran.out[:60]) == (2, "")
    assert c.lines(ran.err)[0] == f"error: {option} is not a time written with a Z or an offset"
    today = c.main(capsys, *words[:-1], "yesterday")
    assert ran == today
    under = c.main(capsys, *c.with_json(words))
    assert (under.code, under.out, under.err) == (2, "", ran.err)


@pytest.mark.parametrize("given", TIMES)
def test_every_other_time_is_read_as_before(
    given: str, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = c.main(
        capsys,
        *("downstream", "pricing", "--here", "cs-agents"),
        *("--as-of", given, "--core-changed-at", given),
    )
    assert ran.code == 0, ran.err
    answer = json.loads(ran.out)
    assert answer["asked"]["as_of"] == answer["layer"]["core_changed_at"] == TIMES[given]
