"""Test-only change sources, written outside `poisson_upstream` and found by import path.

`Fake` does whatever the test that loads it says, and writes down every call it receives, so a
test can show the core called it, or did not. The small classes below it are each wrong in one
way that `load_source` must catch.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import poisson_upstream as pu

DEFAULT_KINDS = ("code_deploy", "model", "prompt", "tool_schema", "index", "memory", "flag", "config")


def _answer(script: Any, **kwargs: Any) -> Any:
    """Raise a scripted exception, call a scripted function, or return a scripted value."""
    if isinstance(script, BaseException):
        raise script
    if isinstance(script, type) and issubclass(script, BaseException):
        raise script()
    if callable(script):
        return script(**kwargs)
    return script


def windowed(changes: Iterable[Any]) -> Callable[..., list[Any]]:
    """An honest poll over a fixed set of changes: those that took effect in `[since, until)`."""
    held = list(changes)

    def poll(*, since: Any, until: Any) -> list[Any]:
        return [c for c in held if since <= c.effective_at < until]

    return poll


class Fake:
    """A source whose every answer the test scripts.

    Each of `poll`, `receive`, `pin` and `evidence` is a value to return, a function to call with
    the method's keywords, or an exception to raise. `info`, when given, is a function whose
    result `describe()` returns as is. `calls` is a list the test keeps a reference to.
    """

    def __init__(
        self,
        *,
        name: str = "acme",
        kinds: Iterable[str] = DEFAULT_KINDS,
        modes: Iterable[str] = ("poll", "push"),
        precision: str = "exact",
        pins: bool = True,
        judges: bool = True,
        poll: Any = None,
        receive: Any = None,
        pin: Any = None,
        evidence: Any = None,
        info: Callable[[], Any] | None = None,
        calls: list[tuple[str, dict[str, Any]]] | None = None,
        token: str | None = None,
    ) -> None:
        self._token = token  # a secret a real adapter would hold; the core must never show it
        self._fields = {
            "name": name,
            "kinds": frozenset(kinds),
            "modes": frozenset(modes),
            "precision": precision,
            "pins": pins,
            "judges": judges,
        }
        self._poll = [] if poll is None else poll
        self._receive = [] if receive is None else receive
        self._pin = pin
        self._evidence = evidence
        self._info = info
        self.calls: list[tuple[str, dict[str, Any]]] = [] if calls is None else calls

    def describe(self) -> Any:
        self.calls.append(("describe", {}))
        if self._info is not None:
            return self._info()
        return pu.SourceInfo(**self._fields)

    def poll(self, *, since: Any, until: Any) -> Any:
        self.calls.append(("poll", {"since": since, "until": until}))
        return _answer(self._poll, since=since, until=until)

    def receive(self, *, headers: Any, body: Any) -> Any:
        self.calls.append(("receive", {"headers": headers, "body": body}))
        return _answer(self._receive, headers=headers, body=body)

    def pin(self, *, change: Any, side: Any) -> Any:
        self.calls.append(("pin", {"change": change, "side": side}))
        return _answer(self._pin, change=change, side=side)

    def evidence(self, *, change: Any) -> Any:
        self.calls.append(("evidence", {"change": change}))
        return _answer(self._evidence, change=change)


def _info(*, modes: Iterable[str] = ("poll",), pins: bool = False, judges: bool = False) -> Any:
    return pu.SourceInfo(
        name="lean",
        kinds=frozenset({"code_deploy"}),
        modes=frozenset(modes),
        precision="minute",
        pins=pins,
        judges=judges,
    )


class PollOnly:
    """Polls and nothing else: no `receive`, no `pin`, no `evidence` to be found on it."""

    def __init__(self, *, changes: Iterable[Any] = ()) -> None:
        self._poll = windowed(changes)

    def describe(self) -> Any:
        return _info()

    def poll(self, *, since: Any, until: Any) -> list[Any]:
        return self._poll(since=since, until=until)


class PushOnly:
    """Receives and nothing else: no `poll` to be found on it."""

    def __init__(self, *, changes: Iterable[Any] = ()) -> None:
        self._changes = list(changes)

    def describe(self) -> Any:
        return _info(modes=("push",))

    def receive(self, *, headers: Any, body: Any) -> list[Any]:
        return list(self._changes)


class Shelf:
    """Holds a source under a dotted name: `tests.outside.sources:Shelf.Inner`."""

    class Inner(PollOnly):
        pass


#: An object that is already a source, used as it is: `tests.outside.sources:READY`.
READY = PollOnly()

#: Not a source at all.
NOT_A_SOURCE = 7


class NoDescribe:
    def poll(self, *, since: Any, until: Any) -> list[Any]:
        return []


class KeepsSettings:
    """Writes down exactly what it was built with (CS1.20)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs

    def describe(self) -> Any:
        return _info()

    def poll(self, *, since: Any, until: Any) -> list[Any]:
        return []


class SaysPollHasNone:
    def describe(self) -> Any:
        return _info(modes=("poll",))


class SaysPushHasNone:
    def describe(self) -> Any:
        return _info(modes=("push",))


class SaysPinsHasNone(PollOnly):
    def describe(self) -> Any:
        return _info(pins=True)


class SaysJudgesHasNone(PollOnly):
    def describe(self) -> Any:
        return _info(judges=True)


class PollIsNotCallable:
    poll = 5

    def describe(self) -> Any:
        return _info(modes=("poll",))


class DescribeRaises(PollOnly):
    def describe(self) -> Any:
        raise RuntimeError("describe blew up")


class Shedding:
    """Loads cleanly, with its methods held on the instance so a test can take one away after
    loading (the kit's check 2)."""

    def __init__(self, *, changes: Iterable[Any] = ()) -> None:
        held = windowed(changes)
        self.poll = lambda *, since, until: held(since=since, until=until)

    def describe(self) -> Any:
        return _info()


class ConstructorRaises(PollOnly):
    """Found by its path, and cannot be built (ruled 2026-11-12: an instrument error at load)."""

    def __init__(self) -> None:
        raise RuntimeError("could not read the adapter's config")


class NeedsASetting(PollOnly):
    """Cannot be built without a setting the caller did not give."""

    def __init__(self, *, project: str) -> None:
        super().__init__()
        self.project = project
