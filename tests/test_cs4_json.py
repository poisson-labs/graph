"""The set's id and its JSON form (CS4.46, CS4.47, CS4.48, CS4.49).

The id is written out in `tests/sets_helpers.py` (`expected_id`) and again here over the JSON
text (`id_of_document`), each independently of the module. A step carries `late` and the JSON
writes it after `precision`; the id does not include it.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import pytest
from hypothesis import given

import poisson_graph as pu
from tests import sets_helpers as sh
from tests import sets_strategies as gen
from tests.sets_helpers import PRICING, SEARCH, S, approx, at, ch

STABLE = lambda: pu.Evidence(word="Stable", detail={"checks": 3, "notes": ["fine"]})  # noqa: E731


def rich() -> Any:
    """A set with a candidate, a rolled-back node, a held change, gaps, refusals and a conflict."""
    changes = [
        ch("v0", "v1", 5, source="git", pinnable=("before", "after")),
        ch("v9", "v1", 5, source="hub", evidence=STABLE()),  # disagrees on before: a conflict
        ch("v1", "v2", 12, source="hub", evidence=STABLE()),
        ch("s0", "s1", 6, node=SEARCH),
        ch("s1", "s0", 9, node=SEARCH),
        # held across the close, and carrying a finding, so CS4.49's test sees a `public` that
        # leaves a held change's findings in
        approx("c0", "c1", 29, node=sh.PRICING_CONFIG, evidence=STABLE()),
    ]
    return sh.build(
        changes,
        before=sh.before_point({PRICING: "v0", SEARCH: "s0"}, ref_="run-0412"),
        close=S().Close(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST),
        intakes=[
            sh.intake("git", covered=(at(-5), at(20))),
            sh.intake("hub", error="the source raised", refused=["bad"]),
        ],
        sources=[sh.source_info("git"), sh.source_info("hub")],
    )


def generated(inputs: dict[str, Any]) -> Any:
    return sh.build(
        inputs["changes"],
        before=sh.before_point(inputs["measured"]),
        close=sh.by_measurement(inputs["close_at"]),
        width=gen.WIDTH,
    )


def ordered(text: str) -> Any:
    return json.loads(text, object_pairs_hook=lambda pairs: pairs)


def keys(pairs: list[tuple[str, Any]]) -> list[str]:
    return [k for k, _ in pairs]


def time_text_ok(value: Any) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", value) is not None
    )


def id_of_document(doc: dict[str, Any]) -> str:
    """The id's formula over the JSON form: what `from_json` must find in `id`."""
    digest = hashlib.sha256()

    def put(text: str) -> None:
        digest.update(text.encode("utf-8") + b"\x00")

    for part in (
        "poisson.change_set/1",
        doc["environment"],
        doc["before"]["at"],
        doc["before"]["ref"],
        doc["close"]["at"],
        doc["close"]["by"],
    ):
        put(part)
    for c in doc["candidates"]:
        for part in ("c", c["service"], c["kind"], c["before"] or "", c["after"]):
            put(part)
        for s in c["steps"]:
            put(s["change"]["key"])
            put(s["at"])
    for r in doc["rolled_back"]:
        for part in ("r", r["service"], r["kind"], r["version"]):
            put(part)
        for s in r["steps"]:
            put(s["change"]["key"])
            put(s["at"])
    for h in doc["held"]:
        for part in ("h", h["change"]["key"], h["reason"]):
            put(part)
    return digest.hexdigest()[:16]


def text_of(doc: dict[str, Any], *, reid: bool = True) -> str:
    if reid:
        doc["id"] = id_of_document(doc)
    return json.dumps(doc)


# --- CS4.46 ---------------------------------------------------------------------------------------


def test_cs4_46_the_id_is_the_documented_formula() -> None:
    s = rich()
    assert re.fullmatch(r"[0-9a-f]{16}", s.id)
    assert s.id == sh.expected_id(s)
    assert s.id == id_of_document(json.loads(S().to_json(s)))


@given(gen.one_set())
def test_cs4_46_the_id_is_the_formula_for_generated_sets(inputs: dict[str, Any]) -> None:
    s = generated(inputs)
    assert s.id == sh.expected_id(s)


