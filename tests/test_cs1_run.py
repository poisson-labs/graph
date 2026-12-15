"""Calling a source through the four `run_*` functions (CS1.21 to CS1.30).

Every source here is `tests.outside.sources:Fake`, loaded by its import path, which writes down
each call it receives: "never calls the source" is read from that list.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h

SINCE = h.at(-60)
UNTIL = h.at(60)


def stable() -> Any:
    return pu.Evidence(word="Stable", detail={"checks": 3})


# --- CS1.21 -------------------------------------------------------------------------------

NOT_UTC = [
    pytest.param(datetime(2026, 11, 12, 13, 0, 0), id="naive"),
    pytest.param(
        datetime(2026, 11, 12, 13, 0, 0, tzinfo=timezone(timedelta(hours=-5))), id="minus-five"
    ),
    pytest.param("2026-11-12T13:00:00Z", id="text"),
    pytest.param(None, id="none"),
]


@pytest.mark.parametrize("since", NOT_UTC)
def test_cs1_21_a_since_that_is_not_aware_utc_is_refused_before_the_source_is_called(
    since: Any,
) -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls)
    with pytest.raises(ValueError):
        pu.run_poll(h.handle(loaded), since=since, until=UNTIL)
    assert h.called(calls, "poll") == 0


@pytest.mark.parametrize("until", NOT_UTC)
def test_cs1_21_an_until_that_is_not_aware_utc_is_refused_before_the_source_is_called(
    until: Any,
) -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls)
    with pytest.raises(ValueError):
        pu.run_poll(h.handle(loaded), since=SINCE, until=until)
    assert h.called(calls, "poll") == 0


@pytest.mark.parametrize(
    "until", [SINCE, SINCE - timedelta(microseconds=1), SINCE - timedelta(days=1)]
)
def test_cs1_21_an_interval_that_does_not_run_forward_is_refused_before_the_source_is_called(
    until: datetime,
) -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls)
    with pytest.raises(ValueError):
        pu.run_poll(h.handle(loaded), since=SINCE, until=until)
    assert h.called(calls, "poll") == 0


def test_cs1_21_the_source_is_asked_for_exactly_the_interval_given() -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls)
    h.run_poll(loaded, since=SINCE, until=UNTIL)
    assert calls[-1] == ("poll", {"since": SINCE, "until": UNTIL})


# --- CS1.22 -------------------------------------------------------------------------------


def test_cs1_22_a_source_that_does_not_poll_is_never_polled() -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls, modes={"push"})
    with pytest.raises(pu.ChangeError):
        h.run_poll(loaded)
    assert h.called(calls, "poll") == 0


def test_cs1_22_a_source_that_takes_no_push_is_never_handed_one() -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls, modes={"poll"})
    with pytest.raises(pu.ChangeError):
        h.run_receive(loaded)
    assert h.called(calls, "receive") == 0


def test_cs1_22_a_source_that_does_not_pin_is_never_asked_to_pin() -> None:
    calls: list[Any] = []
    loaded = h.load(
        "Fake", calls=calls, pins=False, pin=pu.Pin(side="after", kind="image", ref="r1")
    )
    assert h.run_pin(loaded, change=h.change(pinnable=h.BOTH), side="after") is None
    assert h.run_pin(loaded, change=h.change(pinnable=h.BOTH), side="before") is None
    assert h.called(calls, "pin") == 0


def test_cs1_22_a_source_that_does_not_judge_is_never_asked_for_evidence() -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls, judges=False, evidence=stable())
    assert h.run_evidence(loaded, change=h.change()) is None
    assert h.called(calls, "evidence") == 0


# --- CS1.23 -------------------------------------------------------------------------------

RAISED = [
    pytest.param(RuntimeError("upstream returned 503"), id="runtime-error"),
    pytest.param(ValueError("could not parse the page"), id="value-error"),
    pytest.param(TimeoutError(), id="timeout"),
    pytest.param(KeyError("deployments"), id="key-error"),
    pytest.param(SystemExit(2), id="system-exit"),
]


@pytest.mark.parametrize("raised", RAISED)
def test_cs1_23_a_poll_that_raised_is_an_intake_with_the_error_and_nothing_else(
    raised: BaseException,
) -> None:
    loaded = h.load("Fake", poll=raised)
    intake = h.run_poll(loaded)
    assert isinstance(intake, pu.Intake)
    assert intake.source == "acme"
    assert isinstance(intake.error, pu.InstrumentError)
    assert (intake.error.source, intake.error.during) == ("acme", "poll")
    assert h.one_line(str(intake.error))
    assert intake.changes == ()
    assert intake.covered is None


@pytest.mark.parametrize("raised", RAISED)
def test_cs1_23_a_receive_that_raised_is_an_intake_with_the_error_and_nothing_else(
    raised: BaseException,
) -> None:
    loaded = h.load("Fake", receive=raised)
    intake = h.run_receive(loaded)
    assert isinstance(intake.error, pu.InstrumentError)
    assert (intake.error.source, intake.error.during) == ("acme", "receive")
    assert intake.changes == ()
    assert intake.covered is None


def test_cs1_23_a_source_that_raises_one_of_the_package_s_own_errors_is_still_an_instrument_error() -> (
    None
):
    def poll(*, since: Any, until: Any) -> Any:
        raise pu.InvalidChange("the adapter built a record wrong")

    intake = h.run_poll(h.load("Fake", poll=poll))
    assert isinstance(intake.error, pu.InstrumentError)
    assert intake.changes == ()
    assert intake.covered is None


def test_cs1_23_a_poll_that_raised_never_equals_a_poll_that_found_nothing() -> None:
    raised = h.run_poll(h.load("Fake", poll=RuntimeError("upstream returned 503")))
    quiet = h.run_poll(h.load("Fake", poll=[]))
    assert quiet.error is None
    assert quiet.changes == ()
    assert raised != quiet
    assert raised.error is not None


def test_cs1_23_a_receive_that_raised_never_equals_a_receive_that_reported_nothing() -> None:
    raised = h.run_receive(h.load("Fake", receive=RuntimeError("could not parse the body")))
    quiet = h.run_receive(h.load("Fake", receive=[]))
    assert quiet.error is None
    assert raised != quiet


@pytest.mark.parametrize("run", ["poll", "receive"])
def test_cs1_23_a_keyboard_interrupt_passes_through(run: str) -> None:
    loaded = h.load("Fake", poll=KeyboardInterrupt(), receive=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        if run == "poll":
            h.run_poll(loaded)
        else:
            h.run_receive(loaded)


# --- CS1.24 -------------------------------------------------------------------------------


def wrong_shapes() -> dict[str, Any]:
    good = h.change()
    return {
        "none": None,
        "a-tuple-of-changes": (good,),
        "one-change-not-in-a-list": good,
        "a-dict": {"changes": [good]},
        "a-generator": (c for c in [good]),
        "a-set": {good},
        "text": "no changes",
        "a-list-holding-a-dict": [good, {"service": "pricing"}],
        "a-list-holding-none": [None],
        "a-list-holding-a-list": [[good]],
        "a-list-holding-a-sighting": [good, h.sighting()],
    }


SHAPES = [
    "none",
    "a-tuple-of-changes",
    "one-change-not-in-a-list",
    "a-dict",
    "a-generator",
    "a-set",
    "text",
    "a-list-holding-a-dict",
    "a-list-holding-none",
    "a-list-holding-a-list",
    "a-list-holding-a-sighting",
]


@pytest.mark.parametrize("shape", SHAPES)
def test_cs1_24_a_poll_answer_of_the_wrong_shape_keeps_nothing(shape: str) -> None:
    answer = wrong_shapes()[shape]
    intake = h.run_poll(h.load("Fake", poll=lambda *, since, until: answer))
    assert isinstance(intake.error, pu.InstrumentError)
    assert (intake.error.source, intake.error.during) == ("acme", "poll")
    assert intake.changes == ()
    assert intake.covered is None


@pytest.mark.parametrize("shape", SHAPES)
def test_cs1_24_a_receive_answer_of_the_wrong_shape_keeps_nothing(shape: str) -> None:
    answer = wrong_shapes()[shape]
    intake = h.run_receive(h.load("Fake", receive=lambda *, headers, body: answer))
    assert isinstance(intake.error, pu.InstrumentError)
    assert (intake.error.source, intake.error.during) == ("acme", "receive")
    assert intake.changes == ()
    assert intake.covered is None


# --- CS1.25 -------------------------------------------------------------------------------


def unwanted() -> dict[str, tuple[dict[str, Any], Any]]:
    """Each refusal of CS1.25: how the source declares itself, and the change it then returns."""
    return {
        "a-kind-it-did-not-declare": (
            {"kinds": {"code_deploy", "flag"}},
            h.change(kind="prompt", id="bad"),
        ),
        "two-sightings": (
            {},
            h.change(sightings=(h.sighting(id="bad"), h.sighting(id="bad2"))),
        ),
        "a-sighting-naming-another-source": (
            {},
            h.change(source="hub", id="bad"),
        ),
        "exact-from-a-source-that-declared-minute": (
            {"precision": "minute"},
            h.change(precision="exact", id="bad"),
        ),
        "exact-from-a-source-that-declared-approximate": (
            {"precision": "approximate"},
            h.change(precision="exact", id="bad"),
        ),
        "minute-from-a-source-that-declared-approximate": (
            {"precision": "approximate"},
            h.change(precision="minute", id="bad"),
        ),
        "evidence-from-a-source-that-does-not-judge": (
            {"judges": False},
            h.change(evidence=stable(), id="bad"),
        ),
        "pinnable-from-a-source-that-does-not-pin": (
            {"pins": False},
            h.change(pinnable={"after"}, id="bad"),
        ),
    }


UNWANTED = sorted(
    [
        "a-kind-it-did-not-declare",
        "two-sightings",
        "a-sighting-naming-another-source",
        "exact-from-a-source-that-declared-minute",
        "exact-from-a-source-that-declared-approximate",
        "minute-from-a-source-that-declared-approximate",
        "evidence-from-a-source-that-does-not-judge",
        "pinnable-from-a-source-that-does-not-pin",
    ]
)


def good_pair(declared: dict[str, Any]) -> tuple[Any, Any]:
    """Two changes any of the declarations above accepts, one each side of the bad one in time."""
    precision = declared.get("precision", "exact")
    first = h.change(after="g1", id="good1", when=h.at(-5), precision=precision)
    second = h.change(after="g2", id="good2", when=h.at(5), precision=precision)
    return first, second


def assert_refused_once(intake: Any) -> None:
    assert intake.error is None
    assert len(intake.refused) == 1
    refused = intake.refused[0]
    assert isinstance(refused, pu.Refused)
    assert h.one_line(refused.reason)
    assert refused.invariant == "not_taken"


@pytest.mark.parametrize("case", UNWANTED)
def test_cs1_25_a_polled_change_the_source_had_no_right_to_report_is_refused_alone(
    case: str,
) -> None:
    declared, bad = unwanted()[case]
    first, second = good_pair(declared)
    intake = h.run_poll(h.load("Fake", **declared, poll=[second, bad, first]))
    assert_refused_once(intake)
    assert intake.changes == (first, second)


@pytest.mark.parametrize("case", UNWANTED)
def test_cs1_25_a_pushed_change_the_source_had_no_right_to_report_is_refused_alone(
    case: str,
) -> None:
    declared, bad = unwanted()[case]
    first, second = good_pair(declared)
    intake = h.run_receive(h.load("Fake", **declared, receive=[second, bad, first]))
    assert_refused_once(intake)
    assert intake.changes == (first, second)


@pytest.mark.parametrize(
    "when",
    [
        pytest.param(UNTIL, id="at-until-which-is-not-included"),
        pytest.param(UNTIL + timedelta(seconds=1), id="after-until"),
        pytest.param(SINCE - timedelta(microseconds=1), id="just-before-since"),
        pytest.param(SINCE - timedelta(days=30), id="long-before-since"),
    ],
)
def test_cs1_25_a_polled_change_outside_the_interval_is_refused_alone(when: datetime) -> None:
    inside = h.change(after="g1", id="good1", when=h.at(0))
    outside = h.change(after="late", id="bad", when=when)
    intake = h.run_poll(h.load("Fake", poll=[outside, inside]), since=SINCE, until=UNTIL)
    assert_refused_once(intake)
    assert intake.changes == (inside,)


def test_cs1_25_the_interval_includes_since_and_everything_up_to_until() -> None:
    at_since = h.change(after="g1", id="good1", when=SINCE)
    last_moment = h.change(after="g2", id="good2", when=UNTIL - timedelta(microseconds=1))
    intake = h.run_poll(h.load("Fake", poll=[last_moment, at_since]), since=SINCE, until=UNTIL)
    assert intake.refused == ()
    assert intake.error is None
    assert intake.changes == (at_since, last_moment)


def test_cs1_25_a_push_has_no_interval_to_be_outside() -> None:
    long_ago = h.change(when=h.at(-60 * 24 * 365))
    intake = h.run_receive(h.load("Fake", receive=[long_ago]))
    assert intake.refused == ()
    assert intake.changes == (long_ago,)


def test_cs1_25_every_bad_change_is_refused_and_every_good_one_kept() -> None:
    first, second = good_pair({"precision": "minute"})
    bad = [
        h.change(kind="prompt", id="bad1", precision="minute"),
        h.change(source="hub", id="bad2", precision="minute"),
        h.change(precision="exact", id="bad3"),
        h.change(evidence=stable(), id="bad4", precision="minute"),
        h.change(pinnable={"after"}, id="bad5", precision="minute"),
        h.change(after="late", id="bad6", when=UNTIL, precision="minute"),
    ]
    loaded = h.load(
        "Fake",
        kinds={"code_deploy"},
        precision="minute",
        pins=False,
        judges=False,
        poll=[bad[0], second, bad[1], bad[2], first, bad[3], bad[4], bad[5]],
    )
    intake = h.run_poll(loaded, since=SINCE, until=UNTIL)
    assert intake.error is None
    assert intake.changes == (first, second)
    assert len(intake.refused) == 6
    assert all(r.invariant == "not_taken" and h.one_line(r.reason) for r in intake.refused)


def test_cs1_25_a_worse_precision_than_declared_is_kept() -> None:
    rough = h.change(precision="approximate")
    minute = h.change(after="c2", id="e2", precision="minute", when=h.at(1))
    intake = h.run_poll(h.load("Fake", precision="minute", poll=[rough, minute]))
    assert intake.refused == ()
    assert intake.changes == (rough, minute)


def test_cs1_25_what_a_capable_source_may_report_is_kept_whole() -> None:
    c = h.change(pinnable=h.BOTH, evidence=stable(), kind="flag")
    intake = h.run_poll(h.load("Fake", kinds={"flag"}, poll=[c]))
    assert intake.refused == ()
    assert intake.changes == (c,)


def test_cs1_25_the_changes_of_an_intake_are_in_their_documented_order() -> None:
    same_time_a = h.change(after="a1", id="e1", when=h.at(2))
    same_time_b = h.change(after="b1", id="e2", when=h.at(2))
    earliest = h.change(after="z9", id="e3", when=h.at(-9))
    latest = h.change(after="a0", id="e4", when=h.at(9))
    given = [latest, same_time_b, earliest, same_time_a]
    expected = h.in_order(given)
    assert expected[0] == earliest and expected[-1] == latest
    assert h.run_poll(h.load("Fake", poll=given)).changes == expected
    assert h.run_receive(h.load("Fake", receive=list(reversed(given)))).changes == expected


# --- CS1.26 -------------------------------------------------------------------------------


@pytest.mark.parametrize("found", [0, 1, 3])
def test_cs1_26_a_poll_that_worked_covers_exactly_its_interval(found: int) -> None:
    changes = [h.change(after=f"c{n + 1}", id=f"e{n}", when=h.at(n)) for n in range(found)]
    intake = h.run_poll(h.load("Fake", poll=changes), since=SINCE, until=UNTIL)
    assert intake.error is None
    assert intake.covered == (SINCE, UNTIL)
    assert isinstance(intake.covered, tuple)
    assert len(intake.changes) == found


def test_cs1_26_a_poll_that_returned_a_refused_record_still_covers_its_interval() -> None:
    # The call worked, and the refusal is listed beside what was kept, so the
    # layer above can see both that the interval was heard and that one record in it was not taken.
    kept = h.change(after="g1", id="good1", when=h.at(-5))
    unwanted = h.change(source="hub", id="bad")
    intake = h.run_poll(h.load("Fake", poll=[unwanted, kept]), since=SINCE, until=UNTIL)
    assert intake.error is None
    assert len(intake.refused) == 1
    assert intake.changes == (kept,)
    assert intake.covered == (SINCE, UNTIL)


def test_cs1_26_a_push_never_covers_an_interval_whatever_came_of_it() -> None:
    worked = h.run_receive(h.load("Fake", receive=[h.change()]))
    empty = h.run_receive(h.load("Fake", receive=[]))
    rejected = h.run_receive(h.load("Fake", receive=pu.Rejected("bad signature")))
    raised = h.run_receive(h.load("Fake", receive=RuntimeError("could not parse")))
    assert len(worked.changes) == 1
    for intake in (worked, empty, rejected, raised):
        assert intake.covered is None


# --- CS1.27 -------------------------------------------------------------------------------

BODY_MARKER = "MARKED-PAYLOAD-51d0c4"
HEADER_MARKER = "MARKED-KEY-9a77e2"


def rejected_intake(message: str = "the signature does not match") -> Any:
    def receive(*, headers: Any, body: Any) -> Any:
        raise pu.Rejected(message)

    return h.run_receive(
        h.load("Fake", receive=receive),
        headers={"X-Acme-Signature": HEADER_MARKER, "Content-Type": "application/json"},
        body=f'{{"deploy": "{BODY_MARKER}"}}'.encode(),
    )


def test_cs1_27_a_rejected_push_is_no_change_and_no_error_and_one_line_of_refusal() -> None:
    intake = rejected_intake()
    assert intake.source == "acme"
    assert intake.changes == ()
    assert intake.error is None
    assert intake.covered is None
    assert len(intake.refused) == 1
    assert h.one_line(intake.refused[0].reason)
    assert h.REJECTED_WORD in intake.refused[0].reason.lower()
    assert intake.refused[0].invariant == "not_verified"


def test_cs1_27_nothing_of_the_rejected_request_is_in_the_intake() -> None:
    intake = rejected_intake()
    h.assert_absent([BODY_MARKER, HEADER_MARKER], intake, intake.refused, repr(intake))


def test_cs1_27_nothing_of_the_request_gets_in_through_the_source_s_own_words() -> None:
    # A careless adapter quotes the request in the exception it raises. The refusal is the
    # core's line, not the adapter's.
    intake = rejected_intake(f"bad signature {HEADER_MARKER} on body {BODY_MARKER}")
    assert len(intake.refused) == 1
    h.assert_absent([BODY_MARKER, HEADER_MARKER], intake, repr(intake))


def test_cs1_27_a_rejected_push_is_not_a_push_that_reported_nothing() -> None:
    assert rejected_intake() != h.run_receive(h.load("Fake", receive=[]))


# --- CS1.28 -------------------------------------------------------------------------------


def received(headers: Mapping[str, str], body: bytes) -> tuple[Any, Any, Any]:
    seen: dict[str, Any] = {}

    def receive(*, headers: Any, body: Any) -> Any:
        seen["headers"], seen["body"] = headers, body
        return []

    intake = h.run_receive(h.load("Fake", receive=receive), headers=headers, body=body)
    assert intake.error is None
    return seen["headers"], seen["body"], intake


def test_cs1_28_header_lookup_ignores_case() -> None:
    headers, _, _ = received(
        {"X-Hub-Signature": "sha256=abc", "content-type": "application/json"}, b"{}"
    )
    assert isinstance(headers, Mapping)
    for name in ("X-Hub-Signature", "x-hub-signature", "X-HUB-SIGNATURE", "x-HuB-sIgNaTuRe"):
        assert headers[name] == "sha256=abc"
        assert headers.get(name) == "sha256=abc"
        assert name in headers
    assert headers["Content-Type"] == "application/json"
    assert headers.get("X-Missing") is None
    assert "X-Missing" not in headers
    assert len(headers) == 2
    with pytest.raises(KeyError):
        headers["X-Missing"]


def test_cs1_28_headers_are_read_only() -> None:
    given = {"X-Hub-Signature": "sha256=abc"}
    headers, _, _ = received(given, b"{}")
    with pytest.raises((TypeError, AttributeError)):
        headers["X-Hub-Signature"] = "forged"
    with pytest.raises((TypeError, AttributeError)):
        headers["X-New"] = "added"
    with pytest.raises((TypeError, AttributeError)):
        del headers["X-Hub-Signature"]
    for method in ("pop", "clear", "update", "setdefault", "popitem"):
        assert not hasattr(headers, method)
    assert headers["x-hub-signature"] == "sha256=abc"
    assert given == {"X-Hub-Signature": "sha256=abc"}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b'{"deployment": {"id": "d1"}}', id="json"),
        pytest.param(b"", id="empty"),
        pytest.param(b"\xff\xfe\x00\x80 not utf-8 \xc3\x28", id="not-utf-8"),
        pytest.param(b'{"unterminated": ', id="broken-json"),
        pytest.param(b"  \r\n padded \x00 \r\n", id="whitespace-and-nul"),
        pytest.param(bytes(range(256)) * 8, id="every-byte"),
    ],
)
def test_cs1_28_the_body_reaches_the_source_as_the_exact_bytes_given(body: bytes) -> None:
    _, seen, intake = received({}, body)
    assert type(seen) is bytes
    assert seen == body
    assert intake.error is None


# --- CS1.29 -------------------------------------------------------------------------------


@pytest.mark.parametrize("side", ["before", "after"])
def test_cs1_29_a_pin_for_the_side_asked_is_returned(side: str) -> None:
    calls: list[Any] = []
    c = h.change(pinnable=h.BOTH)
    loaded = h.load(
        "Fake", calls=calls, pin=lambda *, change, side: pu.Pin(side=side, kind="image", ref="r1")
    )
    assert h.run_pin(loaded, change=c, side=side) == pu.Pin(side=side, kind="image", ref="r1")
    assert calls[-1] == ("pin", {"change": c, "side": side})


def test_cs1_29_none_means_this_change_cannot_be_pinned() -> None:
    loaded = h.load("Fake", pin=None)
    assert h.run_pin(loaded, change=h.change(pinnable=h.BOTH), side="after") is None


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(
            lambda: pu.Pin(side="before", kind="image", ref="r1"), id="a-pin-for-the-other-side"
        ),
        pytest.param(lambda: {"side": "after", "kind": "image", "ref": "r1"}, id="a-dict"),
        pytest.param(lambda: "registry/pricing:9f3c", id="text"),
        pytest.param(lambda: ("after", "image", "r1"), id="a-tuple"),
        pytest.param(lambda: [pu.Pin(side="after", kind="image", ref="r1")], id="a-list-of-pins"),
        pytest.param(lambda: True, id="true"),
        pytest.param(lambda: RuntimeError("registry unreachable"), id="an-exception"),
        pytest.param(lambda: pu.Rejected("not a push"), id="rejected-has-no-meaning-here"),
    ],
)
def test_cs1_29_anything_else_from_pin_is_an_instrument_error_during_pin(answer: Any) -> None:
    loaded = h.load("Fake", pin=answer())
    with pytest.raises(pu.InstrumentError) as failed:
        h.run_pin(loaded, change=h.change(pinnable=h.BOTH), side="after")
    assert (failed.value.source, failed.value.during) == ("acme", "pin")
    assert h.one_line(str(failed.value))


@pytest.mark.parametrize(
    ("pinnable", "side"),
    [
        ((), "after"),
        ((), "before"),
        (("after",), "before"),
        (("before",), "after"),
        (("before", "after"), "both"),
        (("after",), ""),
    ],
)
def test_cs1_29_a_side_the_change_does_not_offer_is_refused_before_the_source_is_called(
    pinnable: tuple[str, ...], side: str
) -> None:
    calls: list[Any] = []
    loaded = h.load("Fake", calls=calls, pin=pu.Pin(side="after", kind="image", ref="r1"))
    with pytest.raises(ValueError):
        h.run_pin(loaded, change=h.change(pinnable=pinnable), side=side)
    assert h.called(calls, "pin") == 0


# --- CS1.30 -------------------------------------------------------------------------------


def test_cs1_30_evidence_is_returned_as_the_source_gave_it() -> None:
    calls: list[Any] = []
    c = h.change()
    evidence = pu.Evidence(
        word="Failing", detail={"findings": [{"rule": "error-rate", "value": 0.31}]}
    )
    loaded = h.load("Fake", calls=calls, evidence=evidence)
    assert h.run_evidence(loaded, change=c) == evidence
    assert calls[-1] == ("evidence", {"change": c})


def test_cs1_30_none_means_no_judgement_yet() -> None:
    assert h.run_evidence(h.load("Fake", evidence=None), change=h.change()) is None


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda: "Stable", id="the-word-alone"),
        pytest.param(lambda: {"word": "Stable", "detail": {}}, id="a-dict"),
        pytest.param(lambda: ("Stable", {}), id="a-tuple"),
        pytest.param(lambda: [pu.Evidence(word="Stable", detail={})], id="a-list"),
        pytest.param(lambda: False, id="false"),
        pytest.param(lambda: 0.97, id="a-score"),
        pytest.param(lambda: RuntimeError("upstream returned 500"), id="an-exception"),
    ],
)
def test_cs1_30_anything_else_from_evidence_is_an_instrument_error_during_evidence(
    answer: Any,
) -> None:
    loaded = h.load("Fake", evidence=answer())
    with pytest.raises(pu.InstrumentError) as failed:
        h.run_evidence(loaded, change=h.change())
    assert (failed.value.source, failed.value.during) == ("acme", "evidence")
    assert h.one_line(str(failed.value))
