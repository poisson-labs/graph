"""`poisson_graph.setup.hash_files`: the version a `read = "hash"` node has from its declared files
at one commit (LF1.19 to LF1.23).

The reference below is written from the rule: `absent` when any file is missing; one file, the
SHA-256 of its bytes; several, the SHA-256 of, for each pair in order of path and then bytes, the
path's UTF-8 bytes, a zero byte and that file's 32-byte digest; HMAC-SHA256 under a key
throughout, with the prefix `hmac-sha256:`.

demo-stack's pinning computes the same version today from two private names of the setup module,
`ABSENT` and `hashed`, which stay private and are used by the setup source; LF1.22 holds the new
function to them on demo-stack's own file sets, copied here as data.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib
from collections.abc import Sequence
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import lf1_helpers as h

EMPTY_SHA256 = "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def hash_files(files: Any, key: Any) -> str:
    result: str = h.SETUP().hash_files(files, key=key)
    return result


def reference(files: Sequence[tuple[str, bytes | None]], key: bytes | None) -> str:
    if any(data is None for _, data in files):
        return "absent"

    def digest(data: bytes) -> bytes:
        return (
            hashlib.sha256(data).digest()
            if key is None
            else hmac.new(key, data, hashlib.sha256).digest()
        )

    prefix = "sha256:" if key is None else "hmac-sha256:"
    present = [(path, data) for path, data in files if data is not None]
    if len(present) == 1:
        return prefix + digest(present[0][1]).hex()
    joined = b"".join(
        path.encode("utf-8") + b"\x00" + digest(data) for path, data in sorted(present)
    )
    return prefix + digest(joined).hex()


def private() -> Any:
    return importlib.import_module("poisson_graph.setup._setup")


PATHS = st.sampled_from(
    [
        "a.txt",
        "b.txt",
        "prompts/system.md",
        "config/rates.toml",
        "naïve/ü.txt",
        "a",
        "a/b",
        "日本/語.txt",
    ]
)
PAIRS = st.lists(st.tuples(PATHS, st.binary(max_size=40)), min_size=1, max_size=6)
KEYS = st.one_of(st.none(), st.binary(min_size=1, max_size=40))


# --- LF1.19 ---------------------------------------------------------------------------------------

CASES: dict[str, list[tuple[str, bytes | None]]] = {
    "one": [("prompts/system.md", b"You are a helpful agent.\n")],
    "two": [("a.txt", b"a\n"), ("b.txt", b"b\n")],
    "two-backwards": [("b.txt", b"b\n"), ("a.txt", b"a\n")],
    "two-bytes-against-paths": [("b.txt", b"1"), ("a.txt", b"2")],
    "three": [
        ("config/rates.toml", b"rate = 1\n"),
        ("prompts/a.txt", b"a0\n"),
        ("prompts/shared.txt", b"s0\n"),
    ],
    "empty-file": [("a.txt", b"")],
    "empty-and-not": [("a.txt", b""), ("b.txt", b"x")],
    "non-ascii-path": [("naïve/ü.txt", b"x"), ("日本/語.txt", b"y")],
    "crlf": [("a.txt", b"one\r\ntwo\r\n")],
    "crlf-two": [("a.txt", b"one\r\n"), ("b.txt", b"two\n")],
    "a-path-twice": [("a.txt", b"a"), ("a.txt", b"a")],
    "a-path-twice-other-bytes": [("a.txt", b"z"), ("a.txt", b"a")],
}


@pytest.mark.parametrize(
    "key", [None, b"k", b"a longer key \x00\xff"], ids=["sha256", "hmac", "hmac-binary-key"]
)
@pytest.mark.parametrize("name", sorted(CASES))
def test_lf1_19_the_rule_against_the_reference(name: str, key: bytes | None) -> None:
    files = CASES[name]
    got = hash_files(files, key)
    assert got == reference(files, key)
    assert got.startswith("sha256:" if key is None else "hmac-sha256:")
    assert len(got.split(":", 1)[1]) == 64 and got.split(":", 1)[1] == got.split(":", 1)[1].lower()


def test_lf1_19_known_values() -> None:
    assert hash_files([("a.txt", b"")], None) == EMPTY_SHA256
    assert hash_files([("other/path.txt", b"")], None) == EMPTY_SHA256
    assert hash_files((("a.txt", b""),), None) == EMPTY_SHA256
    assert (
        hash_files([("a.txt", b"abc")], None)
        == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert (
        hash_files([("a.txt", b"")], b"key")
        == "hmac-sha256:5d5d139563c95b5967b9bd9a8c9b233a9dedb45072794cd232dc1b74832607d0"
    )


def test_lf1_19_two_files_give_the_same_version_in_either_order_and_differ_from_each_alone() -> (
    None
):
    a, b = ("a.txt", b"a\n"), ("b.txt", b"b\n")
    assert hash_files([a, b], None) == hash_files([b, a], None)
    assert hash_files([a, b], None) not in (hash_files([a], None), hash_files([b], None))
    assert hash_files([a, b], b"k") != hash_files([a, b], None)


@settings(max_examples=200)
@given(files=PAIRS, key=KEYS)
def test_lf1_19_generated_lists_against_the_reference(
    files: list[tuple[str, bytes]], key: bytes | None
) -> None:
    assert hash_files(files, key) == reference(files, key)
    assert hash_files(tuple(reversed(files)), key) == reference(files, key)


# --- LF1.20 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "files",
    [
        [("a.txt", None)],
        [("a.txt", b"a"), ("b.txt", None)],
        [("b.txt", None), ("a.txt", b"a")],
        [("a.txt", None), ("b.txt", None)],
        [("a.txt", b""), ("a.txt", None)],
    ],
    ids=["only", "second", "first", "both", "same-path"],
)
@pytest.mark.parametrize("key", [None, b"k"])
def test_lf1_20_any_missing_file_gives_absent(
    files: list[tuple[str, bytes | None]], key: bytes | None
) -> None:
    assert hash_files(files, key) == "absent"


@settings(max_examples=150)
@given(files=PAIRS, key=KEYS, where=st.integers(min_value=0, max_value=10))
def test_lf1_20_a_missing_file_anywhere_gives_absent_whatever_the_others_and_the_key(
    files: list[tuple[str, bytes]], key: bytes | None, where: int
) -> None:
    held: list[tuple[str, bytes | None]] = list(files)
    held[where % len(held)] = (held[where % len(held)][0], None)
    assert hash_files(held, key) == "absent"


# --- LF1.21 ---------------------------------------------------------------------------------------


def node(files: tuple[str, ...]) -> Any:
    return private().Node(service="prompt-a", kind="prompt", files=files, read="hash", key=None)


@settings(max_examples=200)
@given(
    declared=st.lists(PATHS, min_size=1, max_size=5),
    at=st.dictionaries(PATHS, st.binary(max_size=30), max_size=8),
    key=KEYS,
)
def test_lf1_21_the_setup_source_s_version_of_a_hash_node_is_hash_files_of_its_declared_files(
    declared: list[str], at: dict[str, bytes], key: bytes | None
) -> None:
    n = node(tuple(declared))
    held = [(path, at.get(path)) for path in n.files]
    assert private().version(n, at, key) == hash_files(held, key)
    if any(path not in at for path in declared):
        assert private().version(n, at, key) == "absent"
    else:
        assert private().version(n, at, key) == reference(held, key)


@pytest.mark.parametrize("key", [None, b"k"])
def test_lf1_21_the_setup_source_and_hash_files_agree_on_fixed_sets(key: bytes | None) -> None:
    at = {"a.txt": b"a\n", "b.txt": b"b\n", "c.txt": b"", "crlf.txt": b"x\r\n"}
    for declared in (
        ("a.txt",),
        ("b.txt", "a.txt"),
        ("a.txt", "a.txt"),
        ("a.txt", "gone.txt"),
        ("gone.txt",),
        ("c.txt",),
        ("crlf.txt", "a.txt"),
    ):
        n = node(declared)
        assert private().version(n, at, key) == hash_files([(p, at.get(p)) for p in declared], key)
        assert private().version(n, at, key) == reference([(p, at.get(p)) for p in declared], key)
    assert private().version(node(("a.txt", "gone.txt")), at, key) == "absent"
    assert private().version(node(("gone.txt", "a.txt")), at, key) == "absent"


# --- LF1.22 (demo-stack's file sets at 0e74396, copied as data) ------------------------------------

#: The files demo-stack's pinning tests commit and hash: the pricing service's config at three
#: commits, and the agent's three prompts at the three commits of the pin1 kit's slice.
RATES = [b"rate = 1\n", b"rate = 2\n", b"rate = 9\n"]
AGENT = [
    {"prompts/a.txt": b"a0\n", "prompts/b.txt": b"b0\n", "prompts/shared.txt": b"s0\n"},
    {"prompts/a.txt": b"a1\n", "prompts/b.txt": b"b0\n", "prompts/shared.txt": b"s0\n"},
    {"prompts/a.txt": b"a1\n", "prompts/b.txt": b"b1\n", "prompts/shared.txt": b"s0\n"},
]
SETS = [
    ("prompts/a.txt", "prompts/shared.txt"),
    ("prompts/shared.txt", "prompts/b.txt"),
    ("prompts/a.txt",),
    ("prompts/b.txt",),
]


def demo_stack_today(held: list[tuple[str, bytes | None]]) -> str:
    """What demo-stack's `_resolve.py` computes at 0e74396."""
    if any(data is None for _, data in held):
        found: str = private().ABSENT
    else:
        found = private().hashed([(path, data) for path, data in held if data is not None], None)
    return found


