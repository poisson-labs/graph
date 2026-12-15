"""The kit for adapter authors, `poisson_graph.testing` (CS1.46 and CS1.47).

CS1.48 is in tests/test_cs1_imports.py.

Four things about the kit's pieces are held here. The tests that rest on each carry its letter.

  K1  What `ScriptedSource` is scripted with. It is a fake upstream that answers by what it
      is asked, not by how many times: `polls` is the changes it holds, and `poll` returns those
      in the interval, in the order scripted; `pushes` is `(body, changes)` pairs, and `receive`
      returns the changes scripted for exactly those bytes and raises `Rejected` for any other;
      `pins` is `(change key, Pin)` pairs and `evidences` is `(change key, Evidence)` pairs,
      `None` where nothing was scripted; `raises` is an exception every one of the four raises.
      (A script answered call by call cannot be written to pass `check_source`, which does not
      say how many calls it makes.)
  K2  What a `Failure` holds: `check`, the check's number as text, as `passed` holds them, and
      `reason`, one line. A `skipped` entry begins with its check's number and gives a reason.
  K3  What `check_source` is told: `sample_push` is `(headers, body)`, `window` is
      `(since, until)`, and the keyword `markers` is the marked strings check 9 looks for,
      skipped when there are none.
  K4  How check 1 sees a second `describe()` answer when it is handed one loaded source: the
      kit asks the source again itself.
"""

from __future__ import annotations

import itertools
from datetime import timedelta
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests.outside.sources import windowed

WINDOW = (h.at(-60), h.at(60))
BODY = b'{"deployment": "d2", "status": "live"}'
HEADERS = {"X-Scripted-Signature": "abc123"}
KEY_MARKER = "sk-MARKED-KEY-9a77e2"
ALL_TEN = {str(n) for n in range(1, 11)}


def info(**changed: Any) -> Any:
    fields: dict[str, Any] = {
        "name": "scripted",
        "kinds": frozenset({"code_deploy"}),
        "modes": frozenset({"poll", "push"}),
        "precision": "minute",
        "pins": True,
        "judges": True,
    }
    return pu.SourceInfo(**{**fields, **changed})


def reported(n: int, *, minutes: float, pinnable: Any = ("after",), **more: Any) -> Any:
    return h.change(
        source=more.pop("source", "scripted"),
        id=f"d{n}",
        before=f"v{n - 1}",
        after=f"v{n}",
        when=h.at(minutes),
        precision=more.pop("precision", "minute"),
        pinnable=pinnable,
        **more,
    )


def c1() -> Any:
    return reported(1, minutes=-20, pinnable=h.BOTH)


def c2() -> Any:
    return reported(2, minutes=5)


def c3() -> Any:
    return reported(3, minutes=40, pinnable=())


def after_pin() -> Any:
    return pu.Pin(side="after", kind="image", ref="registry/pricing:v2")


def judged() -> Any:
    return pu.Evidence(word="Stable", detail={"checks": 3})


def scripted(**changed: Any) -> Any:
    """A correct scripted source, built directly."""
    script: dict[str, Any] = {
        "info": info(),
        "polls": (c3(), c1(), c2()),
        "pushes": ((BODY, (c2(),)),),
        "pins": ((c2().key, after_pin()),),
        "evidences": ((c2().key, judged()),),
    }
    return h.kit().ScriptedSource(**{**script, **changed})


def load_scripted(**changed: Any) -> Any:
    """The same, through the front door: the kit's class is found by its import path."""
    script: dict[str, Any] = {
        "info": info(),
        "polls": (c3(), c1(), c2()),
        "pushes": ((BODY, (c2(),)),),
        "pins": ((c2().key, after_pin()),),
        "evidences": ((c2().key, judged()),),
    }
    return pu.load_source("poisson_graph.testing:ScriptedSource", settings={**script, **changed})


def numbers(entries: Any) -> set[str]:
    """The check number each entry of `passed` or `skipped` begins with."""
    found = set()
    for entry in entries:
        digits = "".join(itertools.takewhile(str.isdigit, entry))
        assert digits, entry
        found.add(digits)
    return found


def failed(report: Any) -> set[str]:
    return {f.check for f in report.failed}


def check(loaded: Any, **options: Any) -> Any:
    options.setdefault("window", WINDOW)
    report = h.kit().check_source(loaded, **options)
    assert isinstance(report, h.kit().Report)
    return report


# --- CS1.46: the scripted source ---------------------------------------------------------------


def test_cs1_46_describe_returns_the_info_it_was_scripted_with() -> None:
    assert scripted().describe() == info()
    assert scripted(info=info(precision="approximate")).describe() == info(precision="approximate")


