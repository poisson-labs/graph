"""What Graph says about its trace source: it does not read Trace's store yet.

Trace has kept each span's service, version and environment since 0.7.0, so no text of Graph's may
say that it does not. What is missing is Graph's: `TraceSource` reads no store, and every poll of it
is an instrument error.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import poisson_graph as pu
from tests import own2_helpers as o2
from tests import own_helpers as oh

ROOT = Path(__file__).resolve().parent.parent
LINE = "the trace source does not read Poisson Trace's store yet, so it cannot be polled; poisson_graph.otel.detect gives the changes in a list of observations"
#: What Graph said while Trace kept none of it. The first letter is left off, for either case.
UNTRUE = ("oes not yet keep", "ntil Trace keeps", "ntil Trace settles")


def one_line(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("held", [0, 3], ids=["no observation", "three observations"])
def test_the_error_of_a_poll_says_that_the_source_does_not_read_the_store_and_what_can_be_called(
    held: int,
) -> None:
    seen = [o2.svc_obs(n, "pricing", f"v{n}") for n in range(held)]
    got = pu.run_poll(o2.trace_source(seen), since=oh.SINCE, until=oh.UNTIL)
    assert got.error is not None and got.covered is None and got.changes == ()
    assert str(got.error.__cause__) == LINE


def test_no_source_file_and_no_line_of_the_readme_says_that_trace_does_not_keep_these_facts() -> (
    None
):
    files = [ROOT / "README.md", *sorted((ROOT / "src").rglob("*.py"))]
    assert len(files) > 20
    said = [
        (path.relative_to(ROOT).as_posix(), words)
        for path in files
        for words in UNTRUE
        if words in one_line(path.read_text(encoding="utf-8"))
    ]
    assert said == []


def test_the_readme_s_paragraph_says_what_the_source_does_not_do_and_what_can_be_called() -> None:
    paragraphs = (ROOT / "README.md").read_text(encoding="utf-8").split("\n\n")
    (about,) = [one_line(p) for p in paragraphs if p.startswith("The trace source takes ")]
    for words in (
        "does not read Poisson Trace's store yet",
        "every poll of it is an instrument error",
        "Trace keeps each span's service, version and environment from 0.7.0",
        "`poisson_graph.otel.detect`, which can be called today",
    ):
        assert words in about, words
