"""What each object of the map refuses where it is built, and the nearest value it takes.

A refusal is checked twice where a file can hold the object: through the constructor, and through
`from_json` on a map's own text with one value edited and the text sealed again. `PathTouch` and
`Watched` are in no file. Every value refused here holds `HIDDEN`, and no sentence shows it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

import poisson_graph.map as sysmap
from poisson_graph._map_json import seal
from poisson_graph._map_objects import Edge, Node, Origin, PathTouch, Reach, Row, Version, Watched
from tests.public_form_helpers import (
    DEPENDS,
    T0,
    T1,
    doc,
    full_map,
    item,
    seen_edge,
    seen_node,
    walk_of,
    with_remote,
)

HIDDEN = "hidden-value"
LONE = f"{HIDDEN}\ud800"
MOMENT = timedelta(microseconds=1)

ONE_AGENT = "SystemMap.nodes does not hold exactly one node of kind agent"
ROW_SUM = "Row.runs is not the sum of the runs of Row.reaches"
ROW_SINCE = "Row.since is missing on a row that counts runs"
ONE_TIME = "Origin holds one of first_seen and last_seen without the other"
TIME_ORDER = "Origin.last_seen is before Origin.first_seen"
NO_AS_OF = "Origin.as_of is missing on a declared origin"
WHOLE = "Watched.paths names paths of a repo that is watched whole"
NOT_RELATIVE = "Watched.paths holds something that is not a relative path"
TOUCH_REPO = "PathTouch.repo is not a repo's name"
NODE_REPO = "Node.repo is not a repo's name: it holds a colon"
WATCHED_REPO = "Watched.repo is not a repo's name: it holds a colon"
KEY = "Version.key holds half of a surrogate pair, which is not a character"


def _refused(build: Callable[[], Any], sentence: str) -> None:
    with pytest.raises(sysmap.InvalidMap) as refused:
        build()
    assert str(refused.value) == sentence
    assert HIDDEN not in str(refused.value)


def _reread(m: Any, edit: Callable[[dict[str, Any]], object]) -> Any:
    """The map's own text with one edit, sealed again and read back."""
    document = json.loads(sysmap.to_json(m))
    edit(document)
    return sysmap.from_json(seal(document))


def _layered() -> Any:
    """A map with one row: two runs of one scenario, each reaching the tool."""
    m = full_map(scenarios=(HIDDEN,))
    runs = [sysmap.run_reach(m, scenario=HIDDEN, at=at, tools=["lookup"]) for at in (T0, T1)]
    return sysmap.layer(m, runs=runs, observes=["tool"])


def _row(**over: Any) -> Row:
    fields: dict[str, Any] = {
        "scenario": HIDDEN,
        "runs": 5,
        "since": T0,
        "last_at": T1,
        "reaches": (
            Reach(nodes=frozenset({f"tool:{HIDDEN}"}), runs=3),
            Reach(nodes=frozenset(), runs=2),
        ),
    }
    return Row(**{**fields, **over})


def _origin(**over: Any) -> Origin:
    fields: dict[str, Any] = {
        "origin": "trace",
        "source": HIDDEN,
        "as_of": None,
        "cited": (),
        "cited_count": 0,
        "count": 1,
        "first_seen": T0,
        "last_seen": T1,
        "named_by_caller": False,
        "through_unnamed": False,
    }
    return Origin(**{**fields, **over})


def _watched(**over: Any) -> Watched:
    fields: dict[str, Any] = {
        "name": HIDDEN,
        "repo": "app",
        "paths": (f"{HIDDEN}/api",),
        "whole": False,
        "deploys": "branch",
    }
    return Watched(**{**fields, **over})


def _version(**over: Any) -> Version:
    fields: dict[str, Any] = {
        "change_kind": "config",
        "source": "setup",
        "deploys": None,
        "files": (f"{HIDDEN}.json",),
        "read": "id",
        "key": HIDDEN,
        "how": "container",
    }
    return Version(**{**fields, **over})


# --- one agent ------------------------------------------------------------------------------------


