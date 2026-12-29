"""What git is given, and what an ask leaves behind. DWN1.2 (no connection, no other program),
DWN1.22, DWN1.23, DWN1.40 and DWN1.41.

A stand-in `git`, first on the path, writes down every call (its arguments, working folder,
`GIT_*` environment and standard input) and runs the real git. Every program the repo's own
config can name is planted in the repositories, each leaving a mark when run. Every checkout is
hashed, file by file with its times, before and after.

**Rows G5 and G5b, the read of tracked changes.** Row G5, `git diff-index --cached`, compares
the commit with the index and opens no file. Row G5b, `git ls-files --modified --deleted`,
compares the index with the files, and under the git-environment rule it runs the repo's clean
filter on every tracked file whose recorded time is not earlier than the second its index was
written. So G5b is run with the repo's filters switched off for that one call: row G5a lists the
filter drivers, and G5b is given three settings for each. The tests at the end of this file hold
the three rows, in a checkout that was just written, and the case of a driver whose name holds
`=`. The tests above them build every repository with no such entry.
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
    app, pricing, booking = trio["app"], trio["pricing-service"], trio["booking-service"]
    mapped = {
        "pricing-service": pricing.root,
        "booking-service": booking.root,
        "extra": trio["unborn"].root,
    }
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
        (
            "the planted working tree, since",
            b.tree("HEAD"),
            {"setup": solo.root / "poisson.toml"},
            [solo.root],
        ),
        (
            "three repos and one with no commit",
            b.tree(),
            {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped},
            roots3,
        ),
        (
            "three repos, since",
            b.tree("side"),
            {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped},
            roots3,
        ),
        (
            "a pull request at home",
            b.pull(base="side", head="main"),
            {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped},
            roots3,
        ),
        (
            "a pull request at home, default base",
            b.pull(),
            {"setup": app.root / "poisson.toml", "home": "app"},
            roots3,
        ),
        (
            "a pull request elsewhere",
            b.pull(repo="pricing-service", base="older", head="main"),
            {"setup": app.root / "poisson.toml", "home": "app", "repos": mapped},
            roots3,
        ),
    ]


# --- DWN1.23 ---------------------------------------------------------------------------------------


def test_dwn1_23_every_call_to_git_is_one_of_the_table_s_commands_under_the_rule(
    world: r.World,
) -> None:
    seen = set()
    for label, what, kw, roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        calls = world.calls()
        assert calls, label
        for call in calls:
            name = r.which_command(call)
            assert name is not None, f"{label}: a call the table does not hold: {call['args']}"
            assert r.rule_broken(call, roots) == [], (
                f"{label}: {call['args'][4:6]}: {r.rule_broken(call, roots)}"
            )
            seen.add(name)
        assert [r.which_command(c) for c in calls].count("G1") == 1, (
            f"{label}: G1 is run once per call"
        )
    assert seen == {"G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12"}, (
        sorted(seen)
    )


def test_dwn1_23_git_is_started_as_an_argument_list_with_no_shell_and_nothing_else_is_started(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = git_asks(world)
    started = r.spawns(monkeypatch)
    for label, what, kw, _roots in asks:
        del started[:]
        b.ask(what, **kw)
        assert started, label
        for one in started:
            assert isinstance(one["args"], list) and one["shell"] is False, (
                f"{label}: {one['args']!r}"
            )
            assert os.path.basename(one["args"][0]) == "git" and one["args"][1:5] == r.OPENING, (
                f"{label}: {one['args'][:6]}"
            )
            assert one["cwd"] is not None and os.path.isabs(os.fspath(one["cwd"])), (
                "git is run with a repo's root as its working folder"
            )
            assert one["stdin"] in (subprocess.DEVNULL, subprocess.PIPE), (
                "nothing is left on git's standard input"
            )


def test_dwn1_23_git_diff_and_git_status_are_never_run(world: r.World) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            verbs = [a for a in call["args"] if not a.startswith("-") and "=" not in a][:1]
            assert verbs and verbs[0] not in (
                "diff",
                "status",
                "diff-files",
                "show",
                "log",
                "fetch",
                "pull",
                "remote",
                "submodule",
                "stash",
                "add",
                "checkout",
                "update-index",
                "read-tree",
                "gc",
                "maintenance",
                "commit",
            ), f"{label}: git {verbs[0]}"


def test_dwn1_23_once_a_name_is_resolved_every_later_command_is_given_full_ids_only(
    world: r.World,
) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            rest = call["args"][4:]
            if rest[:1] == ["rev-parse"] and "--verify" in rest:
                assert rest[-1].endswith("^{commit}") and "--end-of-options" not in rest
                continue
            if rest[:1] in (
                ["diff-index"],
                ["diff-tree"],
                ["merge-base"],
                ["ls-tree"],
                ["cat-file"],
            ):
                revs = [
                    a
                    for a in rest[1 : (rest.index("--") if "--" in rest else len(rest))]
                    if not a.startswith("-") and a != "blob"
                ]
                assert revs and all(FULL.match(a) for a in revs), f"{label}: {rest}"
            for arg in rest:
                assert arg not in ("HEAD", "main", "side", "older", "refs/remotes/origin/HEAD"), (
                    f"{label}: a name, not an id, in {rest}"
                )


def test_dwn1_23_every_path_git_prints_is_asked_for_with_z(world: r.World) -> None:
    for label, what, kw, _roots in git_asks(world):
        world.clear_calls()
        b.ask(what, **kw)
        for call in world.calls():
            rest = call["args"][4:]
            if rest[:1] in (["diff-index"], ["diff-tree"], ["ls-files"], ["ls-tree"]) or rest[
                :2
            ] == ["config", "--name-only"]:
                assert "-z" in rest, f"{label}: {rest}"
            if rest[:1] in (["diff-index"], ["diff-tree"]):
                assert (
                    "--no-renames" in rest
                    and "--name-only" in rest
                    and not [
                        a
                        for a in rest
                        if a.startswith(("-M", "-C", "--find-renames", "--find-copies"))
                    ]
                )


BAD_NAMES = [
    "",
    "-x",
    "--upload-pack=touch /tmp/x",
    "-",
    "a\x00b",
    "a\nb",
    "main\n",
    "\nmain",
    "a\r\nb",
]


@pytest.mark.parametrize("name", BAD_NAMES)
@pytest.mark.parametrize("where", ["since", "base", "head"])
def test_dwn1_23_a_commit_s_name_that_is_empty_begins_with_a_dash_or_holds_a_nul_or_a_line_break_is_refused_before_git_is_called(
    where: str, name: str, world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"]])
    world.clear_calls()
    started = r.spawns(monkeypatch)
    what = (
        b.tree(name)
        if where == "since"
        else b.pull(**{"base": "HEAD", "head": "HEAD", where: name})
    )
    with pytest.raises(ValueError):
        b.ask(what, setup=app.root / "poisson.toml", home="app")
    assert world.calls() == [] and started == []


def test_dwn1_23_no_planted_filter_driver_hook_or_monitor_is_run_by_any_ask(world: r.World) -> None:
    solo = world.recipe("solo")["solo"]
    mono = world.recipe("mono")
    planted = set(os.listdir(world.bin))
    assert {
        "solo-clean",
        "solo-smudge",
        "solo-textconv",
        "solo-fsmonitor",
        "solo-ssh",
        "solo-vendor-dirty-clean",
        "solo-vendor-deep-dirty-deep-fsmonitor",
    } <= planted
    hooks = sorted(os.listdir(solo.root / ".git" / "hooks"))
    assert (
        "post-index-change" in hooks
        and "fsmonitor-watchman" in hooks
        and len([h for h in hooks if not h.endswith(".sample")]) >= len(r.HOOKS)
    )
    world.git(solo.root, "branch", "side", "HEAD")
    world.git(solo.root, "update-ref", "refs/remotes/origin/main", solo.id("base"))
    world.git(solo.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    world.clear_marks()
    setup = solo.root / "poisson.toml"
    asks = [
        b.tree(),
        b.tree("HEAD"),
        b.pull(),
        b.pull(base="side", head="HEAD"),
        b.node("svc"),
        b.files(solo.root / "docs/a.md", solo.root / "vendor/dirty/lib.py"),
    ]
    for what in asks:
        b.ask(what, setup=setup)
        assert world.marks() == [], (
            f"a planted program ran for {type(what).__name__}: {world.marks()}"
        )
    b.ask(
        b.tree(),
        setup=mono["app"].root / "poisson.toml",
        home="app",
        repos={"mono-top": mono["mono"].root},
    )
    assert world.marks() == []


def test_the_planted_programs_do_leave_a_mark_when_git_is_asked_in_the_forbidden_ways(
    world: r.World,
) -> None:
    """The marks are worth something: `git status` and `git diff` in the planted repository run
    its clean filter, and without the two guards git starts its filesystem monitor."""
    solo = world.recipe("solo")["solo"]
    env = {**os.environ, **r.SET, "GIT_CEILING_DIRECTORIES": str(solo.root.parent)}
    subprocess.run(
        [world.real, *r.OPENING, "status", "--porcelain"],
        cwd=solo.root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    assert "solo-clean" in world.marks()
    world.clear_marks()
    subprocess.run(
        [world.real, "ls-files", "--others", "--exclude-standard", "-z"],
        cwd=solo.root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    assert "solo-fsmonitor" in world.marks()


# --- DWN1.22 ---------------------------------------------------------------------------------------


def test_dwn1_22_after_any_ask_every_byte_of_every_checkout_is_as_it_was_and_nothing_was_made_anywhere(
    world: r.World,
) -> None:
    for label, what, kw, roots in git_asks(world):
        before = {root: r.tree_state(root) for root in roots}
        b.ask(what, **kw)
        for root in roots:
            moved = r.changed_between(before[root], r.tree_state(root))
            assert moved == [], f"{label}: {moved[:6]}"
        assert os.listdir(world.temporary) == [], (
            f"{label}: something was made in the temporary folder"
        )  # type: ignore[attr-defined]
    assert world.marks() == []


def test_dwn1_22_the_git_folder_and_its_index_are_among_what_is_hashed_and_the_planted_repository_has_what_is_listed(
    world: r.World,
) -> None:
    solo = world.recipe("solo")["solo"]
    state = r.tree_state(solo.root)
    assert (
        ".git/index" in state
        and ".git/HEAD" in state
        and ".git/modules/vendor/dirty/index" in state
        and ".git/config" in state
    )
    assert "core.untrackedcache=true" in world.git(solo.root, "config", "--list").lower()
    assert (
        "docs/same.md" in solo.touched
        and len(solo.subs) == 6
        and solo.subs["vendor/deep-dirty"].subs
    )


def test_dwn1_22_a_node_ask_and_a_files_ask_leave_every_byte_as_it_was_and_start_no_program(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    solo = world.recipe("solo")["solo"]
    before = r.tree_state(solo.root)
    world.clear_calls()
    started = r.spawns(monkeypatch)
    b.ask(b.node("svc"), setup=solo.root / "poisson.toml")
    b.ask(
        b.files(
            solo.root / "docs/a.md",
            solo.root / "docs",
            solo.root / "vendor/dirty/lib.py",
            pairs=[("solo", "agent/x.py")],
        ),
        setup=solo.root / "poisson.toml",
    )
    assert started == [] and world.calls() == [] and world.marks() == []
    assert (
        r.changed_between(before, r.tree_state(solo.root)) == []
        and os.listdir(world.temporary) == []
    )  # type: ignore[attr-defined]


def test_dwn1_22_a_failed_ask_leaves_every_byte_as_it_was_too(world: r.World) -> None:
    built = world.recipe("history")
    app = built["app"]
    before = r.tree_state(app.root)
    for what, error in (
        (b.pull(base="main", head="island"), D().RepoError),
        (b.pull(base="main", head="nosetup"), D().SetupError),
        (b.pull(head="no-such"), D().RepoError),
        (b.tree("no-such"), D().RepoError),
    ):
        with pytest.raises(error):
            b.ask(what, setup=app.root / "poisson.toml", home="app")
    assert (
        r.changed_between(before, r.tree_state(app.root)) == []
        and os.listdir(world.temporary) == []
    )  # type: ignore[attr-defined]


# --- DWN1.40 ---------------------------------------------------------------------------------------


def test_dwn1_40_every_git_process_runs_with_exactly_the_rule_s_environment(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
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
            assert (
                env["GIT_CEILING_DIRECTORIES"] == parent + os.pathsep + "/somewhere/the/caller/set"
            )
            assert env.get("GIT_AUTHOR_NAME") == "kept as the caller set it", (
                "the rest of the caller's environment is kept"
            )
            assert env.get("GIT_CONFIG_GLOBAL") == os.devnull


def test_dwn1_40_with_git_dir_and_the_rest_pointing_at_another_repository_every_answer_is_the_same(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = git_asks(world)
    plain = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    other = world.build(
        "another",
        [
            ["write", "only/in/another.md", "x\n"],
            ["commit", "base"],
            ["write", "only/in/another.md", "y\n"],
            ["write", "untracked-in-another.md", "u\n"],
        ],
    )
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
    origin = world.build(
        "origin",
        [
            ["setup", "more/solo.toml"],
            ["write", "agent/main.py", "1\n"],
            ["write", "docs/a.md", "a\n"],
            ["commit", "one"],
            ["setup", "more/solo.toml"],
            ["write", "poisson.toml", b.text("more/solo.toml") + "\n# changed\n"],
            ["write", "docs/a.md", "a2\n"],
            ["commit", "two"],
            ["write", "docs/b.md", "b\n"],
            ["commit", "three"],
        ],
    )
    full = world.clone("full", origin)
    return origin, full


@pytest.mark.parametrize(
    "version",
    [
        "git version 2.43.0",
        "git version 2.24.0",
        "git version 2.39.5 (Apple Git-154)",
        "git version 2.43.7.windows.1",
    ],
)
def test_dwn1_41_on_a_git_older_than_2_44_a_partial_clone_is_refused_before_any_command_but_g1_g2_and_g3_has_run_there(
    version: str, world: r.World
) -> None:
    _origin, full = _home(world)
    world.pretend_version(version)
    setup = full.root / "poisson.toml"
    plain = D().to_json(b.ask(b.tree(), setup=setup))
    b.ask(b.pull(base="HEAD~1", head="HEAD"), setup=setup)
    world.mark_partial(full)
    for what in (
        b.tree(),
        b.tree("HEAD~1"),
        b.pull(base="HEAD~1", head="HEAD"),
        b.pull(base="HEAD"),
    ):
        world.clear_calls()
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=setup)
        assert caught.value.reason == "partial_clone"
        assert {r.which_command(c) for c in world.calls()} <= {"G1", "G2", "G3"}, [
            c["args"][4:] for c in world.calls()
        ]
    b.ask(b.node("svc"), setup=setup)
    b.ask(b.files(full.root / "docs/a.md"), setup=setup)
    assert world.marks() == []
    world.pretend_version(None)
    if r.reads_partial_clones():
        assert D().to_json(b.ask(b.tree(), setup=setup)) == plain, (
            "on this machine's git a partial clone with nothing missing is read"
        )
    else:
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(), setup=setup)
        assert caught.value.reason == "partial_clone", "this machine's git is older than 2.44 too"


def test_dwn1_41_on_an_older_git_a_partial_clone_among_the_other_known_repos_is_refused_too(
    world: r.World,
) -> None:
    built = world.recipe("trio")
    app, pricing = built["app"], built["pricing-service"]
    world.mark_partial(pricing)
    world.pretend_version("git version 2.43.0")
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.tree(),
            setup=app.root / "poisson.toml",
            home="app",
            repos={"pricing-service": pricing.root},
        )
    assert caught.value.reason == "partial_clone"
    b.ask(
        b.tree(), setup=app.root / "poisson.toml", home="app"
    )  # a partial clone that is not read refuses nothing
    b.ask(
        b.pull(base="HEAD~1"),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": pricing.root},
    )


@pytest.mark.parametrize(
    "version,ok",
    [
        ("git version 2.44.0", True),
        ("git version 2.100.1", True),
        ("git version 3.0.0", True),
        ("git version 2.23.9", False),
        ("git version 1.9.5", False),
        ("not git at all", False),
    ],
)
def test_dwn1_41_the_version_is_read_from_what_git_reports(
    version: str, ok: bool, world: r.World
) -> None:
    _origin, full = _home(world)
    world.pretend_version(version)
    world.mark_partial(full)
    if ok:
        b.ask(b.tree(), setup=full.root / "poisson.toml")
    else:
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(), setup=full.root / "poisson.toml")
        assert caught.value.reason == "no_git"


def test_dwn1_41_a_partial_clone_that_lacks_a_blob_the_answer_needs_is_refused_and_nothing_is_fetched(
    world: r.World,
) -> None:
    origin, _full = _home(world)
    blobless = world.partial("blobless", origin, "blob:none")
    setup = blobless.root / "poisson.toml"
    world.clear_marks()
    before = r.tree_state(blobless.root)
    if r.reads_partial_clones():
        tree = b.ask(b.tree(), setup=setup)
        assert tree.walk.changed == () and b.doc(tree)["asked"]["repos"][0][
            "compared_from"
        ] == origin.id("three")
    else:
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(), setup=setup)
        assert caught.value.reason == "partial_clone", (
            "a git older than 2.44 reads no partial clone, even one that lacks nothing"
        )
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(base=origin.id("one"), head=origin.id("three")), setup=setup)
    assert caught.value.reason == "partial_clone", (
        "the setup file at the merge base is a blob this clone never fetched"
    )
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(origin.id("one")), setup=setup)
    assert caught.value.reason == "partial_clone"
    assert world.marks() == [], "git started the promisor remote's ssh command: a fetch"
    assert r.changed_between(before, r.tree_state(blobless.root)) == []


def test_dwn1_41_a_partial_clone_that_lacks_a_tree_the_answer_needs_is_refused_and_nothing_is_fetched(
    world: r.World,
) -> None:
    origin, _full = _home(world)
    treeless = world.partial("treeless", origin, "tree:0")
    world.clear_marks()
    before = r.tree_state(treeless.root)
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.pull(base=origin.id("one"), head=origin.id("three")),
            setup=treeless.root / "poisson.toml",
        )
    assert caught.value.reason == "partial_clone"
    assert world.marks() == [] and r.changed_between(before, r.tree_state(treeless.root)) == []
    for what in (b.node("svc"), b.files(treeless.root / "docs/a.md")):
        b.ask(what, setup=treeless.root / "poisson.toml")


def test_the_promisor_remote_s_ssh_command_does_leave_a_mark_when_git_is_let_fetch(
    world: r.World,
) -> None:
    """The control for the two tests above: without `GIT_NO_LAZY_FETCH` git does try the remote."""
    origin, _full = _home(world)
    blobless = world.partial("blobless", origin, "blob:none")
    world.clear_marks()
    blob = world.git(blobless.root, "rev-parse", f"{origin.id('one')}:poisson.toml")
    env = {k: v for k, v in world.env().items()}
    subprocess.run(
        [world.real, "cat-file", "blob", blob],
        cwd=blobless.root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    assert "blobless-ssh" in world.marks()


def test_dwn1_02_git_missing_or_older_than_2_24_fails_the_two_asks_that_need_it_and_no_other(
    world: r.World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    solo = world.recipe("clean")["solo"]
    setup = solo.root / "poisson.toml"
    node, files = (
        D().to_json(b.ask(b.node("svc"), setup=setup)),
        D().to_json(b.ask(b.files(solo.root / "docs/a.md"), setup=setup)),
    )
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
    assert (
        D().to_json(b.ask(b.node("svc"), setup=setup)) == node
        and D().to_json(b.ask(b.files(solo.root / "docs/a.md"), setup=setup)) == files
    )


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
            assert not [
                a
                for a in call["args"]
                if a
                in (
                    "fetch",
                    "pull",
                    "ls-remote",
                    "remote",
                    "clone",
                    "push",
                    "fetch-pack",
                    "submodule",
                )
            ], f"{label}: {call['args']}"
        assert all(r.changed_between(before[root], r.tree_state(root)) == [] for root in roots), (
            f"{label}: something was written (a fetch writes FETCH_HEAD)"
        )


def test_the_remote_s_transport_does_leave_a_mark_when_git_fetches(world: r.World) -> None:
    app = world.recipe("trio")["app"]
    world.ssh_remote(app)
    world.clear_marks()
    subprocess.run(
        [world.real, "fetch", "--quiet"],
        cwd=app.root,
        env=world.env(),
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    assert "app-ssh" in world.marks()


def test_dwn1_02_with_every_socket_call_made_to_raise_every_ask_works_and_answers_the_same(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = git_asks(world)
    solo_setup = asks[0][2]["setup"]
    asks += [
        ("a node", b.node("svc"), {"setup": solo_setup}, []),
        (
            "files",
            b.files(solo_setup.parent / "docs/a.md", pairs=[("solo", "x.py")]),
            {"setup": solo_setup},
            [],
        ),
        ("a node with runs", b.node("svc"), {"setup": solo_setup, "core_changed_at": b.AS_OF}, []),
    ]
    plain = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    tried: list[str] = []

    def refuse(*_a: Any, **_k: Any) -> Any:
        tried.append("socket")
        raise OSError("no network in this test")

    for name in (
        "socket",
        "create_connection",
        "getaddrinfo",
        "socketpair",
        "create_server",
        "gethostbyname",
        "fromfd",
    ):
        monkeypatch.setattr(socket, name, refuse)
    offline = [D().to_json(b.ask(what, **kw)) for _label, what, kw, _roots in asks]
    monkeypatch.undo()
    assert offline == plain and tried == []


def test_dwn1_02_with_every_blocked_network_module_absent_every_ask_works(
    world: r.World, tmp_path: Path
) -> None:
    built = world.recipe("trio")
    app = built["app"]
    world.git(app.root, "branch", "side", "HEAD~1")
    env = {"PATH": os.environ["PATH"]}
    for args in (
        ["trio"],
        ["--file", app.root / "docs/a.md", "--path", "pricing-service:svc/app.py"],
        ["--working-tree"],
        ["--pr", "--base", "side"],
    ):
        plain = b.command(
            *args, "--setup", app.root / "poisson.toml", "--here", "app", cwd=tmp_path, env=env
        )
        blocked = b.offline_command(
            *args,
            "--setup",
            app.root / "poisson.toml",
            "--here",
            "app",
            cwd=tmp_path,
            names=NETWORK,
            env=env,
        )
        guarded = b.command(
            *args,
            "--setup",
            app.root / "poisson.toml",
            "--here",
            "app",
            cwd=tmp_path,
            env=env,
            socket_log=tmp_path / "socket.log",
        )
        assert plain.returncode == 0 and blocked.returncode == 0, blocked.stderr.decode()[-300:]
        assert blocked.stdout == plain.stdout == guarded.stdout and plain.stdout.count(b"\n") == 1
    assert not (tmp_path / "socket.log").exists()
    probe = b.offline_command(
        "trio",
        "--setup",
        app.root / "poisson.toml",
        "--here",
        "app",
        "--debug",
        cwd=tmp_path,
        names=("json",),
        env=env,
    )
    assert probe.returncode != 0 and b"no network module in this test" in probe.stderr, (
        "the block does stop an import"
    )


# --- rows G5a, G5 and G5b: the read of tracked changes with the repo's filters switched off ---------
# DWN1.22, DWN1.23 and DWN1.56 in a checkout that was just written, where every tracked file's
# time is not earlier than its index's and git reads each one.

G5_TAIL = [
    "diff-index",
    "--cached",
    "--name-only",
    "-z",
    "--no-renames",
    "--ignore-submodules=dirty",
]
G5B = ["ls-files", "--modified", "--deleted", "-z"]
SPY_OFF = [
    "-c",
    "filter.spy.clean=",
    "-c",
    "filter.spy.process=",
    "-c",
    "filter.spy.required=false",
]


def _just_written(world: r.World) -> r.Repo:
    """The planted repository as a clone, a checkout or a commit leaves it: every index entry
    racily clean, in it and in every submodule."""
    solo = world.recipe("solo", racy=True)["solo"]
    solo.unsettle()
    world.clear_marks()
    world.clear_calls()
    return solo


def _small(world: r.World, name: str, attributes: str, *, sub: str | None = None) -> r.Repo:
    """A small checkout of the solo setup that was just written, with one edit that keeps its
    file's size (`agent/main.py`) and nothing else touched."""
    steps: list[list[Any]] = [
        ["write", ".gitattributes", attributes],
        ["setup", "more/solo.toml"],
        ["write", "agent/main.py", "main = 1\n"],
        ["write", "services/svc/app.py", "app = 1\n"],
        ["write", "docs/a.md", "a\n"],
        ["write", "docs/b.txt", "b\n"],
    ]
    if sub is not None:
        steps.append(["submodule", "vendor/watched", sub])
    repo = world.build(name, [*steps, ["commit", "base"]], racy=True)
    return repo


