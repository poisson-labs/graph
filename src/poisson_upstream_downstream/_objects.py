"""The names of DWN1 §10: the constants, the four asks, the run layer's objects, the answer and
the errors.

Every object is frozen, built with keywords and compares by value. An ask and a `LayerRun` check
nothing when they are made: `downstream` and `write_layer` check every value before they read or
write anything (§10, DWN1.32), so a wrong value is refused there, as a wrong argument.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from poisson_upstream import ChangeError
from poisson_upstream.map import SystemMap, Walk

DOWNSTREAM_FORMAT: str = "poisson.downstream/1"
LAYER_FORMAT: str = "poisson.run_layer/1"
LAYER_OBSERVES: tuple[str, ...] = ("tool",)
MAX_LAYER_RUNS: int = 1_000_000
ASKS: tuple[str, ...] = ("node", "files", "working_tree", "pull_request")
NOT_LOOKED_AT: tuple[str, ...] = ("not_known", "not_a_checkout", "other_repo", "not_asked")
LAYER_STATES: tuple[str, ...] = ("none", "read", "in_map")
HOME_FROM: tuple[str, ...] = ("repos", "home", "agent_repo")


# --- the errors ---------------------------------------------------------------------------------


class DownstreamError(ChangeError):
    """A refusal of this package's own. It carries a `reason` word from a closed list and one
    plain line. The line names a repo only by its registered name, and holds no path, no value
    read from a file and nothing git printed (§10, DWN1.31)."""

    def __init__(self, reason: str, line: str) -> None:
        super().__init__(line)
        self.reason = reason


class SetupError(DownstreamError):
    """The setup file was refused: `not_found`, `not_toml`, `no_system_name`, `not_at_head`."""


class RepoError(DownstreamError):
    """Git could not answer: `repo_unknown`, `not_a_checkout`, `no_git`, `git_failed`,
    `rev_unknown`, `base_unknown`, `no_merge_base`, `partial_clone`."""


class LayerError(DownstreamError):
    """The run layer was refused: `not_found`, `damaged`, `other_system`, `other_environment`,
    `too_many_runs`, `folder_not_own`."""


# --- the four asks ------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class AskNode:
    """A node's name, as given, and optionally a change kind (§4.1)."""

    name: str
    change_kind: str | None


@dataclass(frozen=True, kw_only=True)
class AskFiles:
    """Files on this machine by their absolute paths, and `(repo, path)` pairs that are never
    looked up on disk (§4.2)."""

    paths: tuple[str, ...]
    repo_paths: tuple[tuple[str, str], ...]


@dataclass(frozen=True, kw_only=True)
class AskWorkingTree:
    """The working tree's uncommitted changes, optionally from a commit of the home checkout
    (§4.3)."""

    since: str | None


@dataclass(frozen=True, kw_only=True)
class AskPullRequest:
    """One repo's commits from a base to a head, read from the local clone (§4.4)."""

    repo: str | None
    base: str | None
    head: str | None


# --- the run layer ------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class LayerRun:
    """Recorded runs that share a scenario, a time and the tools they called (§8.1)."""

    scenario: str
    at: datetime
    tools: tuple[str, ...]
    count: int


@dataclass(frozen=True, kw_only=True)
class RunLayer:
    """A run layer's values (§8.1). Its `observes` is always `LAYER_OBSERVES`."""

    system: str
    environment: str
    core_changed_at: datetime | None
    runs: tuple[LayerRun, ...]

    @property
    def id(self) -> str:
        """The id of the text this layer was read from, or of the text `to_json` writes."""
        read = getattr(self, "_read_id", None)
        if isinstance(read, str):
            return read
        from ._layer import layer_id

        return layer_id(self)


# --- the answer ---------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Asked:
    """What was asked and how it was resolved (§9.2), field for field. Times are datetimes,
    lists are tuples, and each entry of `repos` and `unplaced` is a mapping with §9.2's keys."""

    ask: str
    door: str
    name: str | None
    change_kind: str | None
    files: Mapping[str, int] | None
    unplaced: tuple[Mapping[str, Any], ...]
    repos: tuple[Mapping[str, Any], ...]
    home: str | None
    home_from: str | None
    since: str | None
    base: str | None
    head: str | None
    merge_bases: tuple[str, ...] | None
    base_from: str | None
    declaration_from: str
    environment: str | None
    min_runs: int
    as_of: datetime | None


@dataclass(frozen=True, kw_only=True)
class LayerUse:
    """The run layer's use (§9.3)."""

    state: str
    id: str | None
    runs: int
    scenarios: int
    since: datetime | None
    last_at: datetime | None
    core_changed_at: datetime | None
    core_changed_at_known: bool
    core_changed_at_from: str | None


@dataclass(frozen=True, kw_only=True)
class Tally:
    """The numbers a sentence needs (§9.4). Each is a count of things already in the walk or
    the map."""

    connected: bool
    core: bool
    changed: int
    changed_by_kind: Mapping[str, int]
    reaches: Mapping[str, int]
    scenarios: Mapping[str, Any]
    statuses: Mapping[str, int]
    not_on_map: int
    pending: int
    dead_ends: int
    cycles: int
    unmatched_paths: int
    unmatched_no_node: int
    files: Mapping[str, int]
    repos: Mapping[str, int]


@dataclass(frozen=True, kw_only=True)
class Answer:
    """One answer: the envelope `poisson.downstream/1` as objects (§9). `receipt` is GR1's
    receipt as its own text; `walk` and `map` are GR1's own objects."""

    asked: Asked
    layer: LayerUse
    counts: Tally
    declared: Mapping[str, tuple[str, ...]] | None
    receipt: str
    walk: Walk
    map: SystemMap

    @property
    def id(self) -> str:
        """The id of the text this answer was read from, or of the text `to_json` writes."""
        read = getattr(self, "_read_id", None)
        if isinstance(read, str):
            return read
        from ._envelope import answer_id

        return answer_id(self)


def carry_id(document: RunLayer | Answer, read_id: str) -> None:
    """Make a document read from a text carry that text's id."""
    object.__setattr__(document, "_read_id", read_id)