def test_a_map_with_two_agents_is_refused() -> None:
    m = full_map()
    _refused(lambda: replace(m, nodes=(*m.nodes, seen_node("agent", HIDDEN))), ONE_AGENT)


def test_a_map_with_no_agent_is_refused() -> None:
    m = full_map()
    nodes = tuple(n for n in m.nodes if n.kind != "agent")
    edges = tuple(e for e in m.edges if "agent:bot" not in (e.dependent, e.dependency))
    _refused(lambda: replace(m, nodes=nodes, edges=edges), ONE_AGENT)


@pytest.mark.parametrize("form", ["full", "public"])
def test_a_file_with_two_agents_or_none_is_refused(form: str) -> None:
    m = full_map() if form == "full" else sysmap.public_map(full_map())

    def second(document: dict[str, Any]) -> None:
        agent = next(n for n in document["nodes"] if n["kind"] == "agent")
        document["nodes"].append({**agent, "id": f"agent:{HIDDEN}", "name": HIDDEN})

    def none(document: dict[str, Any]) -> None:
        document["nodes"] = [n for n in document["nodes"] if n["kind"] != "agent"]
        document["edges"] = [e for e in document["edges"] if e["dependent"] != "agent:bot"]

    _refused(lambda: _reread(m, second), ONE_AGENT)
    _refused(lambda: _reread(m, none), ONE_AGENT)


def test_merge_refuses_a_second_agent() -> None:
    m = full_map()
    other = seen_node("agent", HIDDEN)
    _refused(lambda: sysmap.merge(m, edges=[], nodes=[other]), ONE_AGENT)
    calls = seen_edge("agent:bot", f"agent:{HIDDEN}")
    _refused(lambda: sysmap.merge(m, edges=[calls], nodes=[other]), ONE_AGENT)


def test_merge_takes_the_map_s_own_agent_seen_in_traces() -> None:
    m = sysmap.merge(full_map(), edges=[], nodes=[seen_node("agent", "bot")])
    (agent,) = [n for n in m.nodes if n.kind == "agent"]
    assert agent.origins == ("declared", "trace")


def test_a_declaration_with_no_agent_table_has_the_system_s_agent() -> None:
    m = full_map({"api": DEPENDS["api"]})
    assert [n.id for n in m.nodes if n.kind == "agent"] == ["agent:bot"]
    assert sysmap.from_json(sysmap.to_json(m)) == m


# --- a row's runs ---------------------------------------------------------------------------------


def test_a_row_whose_reaches_add_up_to_its_runs_is_built() -> None:
    assert _row().runs == 5
    assert _row(last_at=None).last_at is None
    empty = _row(runs=0, since=None, last_at=None, reaches=())
    assert empty.reaches == ()


@pytest.mark.parametrize("runs", [0, 4, 6])
def test_a_row_whose_reaches_do_not_add_up_to_its_runs_is_refused(runs: int) -> None:
    _refused(lambda: _row(runs=runs), ROW_SUM)


def test_a_row_with_runs_and_no_reach_is_refused() -> None:
    # a run that reached nothing is a reach with no node, and still counts
    _refused(lambda: _row(reaches=()), ROW_SUM)
    assert _row(reaches=(Reach(nodes=frozenset(), runs=5),)).runs == 5


def test_a_row_with_runs_and_no_start_is_refused() -> None:
    _refused(lambda: _row(since=None), ROW_SINCE)
    one = (Reach(nodes=frozenset(), runs=1),)
    _refused(lambda: _row(runs=1, since=None, reaches=one), ROW_SINCE)


@pytest.mark.parametrize("form", ["full", "public"])
def test_a_file_whose_row_is_built_wrong_is_refused(form: str) -> None:
    m = _layered() if form == "full" else sysmap.public_map(_layered())
    assert _reread(m, lambda document: None) == m
    _refused(lambda: _reread(m, lambda d: d["scenarios"][0].update(runs=3)), ROW_SUM)
    _refused(lambda: _reread(m, lambda d: d["scenarios"][0].update(since=None)), ROW_SINCE)


