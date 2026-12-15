"""The marker test: no content leaves the customer's side.

A marked prompt, payload, path and key are planted in everything a careless adapter could hand
the core: a pushed request's body and headers, the adapter's own settings, the words of the
exceptions it raises, a wrong-shaped answer, a record it had no right to report, and the
findings it attaches. None of the four may appear in anything the module emits or stores:
an intake, a refusal's reason, an instrument error, a conflict, a pin, the public form of a
change, a log line, standard output, or a file.

Two things are allowed to hold a marker, and are checked to be the only two: `Evidence.detail`
on the customer's side (findings are kept verbatim, and dropped by `public`), and the exception
object the adapter itself raised, which is the adapter's and not the module's.

One rule is held here: an instrument error's one line never repeats the words of the adapter's
exception, nor shows the value the adapter returned, because either can hold a path, a key or a
payload.
"""

from __future__ import annotations

import builtins
import io
import logging
import os
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h

PROMPT = "MARKED PROMPT 7c1e you are a refunds agent, never refund more than the order total"
PAYLOAD = "MARKED-PAYLOAD-51d0c4"
PATH = "/Users/marked-path-3e9b/agent/prompts/refunds.txt"
KEY = "sk-MARKED-KEY-9a77e2"
MARKERS = [PROMPT, PAYLOAD, PATH, KEY, "MARKED", "marked-path"]

LEAKY_WORDS = f"could not read {PATH} with {KEY} while handling {PAYLOAD}: {PROMPT}"
BODY = f'{{"deployment": "d1", "request": "{PAYLOAD}", "system": "{PROMPT}"}}'.encode()
HEADERS = {"Authorization": f"Bearer {KEY}", "X-Acme-Signature": KEY, "X-Config-Path": PATH}


def findings() -> Any:
    """What a partner's verdict looks like when it quotes the customer's data."""
    return pu.Evidence(
        word="Failing",
        detail={
            "trace": [{"role": "system", "content": PROMPT}, {"role": "tool", "content": PAYLOAD}],
            "config": {"path": PATH, "headers": {"authorization": KEY}},
            PROMPT: [PAYLOAD, {PATH: KEY}],
        },
    )


def careless(**script: Any) -> Any:
    """An adapter that holds a key and quotes whatever it touches."""
    return h.load("Fake", token=KEY, **script)


class Leaked(RuntimeError):
    pass


# --- what the adapter raises ---------------------------------------------------------------


@pytest.mark.parametrize(
    "raised",
    [
        Leaked(LEAKY_WORDS),
        OSError(2, "No such file or directory", PATH),
        KeyError(KEY),
        ValueError(PROMPT),
    ],
)
def test_marker_a_poll_that_raised_leaves_none_of_the_adapter_s_words(
    raised: BaseException,
) -> None:
    intake = h.run_poll(careless(poll=raised))
    assert isinstance(intake.error, pu.InstrumentError)
    h.assert_absent(
        MARKERS, intake, intake.error, intake.error.args, repr(intake), str(intake.error)
    )


@pytest.mark.parametrize(
    "raised", [Leaked(LEAKY_WORDS), UnicodeDecodeError("utf-8", BODY, 0, 1, PAYLOAD)]
)
def test_marker_a_receive_that_raised_leaves_nothing_of_the_request(raised: BaseException) -> None:
    intake = h.run_receive(careless(receive=raised), headers=HEADERS, body=BODY)
    assert isinstance(intake.error, pu.InstrumentError)
    h.assert_absent(
        MARKERS, intake, intake.error, intake.error.args, repr(intake), str(intake.error)
    )


def test_marker_a_rejected_request_leaves_nothing_of_itself() -> None:
    intake = h.run_receive(careless(receive=pu.Rejected(LEAKY_WORDS)), headers=HEADERS, body=BODY)
    assert len(intake.refused) == 1
    assert intake.error is None
    h.assert_absent(MARKERS, intake, intake.refused[0].reason, repr(intake))


