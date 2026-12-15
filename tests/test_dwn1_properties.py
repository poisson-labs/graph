"""The properties over generated inputs.

- Generated declarations and run records, from GR1's own strategies (`tests/map_strategies.py`),
  written out as setup files and run layers, with generated asks: the answer is the reference's
  envelope, whose walk is GR1's `walk` called directly (DWN1.1, 6, 8, 24, 26, 27).
- Generated repositories with random edits: the working-tree ask's paths lie between the
  directory-comparison oracle's two sets (DWN1.17).
- Generated histories with branches and merges: the pull-request ask's paths are the brute-force
  merge-base oracle's (DWN1.19).

The examples are derandomised by the suite's own profile (`tests/conftest.py`).
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests import map_strategies as gen
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D
from tests.support.dwn1_kit.repos import covered

SOLO = b.text("more/solo.toml")
QUIET = [
    HealthCheck.too_slow,
    HealthCheck.filter_too_much,
    HealthCheck.function_scoped_fixture,
    HealthCheck.data_too_large,
]


def pair_ok(path: str) -> bool:
    return (
        bool(path)
        and not path.startswith("/")
        and not [p for p in path.split("/") if p in ("", ".", "..")]
    )


@settings(max_examples=80, deadline=None, suppress_health_check=QUIET)
@given(world=gen.worlds(max_tables=10, max_runs=120), data=st.data())
def test_dwn1_01_on_generated_declarations_run_layers_and_asks_the_answer_is_gr1_s_walk_in_the_reference_s_envelope(
    world: dict[str, Any], data: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    args = world["args"]
    text = b.toml(
        {"system": args["system"], "depends": args["depends"], "scenarios": args["scenarios"]}
    )
    parsed = ref.setup_parts(text)
    assert parsed == (
        args["system"],
        json.loads(json.dumps(args["depends"])),
        list(args["scenarios"]),
    ), "the kit's TOML writer lost something"
    base = tmp_path_factory.mktemp("generated")
    home_root = b.checkout(base / "home")
    setup = home_root / "poisson.toml"
    setup.write_text(text)
    declared = ref.declared_repos(parsed[1])
    given_home = data.draw(st.sampled_from([None, "home-repo", *declared]))
    home, home_from = ref.home_of(parsed[1], repos_name=None, home=given_home)
    layer_text = None
    if world["runs"] and data.draw(st.booleans()):
        layer_text = ref.layer_text(
            system=args["system"],
            environment=args["environment"],
            core_changed_at=data.draw(st.sampled_from([None, world["core_changed_at"]])),
            runs=[{**run, "count": 1} for run in world["runs"]],
        )
        (base / "layer").mkdir()
        (base / "layer" / "layer.json").write_text(layer_text)
    kw: dict[str, Any] = {
        "setup": setup,
        "home": given_home,
        "environment": args["environment"],
        "as_of": args["as_of"],
        "min_runs": world["min_runs"],
        "layer": base / "layer" / "layer.json" if layer_text else None,
        "core_changed_at": data.draw(st.sampled_from([None, world["core_changed_at"]])),
    }
    same = {
        "setup": text,
        "home": home,
        "home_from": home_from,
        "environment": args["environment"],
        "as_of": args["as_of"],
        "min_runs": world["min_runs"],
        "layer": layer_text,
        "core_changed_at": kw["core_changed_at"],
    }
    names = sorted(
        {
            *parsed[1],
            *(n for t in parsed[1].values() for n in t.get("names", [])),
            *gen.raw_tools(args),
            *args["scenarios"],
            args["system"],
            "no-such-node",
        }
    )
    for name in data.draw(st.lists(st.sampled_from(names), min_size=1, max_size=3, unique=True)):
        kind = data.draw(st.sampled_from([None, None, "code_deploy", "model", "config"]))
        answer = b.ask(b.node(name, kind), **kw)
        want = ref.envelope(ask="node", name=name, change_kind=kind, parts=True, **same)
        assert (
            D().to_json(answer) == want["text"]
            and answer.walk == want["walk"]
            and answer.map == want["map"]
        )
        assert D().from_json(want["text"]) == answer
    pairs = sorted(
        {
            (t["repo"], p)
            for t in world["touches"]
            for p in [*t["paths"], *t["renamed_from"]]
            if pair_ok(p) and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", t["repo"])
        }
    )
    placed = (
        [f"docs/{i}.md" for i in range(data.draw(st.integers(0, 2)))] if home is not None else []
    )
    if pairs or placed:
        touches: dict[str, set[str]] = {}
        for repo, path in pairs:
            touches.setdefault(repo, set()).add(path)
        for path in placed:
            touches.setdefault(home, set()).add(path)
        stray = [base / "stray" / "x.py"] if data.draw(st.booleans()) else []
        on_disk = [home_root / p for p in placed] + stray
        answer = b.ask(b.files(*on_disk, pairs=pairs), **kw)
        want = ref.envelope(
            ask="files",
            touches=touches,
            files=(
                len(on_disk) + len(pairs),
                len(placed) + len(pairs),
                [len(placed)] if stray else [],
            ),
            pair_repos=[repo for repo, _ in pairs],
            parts=True,
            **same,
        )
        assert D().to_json(answer) == want["text"] and answer.walk == want["walk"]


FILES = [
    f"{folder}/{name}"
    for folder in ("docs", "docs/deep", "notes", "agent", "services/svc")
    for name in ("a.md", "b.md", "c.py")
]
EDITS = st.lists(
    st.tuples(
        st.sampled_from(
            [
                "edit",
                "edit-same-size",
                "delete",
                "rename",
                "new",
                "ignored",
                "same",
                "stage",
                "stage-then-undo",
            ]
        ),
        st.integers(0, len(FILES) - 1),
        st.integers(0, 99),
    ),
    max_size=10,
)


@settings(max_examples=30, deadline=None, suppress_health_check=QUIET)
@given(
    start=st.lists(st.sampled_from(FILES), min_size=3, max_size=10, unique=True),
    edits=EDITS,
    since=st.booleans(),
)
def test_dwn1_17_on_generated_repositories_with_random_edits_the_paths_lie_between_the_directory_oracle_s_two_sets(
    start: list[str], edits: list[Any], since: bool, tmp_path_factory: pytest.TempPathFactory
) -> None:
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
        moved = False
        for verb, which, salt in edits:
            path = FILES[which]
            there = (repo.root / path).is_file()
            if verb == "edit" and there:
                repo.write(path, f"edit {salt} of {path}, and longer than before\n")
            elif verb == "edit-same-size" and there:
                old = (repo.root / path).read_text()
                repo.write(path, old[:-2] + ("#\n" if not old.endswith("#\n") else "!\n"))
            elif verb == "delete" and there:
                repo.delete(path)
            elif verb == "rename" and there and not (repo.root / f"{path}.moved-{salt}").exists():
                repo.rename(path, f"{path}.moved-{salt}")
            elif verb == "new":
                repo.write(f"{path}.new-{salt}", "new\n")
            elif verb == "ignored":
                repo.ignored_file(f"{path}.{salt}.log")
            elif verb == "same" and there:
                repo.same(path)
                moved = True
            elif verb == "stage" and (there or path in repo.files[repo.head]):
                repo.stage(path)
                moved = True
            elif verb == "stage-then-undo" and there and path in repo.files[repo.head]:
                repo.write(path, f"staged {salt}\n")
                repo.stage(path)
                repo.write(path, repo.files[repo.head][path].decode())
                moved = True
        label = "base" if since else None
        lower, upper = repo.lower(label), repo.upper(label)
        answer = b.ask(b.tree("HEAD~1" if since else None), setup=repo.root / "poisson.toml")
        got = b.doc(answer)
        seen = {p.split(":", 1)[1] for p in got["walk"]["input"]["unmatched_paths"]}
        assert (
            {p for p in lower if not covered(p)} <= seen <= {p for p in upper if not covered(p)}
        ), (sorted(lower), sorted(seen), sorted(upper))
        nodes = {c["node"] for c in got["walk"]["changed"]}
        assert (
            {covered(p) for p in lower if covered(p)}
            <= nodes
            <= {covered(p) for p in upper if covered(p)}
        )
        assert got["asked"]["repos"][0]["compared_from"] == repo.id("base" if since else "next")
        if not moved:
            assert seen == {p for p in lower if not covered(p)} and nodes == {
                covered(p) for p in lower if covered(p)
            }
            assert D().to_json(answer) == ref.envelope(
                ask="working_tree",
                setup=SOLO,
                touches={"solo": lower},
                home="solo",
                home_from="agent_repo",
                looked={"solo": repo.id("base" if since else "next")},
                since=repo.id("base") if since else None,
            )


STEPS = st.lists(
    st.tuples(
        st.sampled_from(
            ["commit", "commit", "commit", "branch", "switch", "merge", "delete", "rename"]
        ),
        st.integers(0, 99),
        st.integers(0, 99),
    ),
    min_size=3,
    max_size=14,
)


@settings(max_examples=25, deadline=None, suppress_health_check=QUIET)
@given(steps=STEPS, data=st.data())
def test_dwn1_19_on_generated_histories_the_paths_are_the_brute_force_merge_base_oracle_s(
    steps: list[Any], data: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    with pytest.MonkeyPatch.context() as patch:
        world = r.World(tmp_path_factory.mktemp("history"))
        world.record(patch)
        repo = world.new("app")
        repo.setup("more/trio.toml")
        for name in ("docs/a.md", "docs/b.md", "notes/c.md"):
            repo.write(name, f"{name}\n")
        repo.commit("c0")
        branches, on, n = ["main"], "main", 0
        for verb, x, _y in steps:
            if verb == "commit":
                n += 1
                repo.write(f"docs/{on}-{x % 4}.md", f"{on} {n}\n")
                repo.commit(f"c{n}")
            elif verb == "delete" and (repo.root / "docs" / "b.md").exists():
                n += 1
                repo.delete("docs/b.md")
                repo.commit(f"c{n}")
            elif verb == "rename" and (repo.root / "notes" / "c.md").exists():
                n += 1
                repo.rename("notes/c.md", f"notes/c-{n}.md")
                repo.commit(f"c{n}")
            elif verb == "branch" and len(branches) < 4:
                new = f"b{len(branches)}"
                repo.branch(new)
                branches.append(new)
            elif verb == "switch":
                on = branches[x % len(branches)]
                repo.checkout(on)
            elif verb == "merge":
                other = branches[x % len(branches)]
                theirs = world.git(repo.root, "rev-parse", other)
                if (
                    other != on
                    and theirs not in repo.ancestors(repo.head)
                    and repo.head not in repo.ancestors(theirs)
                ):
                    n += 1
                    done = world.git(
                        repo.root, "merge", "-q", "--no-ff", "--no-commit", other, ok=False
                    )
                    del done
                    if world.git(repo.root, "ls-files", "--unmerged"):
                        world.git(repo.root, "merge", "--abort", ok=False)
                        continue
                    mine = repo.head
                    assert mine is not None
                    repo.commit(f"c{n}", parents=(mine, theirs))
        labels = sorted(repo.commits)
        base, head = data.draw(st.sampled_from(labels)), data.draw(st.sampled_from(labels))
        bases, paths = repo.pull_paths(repo.id(base), repo.id(head))
        assert bases, "every commit here shares the first"
        answer = b.ask(
            b.pull(base=repo.id(base), head=repo.id(head)),
            setup=repo.root / "poisson.toml",
            home="app",
        )
        got = b.doc(answer)
        assert got["asked"]["merge_bases"] == sorted(bases)
        assert {p.split(":", 1)[1] for p in got["walk"]["input"]["unmatched_paths"]} == paths
        assert D().to_json(answer) == ref.envelope(
            ask="pull_request",
            setup=b.text("more/trio.toml"),
            touches={"app": paths},
            home="app",
            home_from="home",
            looked={"app": None},
            base=repo.id(base),
            head=repo.id(head),
            merge_bases=bases,
            base_from="given",
            declaration_from="head",
        )