@given(gen.one_set())
def test_cs4_46_the_id_ignores_intakes_sources_and_evidence(inputs: dict[str, Any]) -> None:
    plain = generated(inputs)
    heard = sh.build(
        inputs["changes"],
        before=sh.before_point(inputs["measured"]),
        close=sh.by_measurement(inputs["close_at"]),
        width=gen.WIDTH,
        intakes=[
            sh.intake("git", covered=(sh.B0, inputs["close_at"])),
            sh.intake("hub", error="x", refused=["r"]),
        ],
        sources=[
            sh.source_info("git"),
            sh.source_info("hub"),
            sh.source_info("otel", modes=("push",)),
        ],
    )
    judged = [
        pu.Change(
            service=c.service,
            kind=c.kind,
            environment=c.environment,
            before=c.before,
            after=c.after,
            scope=c.scope,
            pinnable=c.pinnable,
            sightings=tuple(
                pu.Sighting(
                    source=s.source,
                    id=s.id,
                    effective_at=s.effective_at,
                    precision=s.precision,
                    evidence=STABLE(),
                )
                for s in c.sightings
            ),
        )
        for c in inputs["changes"]
    ]
    with_evidence = sh.build(
        judged,
        before=sh.before_point(inputs["measured"]),
        close=sh.by_measurement(inputs["close_at"]),
        width=gen.WIDTH,
    )
    assert plain.id == heard.id == with_evidence.id


def test_cs4_46_an_added_sighting_that_moves_no_step_keeps_the_id() -> None:
    base = [ch("v0", "v1", 5, source="git"), ch("v1", "v2", 12)]
    again = ch("v0", "v1", 7, source="hub", precision="minute")
    a = sh.build(base, before=sh.before_point({PRICING: "v0"}))
    b = sh.build([*base, again], before=sh.before_point({PRICING: "v0"}))
    assert a.candidates[0].sources != b.candidates[0].sources
    assert a.id == b.id


def variants() -> dict[str, Any]:
    sets = S()
    base = [ch("v0", "v1", 5), ch("v1", "v2", 12), approx("c0", "c1", 29, node=sh.PRICING_CONFIG)]
    before = sh.before_point({PRICING: "v0"})
    close = sh.by_measurement()
    return {
        "base": sh.build(base, before=before, close=close),
        "environment": sh.build(
            [
                ch(
                    c.before,
                    c.after,
                    (c.effective_at - sh.T0).total_seconds() / 60,
                    node=(c.service, c.kind),
                    environment="staging",
                    precision=c.precision,
                )
                for c in base
            ],
            before=before,
            close=close,
            environment="staging",
        ),
        "before-at": sh.build(
            base, before=sh.before_point({PRICING: "v0"}, when=at(-1)), close=close
        ),
        "before-ref": sh.build(
            base, before=sh.before_point({PRICING: "v0"}, ref_="run-1"), close=close
        ),
        "close-at": sh.build(base, before=before, close=sh.by_measurement(at(31))),
        "close-by": sh.build(
            base,
            before=before,
            close=sets.Close(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST),
        ),
        "candidate-before": sh.build(base, before=sh.before_point({PRICING: "v7"}), close=close),
        "candidate-after": sh.build([*base, ch("v2", "v3", 20)], before=before, close=close),
        "a-step-moves": sh.build([ch("v0", "v1", 6), *base[1:]], before=before, close=close),
        "a-step-added": sh.build([*base, ch("v1", "v5", 8)], before=before, close=close),
        "held": sh.build(base[:2], before=before, close=close),
    }


def test_cs4_46_the_id_changes_with_each_part_it_is_made_of() -> None:
    made = variants()
    ids = {name: s.id for name, s in made.items()}
    assert len(set(ids.values())) == len(ids), ids


# --- CS4.47 ---------------------------------------------------------------------------------------


def test_cs4_47_the_json_starts_with_its_schema_and_id_then_the_fields_in_order() -> None:
    text = S().to_json(rich())
    doc = ordered(text)
    assert keys(doc) == [
        "schema",
        "id",
        "environment",
        "before",
        "close",
        "candidates",
        "rolled_back",
        "held",
        "gaps",
        "refusals",
        "conflicts",
    ]
    assert dict(doc)["schema"] == "poisson.change_set/1"
    assert S().CHANGE_SET_FORMAT == "poisson.change_set/1"


def test_cs4_47_every_object_inside_is_written_in_its_field_order_without_derived_fields() -> None:
    s = rich()
    doc = json.loads(
        S().to_json(s),
        object_pairs_hook=lambda pairs: dict(pairs) | {"__order__": [k for k, _ in pairs]},
    )
    fields = sh.SURFACE["fields"]
    assert doc["before"]["__order__"] == fields["BeforePoint"]
    assert doc["before"]["measured"][0]["__order__"] == fields["Measured"]
    assert doc["close"]["__order__"] == fields["Close"]
    assert doc["candidates"][0]["__order__"] == fields["Candidate"]
    assert doc["candidates"][0]["steps"][0]["__order__"] == fields["Step"]
    assert doc["rolled_back"][0]["__order__"] == fields["RolledBack"]
    assert doc["held"][0]["__order__"] == fields["Held"]
    assert doc["gaps"][0]["__order__"] == fields["Gap"]
    assert doc["refusals"][0]["__order__"] == fields["Refusals"]
    assert doc["conflicts"][0]["__order__"] == ["key", "field", "values", "sources"]


