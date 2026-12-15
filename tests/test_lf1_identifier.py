"""`poisson_graph.is_identifier`: the change record's identifier rule, public (LF1.24).

It is the core's own function, not a copy: the rule has one home. It answers as the rule does on
every text demo-stack's pinning tests hold at 0e74396 (`tests/fixtures/lf1/demo_stack_texts.json`,
copied as data; demo-stack is not imported) and on generated values, and never raises.
"""

from __future__ import annotations

import importlib
import json
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import lf1_helpers as h

DEMO_STACK = json.loads((h.FIXTURES / "lf1" / "demo_stack_texts.json").read_text())["values"]


def rule(value: object) -> bool:
    """1 to 200 characters, each printable ASCII from `!` to `~`."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 200
        and all("\x21" <= ch <= "\x7e" for ch in value)
    )


def private() -> Any:
    return importlib.import_module("poisson_graph._record").is_identifier


def test_lf1_24_the_public_name_is_the_core_s_own_function() -> None:
    assert h.TOP().is_identifier is private()


def test_lf1_24_on_every_text_demo_stack_s_pinning_tests_hold_it_answers_as_the_rule() -> None:
    assert len(DEMO_STACK) > 900
    public = h.TOP().is_identifier
    held = 0
    for value in DEMO_STACK:
        assert public(value) is rule(value) is private()(value), value
        held += public(value)
    assert held > 700


@pytest.mark.parametrize(
    "value,answer",
    [
        ("a", True),
        ("x" * 200, True),
        ("x" * 201, False),
        ("", False),
        ("two words", False),
        ("tab\there", False),
        ("line\nbreak", False),
        ("café", False),
        ("!", True),
        ("~", True),
        ("\x7f", False),
        ("\x20", False),
        ("sha256:" + "0" * 64, True),
        ("pricing-service", True),
        (None, False),
        (7, False),
        (7.0, False),
        (True, False),
        (b"abc", False),
        (["abc"], False),
        (("abc",), False),
        ({"a": 1}, False),
    ],
)
def test_lf1_24_fixed_values(value: Any, answer: bool) -> None:
    assert h.TOP().is_identifier(value) is answer


@settings(max_examples=300)
@given(
    st.one_of(
        st.text(min_size=0, max_size=201),
        st.text(
            alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E),
            min_size=195,
            max_size=201,
        ),
        st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=0x7F), max_size=20),
        st.none(),
        st.integers(),
        st.floats(),
        st.binary(max_size=10),
        st.lists(st.text(max_size=3), max_size=3),
    )
)
def test_lf1_24_on_generated_values_it_answers_as_the_private_rule_and_never_raises(
    value: Any,
) -> None:
    got = h.TOP().is_identifier(value)
    assert got is private()(value) is rule(value)
