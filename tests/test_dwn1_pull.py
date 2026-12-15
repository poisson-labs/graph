"""The pull-request ask, from local git only. DWN1.19, 20, 42, and worked examples 14 and 19.

The changed paths are checked against a brute-force oracle over the parents the builder wrote
down as it made each commit: no git is asked what a merge base is.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D
from tests.support.dwn1_kit.repos import unmatched

TRIO, HEAD_SETUP = b.text("more/trio.toml"), b.text("more/trio-head.toml")
FULL = re.compile(r.FULL + r"\Z")
RAW = "docs/not-utf8�.md"


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> r.World:
    w = r.World(tmp_path / "world")
    w.record(monkeypatch)
    return w


@pytest.fixture
def built(world: r.World) -> dict[str, r.Repo]:
    return world.recipe("history")


def want(app: r.Repo, base: str, head: str, **kw: Any) -> str:
    bases, paths = app.pull_paths(app.id(base), app.id(head))
    args: dict[str, Any] = dict(
        ask="pull_request",
        setup=TRIO,
        touches={"app": paths},
        home="app",
        home_from="home",
        looked={"app": None},
        base=app.id(base),
        head=app.id(head),
        merge_bases=bases,
        base_from="given",
        declaration_from="head",
    )
    args.update(kw)
    return ref.envelope(**args)


def test_dwn1_19_the_paths_are_those_that_differ_between_the_merge_base_and_the_head(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    bases, paths = app.pull_paths(app.id("c2"), app.id("f2"))
    assert bases == [app.id("c1")]
    assert paths == {
        "agent/main.py",
        "notes/f.md",
        "docs/a.md",
        "docs/renamed.md",
        "docs/gone.md",
        RAW,
    }
    answer = b.ask(b.pull(base="main", head="feature"), setup=app.root / "poisson.toml", home="app")
    got = b.doc(answer)
    assert D().to_json(answer) == want(app, "c2", "f2")
    assert unmatched(got, "app") == paths - {"agent/main.py"} and [
        c["node"] for c in got["walk"]["changed"]
    ] == ["agent:trio"]
    assert "docs/main-only.md" not in unmatched(got, "app"), (
        "the pull request was compared from the base, not from the merge base"
    )
    assert not unmatched(got, "app") & {"docs/keep.md", "docs/staged.md", "untracked.md"}, (
        "uncommitted changes are not part of a pull request"
    )
    asked = got["asked"]
    assert (asked["base"], asked["head"], asked["merge_bases"], asked["base_from"]) == (
        app.id("c2"),
        app.id("f2"),
        [app.id("c1")],
        "given",
    )
    assert (
        asked["since"] is None
        and asked["ask"] == "pull_request"
        and asked["door"] == "paths"
        and asked["declaration_from"] == "head"
    )
    assert [
        (e["repo"], e["looked_at"], e["reason"], e["compared_from"]) for e in asked["repos"]
    ] == [
        ("app", True, None, None),
        ("booking-service", False, "other_repo", None),
        ("pricing-service", False, "other_repo", None),
    ]


def test_dwn1_19_a_renamed_file_counts_at_both_paths_and_a_deleted_one_at_its_own(
    built: dict[str, r.Repo], world: r.World
) -> None:
    app = built["app"]
    for setting in ("true", "copies", "false"):
        world.git(app.root, "config", "diff.renames", setting)
        got = b.doc(
            b.ask(b.pull(base="main", head="feature"), setup=app.root / "poisson.toml", home="app")
        )
        assert {"docs/a.md", "docs/renamed.md", "docs/gone.md"} <= unmatched(got, "app"), setting


@pytest.mark.parametrize(
    "base,head",
    [
        ("c1", "f1"),
        ("c1", "f2"),
        ("c2", "f1"),
        ("f1", "f2"),
        ("f2", "f1"),
        ("f2", "c2"),
        ("c2", "c2"),
        ("x1", "y1"),
        ("c2", "x3"),
        ("y3", "f2"),
    ],
)
def test_dwn1_19_any_base_and_head_give_the_brute_force_oracle_s_paths(
    base: str, head: str, built: dict[str, r.Repo]
) -> None:
    app = built["app"]
    answer = b.ask(
        b.pull(base=app.id(base), head=app.id(head)), setup=app.root / "poisson.toml", home="app"
    )
    assert D().to_json(answer) == want(app, base, head)


def test_dwn1_19_with_several_merge_bases_the_paths_are_the_union_over_each(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    bases, paths = app.pull_paths(app.id("x3"), app.id("y3"))
    assert sorted(bases) == sorted([app.id("x1"), app.id("y1")]), (
        "the recipe's criss-cross has two merge bases"
    )
    one, other = app.between(app.id("x1"), app.id("y3")), app.between(app.id("y1"), app.id("y3"))
    assert one != other and paths == one | other and paths != one and paths != other
    answer = b.ask(b.pull(base="x", head="y"), setup=app.root / "poisson.toml", home="app")
    got = b.doc(answer)
    assert unmatched(got, "app") == paths and got["asked"]["merge_bases"] == sorted(bases)
    assert D().to_json(answer) == want(app, "x3", "y3")


def test_dwn1_19_a_submodule_whose_recorded_commit_differs_counts_at_its_path(
    built: dict[str, r.Repo],
) -> None:
    app, sub = built["app"], built["with-sub"]
    answer = b.ask(
        b.pull(repo="with-sub", base=sub.id("s1"), head=sub.id("s2")),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"with-sub": sub.root},
    )
    assert (
        unmatched(b.doc(answer), "with-sub")
        == {"b.md", "vendor/lib"}
        == sub.pull_paths(sub.id("s1"), sub.id("s2"))[1]
    )


def test_dwn1_19_for_a_pull_request_in_the_home_checkout_the_map_is_built_from_the_setup_file_at_head_never_from_the_file_on_disk(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    assert (app.root / "poisson.toml").read_text() == TRIO
    answer = b.ask(b.pull(base="main", head="decl"), setup=app.root / "poisson.toml", home="app")
    assert answer.map == ref.setup_map(HEAD_SETUP, home="app") and answer.map != ref.setup_map(
        TRIO, home="app"
    )
    assert D().to_json(answer) == want(app, "c2", "d1", setup=HEAD_SETUP, declaration_changed=True)
    assert (
        b.doc(answer)["asked"]["declaration_from"] == "head"
        and answer.walk.input.declaration_changed is True
    )
    (app.root / "poisson.toml").write_text(HEAD_SETUP)
    other = b.ask(b.pull(base="main", head="feature"), setup=app.root / "poisson.toml", home="app")
    assert other.map == ref.setup_map(TRIO, home="app"), (
        "the file on disk was walked, not the head's"
    )
    assert other.walk.input.declaration_changed is False and D().to_json(other) == want(
        app, "c2", "f2"
    )


def test_dwn1_19_declaration_changed_is_true_exactly_when_head_s_depends_tables_differ_from_a_merge_base_s(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    for base, head, changed in (
        ("c2", "d1", True),
        ("c1", "d1", True),
        ("d1", "d1", False),
        ("d1", "c2", False),
        ("c2", "f2", False),
        ("f2", "d1", True),
    ):
        answer = b.ask(
            b.pull(base=app.id(base), head=app.id(head)),
            setup=app.root / "poisson.toml",
            home="app",
        )
        assert answer.walk.input.declaration_changed is changed, (base, head)


def test_dwn1_19_the_files_on_disk_in_the_pull_request_s_repo_and_its_index_change_nothing(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    ask = lambda: D().to_json(
        b.ask(b.pull(base="main", head="feature"), setup=app.root / "poisson.toml", home="app")
    )  # noqa: E731
    first = ask()
    app.write("agent/main.py", "edited on disk\n")
    app.write("brand/new.md", "n\n")
    app.delete("docs/a.md")
    app.stage("agent/main.py")
    app.stage("docs/a.md")
    (app.root / "poisson.toml").write_text(TRIO + "\n# changed on disk only\n")
    assert ask() == first == want(app, "c2", "f2")


def test_dwn1_19_a_head_that_does_not_hold_the_setup_file_is_refused(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    with pytest.raises(D().SetupError) as caught:
        b.ask(b.pull(base="main", head="nosetup"), setup=app.root / "poisson.toml", home="app")
    assert caught.value.reason == "not_at_head"
    answer = b.ask(b.pull(base="nosetup", head="main"), setup=app.root / "poisson.toml", home="app")
    assert answer.walk.input.declaration_changed is False and D().to_json(answer) == want(
        app, "n1", "c2"
    )


def test_dwn1_19_a_setup_file_absent_at_the_merge_base_counts_as_no_tables(world: r.World) -> None:
    late = world.build(
        "app",
        [
            ["write", "agent/main.py", "1\n"],
            ["commit", "a"],
            ["branch", "adds"],
            ["checkout", "adds"],
            ["setup", "more/trio.toml"],
            ["commit", "b"],
        ],
    )
    answer = b.ask(b.pull(base="main", head="adds"), setup=late.root / "poisson.toml", home="app")
    assert answer.walk.input.declaration_changed is True and unmatched(b.doc(answer), "app") == {
        "poisson.toml"
    }


# --- DWN1.20 ---------------------------------------------------------------------------------------


def test_dwn1_20_with_no_base_named_the_base_is_the_remote_s_default_branch_as_the_clone_last_recorded_it(
    built: dict[str, r.Repo],
) -> None:
    app = built["app"]
    answer = b.ask(b.pull(head="feature"), setup=app.root / "poisson.toml", home="app")
    assert b.doc(answer)["asked"]["base_from"] == "default" and b.doc(answer)["asked"][
        "base"
    ] == app.id("c2")
    assert D().to_json(answer) == want(app, "c2", "f2", base_from="default")
    app.git("update-ref", "refs/remotes/origin/main", app.id("c1"))
    older = b.ask(b.pull(head="feature"), setup=app.root / "poisson.toml", home="app")
    assert D().to_json(older) == want(app, "c1", "f2", base_from="default"), (
        "a base recorded long ago is the base used"
    )


def test_dwn1_20_with_no_head_named_the_head_is_head(built: dict[str, r.Repo]) -> None:
    app = built["app"]
    answer = b.ask(b.pull(base="feature"), setup=app.root / "poisson.toml", home="app")
    assert D().to_json(answer) == want(app, "f2", "c2") and b.doc(answer)["asked"][
        "head"
    ] == app.id("c2")
    both = b.ask(b.pull(), setup=app.root / "poisson.toml", home="app")
    assert (
        D().to_json(both) == want(app, "c2", "c2", base_from="default") and both.walk.changed == ()
    )


def test_dwn1_20_with_no_base_named_and_no_default_recorded_the_ask_is_refused_and_main_is_never_guessed(
    built: dict[str, r.Repo], world: r.World
) -> None:
    app, sub = built["app"], built["with-sub"]
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.pull(repo="with-sub"),
            setup=app.root / "poisson.toml",
            home="app",
            repos={"with-sub": sub.root},
        )
    assert caught.value.reason == "base_unknown"
    app.git("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    assert world.git(app.root, "rev-parse", "main") == app.id("c2") and world.git(
        app.root, "rev-parse", "origin/main"
    ) == app.id("c2")
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(head="feature"), setup=app.root / "poisson.toml", home="app")
    assert caught.value.reason == "base_unknown"


@pytest.mark.parametrize(
    "ask",
    [
        {"base": "no-such-branch", "head": "feature"},
        {"base": "main", "head": "no-such-branch"},
        {"base": "0" * 40},
        {"head": "f" * 40},
        {"base": "main:poisson.toml"},
        {"base": "HEAD^{tree}"},
    ],
)
def test_dwn1_20_a_commit_that_cannot_be_resolved_is_rev_unknown(
    ask: dict[str, str], built: dict[str, r.Repo]
) -> None:
    app = built["app"]
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(**ask), setup=app.root / "poisson.toml", home="app")
    assert caught.value.reason == "rev_unknown"


def test_dwn1_20_no_merge_base_is_refused_for_unrelated_histories_and_for_a_shallow_clone_that_lacks_the_history(
    built: dict[str, r.Repo], world: r.World
) -> None:
    app = built["app"]
    assert app.merge_bases(app.id("c2"), app.id("i1")) == []
    with pytest.raises(D().RepoError) as caught:
        b.ask(b.pull(base="main", head="island"), setup=app.root / "poisson.toml", home="app")
    assert caught.value.reason == "no_merge_base"
    shallow = world.clone("shallow", app, "--depth", "1", "--no-single-branch")
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.pull(base="origin/main", head="origin/feature"),
            setup=shallow.root / "poisson.toml",
            home="app",
        )
    assert caught.value.reason == "no_merge_base"
    deeper = world.clone("deeper", app, "--depth", "4", "--no-single-branch")
    answer = b.ask(
        b.pull(base="origin/main", head="origin/feature"),
        setup=deeper.root / "poisson.toml",
        home="app",
    )
    assert D().to_json(answer) == want(app, "c2", "f2"), (
        "a shallow clone that holds the merge base answers like a full one"
    )


def test_dwn1_20_a_pull_request_ask_needs_a_known_repo_with_a_name(
    built: dict[str, r.Repo],
) -> None:
    app, pricing = built["app"], built["pricing-service"]
    for kw in ({}, {"repos": {"pricing-service": pricing.root}}):
        with pytest.raises(D().RepoError) as caught:
            b.ask(b.pull(base="main", head="feature"), setup=app.root / "poisson.toml", **kw)
        assert caught.value.reason == "repo_unknown"
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.pull(repo="booking-service", base="main"),
            setup=app.root / "poisson.toml",
            home="app",
            repos={"pricing-service": pricing.root},
        )
    assert caught.value.reason == "repo_unknown"


# --- DWN1.42 ---------------------------------------------------------------------------------------


def test_dwn1_42_a_pull_request_in_another_repo_is_walked_on_the_setup_file_on_disk_and_that_repo_s_own_is_never_read(
    built: dict[str, r.Repo], world: r.World
) -> None:
    app, pricing = built["app"], built["pricing-service"]
    assert world.git(pricing.root, "show", "change:poisson.toml").strip() == HEAD_SETUP.strip()
    assert "somebody-else" in world.git(pricing.root, "show", "main:poisson.toml")
    world.clear_calls()
    answer = b.ask(
        b.pull(repo="pricing-service", head="change"),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": pricing.root},
    )
    got = b.doc(answer)
    bases, paths = pricing.pull_paths(pricing.id("p1"), pricing.id("p3"))
    assert paths == {"svc/app.py", "docs/p.md", "poisson.toml"} and bases == [pricing.id("p1")]
    assert D().to_json(answer) == ref.envelope(
        ask="pull_request",
        setup=TRIO,
        touches={"pricing-service": paths},
        home="app",
        home_from="home",
        known=["pricing-service"],
        looked={"pricing-service": None},
        base=pricing.id("p1"),
        head=pricing.id("p3"),
        merge_bases=bases,
        base_from="default",
        declaration_from="file",
        declaration_changed=False,
    )
    assert (
        got["asked"]["declaration_from"] == "file"
        and got["walk"]["input"]["declaration_changed"] is False
    )
    assert answer.map == ref.setup_map(TRIO, home="app") and got["map"]["system"] == "trio"
    assert [c["node"] for c in got["walk"]["changed"]] == ["service:pricing"]
    assert [(e["repo"], e["looked_at"], e["reason"]) for e in got["asked"]["repos"]] == [
        ("app", False, "other_repo"),
        ("booking-service", False, "other_repo"),
        ("pricing-service", True, None),
    ]
    kinds = [r.which_command(c) for c in world.calls()]
    assert "G11" not in kinds and "G12" not in kinds, (
        "a file named like the setup file was read from the other repo"
    )
    assert not [
        c
        for c in world.calls()
        if os.path.realpath(c["cwd"]) == str(app.root) and r.which_command(c) not in ("G1",)
    ], "the home checkout was read for another repo's pull request"


def test_dwn1_42_the_setup_file_on_disk_is_the_one_walked_even_when_uncommitted(
    built: dict[str, r.Repo],
) -> None:
    app, pricing = built["app"], built["pricing-service"]
    (app.root / "poisson.toml").write_text(HEAD_SETUP)
    answer = b.ask(
        b.pull(repo="pricing-service", base="main", head="change"),
        setup=app.root / "poisson.toml",
        home="app",
        repos={"pricing-service": pricing.root},
    )
    assert (
        answer.map == ref.setup_map(HEAD_SETUP, home="app")
        and answer.walk.input.declaration_changed is False
    )
    assert b.doc(answer)["asked"]["declaration_from"] == "file"


# --- DWN1.29, for the asks that read git -------------------------------------------------------------


def test_dwn1_29_every_commit_id_in_the_envelope_is_a_full_id_and_no_ref_s_name_is_written(
    world: r.World,
) -> None:
    app = world.build(
        "app",
        [
            ["setup", "more/trio.toml"],
            ["write", "notes/a.md", "a\n"],
            ["commit", "zero"],
            ["branch", "MARKED-BRANCH-9d1e"],
            ["write", "notes/b.md", "b\n"],
            ["commit", "one"],
            ["origin_head", "one"],
            ["checkout", "MARKED-BRANCH-9d1e"],
            ["write", "notes/c.md", "c\n"],
            ["commit", "MARKED PROMPT 4b2f in a commit message"],
            ["checkout", "main"],
            ["settle"],
            ["write", "notes/d.md", "d\n"],
        ],
    )
    world.git(
        app.root, "remote", "add", "origin", "https://MARKEDKEY5c3a9f@example.invalid/acme/app.git"
    )
    world.git(app.root, "tag", "MARKED-TAG-77aa", app.id("zero"))
    asks = [
        b.pull(base="main", head="MARKED-BRANCH-9d1e"),
        b.pull(head="MARKED-BRANCH-9d1e"),
        b.pull(base="MARKED-TAG-77aa"),
        b.pull(base=app.id("zero")[:12], head="HEAD"),
        b.tree(),
        b.tree("MARKED-TAG-77aa"),
        b.tree("HEAD~1"),
        b.tree("main"),
    ]
    for what in asks:
        answer = b.ask(what, setup=app.root / "poisson.toml", home="app")
        text, got = D().to_json(answer), b.doc(answer)
        for piece in (
            "MARKED-BRANCH-9d1e",
            "MARKED PROMPT 4b2f",
            "MARKEDKEY5c3a9f",
            "MARKED-TAG-77aa",
            "example.invalid",
            "refs/",
            "origin/",
            str(app.root),
            str(world.base),
        ):
            assert piece not in text, piece
        asked = got["asked"]
        ids = (
            [asked[k] for k in ("since", "base", "head") if asked[k] is not None]
            + (asked["merge_bases"] or [])
            + [e["compared_from"] for e in asked["repos"] if e["compared_from"]]
        )
        assert ids and all(FULL.match(i) for i in ids), ids
        assert D().from_json(text) == answer