def demo_stack_cases() -> list[list[tuple[str, bytes | None]]]:
    cases: list[list[tuple[str, bytes | None]]] = []
    for data in RATES:
        cases.append([("config/rates.toml", data)])
    cases.append([("config/rates.toml", None)])
    for state in AGENT:
        for files in SETS:
            cases.append([(path, state[path]) for path in files])
            for gone in files:
                cases.append([(path, None if path == gone else state[path]) for path in files])
    return cases


def test_lf1_22_on_demo_stack_s_file_sets_hash_files_gives_what_demo_stack_computes_today() -> None:
    cases = demo_stack_cases()
    assert len(cases) == 4 + 3 * (4 + 6)
    assert private().ABSENT == "absent"
    for held in cases:
        assert hash_files(held, None) == demo_stack_today(held)


def test_lf1_22_demo_stack_s_rates_files_give_the_hashes_its_tests_write() -> None:
    assert (
        hash_files([("config/rates.toml", b"rate = 1\n")], None)
        == "sha256:" + hashlib.sha256(b"rate = 1\n").hexdigest()
    )
    assert hash_files([("config/rates.toml", b"rate = 1\r\n")], None) != hash_files(
        [("config/rates.toml", b"rate = 1\n")], None
    )


@settings(max_examples=200)
@given(
    files=st.lists(
        st.tuples(
            PATHS,
            st.one_of(
                st.none(), st.binary(max_size=30), st.sampled_from([b"a\r\n", b"\r\n", b"x\ry\n"])
            ),
        ),
        min_size=1,
        max_size=6,
    )
)
def test_lf1_22_on_generated_lists_hash_files_gives_what_demo_stack_computes_today(
    files: list[tuple[str, bytes | None]],
) -> None:
    assert hash_files(files, None) == demo_stack_today(files)


