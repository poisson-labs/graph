"""`poisson-graph downstream --min-runs` given more digits than Python turns into a number, 4,300.

It is a wrong argument, as it was, and the line is the command's own.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

LIMIT = 4300
SAID = "error: the arguments are not right: --min-runs has more digits than can be read"
NEXT = "  next: poisson-graph downstream --help"
TOO_LONG = {
    "one digit past it": "9" * (LIMIT + 1),
    "30 behind zeros": "0" * (LIMIT - 1) + "30",
    "far past it": "1" * 50_000,
}


@pytest.fixture
def words(tmp_path: Path) -> tuple[str, ...]:
    stored = tmp_path / "map.json"
    stored.write_text(b.stored_map())
    return ("downstream", "rates", "--map", str(stored), "--min-runs")


@pytest.mark.parametrize("given", TOO_LONG)
def test_a_number_too_long_to_read_is_a_wrong_argument_in_the_command_s_own_words(
    given: str, words: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    assert sys.get_int_max_str_digits() == LIMIT
    ran = c.main(capsys, *words, TOO_LONG[given])
    assert (ran.code, ran.out, ran.err.splitlines()) == (2, "", [SAID, NEXT])
    under = c.main(capsys, *c.with_json((*words, TOO_LONG[given])))
    assert (under.code, under.out, under.err) == (2, "", ran.err)


def test_it_is_said_before_any_file_is_looked_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "none.json"
    ran = c.main(capsys, "downstream", "rates", "--map", missing, "--min-runs", "9" * (LIMIT + 1))
    assert (ran.code, ran.out, ran.err.splitlines()) == (2, "", [SAID, NEXT])


@pytest.mark.parametrize("given", ["30", "9" * LIMIT, "0" * (LIMIT - 2) + "30"])
def test_a_number_that_can_be_read_is_taken_as_before(
    given: str, words: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    ran = c.main(capsys, *words, given)
    assert (ran.code, ran.err) == (0, "")
    assert json.loads(ran.out)["asked"]["min_runs"] == int(given)


@pytest.mark.parametrize("given", ["many", "-3", "", "3.5", "-" + "9" * (LIMIT + 1)])
def test_what_is_no_whole_number_keeps_its_own_words(
    given: str, words: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    ran = c.main(capsys, *words[:-1], f"--min-runs={given}")
    assert (ran.code, ran.out) == (2, "")
    assert ran.err.splitlines() == ["error: --min-runs is not a whole number from 1", NEXT]
