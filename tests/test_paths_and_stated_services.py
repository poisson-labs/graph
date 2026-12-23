"""What a pull request changes on the map: a service it states by name or by alias, and a whole
repo beside any one of that repo's files."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

import poisson_graph.map as sysmap
from tests import map_helpers as mh
from tests import map_reference as ref
from tests import map_strategies as gen
from tests.public_form_helpers import DEPENDS, doc, full_map, seen_edge, seen_node, sha, walk_of

# --- a stated service -----------------------------------------------------------------------------


def _aliased() -> Any:
    return full_map({**DEPENDS, "api": {**DEPENDS["api"], "names": ["api-v1"]}})


def _stated(m: Any, *services: str) -> list[tuple[str, str | None]]:
    items, unmatched = sysmap.changed_from_paths(m, touches=[], services=list(services))
    assert unmatched == ()
    return [(i.name, i.change_kind) for i in items]


def _stated_ref(m: Any, *services: str) -> list[tuple[str, str | None]]:
    items, _ = ref.changed_from_paths(doc(m), touches=[], services=list(services))
    return [(i["name"], i["change_kind"]) for i in items]


def _walked(m: Any, *services: str) -> Any:
    """The walk of the services a pull request states."""
    items, unmatched = sysmap.changed_from_paths(m, touches=[], services=list(services))
    return sysmap.walk(
        m,
        door="paths",
        changed=items,
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=False,
    )


def _reached(w: Any) -> tuple[Any, ...]:
    """Everything a walk says but its id and what it was asked."""
    held = dataclasses.asdict(w)
    return tuple(held[name] for name in sorted(held) if name not in ("id", "input"))


def test_a_service_stated_by_its_name_is_as_the_reference_gives_it() -> None:
    m = _aliased()
    assert _stated(m, "api") == _stated_ref(m, "api") == [("api", "code_deploy")]


def test_a_service_stated_by_an_alias_keeps_the_stated_name() -> None:
    m = _aliased()
    assert _stated_ref(m, "api-v1") == [("api-v1", "code_deploy")]
    assert _stated(m, "api-v1") == _stated_ref(m, "api-v1")


def test_a_service_stated_by_an_alias_is_placed_on_its_node() -> None:
    m = _aliased()
    stated = _stated(m, "api-v1")
    assert [kind for _, kind in stated] == ["code_deploy"], "the alias found no node"
    assert not walk_of(m, *[name for name, _ in stated]).not_on_map


def test_a_service_stated_by_a_name_that_is_not_an_identifier_is_placed_on_its_node() -> None:
    m = full_map()
    seen = seen_node("service", sha("billing service"))
    m = sysmap.merge(m, edges=[seen_edge("service:api", seen.id)], nodes=[seen])
    assert _stated(m, "billing service") == [(sha("billing service"), "code_deploy")]


def test_a_service_stated_by_an_alias_that_is_not_an_identifier_keeps_that_aliases_hash() -> None:
    seen = seen_node("service", "billing", names=(sha("billing service"),))
    m = sysmap.merge(full_map(), edges=[seen_edge("service:api", seen.id)], nodes=[seen])
    assert _stated(m, "billing service") == [(sha("billing service"), "code_deploy")]
    assert not _walked(m, "billing service").not_on_map


def test_a_service_stated_by_an_alias_walks_as_one_stated_by_its_name() -> None:
    m = _aliased()
    by_name, by_alias = _walked(m, "api"), _walked(m, "api-v1")
    assert [c.node for c in by_name.changed] == ["service:api"] and by_name.scenarios
    assert _reached(by_alias) == _reached(by_name)
    assert [i.name for i in by_alias.input.items] == ["api-v1"]
    assert by_alias.id != by_name.id


def test_a_service_stated_by_its_name_and_by_its_alias_is_two_items_and_one_changed_node() -> None:
    m = _aliased()
    assert _stated(m, "api", "api-v1") == [("api", "code_deploy"), ("api-v1", "code_deploy")]
    assert _stated(m, "api", "api-v1") == _stated_ref(m, "api", "api-v1")
    both = _walked(m, "api", "api-v1")
    assert [(c.node, c.change_kind) for c in both.changed] == [("service:api", "code_deploy")]
    assert _reached(both) == _reached(_walked(m, "api"))


def _model(*names: str) -> dict[str, Any]:
    return {
        "kind": "model",
        "cited": ["app:agent/models.py:1"],
        "version_from": "recorded",
        "names": list(names),
    }


def test_an_alias_two_nodes_share_is_one_item_that_changes_both() -> None:
    m = full_map({**DEPENDS, "main-model": _model("gpt-5"), "judge-model": _model("gpt-5")})
    assert _stated(m, "gpt-5") == _stated_ref(m, "gpt-5") == [("gpt-5", "model")]
    shared, apart = _walked(m, "gpt-5"), _walked(m, "main-model", "judge-model")
    assert [c.node for c in shared.changed] == ["model:judge-model", "model:main-model"]
    assert _reached(shared) == _reached(apart)


def test_a_stated_alias_never_changes_another_node_that_holds_the_first_ones_name() -> None:
    # A tool may be named as a service is. Stating the service's own alias states that service.
    depends = {
        "bot": {**DEPENDS["bot"], "calls": ["search", "api"]},
        "api": {**DEPENDS["api"], "tools": ["search"]},
        "search": {**DEPENDS["api"], "tools": [], "names": ["search-v1"], "paths": ["search"]},
    }
    m = full_map(depends)
    assert {n.id for n in m.nodes if n.name == "search"} == {"service:search", "tool:search"}
    assert _stated(m, "search-v1") == _stated_ref(m, "search-v1") == [("search-v1", "code_deploy")]
    assert [c.node for c in _walked(m, "search-v1").changed] == ["service:search"]


def test_a_stated_alias_that_is_also_a_tools_name_is_one_item_for_each_kind_of_node() -> None:
    depends = {
        "bot": {**DEPENDS["bot"], "calls": ["search", "api"]},
        "api": {**DEPENDS["api"], "tools": ["find"]},
        "search": {**DEPENDS["api"], "tools": [], "names": ["find"], "paths": ["search"]},
    }
    m = full_map(depends)
    assert _stated(m, "find") == _stated_ref(m, "find") == [("find", None), ("find", "code_deploy")]
    w = _walked(m, "find")
    assert {c.node for c in w.changed} == {"service:search", "tool:find"}
    assert {d.node for d in w.downstream} == {"agent:bot", "service:search", "tool:find"}


def test_a_stated_service_no_node_answers_to_keeps_its_name_and_has_no_kind() -> None:
    m = _aliased()
    assert _stated(m, "nope") == _stated_ref(m, "nope") == [("nope", None)]


# --- a whole repo beside one of its files ---------------------------------------------------------


def _touched(m: Any, **touch: Any) -> set[tuple[str, str | None]]:
    fields = {"repo": "app", "paths": (), "renamed_from": (), "whole": False, **touch}
    items, _ = sysmap.changed_from_paths(m, touches=[sysmap.PathTouch(**fields)], services=[])
    return {(i.name, i.change_kind) for i in items}


def _touched_ref(m: Any, **touch: Any) -> set[tuple[str, str | None]]:
    fields = {"repo": "app", "paths": [], "renamed_from": [], "whole": False, **touch}
    items, _ = ref.changed_from_paths(doc(m), touches=[fields], services=[])
    return {(i["name"], i["change_kind"]) for i in items}


def _with(kind: str, **over: Any) -> Any:
    """The map with one more node of the repo `app`, seen in traces, that no reader versions."""
    node = seen_node(kind, "worker", repo="app", **{"paths": ("worker",), **over})
    return sysmap.merge(full_map(), edges=[], nodes=[node])


@pytest.mark.parametrize("paths", [("worker",), ()], ids=["its-own-paths", "no-paths"])
@pytest.mark.parametrize("kind", ["service", "job", "shared"])
def test_the_whole_repo_changes_at_least_what_one_of_its_files_changes(
    kind: str, paths: tuple[str, ...]
) -> None:
    m = _with(kind, paths=paths)
    one = _touched(m, paths=("worker/run.py",))
    whole = _touched(m, whole=True)
    assert ("worker", "code_deploy") in one
    assert one <= whole, (
        f"one file changes {sorted(one)} and the whole repo changes {sorted(whole)}"
    )
    assert one == _touched_ref(m, paths=["worker/run.py"])
    assert whole == _touched_ref(m, whole=True)


def test_the_whole_repo_changes_a_node_versioned_only_in_another_kind() -> None:
    # the service's config is versioned and its code is not
    config = sysmap.Version(
        change_kind="config", source="setup", deploys=None, files=("worker.toml",),
        read="hash", key=None, how="container",
    )  # fmt: skip
    m = _with("service", versions=(config,))
    assert _touched(m, paths=("worker/run.py",)) == {("worker", "code_deploy")}
    assert _touched(m, paths=("worker.toml",)) == {("worker", "config")}
    whole = _touched(m, whole=True)
    assert {("worker", "code_deploy"), ("worker", "config")} <= whole
    assert whole == _touched_ref(m, whole=True)


def test_the_whole_repo_changes_a_version_read_from_its_files_whatever_reads_them() -> None:
    flags = sysmap.Version(
        change_kind="flag", source="flags", deploys=None, files=("flags.toml",),
        read="hash", key=None, how="outside",
    )  # fmt: skip
    m = _with("service", versions=(flags,))
    assert _touched(m, paths=("flags.toml",)) == {("worker", "flag")}
    assert ("worker", "flag") in _touched(m, whole=True)


def test_the_whole_repo_leaves_out_a_version_read_elsewhere_and_another_repos_node() -> None:
    flags = {"flag": {"from": "flags"}}
    m = full_map({**DEPENDS, "api": {**DEPENDS["api"], "versions": flags}})
    seen = seen_node("service", "ledger", repo="books")
    m = sysmap.merge(m, edges=[], nodes=[seen])
    assert _touched(m, whole=True) == {("api", "code_deploy"), ("bot", "code_deploy")}
    assert _touched(m, repo="books", whole=True) == {("ledger", "code_deploy")}


def test_a_node_of_no_code_with_no_version_is_changed_by_neither() -> None:
    m = _with("memory", paths=())
    assert _touched(m, paths=("worker/run.py",)) == set()
    assert "worker" not in {name for name, _ in _touched(m, whole=True)}


@st.composite
def _repo_maps(draw: Any, *, versioned: bool) -> Any:
    """A generated map with up to four more nodes of its repos, seen in traces: with no version,
    or, when asked for, with versions from any reader and any files."""
    m = gen.mod_built(draw(gen.worlds(max_runs=0)), "spans")
    nodes = []
    for i in range(draw(st.integers(1, 4))):
        versions = []
        kinds = ["code_deploy", "config", "flag"] if versioned else []
        for change_kind in gen.some(draw, kinds):
            versions.append(
                sysmap.Version(
                    change_kind=change_kind,
                    source=draw(st.sampled_from(["git", "setup", "pipeline", "flags"])),
                    deploys=None,
                    files=tuple(gen.some(draw, [f"conf/n{i}.toml", f"conf/n{i}.json"])),
                    read=None,
                    key=None,
                    how="outside",
                )
            )
        nodes.append(
            seen_node(
                draw(st.sampled_from(["service", "job", "shared"])),
                f"n{i}",
                repo=draw(st.sampled_from(gen.REPOS)),
                paths=draw(st.sampled_from([(), (f"extra/n{i}",)])),
                versions=tuple(versions),
            )
        )
    return sysmap.merge(m, edges=[], nodes=nodes)


def _every_path(m: Any) -> list[str]:
    """A file under each declared path, each version's files, and a file nothing names."""
    under = {f"{p}/x.py" for n in m.nodes for p in n.paths}
    return sorted(under | {f for n in m.nodes for v in n.versions for f in v.files} | {"README"})


@gen.examples(150)
@given(_repo_maps(versioned=True))
def test_on_any_map_the_whole_repo_changes_at_least_what_each_of_its_files_changes(m: Any) -> None:
    for repo in gen.REPOS:
        whole = _touched(m, repo=repo, whole=True)
        for path in _every_path(m):
            one = _touched(m, repo=repo, paths=(path,))
            assert one <= whole, (repo, path, sorted(one - whole, key=str))


@gen.examples(100)
@given(_repo_maps(versioned=False))
def test_nodes_with_no_version_are_changed_as_the_reference_changes_them(m: Any) -> None:
    paths = _every_path(m)
    held = doc(m)
    for repo in gen.REPOS:
        for touch in ({"whole": True}, *({"paths": [path]} for path in paths)):
            fields = {"repo": repo, "paths": [], "renamed_from": [], "whole": False, **touch}
            items, unmatched = sysmap.changed_from_paths(
                m, touches=[mh.touch_obj(fields)], services=[]
            )
            want, want_unmatched = ref.changed_from_paths(held, touches=[fields], services=[])
            assert (mh.items_of(items), list(unmatched)) == (want, want_unmatched)
