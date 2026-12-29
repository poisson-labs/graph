"""The working-tree ask, on real git repositories built in temporary folders.

DWN1.17, 18, 39, 43, 44, 53 (the ask's half), 55 and 56, and worked examples 8, 9, 13, 17
and 20. What git is given and what it leaves behind is `test_dwn1_git_calls.py`'s.

The changed paths are checked against an oracle that runs no git: the builder writes down every
commit's files as it makes the commit, and the test compares them with the directory.

Every repository here is built so that no index entry is "racily clean" (see `repos.py`). The
other state is tested at the end of `test_dwn1_git_calls.py`, with rows G5 and G5a.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import index
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D
from tests.support.dwn1_kit.repos import SOLO_NODES, covered, unmatched

SOLO, TRIO = b.text("more/solo.toml"), b.text("more/trio.toml")


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> r.World:
    w = r.World(tmp_path / "world")
    w.record(monkeypatch)
    return w


def between(
    got: dict[str, Any],
    repo: r.Repo,
    name: str,
    since: str | None = None,
    nodes: dict[str, str] = SOLO_NODES,
) -> None:
    """Hold an answer's paths for one repo between the oracle's two sets."""
    lower, upper = repo.lower(since), repo.upper(since)
    seen = unmatched(got, name)
    assert {p for p in lower if not covered(p, nodes)} <= seen, (
        f"missing: {sorted({p for p in lower if not covered(p, nodes)} - seen)}"
    )
    assert seen <= {p for p in upper if not covered(p, nodes)}, (
        f"not a change: {sorted(seen - upper)}"
    )
    want_nodes = {covered(p, nodes) for p in lower if covered(p, nodes)}
    got_nodes = {c["node"] for c in got["walk"]["changed"]}
    assert want_nodes <= got_nodes, f"missing nodes {want_nodes - got_nodes}"


# --- DWN1.17 ---------------------------------------------------------------------------------------


def test_dwn1_17_the_paths_hold_every_tracked_change_staged_or_not_every_deletion_and_every_untracked_file_and_nothing_ignored(
    world: r.World,
) -> None:
    solo = world.recipe("solo")["solo"]
    answer = b.ask(b.tree(), setup=solo.root / "poisson.toml")
    got = b.doc(answer)
    seen = unmatched(got, "solo")
    must = {
        "docs/a.md",
        "docs/gone.md",
        "docs/staged.md",
        "docs/staged-gone.md",
        "docs/new.md",
        "notes/deep/er/new.txt",
        "docs/old-name.md",
        "docs/new-name.md",
        ".worktrees/wt",
        "vendored-clone",
        "vendor/moved",
        "vendor/dirty",
        "vendor/new-inside",
        "vendor/deep-dirty",
    }
    assert must <= solo.lower() and must <= seen, sorted(must - seen)
    may = {"docs/undone.md", "docs/same.md"}
    assert seen - must <= may and may == solo.upper() - solo.lower()
    for never in (
        "debug.log",
        "build/out.bin",
        "docs/trace.log",
        "build",
        "docs/kept.md",
        "Makefile",
        "vendor/clean",
        ".gitignore",
        ".gitmodules",
        "poisson.toml",
    ):
        assert never not in seen, never
    assert {c["node"] for c in got["walk"]["changed"]} == {"agent:solo"}
    assert (
        got["asked"]["home"] == "solo"
        and got["asked"]["home_from"] == "agent_repo"
        and got["asked"]["ask"] == "working_tree"
        and got["asked"]["door"] == "paths"
    )
    assert got["asked"]["repos"] == [
        {
            "repo": "solo",
            "declared": True,
            "known": True,
            "holds_node": True,
            "looked_at": True,
            "reason": None,
            "compared_from": solo.id("base"),
        }
    ]
    touches = {"solo": seen | {"agent/main.py"}}
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        touches=touches,
        home="solo",
        home_from="agent_repo",
        looked={"solo": solo.id("base")},
    )


def test_dwn1_17_the_answer_lies_between_the_directory_s_lower_set_and_the_upper_set_of_files_written_again(
    world: r.World,
) -> None:
    solo = world.recipe("solo")["solo"]
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    between(got, solo, "solo")
    assert {"docs/same.md", "docs/undone.md"} <= solo.touched


def test_dwn1_17_where_no_timestamp_moved_the_answer_equals_the_lower_set(world: r.World) -> None:
    built = world.recipe("trio")
    app, pricing, booking = built["app"], built["pricing-service"], built["booking-service"]
    assert (
        app.lower() == {"docs/a.md", "docs/new.md"}
        and pricing.lower() == {"svc/app.py", "README.md"}
        and booking.lower() == set()
    )
    answer = b.ask(
        b.tree(),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": pricing.root, "booking-service": booking.root},
    )
    got = b.doc(answer)
    assert (
        unmatched(got, "app") == app.lower()
        and unmatched(got, "pricing-service") == {"README.md"}
        and unmatched(got, "booking-service") == set()
    )
    assert {c["node"] for c in got["walk"]["changed"]} == {"service:pricing"}
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=TRIO,
        touches={"app": app.lower(), "pricing-service": pricing.lower()},
        home="app",
        home_from="home",
        known=["pricing-service", "booking-service"],
        looked={
            "app": app.id("next"),
            "pricing-service": pricing.id("next"),
            "booking-service": booking.id("next"),
        },
    )
    assert got["counts"]["repos"] == {"declared": 3, "known": 3, "looked_at": 3, "holds_node": 3}


def test_worked_example_9_nothing_changed_anywhere_is_an_answer_with_no_changed_node(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    assert solo.lower() == set()
    answer = b.ask(b.tree(), setup=solo.root / "poisson.toml")
    got = b.doc(answer)
    assert (
        got["counts"]["changed"] == 0
        and got["walk"]["input"]["items"] == []
        and got["walk"]["input"]["unmatched_paths"] == []
        and got["walk"]["connected"] is False
    )
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        home="solo",
        home_from="agent_repo",
        looked={"solo": solo.id("base")},
    )


def test_dwn1_17_only_an_ignored_file_changed_is_not_a_change(world: r.World) -> None:
    solo = world.recipe("clean")["solo"]
    solo.ignored_file("deep/er/still.log")
    solo.ignored_file("another.log")
    assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["counts"]["changed"] == 0
    (solo.root / ".git" / "info").mkdir(exist_ok=True)
    (solo.root / ".git" / "info" / "exclude").write_text("local-only/\n")
    solo.ignored_file("local-only/x.md")
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert unmatched(got, "solo") == set() and got["walk"]["changed"] == []


def test_dwn1_17_ignored_is_git_s_own_answer_on_this_machine_the_user_s_own_excludes_file_included(
    world: r.World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    solo = world.recipe("clean")["solo"]
    solo.write("scratch/mine.tmp", "t\n")
    assert unmatched(b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml")), "solo") == {
        "scratch/mine.tmp"
    }
    (tmp_path / "user-excludes").write_text("*.tmp\n")
    r.user_config(monkeypatch, tmp_path, f"[core]\n\texcludesFile = {tmp_path / 'user-excludes'}\n")
    assert unmatched(b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml")), "solo") == set()


@pytest.mark.parametrize("setting", ["true", "false", "copies", None])
def test_dwn1_17_a_renamed_file_gives_both_paths_whatever_the_user_s_rename_setting_is(
    setting: str | None, world: r.World
) -> None:
    solo = world.recipe("clean")["solo"]
    solo.write(
        "docs/long.md",
        "the same words under two names, long enough for git to call it a rename\n" * 4,
    )
    solo.write(
        "docs/copied-from.md",
        "another body of words, also long enough to be found again as a copy\n" * 4,
    )
    solo.commit("two")
    solo.settle()
    solo.rename("docs/long.md", "docs/long-renamed.md")
    solo.stage("docs/long.md")
    solo.stage("docs/long-renamed.md")
    solo.write(
        "docs/copied-to.md",
        "another body of words, also long enough to be found again as a copy\n" * 4,
    )
    solo.stage("docs/copied-to.md")
    if setting is not None:
        solo.config("diff.renames", setting)
        solo.config("status.renames", setting)
    world.clear_calls()
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert (
        unmatched(got, "solo")
        == {"docs/long.md", "docs/long-renamed.md", "docs/copied-to.md"}
        == solo.lower()
    )
    reads = [
        c["args"] for c in world.calls() if "diff-index" in c["args"] or "diff-tree" in c["args"]
    ]
    assert reads and all("--no-renames" in args for args in reads), (
        "git is asked for no rename detection, so no setting and no threshold can decide"
    )


def test_dwn1_17_a_submodule_whose_commit_moved_is_listed_whatever_the_repo_s_ignore_setting_says(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    for setting in ("all", "dirty", "untracked", "none"):
        solo.config("submodule.vendor/watched.ignore", setting)
        assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["walk"]["changed"] == []
    solo.sub_move("vendor/watched")
    for setting in ("all", "dirty", "untracked", "none"):
        solo.config("submodule.vendor/watched.ignore", setting)
        solo.config("diff.ignoreSubmodules", setting)
        got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
        assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"], setting
    (solo.root / ".gitmodules").write_text(
        (solo.root / ".gitmodules").read_text() + "\tignore = all\n"
    )
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"] and unmatched(
        got, "solo"
    ) == {".gitmodules"}


def test_dwn1_17_a_change_under_a_declared_folder_changes_that_node_and_a_file_deleted_there_too(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    solo.write("services/svc/app.py", "app = 1\n")
    solo.write("agent/keep.py", "k\n")
    solo.commit("more")
    solo.settle()
    solo.delete("services/svc/app.py")
    answer = b.ask(b.tree(), setup=solo.root / "poisson.toml")
    assert [c.node for c in answer.walk.changed] == ["service:svc"]
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        touches={"solo": ["services/svc/app.py"]},
        home="solo",
        home_from="agent_repo",
        looked={"solo": solo.id("more")},
    )


# --- DWN1.18, DWN1.43 ------------------------------------------------------------------------------


def test_dwn1_18_43_since_names_a_commit_of_the_home_checkout_only_and_every_other_repo_is_compared_from_its_own_head(
    world: r.World,
) -> None:
    built = world.recipe("trio")
    app, pricing, booking = built["app"], built["pricing-service"], built["booking-service"]
    repos = {"pricing-service": pricing.root, "booking-service": booking.root}
    assert app.lower("base") == {"docs/a.md", "docs/b.md", "docs/c.md", "docs/new.md"}
    for name in (app.id("base"), app.id("base")[:10], "HEAD~1", "HEAD^", "main~1"):
        answer = b.ask(b.tree(name), setup=app.root / "poisson.toml", home="app", repos=repos)
        got = b.doc(answer)
        assert unmatched(got, "app") == app.lower("base"), name
        assert unmatched(got, "pricing-service") == {"README.md"}, (
            "another repo was compared from the commit `since` names"
        )
        assert unmatched(got, "booking-service") == set()
        assert got["asked"]["since"] == app.id("base")
        assert {e["repo"]: e["compared_from"] for e in got["asked"]["repos"]} == {
            "app": app.id("base"),
            "pricing-service": pricing.id("next"),
            "booking-service": booking.id("next"),
        }
        assert D().to_json(answer) == ref.envelope(
            ask="working_tree",
            setup=TRIO,
            touches={"app": app.lower("base"), "pricing-service": pricing.lower()},
            home="app",
            home_from="home",
            known=list(repos),
            since=app.id("base"),
            looked={
                "app": app.id("base"),
                "pricing-service": pricing.id("next"),
                "booking-service": booking.id("next"),
            },
        )
    head = b.doc(b.ask(b.tree("HEAD"), setup=app.root / "poisson.toml", home="app", repos=repos))
    none = b.doc(b.ask(b.tree(), setup=app.root / "poisson.toml", home="app", repos=repos))
    assert head["asked"]["since"] == app.id("next") and none["asked"]["since"] is None
    assert head["walk"] == none["walk"] and unmatched(none, "app") == app.lower()


def test_dwn1_43_a_since_that_only_another_repo_could_resolve_is_unknown(world: r.World) -> None:
    built = world.recipe("trio")
    app, pricing = built["app"], built["pricing-service"]
    world.git(pricing.root, "tag", "only-in-pricing")
    for name in ("only-in-pricing", pricing.id("base"), "no-such-name", "0" * 40):
        with pytest.raises(D().RepoError) as caught:
            b.ask(
                b.tree(name),
                setup=app.root / "poisson.toml",
                home="app",
                repos={"pricing-service": pricing.root},
            )
        assert caught.value.reason == "rev_unknown"


def test_dwn1_18_with_no_commit_every_path_in_the_index_and_every_untracked_path_not_ignored_is_changed(
    world: r.World,
) -> None:
    built = world.recipe("trio")
    app, unborn = built["app"], built["unborn"]
    answer = b.ask(
        b.tree(),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": unborn.root},
    )
    got = b.doc(answer)
    assert unmatched(got, "pricing-service") == {"staged.md", "untracked.md", ".gitignore"} and {
        c["node"] for c in got["walk"]["changed"]
    } == {"service:pricing"}
    assert {e["repo"]: (e["looked_at"], e["compared_from"]) for e in got["asked"]["repos"]}[
        "pricing-service"
    ] == (True, None)
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=TRIO,
        touches={
            "app": app.lower(),
            "pricing-service": ["svc/app.py", "staged.md", "untracked.md", ".gitignore"],
        },
        home="app",
        home_from="home",
        known=["pricing-service"],
        looked={"app": app.id("next"), "pricing-service": None},
    )


def test_dwn1_18_a_home_checkout_with_no_commit_is_answered_and_its_declaration_reads_as_changed(
    world: r.World,
) -> None:
    home = world.new("home")
    home.setup("more/solo.toml")
    home.write("agent/main.py", "1\n")
    home.stage("agent/main.py")
    home.write("docs/x.md", "x\n")
    answer = b.ask(b.tree(), setup=home.root / "poisson.toml")
    got = b.doc(answer)
    assert (
        unmatched(got, "solo") == {"docs/x.md", "poisson.toml"}
        and got["asked"]["repos"][0]["compared_from"] is None
    )
    assert got["walk"]["input"]["declaration_changed"] is True
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        touches={"solo": ["agent/main.py", "docs/x.md", "poisson.toml"]},
        home="solo",
        home_from="agent_repo",
        looked={"solo": None},
        declaration_changed=True,
    )


def test_dwn1_17_declaration_changed_is_true_exactly_when_the_depends_tables_on_disk_differ_from_the_commit_s(
    world: r.World,
) -> None:
    built = world.recipe("trio")
    app = built["app"]
    setup = app.root / "poisson.toml"

    def changed(since: str | None = None) -> bool:
        return b.ask(b.tree(since), setup=setup, home="app").walk.input.declaration_changed

    assert changed() is False
    setup.write_text(TRIO + "\n# a comment, and a table DWN1 does not read\n[notes]\nx = 1\n")
    assert changed() is False, "a change outside [depends] is not a change of the declaration"
    setup.write_text(b.text("more/trio-head.toml"))
    answer = b.ask(b.tree(), setup=setup, home="app")
    assert answer.walk.input.declaration_changed is True
    assert answer.map == ref.setup_map(b.text("more/trio-head.toml"), home="app"), (
        "the map is built from the file on disk"
    )
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=b.text("more/trio-head.toml"),
        touches={"app": app.lower()},
        home="app",
        home_from="home",
        looked={"app": app.id("next")},
        declaration_changed=True,
    )
    app.commit("declared")
    app.settle()
    assert changed() is False and changed("HEAD~1") is True


# --- DWN1.44, DWN1.39 ------------------------------------------------------------------------------


def test_dwn1_44_a_working_tree_ask_is_refused_when_the_home_checkout_has_no_name_whatever_else_is_known(
    world: r.World,
) -> None:
    built = world.recipe("trio")
    app, pricing, booking = built["app"], built["pricing-service"], built["booking-service"]
    world.clear_calls()
    for repos in (
        {},
        {"pricing-service": pricing.root},
        {"pricing-service": pricing.root, "booking-service": booking.root},
    ):
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.tree(), setup=app.root / "poisson.toml", repos=repos)
        assert caught.value.reason == "repo_unknown"
    assert [c for c in world.calls() if r.which_command(c) not in ("G1",)] == [], (
        "the other repos were read though the home checkout has no name"
    )


def test_worked_example_17_today_s_form_with_nothing_given_is_refused(world: r.World) -> None:
    home = world.build(
        "cs-agents",
        [
            ["setup", "today/one-dependency.toml"],
            ["write", "python-backend/airline/tools.py", "x\n"],
            ["commit", "base"],
            ["settle"],
            ["write", "python-backend/airline/tools.py", "y\n"],
        ],
    )
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(), setup=home.root / "poisson.toml")
    assert caught.value.reason == "repo_unknown"
    named = b.doc(b.ask(b.tree(), setup=home.root / "poisson.toml", home="cs-agents"))
    assert (
        named["walk"]["input"]["unmatched_paths"] == ["cs-agents:python-backend/airline/tools.py"]
        and named["walk"]["connected"] is False
    )
    assert named["counts"]["unmatched_no_node"] == 1 and named["counts"]["unmatched_paths"] == 1
    assert [
        (e["repo"], e["holds_node"], e["looked_at"], e["reason"]) for e in named["asked"]["repos"]
    ] == [("cs-agents", False, True, None), ("pricing-service", True, False, "not_known")]


def test_dwn1_38_unmatched_no_node_is_counted_for_a_working_tree_and_a_pull_request_ask_alike(
    world: r.World,
) -> None:
    home = world.build(
        "cs-agents",
        [
            ["setup", "today/one-dependency.toml"],
            ["write", "python-backend/airline/tools.py", "x\n"],
            ["commit", "base"],
            ["write", "python-backend/airline/agents.py", "a\n"],
            ["write", "python-backend/airline/tools.py", "y\n"],
            ["commit", "next"],
            ["settle"],
            ["write", "python-backend/airline/tools.py", "z\n"],
            ["write", "notes.md", "n\n"],
        ],
    )
    pricing = world.build(
        "pricing-service",
        [
            ["write", "app/pricing.py", "1\n"],
            ["commit", "base"],
            ["settle"],
            ["write", "app/pricing.py", "2\n"],
        ],
    )
    kw = {
        "setup": home.root / "poisson.toml",
        "home": "cs-agents",
        "repos": {"pricing-service": pricing.root},
    }
    tree = b.doc(b.ask(b.tree(), **kw))
    assert (
        tree["counts"]["unmatched_paths"] == 2
        and tree["counts"]["unmatched_no_node"] == 2
        and tree["walk"]["connected"] is True
    )
    assert [(e["repo"], e["holds_node"]) for e in tree["asked"]["repos"]] == [
        ("cs-agents", False),
        ("pricing-service", True),
    ]
    pull = b.doc(b.ask(b.pull(base="HEAD~1", head="HEAD"), **kw))
    assert pull["walk"]["input"]["unmatched_paths"] == [
        "cs-agents:python-backend/airline/agents.py",
        "cs-agents:python-backend/airline/tools.py",
    ]
    assert (
        pull["counts"]["unmatched_paths"] == 2
        and pull["counts"]["unmatched_no_node"] == 2
        and pull["walk"]["connected"] is False
    )
    for got in (tree, pull):
        holders = {n["repo"] for n in got["map"]["nodes"] if n.get("repo")}
        assert got["counts"]["unmatched_no_node"] == sum(
            1 for p in got["walk"]["input"]["unmatched_paths"] if p.split(":", 1)[0] not in holders
        )


def test_dwn1_44_a_home_checkout_that_is_not_a_git_checkout_is_refused(
    world: r.World, tmp_path: Path
) -> None:
    probe = tmp_path
    while probe != probe.parent:
        if (probe / ".git").exists():
            pytest.skip("the temporary folder is inside a checkout")
        probe = probe.parent
    plain = tmp_path / "plain"
    b.place_setup(plain, "more/solo.toml")
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(), setup=plain / "poisson.toml")
    assert caught.value.reason == "not_a_checkout"
    fake = b.checkout(tmp_path / "fake", "more/solo.toml")
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(), setup=fake / "poisson.toml")
    assert caught.value.reason == "not_a_checkout"
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(base="main"), setup=fake / "poisson.toml")
    assert caught.value.reason == "not_a_checkout"


def test_dwn1_44_21_another_known_repo_that_is_not_a_git_checkout_or_is_not_known_is_listed_and_nothing_is_raised(
    world: r.World, tmp_path: Path
) -> None:
    app = world.recipe("trio")["app"]
    folder = tmp_path / "just-a-folder"
    (folder / "svc").mkdir(parents=True)
    (folder / "svc" / "app.py").write_text("changed, and git cannot say so\n")
    answer = b.ask(
        b.tree(),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": folder, "unrelated": b.checkout(tmp_path / "fake")},
    )
    got = b.doc(answer)
    assert [
        (e["repo"], e["declared"], e["known"], e["looked_at"], e["reason"])
        for e in got["asked"]["repos"]
    ] == [
        ("app", True, True, True, None),
        ("booking-service", True, False, False, "not_known"),
        ("pricing-service", True, True, False, "not_a_checkout"),
        ("unrelated", False, True, False, "not_a_checkout"),
    ]
    assert unmatched(got, "pricing-service") == set() and got["walk"]["changed"] == []
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=TRIO,
        touches={"app": app.lower()},
        home="app",
        home_from="home",
        known=["pricing-service", "unrelated"],
        looked={"app": app.id("next")},
        not_looked={"pricing-service": "not_a_checkout", "unrelated": "not_a_checkout"},
    )
    assert got["counts"]["repos"] == {"declared": 3, "known": 3, "looked_at": 1, "holds_node": 3}


def test_worked_example_13_declared_repos_that_are_not_on_this_machine_are_listed_not_known(
    world: r.World,
) -> None:
    home = world.build(
        "platform",
        [
            ["setup", "platform/poisson.toml"],
            ["write", "services/rates/app.py", "1\n"],
            ["commit", "base"],
            ["settle"],
            ["write", "services/rates/app.py", "2\n"],
        ],
    )
    got = b.doc(b.ask(b.tree(), setup=home.root / "poisson.toml", home="platform"))
    assert [(e["repo"], e["looked_at"], e["reason"]) for e in got["asked"]["repos"]] == [
        ("auth-lib", False, "not_known"),
        ("orders-service", False, "not_known"),
        ("platform", True, None),
    ]
    assert [c["node"] for c in got["walk"]["changed"]] == ["service:rates"]


def test_dwn1_39_a_folder_inside_a_larger_repository_is_not_read_with_git_and_gives_no_path(
    world: r.World,
) -> None:
    built = world.recipe("mono")
    app, mono = built["app"], built["mono"]
    assert mono.lower() == {
        "pricing/svc/app.py",
        "booking/notes.md",
        "pricing/new.md",
        "booking/new.md",
    }
    world.clear_calls()
    answer = b.ask(
        b.tree(),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": mono.root / "pricing", "booking-service": mono.root / "booking"},
    )
    got = b.doc(answer)
    assert (
        got["walk"]["input"]["unmatched_paths"] == []
        and got["walk"]["changed"] == []
        and got["walk"]["input"]["items"] == []
    )
    assert {
        e["repo"]: (e["known"], e["looked_at"], e["reason"]) for e in got["asked"]["repos"]
    } == {
        "app": (True, True, None),
        "pricing-service": (True, False, "not_a_checkout"),
        "booking-service": (True, False, "not_a_checkout"),
    }
    inside = [c for c in world.calls() if os.path.realpath(c["cwd"]).startswith(str(mono.root))]
    assert {r.which_command(c) for c in inside} <= {"G2"}, (
        "a folder inside a larger work tree was read with git"
    )
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=TRIO,
        home="app",
        home_from="home",
        known=["pricing-service", "booking-service"],
        looked={"app": app.id("base")},
        not_looked={"pricing-service": "not_a_checkout", "booking-service": "not_a_checkout"},
    )
    assert world.marks() == []


def test_dwn1_39_a_files_ask_places_files_under_such_a_root_exactly_as_under_any_other(
    world: r.World,
) -> None:
    built = world.recipe("mono")
    app, mono = built["app"], built["mono"]
    repos = {"pricing-service": mono.root / "pricing", "booking-service": mono.root / "booking"}
    world.clear_calls()
    answer = b.ask(
        b.files(
            mono.root / "pricing/svc/app.py",
            mono.root / "booking/notes.md",
            mono.root / "pricing/new.md",
            mono.root / "README.md",
        ),
        setup=app.root / "poisson.toml",
        home="app",
        repos=repos,
    )
    assert world.calls() == []
    assert D().to_json(answer) == ref.envelope(
        ask="files",
        setup=TRIO,
        touches={"pricing-service": ["svc/app.py", "new.md"], "booking-service": ["notes.md"]},
        files=(4, 3, [3]),
        home="app",
        home_from="home",
        known=list(repos),
    )


def test_dwn1_39_when_the_setup_file_sits_in_that_same_repository_the_mapped_folders_nest_in_the_home_checkout_and_are_refused(
    world: r.World,
) -> None:
    mono = world.recipe("mono")["mono"]
    b.place_setup(mono.root / "pricing", "more/trio.toml")
    with pytest.raises(ValueError):
        b.ask(
            b.tree(),
            setup=mono.root / "pricing" / "poisson.toml",
            home="app",
            repos={
                "pricing-service": mono.root / "pricing",
                "booking-service": mono.root / "booking",
            },
        )
    with pytest.raises(ValueError):
        b.ask(
            b.files(mono.root / "pricing" / "svc" / "app.py"),
            setup=mono.root / "pricing" / "poisson.toml",
            repos={"app": mono.root, "pricing-service": mono.root / "pricing"},
        )
    answer = b.ask(b.tree(), setup=mono.root / "pricing" / "poisson.toml", home="app")
    assert unmatched(b.doc(answer), "app") == mono.lower() | {"pricing/poisson.toml"}, (
        "the home checkout is the repository's top, and its paths are from the top"
    )


def test_dwn1_39_a_home_checkout_whose_root_is_not_the_top_of_a_work_tree_is_refused_and_the_larger_repository_is_not_read(
    world: r.World,
) -> None:
    mono = world.recipe("mono")["mono"]
    inner = mono.root / "pricing"
    (inner / ".git").mkdir()
    b.place_setup(inner, "more/solo.toml")
    world.clear_calls()
    for what in (b.tree(), b.pull(base="HEAD")):
        with pytest.raises(D().RepoError) as caught:
            b.ask(what, setup=inner / "poisson.toml")
        assert caught.value.reason == "not_a_checkout"
    assert {r.which_command(c) for c in world.calls()} <= {"G1", "G2"} and world.marks() == []
    placed = b.doc(
        b.ask(
            b.files(inner / "svc" / "app.py", inner / "services" / "svc" / "x.py"),
            setup=inner / "poisson.toml",
        )
    )
    assert placed["walk"]["input"]["unmatched_paths"] == ["solo:svc/app.py"] and [
        c["node"] for c in placed["walk"]["changed"]
    ] == ["service:svc"]


def test_dwn1_50_with_a_map_file_a_working_tree_ask_reads_the_roots_of_repos_only_and_with_none_is_refused(
    world: r.World, tmp_path: Path
) -> None:
    home = world.build(
        "platform",
        [
            ["setup", "platform/poisson.toml"],
            ["write", "services/rates/app.py", "1\n"],
            ["write", "Makefile", "m\n"],
            ["commit", "base"],
            ["settle"],
            ["write", "services/rates/app.py", "2\n"],
            ["write", "Makefile", "m2\n"],
        ],
    )
    stored = tmp_path / "stored.json"
    stored.write_text(b.stored_map())
    answer = b.ask(b.tree(), map_file=stored, repos={"platform": home.root})
    got = b.doc(answer)
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        map_text=b.stored_map(),
        touches={"platform": ["services/rates/app.py", "Makefile"]},
        known=["platform"],
        looked={"platform": home.id("base")},
    )
    assert (
        got["asked"]["declaration_from"] == "map_file"
        and got["walk"]["input"]["declaration_changed"] is False
        and got["asked"]["home"] is None
    )
    assert {e["repo"]: e["reason"] for e in got["asked"]["repos"]} == {
        "platform": None,
        "orders-service": "not_known",
        "auth-lib": "not_known",
    }
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.tree(), map_file=stored)
    assert caught.value.reason == "repo_unknown"


# --- DWN1.53: the run layer's own files are never a change ----------------------------------------


def test_dwn1_53_a_working_tree_ask_never_lists_the_layer_its_ignore_file_or_its_folder(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    layer = solo.root / ".poisson" / "upstream" / "layer.json"
    from datetime import UTC, datetime

    runs = [
        D().LayerRun(
            scenario="alpha", at=datetime(2026, 11, 12, 11, tzinfo=UTC), tools=("t_svc",), count=40
        )
    ]
    D().write_layer(str(layer), system="solo", environment="local", core_changed_at=None, runs=runs)
    (layer.parent / f".{layer.name}.999.tmp").write_text("a writer's temporary file, left behind\n")
    answer = b.ask(b.tree(), setup=solo.root / "poisson.toml", layer=layer)
    got = b.doc(answer)
    assert (
        got["walk"]["input"]["unmatched_paths"] == []
        and got["walk"]["changed"] == []
        and got["counts"]["changed"] == 0
    )
    assert got["layer"]["state"] == "read" and got["layer"]["runs"] == 40
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        home="solo",
        home_from="agent_repo",
        looked={"solo": solo.id("base")},
        layer=layer.read_text(),
    )
    D().write_layer(
        str(layer), system="solo", environment="local", core_changed_at=None, runs=runs * 2
    )
    assert (
        b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml", layer=layer))["walk"]["input"][
            "unmatched_paths"
        ]
        == []
    )
    assert world.git(solo.root, "status", "--porcelain", "--ignored=no") == ""


# --- DWN1.55 ---------------------------------------------------------------------------------------


def test_dwn1_55_no_ask_opens_a_file_of_a_checkout_but_the_setup_file(
    world: r.World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every way this process can open a file refuses any path under the checkout but the setup
    file. Git is a program of its own and is not held by this; the next test is about git."""
    import builtins
    import io

    solo = world.recipe("solo")["solo"]
    setup = solo.root / "poisson.toml"
    asks = {
        "tree": b.tree(),
        "files": b.files(solo.root / "docs/a.md", solo.root / "agent/main.py", solo.root / "docs"),
        "node": b.node("svc"),
    }
    before = {k: D().to_json(b.ask(v, setup=setup)) for k, v in asks.items()}
    opened: list[str] = []

    def guard(real: Any) -> Any:
        def inner(file: Any, *a: Any, **k: Any) -> Any:
            if isinstance(file, (str, bytes, os.PathLike)):
                full = os.path.realpath(os.fsdecode(file))
                if full.startswith(str(solo.root) + os.sep) and full != str(setup):
                    opened.append(full)
                    raise PermissionError("no file of the checkout is opened in this test")
            return real(file, *a, **k)

        return inner

    monkeypatch.setattr(builtins, "open", guard(builtins.open))
    monkeypatch.setattr(io, "open", guard(io.open))
    monkeypatch.setattr(os, "open", guard(os.open))
    after = {k: D().to_json(b.ask(v, setup=setup)) for k, v in asks.items()}
    monkeypatch.undo()
    assert opened == [] and after == before