def test_a_walk_never_reports_more_reaching_runs_than_runs() -> None:
    m = _layered()
    outcome = walk_of(m, "api").scenarios[0]
    assert (outcome.reaching, outcome.runs) == (2, 2)

    def edit(document: dict[str, Any]) -> None:
        document["scenarios"][0].update(runs=0, since=None, last_at=None)

    _refused(lambda: _reread(m, edit), ROW_SUM)


def test_a_row_with_runs_and_no_start_cannot_dodge_the_stale_check() -> None:
    m = _layered()
    w = sysmap.walk(
        m,
        door="node",
        changed=[item("api")],
        min_runs=1,
        core_changed_at=T1,
        change_set=None,
        unmatched_paths=[],
        declaration_changed=False,
    )
    assert w.scenarios[0].stale
    _refused(lambda: _reread(m, lambda d: d["scenarios"][0].update(since=None)), ROW_SINCE)


# --- an origin's times ----------------------------------------------------------------------------


def test_an_origin_last_seen_before_it_was_first_seen_is_refused() -> None:
    _refused(lambda: _origin(first_seen=T1, last_seen=T0), TIME_ORDER)
    _refused(lambda: _origin(first_seen=T0, last_seen=T0 - MOMENT), TIME_ORDER)


def test_an_origin_seen_once_is_built() -> None:
    assert _origin(first_seen=T0, last_seen=T0).last_seen == T0


def test_an_origin_with_one_of_its_two_times_is_refused() -> None:
    _refused(lambda: _origin(last_seen=None), ONE_TIME)
    _refused(lambda: _origin(first_seen=None), ONE_TIME)


def test_an_origin_with_neither_time_is_built() -> None:
    assert _origin(first_seen=None, last_seen=None).first_seen is None


def test_a_declared_origin_with_no_as_of_is_refused() -> None:
    given = {"origin": "declared", "count": None, "first_seen": None, "last_seen": None}
    _refused(lambda: _origin(**given), NO_AS_OF)
    assert _origin(**given, as_of=T0).as_of == T0


@pytest.mark.parametrize("origin", ["trace", "partner"])
def test_an_origin_that_is_not_declared_needs_no_as_of(origin: str) -> None:
    assert _origin(origin=origin).as_of is None


@pytest.mark.parametrize("form", ["full", "public"])
def test_a_file_whose_origin_is_built_wrong_is_refused(form: str) -> None:
    m = with_remote(full_map(), HIDDEN)
    m = m if form == "full" else sysmap.public_map(m)

    def on(kind: str, **values: Any) -> Callable[[dict[str, Any]], None]:
        def edit(document: dict[str, Any]) -> None:
            origins = [o for e in document["edges"] for o in e["origins"] if o["origin"] == kind]
            assert origins
            origins[0].update(values)

        return edit

    early = "2026-11-13T09:59:59Z"
    _refused(lambda: _reread(m, on("trace", last_seen=early)), TIME_ORDER)
    _refused(lambda: _reread(m, on("trace", last_seen=None)), ONE_TIME)
    _refused(lambda: _reread(m, on("trace", first_seen=None)), ONE_TIME)
    _refused(lambda: _reread(m, on("declared", as_of=None)), NO_AS_OF)
    _reread(m, on("trace", first_seen=early))
    _reread(m, on("trace", first_seen=None, last_seen=None))


# --- a watched entry ------------------------------------------------------------------------------


def test_a_watched_entry_that_is_whole_and_names_paths_is_refused() -> None:
    _refused(lambda: _watched(whole=True), WHOLE)
    assert _watched(whole=True, paths=()).paths == ()


@pytest.mark.parametrize(
    "path", [f"/{HIDDEN}", f"../{HIDDEN}", f"a/../{HIDDEN}", f"C:\\{HIDDEN}", f"\\{HIDDEN}"]
)
def test_a_watched_entry_refuses_a_path_that_is_not_relative(path: str) -> None:
    _refused(lambda: _watched(paths=("api", path)), NOT_RELATIVE)


@pytest.mark.parametrize("path", ["api", "./api", "api/", ".", "a..b/c", "a:b"])
def test_a_watched_entry_takes_any_relative_path(path: str) -> None:
    # an earlier version kept a declared path as it was written, so `./api` may be on a map
    assert _watched(paths=(path,)).paths == (path,)