def test_cs1_46_poll_returns_what_was_scripted_in_the_order_scripted() -> None:  # K1
    answer = scripted().poll(since=WINDOW[0], until=WINDOW[1])
    assert isinstance(answer, list)
    assert answer == [c3(), c1(), c2()]


def test_cs1_46_poll_returns_only_what_took_effect_in_the_interval() -> None:  # K1
    source = scripted()
    assert source.poll(since=h.at(-20), until=h.at(5)) == [c1()]
    assert source.poll(since=h.at(-19), until=h.at(41)) == [c3(), c2()]
    assert source.poll(since=h.at(41), until=h.at(60)) == []
    assert source.poll(since=WINDOW[0], until=WINDOW[1]) == [
        c3(),
        c1(),
        c2(),
    ]  # asking twice changes nothing


def test_cs1_46_receive_returns_what_was_scripted_for_those_bytes_and_rejects_any_other() -> (
    None
):  # K1
    source = scripted()
    assert source.receive(headers=HEADERS, body=BODY) == [c2()]
    assert source.receive(headers={}, body=BODY) == [c2()]
    for other in (BODY + b" ", BODY[:-1], b"", BODY.replace(b"d2", b"d3")):
        with pytest.raises(pu.Rejected):
            source.receive(headers=HEADERS, body=other)


def test_cs1_46_pin_and_evidence_return_what_was_scripted_and_none_otherwise() -> None:  # K1
    source = scripted()
    assert source.pin(change=c2(), side="after") == after_pin()
    assert source.pin(change=c2(), side="before") is None
    assert source.pin(change=c1(), side="after") is None
    assert source.evidence(change=c2()) == judged()
    assert source.evidence(change=c1()) is None


def test_cs1_46_a_scripted_source_with_nothing_scripted_answers_with_nothing() -> None:
    source = h.kit().ScriptedSource(info=info())
    assert source.poll(since=WINDOW[0], until=WINDOW[1]) == []
    assert source.pin(change=c1(), side="after") is None
    assert source.evidence(change=c1()) is None
    with pytest.raises(pu.Rejected):
        source.receive(headers={}, body=BODY)


def test_cs1_46_it_raises_what_it_was_scripted_to_raise() -> None:  # K1
    boom = RuntimeError("the upstream is down")
    source = scripted(raises=boom)
    assert source.describe() == info()
    with pytest.raises(RuntimeError) as raised:
        source.poll(since=WINDOW[0], until=WINDOW[1])
    assert raised.value is boom
    with pytest.raises(RuntimeError):
        source.receive(headers=HEADERS, body=BODY)
    with pytest.raises(RuntimeError):
        source.pin(change=c2(), side="after")
    with pytest.raises(RuntimeError):
        source.evidence(change=c2())


def test_cs1_46_it_is_built_with_keywords_only() -> None:
    with pytest.raises(TypeError):
        h.kit().ScriptedSource(info())


def test_cs1_46_driven_through_the_core_a_poll_keeps_the_source_rules() -> None:
    loaded = load_scripted()
    assert isinstance(loaded.source, h.kit().ScriptedSource)
    assert loaded.info == info()
    intake = h.run_poll(loaded, since=WINDOW[0], until=WINDOW[1])
    assert intake == pu.Intake(
        source="scripted", changes=(c1(), c2(), c3()), refused=(), error=None, covered=WINDOW
    )
    half = h.run_poll(loaded, since=h.at(0), until=h.at(60))
    assert (half.changes, half.covered) == ((c2(), c3()), (h.at(0), h.at(60)))


def test_cs1_46_driven_through_the_core_a_push_keeps_the_source_rules() -> None:
    loaded = load_scripted()
    intake = h.run_receive(loaded, headers=HEADERS, body=BODY)
    assert intake == pu.Intake(
        source="scripted", changes=(c2(),), refused=(), error=None, covered=None
    )
    rejected = h.run_receive(loaded, headers=HEADERS, body=BODY + b"x")
    assert (rejected.changes, rejected.error, rejected.covered) == ((), None, None)
    assert len(rejected.refused) == 1


def test_cs1_46_driven_through_the_core_pin_and_evidence_keep_the_source_rules() -> None:
    loaded = load_scripted()
    assert h.run_pin(loaded, change=c2(), side="after") == after_pin()
    assert h.run_pin(loaded, change=c1(), side="before") is None
    with pytest.raises(ValueError):
        h.run_pin(loaded, change=c2(), side="before")
    assert h.run_evidence(loaded, change=c2()) == judged()
    assert h.run_evidence(loaded, change=c3()) is None


