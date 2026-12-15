"""The bound on the number in a "Repairs #N" line.

A pull request or issue number has at most 9 digits. A line with a longer number is a near miss
and gives no ref, however long the number is, so nothing read from a body can make `link` or
`to_json` raise. Past 4,300 digits Python refuses to turn a whole number back into text.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import c8_helpers as h

REPO = "acme/shop"

#: Every way of writing a counted line, with the repo each one's ref comes back with.
FORMS = [
    pytest.param("Repairs #{}", None, id="same-repo"),
    pytest.param("- Repairs #{}.", None, id="marker-and-full-stop"),
    pytest.param("Repairs other/repo#{}", "other/repo", id="another-repo"),
    pytest.param("Repairs ACME/Shop#{}", None, id="own-repo-by-name"),
]

SHORT_ENOUGH = [
    pytest.param("1", id="1-digit"),
    pytest.param("12345678", id="8-digits"),
    pytest.param("100000000", id="smallest-9-digits"),
    pytest.param("999999999", id="largest-9-digits"),
]

TOO_LONG = [
    pytest.param("1000000000", id="smallest-10-digits"),
    pytest.param("9999999999", id="largest-10-digits"),
    pytest.param("7" * 5000, id="5000-digits"),
]


def parse(body: str) -> tuple[list[tuple[str | None, int]], int]:
    parsed = h.D().parse_repairs(body, repo=REPO)
    return [(r.repo, r.number) for r in parsed.refs], parsed.near_misses


def landing_of(body: str) -> Any:
    """A landing whose Repairs lines are the ones read from `body`."""
    return h.landing(1, pr=1, repairs=h.D().parse_repairs(body, repo=REPO).refs)


@pytest.mark.parametrize("digits", SHORT_ENOUGH)
@pytest.mark.parametrize("form, repo", FORMS)
def test_c8_78_a_number_of_up_to_9_digits_gives_a_ref(
    form: str, repo: str | None, digits: str
) -> None:
    assert parse(form.format(digits)) == ([(repo, int(digits))], 0)


@pytest.mark.parametrize("digits", TOO_LONG)
@pytest.mark.parametrize("form, repo", FORMS)
def test_c8_78_a_longer_number_is_a_near_miss_and_no_ref(
    form: str, repo: str | None, digits: str
) -> None:
    refs, near_misses = parse(form.format(digits))
    # counted, not compared: a 5,000-digit ref cannot be printed in a failure
    assert (len(refs), near_misses) == (0, 1)


def test_c8_78_each_too_long_line_is_one_near_miss_and_the_other_lines_are_still_read() -> None:
    body = "\n".join(
        [
            "Repairs #999999999",
            "Repairs #1000000000",
            "Repairs #1000000000",
            "Repairs other/repo#" + "7" * 5000,
            "Repairs #4",
        ]
    )
    refs, near_misses = parse(body)
    assert (len(refs), near_misses) == (2, 3)
    assert refs == [(None, 999999999), (None, 4)]


def test_c8_78_a_9_digit_ref_runs_through_link_and_to_json() -> None:
    landing = landing_of("Repairs #999999999\nRepairs other/repo#999999999")
    linked = h.run_link([landing], known={999999999: "issue"})
    assert linked.links == ()
    assert h.unresolved_of(linked) == [
        (h.ident(1), "#999999999", "labeled", "issue"),
        (h.ident(1), "other/repo#999999999", "labeled", "other_repo"),
    ]

    document = h.document(known=[(999999999, "issue")], landings=[landing])
    assert h.D().from_json(h.D().to_json(document)) == document


@pytest.mark.parametrize("digits", TOO_LONG)
def test_c8_78_a_too_long_number_gives_link_nothing_to_raise_on(digits: str) -> None:
    linked = h.run_link([landing_of(f"Repairs #{digits}\nRepairs other/repo#{digits}")])
    assert linked.links == () and linked.unresolved == ()


@pytest.mark.parametrize("digits", TOO_LONG)
def test_c8_78_a_too_long_number_gives_to_json_nothing_to_raise_on(digits: str) -> None:
    document = h.document(landings=[landing_of(f"Repairs #{digits}\nRepairs other/repo#{digits}")])
    read_back = h.D().from_json(h.D().to_json(document))
    assert read_back.landings[0].repairs == ()