def test_dwn1_55_with_every_file_of_a_checkout_unreadable_a_tracked_file_is_listed_only_where_its_time_moved(
    world: r.World,
) -> None:
    """Git compares the bytes of a tracked file only where the file's time is not the one its
    index recorded, and lists one it cannot read. So with every file unreadable the files ask
    and the node ask answer as they did, and the working-tree ask finds the paths it found
    before together with the tracked files whose time moved, and no other path.

    Making a file unreadable moves its change time and its mode, which git's default settings
    read as a change (such a file may be listed). So the tracked files are made unreadable in
    a checkout told to trust neither; the untracked and ignored ones need no such setting."""
    if os.geteuid() == 0:
        pytest.skip("the superuser reads any file")
    solo = world.recipe("solo")["solo"]
    setup = solo.root / "poisson.toml"
    repos = [solo.root] + [
        solo.root / p
        for p in (
            "vendor/watched",
            "vendor/moved",
            "vendor/clean",
            "vendor/dirty",
            "vendor/new-inside",
            "vendor/deep-dirty",
        )
    ]
    for top in repos + [x / "deep" for x in repos[1:]]:
        world.git(top, "config", "core.trustctime", "false")
        world.git(top, "config", "core.fileMode", "false")
    asks = {
        "tree": b.tree(),
        "files": b.files(solo.root / "docs/a.md", solo.root / "agent/main.py"),
        "node": b.node("svc"),
    }
    before = {k: D().to_json(b.ask(v, setup=setup)) for k, v in asks.items()}
    moved = index.times_moved(world, solo.root)
    for top in repos[1:]:
        inside = index.times_moved(world, top) | index.times_moved(world, top / "deep")
        moved |= {str(top.relative_to(solo.root))} if inside else set()
    assert "docs/same.md" in moved, "a file saved again with the same bytes"
    locked = []
    for path in solo._work_files():
        if (
            path != setup
            and not path.is_symlink()
            and ".worktrees" not in path.parts
            and "vendored-clone" not in path.parts
            and path.name not in (".gitmodules", ".gitignore", ".gitattributes")
        ):
            os.chmod(path, 0)
            locked.append(path)
    try:
        after = {k: D().to_json(b.ask(v, setup=setup)) for k, v in asks.items()}
    finally:
        for path in locked:
            os.chmod(path, 0o644)
    assert len(locked) > 15
    assert after["files"] == before["files"] and after["node"] == before["node"]
    was, now = json.loads(before["tree"]), json.loads(after["tree"])
    assert unmatched(now, "solo") == unmatched(was, "solo") | {p for p in moved if not covered(p)}
    assert {c["node"] for c in now["walk"]["changed"]} == {
        c["node"] for c in was["walk"]["changed"]
    } | {covered(p) for p in moved if covered(p)}
    assert now["asked"] == was["asked"]