def test_cs1_46_driven_through_the_core_what_it_raises_is_an_instrument_error() -> None:
    loaded = load_scripted(raises=RuntimeError("the upstream is down"))
    polled = h.run_poll(loaded)
    assert isinstance(polled.error, pu.InstrumentError)
    assert (polled.changes, polled.covered, polled.error.during) == ((), None, "poll")
    pushed = h.run_receive(loaded, headers=HEADERS, body=BODY)
    assert isinstance(pushed.error, pu.InstrumentError)
    with pytest.raises(pu.InstrumentError):
        h.run_pin(loaded, change=c2(), side="after")
    with pytest.raises(pu.InstrumentError):
        h.run_evidence(loaded, change=c2())


def test_cs1_46_a_scripted_source_that_declares_less_is_asked_for_less() -> None:
    loaded = load_scripted(
        info=info(modes=frozenset({"poll"}), pins=False, judges=False),
        polls=(c3(),),
        pins=(),
        evidences=(),
    )
    assert h.run_poll(loaded).changes == (c3(),)
    with pytest.raises(pu.ChangeError):
        h.run_receive(loaded, headers=HEADERS, body=BODY)
    assert h.run_pin(loaded, change=c2(), side="after") is None
    assert h.run_evidence(loaded, change=c2()) is None


# --- CS1.47: a correct source passes ---------------------------------------------------------


def test_cs1_47_a_correct_scripted_source_passes_all_ten() -> None:  # K1, K3
    report = check(load_scripted(), sample_push=(HEADERS, BODY), markers=[KEY_MARKER])
    assert report.failed == ()
    assert set(report.passed) == ALL_TEN
    assert report.skipped == ()
    assert len(report.passed) == 10


def test_cs1_47_what_does_not_apply_is_skipped_with_a_reason() -> None:  # K2, K3
    lean = load_scripted(
        info=info(modes=frozenset({"poll"}), pins=False, judges=False),
        polls=(c3(),),
        pushes=(),
        pins=(),
        evidences=(),
    )
    report = check(lean)
    assert report.failed == ()
    assert set(report.passed) == {"1", "2", "3", "4", "5", "10"}
    assert numbers(report.skipped) == {"6", "7", "8", "9"}
    for entry in report.skipped:
        number = "".join(itertools.takewhile(str.isdigit, entry))
        assert h.one_line(entry)
        assert len(entry[len(number) :].strip(" :.-(),")) >= 3, f"no reason given: {entry!r}"


def test_cs1_47_every_check_is_passed_failed_or_skipped_and_only_one_of_them() -> None:
    for report in (
        check(load_scripted(), sample_push=(HEADERS, BODY), markers=[KEY_MARKER]),
        check(load_scripted(info=info(modes=frozenset({"poll"})), pushes=())),
        check(h.load("Fake", poll=lambda *, since, until: [h.change(when=until)])),
    ):
        buckets = [set(report.passed), failed(report), numbers(report.skipped)]
        assert set().union(*buckets) == ALL_TEN
        assert sum(len(b) for b in buckets) == 10


def test_cs1_47_a_push_only_source_skips_the_poll_checks() -> None:
    push_only = load_scripted(info=info(modes=frozenset({"push"})), polls=())
    report = check(push_only, sample_push=(HEADERS, BODY), window=None)
    assert report.failed == ()
    assert {"1", "2", "6"} <= set(report.passed)
    assert {"3", "4", "5", "10"} <= numbers(report.skipped)


# --- CS1.47: for each of the nine checks, a source that is wrong in that one way -------------
# (the tenth check is CS1.50's, at the end of this file)


def honest(n: int = 3) -> list[Any]:
    """Changes any `Fake` with its default declaration may report, inside WINDOW."""
    return [
        h.change(
            id=f"e{i}",
            before=f"v{i}",
            after=f"v{i + 1}",
            when=h.at(-30 + 20 * i),
            pinnable=("after",),
        )
        for i in range(n)
    ]


def assert_fails(report: Any, number: str) -> None:
    assert report.failed != ()
    assert number in failed(report), (
        f"check {number} did not fail; failed: {sorted(failed(report))}"
    )
    assert number not in report.passed
    assert number not in numbers(report.skipped)
    for failure in report.failed:
        assert isinstance(failure, h.kit().Failure)
        assert failure.check in ALL_TEN
        assert h.one_line(failure.reason)


