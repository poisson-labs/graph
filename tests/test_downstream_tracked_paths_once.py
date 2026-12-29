"""The paths of the read of tracked changes are joined once each, and quickly.

Git prints a deleted file twice and an unmerged one three times, and a path can be in both of the
read's two answers. An ask keeps its paths in a set, so a path listed twice shows in no answer;
the list itself is held here. No git is started: the one function that runs it is replaced by one
that gives back what git would print.
"""

from __future__ import annotations

import time

import pytest

from poisson_graph.downstream import _git


def tracked(monkeypatch: pytest.MonkeyPatch, staged: list[bytes], on_disk: list[bytes]) -> object:
    """The read of a folder with no filter driver, where git prints these paths for the commit
    against the index and these for the index against the files."""
    printed = {"diff-index": staged, "ls-files": on_disk}

    def run(_root: str, args: list[str], _settings: tuple[str, ...] = ()) -> tuple[int, bytes]:
        if args[0] == "config":
            return 1, b""
        return 0, b"".join(path + b"\x00" for path in printed[args[0]])

    monkeypatch.setattr(_git, "_run", run)
    return _git.Git().tracked("/nowhere", "0" * 40)


def test_a_path_git_prints_more_than_once_is_listed_once_and_the_commit_s_differences_come_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    staged = [b"staged", b"staged-and-edited", b"unmerged"]
    on_disk = [b"deleted", b"deleted", b"edited", b"staged-and-edited", *[b"unmerged"] * 3]
    assert tracked(monkeypatch, staged, on_disk) == [
        b"staged",
        b"staged-and-edited",
        b"unmerged",
        b"deleted",
        b"edited",
    ]


def test_fifty_thousand_paths_in_both_answers_are_joined_in_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Looking each path up in a list takes three times the seconds allowed here, or more."""
    paths = [b"services/some-service/src/module_%05d.py" % n for n in range(50_000)]
    started = time.process_time()
    found = tracked(monkeypatch, paths[::2], [path for path in paths for _ in range(2)])
    assert time.process_time() - started < 5
    assert found == paths[::2] + paths[1::2]