def test_dwn1_55_a_path_with_a_part_that_is_not_utf_8_is_in_the_walk_with_each_bad_byte_as_the_replacement_character(
    world: r.World,
) -> None:
    solo = world.recipe("names")["solo"]
    answer = b.ask(b.tree(), setup=solo.root / "poisson.toml")
    seen = unmatched(b.doc(answer), "solo")
    assert "docs/�.md" in seen and "docs/bad �( bytes.md" in seen, sorted(seen)
    assert (
        seen
        == solo.lower()
        == {
            "docs/�.md",
            "docs/bad �( bytes.md",
            "docs/with space.md",
            'docs/quote".md',
            "docs/line\nbreak.md",
            "docs/tab\there.md",
            "-rf",
            "docs/--name-only",
        }
    )
    text = D().to_json(answer)
    assert "docs/\\ufffd.md" in text and text.isascii() and D().from_json(text) == answer
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=SOLO,
        touches={"solo": seen},
        home="solo",
        home_from="agent_repo",
        looked={"solo": solo.id("base")},
    )


def test_dwn1_55_a_worktree_or_a_clone_inside_a_checkout_is_one_path_with_no_trailing_slash(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    solo.worktree(".worktrees/wt", "base")
    solo.clone_inside("third-party/vendored-clone", "leaf")
    (solo.root / ".worktrees" / "wt" / "docs" / "a.md").write_text("edited inside the worktree\n")
    (solo.root / "third-party" / "vendored-clone" / "leaf.py").write_text(
        "edited inside the clone\n"
    )
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert unmatched(got, "solo") == {".worktrees/wt", "third-party/vendored-clone"}
    assert not [p for p in got["walk"]["input"]["unmatched_paths"] if p.endswith("/")]


# --- DWN1.56 ---------------------------------------------------------------------------------------


def test_dwn1_56_a_submodule_holding_a_tracked_change_or_an_untracked_file_is_a_changed_path_to_any_depth(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["walk"]["changed"] == []
    solo.inside("vendor/watched", "ignore", "*.log")
    solo.inside("vendor/watched", "commit", "ignore logs")
    world.git(solo.root, "add", "vendor/watched")
    solo.commit("moved on")
    solo.settle()
    assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["walk"]["changed"] == []
    solo.subs["vendor/watched"].ignored_file("only.log")
    assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["walk"]["changed"] == [], (
        "an ignored file inside a submodule is not a change"
    )
    for step in (
        ["write", "lib.py", "lib = 2\n"],
        ["write", "new.txt", "untracked\n"],
        ["delete", "lib.py"],
        ["inside", "deep", "write", "leaf.py", "leaf = 9\n"],
        ["inside", "deep", "write", "deep-new.txt", "untracked two levels down\n"],
    ):
        world.git(solo.root / "vendor/watched", "checkout", "-q", "--", ".")
        world.git(solo.root / "vendor/watched" / "deep", "checkout", "-q", "--", ".")
        for stray in ("new.txt", "deep/deep-new.txt"):
            (solo.root / "vendor/watched" / stray).unlink(missing_ok=True)
        solo.settle()
        assert b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))["walk"]["changed"] == [], (
            step
        )
        solo.inside("vendor/watched", *step)
        got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
        assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"], step
        assert got["walk"]["input"]["unmatched_paths"] == [], (
            "a path inside a submodule was given as the superproject's"
        )


