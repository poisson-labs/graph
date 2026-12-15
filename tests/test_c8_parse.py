"""Reading "Repairs #N" lines out of a pull request body, and the fix words in a title
(C8.5 to C8.9).

A counted line is exactly `Repairs #N` or `Repairs owner/name#N` once its surrounding whitespace,
one list marker (`-` or `*` and one or more spaces or tabs) and the whitespace after it are taken
off, with one optional full stop at the end. A near miss is any other read line that holds the
word "repairs", in any case, followed later on the line by `#` and a digit. Lines inside a fenced
block or a quote are not read at all.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import c8_helpers as h

REPO = "acme/shop"


def parse(body: Any, repo: str = REPO) -> tuple[list[tuple[str | None, int]], int]:
    parsed = h.D().parse_repairs(body, repo=repo)
    assert type(parsed) is h.D().Parsed
    assert (
        type(parsed.refs) is tuple and type(parsed.near_misses) is int and parsed.near_misses >= 0
    )
    return [(r.repo, r.number) for r in parsed.refs], parsed.near_misses


# --- C8.5 ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, ref",
    [
        ("Repairs #4", (None, 4)),
        ("Repairs other/repo#12", ("other/repo", 12)),
        ("Repairs #4.", (None, 4)),
        ("Repairs other/repo#12.", ("other/repo", 12)),
        ("- Repairs #4", (None, 4)),
        ("* Repairs #4", (None, 4)),
        ("-\tRepairs #4", (None, 4)),
        ("*  \t Repairs #4.", (None, 4)),
        ("- Repairs Other-Org/repo.js_2#30", ("Other-Org/repo.js_2", 30)),
        ("   Repairs #4   ", (None, 4)),
        ("\t- Repairs #4 \t", (None, 4)),
        ("Repairs #4\r", (None, 4)),
        ("Repairs #1000", (None, 1000)),
    ],
)
def test_c8_05_a_counted_line_gives_one_ref(line: str, ref: tuple[str | None, int]) -> None:
    assert parse(line) == ([ref], 0)


@pytest.mark.parametrize("spelling", ["acme/shop", "ACME/SHOP", "Acme/Shop", "aCmE/sHoP"])
def test_c8_05_a_ref_naming_the_repo_being_read_comes_back_with_no_repo(spelling: str) -> None:
    assert parse(f"Repairs {spelling}#4") == ([(None, 4)], 0)
    assert parse(f"Repairs {spelling}#4", repo="Acme/Shop") == ([(None, 4)], 0)


def test_c8_05_refs_come_back_in_the_body_s_order_with_a_repeat_returned_once_in_its_first_spelling() -> (
    None
):
    body = "\n".join(
        [
            "Repairs #7",
            "Repairs Other/Repo#4",
            "- Repairs #3.",
            "Repairs #7",
            "Repairs other/repo#4",
            "Repairs acme/shop#3",
            "Repairs OTHER/REPO#5",
            "Repairs ACME/SHOP#7",
        ]
    )
    assert parse(body) == ([(None, 7), ("Other/Repo", 4), (None, 3), ("OTHER/REPO", 5)], 0)


def test_c8_05_lines_end_at_a_newline_and_one_carriage_return_is_dropped() -> None:
    assert parse("Repairs #4\r\nRepairs #5\r\n\r\nRepairs #6") == (
        [(None, 4), (None, 5), (None, 6)],
        0,
    )
    assert parse("```\r\nRepairs #4\r\n```\r\nRepairs #5\r\n") == ([(None, 5)], 0)


@pytest.mark.parametrize(
    "separator", ["\u2028", "\u2029", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85"]
)
def test_c8_05_the_body_is_split_on_newlines_only(separator: str) -> None:
    assert parse(f"see{separator}Repairs #4") == ([], 1)


@pytest.mark.parametrize("repo", [None, "acme", "acme/", "a/b/c", "", "acme shop/x", 5])
def test_c8_05_a_repo_that_is_not_a_slug_is_refused(repo: Any) -> None:
    with pytest.raises(ValueError) as refused:
        h.D().parse_repairs("Repairs #4", repo=repo)
    assert h.is_plain_value_error(refused.value)


@pytest.mark.parametrize("body", [None, "", "\n\n", "No line here names anything."])
def test_c8_05_none_and_a_body_with_no_line_give_nothing(body: Any) -> None:
    assert h.D().parse_repairs(body, repo=REPO) == h.D().Parsed(refs=(), near_misses=0)


# --- C8.6 ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "repairs #4",
        "REPAIRS #4",
        "Repairs: #4",
        "This repairs #4 too",
        "Repairs #4 and Repairs #5",
        "Repairs #4, #5",
        "Repairs #04",
        "Repairs #0",
        "Repairs #12abc",
        "Repairs a/b/c#4",
        "Repairs  #4",
        "Repairs\t#4",
        "Repairs #4..",
        "Repairs other/repo #4",
        "- - Repairs #4",
        "+ Repairs #4",
        "1. Repairs #4",
        "-Repairs #4",
        "Repairs-#4",
        "see repairs (#4)",
    ],
)
def test_c8_06_a_near_miss_counts_one_and_is_not_a_ref(line: str) -> None:
    assert parse(line) == ([], 1)


@pytest.mark.parametrize(
    "line",
    [
        "unrepairs #4",
        "repairs_ #4",
        "Repairs4 #4",
        "Repairs the build",
        "Repairs #",
        "Repairs #x",
        "#4 repairs",
        "Repaired #4",
        "repair #4",
    ],
)
def test_c8_06_a_line_without_the_word_or_without_a_hash_and_digit_after_it_is_neither(
    line: str,
) -> None:
    assert parse(line) == ([], 0)


def test_c8_06_near_misses_count_lines_not_words() -> None:
    body = "repairs #4 and repairs #5\nRepairs: #6\nRepairs #7\nnothing here"
    assert parse(body) == ([(None, 7)], 2)


# --- C8.7 ------------------------------------------------------------------------------------------

FENCED = [
    ("```\nRepairs #4\nrepairs #5\n```", [], 0),
    ("~~~\nRepairs #4\nrepairs #5\n~~~", [], 0),
    ("```python\nRepairs #4\n```\nRepairs #5", [(None, 5)], 0),
    ("```Repairs #4\nx\n```\nRepairs #5", [(None, 5)], 0),
    ("````\nRepairs #4\n```\nRepairs #5\n````\nRepairs #6", [(None, 6)], 0),
    ("```\nRepairs #4\n`````\nRepairs #5", [(None, 5)], 0),
    ("```\nRepairs #4\n~~~\nRepairs #5\n```\nRepairs #6", [(None, 6)], 0),
    ("~~~~\nRepairs #4\n~~~\nrepairs #5\n~~~~\nRepairs #6", [(None, 6)], 0),
    ("```\nRepairs #4\n``` x\nRepairs #5\n```\nRepairs #6", [(None, 6)], 0),
    ("  ```\nRepairs #4\n   ```  \nRepairs #5", [(None, 5)], 0),
    ("- ```\nRepairs #4\n```\nRepairs #5", [(None, 4)], 0),
    ("```\nRepairs #4", [], 0),
    ("Repairs #3\n~~~\nrepairs #4\nRepairs #5", [(None, 3)], 0),
    ("``\nRepairs #4\n``", [(None, 4)], 0),
]


@pytest.mark.parametrize("body, refs, near", FENCED)
def test_c8_07_a_line_in_a_fenced_block_is_not_read(
    body: str, refs: list[tuple[str | None, int]], near: int
) -> None:
    assert parse(body) == (refs, near)


@pytest.mark.parametrize(
    "line",
    [
        "> Repairs #4",
        ">Repairs #4",
        "   > Repairs #4",
        "> repairs #4",
        "- > Repairs #4",
        "* > repairs #4",
        "-\t>Repairs #4",
        ">> Repairs #4",
    ],
)
def test_c8_07_a_quoted_line_is_not_read(line: str) -> None:
    assert parse(line) == ([], 0)


@pytest.mark.parametrize("line", ["    Repairs #4", "\tRepairs #4", "        - Repairs #4."])
def test_c8_07_indentation_alone_hides_nothing(line: str) -> None:
    assert parse(line) == ([(None, 4)], 0)


#: Lines that are read, and that neither open nor close a fence nor quote.
READ_LINES = st.sampled_from(
    [
        "Repairs #4",
        "Repairs #5.",
        "- Repairs other/repo#6",
        "* Repairs acme/shop#7",
        "repairs #8",
        "Repairs: #9",
        "Fixes #10",
        "plain text",
        "",
        "  indented",
        "Repairs #04",
        "unrepairs #11",
        "a > b",
        "- item",
        "#12 repairs",
    ]
)
FRAGMENTS = st.sampled_from(
    [
        "Repairs",
        "repairs",
        "REPAIRS",
        " ",
        "\t",
        "#",
        "4",
        "0",
        "/",
        "a",
        "-",
        "* ",
        ".",
        ":",
        "`",
        "```",
        "~~~",
        ">",
        "\n",
        "\r",
        "\r\n",
        "é",
        "\x00",
        "_",
    ]
)


@given(st.text())
def test_c8_07_no_text_raises(body: str) -> None:
    parse(body)


@given(st.lists(FRAGMENTS, max_size=40).map("".join))
def test_c8_07_no_text_built_from_the_rule_s_own_characters_raises(body: str) -> None:
    parse(body)


@given(
    st.lists(READ_LINES, max_size=6),
    st.lists(READ_LINES, max_size=6),
    st.lists(READ_LINES, max_size=6),
    st.sampled_from(["```", "~~~", "````", "~~~~~"]),
)
def test_c8_07_a_closed_fence_takes_away_exactly_its_own_lines(
    before: list[str], inside: list[str], after: list[str], fence: str
) -> None:
    closing = fence[0] * (len(fence) + 1)
    with_fence = "\n".join([*before, fence + "info", *inside, closing, *after])
    assert parse(with_fence) == parse("\n".join([*before, *after]))
    unclosed = "\n".join([*before, fence, *inside, *after])
    assert parse(unclosed) == parse("\n".join(before))


@given(
    st.lists(READ_LINES, max_size=6),
    st.lists(READ_LINES, min_size=1, max_size=6),
    st.lists(READ_LINES, max_size=6),
    st.sampled_from(["> ", ">", "  > ", "- > ", "* >"]),
)
def test_c8_07_quoted_lines_add_nothing(
    before: list[str], quoted: list[str], after: list[str], mark: str
) -> None:
    body = "\n".join([*before, *(mark + line for line in quoted), *after])
    assert parse(body) == parse("\n".join([*before, *after]))


@given(
    st.lists(st.text(alphabet=st.characters(blacklist_characters="\n\r")), max_size=8),
    st.sampled_from(["    ", "\t", "  \t  "]),
)
def test_c8_07_indenting_every_line_changes_nothing(lines: list[str], indent: str) -> None:
    assert parse("\n".join(indent + line for line in lines)) == parse("\n".join(lines))


# --- C8.8 ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Fixes #4",
        "Closes #4",
        "Resolves #4",
        "fixes #4",
        "- Closes other/repo#4",
        "Resolves #4.",
        "Fixed #4",
        "Closed #4",
        "Resolved #4",
    ],
)
def test_c8_08_closing_keywords_are_never_refs_and_never_near_misses(line: str) -> None:
    assert parse(line) == ([], 0)


# --- C8.9 ------------------------------------------------------------------------------------------

FIX_WORDS = (
    "bug",
    "correct",
    "corrects",
    "crash",
    "fix",
    "fixed",
    "fixes",
    "hotfix",
    "regression",
    "repair",
    "repairs",
    "restate",
)


@pytest.mark.parametrize(
    "title",
    [
        "bug-fix",
        "fix_1",
        "Hotfix:",
        "Fix the crash on start",
        "FIXES",
        "Correct the totals",
        "a regression in the reader",
        "Repairs",
        "restate the rule",
        "fixé",
        "1fix2",
        "[bug] one more",
        "fix",
    ],
)
def test_c8_09_a_title_with_a_fix_word_is_a_fix(title: str) -> None:
    assert h.D().fix_signal(title) is True


@pytest.mark.parametrize(
    "title",
    [
        "prefix",
        "fixture",
        "bugfix",
        "fixing",
        "Add the docs",
        "",
        "suffix fixation",
        "naïvefix",
        "Prefixes and fixtures",
        "crashes",
        "bugs",
        "f i x",
    ],
)
def test_c8_09_a_title_without_one_is_not(title: str) -> None:
    assert h.D().fix_signal(title) is False


def test_c8_09_none_is_not_a_fix() -> None:
    assert h.D().fix_signal(None) is False


@pytest.mark.parametrize("word", FIX_WORDS)
def test_c8_09_each_fix_word_counts_in_any_case(word: str) -> None:
    d = h.D()
    assert d.FIX_WORDS == FIX_WORDS
    for spelling in (word, word.upper(), word.capitalize()):
        assert d.fix_signal(f"x-{spelling}.y") is True


TITLE_CHARACTERS = st.sampled_from(
    list("fixbugrepaitsohnclFIXBUG") + [" ", "-", "_", ":", "1", "é", "ï", "\n", "/"]
)


@given(st.one_of(st.text(), st.lists(TITLE_CHARACTERS, max_size=30).map("".join)))
def test_c8_09_a_title_is_a_fix_exactly_when_a_run_of_ascii_letters_is_a_fix_word(
    title: str,
) -> None:
    expected = any(word.lower() in FIX_WORDS for word in re.findall(r"[A-Za-z]+", title))
    assert h.D().fix_signal(title) is expected