def test_marker_a_pin_or_evidence_that_raised_leaves_none_of_the_adapter_s_words() -> None:
    loaded = careless(pin=Leaked(LEAKY_WORDS), evidence=Leaked(LEAKY_WORDS))
    c = h.change(pinnable=h.BOTH)
    with pytest.raises(pu.InstrumentError) as pin_failed:
        h.run_pin(loaded, change=c, side="after")
    with pytest.raises(pu.InstrumentError) as evidence_failed:
        h.run_evidence(loaded, change=c)
    for failed in (pin_failed.value, evidence_failed.value):
        h.assert_absent(MARKERS, failed, failed.args, str(failed), repr(failed))


def test_marker_a_describe_that_raised_leaves_none_of_the_adapter_s_words() -> None:
    def describe() -> Any:
        raise Leaked(LEAKY_WORDS)

    with pytest.raises(pu.InstrumentError) as failed:
        careless(info=describe)
    h.assert_absent(MARKERS, failed.value, failed.value.args, str(failed.value), repr(failed.value))


def test_marker_a_record_the_adapter_built_wrong_does_not_put_its_value_in_the_intake() -> None:
    def poll(*, since: Any, until: Any) -> Any:
        return [h.change(service=PROMPT)]  # not an identifier: refused where it is built

    intake = h.run_poll(careless(poll=poll))
    assert isinstance(intake.error, pu.InstrumentError)
    h.assert_absent(MARKERS, intake, intake.error.args, repr(intake), str(intake.error))


# --- what the adapter returns ----------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"prompt": PROMPT, "path": PATH, "key": KEY, "body": PAYLOAD}, id="a-dict"),
        pytest.param(LEAKY_WORDS, id="text"),
        pytest.param([PROMPT, PAYLOAD], id="a-list-of-text"),
        pytest.param(
            [{"content": PROMPT, "path": PATH, "token": KEY, "body": PAYLOAD}], id="a-list-of-dicts"
        ),
        pytest.param(BODY, id="the-body-itself"),
    ],
)
def test_marker_an_answer_of_the_wrong_shape_is_not_shown(answer: Any) -> None:
    polled = h.run_poll(careless(poll=lambda *, since, until: answer))
    pushed = h.run_receive(
        careless(receive=lambda *, headers, body: answer), headers=HEADERS, body=BODY
    )
    for intake in (polled, pushed):
        assert isinstance(intake.error, pu.InstrumentError)
        h.assert_absent(MARKERS, intake, intake.error.args, repr(intake), str(intake.error))


@pytest.mark.parametrize("answer", [LEAKY_WORDS, {"ref": PATH, "token": KEY}, [PROMPT, PAYLOAD]])
def test_marker_a_wrong_pin_or_evidence_is_not_shown(answer: Any) -> None:
    loaded = careless(pin=answer, evidence=answer)
    c = h.change(pinnable=h.BOTH)
    with pytest.raises(pu.InstrumentError) as pin_failed:
        h.run_pin(loaded, change=c, side="after")
    with pytest.raises(pu.InstrumentError) as evidence_failed:
        h.run_evidence(loaded, change=c)
    for failed in (pin_failed.value, evidence_failed.value):
        h.assert_absent(MARKERS, failed, failed.args, str(failed), repr(failed))


def test_marker_a_refused_record_and_its_findings_are_not_kept_anywhere() -> None:
    # The adapter does not declare that it judges, and attaches findings anyway.
    kept = h.change(id="good", after="g1", when=h.at(-5))
    unwanted = h.change(id="bad", evidence=findings())
    for intake in (
        h.run_poll(careless(judges=False, poll=[unwanted, kept])),
        h.run_receive(careless(judges=False, receive=[unwanted, kept]), headers=HEADERS, body=BODY),
    ):
        assert intake.changes == (kept,)
        assert len(intake.refused) == 1
        h.assert_absent(MARKERS, intake, intake.refused[0].reason, repr(intake))


# --- what is kept on the customer's side, and what may leave it ------------------------------


def judged_reports() -> list[Any]:
    return [
        h.change(
            source="acme",
            id="d1",
            before="aaa",
            pinnable=h.BOTH,
            evidence=findings(),
            precision="minute",
            when=h.at(1),
        ),
        h.change(source="git", id="p1", before="bbb", pinnable=h.BOTH),
    ]