def test_dwn1_56_git_s_own_check_inside_a_submodule_is_never_asked_for(world: r.World) -> None:
    solo = world.recipe("solo")["solo"]
    world.clear_calls()
    b.ask(b.tree(), setup=solo.root / "poisson.toml")
    calls = world.calls()
    inside = [c for c in calls if os.path.realpath(c["cwd"]) != str(solo.root)]
    assert inside, "nothing was run inside a submodule"
    assert {os.path.realpath(c["cwd"]) for c in inside} >= {
        str(solo.root / p)
        for p in ("vendor/dirty", "vendor/deep-dirty", "vendor/deep-dirty/deep", "vendor/clean")
    }
    for call in calls:
        rest = call["args"][4:]
        assert rest[:1] not in (["status"], ["submodule"], ["diff"], ["diff-files"]), rest
        if rest[:1] == ["diff-index"]:
            assert "--ignore-submodules=dirty" in rest and not [
                a
                for a in rest
                if a.startswith("--ignore-submodules") and a != "--ignore-submodules=dirty"
            ]
            assert "--submodule" not in " ".join(rest)
    assert world.marks() == []


def test_dwn1_56_a_submodule_that_cannot_be_looked_into_has_its_path_counted_as_changed_and_the_call_does_not_fail(
    world: r.World,
) -> None:
    solo = world.recipe("clean")["solo"]
    solo.sub_unreadable("vendor/watched")
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert [c["node"] for c in got["walk"]["changed"]] == ["shared:vendored"]


