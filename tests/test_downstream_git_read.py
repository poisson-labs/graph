"""The read of tracked changes in a working-tree ask: two questions put to git, not one.

`git diff-index --cached` says which paths differ between the commit and git's index, and opens
no file. `git ls-files --modified --deleted` says which differ between the index and the files
on disk; for a file whose size is as recorded and whose time moved, git compares the bytes
itself. So a checkout that was copied (every file written anew), a file saved again with the
same bytes, and a file that was only touched are not read as changed.

Held here:

- which calls are made, argument for argument, in the checkout and in each checked-out
  submodule, and which are not made: where a filter driver's name holds `=`, after a first read
  that failed, and in a folder with no commit;
- the answer, against a second working-out that asks git for plain listings only
  (`tests/support/dwn1_kit/index.py`), on generated repositories and in each state by hand,
  each in a checkout as built and in a copy of it;
- that no ask writes a byte under a checkout or runs a program the repo names, in a copy too,
  and that the test's own run of the second read with no filter setting does run one.

A file under a filter that rewrites it (as Git LFS does) may be listed when its time moved: with
the filter switched off its bytes on disk are not the stored ones. No other unchanged file is.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import index as ix
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D
from tests.support.dwn1_kit.repos import covered, unmatched

ROOT = Path(__file__).resolve().parent.parent
G5 = ["diff-index", "--cached", "--name-only", "-z", "--no-renames", "--ignore-submodules=dirty"]
G5B = ["ls-files", "--modified", "--deleted", "-z"]
READS = ("G5a", "G5", "G5b")
WHERE = ["as built", "copied"]
QUIET = [
    HealthCheck.too_slow,
    HealthCheck.filter_too_much,
    HealthCheck.function_scoped_fixture,
    HealthCheck.data_too_large,
]
#: A checkout of the solo setup whose files all lie outside its nodes' folders, so the walk
#: lists every changed path by name.
BASE: list[list[Any]] = [
    ["setup", "more/solo.toml"],
    ["write", "docs/a.md", "one a\n"],
    ["write", "docs/b.md", "one b\n"],
    ["write", "docs/c.md", "one c\n"],
    ["write", "docs/d/e.md", "one e\n"],
]


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> r.World:
    w = r.World(tmp_path / "world")
    w.record(monkeypatch)
    empty = tmp_path / "empty-temporary-folder"
    empty.mkdir()
    monkeypatch.setenv("TMPDIR", str(empty))
    monkeypatch.setattr(tempfile, "tempdir", None)
    w.temporary = empty  # type: ignore[attr-defined]
    return w


def built(world: r.World, *more: list[Any], name: str = "solo") -> r.Repo:
    """The base checkout with one commit, `base`, and every file dated in the past."""
    return world.build(name, [*BASE, *more, ["commit", "base"], ["settle"]])


def place(repo: r.Repo, where: str) -> Path:
    """The checkout itself, or a copy of it made as `cp -R` makes one."""
    return repo.root if where == "as built" else ix.copied(repo)


def paths(world: r.World, root: Path, since: str | None = None) -> set[str]:
    """The paths a working-tree ask finds in a checkout of the solo setup, read back from the
    walk. The ask changes no node, leaves every byte under the checkout as it was, makes nothing
    in the temporary folder and leaves no mark."""
    before = r.tree_state(root)
    got = b.doc(b.ask(b.tree(since), setup=root / "poisson.toml"))
    moved = r.changed_between(before, r.tree_state(root))
    assert moved == [], f"the ask wrote under the checkout: {moved[:6]}"
    assert os.listdir(world.temporary) == []  # type: ignore[attr-defined]
    assert world.marks() == [], f"a planted program ran: {world.marks()}"
    assert got["walk"]["changed"] == [], "a path fell under a node's folder"
    return unmatched(got, "solo")


def in_folder(world: r.World, folder: Path) -> list[dict[str, Any]]:
    return [c for c in world.calls() if os.path.realpath(c["cwd"]) == str(folder)]


def rows_in(world: r.World, folder: Path) -> list[str | None]:
    return [r.which_row(c) for c in in_folder(world, folder)]


def reads_in(world: r.World, folder: Path) -> list[list[str]]:
    """Every recorded call in one folder that reads tracked changes in any form, as its
    arguments after the opening."""
    return [
        c["args"][4:]
        for c in in_folder(world, folder)
        if "diff-index" in c["args"] or "--modified" in c["args"]
    ]


def head_of(world: r.World, folder: Path) -> str:
    return world.git(folder, "rev-parse", "HEAD")


def hold_the_three_calls(world: r.World, folder: Path, commit: str, label: str) -> list[str]:
    """Hold one folder's recorded calls to the read of tracked changes: the listing of filter
    drivers, then the commit against the index with no setting, then the index against the
    files with the three settings for each driver the folder names, one straight after the
    other, each once, and nothing else in their place. Returns the settings the last was given."""
    calls = in_folder(world, folder)
    rows = [r.which_row(c) for c in calls]
    assert None not in rows, (
        f"{label}: a call the table does not hold: {calls[rows.index(None)]['args'][4:]}"
    )
    assert [x for x in rows if x in (*READS, "G6")] == list(READS), f"{label}: {rows}"
    at = rows.index("G5a")
    assert rows[at : at + 3] == list(READS), f"{label}: {rows}"
    assert calls[at]["args"][4:] == r.G5A, label
    assert calls[at + 1]["args"][4:] == [*G5, commit, "--"], f"{label}: {calls[at + 1]['args']}"
    off = r.switched_off(world.drivers(folder))
    assert calls[at + 2]["args"][4:] == [*off, *G5B], f"{label}: {calls[at + 2]['args']}"
    assert reads_in(world, folder) == [[*G5, commit, "--"], [*off, *G5B]], label
    return off


def second_read(world: r.World, root: Path, *settings: str) -> subprocess.CompletedProcess[bytes]:
    """The index against the files, run by the test with the real git under the git-environment
    rule, with these settings and no other."""
    env = {
        **world.env(),
        **r.SET,
        "GIT_CEILING_DIRECTORIES": str(Path(root).parent),
        **r.user_config_env(),
    }
    return subprocess.run(
        [world.real, *r.OPENING, *settings, *G5B],
        cwd=root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )


# --- the calls -----------------------------------------------------------------------------------

SOLO_INSIDE = [
    f"vendor/{name}{deep}"
    for name in ("watched", "moved", "clean", "dirty", "new-inside", "deep-dirty")
    for deep in ("", "/deep")
]


def test_in_the_planted_checkout_and_in_each_of_its_submodules_the_read_is_the_three_calls_in_order(
    world: r.World,
) -> None:
    """One driver is named in the checkout and in each submodule, to any depth: thirteen folders
    with a commit, as built and in a copy."""
    solo = world.recipe("solo")["solo"]
    copy = ix.copied(solo)
    world.clear_marks()
    spy = r.switched_off(["spy"])
    for root in (solo.root, copy):
        for since in (None, "HEAD"):
            world.clear_calls()
            b.ask(b.tree(since), setup=root / "poisson.toml")
            label = f"{root.name}, since {since}"
            assert hold_the_three_calls(world, root, solo.id("base"), label) == spy
            for inside in SOLO_INSIDE:
                folder = root / inside
                given = hold_the_three_calls(
                    world, folder, head_of(world, folder), f"{label}, {inside}"
                )
                assert given == spy, f"{label}, {inside}"
            assert {os.path.realpath(c["cwd"]) for c in world.calls()} == {
                str(root),
                *(str(root / inside) for inside in SOLO_INSIDE),
            }
            assert r.filters_broken(world, world.calls()) == [], label
    assert world.marks() == []


def test_with_no_driver_named_the_second_read_is_given_no_setting_and_a_folder_with_no_commit_is_read_from_its_index_alone(
    world: r.World,
) -> None:
    """Three repos with two commits each and no filter driver, and a fourth with no commit: the
    home checkout is compared from the commit named, every other from its own."""
    trio = world.recipe("trio")
    app, pricing, booking, unborn = (
        trio["app"],
        trio["pricing-service"],
        trio["booking-service"],
        trio["unborn"],
    )
    mapped = {
        "pricing-service": pricing.root,
        "booking-service": booking.root,
        "extra": unborn.root,
    }
    world.git(app.root, "branch", "side", "HEAD~1")
    seen: set[str | None] = set()
    for since, home in ((None, app.id("next")), ("side", app.id("base"))):
        world.clear_calls()
        b.ask(b.tree(since), setup=app.root / "poisson.toml", home="app", repos=mapped)
        assert hold_the_three_calls(world, app.root, home, f"app, since {since}") == []
        for other in (pricing, booking):
            assert hold_the_three_calls(world, other.root, other.id("next"), other.name) == []
        rows = rows_in(world, unborn.root)
        assert None not in rows and [x for x in rows if x in (*READS, "G6")] == ["G6"], rows
        assert reads_in(world, unborn.root) == []
        seen.update(r.which_row(c) for c in world.calls())
    assert seen == {"G1", "G2", "G3", "G4", "G5a", "G5", "G5b", "G6", "G7", "G8", "G11", "G12"}, (
        sorted(str(x) for x in seen)
    )


def test_a_pull_request_ask_makes_none_of_the_three_calls(world: r.World) -> None:
    app = world.recipe("trio")["app"]
    world.git(app.root, "branch", "side", "HEAD~1")
    world.clear_calls()
    b.ask(b.pull(base="side", head="main"), setup=app.root / "poisson.toml", home="app")
    rows = [r.which_row(c) for c in world.calls()]
    assert rows and None not in rows and not [x for x in rows if x in (*READS, "G6")], rows
    assert not [c for c in world.calls() if "--modified" in c["args"] or "diff-index" in c["args"]]


def test_the_second_read_is_given_the_three_settings_for_each_driver_the_folder_names_and_the_first_none(
    world: r.World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drivers named in the repo's own config and in the user's own, one of them asked for by no
    file: the settings are for every one, sorted, each once, on the second read alone."""
    repo = built(world, ["write", ".gitattributes", "*.md filter=mine\n"])
    repo.config("filter.mine.clean", world.marker("mine-clean", True))
    repo.config("filter.unused.required", "true")
    r.user_config(
        monkeypatch,
        tmp_path,
        f'[filter "theirs"]\n\tclean = {world.marker("theirs-clean", True)}\n\trequired = true\n',
    )
    world.clear_marks()
    for root in (repo.root, ix.copied(repo)):
        world.clear_calls()
        b.ask(b.tree(), setup=root / "poisson.toml")
        given = hold_the_three_calls(world, root, repo.id("base"), root.name)
        assert given == [
            "-c",
            "filter.mine.clean=",
            "-c",
            "filter.mine.process=",
            "-c",
            "filter.mine.required=false",
            "-c",
            "filter.theirs.clean=",
            "-c",
            "filter.theirs.process=",
            "-c",
            "filter.theirs.required=false",
            "-c",
            "filter.unused.clean=",
            "-c",
            "filter.unused.process=",
            "-c",
            "filter.unused.required=false",
        ]
        carrying = [
            r.which_row(c)
            for c in world.calls()
            if [a for a in c["args"] if a.startswith("filter.")]
        ]
        assert carrying == ["G5b"], "a filter setting stands on the second read alone"
        assert world.marks() == []


