"""A service's watched path in a registry is read in one form: written `agent`, `./agent`, `agent/` or
`.//agent/.`, it covers the same files, so a movement under it is reported for the service."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from poisson_graph.git._registry import Refusal, read_registry
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_cases import CREATED
from tests.own_git import Spec
from tests.own_helpers import at, entry, svc


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


START = {"libs/agent/main.py": b"1\n", "libs/agent-v2/main.py": b"1\n", "docs/a.md": b"1\n"}
UNDER = {**START, "libs/agent/main.py": b"2\n"}
#: Changes a directory whose name begins as the watched one does, and nothing under it.
BESIDE = {**UNDER, "libs/agent-v2/main.py": b"2\n"}

#: Ways to write `libs/agent`, the one form first.
WAYS = (
    "libs/agent",
    "./libs/agent",
    "libs//agent",
    "libs/agent/",
    "libs/./agent",
    "libs/agent/.",
    ".//libs//./agent//",
)


def _repo(tmp_path: Path) -> tuple[og.Repo, list[str]]:
    """A real repo whose watched ref moves twice: under the watched path, then beside it."""
    r = og.Repo(tmp_path / "app")
    ids = r.commits([Spec(START), Spec(UNDER, parent=0), Spec(BESIDE, parent=1)])
    r.move(ids[0], CREATED)
    r.move(ids[1], at(1))
    r.move(ids[2], at(2))
    return r, ids


def _reported(repo: og.Repo, *paths: str) -> list[tuple[str | None, str]]:
    loaded = oh.branch([entry(repo, "app", services=[svc("agent", paths)])])
    return [(c.before, c.after) for c in oh.polled(loaded)]


@pytest.mark.parametrize("way", WAYS)
def test_a_movement_under_a_watched_path_is_reported_however_the_path_is_written(
    tmp_path: Path, way: str
) -> None:
    repo, (start, under, _) = _repo(tmp_path)
    assert _reported(repo, way) == [(start, under)]


@pytest.mark.parametrize("way", ["./libs/agent/main.py", "libs//agent/main.py"])
def test_a_watched_file_is_reported_however_its_path_is_written(tmp_path: Path, way: str) -> None:
    repo, (start, under, _) = _repo(tmp_path)
    assert _reported(repo, way) == [(start, under)]


def test_one_path_written_two_ways_reports_a_movement_once(tmp_path: Path) -> None:
    repo, (start, under, _) = _repo(tmp_path)
    assert _reported(repo, "libs/agent", "./libs//agent/") == [(start, under)]


@pytest.mark.parametrize("nothing", [".", "./", "././", ".//"])
def test_a_path_that_names_nothing_covers_no_file(tmp_path: Path, nothing: str) -> None:
    repo, (start, under, _) = _repo(tmp_path)
    assert _reported(repo, nothing) == []
    # beside a path that names something, it adds nothing
    assert _reported(repo, nothing, "libs/agent") == [(start, under)]


def test_no_paths_still_means_the_whole_repo(tmp_path: Path) -> None:
    repo, (start, under, beside) = _repo(tmp_path)
    assert _reported(repo) == [(start, under), (under, beside)]


def _paths(*paths: Any) -> tuple[str, ...]:
    (repo,) = read_registry([entry("/work/app", "app", services=[svc("agent", paths)])])
    return repo.services[0].paths


def test_paths_already_in_one_form_are_kept_as_given() -> None:
    given = ("libs/agent", "a.b/..c/d.", "docs/a.md", "libs/agent", ".github", "a b/*", "a\\b")
    assert _paths(*given) == given


@pytest.mark.parametrize("path", ["", "/libs/agent", "../agent", "./libs/../agent", "libs/..", 3])
def test_what_a_registry_refused_it_still_refuses(path: Any) -> None:
    with pytest.raises(Refusal, match="a path is empty, absolute or has a .. part"):
        _paths("libs/agent", path)
