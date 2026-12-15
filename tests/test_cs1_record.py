"""The record: `Change`, `Sighting`, `Scope`, `Evidence`, `Pin` (CS1.1 to CS1.14).

Each test's name carries the invariant it holds.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

import poisson_graph as pu
from tests import helpers as h
from tests import strategies as gen

# --- one of each object: by position, which is refused, and by keyword ------------------------

POSITIONAL = {
    "Scope": lambda: pu.Scope(0.5, True),
    "Evidence": lambda: pu.Evidence("Stable", {}),
    "Sighting": lambda: pu.Sighting("acme", "e1", h.T0, "exact", None),
    "Pin": lambda: pu.Pin("after", "image", "registry/pricing:9f3c"),
    "Change": lambda: pu.Change(
        "pricing",
        "code_deploy",
        "production",
        "c0",
        "c1",
        h.unknown_scope(),
        h.NONE,
        (h.sighting(),),
    ),
    "SourceInfo": lambda: pu.SourceInfo(
        "acme", frozenset({"code_deploy"}), frozenset({"poll"}), "exact", False, False
    ),
    "Intake": lambda: pu.Intake("acme", (), (), None, None),
    "Refused": lambda: pu.Refused("the kind is not one this source declared", "not_taken"),
}


def one_of(name: str) -> Any:
    if name == "Scope":
        return pu.Scope(fraction=0.5, random=True)
    if name == "Evidence":
        return pu.Evidence(word="Stable", detail={"checks": 3})
    if name == "Sighting":
        return h.sighting(evidence=pu.Evidence(word="Stable", detail={"checks": 3}))
    if name == "Pin":
        return pu.Pin(side="after", kind="image", ref="registry/pricing:9f3c")
    if name == "Change":
        return h.change(pinnable=h.BOTH)
    if name == "SourceInfo":
        return pu.SourceInfo(
            name="acme",
            kinds=frozenset({"code_deploy"}),
            modes=frozenset({"poll"}),
            precision="exact",
            pins=False,
            judges=False,
        )
    if name == "Intake":
        return pu.Intake(source="acme", changes=(), refused=(), error=None, covered=None)
    if name == "Refused":
        return pu.Refused(reason="the kind is not one this source declared", invariant="not_taken")
    if name == "LoadedSource":
        return h.load("PollOnly")
    if name == "Joined":
        return pu.join([h.change()])
    if name == "Conflict":
        joined = pu.join(
            [h.change(source="git", before="aaa"), h.change(source="hub", before="bbb")]
        )
        return joined.conflicts[0]
    if name == "Report":
        return h.kit().check_source(h.load("PollOnly"), window=(h.at(-10), h.at(10)))
    if name == "Failure":
        report = h.kit().check_source(
            h.load("Fake", poll=lambda *, since, until: [h.change(when=until)]),
            window=(h.at(-10), h.at(10)),
        )
        return report.failed[0]
    raise AssertionError(name)


BUILT_BY_KEYWORD = sorted(POSITIONAL)
EVERY_OBJECT = sorted(h.SURFACE["fields"])


# --- CS1.1 --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", EVERY_OBJECT)
def test_cs1_01_every_object_refuses_assignment_to_a_field(name: str) -> None:
    obj = one_of(name)
    for field in h.SURFACE["fields"][name] + h.SURFACE["derived"].get(name, []):
        with pytest.raises(h.FROZEN):
            setattr(obj, field, getattr(obj, field))


@pytest.mark.parametrize("name", EVERY_OBJECT)
def test_cs1_01_every_object_refuses_deletion_of_a_field(name: str) -> None:
    obj = one_of(name)
    for field in h.SURFACE["fields"][name]:
        with pytest.raises(h.FROZEN):
            delattr(obj, field)
        assert hasattr(obj, field)


@pytest.mark.parametrize("name", BUILT_BY_KEYWORD)
def test_cs1_01_every_object_refuses_a_positional_argument(name: str) -> None:
    assert one_of(name) is not None  # the keyword form builds
    with pytest.raises(h.bad_call()):
        POSITIONAL[name]()


# --- CS1.2 --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", BUILT_BY_KEYWORD)
def test_cs1_02_equal_fields_are_equal_and_hash_equal(name: str) -> None:
    a, b = one_of(name), one_of(name)
    assert a is not b
    assert a == b
    assert hash(a) == hash(b)
    assert len({a, b}) == 1


def test_cs1_02_a_change_is_hashable_with_evidence_and_several_sightings() -> None:
    def build() -> Any:
        evidence = pu.Evidence(word="Stable", detail={"findings": [{"n": 1}, {"n": 2}]})
        return h.change(
            pinnable=h.BOTH,
            sightings=(
                h.sighting(source="git", id="push-1"),
                h.sighting(
                    source="hub", id="dep-1", when=h.at(1), precision="minute", evidence=evidence
                ),
            ),
        )

    assert build() == build()
    assert hash(build()) == hash(build())
    assert {build(): "a"}[build()] == "a"


def test_cs1_02_a_different_field_is_a_different_object() -> None:
    base = h.change()
    assert base != h.change(before="other")
    assert base != h.change(pinnable={"after"})
    assert base != h.change(scope=pu.Scope(fraction=0.5, random=True))
    assert base != h.change(when=h.at(1))
    assert base != h.change(evidence=pu.Evidence(word="Stable", detail={}))
    assert pu.Evidence(word="Stable", detail={"a": 1}) != pu.Evidence(
        word="Stable", detail={"a": 2}
    )
    assert pu.Scope(fraction=0.5, random=True) != pu.Scope(fraction=0.5, random=False)
    assert pu.Scope(fraction=0.5, random=None) != pu.Scope(fraction=0.5, random=False)


# --- CS1.3 --------------------------------------------------------------------------------


def test_cs1_03_kinds_holds_exactly_the_eight_words() -> None:
    assert isinstance(pu.KINDS, frozenset)
    assert pu.KINDS == frozenset(
        {"code_deploy", "model", "prompt", "tool_schema", "index", "memory", "flag", "config"}
    )


@pytest.mark.parametrize("kind", sorted(h.ALL_KINDS))
def test_cs1_03_each_of_the_eight_kinds_builds(kind: str) -> None:
    assert h.change(kind=kind).kind == kind


@pytest.mark.parametrize("kind", ["deploy", "CODE_DEPLOY", "memory_store", "banana"])
def test_cs1_03_a_kind_outside_kinds_is_refused_naming_the_value(kind: str) -> None:
    with pytest.raises(pu.InvalidChange) as refused:
        h.change(kind=kind)
    assert isinstance(refused.value, ValueError)
    assert isinstance(refused.value, pu.ChangeError)
    assert kind in str(refused.value)


@pytest.mark.parametrize("kind", ["", None, 3, ("prompt",)])
def test_cs1_03_a_kind_that_is_not_text_is_refused(kind: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(kind=kind)


# --- CS1.4 --------------------------------------------------------------------------------

NOT_AN_IDENTIFIER = [
    pytest.param("", id="empty"),
    pytest.param("x" * 201, id="201-characters"),
    pytest.param("new checkout flow", id="space"),
    pytest.param("line\nbreak", id="line-break"),
    pytest.param("tab\there", id="tab"),
    pytest.param("nul\x00", id="control-character"),
    pytest.param("del\x7f", id="0x7f"),
    pytest.param("café", id="non-ascii"),
    pytest.param(" lead", id="leading-space"),
    pytest.param(b"bytes", id="bytes"),
    pytest.param(17, id="number"),
    pytest.param(("a",), id="tuple"),
]

IDENTIFIER_FIELDS = {
    "service": lambda v: h.change(service=v),
    "environment": lambda v: h.change(environment=v),
    "before": lambda v: h.change(before=v),
    "after": lambda v: h.change(after=v),
    "Sighting.source": lambda v: h.sighting(source=v),
    "Sighting.id": lambda v: h.sighting(id=v),
    "Evidence.word": lambda v: pu.Evidence(word=v, detail={}),
    "Pin.ref": lambda v: pu.Pin(side="after", kind="image", ref=v),
}


@pytest.mark.parametrize("field", sorted(IDENTIFIER_FIELDS))
@pytest.mark.parametrize("value", NOT_AN_IDENTIFIER)
def test_cs1_04_each_identifier_field_refuses_what_is_not_an_identifier(
    field: str, value: Any
) -> None:
    with pytest.raises(pu.InvalidChange):
        IDENTIFIER_FIELDS[field](value)


@pytest.mark.parametrize("field", sorted(IDENTIFIER_FIELDS))
@pytest.mark.parametrize(
    "value",
    [
        "x",
        "x" * 200,
        "!",
        "~",
        "sha256:9f3c/img@v1.2-rc_3",
        "".join(chr(c) for c in range(0x21, 0x7F)),
    ],
)
def test_cs1_04_each_identifier_field_takes_1_to_200_printable_ascii(
    field: str, value: str
) -> None:
    assert IDENTIFIER_FIELDS[field](value) is not None


@pytest.mark.parametrize(
    "field",
    [
        "service",
        "environment",
        "after",
        "Sighting.source",
        "Sighting.id",
        "Evidence.word",
        "Pin.ref",
    ],
)
def test_cs1_04_none_is_refused_everywhere_but_before(field: str) -> None:
    with pytest.raises(pu.InvalidChange):
        IDENTIFIER_FIELDS[field](None)


def test_cs1_04_before_may_be_none() -> None:
    assert h.change(before=None).before is None


# --- CS1.5 --------------------------------------------------------------------------------


def test_cs1_05_a_change_that_changed_nothing_is_refused() -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(before="c1", after="c1")


# --- CS1.6 --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "when",
    [
        pytest.param(datetime(2026, 11, 12, 14, 0, 0), id="naive"),
        pytest.param(
            datetime(2026, 11, 12, 14, 0, 0, tzinfo=timezone(timedelta(hours=2))), id="plus-two"
        ),
        pytest.param(
            datetime(2026, 11, 12, 14, 0, 0, tzinfo=timezone(timedelta(minutes=-1))),
            id="minus-a-minute",
        ),
        pytest.param("2026-11-12T14:00:00Z", id="text"),
        pytest.param(1794492000, id="integer"),
        pytest.param(1794492000.0, id="float"),
        pytest.param(None, id="none"),
    ],
)
def test_cs1_06_a_time_that_is_not_aware_utc_is_refused(when: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Sighting(source="acme", id="e1", effective_at=when, precision="exact", evidence=None)


def test_cs1_06_a_sighting_with_no_time_cannot_be_built() -> None:
    with pytest.raises(h.bad_call()):
        pu.Sighting(source="acme", id="e1", precision="exact", evidence=None)


@pytest.mark.parametrize("zone", [UTC, timezone(timedelta(0))])
def test_cs1_06_an_aware_time_with_a_zero_offset_builds(zone: Any) -> None:
    when = datetime(2026, 11, 12, 14, 3, 10, tzinfo=zone)
    assert h.sighting(when=when).effective_at == when


# --- CS1.7 --------------------------------------------------------------------------------


def test_cs1_07_precisions_are_the_three_words_best_first() -> None:
    assert pu.PRECISIONS == ("exact", "minute", "approximate")


def test_cs1_07_a_sighting_built_without_a_precision_is_refused() -> None:
    with pytest.raises(h.bad_call()):
        pu.Sighting(source="acme", id="e1", effective_at=h.T0, evidence=None)


@pytest.mark.parametrize("precision", [None, "", "second", "EXACT", "hour", 0])
def test_cs1_07_a_precision_outside_precisions_is_refused(precision: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        h.sighting(precision=precision)


@pytest.mark.parametrize("precision", ["exact", "minute", "approximate"])
def test_cs1_07_each_precision_builds_and_is_what_was_given(precision: str) -> None:
    assert h.sighting(precision=precision).precision == precision


# --- CS1.8 --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fraction",
    [0, 0.0, -0.25, 1.0000001, 2, math.nan, math.inf, -math.inf, True, False, "0.5", None],
)
def test_cs1_08_a_fraction_outside_zero_to_one_is_refused(fraction: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Scope(fraction=fraction, random=None)


@pytest.mark.parametrize("fraction", [1e-9, 0.01, 0.5, 0.999999, 1.0])
def test_cs1_08_a_fraction_in_zero_to_one_builds(fraction: float) -> None:
    assert pu.Scope(fraction=fraction, random=None).fraction == fraction


def test_cs1_08_random_has_no_default() -> None:
    with pytest.raises(h.bad_call()):
        pu.Scope(fraction=0.5)


@pytest.mark.parametrize("random", [True, False, None])
def test_cs1_08_random_is_true_false_or_none(random: Any) -> None:
    assert pu.Scope(fraction=0.5, random=random).random is random


@pytest.mark.parametrize("random", ["yes", "random", 0.5, "True"])
def test_cs1_08_random_that_is_not_true_false_or_none_is_refused(random: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Scope(fraction=0.5, random=random)


def test_cs1_08_all_traffic_is_not_a_random_split() -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Scope(fraction=1.0, random=True)
    assert pu.Scope(fraction=1.0, random=False).random is False
    assert pu.Scope(fraction=1.0, random=None).random is None


# --- CS1.9 --------------------------------------------------------------------------------


def test_cs1_09_a_change_with_no_sighting_is_refused() -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(sightings=())


def test_cs1_09_a_change_built_without_sightings_is_refused() -> None:
    with pytest.raises(h.bad_call()):
        pu.Change(
            service="pricing",
            kind="code_deploy",
            environment="production",
            before="c0",
            after="c1",
            scope=h.unknown_scope(),
            pinnable=h.NONE,
        )


@pytest.mark.parametrize(
    "not_a_sighting", [None, "acme:e1", {"source": "acme", "id": "e1"}, ("acme", "e1")]
)
def test_cs1_09_something_that_is_not_a_sighting_is_refused(not_a_sighting: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(sightings=(h.sighting(), not_a_sighting))


def test_cs1_09_sightings_are_held_as_a_tuple_of_sightings() -> None:
    held = h.change().sightings
    assert isinstance(held, tuple)
    assert len(held) == 1
    assert isinstance(held[0], pu.Sighting)


def test_cs1_09_two_sightings_sharing_source_and_id_are_refused() -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(
            sightings=(
                h.sighting(source="hub", id="d1"),
                h.sighting(source="hub", id="d1", when=h.at(1)),
            )
        )


def test_cs1_09_sightings_sharing_only_source_or_only_id_build() -> None:
    same_source = h.change(
        sightings=(h.sighting(source="hub", id="d1"), h.sighting(source="hub", id="d2"))
    )
    same_id = h.change(
        sightings=(h.sighting(source="git", id="evt-7"), h.sighting(source="hub", id="evt-7"))
    )
    assert len(same_source.sightings) == 2
    assert len(same_id.sightings) == 2


# --- CS1.10 -------------------------------------------------------------------------------


def test_cs1_10_pinnable_has_no_default() -> None:
    with pytest.raises(h.bad_call()):
        pu.Change(
            service="pricing",
            kind="code_deploy",
            environment="production",
            before="c0",
            after="c1",
            scope=h.unknown_scope(),
            sightings=(h.sighting(),),
        )


@pytest.mark.parametrize("sides", [(), ("before",), ("after",), ("before", "after")])
def test_cs1_10_pinnable_is_a_frozenset_of_sides(sides: tuple[str, ...]) -> None:
    held = h.change(pinnable=sides).pinnable
    assert isinstance(held, frozenset)
    assert held == frozenset(sides)


@pytest.mark.parametrize(
    "sides", [frozenset({"both"}), frozenset({"after", "now"}), frozenset({""}), frozenset({None})]
)
def test_cs1_10_a_side_that_is_neither_before_nor_after_is_refused(sides: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Change(
            service="pricing",
            kind="code_deploy",
            environment="production",
            before="c0",
            after="c1",
            scope=h.unknown_scope(),
            pinnable=sides,
            sightings=(h.sighting(),),
        )


@pytest.mark.parametrize("not_a_set", [None, "after", True])
def test_cs1_10_pinnable_that_is_not_a_set_of_sides_is_refused(not_a_set: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Change(
            service="pricing",
            kind="code_deploy",
            environment="production",
            before="c0",
            after="c1",
            scope=h.unknown_scope(),
            pinnable=not_a_set,
            sightings=(h.sighting(),),
        )


@pytest.mark.parametrize("sides", [("before",), ("before", "after")])
def test_cs1_10_before_cannot_be_pinned_when_no_source_knows_it(sides: tuple[str, ...]) -> None:
    with pytest.raises(pu.InvalidChange):
        h.change(before=None, pinnable=sides)
    assert h.change(before=None, pinnable=("after",)).pinnable == frozenset({"after"})


# --- CS1.11 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "detail",
    [
        pytest.param(None, id="none"),
        pytest.param([("a", 1)], id="list"),
        pytest.param("{}", id="text"),
        pytest.param({"when": datetime(2026, 11, 12, tzinfo=UTC)}, id="datetime-value"),
        pytest.param({"s": {1, 2}}, id="set-value"),
        pytest.param({"o": object()}, id="object-value"),
        pytest.param({"b": b"bytes"}, id="bytes-value"),
        pytest.param({1: "a"}, id="number-key-reads-back-as-text"),
        pytest.param({"t": (1, 2)}, id="tuple-reads-back-as-list"),
        pytest.param({"deep": [{"n": math.nan}]}, id="nan-does-not-read-back-equal"),
        pytest.param({"deep": {"x": {"y": {3: 4}}}}, id="bad-key-three-levels-down"),
    ],
)
def test_cs1_11_detail_that_does_not_survive_json_is_refused(detail: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Evidence(word="Failing", detail=detail)


def test_cs1_11_detail_that_survives_json_is_kept_whole() -> None:
    detail = {
        "findings": [{"rule": "latency", "p95": 1.25, "ok": False, "note": None}],
        "n": 3,
        "é": "☃",
    }
    assert h.plain(pu.Evidence(word="Failing", detail=detail).detail) == detail


def test_cs1_11_changing_what_was_passed_in_changes_nothing() -> None:
    given_detail: dict[str, Any] = {"findings": [{"rule": "latency"}], "inner": {"n": 1}}
    evidence = pu.Evidence(word="Failing", detail=given_detail)
    twin = pu.Evidence(
        word="Failing", detail={"findings": [{"rule": "latency"}], "inner": {"n": 1}}
    )
    before_hash = hash(evidence)

    given_detail["added"] = True
    given_detail["findings"].append({"rule": "errors"})
    given_detail["findings"][0]["rule"] = "changed"
    given_detail["inner"]["n"] = 2

    assert h.plain(evidence.detail) == {"findings": [{"rule": "latency"}], "inner": {"n": 1}}
    assert evidence == twin
    assert hash(evidence) == before_hash


def test_cs1_11_what_detail_returns_cannot_change_the_object() -> None:
    original = {"findings": [{"rule": "latency"}], "inner": {"n": 1}}
    evidence = pu.Evidence(word="Failing", detail=original)
    twin = pu.Evidence(word="Failing", detail=original)

    def attempt(act: Any) -> None:
        try:
            act()
        except (TypeError, AttributeError, KeyError):
            pass

    attempt(lambda: evidence.detail.__setitem__("added", True))
    attempt(lambda: evidence.detail.pop("inner"))
    attempt(lambda: evidence.detail.clear())
    attempt(lambda: evidence.detail["inner"].__setitem__("n", 2))
    attempt(lambda: evidence.detail["findings"].append({"rule": "errors"}))
    attempt(lambda: evidence.detail["findings"][0].__setitem__("rule", "changed"))

    assert h.plain(evidence.detail) == original
    assert evidence == twin


# --- CS1.12 -------------------------------------------------------------------------------


def test_cs1_12_sides_and_pin_kinds_are_the_documented_ones() -> None:
    assert pu.SIDES == ("before", "after")
    assert isinstance(pu.PIN_KINDS, frozenset)
    assert pu.PIN_KINDS == frozenset(
        {"image", "commit", "snapshot", "variant", "hash", "recording"}
    )


@pytest.mark.parametrize("side", ["before", "after"])
@pytest.mark.parametrize("kind", sorted(h.SURFACE["pin_kinds"]))
def test_cs1_12_every_side_and_pin_kind_builds(side: str, kind: str) -> None:
    pin = pu.Pin(side=side, kind=kind, ref="r1")
    assert (pin.side, pin.kind, pin.ref) == (side, kind, "r1")


@pytest.mark.parametrize("side", ["both", "BEFORE", "", None, 0])
def test_cs1_12_a_pin_side_outside_sides_is_refused(side: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Pin(side=side, kind="image", ref="r1")


@pytest.mark.parametrize("kind", ["code_deploy", "container", "", None, 0])
def test_cs1_12_a_pin_kind_outside_pin_kinds_is_refused(kind: Any) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.Pin(side="after", kind=kind, ref="r1")


# --- CS1.13 -------------------------------------------------------------------------------


def test_cs1_13_the_key_of_a_known_change_is_the_formula_s() -> None:
    c = h.change(environment="production", service="pricing", kind="code_deploy", after="9f3c")
    assert c.key == h.expected_key(
        environment="production", service="pricing", kind="code_deploy", after="9f3c"
    )
    assert re.fullmatch(r"[0-9a-f]{16}", c.key)


def test_cs1_13_each_field_is_closed_by_its_own_zero_byte() -> None:
    # Without the 0x00 after each field, "ab" + "c" and "a" + "bc" would give one key.
    assert (
        h.change(environment="ab", service="c").key != h.change(environment="a", service="bc").key
    )
    assert (
        h.change(service="pricing", after="x1").key != h.change(service="pricingx", after="1").key
    )


@given(parts=gen.key_fields(), other=gen.rest_of_a_change(), another=gen.rest_of_a_change())
def test_cs1_13_the_key_is_the_formula_and_ignores_everything_else(
    parts: Any, other: Any, another: Any
) -> None:
    a = gen.build(parts, other)
    b = gen.build(parts, another)
    assert a.key == h.expected_key(**parts)
    assert re.fullmatch(r"[0-9a-f]{16}", a.key)
    assert a.key == b.key


@pytest.mark.parametrize("field", gen.KEY_FIELDS)
def test_cs1_13_two_changes_alike_in_three_key_fields_have_different_keys(field: str) -> None:
    parts = {"environment": "production", "service": "pricing", "kind": "prompt", "after": "h1"}
    moved = {**parts, field: gen.POOL[field][1]}
    assert h.change(**parts, before=None).key != h.change(**moved, before=None).key


@given(
    parts=gen.key_fields(),
    others=gen.key_fields(),
    field=st.sampled_from(gen.KEY_FIELDS),
    rest=gen.rest_of_a_change(),
)
def test_cs1_13_changing_any_one_of_the_four_changes_the_key(
    parts: Any, others: Any, field: str, rest: Any
) -> None:
    assume(others[field] != parts[field])
    moved_parts = {**parts, field: others[field]}
    base = gen.build(parts, rest)
    moved = gen.build(moved_parts, rest)
    assert base.key != moved.key
    assert moved.key == h.expected_key(**moved_parts)


def test_cs1_13_the_key_cannot_be_set() -> None:
    with pytest.raises(h.bad_call()):
        pu.Change(
            service="pricing",
            kind="code_deploy",
            environment="production",
            before="c0",
            after="c1",
            scope=h.unknown_scope(),
            pinnable=h.NONE,
            sightings=(h.sighting(),),
            key="0" * 16,
        )


# --- CS1.14 -------------------------------------------------------------------------------


def test_cs1_14_a_change_with_one_sighting_reads_its_time_precision_and_source() -> None:
    c = h.change(source="hub", when=h.at(3), precision="minute")
    assert c.effective_at == h.at(3)
    assert c.precision == "minute"
    assert c.sources == ("hub",)


def test_cs1_14_the_best_sighting_gives_the_time_and_precision_however_they_were_given() -> None:
    late_exact = h.sighting(source="otel", id="x1", when=h.at(9), precision="exact")
    early_exact = h.sighting(source="git", id="push-1", when=h.at(5), precision="exact")
    early_minute = h.sighting(source="hub", id="dep-1", when=h.at(1), precision="minute")
    earliest_rough = h.sighting(source="git", id="older", when=h.at(-30), precision="approximate")
    given_out_of_order = (earliest_rough, early_minute, late_exact, early_exact)

    c = h.change(sightings=given_out_of_order)

    assert c.sightings == (early_exact, late_exact, early_minute, earliest_rough)
    assert c.effective_at == h.at(5)
    assert c.precision == "exact"
    assert c.sources == ("git", "otel", "hub")
    assert c == h.change(sightings=tuple(reversed(given_out_of_order)))


def test_cs1_14_ties_on_precision_and_time_fall_to_source_then_id() -> None:
    a = h.sighting(source="hub", id="b")
    b = h.sighting(source="git", id="z")
    c = h.sighting(source="hub", id="a")
    assert h.change(sightings=(a, b, c)).sightings == (b, c, a)
    assert h.change(sightings=(a, b, c)).sources == ("git", "hub")


@given(sightings=gen.distinct_sightings())
def test_cs1_14_sightings_are_always_in_their_documented_order(sightings: Any) -> None:
    c = h.change(sightings=tuple(sightings))
    ordered = tuple(sorted(sightings, key=h.sighting_order))
    assert c.sightings == ordered
    assert (c.effective_at, c.precision) == (ordered[0].effective_at, ordered[0].precision)
    assert c.sources == tuple(dict.fromkeys(s.source for s in ordered))