def equals(world: r.World, key: str, *, name: str = "solo") -> r.Repo:
    """A checkout whose `*.md` files ask for a driver named `a=b`: a clean filter or a filter
    process, `required`, leaving a mark when run. Git cuts `-c <name>=<value>` at the first `=`,
    so no setting can switch such a driver off."""
    repo = built(world, ["write", ".gitattributes", "*.md filter=a=b\n"], name=name)
    program = (
        world.marker(f"{name}-equals", True)
        if key == "clean"
        else world.process_filter(f"{name}-equals")
    )
    repo.config(f"filter.a=b.{key}", program)
    repo.config("filter.a=b.required", "true")
    world.clear_marks()
    return repo


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("key", ["clean", "process"])
def test_where_a_driver_s_name_holds_an_equals_sign_neither_read_is_run_and_the_ask_is_refused(
    key: str, where: str, world: r.World
) -> None:
    repo = equals(world, key)
    (repo.root / "docs/a.md").write_text("two a\n")
    root = place(repo, where)
    assert world.drivers(root) == ["a=b"]
    before = r.tree_state(root)
    world.clear_calls()
    for since in (None, "HEAD"):
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(since), setup=root / "poisson.toml")
        assert caught.value.reason == "git_failed"
    rows = rows_in(world, root)
    assert "G5a" in rows and None not in rows and "G5" not in rows and "G5b" not in rows, rows
    assert reads_in(world, root) == [], "neither read was run there, in any form"
    assert not [c for c in world.calls() if [a for a in c["args"] if a.startswith("filter.")]], (
        "no setting is tried for such a driver"
    )
    assert world.marks() == [], f"the driver's filter ran: {world.marks()}"
    assert r.changed_between(before, r.tree_state(root)) == []
    if where == "copied":
        second_read(world, root, *r.switched_off(["a=b"]))
        assert world.marks() == ["solo-equals"], (
            "the control: given its three settings, the second read still runs the driver"
        )


