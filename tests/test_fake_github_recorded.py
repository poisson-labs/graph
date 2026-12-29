"""`Fake.recorded` of `tests/own2c_github.py`: counting the requests of a client that gave up.

A client that stops waiting for its answer goes on at once, while the fake's own thread may not have
recorded the request yet. Here the fake records nothing until the test lets it, so a count taken at
once is always short.
"""

from __future__ import annotations

import http.client
import http.server
import threading
import time

import pytest

from tests import own2c_github as o3


class HeldBack(o3.Fake):
    """The fake, recording no request before `let_in` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.let_in = threading.Event()

    def _answer(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        self.let_in.wait(60)
        super()._answer(handler)


def _give_up(fake: HeldBack, path: str) -> None:
    """Send one request whole, and stop waiting for its answer before the fake has recorded it."""
    connection = http.client.HTTPConnection("127.0.0.1", fake.port, timeout=0.5)
    try:
        connection.request("GET", path)
        with pytest.raises(TimeoutError):
            connection.getresponse()
    finally:
        connection.close()


def test_the_requests_of_a_client_that_gave_up_are_counted_once_the_fake_has_recorded_them() -> (
    None
):
    with HeldBack() as fake:
        _give_up(fake, "/first")
        _give_up(fake, "/second")
        assert fake.sent == [], "the client went on before its requests were recorded"
        soon = threading.Timer(0.5, fake.let_in.set)
        soon.start()
        assert {sent.target for sent in fake.recorded(2)} == {"/first", "/second"}
        soon.join()


def test_a_request_that_was_never_sent_is_still_missing_when_the_limit_has_passed() -> None:
    with HeldBack() as fake:
        _give_up(fake, "/only")
        fake.let_in.set()
        assert [sent.target for sent in fake.recorded(1)] == ["/only"]
        started = time.monotonic()
        assert [sent.target for sent in fake.recorded(2, limit=0.5)] == ["/only"]
        assert 0.5 <= time.monotonic() - started < 9
