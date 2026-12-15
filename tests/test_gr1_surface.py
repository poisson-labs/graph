"""The public surface of `poisson_graph.map`, held as a fixture (GR1.81), and what every public
object is (GR1.10).

`tests/fixtures/map_surface.json` lists that surface: the 19 constants with their values, the
28 classes with their fields and derived fields, the 23 functions with their parameters, and the
keys of the JSON documents in their order. A name or a field removed or renamed
fails here; one added passes only when the fixture is changed in the same commit.
"""

from __future__ import annotations

import inspect
import types
from collections.abc import Mapping
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import map_helpers as mh
from tests.map_helpers import M

F = mh.SURFACE
T = "2026-11-12T11:00:00Z"


def test_gr1_81_the_fixture_is_the_documented_list() -> None:
    assert len(F["names"]) == len(set(F["names"])) == 72
    assert len(F["constants"]) == 19 and len(F["fields"]) == 28 and len(F["signatures"]) == 23
    assert F["fields"]["PinNode"] == ["service", "kind", "how", "units"]
    assert F["signatures"]["walk"] == [
        "m",
        "door",
        "changed",
        "min_runs",
        "core_changed_at",
        "change_set",
        "unmatched_paths",
        "declaration_changed",
    ]
    assert len(F["constants"]["UNKNOWN_REASONS"]) == 8 and len(F["fields"]["Counts"]) == 10


def test_gr1_81_the_public_names_are_exactly_the_documented_ones() -> None:
    mod = M()
    assert sorted(mod.__all__) == sorted(F["names"])
    assert len(mod.__all__) == len(set(mod.__all__))
    public = {n: getattr(mod, n) for n in dir(mod) if not n.startswith("_")}
    extra = sorted(
        n
        for n, v in public.items()
        if n not in F["names"]
        and not isinstance(v, types.ModuleType)
        and type(v).__name__ != "_Feature"
    )
    assert extra == []
    assert [n for n in F["names"] if n not in public] == []


def test_gr1_81_no_name_is_added_to_the_package_s_top_level() -> None:
    # public in `poisson_graph.map` only, so the package's list of top-level names (CS1.41) does not change
    assert M() is not None
    assert not (set(F["names"]) - {"to_json", "from_json"}) & set(pu.__all__)
    assert pu.to_json is not M().to_json and pu.from_json is not M().from_json


@pytest.mark.parametrize("name", sorted(F["constants"]))
def test_gr1_81_every_constant_is_the_documented_ones(name: str) -> None:
    value, want = getattr(M(), name), F["constants"][name]
    if isinstance(want, dict):
        assert isinstance(value, Mapping) and dict(value) == want
    elif isinstance(want, list):
        assert isinstance(value, tuple) and value == tuple(want)
    else:
        assert value == want


def test_gr1_81_the_errors_are_cs1_s_kind() -> None:
    mod = M()
    assert issubclass(mod.MapError, pu.ChangeError)
    assert issubclass(mod.InvalidMap, mod.MapError) and issubclass(mod.InvalidMap, ValueError)


def instance(name: str) -> Any:
    """One valid object of each public class."""
    mod = M()
    m = mh.mod_map("demo")
    w = mh.mod_walk(
        m,
        {
            "door": "changes",
            "items": [
                {
                    "name": "pricing",
                    "change_kind": "code_deploy",
                    "environment": "production",
                    "keys": ["5b1e0c9a7d3f2e48"],
                },
                {"name": "pricng", "change_kind": "code_deploy"},
                {"name": "gpt-4.1-mini", "change_kind": "model"},
            ],
        },
    )
    platform = mh.mod_map("platform")
    pending = mh.mod_walk(
        platform, {"door": "changes", "items": [{"name": "auth-lib", "change_kind": "code_deploy"}]}
    )
    edge = next(e for e in m.edges if e.relation == "calls")
    made = {
        "Citation": lambda: edge.origins[0].cited[0],
        "Version": lambda: m.nodes[0].versions[0],
        "Node": lambda: m.nodes[0],
        "Origin": lambda: edge.origins[0],
        "Edge": lambda: edge,
        "Reach": lambda: m.rows[0].reaches[0],
        "Row": lambda: m.rows[0],
        "Counts": lambda: m.counts,
        "SystemMap": lambda: m,
        "SpanFacts": lambda: mh.span_obj(mh.span("a", "pricing", at=T)),
        "RunReach": lambda: mod.run_reach(
            m, scenario="refund_request", at=mh.at(T), tools=["quote_refund"]
        ),
        "Changed": lambda: mh.changed_obj({"name": "pricing", "change_kind": "code_deploy"}),
        "PathTouch": lambda: mh.touch_obj(
            {
                "repo": "pricing-service",
                "paths": ["app/routes.py"],
                "renamed_from": [],
                "whole": False,
            }
        ),
        "WalkInput": lambda: w.input,
        "ChangedNode": lambda: w.changed[0],
        "Downstream": lambda: w.downstream[0],
        "PathEdge": lambda: w.path[0],
        "CoreReach": lambda: w.core[0],
        "Pending": lambda: pending.pending[0],
        "PerChange": lambda: w.scenarios[0].per_change[0],
        "Outcome": lambda: w.scenarios[0],
        "NotOnMap": lambda: w.not_on_map[0],
        "Walk": lambda: w,
        "Versioned": lambda: mod.versioned(m)[0],
        "PinNode": lambda: mod.pin_nodes(m, measured=[])[0],
        "Watched": lambda: mod.watched_paths(m)[0],
        "SetupProblem": lambda: mod.check_setup((mh.FIX / "bad" / "kind-unknown.toml").read_text())[
            0
        ],
        "CorePaths": lambda: mod.core_paths(
            (mh.FIX / "platform" / "declaration.toml").read_text(), repo=None
        ),
    }
    return made[name]()