@pytest.mark.parametrize("where", WHERE)
def test_a_submodule_with_such_a_driver_is_counted_as_changed_and_neither_read_is_run_inside_it(
    where: str, world: r.World
) -> None:
    """Nothing inside the submodule changed. Its path is still counted and the ask is answered;
    the checkout that holds it is read with the three calls."""
    world.build(
        "eqlib",
        [
            ["write", ".gitattributes", "*.py filter=a=b\n"],
            ["write", "lib.py", "lib = 1\n"],
            ["commit", "lib"],
        ],
    )
    home = built(world, ["submodule", "sub", "eqlib"])
    inner = home.subs["sub"]
    world.git(inner.root, "config", "filter.a=b.clean", world.marker("inner-equals", True))
    world.git(inner.root, "config", "filter.a=b.required", "true")
    world.clear_marks()
    root = place(home, where)
    world.clear_calls()
    assert paths(world, root) == {"sub"}
    rows = rows_in(world, root / "sub")
    assert "G5a" in rows and None not in rows and "G5" not in rows and "G5b" not in rows, rows
    assert reads_in(world, root / "sub") == []
    assert hold_the_three_calls(world, root, home.id("base"), where) == []
    world.git(root / "sub", "config", "--unset", "filter.a=b.clean")
    world.git(root / "sub", "config", "--unset", "filter.a=b.required")
    assert paths(world, root) == set(), "without the driver the same submodule has no change"


def test_where_the_first_read_cannot_answer_the_second_is_not_run(world: r.World) -> None:
    """The tree of the commit compared from is gone from the object store, so git cannot
    compare that commit with the index. The index against the files would still answer."""
    repo = built(world)
    repo.write("docs/a.md", "two a\n")
    repo.commit("next")
    repo.settle()
    setup = repo.root / "poisson.toml"
    assert paths(world, repo.root, repo.id("base")) == {"docs/a.md"}
    tree = world.git(repo.root, "rev-parse", f"{repo.id('base')}^{{tree}}")
    stored = repo.root / ".git" / "objects" / tree[:2] / tree[2:]
    assert stored.is_file() and tree != world.git(repo.root, "rev-parse", "HEAD^{tree}")
    stored.unlink()
    assert second_read(world, repo.root).returncode == 0
    world.clear_calls()
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(repo.id("base")), setup=setup)
    assert caught.value.reason == "git_failed"
    rows = rows_in(world, repo.root)
    assert None not in rows and [x for x in rows if x in (*READS, "G6")] == ["G5a", "G5"], rows
    assert reads_in(world, repo.root) == [[*G5, repo.id("base"), "--"]]
    assert paths(world, repo.root) == set(), "compared from its own commit it is read as before"


def test_in_a_partial_clone_that_lacks_the_tree_the_first_read_needs_the_second_is_not_run(
    world: r.World,
) -> None:
    """A clone made without trees holds only those its checkout needed. Compared from an older
    commit, git cannot answer the first read, and nothing is fetched. A git older than 2.44
    reads no partial clone at all, and is refused before either read."""
    origin = world.build(
        "origin",
        [
            ["setup", "more/solo.toml"],
            ["write", "docs/a.md", "a\n"],
            ["commit", "one"],
            ["write", "docs/a.md", "a2\n"],
            ["write", "docs/b.md", "b\n"],
            ["commit", "two"],
        ],
    )
    treeless = world.partial("treeless", origin, "tree:0")
    world.clear_marks()
    before = r.tree_state(treeless.root)
    world.clear_calls()
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(origin.id("one")), setup=treeless.root / "poisson.toml")
    assert caught.value.reason == "partial_clone"
    rows = rows_in(world, treeless.root)
    assert None not in rows and "G5b" not in rows, rows
    if r.reads_partial_clones():
        assert [x for x in rows if x in (*READS, "G6")] == ["G5a", "G5"], rows
        assert reads_in(world, treeless.root) == [[*G5, origin.id("one"), "--"]]
    else:
        assert set(rows) <= {"G1", "G2", "G3"}, rows
    assert world.marks() == [], "git started the promisor remote's ssh command: a fetch"
    assert r.changed_between(before, r.tree_state(treeless.root)) == []


def test_a_home_checkout_with_no_commit_is_read_from_its_index_alone(world: r.World) -> None:
    repo = world.build(
        "solo",
        [
            ["setup", "more/solo.toml"],
            ["write", "docs/a.md", "a\n"],
            ["stage", "poisson.toml"],
            ["stage", "docs/a.md"],
            ["write", "docs/new.md", "untracked\n"],
        ],
    )
    for root in (repo.root, ix.copied(repo)):
        world.clear_calls()
        assert paths(world, root) == {"poisson.toml", "docs/a.md", "docs/new.md"}
        rows = rows_in(world, root)
        assert None not in rows and [x for x in rows if x in (*READS, "G6")] == ["G6"], rows
        assert reads_in(world, root) == []


