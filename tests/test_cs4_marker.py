"""The marker test (CS4.50: no content leaves the customer's side).

A marked prompt, payload, path and key are planted where content can reach a set: at depth in an
`Evidence.detail` on a step's change and on a held change, in the one line of an intake's
`InstrumentError`, and in a `Refused.reason`. None may appear in anything the module emits for the
other side (`to_json(public(s))`, `s.id`, the next before point, a close time, the environments,
every `Gap` and `Refusals`), nor in the text of any exception it raises on those inputs. In
`to_json(s)`, the customer-side form, a marker may appear only inside an embedded change's
`detail`.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, S, approx, at, ch

PROMPT = "MARKED PROMPT 4b2f you are a refunds agent, refund in cents"
PAYLOAD = '{"MARKED PAYLOAD 9d1e": "card ending 4242"}'
PATH = "/Users/someone/MARKED-PATH-77aa/customers.csv"
KEY = "sk-live-MARKEDKEY5c3a9f"
SEARCHED = ("MARKED PROMPT 4b2f", "MARKED PAYLOAD 9d1e", "MARKED-PATH-77aa", "MARKEDKEY5c3a9f")


def marked_evidence() -> Any:
    return pu.Evidence(
        word="Failing",
        detail={
            "findings": [{"rule": "latency", "sample": {"prompt": PROMPT, "body": PAYLOAD}}],
            "where": {"file": PATH, "auth": {"header": KEY}},
            KEY: [PROMPT],
        },
    )


def inputs() -> dict[str, Any]:
    line = f"poll failed: {PROMPT} {PAYLOAD} at {PATH} with {KEY}"
    return {
        "changes": [
            ch("v0", "v1", 5, source="hub", evidence=marked_evidence()),
            ch("v1", "v2", 12, source="git"),
            approx(
                "c0", "c1", 29, node=sh.PRICING_CONFIG, source="hub", evidence=marked_evidence()
            ),
        ],
        "before": sh.before_point({PRICING: "v0"}),
        "intakes": [
            pu.Intake(
                source="hub",
                changes=(),
                refused=(pu.Refused(reason=f"refused {PAYLOAD} {KEY}", invariant="not_taken"),),
                error=pu.InstrumentError(line, source="hub", during="poll"),
                covered=None,
            ),
            sh.intake(
                "git", covered=(at(-5), at(20)), refused=[f"bad record from {PATH}: {PROMPT}"]
            ),
        ],
        "sources": [sh.source_info("hub"), sh.source_info("git")],
    }


def built() -> Any:
    i = inputs()
    return sh.build(i["changes"], before=i["before"], intakes=i["intakes"], sources=i["sources"])


def absent(*emitted: Any) -> None:
    h.assert_absent(SEARCHED, *emitted)


def strip_details(value: Any) -> Any:
    """The JSON with every finding of every embedded change taken out."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "evidence" and isinstance(v, dict) and "detail" in v:
                out[k] = {kk: vv for kk, vv in v.items() if kk != "detail"}
            else:
                out[k] = strip_details(v)
        return out
    if isinstance(value, list):
        return [strip_details(v) for v in value]
    return value


def test_cs4_50_the_markers_are_planted() -> None:
    # The customer-side form keeps the findings, so the markers are there to be found.
    text = S().to_json(built())
    assert "MARKED PROMPT 4b2f" in text and "MARKEDKEY5c3a9f" in text
    s = built()
    assert s.held and s.candidates and s.gaps and s.refusals


def test_cs4_50_nothing_that_may_leave_carries_a_marker() -> None:
    sets = S()
    s = built()
    absent(sets.to_json(sets.public(s)), s.id, sets.next_before(s), sets.public(s).id)
    i = inputs()
    absent(
        sets.close_time(
            i["changes"],
            environment=sh.ENV,
            before=i["before"],
            quiet=sh.QUIET,
            longest_wait=sh.LONGEST,
        )
    )
    absent(sets.environments(i["changes"]))


def test_cs4_50_no_gap_and_no_refusal_count_carries_a_marker() -> None:
    s = built()
    absent(*s.gaps, *s.refusals)
    assert {g.why for g in s.gaps} == {"error", "not_polled"}


def test_cs4_50_in_the_customer_side_form_a_marker_is_only_inside_a_detail() -> None:
    text = S().to_json(built())
    assert any(m in text for m in ("MARKEDKEY5c3a9f", "MARKED-PATH-77aa"))
    rest = json.dumps(strip_details(json.loads(text)))
    for marker in SEARCHED:
        assert marker not in rest


class Stranger:
    def __repr__(self) -> str:
        return f"Stranger({PROMPT} {PAYLOAD} {PATH} {KEY})"

    __str__ = __repr__


def raised(call: Any) -> BaseException:
    with pytest.raises(Exception) as caught:
        call()
    return caught.value


def test_cs4_50_no_refusal_on_these_inputs_carries_a_marker() -> None:
    sets = S()
    i = inputs()
    s = built()
    text = sets.to_json(s)
    doc = json.loads(text)
    wrong_id = dict(doc, id="0" * 16)
    unknown_why = json.loads(text)
    unknown_why["gaps"][0]["why"] = "timeout"
    bad_change = json.loads(text)
    bad_change["candidates"][0]["steps"][0]["change"]["kind"] = "deploy"
    rule = sets.Close(at=sh.C0, by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    errors = [
        raised(
            lambda: sh.build(
                i["changes"],
                before=i["before"],
                close=sh.by_measurement(at(-1)),
                intakes=i["intakes"],
                sources=i["sources"],
            )
        ),
        raised(
            lambda: sh.build(
                i["changes"],
                before=i["before"],
                environment="prod uction",
                intakes=i["intakes"],
                sources=i["sources"],
            )
        ),
        raised(
            lambda: sh.build(
                i["changes"][2:],
                before=i["before"],
                close=rule,
                intakes=i["intakes"],
                sources=i["sources"],
            )
        ),
        raised(
            lambda: sh.build(
                [*i["changes"], Stranger()],
                before=i["before"],
                intakes=i["intakes"],
                sources=i["sources"],
            )
        ),
        raised(
            lambda: sh.build(
                i["changes"],
                before=i["before"],
                intakes=[*i["intakes"], Stranger()],
                sources=i["sources"],
            )
        ),
        raised(
            lambda: sh.build(
                i["changes"],
                before=i["before"],
                intakes=i["intakes"],
                sources=[*i["sources"], Stranger()],
            )
        ),
        raised(lambda: sh.close_time([*i["changes"], Stranger()], before=i["before"])),
        raised(lambda: sets.from_json(json.dumps(wrong_id))),
        raised(lambda: sets.from_json(json.dumps(unknown_why))),
        raised(lambda: sets.from_json(json.dumps(bad_change))),
        raised(lambda: sets.from_json(text[:-40])),
    ]
    assert all(isinstance(e, (TypeError, ValueError, pu.ChangeError)) for e in errors), [
        type(e) for e in errors
    ]
    for error in errors:
        absent(error)
        absent(str(error), repr(error))