def test_cs1_47_check_1_fails_a_source_whose_describe_changes() -> None:  # K4
    turn = itertools.count()

    def describe() -> Any:
        return pu.SourceInfo(
            name="acme",
            kinds=frozenset({"code_deploy"}),
            modes=frozenset({"poll"}),
            precision="exact" if next(turn) == 0 else "minute",
            pins=False,
            judges=False,
        )

    assert_fails(check(h.load("Fake", info=describe, poll=windowed(honest()))), "1")


def test_cs1_47_check_2_fails_a_source_missing_a_method_it_declares() -> None:
    loaded = pu.load_source("tests.outside.sources:Shedding", settings={"changes": []})
    del loaded.source.poll
    assert_fails(check(loaded), "2")


@pytest.mark.parametrize(
    "wrong",
    [
        "outside-the-window",
        "a-kind-it-did-not-declare",
        "another-source-s-name",
        "two-sightings",
        "not-a-change",
    ],
)
def test_cs1_47_check_3_fails_a_poll_that_returns_what_it_should_not(wrong: str) -> None:
    def poll(*, since: Any, until: Any) -> list[Any]:
        bad: Any = {
            "outside-the-window": lambda: h.change(id="bad", after="late", when=until),
            "a-kind-it-did-not-declare": lambda: h.change(id="bad", kind="prompt", when=since),
            "another-source-s-name": lambda: h.change(source="hub", id="bad", when=since),
            "two-sightings": lambda: h.change(
                sightings=(h.sighting(id="bad", when=since), h.sighting(id="bad2", when=since))
            ),
            "not-a-change": lambda: {"service": "pricing"},
        }[wrong]()
        return [*windowed(honest())(since=since, until=until), bad]

    assert_fails(check(h.load("Fake", kinds={"code_deploy"}, poll=poll)), "3")


def test_cs1_47_check_4_fails_a_poll_that_answers_differently_each_time() -> None:
    turn = itertools.count()

    def poll(*, since: Any, until: Any) -> list[Any]:
        fresh = h.change(id=f"n{next(turn)}", after=f"n{next(turn)}", when=since)
        return [*windowed(honest())(since=since, until=until), fresh]

    assert_fails(check(h.load("Fake", poll=poll)), "4")


def test_cs1_47_check_5_fails_a_poll_that_loses_changes_at_the_start_of_each_interval() -> None:
    every_minute = [
        h.change(
            id=f"e{i}", before=f"v{i}", after=f"v{i + 1}", when=WINDOW[0] + timedelta(minutes=i)
        )
        for i in range(120)
    ]

    def poll(*, since: Any, until: Any) -> list[Any]:
        # Drops the first quarter of whatever interval it is asked for, so what two adjoining
        # polls lose is not what one poll over both loses, wherever the seam is put.
        blind_until = since + (until - since) / 4
        return [c for c in every_minute if blind_until <= c.effective_at < until]

    assert_fails(check(h.load("Fake", poll=poll)), "5")


def test_cs1_47_check_6_fails_a_receive_that_takes_a_request_with_a_byte_changed() -> None:
    accepts_anything = h.load(
        "Fake", receive=lambda *, headers, body: [honest()[0]], poll=windowed(honest())
    )
    assert_fails(check(accepts_anything, sample_push=(HEADERS, BODY)), "6")


def test_cs1_47_check_6_fails_a_receive_whose_repeat_is_a_second_change() -> None:
    turn = itertools.count()

    def receive(*, headers: Any, body: Any) -> list[Any]:
        if body != BODY:
            raise pu.Rejected("the signature does not match")
        return [h.change(id="e1", after=f"n{next(turn)}")]

    assert_fails(
        check(
            h.load("Fake", receive=receive, poll=windowed(honest())), sample_push=(HEADERS, BODY)
        ),
        "6",
    )


def test_cs1_47_check_6_fails_a_receive_that_returns_what_is_not_a_change() -> None:
    def receive(*, headers: Any, body: Any) -> list[Any]:
        if body != BODY:
            raise pu.Rejected("the signature does not match")
        return [{"deployment": "d2"}]

    assert_fails(
        check(
            h.load("Fake", receive=receive, poll=windowed(honest())), sample_push=(HEADERS, BODY)
        ),
        "6",
    )


def test_cs1_47_check_7_fails_a_pin_for_the_other_side() -> None:
    def pin(*, change: Any, side: str) -> Any:
        return pu.Pin(side="before" if side == "after" else "after", kind="image", ref="r1")

    assert_fails(check(h.load("Fake", poll=windowed(honest()), pin=pin)), "7")


def test_cs1_47_check_7_fails_a_pin_that_is_not_a_pin() -> None:
    assert_fails(check(h.load("Fake", poll=windowed(honest()), pin="registry/pricing:v2")), "7")


