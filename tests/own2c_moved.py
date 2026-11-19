"""The second pass's GitHub tests, moved to dates counted from the day the suite runs (ruling F3
of 2026-11-18, in the CS2 spec's "Rulings, 2026-11-18 (CS2 follow-up Session A, six)").

The second pass's GitHub cases are written around the suite's zero, 12 November 2026
(`tests/helpers.py`). A GitHub source that keeps ruling L5 refuses a poll whose interval starts
more than 90 days before its clock, so a test that polls around that zero would start failing in
February 2027. Here the cases stay written as they were, and the GitHub source is shown them moved
by `MOVE`, to the same time of day on the day before the suite runs:

- `Fake`: the second pass's fake GitHub, unchanged in every other way, that writes each
  deployment's and status's time moved by `MOVE` in what it answers;
- `intake` and `polled`: a poll of the GitHub source over the interval moved by `MOVE`, with what
  it returns moved back by `MOVE` (each sighting's time, and the interval it vouches for), so that
  every expectation is compared as it was written;
- `window` and `poll_window`: an interval moved by `MOVE`, for the kit and for a fresh
  interpreter.

Every time the source sees is moved by the same whole number of minutes, so nothing a test asks
of it changes: the order of times, the times inside an interval, the gaps between them.

Written by CS2's follow-up test session of 2026-11-18; Session B changes none.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from typing import Any

import poisson_upstream as pu
from tests import own2_github as gh
from tests import own_helpers as oh
from tests.own2c_github import SHIFT

#: How far the GitHub source is shown the second pass's cases moved: from the suite's zero to the
#: same minute the day before the suite runs. A whole number of minutes.
MOVE = SHIFT


class Fake(gh.FakeGitHub):
    """The second pass's fake GitHub, every time it answers with moved by `MOVE`."""

    def _deployment(self, slug: str, d: gh.Deployment) -> dict[str, Any]:
        made = super()._deployment(slug, d)
        made["created_at"] = gh.stamp(d.created_at + MOVE)
        made["updated_at"] = gh.stamp(max([d.created_at, *[s.created_at for s in d.statuses]]) + MOVE)
        return made

    def _status(self, slug: str, d: gh.Deployment, s: gh.Status) -> dict[str, Any]:
        made = super()._status(slug, d, s)
        made["created_at"] = made["updated_at"] = gh.stamp(s.created_at + MOVE)
        return made

    def __enter__(self) -> Fake:
        super().__enter__()
        return self


def back(change: Any) -> Any:
    """A change the source returned, each sighting's time moved back by `MOVE`."""
    sightings = tuple(dataclasses.replace(s, effective_at=s.effective_at - MOVE) for s in change.sightings)
    return dataclasses.replace(change, sightings=sightings)


def window(since: datetime, until: datetime) -> tuple[datetime, datetime]:
    return since + MOVE, until + MOVE


def poll_window(since: datetime = oh.SINCE, until: datetime = oh.UNTIL) -> list[str]:
    moved = window(since, until)
    return [moved[0].isoformat(), moved[1].isoformat()]


def intake(loaded: Any, since: datetime = oh.SINCE, until: datetime = oh.UNTIL) -> Any:
    """`own_helpers.intake` over the moved interval, what came back moved back."""
    got = pu.run_poll(loaded, since=since + MOVE, until=until + MOVE)
    covered = None if got.covered is None else (got.covered[0] - MOVE, got.covered[1] - MOVE)
    return dataclasses.replace(got, changes=tuple(back(c) for c in got.changes), covered=covered)


def polled(loaded: Any, since: datetime = oh.SINCE, until: datetime = oh.UNTIL) -> tuple[Any, ...]:
    """`own_helpers.polled` over the moved interval: no error, nothing refused, the interval
    vouched for; the changes moved back."""
    got = intake(loaded, since, until)
    assert got.error is None, f"the poll failed: {got.error}"
    assert got.refused == (), f"the core refused what the source returned: {got.refused}"
    assert got.covered == (since, until)
    return tuple(got.changes)