# --- a repo's name --------------------------------------------------------------------------------


def test_a_path_touch_refuses_a_repo_name_with_a_colon() -> None:
    touch = {"paths": (), "renamed_from": (), "whole": False}
    _refused(lambda: PathTouch(repo=f"app:{HIDDEN}", **touch), TOUCH_REPO)
    assert PathTouch(repo="app.fork", **touch).repo == "app.fork"


def test_a_node_refuses_a_repo_name_with_a_colon() -> None:
    _refused(lambda: seen_node("service", "worker", repo=f"app:{HIDDEN}"), NODE_REPO)
    assert seen_node("service", "worker", repo="org/app").repo == "org/app"
    assert seen_node("service", "worker", repo=None).repo is None


def test_a_watched_entry_refuses_a_repo_name_with_a_colon() -> None:
    _refused(lambda: _watched(repo=f"app:{HIDDEN}"), WATCHED_REPO)
    assert _watched(repo="org/app").repo == "org/app"


def test_a_file_whose_node_has_a_repo_name_with_a_colon_is_refused() -> None:
    def named(repo: str) -> Callable[[dict[str, Any]], None]:
        return lambda document: document["nodes"][0].update(repo=repo)

    _refused(lambda: _reread(full_map(), named(f"app:{HIDDEN}")), NODE_REPO)
    assert _reread(full_map(), named("org/app")).nodes[0].repo == "org/app"


def test_an_unmatched_path_of_an_unmapped_repo_with_a_colon_does_not_connect_the_walk() -> None:
    # `app:fork:docs/readme.md` would be read as a path of the mapped repo `app`
    m = full_map()

    def connected(repo: str) -> bool:
        touch = PathTouch(repo=repo, paths=("docs/readme.md",), renamed_from=(), whole=False)
        _, unmatched = sysmap.changed_from_paths(m, touches=[touch], services=[])
        assert unmatched == (f"{repo}:docs/readme.md",)
        w = sysmap.walk(
            m,
            door="paths",
            changed=[],
            min_runs=1,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=unmatched,
            declaration_changed=False,
        )
        return bool(w.connected)

    assert connected("app")
    assert not connected("app-fork")
    _refused(lambda: connected("app:fork"), TOUCH_REPO)


# --- a version's key ------------------------------------------------------------------------------


@pytest.mark.parametrize("lone", ["\ud800", "\udbff", "\udc00", "\udfff", "\udc00\ud800"])
def test_a_version_key_with_a_lone_surrogate_is_refused(lone: str) -> None:
    _refused(lambda: _version(key=f"{HIDDEN}{lone}x"), KEY)


@pytest.mark.parametrize("key", [None, "a.b", "naïve.clé", "\ud7ff\ue000", "\U0001f600", "\x00"])
def test_a_version_key_of_whole_characters_is_built_and_read_back(key: str | None) -> None:
    m = full_map()
    versions = (_version(key=key, change_kind="code_deploy"),)
    nodes = tuple(replace(n, versions=versions) if n.kind == "service" else n for n in m.nodes)
    made = replace(m, nodes=nodes)
    read = sysmap.from_json(sysmap.to_json(made))
    assert read == made and read.id == made.id


def test_a_file_whose_version_key_holds_a_lone_surrogate_is_refused() -> None:
    def edit(document: dict[str, Any]) -> None:
        document["nodes"][0]["versions"][0]["key"] = LONE

    assert doc(full_map())["nodes"][0]["versions"]
    _refused(lambda: _reread(full_map(), edit), KEY)


# --- the objects in one map -----------------------------------------------------------------------


def test_replacing_a_field_checks_the_whole_object_again() -> None:
    edge: Edge = seen_edge("agent:bot", "service:api")
    _refused(lambda: replace(edge.origins[0], last_seen=None), ONE_TIME)
    node: Node = seen_node("service", "worker")
    _refused(lambda: replace(node, repo=f"app:{HIDDEN}"), NODE_REPO)
