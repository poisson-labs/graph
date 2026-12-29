"""A path, a version's file and a citation hold whole characters, and a row ends no earlier than it
starts.

Half of a surrogate pair is not a character: JSON can only write it as an escape that strict readers
refuse. Each field is tried through the constructor and through `from_json` on a map's own text with
one value edited and the text sealed again. Every value refused here holds `HIDDEN`, and no
sentence shows it.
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
from poisson_graph._map_objects import Citation, PathTouch, Reach, Row, Version
from tests.public_form_helpers import DEPENDS, T0, T1, full_map, seen_node

HIDDEN = "hidden-value"
LONE = ("\ud800", "\udbff", "\udc00", "\udfff", "\udc00\ud800")
#: Characters outside ASCII, on both sides of the surrogates, an emoji, and a zero byte.
WHOLE = ("café/naïve.md", "日本語/設定.toml", "\ud7ff\ue000", "docs/\U0001f600.md", "a\x00b")
MOMENT = timedelta(microseconds=1)
ROW_ORDER = "Row.last_at is before Row.since"


def _refused(build: Callable[[], Any], sentence: str) -> None:
    with pytest.raises(sysmap.InvalidMap) as refused:
        build()
    assert str(refused.value) == sentence
    assert HIDDEN not in str(refused.value)


def _reread(m: Any, edit: Callable[[dict[str, Any]], object]) -> Any:
    document = json.loads(sysmap.to_json(m))
    edit(document)
    return sysmap.from_json(seal(document))


# --- whole characters -----------------------------------------------------------------------------


def _version(text: str) -> Version:
    return Version(
        change_kind="config",
        source="setup",
        deploys=None,
        files=("conf/a.toml", text),
        read="hash",
        key=None,
        how="container",
    )


def _citation(**over: Any) -> Citation:
    return Citation(
        **{"repo": "app", "path": "api/server.py", "line": 1, "end": "dependent"} | over
    )


BUILDS: dict[str, Callable[[str], Any]] = {
    "Node.paths": lambda text: seen_node("service", "worker", repo="app", paths=("api", text)),
    "Version.files": _version,
    "Citation.path": lambda text: _citation(path=text),
    "Citation.repo": lambda text: _citation(repo=text),
}


def _edit_paths(text: str) -> Callable[[dict[str, Any]], None]:
    return lambda document: document["nodes"][0].update(paths=[text])


def _edit_files(text: str) -> Callable[[dict[str, Any]], None]:
    return lambda document: document["nodes"][0]["versions"][0].update(files=[text])


def _edit_cited(at: str) -> Callable[[dict[str, Any]], None]:
    return lambda document: document["edges"][0]["origins"][0]["cited"][0].update(at=at)


EDITS: dict[str, Callable[[str], Callable[[dict[str, Any]], None]]] = {
    "Node.paths": _edit_paths,
    "Version.files": _edit_files,
    "Citation.path": lambda text: _edit_cited(f"app:{text}:1"),
    "Citation.repo": lambda text: _edit_cited(f"{text}:api/server.py:1"),
}


def _sentence(field: str) -> str:
    return f"{field} holds half of a surrogate pair, which is not a character"


@pytest.mark.parametrize("lone", LONE)
@pytest.mark.parametrize("field", BUILDS)
def test_half_of_a_surrogate_pair_is_refused(field: str, lone: str) -> None:
    _refused(lambda: BUILDS[field](f"{HIDDEN}{lone}x"), _sentence(field))


@pytest.mark.parametrize("field", EDITS)
def test_a_file_that_holds_half_of_a_surrogate_pair_is_refused(field: str) -> None:
    _refused(lambda: _reread(full_map(), EDITS[field](f"{HIDDEN}\ud800")), _sentence(field))


@pytest.mark.parametrize("text", WHOLE)
@pytest.mark.parametrize("field", BUILDS)
def test_text_of_whole_characters_is_built_and_read_back(field: str, text: str) -> None:
    BUILDS[field](text)
    read = _reread(full_map(), EDITS[field](text))
    assert read != full_map()
    written = sysmap.to_json(read)
    assert sysmap.from_json(written) == read and sysmap.from_json(written).id == read.id
    assert "\\ud800" not in written


def test_a_declaration_from_python_that_holds_half_of_a_surrogate_pair_is_refused() -> None:
    # a setup file is UTF-8 and cannot hold one; a declaration passed in as a mapping can
    lone = f"{HIDDEN}\ud800"
    declared = {**DEPENDS, "api": {**DEPENDS["api"], "paths": [lone]}}
    _refused(lambda: full_map(declared), _sentence("Node.paths"))
    declared = {**DEPENDS, "api": {**DEPENDS["api"], "cited": [f"app:{lone}:1"]}}
    _refused(lambda: full_map(declared), _sentence("Citation.path"))


def _walk_of_a_file(path: str) -> Any:
    m = full_map()
    touch = PathTouch(repo="app", paths=(path,), renamed_from=(), whole=False)
    changed, unmatched = sysmap.changed_from_paths(m, touches=[touch], services=[])
    return sysmap.walk(
        m,
        door="paths",
        changed=changed,
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=False,
    )


def test_the_walk_of_a_file_whose_name_is_not_utf_8_is_written_and_read_back() -> None:
    # Python holds such a name's bytes as lone surrogates, and up to 0.2.5 `poisson-graph downstream
    # --file` wrote them in the walk of a file in a folder with such a name: those walks still load
    w = _walk_of_a_file("caf\udce9/notes.md")
    assert w.input.unmatched_paths == ("app:caf\udce9/notes.md",)
    read = sysmap.from_json(sysmap.to_json(w))
    assert read == w and read.id == w.id


# --- a row's order --------------------------------------------------------------------------------


def _row(**over: Any) -> Row:
    fields: dict[str, Any] = {
        "scenario": HIDDEN,
        "runs": 2,
        "since": T0,
        "last_at": T1,
        "reaches": (Reach(nodes=frozenset({f"tool:{HIDDEN}"}), runs=2),),
    }
    return Row(**{**fields, **over})


def test_a_row_that_ends_before_it_starts_is_refused() -> None:
    _refused(lambda: _row(since=T1, last_at=T0), ROW_ORDER)
    _refused(lambda: _row(since=T0, last_at=T0 - MOMENT), ROW_ORDER)


def test_a_row_that_ends_when_it_starts_or_later_is_built() -> None:
    assert _row(since=T0, last_at=T0).last_at == T0
    assert _row(since=T0, last_at=T0 + MOMENT).last_at == T0 + MOMENT


def test_a_row_with_one_of_its_two_times_or_neither_has_no_order_to_check() -> None:
    assert _row(last_at=None).last_at is None
    empty = _row(runs=0, since=None, last_at=T0, reaches=())
    assert empty.since is None


@pytest.mark.parametrize("form", ["full", "public"])
def test_a_file_whose_row_ends_before_it_starts_is_refused(form: str) -> None:
    m = full_map(scenarios=(HIDDEN,))
    runs = [sysmap.run_reach(m, scenario=HIDDEN, at=at, tools=["lookup"]) for at in (T0, T1)]
    m = sysmap.layer(m, runs=runs, observes=["tool"])
    m = m if form == "full" else sysmap.public_map(m)

    def last(at: str) -> Callable[[dict[str, Any]], None]:
        return lambda document: document["scenarios"][0].update(last_at=at)

    assert json.loads(sysmap.to_json(m))["scenarios"][0]["since"] == "2026-11-12T10:00:00Z"
    _refused(lambda: _reread(m, last("2026-11-12T09:59:59Z")), ROW_ORDER)
    assert _reread(m, last("2026-11-12T10:00:00Z")).rows[0].last_at == T0


def test_a_layer_of_runs_given_latest_first_has_a_row_in_order() -> None:
    m = full_map()
    runs = [sysmap.run_reach(m, scenario="refund", at=at, tools=[]) for at in (T1, T0)]
    (row,) = sysmap.layer(m, runs=runs, observes=["tool"]).rows
    assert (row.since, row.last_at) == (T0, T1)


def test_replacing_a_row_s_time_checks_its_order_again() -> None:
    _refused(lambda: replace(_row(), last_at=T0 - MOMENT), ROW_ORDER)
