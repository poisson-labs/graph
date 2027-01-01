"""A time GitHub answers with that is not one.

Python reads an offset whose minutes or seconds pass 59, such as `+01:90`, as another offset, and
raises when a time at either end of the calendar has no equal in UTC. The GitHub source refuses both
in the words it has for a time it cannot read, and nothing of the poll is kept. The rule is the one
`poisson-graph deploy` and `downstream` hold their own times to.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from poisson_graph.git._git import Failed
from poisson_graph.git._github import _time
from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_moved as mv
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.test_downstream_times_that_are_not import NOT_TIMES, TIMES

UNREAD = "GitHub answered with a time that could not be read"
NO_ZONE = "GitHub answered with a time that names no zone"
REFUSED = {
    **NOT_TIMES,
    "60 minutes, east": "2026-11-12T10:00:00+01:60",
    "90 minutes and no hour, west": "2026-11-12T10:00:00-00:90",
    "an hour before the first day": "0001-01-01T00:00:00+01:00",
    "an hour after the last day": "9999-12-31T23:59:59-01:00",
}
READ = {
    **TIMES,
    "2024-01-01T00:00:00Z": "2024-01-01T00:00:00Z",
    "2024-01-01T00:00:00+01:59": "2023-12-31T22:01:00Z",
    "0001-01-01T00:00:00Z": "0001-01-01T00:00:00Z",
    "0001-01-01T00:00:00-01:00": "0001-01-01T01:00:00Z",
    "9999-12-31T23:59:59Z": "9999-12-31T23:59:59Z",
    "9999-12-31T23:59:59+01:00": "9999-12-31T22:59:59Z",
}


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)
    gh.only_this_machine(monkeypatch)


# --- one time ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("case", REFUSED)
def test_a_time_that_is_not_one_is_refused(case: str) -> None:
    with pytest.raises(Failed) as caught:
        _time(REFUSED[case])
    assert str(caught.value) == UNREAD


@pytest.mark.parametrize("given", READ)
def test_every_other_time_is_read_as_before(given: str) -> None:
    read = _time(given)
    assert read.tzinfo is UTC
    assert read == datetime.fromisoformat(READ[given])


@pytest.mark.parametrize("given", ["yesterday", "", "2026-13-01T00:00:00Z", None, 1700000000])
def test_what_is_no_time_at_all_keeps_its_words(given: object) -> None:
    with pytest.raises(Failed) as caught:
        _time(given)
    assert str(caught.value) == UNREAD


@pytest.mark.parametrize("given", ["2026-11-12T10:00:00", "2026-11-12", "0001-01-01T00:00:00"])
def test_a_time_with_no_zone_keeps_its_own_words(given: str) -> None:
    with pytest.raises(Failed) as caught:
        _time(given)
    assert str(caught.value) == NO_ZONE


# --- a whole poll -----------------------------------------------------------------------------------


class Rewritten(mv.Fake):
    """The fake GitHub, which writes the time of each deployment, or of each status, as `written`
    turns it."""

    what = "nothing"

    @staticmethod
    def written(text: str) -> str:
        return text

    def _deployment(self, slug: str, d: gh.Deployment) -> dict[str, Any]:
        made = super()._deployment(slug, d)
        if self.what == "deployments":
            made["created_at"] = self.written(made["created_at"])
        return made

    def _status(self, slug: str, d: gh.Deployment, s: gh.Status) -> dict[str, Any]:
        made = super()._status(slug, d, s)
        if self.what == "statuses":
            made["created_at"] = self.written(made["created_at"])
        return made


@pytest.mark.parametrize("what", ["deployments", "statuses"])
@pytest.mark.parametrize("bad", ["60 minutes", "90 minutes", "after the last day"])
def test_a_poll_that_meets_one_is_an_instrument_error_and_nothing_is_kept(
    bad: str, what: str, tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    with Rewritten(case.repos) as fake:
        loaded = o2.github(case.registry, fake)
        assert oh.rows(mv.polled(loaded)) == ref.ordered(case.rows), "the control"
        fake.what = what
        if bad == "after the last day":
            fake.written = lambda text: "9999-12-31T23:59:59-01:00"  # type: ignore[method-assign]
        else:
            offset = {"60 minutes": "+00:60", "90 minutes": "-00:90"}[bad]
            fake.written = lambda text: text.removesuffix("Z") + offset  # type: ignore[method-assign]
        got = mv.intake(loaded)
    oh.assert_failed(got)
    assert str(got.error.__cause__) == UNREAD


@pytest.mark.parametrize("what", ["deployments", "statuses"])
def test_the_same_times_written_with_an_offset_of_59_minutes_give_the_same_changes(
    what: str, tmp_path: Path
) -> None:
    def east(text: str) -> str:
        zone = timezone(timedelta(hours=1, minutes=59))
        moved = datetime.fromisoformat(text).astimezone(zone).isoformat()
        assert moved.endswith("+01:59")
        return moved

    case = cases2.basic(tmp_path)
    with Rewritten(case.repos) as fake:
        fake.what, fake.written = what, east  # type: ignore[method-assign]
        assert oh.rows(mv.polled(o2.github(case.registry, fake))) == ref.ordered(case.rows)