@pytest.mark.parametrize("where", WHERE)
def test_a_submodule_with_no_commit_checked_out_is_read_from_its_index_alone(
    where: str, world: r.World
) -> None:
    world.build("lib", [["write", "lib.py", "lib = 1\n"], ["commit", "lib"]])
    home = built(world, ["submodule", "sub", "lib"])
    world.git(home.root / "sub", "checkout", "-q", "--orphan", "fresh")
    root = place(home, where)
    world.clear_calls()
    assert paths(world, root) == {"sub"}, "every path of its index is a change"
    rows = rows_in(world, root / "sub")
    assert None not in rows and [x for x in rows if x in (*READS, "G6")] == ["G6"], rows
    assert reads_in(world, root / "sub") == []
    hold_the_three_calls(world, root, home.id("base"), where)


# --- the answer, on generated repositories ----------------------------------------------------

FILES = [
    f"{folder}/{name}"
    for folder in ("docs", "docs/deep", "notes", "agent", "services/svc")
    for name in ("a.md", "b.md", "c.py")
]
VERBS = [
    "edit",
    "edit-same-size",
    "delete",
    "rename",
    "new",
    "ignored",
    "same",
    "touch",
    "stage",
    "stage-then-undo",
    "add",
    "add-then-delete",
    "intent",
    "intent-then-delete",
    "move",
    "move-then-delete",
]
EDITS = st.lists(
    st.tuples(st.sampled_from(VERBS), st.integers(0, len(FILES) - 1), st.integers(0, 99)),
    max_size=12,
)


def take(repo: r.Repo, verb: str, path: str, salt: int) -> None:
    """One step of a generated history of uncommitted work. A step that does not apply to the
    checkout as it stands changes nothing."""
    full = repo.root / path
    there = full.is_file()
    fresh = f"{path}.{verb}-{salt}"
    if verb == "edit" and there:
        repo.write(path, f"edit {salt} of {path}, and longer than before\n")
    elif verb == "edit-same-size" and there:
        old = full.read_text()
        repo.write(path, old[:-2] + ("#\n" if not old.endswith("#\n") else "!\n"))
    elif verb == "delete" and there:
        repo.delete(path)
    elif verb == "rename" and there and not (repo.root / fresh).exists():
        repo.rename(path, fresh)
    elif verb == "new":
        repo.write(fresh, "new\n")
    elif verb == "ignored":
        repo.ignored_file(f"{path}.{salt}.log")
    elif verb == "same" and there:
        repo.same(path)
    elif verb == "touch" and there:
        os.utime(full)
    elif verb == "stage":
        repo._age([full])
        repo.git("add", "-A", "--", path, ok=False)  # nothing to stage is no failure
    elif verb == "stage-then-undo" and there:
        was = full.read_bytes()
        repo.write(path, f"staged {salt}\n")
        repo.stage(path)
        full.write_bytes(was)
    elif verb in ("add", "add-then-delete"):
        repo.write(fresh, f"added {salt}\n")
        repo.stage(fresh)
        if verb == "add-then-delete":
            repo.delete(fresh)
    elif verb in ("intent", "intent-then-delete"):
        repo.write(fresh, f"meant to be added {salt}\n")
        repo._age([repo.root / fresh])
        repo.git("add", "-N", "--", fresh)
        if verb == "intent-then-delete":
            repo.delete(fresh)
    elif verb in ("move", "move-then-delete") and there and not (repo.root / fresh).exists():
        repo.git("mv", "--", path, fresh, ok=False)
        if verb == "move-then-delete" and (repo.root / fresh).is_file():
            repo.delete(fresh)


def untracked_in(world: r.World, root: Path) -> set[str]:
    """The files on disk that the index does not hold and `*.log` does not match, from the
    directory and the index's own listing."""
    staged = ix.in_index(world, root)
    out = set()
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            path = (Path(folder) / name).relative_to(root).as_posix()
            if path not in staged and not name.endswith(".log"):
                out.add(path)
    return out


