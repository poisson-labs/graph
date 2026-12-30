"""What a working-tree ask can touch under `.git`, and what the README says of it.

A checkout can keep git's index in two files, one of them shared (`core.splitIndex`). Git sets the
time of the shared one to now whenever it reads it, so that it is not cleaned away while in use. No
setting of a single call turns that off. It is the one thing an ask can move, and no content of any
file changes.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

ROOT = Path(__file__).resolve().parent.parent
LONG_AGO = 1_600_000_000


@pytest.mark.parametrize("split", [True, False], ids=["a shared index", "one index"])
def test_an_ask_changes_no_content_under_git_and_moves_only_the_shared_index_s_time(
    split: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    repo = world.build(
        "solo", [["setup", "more/solo.toml"], ["write", "docs/a.md", "one\n"], ["commit", "base"]]
    )
    repo.write("docs/a.md", "two\n")
    if split:
        repo.git("update-index", "--split-index")
    top = repo.root / ".git"
    shared = {str(path.relative_to(repo.root)) for path in top.glob("sharedindex.*")}
    assert bool(shared) is split
    for path in top.rglob("*"):
        os.utime(path, (LONG_AGO, LONG_AGO), follow_symlinks=False)
    before = r.tree_state(repo.root)
    contents = {path: path.read_bytes() for path in top.rglob("*") if path.is_file()}

    answer = b.ask(b.tree(), setup=repo.root / "poisson.toml")

    assert answer.walk.input.unmatched_paths == ("solo:docs/a.md",)
    assert contents == {path: path.read_bytes() for path in top.rglob("*") if path.is_file()}
    moved = {
        str(path.relative_to(repo.root))
        for path in top.rglob("*")
        if path.stat().st_mtime != LONG_AGO
    }
    assert moved <= shared, "something but the shared index moved"
    assert set(before) == set(r.tree_state(repo.root))


def test_the_readme_says_so() -> None:
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    said = (
        "start no filter and no hook of the repo's, and change no content under `.git`. Git itself "
        "may freshen the time of its own shared index file there"
    )
    assert said in text
    assert "write nothing under `.git`" not in text
