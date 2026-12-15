"""The public surface of `poisson_graph.sets`, held as a fixture (CS4.51).

`tests/fixtures/sets_surface.json` is the list of public names, the fields of every object
(`Step` with its field `late`), the derived fields, the three lists of words, and each function's
parameters. A name or field removed or renamed fails here; one added passes only when the fixture
is changed in the same commit. CS4.51 is checked this way: the names are exactly the list, and
every object has exactly its fields, so there is nowhere for a verdict, a rate or a ranking to be.

The module's own public attributes are only the 22 names, modules and `annotations` aside.
"""

from __future__ import annotations

import inspect
import types
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import sets_helpers as sh
from tests.sets_helpers import S, at, ch

F = sh.SURFACE
VERDICT_WORDS = (
    "verdict",
    "rate",
    "p_value",
    "pvalue",
    "caused",
    "cause",
    "blame",
    "rank",
    "score",
    "culprit",
    "suspect",
    "guilty",
)


def test_cs4_51_the_fixture_is_the_documented_list() -> None:
    assert len(F["names"]) == len(set(F["names"])) == 22
    assert sorted(F["fields"]) == sorted(
        [
            "Measured",
            "BeforePoint",
            "Close",
            "Step",
            "Candidate",
            "RolledBack",
            "Held",
            "Gap",
            "Refusals",
            "ChangeSet",
        ]
    )
    assert F["fields"]["Step"] == ["change", "at", "precision", "late"]
    assert F["signatures"]["close_time"] == [
        "changes",
        "environment",
        "before",
        "quiet",
        "longest_wait",
    ]


def test_cs4_51_the_public_names_are_exactly_the_documented_ones() -> None:
    sets = S()
    assert sorted(sets.__all__) == sorted(F["names"])
    assert len(sets.__all__) == len(set(sets.__all__))
    public = {n: getattr(sets, n) for n in dir(sets) if not n.startswith("_")}
    extra = sorted(
        n
        for n, v in public.items()
        if n not in F["names"]
        and not isinstance(v, types.ModuleType)
        and type(v).__name__ != "_Feature"
    )
    assert extra == []
    assert [n for n in F["names"] if n not in public] == []


def test_cs4_51_no_name_is_added_to_the_package_s_top_level() -> None:
    assert not (set(F["names"]) - {"to_json", "from_json", "public"}) & set(dir(pu))
    for name in ("to_json", "from_json", "public"):
        assert getattr(pu, name) is not getattr(S(), name)


def test_cs4_51_the_constants_are_the_fixture_s() -> None:
    sets = S()
    assert sets.CHANGE_SET_FORMAT == F["format"]
    assert sets.CLOSED_BY == tuple(F["closed_by"])
    assert sets.HELD_REASONS == tuple(F["held_reasons"])
    assert sets.GAP_REASONS == tuple(F["gap_reasons"])
    for constant in (sets.CLOSED_BY, sets.HELD_REASONS, sets.GAP_REASONS):
        assert isinstance(constant, tuple)


def test_cs4_51_the_error_is_cs1_s_kind() -> None:
    sets = S()
    assert issubclass(sets.InvalidChangeSet, pu.ChangeError)
    assert issubclass(sets.InvalidChangeSet, ValueError)


def instance(name: str) -> Any:
    sets = S()
    c1 = ch("v0", "v1", 5)
    step = sets.Step(change=c1, at=at(5), precision="exact", late=False)
    made = {
        "Measured": lambda: sets.Measured(service="pricing", kind="code_deploy", version="v0"),
        "BeforePoint": lambda: sh.before_point({sh.PRICING: "v0"}),
        "Close": lambda: sh.by_measurement(),
        "Step": lambda: step,
        "Candidate": lambda: sets.Candidate(
            service="pricing", kind="code_deploy", before="v0", after="v1", steps=(step,)
        ),
        "RolledBack": lambda: sets.RolledBack(
            service="pricing",
            kind="code_deploy",
            version="v0",
            steps=(
                step,
                sets.Step(change=ch("v1", "v0", 9), at=at(9), precision="exact", late=False),
            ),
        ),
        "Held": lambda: sets.Held(change=c1, reason="order_unknown"),
        "Gap": lambda: sets.Gap(source="git", since=sh.B0, until=sh.C0, why="not_polled"),
        "Refusals": lambda: sets.Refusals(source="git", count=1),
        "ChangeSet": lambda: sh.build([c1]),
    }
    return made[name]()


@pytest.mark.parametrize("name", sorted(F["fields"]))
def test_cs4_51_every_object_has_exactly_its_fields(name: str) -> None:
    obj = instance(name)
    expected = sorted(F["fields"][name] + F["derived"].get(name, []))
    assert h.public_attrs(obj) == expected


@pytest.mark.parametrize("name", sorted(F["fields"]))
def test_cs4_51_no_object_carries_a_verdict_a_rate_or_a_ranking(name: str) -> None:
    for field in h.public_attrs(instance(name)):
        assert not any(word in field.lower() for word in VERDICT_WORDS), field
    for public_name in F["names"]:
        assert not any(word in public_name.lower() for word in VERDICT_WORDS), public_name


@pytest.mark.parametrize("name", sorted(F["signatures"]))
def test_cs4_51_every_function_takes_the_documented_arguments_after_the_first_by_keyword_and_none_has_a_default(
    name: str,
) -> None:
    params = list(inspect.signature(getattr(S(), name)).parameters.values())
    assert [p.name for p in params] == F["signatures"][name]
    assert params[0].kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params[1:])
    assert all(p.default is inspect.Parameter.empty for p in params)
