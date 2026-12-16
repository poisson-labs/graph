"""A log in which an entry other than the oldest has no earlier commit is
an instrument error, for the branch source and the setup source, in git's files format and in a
reftable.

Such a log cannot say what moved: read entry by entry, every entry with no earlier commit is a
creation, so its movement reports nothing and the poll vouches for the interval, which is the false
"nothing changed". So the whole log is an instrument error, and every poll of the clone
fails, whatever its interval: the interval that holds the entry, one before it and one after it.
A log whose only entry with no earlier commit is its oldest is read as before.

The reftable logs are real: git 2.48's own `git refs migrate --ref-format=reftable` writes every
entry it migrates with no earlier commit
(`test_reftable_git_s_own_migration_keeps_every_entry_and_may_lose_its_earlier_commit`). A later
git keeps each entry's earlier commit; there the tests of such a log skip, and one test holds
that the migrated log is read as the files-format log was.
Git writes no such entry in the files format (deleting a ref deletes its log, in either format, and
its migration to the files format writes a wrong earlier commit, not none), so the files-format logs
are git's own with one entry's earlier commit taken out by hand, as a log edited or damaged by
something other than git would be.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from tests import own2_reftable as rt
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec
from tests.own_helpers import UNTIL, at, decl, entry
from tests.test_cs2_properties import MOVED, needs_the_adapter

SOURCES = {"branch": oh.branch, "setup": oh.setup}
PROMPT = [decl("support-prompt", "prompt", ["prompts/system.md"])]
NULL = "0" * 40

# Every interval a poll may ask about: the whole of it, one that holds the entry with no earlier
# commit (at minute 2 in the hand-written logs), one wholly before it and one wholly after it.
WINDOWS = [(oh.SINCE, UNTIL), (at(1, 30), at(2, 30)), (at(0, 30), at(1, 30)), (at(3, 30), at(9))]


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def history(root: Path, moves: int) -> tuple[og.Repo, list[str], dict[str, Any]]:
    """A clone whose watched ref was created at `cases.CREATED` and then moved `moves` times, at
    minutes 1, 2, ...; each commit changes the declared prompt, so both sources report each move."""
    r = og.Repo(root / "pricing-service")
    ids = r.commits(
        [
            Spec({"prompts/system.md": f"{n}\n"}, parent=None if n == 0 else n - 1)
            for n in range(moves + 1)
        ]
    )
    r.move(ids[0], cases.CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    return r, ids, entry(r, declared=PROMPT)


def without_earlier_commit(r: og.Repo, position: int) -> None:
    """Take the earlier commit out of the entry at that position of the files-format log (0 is the
    oldest), leaving every other entry and the ref itself as git wrote them."""
    path = r.log_path()
    lines = path.read_text().splitlines(keepends=True)
    head, rest = lines[position].split(" ", 1)
    assert len(head) == 40
    lines[position] = f"{NULL} {rest}"
    path.write_text("".join(lines))
    assert r.entries()[position][0] is None


def migrated(r: og.Repo, *, loses: bool | None = None) -> None:
    """Migrate the repository to a reftable with git's own `git refs migrate`. With `loses`,
    skip the test unless this machine's git does (True) or does not (False) write the migrated
    entries after the oldest with no earlier commit."""
    version = ".".join(map(str, rt.git_version()))
    r.git("refs", "migrate", "--ref-format=reftable", ok=False)
    if not rt.is_reftable(r.path):
        pytest.skip(f"this machine's git ({version}) cannot migrate to a reftable")
    later = rt.entries(r.dot_git, og.WATCHED)[1:]
    if loses is True and any(e[0] is not None for e in later):
        pytest.skip(
            f"this machine's git ({version}) keeps each entry's earlier commit when it migrates, so it makes no such log"
        )
    if loses is False and any(e[0] is None for e in later):
        pytest.skip(f"this machine's git ({version}) migrates every entry with no earlier commit")


def migration_loses_earlier_commits(root: Path) -> bool:
    """Whether this machine's `git refs migrate` writes entries with no earlier commit. False
    too where git cannot migrate at all."""
    r, _, _ = history(root, 1)
    r.git("refs", "migrate", "--ref-format=reftable", ok=False)
    return rt.is_reftable(r.path) and rt.entries(r.dot_git, og.WATCHED)[1][0] is None


def assert_every_poll_fails(loaded: Any, windows: Any = WINDOWS) -> None:
    for since, until in windows:
        oh.assert_failed(oh.intake(loaded, since, until))


# --- the files format -------------------------------------------------------------------------------


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize("position", [1, 2, 4], ids=["second", "middle", "newest"])
def test_cs2_no_earlier_commit_a_files_log_with_an_entry_other_than_the_oldest_with_no_earlier_commit_is_an_instrument_error(
    which: str,
    position: int,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r, _, registered = history(tmp_path, 4)
    assert oh.polled(SOURCES[which]([registered])), (
        "before the entry loses its earlier commit, the log reports"
    )
    without_earlier_commit(r, position)
    assert not rt.is_reftable(r.path)
    assert_every_poll_fails(SOURCES[which]([registered]))


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_one_such_log_fails_the_whole_poll_of_a_registry_whose_other_clone_is_whole(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    whole, _, first = history(tmp_path / "a", 3)
    broken, _, second = history(tmp_path / "b", 3)
    second = {
        **second,
        "name": "search-service",
        "services": [{**second["services"][0], "service": "search"}],
        "declared": [decl("search-prompt", "prompt", ["prompts/system.md"])],
    }
    without_earlier_commit(broken, 2)
    assert oh.polled(SOURCES[which]([first]))
    assert_every_poll_fails(SOURCES[which]([first, second]))


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_a_files_log_whose_only_entry_with_no_earlier_commit_is_its_oldest_is_read_as_before(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r, ids, registered = history(tmp_path, 4)
    assert [e[0] for e in r.entries()] == [None, *ids[:4]]
    got = oh.polled(SOURCES[which]([registered]))
    assert [c.effective_at for c in got] == [at(1), at(2), at(3), at(4)]
    for since, until in WINDOWS:
        oh.polled(SOURCES[which]([registered]), since, until)


# --- a reftable, made by git's own migration --------------------------------------------------------


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_a_reftable_made_by_git_refs_migrate_is_an_instrument_error(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r, ids, registered = history(tmp_path, 4)
    assert oh.polled(SOURCES[which]([registered]))
    before = r.entries()
    migrated(r, loses=True)
    after = rt.entries(r.dot_git, og.WATCHED)
    assert [(e[1], e[2]) for e in after] == [(e[1], e[2]) for e in before]
    assert [e[0] for e in after] == [None] * 5
    assert not (r.dot_git / "logs" / "refs").exists()
    assert_every_poll_fails(SOURCES[which]([registered]))


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_a_migrated_reftable_that_keeps_each_earlier_commit_is_read_as_its_files_log_was(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r, _, registered = history(tmp_path, 4)
    before = r.entries()
    want = [oh.polled(SOURCES[which]([registered]), since, until) for since, until in WINDOWS]
    assert want[0]
    migrated(r, loses=False)
    assert rt.entries(r.dot_git, og.WATCHED) == before
    assert not (r.dot_git / "logs" / "refs").exists()
    assert [
        oh.polled(SOURCES[which]([registered]), since, until) for since, until in WINDOWS
    ] == want


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_a_migrated_reftable_log_of_one_entry_is_read_as_before(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    r, _, registered = history(tmp_path, 0)
    migrated(r)
    assert [e[0] for e in rt.entries(r.dot_git, og.WATCHED)] == [None]
    for since, until in WINDOWS:
        assert oh.polled(SOURCES[which]([registered]), since, until) == ()


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_no_earlier_commit_a_migrated_reftable_that_moves_on_afterwards_is_still_an_instrument_error(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Git goes on writing whole entries once the clone keeps a reftable; the migrated entries
    # before them still have no earlier commit, so the log still cannot say what moved.
    rt.files_only(monkeypatch)
    r, ids, registered = history(tmp_path, 2)
    extra = r.commits([Spec({"prompts/system.md": "later\n"}, parent=None)], loose=True)[0]
    migrated(r, loses=True)
    with rt.reftable_git(monkeypatch):
        r.move(extra, at(5))
        found = r.entries()
    assert [e[0] for e in found] == [None, None, None, ids[2]]
    assert_every_poll_fails(SOURCES[which]([registered]), [*WINDOWS, (at(4, 30), at(5, 30))])


# --- generated histories ----------------------------------------------------------------------------


@contextmanager
def folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


def window_of(start: int, length: int) -> tuple[datetime, datetime]:
    since = at(start, 30) if start >= 0 else oh.SINCE
    return since, since + timedelta(minutes=length)


@pytest.fixture
def loses(tmp_path: Path) -> bool:
    """Whether this machine's `git refs migrate` writes entries with no earlier commit, found once
    per test after the module is checked: a missing module fails here, before a single history is
    generated, where hypothesis would otherwise shrink it by building repository after repository."""
    needs_the_adapter()
    with folder(tmp_path) as probe:
        return migration_loses_earlier_commits(probe)


@pytest.mark.parametrize("which", sorted(SOURCES))
@MOVED
@given(
    data=st.data(),
    moves=st.integers(1, 5),
    start=st.integers(-1, 6),
    length=st.integers(1, 8),
    reftable=st.booleans(),
)
def test_cs2_no_earlier_commit_over_generated_logs_any_entry_but_the_oldest_with_no_earlier_commit_fails_every_poll(
    which: str,
    loses: bool,
    tmp_path: Path,
    data: st.DataObject,
    moves: int,
    start: int,
    length: int,
    reftable: bool,
) -> None:
    since, until = window_of(start, length)
    with folder(tmp_path) as root, pytest.MonkeyPatch.context() as patched:
        rt.files_only(patched)
        r, _, registered = history(root, moves)
        # Recorded, so `--hypothesis-show-statistics` shows which log each example was.
        if reftable and loses:
            event("a reftable, migrated by git")
            migrated(r)
        else:
            event("a files-format log, one earlier commit taken out")
            without_earlier_commit(r, data.draw(st.integers(1, moves), label="position"))
        oh.assert_failed(oh.intake(SOURCES[which]([registered]), since, until))
