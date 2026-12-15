"""The objects of change sets and what they refuse (CS4.8, CS4.9, CS4.11, CS4.12, CS4.14).

`Step` has the field `late`. A `ChangeSet` is only ever made by `build` or `from_json`, so its
checks start from one `build` made.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import sets_helpers as sh
from tests.sets_helpers import S, at, ch

FROZEN = (AttributeError, TypeError, dataclasses.FrozenInstanceError)


def one(name: str, **changes: Any) -> Any:
    """A valid change-set object, with any field replaced."""
    sets = S()
    c1 = ch("v0", "v1", 5, pinnable=("before", "after"))
    c2 = ch("v1", "v2", 10, pinnable=("after",))
    step1 = sets.Step(change=c1, at=at(5), precision="exact", late=False)
    step2 = sets.Step(change=c2, at=at(10), precision="exact", late=False)
    fields: dict[str, dict[str, Any]] = {
        "Measured": dict(service="pricing", kind="code_deploy", version="v0"),
        "BeforePoint": dict(
            at=sh.B0,
            ref="run-0",
            measured=(sets.Measured(service="pricing", kind="code_deploy", version="v0"),),
        ),
        "Close": dict(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST),
        "Step": dict(change=c1, at=at(5), precision="exact", late=False),
        "Candidate": dict(
            service="pricing", kind="code_deploy", before="v0", after="v2", steps=(step1, step2)
        ),
        "RolledBack": dict(
            service="pricing",
            kind="code_deploy",
            version="v0",
            steps=(
                step1,
                sets.Step(change=ch("v1", "v0", 12), at=at(12), precision="exact", late=False),
            ),
        ),
        "Held": dict(change=c1, reason="order_unknown"),
        "Gap": dict(source="git", since=sh.B0, until=sh.C0, why="not_polled"),
        "Refusals": dict(source="git", count=2),
    }
    values = {**fields[name], **changes}
    return getattr(sets, name)(**values)


OBJECTS = [
    "Measured",
    "BeforePoint",
    "Close",
    "Step",
    "Candidate",
    "RolledBack",
    "Held",
    "Gap",
    "Refusals",
]


def a_set() -> Any:
    return sh.build(
        [ch("v0", "v1", 5), sh.approx("v1", "v2", 29)],
        before=sh.before_point({sh.PRICING: "v0"}),
        sources=[sh.source_info("hub")],
    )


def field_names(name: str) -> list[str]:
    return list(sh.SURFACE["fields"][name])


# --- CS4.8 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", OBJECTS)
def test_cs4_08_every_object_refuses_assignment_and_deletion(name: str) -> None:
    obj = one(name)
    for field in field_names(name):
        with pytest.raises(FROZEN):
            setattr(obj, field, getattr(obj, field))
        with pytest.raises(FROZEN):
            delattr(obj, field)


def test_cs4_08_a_set_refuses_assignment_and_deletion() -> None:
    s = a_set()
    for field in [*field_names("ChangeSet"), "id", "empty"]:
        with pytest.raises(FROZEN):
            setattr(s, field, getattr(s, field))
    for field in field_names("ChangeSet"):
        with pytest.raises(FROZEN):
            delattr(s, field)


@pytest.mark.parametrize("name", OBJECTS)
def test_cs4_08_every_object_refuses_a_positional_argument(name: str) -> None:
    obj = one(name)
    values = [getattr(obj, f) for f in field_names(name)]
    with pytest.raises(sh.bad_call()):
        type(obj)(*values)


def test_cs4_08_a_set_refuses_a_positional_argument() -> None:
    s = a_set()
    with pytest.raises(sh.bad_call()):
        type(s)(*[getattr(s, f) for f in field_names("ChangeSet")])


@pytest.mark.parametrize("name", OBJECTS)
def test_cs4_08_every_object_refuses_a_missing_field(name: str) -> None:
    obj = one(name)
    for field in field_names(name):
        values = {f: getattr(obj, f) for f in field_names(name) if f != field}
        with pytest.raises(sh.bad_call()):
            type(obj)(**values)


@pytest.mark.parametrize("name", OBJECTS)
def test_cs4_08_equal_fields_are_equal_and_hash_equal(name: str) -> None:
    a, b = one(name), one(name)
    assert a == b
    assert hash(a) == hash(b)
    assert len({a, b}) == 1


def test_cs4_08_equal_sets_are_equal_and_hash_equal() -> None:
    a, b = a_set(), a_set()
    assert a is not b
    assert a == b
    assert hash(a) == hash(b)


@pytest.mark.parametrize(
    "name, field, other",
    [
        ("Measured", "version", "v9"),
        ("BeforePoint", "ref", "run-9"),
        ("Close", "at", sh.C0 + timedelta(minutes=1)),
        ("Step", "late", True),
        ("Step", "precision", "minute"),
        ("Candidate", "before", "v7"),
        ("RolledBack", "service", "search"),
        ("Held", "reason", "straddles_close"),
        ("Gap", "why", "error"),
        ("Refusals", "count", 3),
    ],
)
def test_cs4_08_a_different_field_is_a_different_object(name: str, field: str, other: Any) -> None:
    assert one(name) != one(name, **{field: other})


# --- CS4.9 ---------------------------------------------------------------------------------------

NOT_UTC = [
    pytest.param(datetime(2026, 11, 12, 14, 0), id="naive"),
    pytest.param(
        datetime(2026, 11, 12, 15, 0, tzinfo=timezone(timedelta(hours=1))), id="plus-one-hour"
    ),
    pytest.param("2026-11-12T14:00:00Z", id="string"),
    pytest.param(1794491600, id="number"),
    pytest.param(1794491600.0, id="float"),
]
TIME_FIELDS = [
    ("BeforePoint", "at"),
    ("Close", "at"),
    ("Step", "at"),
    ("Gap", "since"),
    ("Gap", "until"),
]


@pytest.mark.parametrize("name, field", TIME_FIELDS)
@pytest.mark.parametrize("value", NOT_UTC)
def test_cs4_09_a_time_that_is_not_aware_utc_is_refused(name: str, field: str, value: Any) -> None:
    extra: dict[str, Any] = {field: value}
    if name == "Gap":
        # The other end is far enough off that the gap would run forward if the time were read
        # as UTC: only the time's own form can be what is refused.
        extra.setdefault("since", sh.B0 - timedelta(hours=2))
        extra.setdefault("until", sh.C0 + timedelta(hours=2))
    with pytest.raises(sh.invalid()):
        one(name, **extra)


@pytest.mark.parametrize("name, field", TIME_FIELDS)
def test_cs4_09_an_aware_time_with_a_zero_offset_builds(name: str, field: str) -> None:
    zero = timezone(timedelta(0), "Z")
    value = (sh.C0 - timedelta(minutes=1) if field == "since" else sh.C0).astimezone(zero)
    obj = one(name, **{field: value})
    assert getattr(obj, field) == value
    assert getattr(obj, field).utcoffset() == timedelta(0)


# --- CS4.11 --------------------------------------------------------------------------------------

NOT_IDENTIFIERS = [
    pytest.param("", id="empty"),
    pytest.param("has space", id="space"),
    pytest.param("x" * 201, id="201-chars"),
    pytest.param("line\nbreak", id="line-break"),
    pytest.param("café", id="not-ascii"),
    pytest.param(7, id="number"),
    pytest.param(None, id="none"),
]
IDENTIFIER_FIELDS = [
    ("BeforePoint", "ref"),
    ("Measured", "service"),
    ("Measured", "version"),
    ("Candidate", "service"),
    ("Candidate", "after"),
    ("RolledBack", "service"),
    ("RolledBack", "version"),
    ("Gap", "source"),
    ("Refusals", "source"),
]


@pytest.mark.parametrize("name, field", IDENTIFIER_FIELDS)
@pytest.mark.parametrize("value", NOT_IDENTIFIERS)
def test_cs4_11_an_identifier_field_refuses_what_is_not_an_identifier(
    name: str, field: str, value: Any
) -> None:
    with pytest.raises(sh.invalid()):
        one(name, **{field: value})


@pytest.mark.parametrize("value", [v for v in NOT_IDENTIFIERS if v.values[0] is not None])
def test_cs4_11_a_candidate_s_before_is_an_identifier_or_none(value: Any) -> None:
    with pytest.raises(sh.invalid()):
        one("Candidate", before=value)
    assert one("Candidate", before=None).before is None


@pytest.mark.parametrize("name", ["Measured", "Candidate", "RolledBack"])
@pytest.mark.parametrize("kind", ["deploy", "Code_Deploy", "", 3])
def test_cs4_11_a_kind_outside_cs1_s_kinds_is_refused(name: str, kind: Any) -> None:
    with pytest.raises(sh.invalid()):
        one(name, kind=kind)


@pytest.mark.parametrize("kind", sorted(h.ALL_KINDS))
def test_cs4_11_every_kind_of_cs1_builds(kind: str) -> None:
    assert one("Measured", kind=kind).kind == kind


def test_cs4_11_measured_holds_one_entry_per_service_and_kind() -> None:
    sets = S()
    twice = (
        sets.Measured(service="pricing", kind="code_deploy", version="v0"),
        sets.Measured(service="pricing", kind="code_deploy", version="v1"),
    )
    with pytest.raises(sh.invalid()):
        one("BeforePoint", measured=twice)
    other_kind = (
        sets.Measured(service="pricing", kind="code_deploy", version="v0"),
        sets.Measured(service="pricing", kind="config", version="v0"),
    )
    assert len(one("BeforePoint", measured=other_kind).measured) == 2


def test_cs4_11_measured_given_out_of_order_is_held_in_order() -> None:
    # Sorted by service, then kind; not refused.
    sets = S()
    entries = [
        sets.Measured(service="search", kind="code_deploy", version="s0"),
        sets.Measured(service="pricing", kind="config", version="c0"),
        sets.Measured(service="pricing", kind="code_deploy", version="v0"),
    ]
    given = one("BeforePoint", measured=tuple(entries))
    assert [(m.service, m.kind) for m in given.measured] == [
        ("pricing", "code_deploy"),
        ("pricing", "config"),
        ("search", "code_deploy"),
    ]
    assert given == one(
        "BeforePoint", measured=tuple(sorted(entries, key=lambda m: (m.service, m.kind)))
    )


def test_cs4_11_a_before_point_may_know_nothing() -> None:
    assert one("BeforePoint", measured=()).measured == ()


def test_cs4_11_a_step_s_precision_is_one_of_cs1_s() -> None:
    for precision in pu.PRECISIONS:
        assert one("Step", precision=precision).precision == precision
    for wrong in ("second", "", None):
        with pytest.raises(sh.invalid()):
            one("Step", precision=wrong)


# --- CS4.12 --------------------------------------------------------------------------------------


def test_cs4_12_the_three_lists_of_words_are_the_documented_ones() -> None:
    sets = S()
    assert sets.CLOSED_BY == ("quiet", "longest_wait", "measurement")
    assert sets.HELD_REASONS == ("straddles_before", "straddles_close", "order_unknown", "late")
    assert sets.GAP_REASONS == ("not_polled", "error", "push_only")


@pytest.mark.parametrize("by", ["quiet", "longest_wait"])
def test_cs4_12_a_close_by_a_rule_carries_both_durations(by: str) -> None:
    assert one("Close", by=by).by == by
    for missing in ({"quiet": None}, {"longest_wait": None}, {"quiet": None, "longest_wait": None}):
        with pytest.raises(sh.invalid()):
            one("Close", by=by, **missing)


def test_cs4_12_a_close_by_a_measurement_carries_neither_duration() -> None:
    made = one("Close", by="measurement", quiet=None, longest_wait=None)
    assert (made.quiet, made.longest_wait) == (None, None)
    for given in (
        {"quiet": sh.QUIET, "longest_wait": None},
        {"quiet": None, "longest_wait": sh.LONGEST},
        {},
    ):
        with pytest.raises(sh.invalid()):
            one("Close", by="measurement", **given)


@pytest.mark.parametrize("by", ["closed", "Quiet", "", None, "longest wait"])
def test_cs4_12_a_close_s_rule_is_a_word_of_closed_by(by: Any) -> None:
    with pytest.raises(sh.invalid()):
        one("Close", by=by)


@pytest.mark.parametrize("reason", ["straddles_before", "straddles_close", "order_unknown", "late"])
def test_cs4_12_every_held_reason_builds(reason: str) -> None:
    assert one("Held", reason=reason).reason == reason


@pytest.mark.parametrize("reason", ["unknown", "", None, "order unknown"])
def test_cs4_12_a_held_reason_outside_the_list_is_refused(reason: Any) -> None:
    with pytest.raises(sh.invalid()):
        one("Held", reason=reason)


@pytest.mark.parametrize("why", ["not_polled", "error", "push_only"])
def test_cs4_12_every_gap_reason_builds(why: str) -> None:
    assert one("Gap", why=why).why == why


@pytest.mark.parametrize("why", ["timeout", "", None])
def test_cs4_12_a_gap_reason_outside_the_list_is_refused(why: Any) -> None:
    with pytest.raises(sh.invalid()):
        one("Gap", why=why)


def test_cs4_12_a_gap_must_run_forward() -> None:
    with pytest.raises(sh.invalid()):
        one("Gap", since=sh.C0, until=sh.C0)
    with pytest.raises(sh.invalid()):
        one("Gap", since=sh.C0, until=sh.B0)


@pytest.mark.parametrize("count", [0, -1, 1.5, "2", None])
def test_cs4_12_a_refusal_count_is_an_integer_of_one_or_more(count: Any) -> None:
    with pytest.raises(sh.invalid()):
        one("Refusals", count=count)
    assert one("Refusals", count=1).count == 1


# --- CS4.14 --------------------------------------------------------------------------------------

NOT_A_CHANGE = [
    pytest.param({"service": "pricing"}, id="dict"),
    pytest.param("change", id="string"),
    pytest.param(None, id="none"),
]


@pytest.mark.parametrize("stranger", NOT_A_CHANGE)
def test_cs4_14_build_refuses_what_is_not_a_change(stranger: Any) -> None:
    with pytest.raises(TypeError):
        sh.build([ch("v0", "v1", 5), stranger])


@pytest.mark.parametrize("stranger", NOT_A_CHANGE)
def test_cs4_14_close_time_refuses_what_is_not_a_change(stranger: Any) -> None:
    with pytest.raises(TypeError):
        sh.close_time([ch("v0", "v1", 5), stranger])


@pytest.mark.parametrize("stranger", NOT_A_CHANGE)
def test_cs4_14_environments_refuses_what_is_not_a_change(stranger: Any) -> None:
    with pytest.raises(TypeError):
        S().environments([ch("v0", "v1", 5), stranger])


def test_cs4_14_build_refuses_what_is_not_an_intake() -> None:
    with pytest.raises(TypeError):
        sh.build(
            [ch("v0", "v1", 5)], intakes=[sh.intake("git", covered=(sh.B0, sh.C0)), ("git", None)]
        )


def test_cs4_14_build_refuses_what_is_not_a_source_info() -> None:
    with pytest.raises(TypeError):
        sh.build([ch("v0", "v1", 5)], sources=[sh.source_info("git"), "hub"])


def test_cs4_14_a_change_that_is_not_one_is_refused_from_a_generator_too() -> None:
    def given() -> Any:
        yield ch("v0", "v1", 5)
        yield 42

    with pytest.raises(TypeError):
        S().build(
            given(),
            environment=sh.ENV,
            before=sh.before_point(),
            close=sh.by_measurement(),
            approximate_within=sh.WIDTH,
            intakes=[],
            sources=[],
        )