def test_dwn1_56_a_submodule_that_is_not_checked_out_has_nothing_to_differ(world: r.World) -> None:
    solo = world.recipe("clean")["solo"]
    world.git(solo.root, "submodule", "deinit", "-q", "-f", "vendor/watched")
    assert not (solo.root / "vendor" / "watched" / ".git").exists()
    got = b.doc(b.ask(b.tree(), setup=solo.root / "poisson.toml"))
    assert got["walk"]["changed"] == [] and got["walk"]["input"]["unmatched_paths"] == []


def test_worked_example_8_one_edit_in_a_service_s_checkout_with_all_three_repos_mapped(
    world: r.World,
) -> None:
    built = {
        name: world.build(
            name,
            [
                ["write", "app/pricing.py", "1\n"],
                ["write", "README.md", "r\n"],
                ["commit", "base"],
                ["settle"],
            ],
        )
        for name in ("pricing-service", "booking-service")
    }
    home = world.build(
        "cs-agents",
        [
            ["setup", "demo/poisson.toml"],
            ["write", "python-backend/airline/tools.py", "1\n"],
            ["commit", "base"],
            ["settle"],
        ],
    )
    built["pricing-service"].write("app/pricing.py", "2\n")
    answer = b.ask(
        b.tree(),
        setup=home.root / "poisson.toml",
        repos={"cs-agents": home.root, **{n: x.root for n, x in built.items()}},
    )
    got = b.doc(answer)
    assert [c["node"] for c in got["walk"]["changed"]] == ["service:pricing"] and got["counts"][
        "repos"
    ]["looked_at"] == 3
    assert {s["scenario"]: (s["outcome"], s["reason"]) for s in got["walk"]["scenarios"]} == {
        "refund_request": ("unknown", "no_runs"),
        "flight_cancellation": ("unknown", "no_runs"),
    }
    assert D().to_json(answer) == ref.envelope(
        ask="working_tree",
        setup=b.text("demo/poisson.toml"),
        touches={"pricing-service": ["app/pricing.py"]},
        home="cs-agents",
        home_from="repos",
        known=["pricing-service", "booking-service"],
        looked={"cs-agents": home.id("base"), **{n: x.id("base") for n, x in built.items()}},
    )


# --- the run layer's default place is never a change ----------------------------------------------


def test_a_working_tree_whose_only_change_is_the_layer_at_poisson_graph_lists_no_path(
    world: r.World, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    solo = world.recipe("clean")["solo"]
    layer = solo.root / ".poisson" / "graph" / "layer.json"
    from datetime import UTC, datetime

    runs = [
        D().LayerRun(
            scenario="alpha", at=datetime(2026, 11, 12, 11, tzinfo=UTC), tools=("t_svc",), count=40
        )
    ]
    D().write_layer(str(layer), system="solo", environment="local", core_changed_at=None, runs=runs)
    import json

    monkeypatch.chdir(solo.root)
    capsys.readouterr()
    assert D().run(["--working-tree"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert (
        got["walk"]["input"]["unmatched_paths"] == []
        and got["walk"]["changed"] == []
        and got["counts"]["changed"] == 0
    )
    assert got["layer"]["state"] == "read" and got["layer"]["runs"] == 40, (
        "the command did not read the layer at its default place"
    )
    assert world.git(solo.root, "status", "--porcelain", "--ignored=no") == ""