def test_cs4_47_times_are_iso_with_a_z_and_durations_are_seconds() -> None:
    doc = json.loads(S().to_json(rich()))
    assert doc["before"]["at"] == "2026-11-12T14:00:00Z"
    assert doc["close"]["at"] == "2026-11-12T14:30:00Z"
    assert doc["close"]["quiet"] == 600 and doc["close"]["longest_wait"] == 1800
    assert all(time_text_ok(g[k]) for g in doc["gaps"] for k in ("since", "until"))
    assert all(time_text_ok(s["at"]) for c in doc["candidates"] for s in c["steps"])
    assert doc["candidates"][0]["steps"][0]["late"] is False


def test_cs4_47_a_close_by_a_measurement_writes_null_durations() -> None:
    doc = json.loads(S().to_json(sh.build([])))
    assert doc["close"] == {
        "at": "2026-11-12T14:30:00Z",
        "by": "measurement",
        "quiet": None,
        "longest_wait": None,
    }


def test_cs4_47_each_embedded_change_is_what_cs1_s_to_json_writes() -> None:
    s = rich()
    doc = ordered(S().to_json(s))
    body = dict(doc)
    steps = [dict(st) for c in body["candidates"] for st in dict(c)["steps"]]
    changes = [s_.change for c in s.candidates for s_ in c.steps]
    for written, change in zip(steps, changes):
        assert written["change"] == ordered(pu.to_json(change))
    held = [dict(h)["change"] for h in body["held"]]
    assert held == [ordered(pu.to_json(h.change)) for h in s.held]


def test_cs4_47_equal_sets_give_the_same_bytes() -> None:
    assert S().to_json(rich()) == S().to_json(rich())


@given(gen.one_set())
def test_cs4_47_generated_sets_read_back_equal(inputs: dict[str, Any]) -> None:
    sets = S()
    s = generated(inputs)
    text = sets.to_json(s)
    assert ordered(text)[0] == ("schema", "poisson.change_set/1")
    back = sets.from_json(text)
    assert back == s
    assert sets.to_json(back) == text


def test_cs4_47_a_rich_set_reads_back_equal() -> None:
    s = rich()
    assert S().from_json(S().to_json(s)) == s


# --- CS4.48 ---------------------------------------------------------------------------------------


def document() -> dict[str, Any]:
    return json.loads(S().to_json(rich()))


@pytest.mark.parametrize("text", ["", "not json", "[]", "1", "null", '"a set"', "{} {}"])
def test_cs4_48_text_that_is_not_one_json_object_is_refused(text: str) -> None:
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(text)


@pytest.mark.parametrize(
    "schema",
    [
        None,
        "poisson.change/1",
        "poisson.change_set",
        "poisson.change_set/x",
        "poisson.change_set/1.0",
        1,
    ],
)
def test_cs4_48_a_missing_or_wrong_schema_is_refused(schema: Any) -> None:
    doc = document()
    if schema is None:
        del doc["schema"]
    else:
        doc["schema"] = schema
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(json.dumps(doc))


def test_cs4_48_an_id_that_is_not_the_computed_one_is_refused() -> None:
    doc = document()
    doc["id"] = "0" * 16 if doc["id"] != "0" * 16 else "1" * 16
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(json.dumps(doc))
    doc = document()
    doc["candidates"][0]["after"] = "v9"  # the id no longer matches what the set lists
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(text_of(doc, reid=False))


def test_cs4_48_a_newer_major_raises_cs1_s_newer_format() -> None:
    doc = document()
    doc["schema"] = "poisson.change_set/2"
    with pytest.raises(pu.NewerFormat):
        S().from_json(json.dumps(doc))


def test_cs4_48_an_embedded_change_cs1_refuses_is_refused() -> None:
    doc = document()
    doc["candidates"][0]["steps"][0]["change"]["kind"] = "deploy"
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(text_of(doc))
    doc = document()
    doc["held"][0]["change"]["sightings"] = []
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(text_of(doc))


@pytest.mark.parametrize(
    "where, value",
    [
        ("close.by", "sleepy"),
        ("held.reason", "puzzling"),
        ("gaps.why", "timeout"),
    ],
)
def test_cs4_48_a_word_it_does_not_know_is_refused_naming_the_word(where: str, value: str) -> None:
    doc = document()
    part, name = where.split(".")
    target = doc[part] if part == "close" else doc[part][0]
    target[name] = value
    with pytest.raises(S().InvalidChangeSet) as refused:
        S().from_json(text_of(doc))
    assert value in str(refused.value)


