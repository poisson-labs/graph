"""Change sets: the candidate changes between two measurements of an agent, as one frozen set.

Given the changes held and the last point the agent was measured, a set says which changes are
the candidates of the next check, which are not and why, and what was not heard. It is pure
functions over change records: it reads no clock, keeps no store and makes no network call. The
quiet period, the longest wait and the width of an approximate time are inputs the project
sets; none has a default.

A set decides nothing about the agent. It computes no statistic, applies no policy and starts
no check.

These names are public here and are not re-exported from `poisson_upstream`.
"""

from __future__ import annotations

from ._sets_json import from_json, public, to_json
from ._sets_objects import (
    CHANGE_SET_FORMAT,
    CLOSED_BY,
    GAP_REASONS,
    HELD_REASONS,
    BeforePoint,
    Candidate,
    ChangeSet,
    Close,
    Gap,
    Held,
    InvalidChangeSet,
    Measured,
    Refusals,
    RolledBack,
    Step,
)
from ._sets_rules import build, close_time, environments, next_before

__all__ = [
    "CHANGE_SET_FORMAT",
    "CLOSED_BY",
    "GAP_REASONS",
    "HELD_REASONS",
    "BeforePoint",
    "Candidate",
    "ChangeSet",
    "Close",
    "Gap",
    "Held",
    "InvalidChangeSet",
    "Measured",
    "Refusals",
    "RolledBack",
    "Step",
    "build",
    "close_time",
    "environments",
    "from_json",
    "next_before",
    "public",
    "to_json",
]
