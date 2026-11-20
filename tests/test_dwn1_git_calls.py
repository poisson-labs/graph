"""What git is given, and what an ask leaves behind. DWN1.2 (no connection, no other program),
DWN1.22, DWN1.23, DWN1.40 and DWN1.41.

A stand-in `git`, first on the path, writes down every call (its arguments, working folder,
`GIT_*` environment and standard input) and runs the real git. Every program the repo's own
config can name is planted in the repositories, each leaving a mark when run. Every checkout is
hashed, file by file with its times, before and after.

**Held back, and so not in this file** (see the session's log, "the git check"): §4.5's row G5,
the read of tracked changes. On git 2.48.1 and 2.50.1, `git diff-index` under §4.5's rule runs
the repo's clean filter on every tracked file whose recorded time is not earlier than the second
its index was written. So a `diff-index` call is held here to the rule (no shell, the
environment, the two guards, full ids) and to DWN1.56, not to its row; and every repository is
built with no such entry. The tests of the other state are not frozen until Taylor rules.

Written by Session A; Session B changes none.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D
from tests.test_cs1_imports import NETWORK_MODULES

FULL = re.compile(r.FULL + r"\Z")
NETWORK = tuple(name for name in NETWORK_MODULES if name not in ("select", "selectors"))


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


def git_asks(world: r.World) -> list[tuple[str, Any, dict[str, Any], list[Path]]]:
    """Every ask that runs git, on the planted repository, on three repos at once, and on the
    histories: (a label, the ask, the other arguments, the roots git may run in)."""
    solo = world.recipe("solo")["solo"]
    trio = world.recipe("trio")
    hist = {name: world.build(f"h-{name}", [], at=world.base / "repos" / f"h-{name}") for name in ()}
    del hist
    app, pricing, booking = trio["app"], trio["pricing-service"], trio["booking-service"]
    mapped = {"pricing-service": pricing.root, "booking-service": booking.root, "extra": trio["unborn"].root}
    roots3 = [app.root, pricing.root, booking.root, trio["unborn"].root]
    world.git(app.root, "branch", "side", "HEAD~1")
    world.git(app.root, "update-ref", "refs/remotes/origin/main", app.id("base"))
    world.git(app.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    world.git(pricing.root, "branch", "older", "HEAD~1")
    for repo in (solo, app, pricing, booking):
        world.ssh_remote(repo)
    world.clear_marks()
    world.clear_calls()
    return [
        ("the planted working tree", b.tree(), {"setup": solo.root / "poisson.toml"}, [solo.root]),
        ("the planted working tree, since", b.tree("HEAD"), {"setup": solo.root / "poisson.toml"}, [solo.root]),
        ("three repos and one with no commit", b.tree(), {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped}, roots3),
        ("three repos, since", b.tree("side"), {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped}, roots3),
        ("a pull request at home", b.pull(base="side", head="main"), {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped}, roots3),
        ("a pull request at home, default base", b.pull(), {"setup": app.root / "poisson.toml", "home": "app"}, roots3),
        ("a pull request elsewhere", b.pull(repo="pricing-service", base="older", head="main"), {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped}, roots3),
    ]


# --- DWN1.23 ---------------------------------------------------------------------------------------

def test_dwn1_23_every_call_to_git_is_one_of_the_table_s_commands_under_the_rule(world: r.World) -> None:
    seen = set()
    for label, what, kw, roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        calls = world.calls()
        assert calls, label
        for call in calls:
            name = r.which_command(call)
            assert name is not None, f"{label}: a call the table does not hold: {call['args']}"
            assert r.rule_broken(call, roots) == [], f"{label}: {call['args'][4:6]}: {r.rule_broken(call, roots)}"
            seen.add(name)
        assert [r.which_command(c) for c in calls].count("G1") == 1, f"{label}: G1 is run once per call"
    assert seen == {"G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12"}, sorted(seen)


def test_dwn1_23_git_is_started_as_an_argument_list_with_no_shell_and_nothing_else_is_started(world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    asks = git_asks(world)
    started = r.spawns(monkeypatch)
    for label, what, kw, _roots in asks:
        del started[:]
        b.ask(what, **kw)
        assert started, label
        for one in started:
            assert isinstance(one["args"], list) and one["shell"] is False, f"{label}: {one['args']!r}"
            assert os.path.basename(one["args"][0]) == "git" and one["args"][1:5] == r.OPENING, f"{label}: {one['args'][:6]}"
            assert one["cwd"] is not None and os.path.isabs(os.fspath(one["cwd"])), "git is run with a repo's root as its working folder"
            assert one["stdin"] in (subprocess.DEVNULL, subprocess.PIPE), "nothing is left on git's standard input"


def test_dwn1_23_git_diff_and_git_status_are_never_run(world: r.World) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            verbs = [a for a in call["args"] if not a.startswith("-") and "=" not in a][:1]
            assert verbs and verbs[0] not in ("diff", "status", "diff-files", "show", "log", "fetch", "pull", "remote", "submodule", "stash", "add", "checkout",
                                              "update-index", "read-tree", "gc", "maintenance", "commit"), f"{label}: git {verbs[0]}"


def test_dwn1_23_once_a_name_is_resolved_every_later_command_is_given_full_ids_only(world: r.World) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            rest = call["args"][4:]
            if rest[:1] == ["rev-parse"] and "--verify" in rest:
                assert rest[-1].endswith("^{commit}") and "--end-of-options" not in rest
                continue
            if rest[:1] in (["diff-index"], ["diff-tree"], ["merge-base"], ["ls-tree"], ["cat-file"]):
                revs = [a for a in rest[1:(rest.index("--") if "--" in rest else len(rest))] if not a.startswith("-") and a != "blob"]
                assert revs and all(FULL.match(a) for a in revs), f"{label}: {rest}"
            for arg in rest:
                assert arg not in ("HEAD", "main", "side", "older", "refs/remotes/origin/HEAD"), f"{label}: a name, not an id, in {rest}"


def test_dwn1_23_every_path_git_prints_is_asked_for_with_z(world: r.World) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            rest = call["args"][4:]
            if rest[:1] in (["diff-index"], ["diff-tree"], ["ls-files"], ["ls-tree"]) or rest[:2] == ["config", "--name-only"]:
                assert "-z" in rest, f"{label}: {rest}"
            if rest[:1] in (["diff-index"], ["diff-tree"]):
                assert "--no-renames" in rest and "--name-only" in rest and not [a for a in rest if a.startswith(("-M", "-C", "--find-renames", "--find-copies"))]


BAD_NAMES = ["", "-x", "--upload-pack=touch /tmp/x", "-", "a\x00b", "a\nb", "main\n", "\nmain", "a\r\nb"]


@pytest.mark.parametrize("name", BAD_NAMES)
@pytest.mark.parametrize("where", ["since", "base", "head"])
def test_dwn1_23_a_commit_s_name_that_is_empty_begins_with_a_dash_or_holds_a_nul_or_a_line_break_is_refused_before_git_is_called(where: str, name: str, world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"]])
    world.clear_calls()
    started = r.spawns(monkeypatch)
    what = b.tree(name) if where == "since" else b.pull(**{"base": "HEAD", "head": "HEAD", where: name})
    with pytest.raises(ValueError):
        b.ask(what, setup=app.root / "poisson.toml", home="app")
    assert world.calls() == [] and started == []


def test_dwn1_23_no_planted_filter_driver_hook_or_monitor_is_run_by_any_ask(world: r.World) -> None:
    solo = world.recipe("solo")["solo"]
    mono = world.recipe("mono")
    planted = set(os.listdir(world.bin))
    assert {"solo-clean", "solo-smudge", "solo-textconv", "solo-fsmonitor", "solo-ssh", "solo-vendor-dirty-clean", "solo-vendor-deep-dirty-deep-fsmonitor"} <= planted
    hooks = sorted(os.listdir(solo.root / ".git" / "hooks"))
    assert "post-index-change" in hooks and "fsmonitor-watchman" in hooks and len([h for h in hooks if not h.endswith(".sample")]) >= len(r.HOOKS)
    world.git(solo.root, "branch", "side", "HEAD")
    world.git(solo.root, "update-ref", "refs/remotes/origin/main", solo.id("base"))
    world.git(solo.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    world.clear_marks()
    setup = solo.root / "poisson.toml"
    asks = [b.tree(), b.tree("HEAD"), b.pull(), b.pull(base="side", head="HEAD"), b.node("svc"), b.files(solo.root / "docs/a.md", solo.root / "vendor/dirty/lib.py")]
    for what in asks:
        b.ask(what, setup=setup)
        assert world.marks() == [], f"a planted program ran for {type(what).__name__}: {world.marks()}"
    b.ask(b.tree(), setup=mono["app"].root / "poisson.toml", home="app", repos={"mono-top": mono["mono"].root})
    assert world.marks() == []


def test_the_planted_programs_do_leave_a_mark_when_git_is_asked_in_the_ways_the_spec_forbids(world: r.World) -> None:
    """The marks are worth something: `git status` and `git diff` in the planted repository run
    its clean filter, and without the two guards git starts its filesystem monitor."""
    solo = world.recipe("solo")["solo"]
    env = {**os.environ, **r.SET, "GIT_CEILING_DIRECTORIES": str(solo.root.parent)}
    subprocess.run([world.real, *r.OPENING, "status", "--porcelain"], cwd=solo.root, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    assert "solo-clean" in world.marks()
    world.clear_marks()
    subprocess.run([world.real, "ls-files", "--others", "--exclude-standard", "-z"], cwd=solo.root, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    assert "solo-fsmonitor" in world.marks()


# --- DWN1.22 ---------------------------------------------------------------------------------------

def test_dwn1_22_after_any_ask_every_byte_of_every_checkout_is_as_it_was_and_nothing_was_made_anywhere(world: r.World) -> None:
    for label, what, kw, roots in git_asks(world):
        before = {root: r.tree_state(root) for root in roots}
        b.ask(what, **kw)
        for root in roots:
            moved = r.changed_between(before[root], r.tree_state(root))
            assert moved == [], f"{label}: {moved[:6]}"
        assert os.listdir(world.temporary) == [], f"{label}: something was made in the temporary folder"  # type: ignore[attr-defined]
    assert world.marks() == []


def test_dwn1_22_the_git_folder_and_its_index_are_among_what_is_hashed_and_the_planted_repository_has_what_the_spec_lists(world: r.World) -> None:
    solo = world.recipe("solo")["solo"]
    state = r.tree_state(solo.root)
    assert ".git/index" in state and ".git/HEAD" in state and ".git/modules/vendor/dirty/index" in state and ".git/config" in state
    assert "core.untrackedcache=true" in world.git(solo.root, "config", "--list").lower()
    assert "docs/same.md" in solo.touched and len(solo.subs) == 6 and solo.subs["vendor/deep-dirty"].subs


def test_dwn1_22_a_node_ask_and_a_files_ask_leave_every_byte_as_it_was_and_start_no_program(world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    solo = world.recipe("solo")["solo"]
    before = r.tree_state(solo.root)
    world.clear_calls()
    started = r.spawns(monkeypatch)
    b.ask(b.node("svc"), setup=solo.root / "poisson.toml")
    b.ask(b.files(solo.root / "docs/a.md", solo.root / "docs", solo.root / "vendor/dirty/lib.py", pairs=[("solo", "agent/x.py")]), setup=solo.root / "poisson.toml")
    assert started == [] and world.calls() == [] and world.marks() == []
    assert r.changed_between(before, r.tree_state(solo.root)) == [] and os.listdir(world.temporary) == []  # type: ignore[attr-defined]


def test_dwn1_22_a_failed_ask_leaves_every_byte_as_it_was_too(world: r.World) -> None:
    built = world.recipe("history")
    app = built["app"]
    before = r.tree_state(app.root)
    for what, error in ((b.pull(base="main", head="island"), D().RepoError), (b.pull(base="main", head="nosetup"), D().SetupError), (b.pull(head="no-such"), D().RepoError),
                        (b.tree("no-such"), D().RepoError)):
        with pytest.raises(error):
            b.ask(what, setup=app.root / "poisson.toml", home="app")
    assert r.changed_between(before, r.tree_state(app.root)) == [] and os.listdir(world.temporary) == []  # type: ignore[attr-defined]


# --- DWN1.40 ---------------------------------------------------------------------------------------

def test_dwn1_40_every_git_process_runs_with_exactly_the_rule_s_environment(world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    asks = git_asks(world)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", "/somewhere/the/caller/set")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "1")
    monkeypatch.setenv("GIT_NO_LAZY_FETCH", "0")
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "0")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "kept as the caller set it")
    for label, what, kw, _roots in asks:
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            env = call["env"]
            assert {k: env.get(k) for k in r.SET} == r.SET, f"{label}: {call['args'][4:5]}"
            assert not [k for k in r.ELSEWHERE if k in env]
            parent = os.path.dirname(os.path.realpath(call["cwd"]))
            assert env["GIT_CEILING_DIRECTORIES"] == parent + os.pathsep + "/somewhere/the/caller/set"
            assert env.get("GIT_AUTHOR_NAME") == "kept as the caller set it", "the rest of the caller's environment is kept"
            assert env.get("GIT_CONFIG_GLOBAL") == os.devnull


def test_dwn1_40_with_git_dir_and_the_rest_pointing_at_another_repository_every_answer_is_the_same(world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    asks = git_asks(world)
    plain = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    other = world.build("another", [["write", "only/in/another.md", "x\n"], ["commit", "base"], ["write", "only/in/another.md", "y\n"], ["write", "untracked-in-another.md", "u\n"]])
    monkeypatch.setenv("GIT_DIR", str(other.root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other.root))
    monkeypatch.setenv("GIT_INDEX_FILE", str(other.root / ".git" / "index"))
    monkeypatch.setenv("GIT_COMMON_DIR", str(other.root / ".git"))
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(other.root / ".git" / "objects"))
    monkeypatch.setenv("GIT_ALTERNATE_OBJECT_DIRECTORIES", str(other.root / ".git" / "objects"))
    monkeypatch.setenv("GIT_NAMESPACE", "elsewhere")
    monkeypatch.setenv("GIT_PREFIX", "only/in/")
    world.clear_calls()
    inherited = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    assert inherited == plain
    assert not [c for c in world.calls() if [k for k in r.ELSEWHERE if k in c["env"]]]
    assert "another.md" not in "".join(inherited)


# --- DWN1.41, and DWN1.2's "no git process can open a connection" -----------------------------------

def _home(world: r.World) -> tuple[r.Repo, r.Repo]:
    origin = world.build("origin", [["setup", "more/solo.toml"], ["write", "agent/main.py", "1\n"], ["write", "docs/a.md", "a\n"], ["commit", "one"],
                                    ["setup", "more/solo.toml"], ["write", "poisson.toml", b.text("more/solo.toml") + "\n# changed\n"], ["write", "docs/a.md", "a2\n"], ["commit", "two"],
                                    ["write", "docs/b.md", "b\n"], ["commit", "three"]])
    full = world.clone("full", origin)
    return origin, full


@pytest.mark.parametrize("version", ["git version 2.43.0", "git version 2.24.0", "git version 2.39.5 (Apple Git-154)", "git version 2.43.7.windows.1"])
def test_dwn1_41_on_a_git_older_than_2_44_a_partial_clone_is_refused_before_any_command_but_g1_g2_and_g3_has_run_there(version: str, world: r.World) -> None:
    origin, full = _home(world)
    world.pretend_version(version)
    setup = full.root / "poisson.toml"
    plain = D().to_json(b.ask(b.tree(), setup=setup))
    assert D().to_json(b.ask(b.pull(base="HEAD~1", head="HEAD"), setup=setup))
    world.mark_partial(full)
    for what in (b.tree(), b.tree("HEAD~1"), b.pull(base="HEAD~1", head="HEAD"), b.pull(base="HEAD")):
        world.clear_calls()
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=setup)
        assert caught.value.reason == "partial_clone"
        assert {r.which_command(c) for c in world.calls()} <= {"G1", "G2", "G3"}, [c["args"][4:] for c in world.calls()]
    node = D().to_json(b.ask(b.node("svc"), setup=setup))
    files = D().to_json(b.ask(b.files(full.root / "docs/a.md"), setup=setup))
    assert node and files and world.marks() == []
    world.pretend_version(None)
    assert D().to_json(b.ask(b.tree(), setup=setup)) == plain, "on this machine's git a partial clone with nothing missing is read"


def test_dwn1_41_on_an_older_git_a_partial_clone_among_the_other_known_repos_is_refused_too(world: r.World) -> None:
    built = world.recipe("trio")
    app, pricing = built["app"], built["pricing-service"]
    world.mark_partial(pricing)
    world.pretend_version("git version 2.43.0")
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(), setup=app.root / "poisson.toml", home="app", repos={"pricing-service": pricing.root})
    assert caught.value.reason == "partial_clone"
    assert b.ask(b.tree(), setup=app.root / "poisson.toml", home="app").walk is not None, "a partial clone that is not read refuses nothing"
    assert b.ask(b.pull(base="HEAD~1"), setup=app.root / "poisson.toml", home="app", repos={"pricing-service": pricing.root}).walk is not None


@pytest.mark.parametrize("version,ok", [("git version 2.44.0", True), ("git version 2.100.1", True), ("git version 3.0.0", True), ("git version 2.23.9", False),
                                        ("git version 1.9.5", False), ("not git at all", False)])
def test_dwn1_41_the_version_is_read_from_what_git_reports(version: str, ok: bool, world: r.World) -> None:
    _origin, full = _home(world)
    world.pretend_version(version)
    world.mark_partial(full)
    if ok:
        assert b.ask(b.tree(), setup=full.root / "poisson.toml").walk is not None
    else:
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(), setup=full.root / "poisson.toml")
        assert caught.value.reason == "no_git"


def test_dwn1_41_a_partial_clone_that_lacks_a_blob_the_answer_needs_is_refused_and_nothing_is_fetched(world: r.World) -> None:
    origin, _full = _home(world)
    blobless = world.partial("blobless", origin, "blob:none")
    setup = blobless.root / "poisson.toml"
    world.clear_marks()
    before = r.tree_state(blobless.root)
    tree = b.ask(b.tree(), setup=setup)
    assert tree.walk.changed == () and b.doc(tree)["asked"]["repos"][0]["compared_from"] == origin.id("three")
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(base=origin.id("one"), head=origin.id("three")), setup=setup)
    assert caught.value.reason == "partial_clone", "the setup file at the merge base is a blob this clone never fetched"
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(origin.id("one")), setup=setup)
    assert caught.value.reason == "partial_clone"
    assert world.marks() == [], "git started the promisor remote's ssh command: a fetch"
    assert r.changed_between(before, r.tree_state(blobless.root)) == []


def test_dwn1_41_a_partial_clone_that_lacks_a_tree_the_answer_needs_is_refused_and_nothing_is_fetched(world: r.World) -> None:
    origin, _full = _home(world)
    treeless = world.partial("treeless", origin, "tree:0")
    world.clear_marks()
    before = r.tree_state(treeless.root)
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(base=origin.id("one"), head=origin.id("three")), setup=treeless.root / "poisson.toml")
    assert caught.value.reason == "partial_clone"
    assert world.marks() == [] and r.changed_between(before, r.tree_state(treeless.root)) == []
    for what in (b.node("svc"), b.files(treeless.root / "docs/a.md")):
        assert b.ask(what, setup=treeless.root / "poisson.toml").walk is not None


def test_the_promisor_remote_s_ssh_command_does_leave_a_mark_when_git_is_let_fetch(world: r.World) -> None:
    """The control for the two tests above: without `GIT_NO_LAZY_FETCH` git does try the remote."""
    origin, _full = _home(world)
    blobless = world.partial("blobless", origin, "blob:none")
    world.clear_marks()
    blob = world.git(blobless.root, "rev-parse", f"{origin.id('one')}:poisson.toml")
    env = {k: v for k, v in world.env().items()}
    subprocess.run([world.real, "cat-file", "blob", blob], cwd=blobless.root, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    assert "blobless-ssh" in world.marks()


def test_dwn1_02_git_missing_or_older_than_2_24_fails_the_two_asks_that_need_it_and_no_other(world: r.World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    solo = world.recipe("clean")["solo"]
    setup = solo.root / "poisson.toml"
    node, files = D().to_json(b.ask(b.node("svc"), setup=setup)), D().to_json(b.ask(b.files(solo.root / "docs/a.md"), setup=setup))
    world.pretend_version("git version 2.23.4")
    for what in (b.tree(), b.pull(base="HEAD")):
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=setup)
        assert caught.value.reason == "no_git"
    world.pretend_version(None)
    nothing = tmp_path / "a-path-with-no-git"
    nothing.mkdir()
    monkeypatch.setenv("PATH", str(nothing))
    for what in (b.tree(), b.pull(base="HEAD")):
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=setup)
        assert caught.value.reason == "no_git"
    assert D().to_json(b.ask(b.node("svc"), setup=setup)) == node and D().to_json(b.ask(b.files(solo.root / "docs/a.md"), setup=setup)) == files


# --- DWN1.2: no network connection ------------------------------------------------------------------

def test_dwn1_02_no_ask_fetches_or_starts_a_remote_s_transport(world: r.World) -> None:
    """Every repository here has a remote that only its ssh command could reach, and that command
    leaves a mark. A fetch, a pull, an `ls-remote` or a lazy fetch would start it."""
    for label, what, kw, roots in git_asks(world):
        world.clear_calls()
        before = {root: r.tree_state(root) for root in roots}
        b.ask(what, **kw)
        assert world.marks() == [], f"{label}: {world.marks()}"
        for call in world.calls():
            assert not [a for a in call["args"] if a in ("fetch", "pull", "ls-remote", "remote", "clone", "push", "fetch-pack", "submodule")], f"{label}: {call['args']}"
        assert all(r.changed_between(before[root], r.tree_state(root)) == [] for root in roots), f"{label}: something was written (a fetch writes FETCH_HEAD)"


def test_the_remote_s_transport_does_leave_a_mark_when_git_fetches(world: r.World) -> None:
    app = world.recipe("trio")["app"]
    world.ssh_remote(app)
    world.clear_marks()
    subprocess.run([world.real, "fetch", "--quiet"], cwd=app.root, env=world.env(), capture_output=True, stdin=subprocess.DEVNULL)
    assert "app-ssh" in world.marks()


def test_dwn1_02_with_every_socket_call_made_to_raise_every_ask_works_and_answers_the_same(world: r.World, monkeypatch: pytest.MonkeyPatch) -> None:
    asks = git_asks(world)
    solo_setup = asks[0][2]["setup"]
    asks += [("a node", b.node("svc"), {"setup": solo_setup}, []), ("files", b.files(solo_setup.parent / "docs/a.md", pairs=[("solo", "x.py")]), {"setup": solo_setup}, []),
             ("a node with runs", b.node("svc"), {"setup": solo_setup, "core_changed_at": b.AS_OF}, [])]
    plain = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    tried: list[str] = []

    def refuse(*_a: Any, **_k: Any) -> Any:
        tried.append("socket")
        raise OSError("no network in this test")

    for name in ("socket", "create_connection", "getaddrinfo", "socketpair", "create_server", "gethostbyname", "fromfd"):
        monkeypatch.setattr(socket, name, refuse)
    offline = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    monkeypatch.undo()
    assert offline == plain and tried == []


def test_dwn1_02_with_every_blocked_network_module_absent_every_ask_works(world: r.World, tmp_path: Path) -> None:
    built = world.recipe("trio")
    app = built["app"]
    world.git(app.root, "branch", "side", "HEAD~1")
    env = {"PATH": os.environ["PATH"]}
    for args in (["trio"], ["--file", app.root / "docs/a.md", "--path", "pricing-service:svc/app.py"], ["--working-tree"], ["--pr", "--base", "side"]):
        plain = b.command(*args, "--setup", app.root / "poisson.toml", "--here", "app", cwd=tmp_path, env=env)
        blocked = b.offline_command(*args, "--setup", app.root / "poisson.toml", "--here", "app", cwd=tmp_path, names=NETWORK, env=env)
        guarded = b.command(*args, "--setup", app.root / "poisson.toml", "--here", "app", cwd=tmp_path, env=env, socket_log=tmp_path / "socket.log")
        assert plain.returncode == 0 and blocked.returncode == 0, blocked.stderr.decode()[-300:]
        assert blocked.stdout == plain.stdout == guarded.stdout and plain.stdout.count(b"\n") == 1
    assert not (tmp_path / "socket.log").exists()
    probe = b.offline_command("--help", cwd=tmp_path, names=("json",), env=env)
    assert probe.returncode != 0 and b"no network module in this test" in probe.stderr, "the block does stop an import"