@pytest.mark.parametrize(
    "spoil",
    [
        pytest.param(
            lambda d: d["before"].__setitem__("at", "2026-11-12T14:00:00"), id="time-without-z"
        ),
        pytest.param(
            lambda d: d["gaps"][0].__setitem__("until", d["gaps"][0]["since"]), id="gap-not-forward"
        ),
        pytest.param(lambda d: d["refusals"][0].__setitem__("count", 0), id="count-zero"),
        pytest.param(lambda d: d["before"].__setitem__("ref", "run 0412"), id="ref-not-identifier"),
        pytest.param(
            lambda d: d["before"]["measured"].append(dict(d["before"]["measured"][0])),
            id="measured-twice",
        ),
        pytest.param(
            lambda d: d["close"].__setitem__("quiet", None), id="rule-close-without-quiet"
        ),
        pytest.param(lambda d: d["close"].__setitem__("quiet", True), id="quiet-a-bool"),
        pytest.param(
            lambda d: d["candidates"][0]["steps"][0].__setitem__("precision", "second"),
            id="step-precision",
        ),
        pytest.param(
            lambda d: d.__setitem__("environment", "prod uction"), id="environment-not-identifier"
        ),
    ],
)
def test_cs4_48_anything_the_objects_refuse_is_refused(spoil: Any) -> None:
    doc = document()
    spoil(doc)
    with pytest.raises(S().InvalidChangeSet):
        S().from_json(text_of(doc))


def test_cs4_48_a_key_it_does_not_know_is_ignored_at_any_level() -> None:
    s = rich()
    doc = json.loads(S().to_json(s))
    doc["later_minor"] = {"anything": 1}
    doc["before"]["note"] = "x"
    doc["before"]["measured"][0]["weight"] = 2
    doc["close"]["grace"] = 5
    doc["candidates"][0]["score_hint"] = None
    doc["candidates"][0]["steps"][0]["lag"] = 3
    doc["candidates"][0]["steps"][0]["change"]["region"] = "eu"
    doc["held"][0]["since"] = "x"
    doc["gaps"][0]["detail"] = "y"
    doc["refusals"][0]["kinds"] = []
    assert S().from_json(json.dumps(doc)) == s


# --- CS4.49 ---------------------------------------------------------------------------------------


def test_cs4_49_public_passes_every_embedded_change_through_cs1_s_public_and_nothing_else() -> None:
    sets = S()
    s = rich()
    p = sets.public(s)
    for field in ("environment", "before", "close", "gaps", "refusals", "conflicts"):
        assert getattr(p, field) == getattr(s, field)
    for mine, theirs in zip(p.candidates, s.candidates):
        assert (mine.service, mine.kind, mine.before, mine.after) == (
            theirs.service,
            theirs.kind,
            theirs.before,
            theirs.after,
        )
        assert [st.change for st in mine.steps] == [pu.public(st.change) for st in theirs.steps]
        assert [(st.at, st.precision, st.late) for st in mine.steps] == [
            (st.at, st.precision, st.late) for st in theirs.steps
        ]
    assert [sg.evidence.detail for h in s.held for sg in h.change.sightings if sg.evidence], (
        "the held change carries a finding"
    )
    assert [h.change for h in p.held] == [pu.public(h.change) for h in s.held]
    assert all(sg.evidence.detail == {} for h in p.held for sg in h.change.sightings if sg.evidence)
    assert [h.reason for h in p.held] == [h.reason for h in s.held]
    assert [[st.change for st in r.steps] for r in p.rolled_back] == [
        [pu.public(st.change) for st in r.steps] for r in s.rolled_back
    ]


def test_cs4_49_public_twice_is_public_once_and_the_id_is_kept() -> None:
    sets = S()
    s = rich()
    assert sets.public(sets.public(s)) == sets.public(s)
    assert sets.public(s).id == s.id
    assert sets.public(s) != s, "the rich set carries findings that the public form drops"
    assert sets.from_json(sets.to_json(sets.public(s))) == sets.public(s)


def test_cs4_49_the_public_form_carries_no_finding() -> None:
    doc = json.loads(S().to_json(S().public(rich())))
    details = [
        s["change"]["sightings"][i]["evidence"]["detail"]
        for c in doc["candidates"]
        for s in c["steps"]
        for i in range(len(s["change"]["sightings"]))
        if s["change"]["sightings"][i]["evidence"]
    ]
    assert details and all(d == {} for d in details)