def _plain_ls_files(world: r.World, root: Path, *settings: str) -> int:
    """Run row G5b with the real git under the git-environment rule, with these settings and no other."""
    env = {
        **world.env(),
        **r.SET,
        "GIT_CEILING_DIRECTORIES": str(Path(root).parent),
        **r.user_config_env(),
    }
    done = subprocess.run(
        [world.real, *r.OPENING, *settings, *G5B],
        cwd=root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    return done.returncode


def _reads(world: r.World, root: Path) -> list[list[str]]:
    """Every recorded call in one folder that names `diff-index` or `ls-files --modified`, as its
    arguments after the opening."""
    return [
        c["args"][4:]
        for c in world.calls()
        if os.path.realpath(c["cwd"]) == str(root)
        and ("diff-index" in c["args"] or "--modified" in c["args"])
    ]


def _rows(world: r.World, root: Path) -> list[str | None]:
    return [r.which_row(c) for c in world.calls() if os.path.realpath(c["cwd"]) == str(root)]


def test_the_clean_filter_does_run_in_a_checkout_that_was_just_written_when_g5b_is_given_no_setting(
    world: r.World,
) -> None:
    """The control for this section: the state bites. Row G5b with no filter settings runs the
    planted clean filter here, in the checkout and inside a submodule; with the three settings
    it runs nothing; with `required` left true git gives no answer."""
    solo = _just_written(world)
    inner = solo.subs["vendor/clean"]
    assert _plain_ls_files(world, solo.root) == 0 and "solo-clean" in world.marks()
    assert (
        inner.head is not None
        and _plain_ls_files(world, inner.root) == 0
        and "solo-vendor-clean-clean" in world.marks()
    )
    world.clear_marks()
    assert world.drivers(solo.root) == ["spy"] == world.drivers(inner.root)
    assert (
        _plain_ls_files(world, solo.root, *SPY_OFF) == 0
        and _plain_ls_files(world, inner.root, *SPY_OFF) == 0
    )
    assert world.marks() == []
    assert _plain_ls_files(world, solo.root, *SPY_OFF[:4]) != 0, "with required left true git stops"
    assert world.marks() == []


def test_dwn1_23_no_planted_filter_runs_in_a_checkout_that_was_just_built(world: r.World) -> None:
    """DWN1.23, in the state the tests above keep away from. With row G5b given no filter
    settings this fails: the marks are the repo's clean filter, run by `ls-files`."""
    solo = _just_written(world)
    for what in (b.tree(), b.tree("HEAD")):
        b.ask(what, setup=solo.root / "poisson.toml")
        assert world.marks() == [], f"a planted program ran: {world.marks()}"


def test_dwn1_23_no_planted_filter_runs_straight_after_a_commit(world: r.World) -> None:
    repo = world.build(
        "solo",
        [
            ["write", ".gitattributes", "*.md filter=spy\n"],
            ["setup", "more/solo.toml"],
            ["write", "docs/a.md", "a\n"],
            ["write", "docs/b.md", "b\n"],
            ["commit", "base"],
        ],
        racy=True,
    )
    repo.plant()
    repo.unsettle()
    world.clear_marks()
    answer = b.ask(b.tree(), setup=repo.root / "poisson.toml")
    assert answer.walk.changed == () and world.marks() == [], (
        f"nothing changed, and the repo's filter still ran: {world.marks()}"
    )
    assert b.doc(answer)["walk"]["input"]["unmatched_paths"] == []


def test_dwn1_22_every_byte_is_as_it_was_in_a_checkout_that_was_just_built(world: r.World) -> None:
    solo = _just_written(world)
    before = r.tree_state(solo.root)
    assert (
        ".git/index" in before
        and ".git/config" in before
        and ".git/modules/vendor/dirty/index" in before
    )
    for what in (b.tree(), b.tree("HEAD")):
        b.ask(what, setup=solo.root / "poisson.toml")
        assert r.changed_between(before, r.tree_state(solo.root)) == []
        assert os.listdir(world.temporary) == []  # type: ignore[attr-defined]


def test_dwn1_23_the_read_of_tracked_changes_is_rows_g5a_g5_and_g5b_as_documented(
    world: r.World,
) -> None:
    """Rows G5a, G5 and G5b, argument for argument, for every ask that runs git: the planted
    repository (one driver, in it and in each submodule), three repos with no driver at all, and
    a planted checkout that was just written."""
    asks = git_asks(world)
    written = _small(world, "written", "*.py filter=spy\n*.md filter=spy\n")
    written.plant()
    written.unsettle()
    world.clear_marks()
    asks.append(
        (
            "a planted working tree, just written",
            b.tree(),
            {"setup": written.root / "poisson.toml"},
            [],
        )
    )
    rows: set[str | None] = set()
    with_settings = without = 0
    for label, what, kw, _roots in asks:
        world.clear_calls()
        b.ask(what, **kw)
        calls = world.calls()
        assert r.filters_broken(world, calls) == [], label
        for call in calls:
            row, rest = r.which_row(call), call["args"][4:]
            rows.add(row)
            assert row is not None, f"{label}: a call the table does not hold: {call['args']}"
            if row == "G5a":
                assert rest == [
                    "config",
                    "--name-only",
                    "-z",
                    "--get-regexp",
                    r"^filter\..*\.(clean|process|required)$",
                ], f"{label}: {rest}"
            if row == "G5":
                assert rest[:-2] == G5_TAIL and FULL.match(rest[-2]) and rest[-1] == "--", (
                    f"{label}: {rest}"
                )
            if row == "G5b":
                assert rest[-4:] == G5B, f"{label}: {rest}"
                assert rest[:-4] in ([], SPY_OFF), f"{label}: {rest}"
                with_settings, without = (
                    with_settings + (rest[:-4] == SPY_OFF),
                    without + (rest[:-4] == []),
                )
            if isinstance(what, type(b.pull())):
                assert row not in ("G5", "G5a", "G5b"), (
                    f"{label}: a pull request reads no work tree"
                )
    assert rows == {
        "G1",
        "G2",
        "G3",
        "G4",
        "G5a",
        "G5",
        "G5b",
        "G6",
        "G7",
        "G8",
        "G9",
        "G10",
        "G11",
        "G12",
    }, sorted(str(x) for x in rows)
    assert with_settings >= 12 and without >= 6, (
        "G5b was seen with a driver's settings and with none"
    )
    assert world.marks() == []


def test_dwn1_23_the_planted_repository_s_own_g5b_is_given_exactly_the_three_settings_for_its_one_driver(
    world: r.World,
) -> None:
    solo = _just_written(world)
    b.ask(b.tree(), setup=solo.root / "poisson.toml")
    assert _reads(world, solo.root) == [[*G5_TAIL, solo.id("base"), "--"], [*SPY_OFF, *G5B]]
    for path in ("vendor/clean", "vendor/dirty", "vendor/deep-dirty", "vendor/deep-dirty/deep"):
        inside = _reads(world, solo.root / path)
        assert (
            len(inside) == 2
            and inside[0][:6] == G5_TAIL
            and len(inside[0]) == 8
            and inside[1] == [*SPY_OFF, *G5B]
        ), f"{path}: {inside}"
        rows = _rows(world, solo.root / path)
        assert rows.index("G5a") < rows.index("G5") < rows.index("G5b"), path
    assert not [
        c
        for c in world.calls()
        if r.which_row(c) not in ("G5b",) and [a for a in c["args"] if a.startswith("filter.")]
    ], "only G5b is given a filter setting"


def test_dwn1_23_no_long_running_filter_process_is_started_in_a_checkout_that_was_just_built(
    world: r.World,
) -> None:
    """A driver with a long-running `process` filter and no clean command, `required`; and one
    with both. Each filter process works, and leaves a mark the moment it is started."""
    repo = _small(world, "solo", "*.py filter=proc\n*.md filter=both\n")
    for key, value in (
        ("filter.proc.process", world.process_filter("proc-process")),
        ("filter.proc.required", "true"),
        ("filter.both.process", world.process_filter("both-process")),
        ("filter.both.clean", world.marker("both-clean", True)),
        ("filter.both.required", "true"),
    ):
        repo.config(key, value)
    (repo.root / "agent/main.py").write_text("main = 2\n")
    repo.unsettle()
    _plain_ls_files(world, repo.root)
    assert world.marks() == ["both-process", "proc-process"], (
        "the control: with no setting, G5b starts both filter processes"
    )
    world.clear_marks()
    _plain_ls_files(
        world,
        repo.root,
        "-c",
        "filter.proc.clean=",
        "-c",
        "filter.proc.required=false",
        "-c",
        "filter.both.clean=",
        "-c",
        "filter.both.required=false",
    )
    assert world.marks() == ["both-process", "proc-process"], (
        "the control: with `process` left out of the settings both are still started"
    )
    world.clear_marks()
    world.clear_calls()
    before = r.tree_state(repo.root)
    answer = b.ask(b.tree(), setup=repo.root / "poisson.toml")
    assert world.marks() == [], f"a filter process was started: {world.marks()}"
    assert [c.node for c in answer.walk.changed] == ["agent:solo"] and b.doc(answer)["walk"][
        "input"
    ]["unmatched_paths"] == [], "the edited file is listed and no other"
    assert _reads(world, repo.root) == [
        [*G5_TAIL, repo.id("base"), "--"],
        [
            "-c",
            "filter.both.clean=",
            "-c",
            "filter.both.process=",
            "-c",
            "filter.both.required=false",
            "-c",
            "filter.proc.clean=",
            "-c",
            "filter.proc.process=",
            "-c",
            "filter.proc.required=false",
            *G5B,
        ],
    ]
    assert r.changed_between(before, r.tree_state(repo.root)) == []


def test_dwn1_23_every_driver_is_switched_off_wherever_it_is_named_and_whatever_its_name(
    world: r.World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drivers named in the repo's own config, in a file it includes and in the user's own config
    (where Git LFS puts its driver); names with a dot, a capital and a letter outside ASCII; and
    one that only says `required`. G5b names every one, sorted, each once."""
    repo = _small(
        world,
        "solo",
        "*.py filter=spy\n*.md filter=inc\n*.txt filter=lfs\n*.toml filter=a.b\napp.py filter=Cap\n*.cfg filter=spü\n",
    )
    included = tmp_path / "included.cfg"
    included.write_text(
        f'[filter "inc"]\n\tclean = {world.marker("inc-clean", True)}\n\trequired = true\n'
    )
    user = f'[filter "lfs"]\n\tclean = {world.marker("lfs-clean", True)}\n\tprocess = {world.process_filter("lfs-process")}\n\trequired = true\n'
    repo.config("include.path", str(included))
    for name in ("spy", "a.b", "Cap", "spü"):
        repo.config(f"filter.{name}.clean", world.marker(f"{name}-clean", True))
    repo.config("filter.only.required", "true")
    r.user_config(monkeypatch, tmp_path, user)
    # Git compares file times to the second, and reports a file whose times moved as modified
    # without reading it, so no filter runs. Put the built modification time back and leave the
    # change time, which cannot be set, out of the comparison: the rewrite is then read through
    # its filter even when it falls in a later second than the build.
    repo.config("core.trustctime", "false")
    main = repo.root / "agent/main.py"
    built = main.stat()
    main.write_text("main = 2\n")
    os.utime(main, ns=(built.st_atime_ns, built.st_mtime_ns))
    repo.unsettle()
    names = ["Cap", "a.b", "inc", "lfs", "only", "spy", "spü"]
    assert world.drivers(repo.root) == names
    _plain_ls_files(world, repo.root)
    assert world.marks() == ["Cap-clean", "a.b-clean", "inc-clean", "lfs-process", "spy-clean"], (
        "the control: with no setting, G5b runs every one a file asks for"
    )
    world.clear_marks()
    _plain_ls_files(world, repo.root, *r.switched_off([n for n in names if n != "inc"]))
    assert world.marks() == ["inc-clean"], "the control: one driver missed is one filter run"
    world.clear_marks()
    world.clear_calls()
    answer = b.ask(b.tree(), setup=repo.root / "poisson.toml")
    assert world.marks() == [], f"a filter ran: {world.marks()}"
    want: list[str] = []
    for name in names:
        want += [
            "-c",
            f"filter.{name}.clean=",
            "-c",
            f"filter.{name}.process=",
            "-c",
            f"filter.{name}.required=false",
        ]
    assert _reads(world, repo.root) == [[*G5_TAIL, repo.id("base"), "--"], [*want, *G5B]]
    assert [c.node for c in answer.walk.changed] == ["agent:solo"] and b.doc(answer)["walk"][
        "input"
    ]["unmatched_paths"] == []
    assert r.filters_broken(world, world.calls()) == []


def test_dwn1_23_the_listing_of_filter_drivers_is_started_as_an_argument_list_with_no_shell(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    solo = _just_written(world)
    started = r.spawns(monkeypatch)
    b.ask(b.tree(), setup=solo.root / "poisson.toml")
    listings = [
        one
        for one in started
        if "--get-regexp" in one["args"] and one["args"][-1] == r.FILTER_PATTERN
    ]
    assert len(listings) >= 5 and all(one["args"][5:] == r.G5A for one in listings), (
        "G5a ran in the checkout and in each submodule looked into"
    )
    assert all(isinstance(one["args"], list) and one["shell"] is False for one in listings)
    assert [
        r.rule_broken(call, [solo.root])
        for call in world.calls()
        if r.rule_broken(call, [solo.root])
    ] == []


# --- a filter driver whose name holds "=" -----------------------------------------------------------


def _equals(world: r.World, name: str, key: str) -> r.Repo:
    """A checkout just written whose `*.py` files ask for a driver named `a=b`: a clean filter or
    a filter process, `required`, leaving a mark when run."""
    repo = _small(world, name, "*.py filter=a=b\n")
    repo.config(
        f"filter.a=b.{key}",
        world.marker(f"{name}-equals", True)
        if key == "clean"
        else world.process_filter(f"{name}-equals"),
    )
    repo.config("filter.a=b.required", "true")
    return repo


EQUALS_OFF = [
    "-c",
    "filter.a=b.clean=",
    "-c",
    "filter.a=b.process=",
    "-c",
    "filter.a=b.required=false",
]


@pytest.mark.parametrize("key", ["clean", "process"])
def test_a_driver_whose_name_holds_an_equals_sign_does_run_though_g5b_is_given_its_three_settings(
    key: str, world: r.World
) -> None:
    """The control: git cuts `-c <name>=<value>` at the first `=`, so the settings reach no driver."""
    repo = _equals(world, "solo", key)
    repo.unsettle()
    assert world.drivers(repo.root) == ["a=b"]
    _plain_ls_files(world, repo.root, *EQUALS_OFF)
    assert world.marks() == ["solo-equals"]


@pytest.mark.parametrize("key", ["clean", "process"])
def test_dwn1_23_where_a_driver_s_name_holds_an_equals_sign_g5_is_not_run_and_the_read_is_refused_as_git_failed(
    key: str, world: r.World
) -> None:
    repo = _equals(world, "solo", key)
    (repo.root / "agent/main.py").write_text("main = 2\n")
    repo.unsettle()
    setup = repo.root / "poisson.toml"
    before = r.tree_state(repo.root)
    world.clear_calls()
    for what in (b.tree(), b.tree("HEAD")):
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=setup)
        assert caught.value.reason == "git_failed"
    assert world.marks() == [], f"the driver's filter ran: {world.marks()}"
    assert "G5a" in _rows(world, repo.root) and _reads(world, repo.root) == [], (
        "G5a ran there, and neither `diff-index` nor `ls-files --modified` in any form"
    )
    assert not [c for c in world.calls() if [a for a in c["args"] if a.startswith("filter.")]], (
        "no setting is tried for such a driver"
    )
    assert all(r.which_row(c) is not None for c in world.calls()), "nothing is run in place of G5"
    assert r.changed_between(before, r.tree_state(repo.root)) == []
    for what in (
        b.node("svc"),
        b.files(repo.root / "agent/main.py"),
        b.pull(base="HEAD", head="HEAD"),
    ):
        b.ask(what, setup=setup)  # an ask that reads no work tree is answered as before
    assert world.marks() == []


def test_dwn1_23_such_a_driver_in_another_known_repo_refuses_the_ask_and_one_in_a_repo_not_read_does_not(
    world: r.World,
) -> None:
    app = world.recipe("trio")["app"]
    other = _equals(world, "other", "clean")
    other.unsettle()
    world.clear_calls()
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.tree(),
            setup=app.root / "poisson.toml",
            home="app",
            repos={"pricing-service": other.root},
        )
    assert (
        caught.value.reason == "git_failed"
        and world.marks() == []
        and _reads(world, other.root) == []
    )
    b.ask(b.tree(), setup=app.root / "poisson.toml", home="app")
    b.ask(
        b.pull(base="HEAD~1"),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": other.root},
    )
    assert world.marks() == []


def test_dwn1_56_23_a_submodule_with_such_a_driver_has_its_path_counted_as_changed_and_g5_is_not_run_inside_it(
    world: r.World,
) -> None:
    """Nothing inside the submodule changed. Its path is still counted, the call does not fail,
    and neither `diff-index` nor `ls-files --modified` is run inside it; the checkout itself is
    read as usual."""
    world.build(
        "eqlib",
        [
            ["write", ".gitattributes", "*.py filter=a=b\n"],
            ["write", "lib.py", "lib = 1\n"],
            ["commit", "lib"],
        ],
        racy=True,
    )
    home = _small(world, "solo", "*.md filter=spy\n", sub="eqlib")
    inner = home.subs["vendor/watched"]
    world.git(inner.root, "config", "filter.a=b.clean", world.marker("inner-equals", True))
    world.git(inner.root, "config", "filter.a=b.required", "true")
    home.config("filter.spy.clean", world.marker("home-clean", True))
    home.unsettle()
    assert inner.head is not None
    _plain_ls_files(world, inner.root, *EQUALS_OFF)
    assert world.marks() == ["inner-equals"], (
        "the control: inside the submodule the driver runs though it is given the settings"
    )
    world.clear_marks()
    world.clear_calls()
    before = r.tree_state(home.root)
    answer = b.ask(b.tree(), setup=home.root / "poisson.toml")
    assert [c.node for c in answer.walk.changed] == ["shared:vendored"] and b.doc(answer)["walk"][
        "input"
    ]["unmatched_paths"] == []
    assert world.marks() == [], f"a filter ran: {world.marks()}"
    assert "G5a" in _rows(world, inner.root) and _reads(world, inner.root) == [], (
        "G5a ran inside the submodule, and neither `diff-index` nor `ls-files --modified`"
    )
    assert _reads(world, home.root) == [[*G5_TAIL, home.id("base"), "--"], [*SPY_OFF, *G5B]]
    assert (
        r.filters_broken(world, world.calls()) == []
        and r.changed_between(before, r.tree_state(home.root)) == []
    )
    world.git(inner.root, "config", "--unset", "filter.a=b.clean")
    world.git(inner.root, "config", "--unset", "filter.a=b.required")
    assert b.ask(b.tree(), setup=home.root / "poisson.toml").walk.changed == (), (
        "without the driver the same submodule is read and has no change"
    )