# --- LF1.23 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "files",
    [None, "a.txt", b"a", {"a.txt": b"a"}, {("a.txt", b"a")}, iter([("a.txt", b"a")]), 5],
    ids=["none", "text", "bytes", "dict", "set", "iterator", "number"],
)
def test_lf1_23_files_that_are_not_a_list_or_a_tuple_raise_type_error(files: Any) -> None:
    with pytest.raises(TypeError):
        hash_files(files, None)


@pytest.mark.parametrize(
    "entry",
    [
        "a.txt",
        ["a.txt", b"a"],
        ("a.txt",),
        ("a.txt", b"a", b"b"),
        (1, b"a"),
        (b"a.txt", b"a"),
        ("a.txt", "text"),
        ("a.txt", bytearray(b"a")),
        ("a.txt", 5),
        None,
    ],
    ids=[
        "text",
        "list",
        "one",
        "three",
        "path-number",
        "path-bytes",
        "data-text",
        "data-bytearray",
        "data-number",
        "none",
    ],
)
def test_lf1_23_an_entry_that_is_not_a_tuple_of_a_text_and_bytes_or_none_raises_type_error(
    entry: Any,
) -> None:
    with pytest.raises(TypeError):
        hash_files([("b.txt", b"b"), entry], None)


@pytest.mark.parametrize("key", ["k", 1, bytearray(b"k"), [b"k"]])
def test_lf1_23_a_key_that_is_not_bytes_or_none_raises_type_error(key: Any) -> None:
    with pytest.raises(TypeError):
        hash_files([("a.txt", b"a")], key)


@pytest.mark.parametrize(
    "files,key",
    [
        ([], None),
        ((), None),
        ([], b"k"),
        ([("a.txt", b"a")], b""),
        ([("\ud800.txt", b"a")], None),
        ([("a.txt", b"a"), ("\udfff", b"b")], b"k"),
    ],
    ids=[
        "empty-list",
        "empty-tuple",
        "empty-with-key",
        "empty-key",
        "path-not-utf-8",
        "second-path-not-utf-8",
    ],
)
def test_lf1_23_no_pair_an_empty_key_or_a_path_that_cannot_be_written_as_utf_8_raises_value_error(
    files: Any, key: Any
) -> None:
    with pytest.raises(ValueError):
        hash_files(files, key)
