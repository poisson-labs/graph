"""The kit for adapter authors: a scripted source, and the check an adapter's own suite runs.

`ScriptedSource` is a fake upstream that answers by what it is asked, for the suites of the
modules that sit above the change record. `check_source` runs ten checks against a loaded
source pointed at a fake of its upstream; it runs nothing against a real service.

This module is not imported by `import poisson_upstream`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import (
    Change,
    Evidence,
    InstrumentError,
    Intake,
    LoadedSource,
    Pin,
    Rejected,
    SourceInfo,
    join,
    public,
    run_evidence,
    run_pin,
    run_poll,
    run_receive,
    to_json,
)
from ._record import is_utc

__all__ = ["Failure", "Report", "ScriptedSource", "check_source"]


class ScriptedSource:
    """A source that returns what it was scripted to.

    - `polls` is the changes it holds; `poll` returns those that took effect in the interval
      asked for, in the order scripted.
    - `pushes` is `(body, changes)` pairs; `receive` returns the changes scripted for exactly
      those bytes and raises `Rejected` for any other.
    - `pins` is `(change key, Pin)` pairs and `evidences` is `(change key, Evidence)` pairs;
      `pin` and `evidence` return `None` where nothing was scripted.
    - `raises` is an exception that `poll`, `receive`, `pin` and `evidence` each raise.
    """

    def __init__(
        self,
        *,
        info: SourceInfo,
        polls: Iterable[Change] = (),
        pushes: Iterable[tuple[bytes, Iterable[Change]]] = (),
        pins: Iterable[tuple[str, Pin]] = (),
        evidences: Iterable[tuple[str, Evidence]] = (),
        raises: BaseException | None = None,
    ) -> None:
        self._info = info
        self._polls = tuple(polls)
        self._pushes = tuple((bytes(body), tuple(changes)) for body, changes in pushes)
        self._pins = tuple(pins)
        self._evidences = tuple(evidences)
        self._raises = raises

    def describe(self) -> SourceInfo:
        return self._info

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        if self._raises is not None:
            raise self._raises
        return [change for change in self._polls if since <= change.effective_at < until]

    def receive(self, *, headers: Mapping[str, str], body: bytes) -> list[Change]:
        if self._raises is not None:
            raise self._raises
        for scripted_body, changes in self._pushes:
            if scripted_body == body:
                return list(changes)
        raise Rejected("no push was scripted for these bytes")

    def pin(self, *, change: Change, side: str) -> Pin | None:
        if self._raises is not None:
            raise self._raises
        for key, pin in self._pins:
            if key == change.key and pin.side == side:
                return pin
        return None

    def evidence(self, *, change: Change) -> Evidence | None:
        if self._raises is not None:
            raise self._raises
        for key, evidence in self._evidences:
            if key == change.key:
                return evidence
        return None


@dataclass(frozen=True, kw_only=True)
class Failure:
    check: str  # the check's number, as text
    reason: str  # one line


@dataclass(frozen=True, kw_only=True)
class Report:
    passed: tuple[str, ...]  # the checks that passed, by number
    failed: tuple[Failure, ...]
    skipped: tuple[str, ...]  # each begins with its check's number and says why


class _Skip(Exception):
    """Raised inside a check that does not apply; its one line is the reason."""


class _Fail(Exception):
    """Raised inside a check that failed; its one line is the reason."""


def _clean(intake: Intake, what: str) -> tuple[Change, ...]:
    """The changes of an intake that has no error and no refusal, or a failure saying which."""
    if intake.error is not None:
        raise _Fail(f"{what} failed: {intake.error}")
    if intake.refused:
        raise _Fail(f"{what} returned what was not taken: {intake.refused[0].reason}")
    return intake.changes


def check_source(
    loaded: LoadedSource,
    *,
    sample_push: tuple[Mapping[str, str], bytes] | None = None,
    window: tuple[datetime, datetime] | None = None,
    markers: Iterable[str] = (),
) -> Report:
    """Run the ten checks against a loaded source and report each as passed, failed or skipped.

    `window` is `(since, until)`, an interval the source's fake upstream has changes in.
    `sample_push` is `(headers, body)`, a request the source should accept. `markers` is the
    marked strings (a prompt, a payload, a path, a key) the adapter's suite planted in its fake
    upstream and its environment; none may appear in what the source emits.
    """
    if not isinstance(loaded, LoadedSource):
        raise TypeError("check_source is given the LoadedSource that load_source returned")
    if window is not None:
        since, until = window
        if not (is_utc(since) and is_utc(until) and since < until):
            raise ValueError("window must be (since, until), timezone-aware UTC, since first")
    if sample_push is not None:
        _, body = sample_push
        if not isinstance(body, bytes):
            raise TypeError("sample_push must be (headers, body) with the body as bytes")
    marked = [markers] if isinstance(markers, str) else list(markers)
    if not all(isinstance(marker, str) and marker for marker in marked):
        raise ValueError("every marker must be non-empty text")

    info = loaded.info
    implementation: Any = loaded.source  # held as any object; what it has is check 2's to find
    polls = "poll" in info.modes
    returned: list[Change] = []  # every change the checks saw, for checks 7 to 9
    emitted: list[str] = []  # every piece of text that may leave, for check 9

    def poll_window() -> tuple[datetime, datetime]:
        if not polls:
            raise _Skip("the source does not poll")
        if window is None:
            raise _Skip("no window was given")
        return window

    def check_1() -> None:
        try:
            again = implementation.describe()
        except Exception as raised:
            raise _Fail("describe() raised when asked a second time") from raised
        if again != info:
            raise _Fail("describe() gave a different answer the second time it was asked")

    def check_2() -> None:
        needed = [("poll", polls), ("receive", "push" in info.modes)]
        needed += [("pin", info.pins), ("evidence", info.judges)]
        for method, declared in needed:
            if declared and not callable(getattr(loaded.source, method, None)):
                raise _Fail(f"the source declares what needs {method}() and has no such method")

    def check_3() -> None:
        since, until = poll_window()
        polled = run_poll(loaded, since=since, until=until)
        returned.extend(polled.changes)
        _clean(polled, "a poll over the window")

    def check_4() -> None:
        since, until = poll_window()
        first = run_poll(loaded, since=since, until=until)
        second = run_poll(loaded, since=since, until=until)
        if first != second:
            raise _Fail("two polls over the same window gave different answers")

    def check_5() -> None:
        since, until = poll_window()
        seam = since + (until - since) / 2
        if not since < seam < until:
            raise _Skip("the window is too short to split in two")
        whole = _clean(run_poll(loaded, since=since, until=until), "a poll over the window")
        left = _clean(run_poll(loaded, since=since, until=seam), "a poll over the first half")
        right = _clean(run_poll(loaded, since=seam, until=until), "a poll over the second half")
        if join([*left, *right]) != join(whole):
            raise _Fail(
                "two polls over adjoining halves of the window did not give, joined, what one "
                "poll over the whole window gave: something was lost or doubled at the seam"
            )

    def check_6() -> None:
        if "push" not in info.modes:
            raise _Skip("the source takes no push")
        if sample_push is None:
            raise _Skip("no sample push was given")
        headers, body = sample_push
        pushed = run_receive(loaded, headers=headers, body=body)
        returned.extend(pushed.changes)
        first = _clean(pushed, "the sample push")
        repeat = run_receive(loaded, headers=headers, body=body)
        again = _clean(repeat, "the sample push, sent again")
        if join([*first, *again]) != join(first):
            raise _Fail("the same request sent twice gave changes that do not join to one")
        flipped = body[:-1] + bytes([body[-1] ^ 0x01]) if body else b"\x01"
        tampered = run_receive(loaded, headers=headers, body=flipped)
        rejected = [refusal for refusal in tampered.refused if refusal.invariant == "not_verified"]
        if not rejected or tampered.changes or tampered.error is not None:
            raise _Fail("the sample push with one byte flipped was not rejected")

    def check_7() -> None:
        if not info.pins:
            raise _Skip("the source does not pin")
        asked = 0
        for change in returned:
            for side in sorted(change.pinnable):
                asked += 1
                try:
                    pin = run_pin(loaded, change=change, side=side)
                except InstrumentError as failed:
                    raise _Fail(f"pin() for a returned change failed: {failed}") from failed
                if pin is not None:
                    emitted.extend((pin.side, pin.kind, pin.ref))
        if not asked:
            raise _Skip("no returned change offers a side to pin")

    def check_8() -> None:
        if not info.judges:
            raise _Skip("the source does not judge")
        if not returned:
            raise _Skip("no change was returned to ask about")
        for change in returned:
            try:
                evidence = run_evidence(loaded, change=change)
            except InstrumentError as failed:
                raise _Fail(f"evidence() for a returned change failed: {failed}") from failed
            if evidence is not None:
                emitted.append(evidence.word)

    def check_9() -> None:
        if not marked:
            raise _Skip("no markers were given")
        if not returned:
            raise _Skip("no change was returned to search")
        # A marker inside a source's findings is allowed on the customer's side and must be
        # gone from the public form, so the public form is what is searched.
        for change in returned:
            shown = public(change)
            emitted.append(to_json(shown))
            emitted.extend((shown.service, shown.environment, shown.after))
            if shown.before is not None:
                emitted.append(shown.before)
            for sighting in shown.sightings:
                emitted.extend((sighting.source, sighting.id))
                if sighting.evidence is not None:
                    emitted.append(sighting.evidence.word)
        emitted.append(info.name)
        if any(marker in text for marker in marked for text in emitted):
            raise _Fail("a marked string appears in what the source emits; it is not shown here")

    def check_10() -> None:
        since, until = poll_window()
        polled = run_poll(loaded, since=since, until=until)
        if polled.error is not None:
            raise _Fail(f"a poll over the window failed: {polled.error}")
        seen: dict[tuple[str, str], datetime] = {}
        for change in polled.changes:
            for sighting in change.sightings:
                name = (change.key, sighting.id)
                if seen.setdefault(name, sighting.effective_at) != sighting.effective_at:
                    raise _Fail(
                        f"the id {sighting.id} was used for two events: the same change took "
                        "effect at two different times under it, and an id must name one event, "
                        "never a version"
                    )

    checks: list[Callable[[], None]] = [
        check_1,
        check_2,
        check_3,
        check_4,
        check_5,
        check_6,
        check_7,
        check_8,
        check_9,
        check_10,
    ]
    passed: list[str] = []
    failed: list[Failure] = []
    skipped: list[str] = []
    for number, check in enumerate(checks, start=1):
        try:
            check()
        except _Skip as skip:
            skipped.append(f"{number}: {skip}")
        except _Fail as failure:
            failed.append(Failure(check=str(number), reason=" ".join(str(failure).split())))
        else:
            passed.append(str(number))
    return Report(passed=tuple(passed), failed=tuple(failed), skipped=tuple(skipped))