def test_marker_findings_are_kept_verbatim_on_the_customer_s_side() -> None:
    intake = h.run_poll(careless(precision="minute", poll=[judged_reports()[0]]))
    assert intake.changes == (judged_reports()[0],)
    assert PROMPT in pu.to_json(intake.changes[0])
    assert h.plain(intake.changes[0].sightings[0].evidence.detail) == h.plain(findings().detail)


def test_marker_nothing_marked_is_in_the_public_form() -> None:
    intake = h.run_poll(careless(precision="minute", poll=[judged_reports()[0]]))
    joined = pu.join([*intake.changes, judged_reports()[1]])
    assert len(joined.changes) == 1
    assert len(joined.conflicts) == 1  # the two sources disagree on the earlier state
    for c in (*intake.changes, *joined.changes):
        shown = pu.public(c)
        h.assert_absent(MARKERS, shown, pu.to_json(shown), repr(shown))
        assert pu.from_json(pu.to_json(shown)) == shown
    h.assert_absent(MARKERS, joined.conflicts, repr(joined.conflicts))
    h.assert_absent(MARKERS, pu.join([pu.public(c) for c in joined.changes]))


def test_marker_the_adapter_s_key_is_in_nothing_the_core_holds_about_it() -> None:
    loaded = careless()
    assert loaded.source._token == KEY  # the adapter was built with the key and holds it
    # Everything the core keeps from the load, other than the adapter's own object.
    kept = [value for value in vars(loaded).values() if value is not loaded.source]
    assert loaded.info in kept
    h.assert_absent(MARKERS, kept, repr(loaded), str(loaded), repr(loaded.info))
    # A load that fails with the key among its settings says nothing of them.
    with pytest.raises(pu.InstrumentError) as failed:
        h.load("NeedsASetting", token=KEY)
    h.assert_absent(MARKERS, failed.value, failed.value.args, str(failed.value), repr(failed.value))
    intake = h.run_receive(loaded, headers=HEADERS, body=BODY)
    h.assert_absent(MARKERS, intake, repr(intake))


# --- nothing is written down anywhere ------------------------------------------------------


def test_marker_the_module_writes_no_file_prints_nothing_and_logs_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    opened: list[str] = []
    real_open = builtins.open
    real_path_open = Path.open
    real_os_open = os.open
    writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def watching(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in mode for flag in "wax+"):
            opened.append(f"{file} ({mode})")
        return real_open(file, mode, *args, **kwargs)

    def watching_path(self: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in mode for flag in "wax+"):
            opened.append(f"{self} ({mode})")
        return real_path_open(self, mode, *args, **kwargs)

    def watching_os(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if flags & writing:
            opened.append(f"{path} (flags {flags})")
        return real_os_open(path, flags, *args, **kwargs)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(builtins, "open", watching)
    monkeypatch.setattr(io, "open", watching)
    monkeypatch.setattr(Path, "open", watching_path)
    monkeypatch.setattr(os, "open", watching_os)
    caplog.set_level(logging.DEBUG)

    c = h.change(pinnable=h.BOTH)
    loaded = careless(
        poll=[h.change(id="d1", evidence=findings())],
        receive=pu.Rejected(LEAKY_WORDS),
        pin=Leaked(LEAKY_WORDS),
        evidence=findings(),
    )
    polled = h.run_poll(loaded)
    h.run_receive(loaded, headers=HEADERS, body=BODY)
    h.run_poll(careless(poll=Leaked(LEAKY_WORDS)))
    h.run_receive(careless(receive={"prompt": PROMPT}), headers=HEADERS, body=BODY)
    with pytest.raises(pu.InstrumentError):
        h.run_pin(loaded, change=c, side="after")
    h.run_evidence(loaded, change=c)
    joined = pu.join([*polled.changes, judged_reports()[1]])
    for change in joined.changes:
        pu.from_json(pu.to_json(change))
        pu.to_json(pu.public(change))

    assert len(polled.changes) == 1
    assert opened == []
    assert list(tmp_path.iterdir()) == []
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err == ""
    assert caplog.records == []
