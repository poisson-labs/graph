"""A clone whose refs git keeps in a reftable is read the same as one in git's files format, by
the branch source and by the setup source.

Every repository here is a real reftable repository made by git itself in the test's own folder
(`tests/own2_reftable.py`), from the hand-written and generated histories of the git sources'
tests, so what each must report is what those tests state for the files format. "The same" is the
same rules over the same log: where git writes a different log in a reftable (a clone's creation
of its remote branch; `git reflog expire --rewrite`), the source reads the log git wrote.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

import poisson_graph as pu
from tests import own2_reftable as rt
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests import own_strategies as gen
from tests.own_git import Spec
from tests.own_helpers import UNTIL, at, decl, entry
from tests.test_cs2_properties import MOVED, needs_the_adapter

SOURCES = {"branch": oh.branch, "setup": oh.setup}
INTERVALS = [
    (oh.SINCE, UNTIL),
    (at(0), at(2)),
    (at(2), at(4)),
    (at(1), at(1, 1)),
    (at(-20), at(-19)),
    (at(3, 30), at(9)),
]
PROMPT = [decl("support-prompt", "prompt", ["prompts/system.md"])]


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def made_in_a_reftable(
    monkeypatch: pytest.MonkeyPatch, make: Any, *args: Any, when: Any = None
) -> Any:
    with rt.reftable_git(monkeypatch, when=when):
        return make(*args)


def assert_reftable(repos: list[og.Repo]) -> None:
    assert repos and all(rt.is_reftable(r.path) for r in repos)
    assert not any((r.dot_git / "logs" / "refs").exists() for r in repos), (
        "a reftable keeps no log files"
    )


def pins_of(loaded: Any, changes: tuple[Any, ...]) -> list[Any]:
    return [pu.run_pin(loaded, change=c, side=side) for c in changes for side in sorted(c.pinnable)]


# --- the hand-written cases ---------------------------------------------------------------------------------

BRANCH_CASES = sorted(
    n for n in cases.CASES if n not in ("equal_tips",) and not n.startswith("declared")
)
SETUP_CASES = sorted(n for n in cases.CASES if n.startswith("declared"))


@pytest.mark.parametrize("name", BRANCH_CASES)
def test_reftable_the_branch_source_reads_each_hand_written_history_in_a_reftable_as_in_the_files_format(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = made_in_a_reftable(monkeypatch, cases.CASES[name], tmp_path)
    assert_reftable(case.repos)
    assert case.branch is not None
    loaded = oh.branch(case.registry)
    assert oh.rows(oh.polled(loaded)) == ref.ordered(case.branch)
    for since, until in INTERVALS:
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.branch, since, until), (
            since,
            until,
        )
    for change in oh.polled(loaded):
        for side in sorted(change.pinnable):
            ref_ = change.after if side == "after" else change.before
            assert pu.run_pin(loaded, change=change, side=side) == pu.Pin(
                side=side, kind="commit", ref=ref_
            )


@pytest.mark.parametrize("name", SETUP_CASES)
def test_reftable_the_setup_source_reads_each_hand_written_history_in_a_reftable_as_in_the_files_format(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = made_in_a_reftable(monkeypatch, cases.CASES[name], tmp_path)
    assert_reftable(case.repos)
    assert case.setup is not None
    if case.key is not None:
        monkeypatch.setenv(oh.HASH_KEY_ENV, case.key)
    loaded = oh.setup(
        case.registry, **({"hash_key_env": oh.HASH_KEY_ENV} if case.key is not None else {})
    )
    assert oh.rows(oh.polled(loaded)) == ref.ordered(case.setup)
    for since, until in INTERVALS:
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.setup, since, until), (
            since,
            until,
        )


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize(
    "name", ["monorepo", "declared", "earlier_gone", "middle_missing", "two_repos"]
)
def test_reftable_a_reftable_and_its_files_twin_give_equal_changes_and_equal_pins(
    name: str,
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    files = cases.CASES[name](tmp_path / "files")
    table = made_in_a_reftable(monkeypatch, cases.CASES[name], tmp_path / "reftable")
    assert_reftable(table.repos)
    by_files, by_table = SOURCES[which](files.registry), SOURCES[which](table.registry)
    for since, until in INTERVALS:
        got_files, got_table = oh.polled(by_files, since, until), oh.polled(by_table, since, until)
        assert got_table == got_files, (since, until)
        assert pins_of(by_table, got_table) == pins_of(by_files, got_files)


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_a_registry_of_a_reftable_clone_and_a_files_clone_is_read_in_one_poll(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rt.files_only(monkeypatch)
    case = cases.two_repos(tmp_path / "files")
    table = made_in_a_reftable(monkeypatch, cases.two_repos, tmp_path / "reftable")
    mixed = [case.registry[0], table.registry[1]]
    assert not rt.is_reftable(case.repos[0].path) and rt.is_reftable(table.repos[1].path)
    assert oh.polled(SOURCES[which](mixed)) == oh.polled(SOURCES[which](case.registry))


def test_reftable_the_marked_history_in_a_reftable_leaves_no_marker(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case = made_in_a_reftable(monkeypatch, cases.marked, tmp_path)
    assert_reftable(case.repos)
    with oh.all_logs(monkeypatch) as logs:
        texts = []
        for loaded in (oh.branch(case.registry), oh.setup(case.registry)):
            changes = oh.polled(loaded)
            assert changes
            texts.append(oh.emitted_by(changes, pins_of(loaded, changes)))
    oh.assert_no_marker(case.notes["markers"], *texts, logs.text(), *capfd.readouterr())


# --- what can be wrong with a reftable's log (CS2.13) ----------------------------------------------------------


def moved(root: Path) -> tuple[og.Repo, list[str], dict[str, Any]]:
    r = og.Repo(root / "pricing-service")
    ids = r.commits(
        [Spec({"prompts/system.md": f"{n}\n"}, parent=None if n == 0 else n - 1) for n in range(5)]
    )
    r.move(ids[0], cases.CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    return r, ids, entry(r, declared=PROMPT)


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_cs2_13_a_watched_ref_that_a_reftable_does_not_hold_is_an_instrument_error(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with rt.reftable_git(monkeypatch):
        r, _, registered = moved(tmp_path)
        r.git("update-ref", "-d", og.WATCHED)
    assert_reftable([r])
    oh.assert_failed(oh.intake(SOURCES[which]([registered])))
    oh.assert_failed(
        oh.intake(
            SOURCES[which](
                [
                    {
                        **registered,
                        "watch": [
                            {"ref": "refs/remotes/origin/nowhere", "environment": "production"}
                        ],
                    }
                ]
            )
        )
    )


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_empty_log_a_reftable_log_that_is_there_and_holds_no_entry_is_an_instrument_error(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    with rt.reftable_git(monkeypatch):
        r, _, registered = moved(tmp_path)
        r.empty()
    assert_reftable([r])
    for since, until in ((oh.SINCE, UNTIL), (at(0), at(1)), (at(100), at(200))):
        oh.assert_failed(oh.intake(SOURCES[which]([registered]), since, until))


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_log_start_a_poll_that_starts_before_the_oldest_entry_of_a_reftable_log_is_an_instrument_error(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    with rt.reftable_git(monkeypatch):
        r, ids, registered = moved(tmp_path)
        r.expire(at(3))
        assert r.entries() == [(ids[2], ids[3], at(3)), (ids[3], ids[4], at(4))]
    assert_reftable([r])
    loaded = SOURCES[which]([registered])
    for since in (oh.SINCE, at(2), at(3) - timedelta(seconds=1)):
        oh.assert_failed(oh.intake(loaded, since, UNTIL))
    assert [c.effective_at for c in oh.polled(loaded, at(3), UNTIL)] == [at(3), at(4)]
    assert [c.effective_at for c in oh.polled(loaded, at(4), UNTIL)] == [at(4)]


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_log_start_a_reftable_log_whose_oldest_entry_created_the_ref_is_whole(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with rt.reftable_git(monkeypatch):
        r, ids, registered = moved(tmp_path)
    assert_reftable([r])
    loaded = SOURCES[which]([registered])
    for since in (cases.CREATED - timedelta(days=3650), oh.SINCE, at(0)):
        assert [c.effective_at for c in oh.polled(loaded, since, UNTIL)] == [
            at(1),
            at(2),
            at(3),
            at(4),
        ]


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_rewritten_log_git_s_rewrite_option_in_a_reftable_keeps_the_oldest_entry_s_earlier_commit_so_the_log_does_not_reach_back(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    with rt.reftable_git(monkeypatch):
        r, ids, registered = moved(tmp_path)
        stamp = str(int(at(3).timestamp()))
        r.git(
            "reflog",
            "expire",
            "--rewrite",
            f"--expire={stamp}",
            f"--expire-unreachable={stamp}",
            og.WATCHED,
        )
        assert r.entries() == [(ids[2], ids[3], at(3)), (ids[3], ids[4], at(4))], (
            "not a creation, unlike the files format"
        )
    loaded = SOURCES[which]([registered])
    oh.assert_failed(oh.intake(loaded, oh.SINCE, UNTIL))
    assert [c.effective_at for c in oh.polled(loaded, at(3), UNTIL)] == [at(3), at(4)]


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_log_gap_a_reftable_log_with_entries_taken_from_its_middle(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = made_in_a_reftable(monkeypatch, cases.middle_missing, tmp_path)
    assert case.branch is not None
    loaded = SOURCES[which](
        [
            {
                **case.registry[0],
                "declared": [decl("pricing-code", "config", ["services/pricing/app.py"])],
            }
        ]
    )
    got = oh.polled(loaded)
    if which == "branch":
        assert oh.rows(got) == ref.ordered(case.branch)
    else:
        assert [c.effective_at for c in got] == [at(1), at(3), at(4), at(6)]


# --- real clones ----------------------------------------------------------------------------------------------


def real_clone(root: Path) -> tuple[og.Repo, list[str]]:
    origin = og.Repo(root / "origin")
    ids = origin.commits(
        [Spec({"prompts/system.md": f"{n}\n"}, parent=None if n == 0 else n - 1) for n in range(3)]
    )
    origin.branch(ids[0])
    clone = og.clone(origin, root / "pricing-service")
    origin.branch(ids[1])
    clone.fetch(at(1))
    origin.branch(ids[2])
    clone.fetch(at(2))
    return clone, ids


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_a_real_reftable_clone_gives_from_its_first_fetch_what_a_real_files_clone_gives(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    files, ids = real_clone(tmp_path / "files")
    table, same = made_in_a_reftable(monkeypatch, real_clone, tmp_path / "reftable", when=at(0, 30))
    assert ids == same
    assert_reftable([table])
    by_files = SOURCES[which]([entry(files, declared=PROMPT)])
    by_table = SOURCES[which]([entry(table, declared=PROMPT)])
    for since in (oh.FETCHED_SINCE, at(1, 30), at(2)):
        assert oh.polled(by_table, since, UNTIL) == oh.polled(by_files, since, UNTIL)
    assert [c.effective_at for c in oh.polled(by_table, oh.FETCHED_SINCE, UNTIL)] == [at(1), at(2)]


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_a_real_reftable_clone_s_log_begins_with_the_creation_git_wrote_and_is_read_as_whole(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Git writes, in a reftable clone and not in a files one, an entry for the creation of the
    # remote branch, at the time of the clone. Such a log is whole: a poll may start
    # before it, and the creation reports nothing.
    table, ids = made_in_a_reftable(monkeypatch, real_clone, tmp_path, when=at(0, 30))
    with rt.reftable_git(monkeypatch):
        assert table.entries() == [
            (None, ids[0], at(0, 30)),
            (ids[0], ids[1], at(1)),
            (ids[1], ids[2], at(2)),
        ]
    loaded = SOURCES[which]([entry(table, declared=PROMPT)])
    for since in (oh.SINCE, at(0), at(0, 30)):
        assert [c.effective_at for c in oh.polled(loaded, since, UNTIL)] == [at(1), at(2)]


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_a_reftable_clone_that_names_its_remote_is_fetched_at_every_poll(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with rt.reftable_git(monkeypatch, when=at(0, 30)):
        origin = og.Repo(tmp_path / "origin")
        c0, c1, c2 = origin.commits(
            [
                Spec({"prompts/system.md": f"{n}\n"}, parent=None if n == 0 else n - 1)
                for n in range(3)
            ]
        )
        origin.branch(c0)
        clone = og.clone(origin, tmp_path / "pricing-service")
        origin.branch(c1)
        clone.fetch(at(1))
    assert_reftable([clone])
    loaded = SOURCES[which]([entry(clone, fetch="origin", declared=PROMPT)])
    assert len(oh.polled(loaded, oh.FETCHED_SINCE, UNTIL)) == 1
    origin.branch(c2)  # pushed; nobody has fetched the clone
    got = oh.polled(loaded, oh.FETCHED_SINCE, datetime.now(UTC) + timedelta(hours=1))
    assert len(got) == 2, "the poll itself fetched"
    if which == "branch":
        assert (got[-1].before, got[-1].after) == (c1, c2)


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_cs2_19_a_shallow_reftable_clone_reports_exactly_what_a_shallow_files_clone_and_a_whole_one_do(
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rt.files_only(monkeypatch)
    full, shallow, ids = cases.shallow_pair(tmp_path / "files")
    table_full, table_shallow, same = made_in_a_reftable(
        monkeypatch, cases.shallow_pair, tmp_path / "reftable", when=at(0, 30)
    )
    assert ids == same
    assert_reftable([table_full, table_shallow])
    branch_rows, setup_rows = cases.shallow_rows(ids)
    expected = {"branch": branch_rows, "setup": setup_rows}[which]

    def registered(r: og.Repo) -> dict[str, Any]:
        return entry(
            r, "pricing-service", services=cases.SHALLOW_SERVICES, declared=cases.SHALLOW_DECLARED
        )

    for r in (full, shallow, table_full, table_shallow):
        assert oh.rows(oh.polled(SOURCES[which]([registered(r)]), oh.FETCHED_SINCE)) == ref.ordered(
            expected
        ), r.path


# --- generated histories ------------------------------------------------------------------------------------------


@contextmanager
def folder(tmp_path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir=tmp_path) as made:
        yield Path(made)


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_reftable_over_generated_histories_a_reftable_gives_what_the_reference_gives(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    needs_the_adapter()

    @MOVED
    @given(world=gen.worlds(), window=gen.windows(), lost=st.one_of(st.none(), st.integers(0, 4)))
    def holds(world: gen.World, window: Any, lost: int | None) -> None:
        since, _, until = window
        with folder(tmp_path) as root, pytest.MonkeyPatch.context() as patched:
            with rt.reftable_git(patched):
                built = gen.build(world, root)
                assert_reftable(list(built.repos.values()))
                if lost is not None:
                    built.repos[gen.MONO].drop(built.ids[gen.MONO][lost % len(built.ids[gen.MONO])])
                models = built.models()
            expected = {"branch": ref.branch, "setup": ref.setup}[which](models)
            loaded = SOURCES[which](built.registry)
            assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(expected, since, until)
            assert oh.rows(oh.polled(loaded)) == expected

    holds()