@settings(max_examples=30, deadline=None, suppress_health_check=QUIET)
@given(
    start=st.lists(st.sampled_from(FILES), min_size=3, max_size=10, unique=True),
    edits=EDITS,
    since=st.booleans(),
    copy=st.booleans(),
)
def test_on_generated_repositories_the_answer_loses_no_change_and_holds_only_what_the_two_reads_explain(
    start: list[str],
    edits: list[Any],
    since: bool,
    copy: bool,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Random edits, stagings, deletions, renames, additions to the index and moved times, in a
    checkout as built or copied. The answer holds every tracked path whose bytes on disk differ
    from the commit's and every untracked file. Every tracked path it holds differs between the
    commit and the index or between the index and the files. Where the index is the commit's the
    two bounds are one set, so a file whose time alone moved is never listed."""
    with pytest.MonkeyPatch.context() as patch:
        world = r.World(tmp_path_factory.mktemp("repo"))
        world.record(patch)
        repo = world.new("solo")
        repo.setup("more/solo.toml")
        repo.ignore("*.log")
        for path in start:
            repo.write(path, f"first {path}\n")
        repo.commit("base")
        repo.write(start[0], f"second {start[0]}\n")
        repo.write("docs/later.md", "later\n")
        repo.commit("next")
        repo.settle()
        for verb, which, salt in edits:
            take(repo, verb, FILES[which], salt)
        root = ix.copied(repo) if copy else repo.root
        commit = repo.id("base" if since else "next")
        commit_index, index_files, commit_files = ix.differ(world, root, commit)
        loose = untracked_in(world, root)
        lower, upper = commit_files | loose, commit_index | index_files | loose
        assert lower <= upper, "the second working-out contradicts itself"
        before = r.tree_state(root)
        answer = b.ask(b.tree("HEAD~1" if since else None), setup=root / "poisson.toml")
        assert r.changed_between(before, r.tree_state(root)) == []
        got = b.doc(answer)
        seen = unmatched(got, "solo")
        assert {p for p in lower if not covered(p)} <= seen, (
            f"lost: {sorted({p for p in lower if not covered(p)} - seen)}"
        )
        assert seen <= {p for p in upper if not covered(p)}, (
            f"neither read explains: {sorted(seen - upper)}"
        )
        nodes = {c["node"] for c in got["walk"]["changed"]}
        assert (
            {covered(p) for p in lower if covered(p)}
            <= nodes
            <= {covered(p) for p in upper if covered(p)}
        ), (sorted(lower), sorted(nodes), sorted(upper))
        assert got["asked"]["repos"][0]["compared_from"] == commit
        if not commit_index:
            assert lower == upper, "with the index the commit's, both bounds are one set"


# --- the answer, state by state: each in a checkout as built and in a copy of it -------------


def added_then_deleted(repo: r.Repo) -> set[str]:
    repo.write("docs/new.md", "x\n")
    repo.stage("docs/new.md")
    repo.delete("docs/new.md")
    return {"docs/new.md"}


def meant_to_be_added_then_deleted(repo: r.Repo) -> set[str]:
    repo.write("docs/new.md", "x\n")
    repo.git("add", "-N", "--", "docs/new.md")
    repo.delete("docs/new.md")
    return {"docs/new.md"}


def moved_then_deleted(repo: r.Repo) -> set[str]:
    repo.git("mv", "docs/a.md", "docs/a2.md")
    repo.delete("docs/a2.md")
    return {"docs/a.md", "docs/a2.md"}


def committed_later_then_deleted(repo: r.Repo) -> set[str]:
    """Compared from the first commit: a file a later commit added, gone from disk."""
    repo.write("docs/late.md", "x\n")
    repo.commit("two")
    repo.settle()
    repo.delete("docs/late.md")
    return {"docs/late.md"}


#: The one state where the two reads list a path the bytes on disk do not explain: the index
#: holds a path the commit compared from lacks, and the file is gone. Reached four ways.
INDEX_ONLY: dict[str, Callable[[r.Repo], set[str]]] = {
    "added, then deleted": added_then_deleted,
    "meant to be added, then deleted": meant_to_be_added_then_deleted,
    "moved with git, then deleted": moved_then_deleted,
    "committed later, then deleted": committed_later_then_deleted,
}


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("way", sorted(INDEX_ONLY))
def test_a_path_the_index_holds_and_the_commit_lacks_is_listed_when_its_file_is_gone(
    way: str, where: str, world: r.World
) -> None:
    repo = built(world)
    want = INDEX_ONLY[way](repo)
    root = place(repo, where)
    assert paths(world, root, repo.id("base")) == want
    commit_index, _index_files, commit_files = ix.differ(world, root, repo.id("base"))
    assert want <= commit_index and want - commit_files, (
        "the state is the one meant: the index explains a path the files do not"
    )


def staged_and_still_there(repo: r.Repo) -> set[str]:
    repo.write("docs/new.md", "x\n")
    repo.stage("docs/new.md")
    return {"docs/new.md"}


def told_to_skip(repo: r.Repo) -> set[str]:
    """An entry git was told not to look at is left out when it is edited; the rest is read."""
    repo.git("update-index", "--skip-worktree", "docs/a.md")
    repo.write("docs/a.md", "edited\n")
    repo.write("docs/b.md", "edited\n")
    return {"docs/b.md"}


def told_to_assume_unchanged(repo: r.Repo) -> set[str]:
    repo.git("update-index", "--assume-unchanged", "docs/a.md")
    repo.write("docs/a.md", "edited\n")
    repo.write("docs/b.md", "edited\n")
    return {"docs/b.md"}


def unmerged(repo: r.Repo) -> set[str]:
    repo.git("checkout", "-q", "-b", "side")
    repo.write("docs/a.md", "side\n")
    repo.commit("side")
    repo.git("checkout", "-q", "main")
    repo.write("docs/a.md", "main\n")
    repo.commit("main")
    repo.settle()
    repo.git("merge", "-q", "side", ok=False)
    assert repo.git("ls-files", "--unmerged"), "the merge left a conflict"
    return {"docs/a.md"}


INDEX_STATES: dict[str, Callable[[r.Repo], set[str]]] = {
    "a new file staged and still on disk": staged_and_still_there,
    "an entry told to skip the work tree": told_to_skip,
    "an entry assumed unchanged": told_to_assume_unchanged,
    "an unmerged path": unmerged,
}


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("state", sorted(INDEX_STATES))
def test_each_state_of_the_index_is_answered_the_same_in_a_checkout_and_in_a_copy_of_it(
    state: str, where: str, world: r.World
) -> None:
    repo = built(world)
    want = INDEX_STATES[state](repo)
    assert paths(world, place(repo, where)) == want


def nothing_inside(_home: r.Repo) -> set[str]:
    return set()


def a_tracked_edit_inside(home: r.Repo) -> set[str]:
    (home.root / "sub" / "lib.py").write_text("lib = 2\n")
    return {"sub"}


def an_untracked_file_inside(home: r.Repo) -> set[str]:
    (home.root / "sub" / "brand-new.txt").write_text("new\n")
    return {"sub"}


def at_another_commit(home: r.Repo) -> set[str]:
    home.sub_move("sub")
    return {"sub"}


def at_another_commit_staged(home: r.Repo) -> set[str]:
    home.sub_move("sub")
    home.git("add", "sub")
    return {"sub"}


SUBMODULE_STATES: dict[str, Callable[[r.Repo], set[str]]] = {
    "nothing changed": nothing_inside,
    "a tracked edit inside": a_tracked_edit_inside,
    "an untracked file inside": an_untracked_file_inside,
    "at another commit": at_another_commit,
    "at another commit, staged": at_another_commit_staged,
}


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("state", sorted(SUBMODULE_STATES))
def test_each_state_of_a_checked_out_submodule_is_answered_the_same_in_a_checkout_and_in_a_copy_of_it(
    state: str, where: str, world: r.World
) -> None:
    """In a copy every file inside the submodule was written anew as well. A clean one is not
    listed, and an edit inside one is not lost."""
    world.build(
        "lib",
        [["write", "lib.py", "lib = 1\n"], ["write", "more.py", "more = 1\n"], ["commit", "lib"]],
    )
    home = built(world, ["submodule", "sub", "lib"])
    want = SUBMODULE_STATES[state](home)
    root = place(home, where)
    world.clear_calls()
    assert paths(world, root) == want
    hold_the_three_calls(world, root / "sub", head_of(world, root / "sub"), f"{state}, {where}")


@pytest.mark.parametrize("where", WHERE)
def test_a_staged_change_and_an_unstaged_one_are_each_listed_though_only_one_read_sees_it(
    where: str, world: r.World
) -> None:
    """Only the commit against the index sees a staged edit whose file is as staged, a staged
    deletion and a staged new file. Only the index against the files sees an unstaged edit and
    an unstaged deletion. Both see a staged edit whose file was put back."""
    repo = built(
        world,
        ["write", "docs/f.md", "one f\n"],
        ["write", "docs/g.md", "one g\n"],
        ["write", "docs/h.md", "one h\n"],
    )
    repo.write("docs/a.md", "staged a\n")
    repo.stage("docs/a.md")
    repo.git("rm", "-q", "docs/b.md")
    repo.write("docs/new.md", "new\n")
    repo.stage("docs/new.md")
    repo.write("docs/c.md", "unstaged c\n")
    repo.delete("docs/f.md")
    repo.write("docs/g.md", "staged g\n")
    repo.stage("docs/g.md")
    repo.write("docs/g.md", "one g\n")
    repo.same("docs/h.md")
    root = place(repo, where)
    commit_index, index_files, _commit_files = ix.differ(world, root, repo.id("base"))
    assert commit_index == {"docs/a.md", "docs/b.md", "docs/new.md", "docs/g.md"}
    assert index_files == {"docs/c.md", "docs/f.md", "docs/g.md"}
    assert paths(world, root) == commit_index | index_files


# --- a checkout with filters, a link, a program and a file kept with other line ends -----------


def first(world: r.World) -> r.Repo:
    """A checkout of the solo setup with a file under a clean filter that leaves its bytes as
    they are (`f.dat`), one under a filter that stores it in capitals (`g.dat`: its bytes on
    disk are never the stored ones), a file stored with other line ends, a program, a link, and
    every program a repo's config can name planted in it."""
    repo = world.new("solo")
    repo.write(
        ".gitattributes",
        "docs/f.dat filter=mark\ndocs/g.dat filter=upper\ndocs/crlf.txt text eol=crlf\n",
    )
    repo.setup("more/solo.toml")
    repo.write("docs/a.txt", "alpha\n" * 200)
    repo.write("docs/b.txt", "beta\n" * 200)
    repo.write("docs/dir/c.py", "print('c')\n")
    repo.write("docs/x.sh", "#!/bin/sh\necho x\n")
    os.chmod(repo.root / "docs/x.sh", 0o755)
    os.symlink("a.txt", repo.root / "docs/ln")
    repo.write("docs/f.dat", "filtered\n" * 50)
    repo.write("docs/crlf.txt", "one\r\ntwo\r\n")
    repo.write("docs/g.dat", "kept in capitals\n" * 20)
    for i in range(10):
        repo.write(f"docs/dir/m{i:02}.txt", f"file {i}\n")
    capitals = world.bin / "upper-clean"
    capitals.write_text(f'#!/bin/sh\necho upper >> "{world.marks_dir}/upper-clean"\ntr a-z A-Z\n')
    capitals.chmod(0o755)
    repo.config("filter.mark.clean", world.marker("mark-clean", True))
    repo.config("filter.mark.smudge", "cat")
    repo.config("filter.upper.clean", str(capitals))
    repo.config("filter.upper.smudge", "tr A-Z a-z")
    repo.commit("base")
    assert world.marks() == ["mark-clean", "upper-clean"], (
        "both filters ran as git stored the files"
    )
    stored = world.git(repo.root, "cat-file", "blob", "HEAD:docs/g.dat")
    assert stored.startswith("KEPT IN CAPITALS") and (
        repo.root / "docs/g.dat"
    ).read_text().startswith("kept in capitals")
    repo.plant()
    repo.settle()
    world.clear_marks()
    return repo


def nothing_edited(_repo: r.Repo) -> set[str]:
    return set()


def one_edited_one_deleted(repo: r.Repo) -> set[str]:
    repo.write("docs/b.txt", "beta\n" * 200 + "edit\n")
    repo.delete("docs/dir/c.py")
    return {"docs/b.txt", "docs/dir/c.py"}


def two_saved_again_unchanged(repo: r.Repo) -> set[str]:
    repo.same("docs/a.txt")
    os.utime(repo.root / "docs/dir/m07.txt")
    return set()


def every_time_moved(repo: r.Repo) -> set[str]:
    for path in repo._work_files():
        if not path.is_symlink():
            os.utime(path)
    return set()


def every_kind_of_change(repo: r.Repo) -> set[str]:
    root = repo.root
    repo.write("docs/a.txt", "alpha staged\n")
    repo.stage("docs/a.txt")
    repo.write("docs/b.txt", "beta staged\n")
    repo.stage("docs/b.txt")
    repo.write("docs/b.txt", "beta\n" * 200)  # staged, then put back on disk
    repo.git("rm", "-q", "docs/dir/m01.txt")
    repo.delete("docs/dir/m02.txt")
    os.chmod(root / "docs/dir/m03.txt", 0o755)
    repo.delete("docs/dir/m04.txt")
    os.symlink("m05.txt", root / "docs/dir/m04.txt")  # a file became a link
    (root / "docs/ln").unlink()
    os.symlink("b.txt", root / "docs/ln")  # a link points elsewhere
    repo.git("mv", "docs/dir/m06.txt", "docs/dir/moved.txt")
    repo.write("docs/ita.txt", "intent\n")
    repo.git("add", "-N", "--", "docs/ita.txt")
    repo.write("docs/added.txt", "added\n")
    repo.stage("docs/added.txt")
    repo.write("docs/crlf.txt", "one\r\ntwo\r\nthree\r\n")
    return {
        "docs/a.txt",
        "docs/b.txt",
        "docs/dir/m01.txt",
        "docs/dir/m02.txt",
        "docs/dir/m03.txt",
        "docs/dir/m04.txt",
        "docs/ln",
        "docs/dir/m06.txt",
        "docs/dir/moved.txt",
        "docs/ita.txt",
        "docs/added.txt",
        "docs/crlf.txt",
    }


#: Each state with whether it moves the time of the file under the rewriting filter itself.
FIRST_STATES: dict[str, tuple[Callable[[r.Repo], set[str]], bool]] = {
    "nothing edited": (nothing_edited, False),
    "one file edited, one deleted": (one_edited_one_deleted, False),
    "two files saved again with the same bytes": (two_saved_again_unchanged, False),
    "every kind of change": (every_kind_of_change, False),
    "every file's time moved": (every_time_moved, True),
}
REWRITTEN = {"docs/g.dat"}


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("state", sorted(FIRST_STATES))
def test_a_file_whose_time_moved_and_whose_bytes_did_not_is_not_listed_unless_a_filter_rewrites_it(
    state: str, where: str, world: r.World
) -> None:
    """Every path listed is a change, in a checkout as built, in a copy, after a save with the
    same bytes and after every file was touched. The one file under a filter that rewrites it
    may be listed where its time moved, and is not where it did not."""
    repo = first(world)
    change, touched = FIRST_STATES[state]
    want = change(repo)
    root = place(repo, where)
    seen = paths(world, root)
    if where == "copied" or touched:
        assert seen - REWRITTEN == want, sorted(seen ^ want)
    else:
        assert seen == want, sorted(seen ^ want)


def test_a_copy_with_one_file_edited_lists_that_file(world: r.World) -> None:
    repo = first(world)
    copy = ix.copied(repo)
    (copy / "docs/b.txt").write_text("beta\n" * 200 + "edit\n")
    assert paths(world, copy) - REWRITTEN == {"docs/b.txt"}
    assert paths(world, repo.root) == set(), "the original was not edited"


@pytest.mark.parametrize("recipe", ["clean", "solo"])
def test_a_copied_checkout_with_nothing_edited_since_answers_as_its_original_does(
    recipe: str, world: r.World
) -> None:
    """The planted checkouts, with their submodules: one with nothing changed at all, and one
    holding every kind of working-tree change. The copy's answer is the original's, byte for
    byte."""
    solo = world.recipe(recipe)["solo"]
    copy = ix.copied(solo)
    world.clear_marks()
    for since in (None, "HEAD"):
        original = D().to_json(b.ask(b.tree(since), setup=solo.root / "poisson.toml"))
        assert D().to_json(b.ask(b.tree(since), setup=copy / "poisson.toml")) == original
    got = b.doc(b.ask(b.tree(), setup=copy / "poisson.toml"))
    if recipe == "clean":
        assert got["walk"]["changed"] == [] and got["walk"]["input"]["unmatched_paths"] == []
    else:
        assert "docs/same.md" not in unmatched(got, "solo"), "saved again with the same bytes"
        assert "vendor/clean" not in unmatched(got, "solo")
    assert world.marks() == []


def test_an_edit_inside_a_copied_submodule_is_not_lost_and_a_touch_inside_it_is_no_change(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    copy = ix.copied(solo)
    world.clear_marks()
    setup = copy / "poisson.toml"
    for folder in (copy / "vendor/watched", copy / "vendor/watched/deep"):
        for path in folder.iterdir():
            if path.is_file():
                os.utime(path)
    assert b.doc(b.ask(b.tree(), setup=setup))["walk"]["changed"] == []
    (copy / "vendor/watched/lib.py").write_text("lib = 2\n")
    got = b.doc(b.ask(b.tree(), setup=setup))
    assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"]
    (copy / "vendor/watched/lib.py").write_text("lib = 1\n")
    assert b.doc(b.ask(b.tree(), setup=setup))["walk"]["changed"] == []
    (copy / "vendor/watched/deep/leaf.py").write_text("leaf = 2\n")
    got = b.doc(b.ask(b.tree(), setup=setup))
    assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"]
    assert world.marks() == []


def test_where_the_index_is_the_commit_s_the_answer_is_the_changed_files_though_every_time_moved(
    world: r.World,
) -> None:
    """Three checkouts with uncommitted edits and nothing staged, each copied: the paths are
    exactly those whose bytes on disk differ from the commit's."""
    built_ = world.recipe("trio")
    app, pricing, booking = built_["app"], built_["pricing-service"], built_["booking-service"]
    lower = {repo.name: repo.lower() for repo in (app, pricing, booking)}
    assert lower["app"] == {"docs/a.md", "docs/new.md"} and lower["booking-service"] == set()
    copies = {repo.name: ix.copied(repo) for repo in (app, pricing, booking)}
    got = b.doc(
        b.ask(
            b.tree(),
            setup=copies["app"] / "poisson.toml",
            home="app",
            repos={name: copies[name] for name in ("pricing-service", "booking-service")},
        )
    )
    assert (
        unmatched(got, "app") == lower["app"]
        and unmatched(got, "pricing-service") == {"README.md"}
        and unmatched(got, "booking-service") == set()
    )
    assert {c["node"] for c in got["walk"]["changed"]} == {"service:pricing"}


@pytest.mark.parametrize("where", WHERE)
def test_in_a_sparse_checkout_the_entries_left_out_are_not_listed_and_an_edit_and_a_deletion_are(
    where: str, world: r.World
) -> None:
    """A sparse checkout leaves `docs/d/` off the disk and tells git not to look at its
    entries. They are not read as deleted, in a copy either."""
    repo = built(world)
    repo.config("core.sparseCheckout", "true")
    info = repo.root / ".git" / "info"
    info.mkdir(exist_ok=True)
    (info / "sparse-checkout").write_text("/*\n!/docs/d/\n")
    repo.git("read-tree", "-mu", "HEAD")
    repo.settle()
    assert not (repo.root / "docs/d").exists()
    assert "S docs/d/e.md" in repo.git("ls-files", "-t").splitlines()
    root = place(repo, where)
    assert paths(world, root) == set()
    (root / "docs/b.md").write_text("edited\n")
    assert paths(world, root) == {"docs/b.md"}
    (root / "docs/c.md").unlink()
    assert paths(world, root) == {"docs/b.md", "docs/c.md"}


def test_a_tracked_file_whose_time_moved_and_which_cannot_be_read_is_listed_and_git_still_answers(
    world: r.World,
) -> None:
    """Git has to read a file whose time moved to compare its bytes. Where it cannot, it lists
    the file and exits 0. A file whose time did not move is not read, so it is not listed.
    Making a file unreadable moves its change time, which is left out of the comparison here."""
    if os.geteuid() == 0:
        pytest.skip("the superuser reads any file")
    repo = built(world)
    repo.config("core.trustctime", "false")
    repo.same("docs/a.md")
    assert paths(world, repo.root) == set()
    locked = [repo.root / "docs/a.md", repo.root / "docs/b.md"]
    for path in locked:
        os.chmod(path, 0)
    try:
        done = second_read(world, repo.root)
        seen = paths(world, repo.root)
    finally:
        for path in locked:
            os.chmod(path, 0o644)
    assert done.returncode == 0 and set(done.stdout.split(b"\x00")) - {b""} == {b"docs/a.md"}
    assert seen == {"docs/a.md"}
    assert paths(world, repo.root) == set(), "readable again, it is compared and is unchanged"


# --- nothing is written, and no program of the repo's is run -----------------------------------


def test_after_any_ask_every_byte_under_a_copied_checkout_and_its_git_folder_is_as_it_was(
    world: r.World,
) -> None:
    solo = world.recipe("solo")["solo"]
    copy = ix.copied(solo)
    world.clear_marks()
    original, before = r.tree_state(solo.root), r.tree_state(copy)
    assert (
        ".git/index" in before
        and ".git/config" in before
        and ".git/modules/vendor/dirty/index" in before
        and "vendor/dirty/lib.py" in before
    )
    for since in (None, "HEAD"):
        b.ask(b.tree(since), setup=copy / "poisson.toml")
        assert r.changed_between(before, r.tree_state(copy)) == []
        assert r.changed_between(original, r.tree_state(solo.root)) == []
        assert os.listdir(world.temporary) == []  # type: ignore[attr-defined]
    assert world.marks() == []


def filtered(world: r.World) -> r.Repo:
    """A checkout that was just written, with a clean filter on its `*.md` files, a
    long-running filter process on its `*.txt` files, both `required`, and every other program
    a repo's config can name planted in it."""
    repo = world.build(
        "solo",
        [
            ["write", ".gitattributes", "*.md filter=spy\n*.txt filter=proc\n"],
            *BASE,
            ["write", "docs/n.txt", "notes\n"],
            ["commit", "base"],
        ],
        racy=True,
    )
    repo.plant()
    repo.config("filter.proc.process", world.process_filter("proc-process"))
    repo.config("filter.proc.required", "true")
    repo.unsettle()
    world.clear_marks()
    return repo


def test_no_planted_program_leaves_a_mark_in_a_checkout_just_written_or_in_a_copy_of_it(
    world: r.World,
) -> None:
    repo = filtered(world)
    assert world.drivers(repo.root) == ["proc", "spy"]
    for root in (repo.root, ix.copied(repo)):
        for since in (None, "HEAD"):
            world.clear_calls()
            assert paths(world, root, since) == set(), f"{root.name}: nothing was edited"
            given = hold_the_three_calls(world, root, repo.id("base"), root.name)
            assert given == r.switched_off(["proc", "spy"])
    assert world.marks() == []


def test_the_second_read_with_no_filter_setting_does_run_the_clean_filter_in_a_copied_checkout(
    world: r.World,
) -> None:
    """The controls: the state bites. In a copy git reads every tracked file, through the
    repo's filters unless each is switched off, and a filter process is started unless its own
    setting is emptied."""
    copy = ix.copied(filtered(world))
    world.clear_marks()
    assert second_read(world, copy, *r.switched_off(["proc", "spy"])).returncode == 0
    assert world.marks() == [], "with the three settings for each driver nothing runs"
    second_read(world, copy)
    assert "solo-clean" in world.marks() and "proc-process" in world.marks(), world.marks()
    world.clear_marks()
    second_read(
        world,
        copy,
        "-c",
        "filter.proc.clean=",
        "-c",
        "filter.proc.required=false",
        *r.switched_off(["spy"]),
    )
    assert world.marks() == ["proc-process"], (
        "with `process` left out of a driver's settings its filter process is still started"
    )
    world.clear_marks()
    stopped = second_read(world, copy, *r.switched_off(["spy"])[:4], *r.switched_off(["proc"]))
    assert stopped.returncode != 0, "with `required` left true git gives no answer"
    assert world.marks() == []


# --- the old-git job runs these tests ------------------------------------------------------------


def test_every_file_that_tests_the_read_of_tracked_changes_is_in_the_list_the_old_git_job_runs() -> (
    None
):
    listed = (ROOT / "tests" / "old_git_files.txt").read_text(encoding="utf-8").splitlines()
    this = Path(__file__).resolve().relative_to(ROOT).as_posix()
    assert this == "tests/test_downstream_git_read.py"
    for path in (this, "tests/test_dwn1_git_calls.py", "tests/test_dwn1_tree.py"):
        assert path in listed, f"{path} is not in tests/old_git_files.txt"