@pytest.mark.parametrize("name", sorted(F["fields"]))
def test_gr1_81_every_object_has_exactly_its_fields(name: str) -> None:
    obj = instance(name)
    assert type(obj).__name__ == name and type(obj) is getattr(M(), name)
    assert h.public_attrs(obj) == sorted(F["fields"][name] + F["derived"].get(name, []))


@pytest.mark.parametrize("name", sorted(F["signatures"]))
def test_gr1_81_every_function_takes_the_documented_arguments_after_the_first_by_keyword_and_none_has_a_default(
    name: str,
) -> None:
    params = list(inspect.signature(getattr(M(), name)).parameters.values())
    assert [p.name for p in params] == F["signatures"][name]
    rest = params if name in F["all_keyword"] else params[1:]
    if name not in F["all_keyword"]:
        assert params[0].kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in rest)
    assert all(p.default is inspect.Parameter.empty for p in params)


def test_gr1_81_an_edge_s_class_is_derived_from_its_relation() -> None:
    mod = M()
    for e in mh.mod_map("platform").edges:
        assert e.cls == mod.CLASS_OF[e.relation]


# --- GR1.10 ----------------------------------------------------------------------------------------------


def fields_of(obj: Any) -> dict[str, Any]:
    return {f: getattr(obj, f) for f in F["fields"][type(obj).__name__]}


@pytest.mark.parametrize("name", sorted(F["fields"]))
def test_gr1_10_every_object_is_frozen_built_with_keywords_only_compares_by_value_and_is_hashable(
    name: str,
) -> None:
    obj = instance(name)
    cls, fields = type(obj), fields_of(obj)
    again = cls(**fields)
    assert again == obj and hash(again) == hash(obj) and len({obj, again}) == 1
    first = F["fields"][name][0]
    with pytest.raises((AttributeError, TypeError)):
        setattr(obj, first, getattr(obj, first))
    with pytest.raises(mh.bad_call()):
        cls(*fields.values())
    with pytest.raises(mh.bad_call()):
        cls(**{k: v for k, v in fields.items() if k != first})


BAD_NAMES = ["", "two words", "tab\there", "line\nbreak", "café", "x" * 201]


@pytest.mark.parametrize(
    "bad", BAD_NAMES, ids=["empty", "space", "tab", "line-break", "not-ascii", "too-long"]
)
@pytest.mark.parametrize(
    "where",
    [
        "Node.name",
        "Node.names",
        "Origin.source",
        "Version.source",
        "Changed.name",
        "Changed.keys",
        "NotOnMap.name",
        "NotOnMap.keys",
    ],
)
def test_gr1_10_an_object_built_with_a_name_alias_source_or_key_that_is_not_an_identifier_is_refused(
    where: str, bad: str
) -> None:
    cls_name, field = where.split(".")
    obj = instance(cls_name)
    fields = fields_of(obj)
    fields[field] = (bad,) if isinstance(fields[field], tuple) else bad
    if where == "Node.name":
        fields["id"] = f"{fields['kind']}:{bad}"
    with pytest.raises(mh.invalid()) as refused:
        type(obj)(**fields)
    if len(bad) > 3:
        assert bad not in str(refused.value)


@pytest.mark.parametrize(
    "where,value",
    [
        ("Node.kind", "database"),
        ("Edge.relation", "talks_to"),
        ("Origin.origin", "seen"),
        ("Citation.end", "middle"),
        ("Version.change_kind", "weights"),
        ("Version.how", "magic"),
        ("Outcome.outcome", "skipped"),
        ("Outcome.reason", "because"),
        ("ChangedNode.status", "maybe"),
        ("ChangedNode.kind_status", "odd"),
        ("NotOnMap.reason", "lost"),
        ("CoreReach.how", "luck"),
        ("WalkInput.door", "window"),
        ("SystemMap.form", "partial"),
        ("Walk.form", "partial"),
        ("PinNode.how", "magic"),
    ],
)
def test_gr1_10_an_object_built_with_a_word_outside_its_closed_list_is_refused(
    where: str, value: str
) -> None:
    cls_name, field = where.split(".")
    obj = instance(cls_name)
    with pytest.raises(mh.invalid()):
        type(obj)(**{**fields_of(obj), field: value})


@pytest.mark.parametrize(
    "where", ["Origin.as_of", "SpanFacts.at", "RunReach.at", "Walk.core_changed_at"]
)
def test_gr1_10_a_time_with_no_zone_is_refused_and_never_read_as_utc(where: str) -> None:
    from datetime import datetime

    cls_name, field = where.split(".")
    obj = instance(cls_name)
    with pytest.raises((*mh.invalid(), TypeError)):
        type(obj)(**{**fields_of(obj), field: datetime(2026, 11, 12, 11, 0)})


def test_gr1_10_an_edge_from_a_node_to_itself_is_refused_where_it_is_built() -> None:
    edge = instance("Edge")
    with pytest.raises(mh.invalid()):
        type(edge)(**{**fields_of(edge), "dependency": edge.dependent})
