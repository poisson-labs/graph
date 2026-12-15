"""The JSON form and the public form (CS1.39 and CS1.42 to CS1.45)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import example, given

import poisson_graph as pu
from tests import helpers as h
from tests import strategies as gen

TOP_KEYS = [
    "schema",
    "key",
    "service",
    "kind",
    "environment",
    "before",
    "after",
    "scope",
    "pinnable",
    "sightings",
]
SCOPE_KEYS = ["fraction", "random"]
SIGHTING_KEYS = ["source", "id", "effective_at", "precision", "evidence"]
EVIDENCE_KEYS = ["word", "detail"]


def shared_example() -> Any:
    """The example change these tests share: one deploy seen by two sources. A sighting's id
    names the push or the deployment, never the commit."""
    return h.change(
        before="4c1d",
        after="9f3c",
        pinnable=h.BOTH,
        sightings=(
            h.sighting(
                source="git",
                id="push-4412",
                when=datetime(2026, 11, 12, 14, 3, 10, tzinfo=UTC),
                precision="exact",
            ),
            h.sighting(
                source="hub",
                id="dep-81c2",
                when=datetime(2026, 11, 12, 14, 4, 0, tzinfo=UTC),
                precision="minute",
                evidence=pu.Evidence(word="Stable", detail={}),
            ),
        ),
    )


def as_dict(c: Any) -> dict[str, Any]:
    return json.loads(pu.to_json(c))


def rekeyed(doc: dict[str, Any]) -> dict[str, Any]:
    """The document with the key its own four fields give, so only the thing under test is wrong."""
    doc = dict(doc)
    doc["key"] = h.expected_key(
        environment=doc["environment"], service=doc["service"], kind=doc["kind"], after=doc["after"]
    )
    return doc


def ordered_pairs(text: str) -> list[tuple[str, Any]]:
    return json.loads(text, object_pairs_hook=list)


# --- CS1.39 -------------------------------------------------------------------------------


@given(c=gen.any_change())
def test_cs1_39_any_change_reads_back_equal(c: Any) -> None:
    text = pu.to_json(c)
    back = pu.from_json(text)
    assert back == c
    assert hash(back) == hash(c)
    assert back.key == c.key
    assert pu.to_json(back) == text


@given(reports=gen.reports())
@example(reports=None)
def test_cs1_39_joined_changes_read_back_equal(reports: Any) -> None:
    if reports is None:
        reports = [
            *[c for pair in gen.differing_in_one_key_field() for c in pair],
            *gen.tying_on_time(),
            *gen.before_known_to_one_side_only(),
        ]
    for c in pu.join(reports).changes:
        assert pu.from_json(pu.to_json(c)) == c


@given(reports=gen.reports())
@example(reports=None)
def test_cs1_39_join_of_changes_read_back_is_join_of_the_originals(reports: Any) -> None:
    if reports is None:
        reports = [
            *[c for pair in gen.differing_in_one_key_field() for c in pair],
            *gen.tying_on_time(),
            *gen.before_known_to_one_side_only(),
        ]
    read_back = [pu.from_json(pu.to_json(c)) for c in reports]
    assert read_back == reports
    assert pu.join(read_back) == pu.join(reports)


def test_cs1_39_a_file_of_changes_is_one_change_a_line_and_reads_back() -> None:
    changes = pu.join(
        [
            shared_example(),
            h.change(service="search", when=h.at(9)),
            h.change(before=None, after="zz"),
        ]
    ).changes
    lines = "\n".join(pu.to_json(c) for c in changes).split("\n")
    assert len(lines) == len(changes) == 3
    assert tuple(pu.from_json(line) for line in lines) == changes


# --- CS1.42 -------------------------------------------------------------------------------


def test_cs1_42_the_first_key_is_schema_and_the_keys_are_in_the_documented_order() -> None:
    text = pu.to_json(shared_example())
    top = ordered_pairs(text)
    assert [k for k, _ in top] == TOP_KEYS
    assert top[0] == ("schema", "poisson.change/1")
    assert pu.CHANGE_FORMAT == "poisson.change/1"
    doc = dict(top)
    assert [k for k, _ in doc["scope"]] == SCOPE_KEYS
    for s in doc["sightings"]:
        assert [k for k, _ in s] == SIGHTING_KEYS
    assert [k for k, _ in dict(doc["sightings"][1])["evidence"]] == EVIDENCE_KEYS
    assert text.lstrip().startswith("{")
    assert text.lstrip()[1:].lstrip().startswith('"schema"')


def test_cs1_42_the_worked_example_is_written_as_documented() -> None:
    c = shared_example()
    assert as_dict(c) == {
        "schema": "poisson.change/1",
        "key": h.expected_key(
            environment="production", service="pricing", kind="code_deploy", after="9f3c"
        ),
        "service": "pricing",
        "kind": "code_deploy",
        "environment": "production",
        "before": "4c1d",
        "after": "9f3c",
        "scope": {"fraction": 1.0, "random": None},
        "pinnable": ["after", "before"],
        "sightings": [
            {
                "source": "git",
                "id": "push-4412",
                "effective_at": "2026-11-12T14:03:10Z",
                "precision": "exact",
                "evidence": None,
            },
            {
                "source": "hub",
                "id": "dep-81c2",
                "effective_at": "2026-11-12T14:04:00Z",
                "precision": "minute",
                "evidence": {"word": "Stable", "detail": {}},
            },
        ],
    }
    assert as_dict(c)["key"] == c.key


def test_cs1_42_a_change_is_one_line_of_text() -> None:
    evidence = pu.Evidence(
        word="Failing", detail={"note": "line one\nline two\r\nline three", "\n": ["\n"]}
    )
    text = pu.to_json(h.change(evidence=evidence))
    assert isinstance(text, str)
    assert "\n" not in text
    assert "\r" not in text


def test_cs1_42_equal_changes_give_identical_bytes() -> None:
    assert pu.to_json(shared_example()).encode() == pu.to_json(shared_example()).encode()


def test_cs1_42_the_order_a_detail_mapping_was_built_in_does_not_change_the_bytes() -> None:
    one = pu.Evidence(word="Failing", detail={"a": 1, "b": {"x": 1, "y": 2}, "c": [3, 2, 1]})
    other = pu.Evidence(word="Failing", detail={"c": [3, 2, 1], "b": {"y": 2, "x": 1}, "a": 1})
    assert one == other
    assert pu.to_json(h.change(evidence=one)) == pu.to_json(h.change(evidence=other))


def test_cs1_42_the_order_things_were_given_in_does_not_change_the_bytes() -> None:
    a = h.sighting(source="git", id="p1")
    b = h.sighting(source="hub", id="d1", when=h.at(1))
    one = h.change(pinnable=["before", "after"], sightings=(a, b))
    other = h.change(pinnable=["after", "before"], sightings=(b, a))
    assert one == other
    assert pu.to_json(one) == pu.to_json(other)
    assert as_dict(one)["pinnable"] == ["after", "before"]


@given(c=gen.any_change())
def test_cs1_42_writing_is_deterministic_and_schema_comes_first(c: Any) -> None:
    text = pu.to_json(c)
    assert pu.to_json(c) == text
    top = ordered_pairs(text)
    assert [k for k, _ in top] == TOP_KEYS
    doc = dict(top)
    assert doc["schema"] == "poisson.change/1"
    assert doc["key"] == c.key
    assert doc["pinnable"] == sorted(c.pinnable)
    assert all(dict(s)["effective_at"].endswith("Z") for s in doc["sightings"])
    assert "\n" not in text


def test_cs1_42_a_time_keeps_its_fraction_of_a_second() -> None:
    when = datetime(2026, 11, 12, 14, 3, 10, 250001, tzinfo=UTC)
    c = h.change(when=when)
    written = as_dict(c)["sightings"][0]["effective_at"]
    assert written.startswith("2026-11-12T14:03:10.")
    assert written.endswith("Z")
    assert pu.from_json(pu.to_json(c)).effective_at == when


# --- CS1.43 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("not json", id="not-json"),
        pytest.param("[]", id="a-list"),
        pytest.param('"poisson.change/1"', id="a-string"),
        pytest.param("17", id="a-number"),
        pytest.param("null", id="null"),
        pytest.param('{"schema": "poisson.change/1"', id="cut-off"),
    ],
)
def test_cs1_43_text_that_is_not_one_json_object_is_refused(text: str) -> None:
    with pytest.raises(pu.InvalidChange):
        pu.from_json(text)


def test_cs1_43_two_objects_or_a_list_of_changes_is_refused() -> None:
    one = pu.to_json(shared_example())
    for text in (f"{one}\n{one}", f"[{one}]", f"{one} {one}"):
        with pytest.raises(pu.InvalidChange):
            pu.from_json(text)


def test_cs1_43_a_missing_schema_is_refused() -> None:
    doc = as_dict(shared_example())
    del doc["schema"]
    with pytest.raises(pu.InvalidChange):
        pu.from_json(json.dumps(doc))


@pytest.mark.parametrize(
    "schema",
    [
        "poisson.change",
        "poisson.change/",
        "poisson.change/one",
        "poisson.change/-1",
        "poisson.trace/1",
        "change/1",
        "poisson.change/1/2",
        "POISSON.CHANGE/1",
        " poisson.change/1",
        1,
        None,
        ["poisson.change/1"],
    ],
)
def test_cs1_43_a_schema_that_is_not_poisson_change_n_is_refused(schema: Any) -> None:
    doc = as_dict(shared_example())
    doc["schema"] = schema
    with pytest.raises(pu.InvalidChange):
        pu.from_json(json.dumps(doc))


@pytest.mark.parametrize("major", [2, 3, 10, 2026])
def test_cs1_43_a_newer_major_is_refused_naming_what_it_found_and_what_it_knows(major: int) -> None:
    doc = as_dict(shared_example())
    doc["schema"] = f"poisson.change/{major}"
    with pytest.raises(pu.NewerFormat) as refused:
        pu.from_json(json.dumps(doc))
    assert isinstance(refused.value, pu.ChangeError)
    assert str(major) in str(refused.value)
    assert "1" in str(refused.value).replace(str(major), "")


def test_cs1_43_a_newer_major_is_refused_before_anything_else_is_read() -> None:
    # A later major may have renamed everything; the reader must not get as far as complaining
    # about fields it does not find.
    with pytest.raises(pu.NewerFormat):
        pu.from_json(
            '{"schema": "poisson.change/2", "what": "a shape this version has never seen"}'
        )


@pytest.mark.parametrize("key", ["0000000000000000", "5b1e0c9a7d3f2e48", "", "not-a-key", None, 17])
def test_cs1_43_a_key_that_is_not_the_computed_one_is_refused(key: Any) -> None:
    doc = as_dict(shared_example())
    assert doc["key"] != key
    doc["key"] = key
    with pytest.raises(pu.InvalidChange):
        pu.from_json(json.dumps(doc))


@pytest.mark.parametrize("field", ["environment", "service", "kind", "after"])
def test_cs1_43_a_key_left_behind_when_a_key_field_was_edited_is_refused(field: str) -> None:
    doc = as_dict(shared_example())
    doc[field] = {"environment": "staging", "service": "search", "kind": "config", "after": "0000"}[
        field
    ]
    with pytest.raises(pu.InvalidChange):
        pu.from_json(json.dumps(doc))
    assert pu.from_json(json.dumps(rekeyed(doc))).key == rekeyed(doc)["key"]


def broken(doc: dict[str, Any], what: str) -> dict[str, Any]:
    """The example with one thing the record refuses."""
    sightings = doc["sightings"]
    if what == "an-identifier-with-a-space":
        doc["service"] = "pricing service"
    elif what == "an-empty-environment":
        doc["environment"] = ""
    elif what == "after-missing":
        doc["after"] = None
    elif what == "before-equal-to-after":
        doc["before"] = doc["after"]
    elif what == "a-time-with-no-zone":
        sightings[0]["effective_at"] = "2026-11-12T14:03:10"
    elif what == "a-time-two-hours-east":
        sightings[0]["effective_at"] = "2026-11-12T16:03:10+02:00"
    elif what == "a-time-that-is-a-number":
        sightings[0]["effective_at"] = 1794492190
    elif what == "a-time-that-is-not-a-time":
        sightings[0]["effective_at"] = "yesterday"
    elif what == "no-time":
        del sightings[0]["effective_at"]
    elif what == "no-precision":
        del sightings[0]["precision"]
    elif what == "an-unknown-precision":
        sightings[0]["precision"] = "second"
    elif what == "no-sightings":
        doc["sightings"] = []
    elif what == "sightings-missing":
        del doc["sightings"]
    elif what == "two-sightings-sharing-source-and-id":
        sightings[1]["source"] = "git"
        sightings[1]["id"] = sightings[0]["id"]
    elif what == "a-fraction-of-zero":
        doc["scope"]["fraction"] = 0
    elif what == "a-fraction-above-one":
        doc["scope"]["fraction"] = 1.5
    elif what == "a-fraction-that-is-a-bool":
        doc["scope"]["fraction"] = True
    elif what == "all-traffic-at-random":
        doc["scope"]["random"] = True
    elif what == "no-random":
        del doc["scope"]["random"]
    elif what == "no-pinnable":
        del doc["pinnable"]
    elif what == "a-side-that-is-not-a-side":
        doc["pinnable"] = ["after", "both"]
    elif what == "before-pinnable-but-unknown":
        doc["before"] = None
    elif what == "detail-that-is-not-a-mapping":
        sightings[1]["evidence"]["detail"] = ["finding"]
    elif what == "an-evidence-word-with-a-space":
        sightings[1]["evidence"]["word"] = "Looks stable"
    else:
        raise AssertionError(what)
    return rekeyed(doc) if isinstance(doc.get("after"), str) else doc


BROKEN = [
    "an-identifier-with-a-space",
    "an-empty-environment",
    "after-missing",
    "before-equal-to-after",
    "a-time-with-no-zone",
    "a-time-two-hours-east",
    "a-time-that-is-a-number",
    "a-time-that-is-not-a-time",
    "no-time",
    "no-precision",
    "an-unknown-precision",
    "no-sightings",
    "sightings-missing",
    "two-sightings-sharing-source-and-id",
    "a-fraction-of-zero",
    "a-fraction-above-one",
    "a-fraction-that-is-a-bool",
    "all-traffic-at-random",
    "no-random",
    "no-pinnable",
    "a-side-that-is-not-a-side",
    "before-pinnable-but-unknown",
    "detail-that-is-not-a-mapping",
    "an-evidence-word-with-a-space",
]


@pytest.mark.parametrize("what", BROKEN)
def test_cs1_43_what_the_record_refuses_the_reader_refuses(what: str) -> None:
    doc = broken(as_dict(shared_example()), what)
    with pytest.raises(pu.InvalidChange):
        pu.from_json(json.dumps(doc))


def test_cs1_43_the_untouched_example_reads() -> None:
    # The refusals above each start from this document; it must itself be readable.
    assert pu.from_json(json.dumps(as_dict(shared_example()))) == shared_example()


def test_cs1_43_reading_does_not_depend_on_the_order_of_the_keys() -> None:
    doc = as_dict(shared_example())
    reordered = {k: doc[k] for k in reversed(list(doc))}
    assert pu.from_json(json.dumps(reordered, indent=2)) == shared_example()


# --- CS1.44 -------------------------------------------------------------------------------


def test_cs1_44_an_unknown_key_is_ignored_at_every_level() -> None:
    doc = as_dict(shared_example())
    doc["rollout_id"] = "r-17"
    doc["added_in_a_later_minor"] = {"nested": [1, 2, {"deep": True}]}
    doc["scope"]["cohort"] = "beta"
    for s in doc["sightings"]:
        s["received_at"] = "2026-11-12T14:05:00Z"
        s["attempt"] = 2
    doc["sightings"][1]["evidence"]["url"] = "unknown-key-not-a-detail"
    assert pu.from_json(json.dumps(doc)) == shared_example()


@pytest.mark.parametrize("where", ["top", "scope", "sighting", "evidence"])
def test_cs1_44_an_unknown_key_at_one_level_is_ignored(where: str) -> None:
    doc = as_dict(shared_example())
    target = {
        "top": doc,
        "scope": doc["scope"],
        "sighting": doc["sightings"][0],
        "evidence": doc["sightings"][1]["evidence"],
    }[where]
    target["later"] = None
    assert pu.from_json(json.dumps(doc)) == shared_example()


def test_cs1_44_an_unknown_key_does_not_ride_along_into_what_is_written_back() -> None:
    doc = as_dict(shared_example())
    doc["rollout_id"] = "r-17"
    assert pu.to_json(pu.from_json(json.dumps(doc))) == pu.to_json(shared_example())


def test_cs1_44_a_key_inside_detail_is_a_finding_not_an_unknown_key() -> None:
    doc = as_dict(shared_example())
    doc["sightings"][1]["evidence"]["detail"] = {"anything": {"a partner": ["wrote", 1, None]}}
    read = pu.from_json(json.dumps(doc))
    assert h.plain(read.sightings[1].evidence.detail) == {
        "anything": {"a partner": ["wrote", 1, None]}
    }


@pytest.mark.parametrize("kind", ["secret_rotation", "dataset", "MODEL"])
def test_cs1_44_an_unknown_kind_is_refused_naming_the_kind(kind: str) -> None:
    doc = as_dict(shared_example())
    doc["kind"] = kind
    doc = rekeyed(doc)  # the key agrees with the kind, so the kind is the only thing wrong
    with pytest.raises(pu.InvalidChange) as refused:
        pu.from_json(json.dumps(doc))
    assert kind in str(refused.value)


# --- CS1.45 -------------------------------------------------------------------------------


def judged_change(detail: dict[str, Any]) -> Any:
    return h.change(
        pinnable=h.BOTH,
        scope=pu.Scope(fraction=0.5, random=True),
        sightings=(
            h.sighting(source="git", id="p1"),
            h.sighting(
                source="hub",
                id="d1",
                when=h.at(1),
                precision="minute",
                evidence=pu.Evidence(word="Failing", detail=detail),
            ),
            h.sighting(
                source="sentry",
                id="r1",
                when=h.at(2),
                precision="minute",
                evidence=pu.Evidence(word="regressed", detail=detail),
            ),
        ),
    )


@given(detail=gen.marked_details())
@example(
    detail={
        "findings": [{"trace": {"messages": [{"role": "system", "content": gen.PROMPT_MARKER}]}}]
    }
)
@example(detail={gen.PROMPT_MARKER: 1})
@example(detail={"one level down": {"k": gen.PROMPT_MARKER}})
@example(detail={"a": [[[[gen.PROMPT_MARKER]]]]})
def test_cs1_45_no_detail_content_is_in_the_public_form_at_any_depth(
    detail: dict[str, Any],
) -> None:
    c = judged_change(detail)
    assert gen.PROMPT_MARKER in pu.to_json(c)  # kept verbatim on the customer's side
    shown = pu.public(c)
    text = pu.to_json(shown)
    assert gen.PROMPT_MARKER not in text
    assert "MARKED" not in text
    for s in shown.sightings:
        if s.evidence is not None:
            assert h.plain(s.evidence.detail) == {}
    h.assert_absent([gen.PROMPT_MARKER], shown)


def test_cs1_45_everything_but_detail_is_kept() -> None:
    c = judged_change({"findings": [{"rule": "latency"}]})
    shown = pu.public(c)
    assert isinstance(shown, pu.Change)
    assert (shown.service, shown.kind, shown.environment, shown.before, shown.after) == (
        c.service,
        c.kind,
        c.environment,
        c.before,
        c.after,
    )
    assert (shown.scope, shown.pinnable) == (c.scope, c.pinnable)
    assert (shown.effective_at, shown.precision, shown.sources) == (
        c.effective_at,
        c.precision,
        c.sources,
    )
    assert [(s.source, s.id, s.effective_at, s.precision) for s in shown.sightings] == [
        (s.source, s.id, s.effective_at, s.precision) for s in c.sightings
    ]
    assert [s.evidence for s in shown.sightings] == [
        None,
        pu.Evidence(word="Failing", detail={}),
        pu.Evidence(word="regressed", detail={}),
    ]


def test_cs1_45_the_original_is_left_as_it_was() -> None:
    c = judged_change({"findings": [{"rule": "latency"}]})
    pu.public(c)
    assert c == judged_change({"findings": [{"rule": "latency"}]})
    assert h.plain(c.sightings[1].evidence.detail) == {"findings": [{"rule": "latency"}]}


def test_cs1_45_a_change_with_no_evidence_is_its_own_public_form() -> None:
    c = h.change(pinnable=h.BOTH)
    assert pu.public(c) == c


@given(c=gen.any_change())
def test_cs1_45_public_is_idempotent_and_keeps_the_key(c: Any) -> None:
    shown = pu.public(c)
    assert pu.public(shown) == shown
    assert shown.key == c.key
    assert pu.to_json(pu.public(shown)) == pu.to_json(shown)
    assert pu.from_json(pu.to_json(shown)) == shown


@given(reports=gen.reports())
def test_cs1_45_public_holds_for_joined_changes(reports: Any) -> None:
    for c in pu.join(reports).changes:
        shown = pu.public(c)
        assert pu.public(shown) == shown
        assert shown.key == c.key
        assert gen.PROMPT_MARKER not in pu.to_json(shown)
        assert len(shown.sightings) == len(c.sightings)