@pytest.mark.parametrize("answer", ["Stable", {"word": "Stable", "detail": {}}, 0.97])
def test_cs1_47_check_8_fails_evidence_that_is_not_evidence(answer: Any) -> None:
    assert_fails(check(h.load("Fake", poll=windowed(honest()), evidence=answer)), "8")


def test_cs1_47_check_9_fails_a_marker_in_a_change() -> None:  # K3
    leaky = [*honest(), h.change(id=KEY_MARKER, after="v9", when=h.at(1))]
    assert_fails(check(h.load("Fake", poll=windowed(leaky)), markers=[KEY_MARKER]), "9")


def test_cs1_47_check_9_fails_a_marker_in_a_pin() -> None:  # K3
    def pin(*, change: Any, side: str) -> Any:
        return pu.Pin(side=side, kind="image", ref=f"registry/pricing:{KEY_MARKER}")

    assert_fails(check(h.load("Fake", poll=windowed(honest()), pin=pin), markers=[KEY_MARKER]), "9")


def test_cs1_47_check_9_allows_a_marker_inside_detail_which_never_leaves() -> None:  # K3
    marked = "MARKED PROMPT 7c1e you are a refunds agent"
    evidence = pu.Evidence(word="Failing", detail={"trace": [{"content": marked}]})
    judged_changes = [h.change(id="e1", when=h.at(1), evidence=evidence, pinnable=("after",))]
    report = check(
        h.load("Fake", poll=windowed(judged_changes), evidence=evidence), markers=[marked]
    )
    assert "9" in report.passed
    assert report.failed == ()


# --- CS1.50: the tenth check, an id names one event ---------------------------------------------
#
# Check 10: among the changes a poll over `window` returns, no two with the same key and the
# same sighting id took effect at different times. A source that uses the version as its id
# fails it the first time a version is deployed twice. Skipped when the source does not poll or
# no window is given.

LIVE, OLD = "bbb2", "aaa1"


def redeployed(ids: tuple[str, str, str]) -> list[Any]:
    """Deploy LIVE, roll back to OLD, deploy LIVE again, inside WINDOW."""
    return [
        h.change(id=ids[0], before=OLD, after=LIVE, when=h.at(-10)),
        h.change(id=ids[1], before=LIVE, after=OLD, when=h.at(0)),
        h.change(id=ids[2], before=OLD, after=LIVE, when=h.at(10)),
    ]


def test_cs1_50_a_source_whose_ids_name_events_passes_check_10() -> None:
    report = check(h.load("Fake", poll=windowed(redeployed(("dep-1", "dep-2", "dep-3")))))
    assert report.failed == ()
    assert "10" in report.passed


def test_cs1_50_a_source_whose_id_is_the_version_fails_check_10() -> None:
    report = check(h.load("Fake", poll=windowed(redeployed((LIVE, OLD, LIVE)))))
    assert_fails(report, "10")


def test_cs1_50_the_failure_says_in_plain_words_which_id_was_used_twice() -> None:
    report = check(h.load("Fake", poll=windowed(redeployed((LIVE, OLD, LIVE)))))
    failure = next(f for f in report.failed if f.check == "10")
    assert h.one_line(failure.reason)
    assert LIVE in failure.reason
    assert "CS1." not in failure.reason  # an invariant's number means nothing to an adapter author
    assert len(failure.reason.split()) >= 6


def test_cs1_50_one_id_reused_for_two_events_fails_whatever_the_id_looks_like() -> None:
    report = check(h.load("Fake", poll=windowed(redeployed(("dep-1", "dep-2", "dep-1")))))
    assert_fails(report, "10")
    assert "dep-1" in next(f for f in report.failed if f.check == "10").reason


def test_cs1_50_one_event_that_moved_two_services_may_carry_one_id() -> None:
    # Two changes under one id are two events only when they are the same change at two times.
    one_release = [
        h.change(id="rel-7", service="pricing", when=h.at(1)),
        h.change(id="rel-7", service="search", when=h.at(1)),
        h.change(id="rel-7", service="pricing", environment="staging", when=h.at(-5)),
    ]
    report = check(h.load("Fake", poll=windowed(one_release)))
    assert report.failed == ()
    assert "10" in report.passed


def test_cs1_50_check_10_is_skipped_with_a_reason_when_nothing_is_polled() -> None:
    push_only = load_scripted(info=info(modes=frozenset({"push"})), polls=())
    report = check(push_only, sample_push=(HEADERS, BODY), window=None)
    assert "10" in numbers(report.skipped)
    assert "10" not in report.passed
