"""The public surface, held as a fixture (CS1.31 and CS1.41).

`tests/fixtures/public_surface.json` lists the public names and the fields of every public
object. A name or field removed or renamed fails here; one added passes only when the fixture is
changed in the same commit.

CS1.31 is checked two ways: the public names are exactly the list, and a change has exactly its
fields, so there is nowhere for a verdict, a rate or a ranking to be.
"""

from __future__ import annotations

import inspect
import pickle
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests.test_cs1_record import one_of

S = h.SURFACE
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
)


def test_cs1_41_the_fixture_is_the_documented_list() -> None:
    assert len(S["names"]) == 34
    assert len(set(S["names"])) == 34
    assert len(S["testing_names"]) == 4
    assert len(S["kinds"]) == 8
    assert sorted(S["fields"]) == sorted(
        [
            "Scope",
            "Evidence",
            "Sighting",
            "Pin",
            "Change",
            "SourceInfo",
            "Intake",
            "Refused",
            "Joined",
            "Conflict",
            "LoadedSource",
            "Report",
            "Failure",
        ]
    )


def test_cs1_41_the_interface_version_is_one() -> None:
    assert pu.CHANGE_SOURCE_INTERFACE_VERSION == 1
    assert type(pu.CHANGE_SOURCE_INTERFACE_VERSION) is int
    assert pu.CHANGE_SOURCE_INTERFACE_VERSION == S["interface_version"]


def test_cs1_41_the_constants_are_the_fixture_s() -> None:
    assert pu.CHANGE_FORMAT == S["format"]
    assert pu.KINDS == frozenset(S["kinds"])
    assert pu.PRECISIONS == tuple(S["precisions"])
    assert pu.SIDES == tuple(S["sides"])
    assert pu.PIN_KINDS == frozenset(S["pin_kinds"])
    for constant in (pu.KINDS, pu.PIN_KINDS):
        assert isinstance(constant, frozenset)
    for constant in (pu.PRECISIONS, pu.SIDES):
        assert isinstance(constant, tuple)


@pytest.mark.parametrize("name", S["names"])
def test_cs1_41_every_public_name_is_there(name: str) -> None:
    assert hasattr(pu, name)


def test_cs1_41_the_kit_s_public_names_are_exactly_the_documented_ones() -> None:
    kit = h.kit()
    assert sorted(kit.__all__) == sorted(S["testing_names"])
    for name in S["testing_names"]:
        assert hasattr(kit, name)


@pytest.mark.parametrize("name", sorted(S["fields"]))
def test_cs1_41_every_object_has_exactly_its_fields(name: str) -> None:
    obj = one_of(name)
    expected = sorted(S["fields"][name] + S["derived"].get(name, []))
    assert h.public_attrs(obj) == expected


def test_cs1_31_every_field_of_a_change_has_its_documented_type() -> None:
    c = one_of("Change")
    assert isinstance(c.key, str)
    assert isinstance(c.sources, tuple)
    assert isinstance(c.sightings, tuple)
    assert isinstance(c.pinnable, frozenset)


def test_cs1_31_nothing_public_carries_a_verdict_a_rate_or_a_ranking() -> None:
    names = [*pu.__all__, *h.kit().__all__]
    for kind in sorted(S["fields"]):
        names.extend(h.public_attrs(one_of(kind)))
    assert len(names) > 40
    for name in names:
        for word in VERDICT_WORDS:
            assert word not in name.lower(), name


@pytest.mark.parametrize("name", sorted(S["signatures"]))
def test_cs1_41_every_function_takes_what_is_documented(name: str) -> None:
    assert signature_of(getattr(pu, name)) == S["signatures"][name]


@pytest.mark.parametrize("name", sorted(S["testing_signatures"]))
def test_cs1_41_the_kit_s_callables_take_what_is_documented(name: str) -> None:
    assert signature_of(getattr(h.kit(), name)) == S["testing_signatures"][name]


def signature_of(thing: Any) -> dict[str, list[str]]:
    parameters = inspect.signature(thing).parameters.values()
    assert not [p for p in parameters if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    return {
        "positional": [
            p.name for p in parameters if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ],
        "keyword_only": [p.name for p in parameters if p.kind == p.KEYWORD_ONLY],
    }


KIT_DEFAULTS: dict[str, dict[str, Any]] = {
    "ScriptedSource": {"polls": (), "pushes": (), "pins": (), "evidences": (), "raises": None},
    "check_source": {"sample_push": None, "window": None, "markers": ()},
}


def test_cs1_41_only_settings_and_the_kit_s_options_have_defaults() -> None:
    for name in S["signatures"]:
        for p in inspect.signature(getattr(pu, name)).parameters.values():
            if (name, p.name) == ("load_source", "settings"):
                assert p.default is None
            else:
                assert p.default is inspect.Parameter.empty, f"{name}({p.name})"
    assert sorted(KIT_DEFAULTS) == sorted(S["testing_signatures"])
    for name, options in KIT_DEFAULTS.items():
        defaults = {
            p.name: p.default
            for p in inspect.signature(getattr(h.kit(), name)).parameters.values()
            if p.default is not inspect.Parameter.empty
        }
        assert defaults == options, name


@pytest.mark.parametrize("method", sorted(S["protocol_methods"]))
def test_cs1_41_the_interface_has_the_five_keyword_only_methods(method: str) -> None:
    assert h.public_attrs(pu.ChangeSource) == sorted(S["protocol_methods"])
    taken = signature_of(getattr(pu.ChangeSource, method))
    assert taken == {"positional": ["self"], "keyword_only": S["protocol_methods"][method]}


@pytest.mark.parametrize("name", sorted(S["errors"]))
def test_cs1_41_every_error_is_the_documented_kind_of_error(name: str) -> None:
    error = getattr(pu, name)
    assert isinstance(error, type)
    assert issubclass(error, Exception)
    for base in S["errors"][name]:
        parent = (
            Exception
            if base == "Exception"
            else ValueError
            if base == "ValueError"
            else getattr(pu, base)
        )
        assert issubclass(error, parent)
    if name not in ("InvalidChange", "ChangeError"):
        assert not issubclass(error, ValueError)
    for other in S["errors"]:
        if other not in (name, "ChangeError") and name != "ChangeError":
            assert not issubclass(error, getattr(pu, other)), f"{name} is a {other}"


def test_cs1_41_an_instrument_error_carries_its_source_and_when_it_happened() -> None:
    loaded = h.load("Fake", pin="not a pin")
    with pytest.raises(pu.InstrumentError) as failed:
        h.run_pin(loaded, change=h.change(pinnable=h.BOTH), side="after")
    for attribute in S["instrument_error_carries"]:
        assert hasattr(failed.value, attribute)
    assert failed.value.source == "acme"
    assert failed.value.during in S["during"]
    assert h.one_line(str(failed.value))


def test_cs1_an_instrument_error_survives_a_pickle_round_trip() -> None:
    error = pu.InstrumentError("the source raised while polling", source="acme", during="poll")
    copy = pickle.loads(pickle.dumps(error))
    assert type(copy) is pu.InstrumentError
    assert copy is not error
    assert copy == error
    assert (str(copy), copy.source, copy.during) == (
        "the source raised while polling",
        "acme",
        "poll",
    )
