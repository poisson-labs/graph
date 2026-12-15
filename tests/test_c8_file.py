"""The landings document, `poisson-graph.landings/1` (C8.25, C8.65).

`to_json` writes a `Document` as one JSON object on one line, exactly as `json.dumps(value,
sort_keys=True, ensure_ascii=True, allow_nan=False)` writes it, every key present and no newline
at the end. `from_json` reads it back and refuses anything else: a key it does not list at any
level, a missing key, a value of the wrong type, and what the records themselves refuse. A newer
major is refused with `NewerFormat` before anything else is read.

The two documents in `tests/fixtures/c8/` are written by hand, byte for byte: one with nothing in
it, and one holding every kind of record and value.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import c8_helpers as h

E_ACUTE = chr(0xE9)
ID1, ID2, INNER = "1" * 40, "2" * 40, "a" * 40
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z")


def fixture(name: str) -> str:
    return (h.FIXTURES / name).read_bytes().decode("ascii")


def empty_document() -> Any:
    return h.D().Document(
        repo="acme/shop",
        branch="main",
        head=None,
        known=(),
        skipped_files=0,
        releases=(),
        landings=(),
    )


def every_kind_document() -> Any:
    d = h.D()
    one = d.Landing(
        id=ID1,
        at=datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC),
        pr=None,
        commits=(ID1, INNER),
        fix_signal=False,
        repairs=(),
        reverts=(),
        paths=d.Paths(product=2, tests_ci=1, docs=0),
        rewrites=(),
        nodes=("api", "web"),
    )
    two = d.Landing(
        id=ID2,
        at=datetime(2026, 12, 1, 13, 0, 0, 500000, tzinfo=UTC),
        pr=12,
        commits=(ID2,),
        fix_signal=True,
        repairs=(d.RepairRef(repo=None, number=4), d.RepairRef(repo="Other/Repo", number=7)),
        reverts=(INNER,),
        paths=d.Paths(product=0, tests_ci=0, docs=1),
        rewrites=(
            d.Rewrite(target=ID1, cls="product", lines=5),
            d.Rewrite(target=ID1, cls="tests_ci", lines=2),
        ),
        nodes=(),
    )
    releases = (
        d.Release(tag="v0.1.0", at=datetime(2026, 12, 2, 9, 30, 0, tzinfo=UTC), landing=ID1),
        d.Release(
            tag="v0.2.0-" + E_ACUTE,
            at=datetime(2026, 12, 3, 0, 0, 0, 250000, tzinfo=UTC),
            landing=ID2,
        ),
    )
    return d.Document(
        repo="Acme-Co/shop.web_2",
        branch="release/0.2",
        head=ID2,
        known=((4, "issue"), (12, "pull_merged"), (30, "pull_unmerged")),
        skipped_files=3,
        releases=releases,
        landings=(one, two),
    )


CASES = [("landings_empty.json", empty_document), ("landings_every_kind.json", every_kind_document)]


def refused(text: str) -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.D().from_json(text)


def edited(change: Any) -> str:
    """The every-kind fixture, parsed, changed in place by `change`, and written back."""
    value = json.loads(fixture("landings_every_kind.json"))
    change(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


# --- C8.65: the text, byte for byte ----------------------------------------------------------------


@pytest.mark.parametrize("name, build", CASES, ids=["empty", "every-kind"])
def test_c8_65_to_json_writes_the_fixture_byte_for_byte(name: str, build: Any) -> None:
    text = h.D().to_json(build())
    assert type(text) is str
    assert text == fixture(name)


@pytest.mark.parametrize("name, build", CASES, ids=["empty", "every-kind"])
def test_c8_65_from_json_reads_the_fixture_back_to_the_same_document(name: str, build: Any) -> None:
    assert h.D().from_json(fixture(name)) == build()


@pytest.mark.parametrize("name, build", CASES, ids=["empty", "every-kind"])
def test_c8_65_the_text_is_one_line_of_ascii_as_json_dumps_writes_it_with_no_newline_at_the_end(
    name: str, build: Any
) -> None:
    text = h.D().to_json(build())
    assert "\n" not in text and "\r" not in text and text.isascii()
    assert json.dumps(json.loads(text), sort_keys=True, ensure_ascii=True, allow_nan=False) == text


def test_c8_65_every_key_is_written_and_none_is_null() -> None:
    value = json.loads(h.D().to_json(every_kind_document()))
    assert sorted(value) == [
        "branch",
        "format",
        "head",
        "known",
        "landings",
        "releases",
        "repo",
        "skipped_files",
    ]
    assert value["format"] == "poisson-graph.landings/1"
    first = value["landings"][0]
    assert sorted(first) == [
        "at",
        "commits",
        "fix_signal",
        "id",
        "nodes",
        "paths",
        "pr",
        "repairs",
        "reverts",
        "rewrites",
    ]
    assert first["pr"] is None and "pr" in first
    assert value["landings"][1]["repairs"][0] == {"number": 4, "repo": None}
    assert json.loads(h.D().to_json(empty_document()))["head"] is None


def test_c8_65_a_time_is_whole_seconds_unless_its_microsecond_is_not_zero() -> None:
    d = h.D()
    for micro, written in (
        (0, "2026-12-01T12:00:00Z"),
        (1, "2026-12-01T12:00:00.000001Z"),
        (500000, "2026-12-01T12:00:00.500000Z"),
    ):
        landing = h.landing(1, when=datetime(2026, 12, 1, 12, 0, 0, micro, tzinfo=UTC))
        document = h.document(landings=[landing])
        assert json.loads(d.to_json(document))["landings"][0]["at"] == written


def test_c8_65_equal_documents_give_equal_text() -> None:
    east = timezone(timedelta(hours=3))
    a = h.document(landings=[h.landing(1, when=datetime(2026, 12, 1, 15, 0, 0, tzinfo=east))])
    b = h.document(landings=[h.landing(1, when=datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC))])
    assert a == b
    assert h.D().to_json(a) == h.D().to_json(b)


@pytest.mark.parametrize("thing", [None, {}, "text", 3], ids=["none", "dict", "str", "int"])
def test_c8_65_to_json_of_anything_but_a_document_raises_type_error(thing: Any) -> None:
    with pytest.raises(TypeError):
        h.D().to_json(thing)


def test_c8_65_to_json_of_a_landing_or_of_the_document_s_text_raises_type_error() -> None:
    with pytest.raises(TypeError):
        h.D().to_json(every_kind_document().landings[0])
    with pytest.raises(TypeError):
        h.D().to_json(fixture("landings_every_kind.json"))


# --- C8.65: what from_json refuses ----------------------------------------------------------------


@pytest.mark.parametrize(
    "thing",
    [None, b"{}", 5, {"format": "poisson-graph.landings/1"}],
    ids=["none", "bytes", "int", "dict"],
)
def test_c8_65_from_json_refuses_what_is_not_text(thing: Any) -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.D().from_json(thing)


def test_c8_65_from_json_refuses_the_fixture_as_bytes() -> None:
    with pytest.raises(h.D().InvalidLanding):
        h.D().from_json((h.FIXTURES / "landings_empty.json").read_bytes())


@pytest.mark.parametrize("text", ["", "{", "nope", '{"format": }', "{} {}", "[1, 2"])
def test_c8_65_from_json_refuses_text_that_is_not_json(text: str) -> None:
    refused(text)


@pytest.mark.parametrize("text", ["[]", "1", '"poisson-graph.landings/1"', "null", "true", "[{}]"])
def test_c8_65_from_json_refuses_json_that_is_not_one_object(text: str) -> None:
    refused(text)


@pytest.mark.parametrize(
    "fmt",
    [
        None,
        "poisson-graph.landings",
        "poisson-graph.landings/",
        "poisson-graph.landings/x",
        "poisson-graph.landings/0",
        "poisson.change/1",
        "poisson-graph.walk/1",
        "Poisson-graph.landings/1",
        1,
    ],
)
def test_c8_65_from_json_refuses_a_format_that_is_missing_or_not_this_one(fmt: Any) -> None:
    def change(value: dict[str, Any]) -> None:
        if fmt is None:
            del value["format"]
        else:
            value["format"] = fmt

    refused(edited(change))


@pytest.mark.parametrize("major", [2, 3, 10])
def test_c8_65_a_newer_major_raises_newer_format_before_anything_else_is_read(major: int) -> None:
    newer = h.core().NewerFormat
    alone = json.dumps({"format": f"poisson-graph.landings/{major}"})
    with_junk = json.dumps(
        {"format": f"poisson-graph.landings/{major}", "title": "anything", "landings": "not a list"}
    )
    full = edited(lambda value: value.__setitem__("format", f"poisson-graph.landings/{major}"))
    for text in (alone, with_junk, full):
        with pytest.raises(newer) as raised:
            h.D().from_json(text)
        assert not isinstance(raised.value, h.D().InvalidLanding)


#: Where each object sits in the every-kind fixture's parsed value.
LEVELS = {
    "the document": lambda v: v,
    "a landing": lambda v: v["landings"][1],
    "paths": lambda v: v["landings"][1]["paths"],
    "a repair ref": lambda v: v["landings"][1]["repairs"][1],
    "a rewrite": lambda v: v["landings"][1]["rewrites"][0],
    "a release": lambda v: v["releases"][1],
}


@pytest.mark.parametrize("level", sorted(LEVELS))
def test_c8_65_from_json_refuses_a_missing_key_at_every_level(level: str) -> None:
    keys = sorted(LEVELS[level](json.loads(fixture("landings_every_kind.json"))))
    assert keys
    for key in keys:
        refused(edited(lambda value, key=key: LEVELS[level](value).pop(key)))


#: For each key, values of a wrong type (or a wrong form).
WRONG = {
    "the document": {
        "repo": [5, None, ["acme", "shop"]],
        "branch": [5, None],
        "head": [5, ["x"]],
        "known": [[], [[4, "issue"]], "4", None],
        "skipped_files": [3.0, True, "3", None],
        "releases": [{}, None, "v1"],
        "landings": [{}, None],
    },
    "a landing": {
        "id": [5, None],
        "at": [
            5,
            None,
            "2026-12-01 13:00:00Z",
            "2026-12-01T13:00:00+00:00",
            "2026-12-01T13:00:00",
            "2026-12-01T13:00:00.1234567Z",
            "2026-12-01T13:00:00.Z",
        ],
        "pr": ["12", 12.0, True],
        "commits": ["2" * 40, None, {}],
        "fix_signal": ["true", 1, None],
        "repairs": [{}, None, "Repairs #4"],
        "reverts": [INNER, None],
        "paths": [[0, 0, 1], None, 1],
        "rewrites": [{}, None],
        "nodes": ["api", None, {}],
    },
    "paths": {"product": [None, "0", 0.0, True], "tests_ci": [None, -1], "docs": [1.0, False]},
    "a repair ref": {"number": ["7", 7.0, None, True], "repo": [5, ["Other", "Repo"]]},
    "a rewrite": {
        "target": [5, None],
        "class": [None, 0, "Product"],
        "lines": ["5", 5.0, None, True],
    },
    "a release": {"tag": [5, None], "at": ["2026-12-03", 1764720000, None], "landing": [5, None]},
}


@pytest.mark.parametrize("level", sorted(WRONG))
def test_c8_65_from_json_refuses_a_value_of_the_wrong_type_at_every_level(level: str) -> None:
    for key, values in WRONG[level].items():
        for bad in values:
            refused(
                edited(lambda value, key=key, bad=bad: LEVELS[level](value).__setitem__(key, bad))
            )


@pytest.mark.parametrize(
    "key, bad", [("x", "issue"), ("04x", "issue"), ("12", "closed"), ("12", None), ("12", 1)]
)
def test_c8_65_from_json_refuses_a_known_entry_that_is_not_a_number_and_a_status(
    key: str, bad: Any
) -> None:
    refused(edited(lambda value: value["known"].__setitem__(key, bad)))


def test_c8_65_from_json_reads_one_to_six_digits_of_fraction() -> None:
    for written, micro in (
        (".5", 500000),
        (".25", 250000),
        (".000001", 1),
        (".123456", 123456),
        (".1", 100000),
    ):
        text = edited(
            lambda value, written=written: value["landings"][1].__setitem__(
                "at", "2026-12-01T13:00:00" + written + "Z"
            )
        )
        assert h.D().from_json(text).landings[1].at == datetime(
            2026, 12, 1, 13, 0, 0, micro, tzinfo=UTC
        )


def test_c8_65_from_json_sorts_known_by_number_from_the_text_s_key_order() -> None:
    assert h.D().from_json(fixture("landings_every_kind.json")).known == (
        (4, "issue"),
        (12, "pull_merged"),
        (30, "pull_unmerged"),
    )


# --- C8.25 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("level", sorted(LEVELS))
@pytest.mark.parametrize("key", ["title", "body", "author", "extra"])
def test_c8_25_a_key_the_format_does_not_list_is_refused_at_every_level(
    level: str, key: str
) -> None:
    refused(edited(lambda value: LEVELS[level](value).__setitem__(key, "Fix the crash")))


def test_c8_25_a_landing_s_extra_title_is_refused_not_dropped() -> None:
    def add_title(value: dict[str, Any]) -> None:
        for landing in value["landings"]:
            landing["title"] = "Fix the crash on start"

    refused(edited(add_title))


@pytest.mark.parametrize(
    "where",
    [
        lambda v: v.__setitem__("branch", "main line"),
        lambda v: v["releases"][0].__setitem__("tag", "v 0.1.0"),
        lambda v: v["landings"][0]["nodes"].__setitem__(0, "the api"),
        lambda v: v["landings"][0]["nodes"].__setitem__(0, "(none)"),
        lambda v: v["landings"][0]["nodes"].append("api"),
        lambda v: v.__setitem__("repo", "acme shop/x"),
        lambda v: v["landings"][0]["commits"].pop(0),
        lambda v: v["landings"][1]["rewrites"][0].__setitem__("target", ID2),
        lambda v: v["landings"][1]["repairs"][1].__setitem__("number", 0),
        lambda v: v["landings"][0].__setitem__("id", "1" * 39 + "G"),
    ],
    ids=[
        "branch-space",
        "tag-space",
        "node-space",
        "node-none",
        "node-twice",
        "repo-space",
        "commits-without-id",
        "rewrite-of-itself",
        "ref-zero",
        "id-upper",
    ],
)
def test_c8_25_what_a_record_refuses_from_json_refuses_so_no_field_can_hold_a_sentence(
    where: Any,
) -> None:
    refused(edited(where))


# --- C8.25: the round trip over generated documents -------------------------------------------

IDS = st.text(alphabet="0123456789abcdef", min_size=40, max_size=40)
SLUG_PART = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.",
    min_size=1,
    max_size=12,
)
SLUGS = st.builds(lambda a, b: f"{a}/{b}", SLUG_PART, SLUG_PART)
NAMES = st.one_of(
    st.text(
        alphabet=st.characters(
            blacklist_categories=("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Zs")
        ),
        min_size=1,
        max_size=24,
    ),
    st.just("n" * 255),
)
ZONES = st.sampled_from(
    [UTC, timezone(timedelta(hours=5, minutes=30)), timezone(-timedelta(hours=8))]
)
TIMES = st.one_of(
    st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=ZONES),
    st.datetimes(
        min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=ZONES
    ).map(lambda t: t.replace(microsecond=0)),
)
COUNTS = st.integers(min_value=0, max_value=10**6)
POSITIVE = st.integers(min_value=1, max_value=10**9)


def replace_at(landing: Any, when: datetime) -> Any:
    return dataclasses.replace(landing, at=when)


@st.composite
def landings(draw: Any) -> Any:
    d = h.D()
    own = draw(IDS)
    others = draw(st.lists(IDS.filter(lambda x: x != own), unique=True, max_size=3))
    refs = draw(
        st.lists(
            st.tuples(POSITIVE, st.one_of(st.none(), SLUGS)),
            max_size=3,
            unique_by=lambda r: (r[0], None if r[1] is None else r[1].lower()),
        )
    )
    rewrites = draw(
        st.lists(
            st.tuples(
                IDS.filter(lambda x: x != own),
                st.sampled_from(["product", "tests_ci", "docs"]),
                POSITIVE,
            ),
            max_size=3,
            unique_by=lambda r: (r[0], r[1]),
        )
    )
    return d.Landing(
        id=own,
        at=draw(TIMES),
        pr=draw(st.one_of(st.none(), POSITIVE)),
        commits=tuple(draw(st.permutations([own, *others]))),
        fix_signal=draw(st.booleans()),
        repairs=tuple(d.RepairRef(repo=repo, number=n) for n, repo in refs),
        reverts=tuple(draw(st.lists(IDS, unique=True, max_size=3))),
        paths=d.Paths(product=draw(COUNTS), tests_ci=draw(COUNTS), docs=draw(COUNTS)),
        rewrites=tuple(d.Rewrite(target=t, cls=c, lines=n) for t, c, n in rewrites),
        nodes=tuple(draw(st.lists(NAMES.filter(lambda n: n != "(none)"), unique=True, max_size=3))),
    )


def distinct(held: list[Any]) -> bool:
    """No id, commit or pull request is shared between two landings."""
    commits = [c for landing in held for c in landing.commits]
    prs = [landing.pr for landing in held if landing.pr is not None]
    return len(commits) == len(set(commits)) and len(prs) == len(set(prs))


@st.composite
def documents(draw: Any) -> Any:
    d = h.D()
    drawn = draw(
        st.lists(landings(), unique_by=lambda landing: landing.id, max_size=4).filter(distinct)
    )
    # oldest first: the landings take the drawn times in order
    held = tuple(
        replace_at(landing, when)
        for landing, when in zip(drawn, sorted(x.at for x in drawn), strict=True)
    )
    known = sorted(
        draw(
            st.dictionaries(
                POSITIVE, st.sampled_from(["pull_merged", "pull_unmerged", "issue"]), max_size=4
            )
        ).items()
    )
    releases = tuple(
        d.Release(tag=tag, at=draw(TIMES), landing=draw(st.sampled_from([x.id for x in held])))
        for tag in (draw(st.lists(NAMES, unique=True, max_size=3)) if held else [])
    )
    return d.Document(
        repo=draw(SLUGS),
        branch=draw(NAMES),
        head=held[-1].id if held else None,
        known=tuple(known),
        skipped_files=draw(COUNTS),
        releases=releases,
        landings=held,
    )


@given(documents())
def test_c8_25_from_json_of_to_json_is_the_same_document(document: Any) -> None:
    text = h.D().to_json(document)
    assert h.D().from_json(text) == document
    assert json.dumps(json.loads(text), sort_keys=True, ensure_ascii=True, allow_nan=False) == text
    assert "\n" not in text and text.isascii()
    for landing in json.loads(text)["landings"]:
        assert TIME.fullmatch(landing["at"])


@given(documents().filter(lambda doc: len(doc.landings) > 0))
def test_c8_25_an_extra_title_on_any_generated_landing_is_refused(document: Any) -> None:
    value = json.loads(h.D().to_json(document))
    value["landings"][-1]["title"] = "Repairs #4"
    refused(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False))


def test_c8_25_a_document_copied_is_equal_and_gives_equal_text() -> None:
    document = every_kind_document()
    twin = copy.deepcopy(document)
    assert twin == document and h.D().to_json(twin) == h.D().to_json(document)
