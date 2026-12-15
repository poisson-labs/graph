"""`poisson_graph.map.check_setup`: a setup file checked as Graph's reader takes it (LF1.6 to
LF1.12).

The reader is `poisson_graph.downstream.downstream`, given the file as the lab's setup check gives
it (`tests/lf1_helpers.py`, `reader`). The set of files is fixed and kept here: every file of
GR1's corpus of refusals (`tests/fixtures/map/bad/`), the three worked declarations, the earlier
form, the cases written below in `lf1_helpers.fixed_texts`, and 300 generated declarations with
each of their one-step mutations. `tests/fixtures/lf1/refusals.txt` lists every sentence the
reader can refuse a file with (one pattern a line; the one sentence a TOML file cannot reach, a
`[depends]` table's name that is not a text, is left out), and the set is held to reach each.
The property tests add generated files of their own.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
import tomllib
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import lf1_helpers as h

SEEDS = range(300)
TEMPLATES = [
    re.compile(line)
    for line in (h.FIXTURES / "lf1" / "refusals.txt").read_text().splitlines()
    if line and not line.startswith("#")
]
KINDS = ["agent", "service", "job", "channel", "shared", "memory", "index", "model", "prompt"]
KEYS = [
    "kind",
    "cited",
    "tools",
    "repo",
    "version_from",
    "paths",
    "deploys",
    "files",
    "read",
    "key",
    "versions",
    "names",
    "calls",
    "reads",
    "consumes",
    "publishes",
    "writes",
    "serves",
    "uses",
    "uses_release",
    "cites",
    "core",
    "role",
    "form",
    "run",
    "unit",
]
NOT_TOML = "the setup file is not TOML"
NO_NAME = "the setup file has no [system] name"


@functools.cache
def corpus() -> tuple[str, ...]:
    return tuple(h.fixed_texts() + h.corpus_texts(SEEDS))


@functools.cache
def verdicts() -> tuple[tuple[str, BaseException | None], ...]:
    return tuple((text, h.reader(text)) for text in corpus())


def refused() -> list[tuple[str, BaseException]]:
    return [(t, e) for t, e in verdicts() if e is not None]


def same_as_reader(text: str | bytes, error: BaseException | None) -> None:
    got = h.MAP().check_setup(text)
    assert isinstance(got, tuple)
    if error is None:
        assert got == (), got
        return
    assert type(error).__name__ in ("SetupError", "InvalidMap"), repr(error)
    assert len(got) == 1, got
    problem = got[0]
    assert type(problem) is h.MAP().SetupProblem
    assert problem.sentence == str(error)
    assert (problem.reason, problem.table, problem.key) == h.expected_problem(text, error), (
        problem,
        str(error),
    )


# --- LF1.6 ----------------------------------------------------------------------------------------


def test_lf1_06_the_set_reaches_every_refusal_sentence_of_the_reader_and_no_other() -> None:
    assert len(TEMPLATES) == 57
    hits = [0] * len(TEMPLATES)
    for _, error in refused():
        matched = [i for i, t in enumerate(TEMPLATES) if t.fullmatch(str(error))]
        assert matched, f"a refusal no pattern lists: {error}"
        for i in matched:
            hits[i] += 1
    assert [t.pattern for t, n in zip(TEMPLATES, hits) if n == 0] == []


def test_lf1_06_the_set_holds_files_that_load_with_every_table_kind_and_every_key() -> None:
    kinds: set[str] = set()
    keys: set[str] = set()
    loaded = 0
    for text, error in verdicts():
        if error is None:
            loaded += 1
            for table in tomllib.loads(text).get("depends", {}).values():
                kinds.add(table["kind"])
                keys |= set(table)
    assert loaded >= 300
    assert sorted(kinds) == sorted(KINDS)
    assert sorted(keys) == sorted(KEYS)


def test_lf1_06_check_setup_is_empty_exactly_when_the_reader_loads_the_file() -> None:
    assert len(verdicts()) > 8000
    for text, error in verdicts():
        got = h.MAP().check_setup(text)
        assert (got == ()) is (error is None), (got, repr(error))


@settings(max_examples=60)
@given(
    seed=st.integers(min_value=10_000, max_value=10**9),
    pick=st.integers(min_value=0, max_value=len(h.MUTATIONS) + 2),
)
def test_lf1_06_on_generated_files_check_setup_and_the_reader_give_the_same_verdict_and_words(
    seed: int, pick: int
) -> None:
    system, depends, scenarios = h.mutated(seed)[pick]
    text = h.write(system, depends, scenarios)
    same_as_reader(text, h.reader(text))


# --- LF1.7 ----------------------------------------------------------------------------------------


def test_lf1_07_on_every_refused_file_one_problem_the_reader_s_sentence_its_reason_table_and_key() -> (
    None
):
    assert len(refused()) > 7000
    reasons: set[str] = set()
    for text, error in refused():
        same_as_reader(text, error)
        problem = h.MAP().check_setup(text)[0]
        reasons.add(problem.reason)
        if problem.reason != "depends":
            assert problem.table is None and problem.key is None
        for named in (problem.table, problem.key):
            assert named is None or h.is_plain(named)
    assert reasons == {"depends", "no_system_name", "not_toml", "scenarios"}


def test_lf1_07_every_refusal_of_gr1_s_corpus_names_the_table_and_key_written_for_it() -> None:
    expect = json.loads((h.BAD / "expect.json").read_text())
    assert len(expect) == 105
    for name, case in expect.items():
        problem = h.MAP().check_setup((h.BAD / f"{name}.toml").read_text())
        assert len(problem) == 1 and problem[0].reason == "depends", name
        for field in ("table", "key"):
            if case[field] is not None:
                assert getattr(problem[0], field) == case[field], (name, problem)


@pytest.mark.parametrize(
    "name,ids,reason",
    [
        ("twice", ["a", "b", "a"], "scenarios"),
        ("empty", ["a", ""], "scenarios"),
        ("number", ["a", 7], "scenarios"),
        ("one-node", ["two words", "sha256:" + h._sha("two words")], "scenarios"),
    ],
)
def test_lf1_07_a_refusal_of_the_scenario_ids_is_reason_scenarios_with_no_table_and_no_key(
    name: str, ids: list[Any], reason: str
) -> None:
    text = h.write("shop", tomllib.loads((h.BAD / "_good.toml").read_text())["depends"], ids)
    error = h.reader(text)
    assert error is not None
    problem = h.MAP().check_setup(text)
    assert problem == (
        h.MAP().SetupProblem(reason=reason, table=None, key=None, sentence=str(error)),
    )


def test_lf1_07_a_table_whose_name_breaks_the_name_rule_is_never_named_and_its_plain_key_is() -> (
    None
):
    depends = tomllib.loads((h.BAD / "_good.toml").read_text())["depends"]
    depends["Bad-Name"] = {
        "kind": "model",
        "version_from": "measurement",
        "cited": ["shop:x.py:1"],
        "colour": "red",
    }
    problem = h.MAP().check_setup(h.write("shop", depends, []))
    assert len(problem) == 1 and problem[0].reason == "depends"
    assert problem[0].table is None
    assert "Bad-Name" not in problem[0].sentence
    depends = tomllib.loads((h.BAD / "_good.toml").read_text())["depends"]
    depends["lib"]["Weird Key"] = 1
    problem = h.MAP().check_setup(h.write("shop", depends, []))
    assert len(problem) == 1 and (problem[0].table, problem[0].key) == ("lib", None)


# --- LF1.8 ----------------------------------------------------------------------------------------


def parsed_or_none(text: str) -> tuple[str, Any, list[Any]] | None:
    """The three things the reader takes from a file, when its parse takes the file."""
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    system = parsed.get("system")
    name = system.get("name") if isinstance(system, dict) else None
    depends, listed = parsed.get("depends", {}), parsed.get("scenarios", [])
    if not isinstance(name, str) or not name or not isinstance(depends, dict):
        return None
    if not isinstance(listed, list) or not all(isinstance(e, dict) for e in listed):
        return None
    return name, depends, [e.get("id") for e in listed]


def verdict(**args: Any) -> str | None:
    try:
        h.MAP().from_setup(**args)
    except h.MAP().InvalidMap as error:
        return str(error)
    return None


def test_lf1_08_the_map_s_verdict_and_words_read_no_environment_no_grant_and_no_time() -> None:
    checked = 0
    for text in corpus():
        taken = parsed_or_none(text)
        if taken is None:
            continue
        name, depends, ids = taken
        repos = sorted(
            {
                t["repo"]
                for t in depends.values()
                if isinstance(t, Mapping) and isinstance(t.get("repo"), str)
            }
        )
        seen = set()
        for environment in ("production", "local", "staging"):
            for granted in ([], repos):
                for as_of in (
                    datetime(2026, 1, 1, tzinfo=UTC),
                    datetime(2031, 6, 30, 23, 59, 59, tzinfo=UTC),
                ):
                    seen.add(
                        verdict(
                            system=name,
                            environment=environment,
                            depends=depends,
                            scenarios=ids,
                            granted=granted,
                            as_of=as_of,
                        )
                    )
        assert len(seen) == 1, (seen, text[:200])
        checked += 1
    assert checked > 8000


# --- LF1.9 ----------------------------------------------------------------------------------------


def with_agent_paths(paths: Any) -> str:
    depends = tomllib.loads((h.BAD / "_good.toml").read_text())["depends"]
    if paths is _ABSENT:
        depends["shop"].pop("paths", None)
    else:
        depends["shop"]["paths"] = paths
    return h.write("shop", depends, ["a"])


_ABSENT = object()


@pytest.mark.parametrize(
    "paths",
    [
        "zq-agent",
        5,
        [1],
        ["zq-agent", 2],
        ["/zq-abs/agent"],
        ["../zq-outside"],
        ["zq-agent/../../zq-up"],
        [""],
        ["zq-agent", ""],
        ["C:/zq-agent"],
        ["\\zq-agent"],
    ],
    ids=[
        "text",
        "number",
        "not-texts",
        "mixed",
        "absolute",
        "parent",
        "parent-inside",
        "empty",
        "one-empty",
        "drive",
        "backslash",
    ],
)
def test_lf1_09_bad_agent_paths_are_refused_with_reason_depends_the_agent_s_table_and_the_key_paths(
    paths: Any,
) -> None:
    text = with_agent_paths(paths)
    error = h.reader(text)
    assert error is not None
    assert h.MAP().check_setup(text) == (
        h.MAP().SetupProblem(reason="depends", table="shop", key="paths", sentence=str(error)),
    )


@pytest.mark.parametrize(
    "paths",
    [["zq-agent"], ["zq-agent", "zq-src/llm"], ["zq-agent/"], [], _ABSENT],
    ids=["one", "two", "slash", "empty", "absent"],
)
def test_lf1_09_relative_agent_paths_or_none_load(paths: Any) -> None:
    text = with_agent_paths(paths)
    assert h.reader(text) is None
    assert h.MAP().check_setup(text) == ()


# --- LF1.10 ---------------------------------------------------------------------------------------


def test_lf1_10_a_text_and_its_utf_8_bytes_get_the_same_answer() -> None:
    for text in corpus():
        assert h.MAP().check_setup(text) == h.MAP().check_setup(text.encode("utf-8"))


def not_toml(sentence: str = NOT_TOML) -> tuple[Any, ...]:
    return (h.MAP().SetupProblem(reason="not_toml", table=None, key=None, sentence=sentence),)


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfe",
        (h.BAD / "_good.toml").read_bytes() + b"\n# caf\xe9\n",
        (h.BAD / "_good.toml").read_bytes().replace(b'name = "shop"', b'name = "sh\x80op"'),
    ],
    ids=["not-utf-8", "a-latin-1-comment", "a-bad-byte-in-a-value"],
)
def test_lf1_10_bytes_that_are_not_utf_8_are_not_toml(data: bytes) -> None:
    error = h.reader(data)
    assert error is not None and str(error) == NOT_TOML
    assert h.MAP().check_setup(data) == not_toml()


@pytest.mark.parametrize(
    "text",
    [(h.BAD / "_good.toml").read_text() + "\n# \ud800\n", "\udfff", 'x = "\ud83d"'],
    ids=["comment", "alone", "value"],
)
def test_lf1_10_a_text_holding_a_lone_surrogate_is_not_toml(text: str) -> None:
    assert h.MAP().check_setup(text) == not_toml()


@pytest.mark.parametrize(
    "value",
    [None, 1, 1.5, bytearray(b"[system]"), memoryview(b"[system]"), ["[system]"], {"system": {}}],
)
def test_lf1_10_anything_but_a_text_or_bytes_raises_type_error(value: Any) -> None:
    with pytest.raises(TypeError):
        h.MAP().check_setup(value)


@settings(max_examples=150)
@given(
    st.one_of(
        st.text(),
        st.binary(),
        st.text(alphabet="[]=\"'.#\n abc-_{}1,ẞ").map(lambda t: '[system]\nname = "s"\n' + t),
    )
)
def test_lf1_10_no_content_raises(value: str | bytes) -> None:
    got = h.MAP().check_setup(value)
    assert isinstance(got, tuple) and len(got) <= 1
    assert all(type(p) is h.MAP().SetupProblem for p in got)


# --- LF1.11 ---------------------------------------------------------------------------------------


def a_problem(**changed: Any) -> Any:
    fields = {
        "reason": "depends",
        "table": "pricing",
        "key": "paths",
        "sentence": "[depends.pricing], paths: paths is not a list of paths",
    }
    return h.MAP().SetupProblem(**{**fields, **changed})


def test_lf1_11_the_reasons_are_the_four_words() -> None:
    assert h.MAP().SETUP_REASONS == ("depends", "no_system_name", "not_toml", "scenarios")
    assert type(h.MAP().SETUP_REASONS) is tuple


def test_lf1_11_a_problem_is_frozen_built_with_keywords_only_compared_by_value_and_hashable() -> (
    None
):
    problem = a_problem()
    assert [f.name for f in dataclasses.fields(problem)] == ["reason", "table", "key", "sentence"]
    again = a_problem()
    assert problem == again and hash(problem) == hash(again) and len({problem, again}) == 1
    assert problem != a_problem(key=None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        problem.reason = "scenarios"
    with pytest.raises(TypeError):
        h.MAP().SetupProblem("depends", "pricing", "paths", "a sentence")
    with pytest.raises((TypeError, h.MAP().InvalidMap)):
        h.MAP().SetupProblem(reason="depends", table=None, key=None)


@pytest.mark.parametrize(
    "changed",
    [
        {"reason": "other"},
        {"reason": "Depends"},
        {"reason": None},
        {"table": "Pricing"},
        {"table": ""},
        {"table": "two words"},
        {"table": 5},
        {"table": "x" * 65},
        {"key": "Paths"},
        {"key": ""},
        {"key": "a key"},
        {"key": 1},
        {"sentence": ""},
        {"sentence": None},
        {"sentence": 5},
        {"sentence": b"bytes"},
    ],
    ids=lambda c: next(iter(c)) + "=" + repr(next(iter(c.values())))[:12],
)
def test_lf1_11_the_constructor_refuses_a_bad_reason_table_key_or_sentence(
    changed: dict[str, Any],
) -> None:
    with pytest.raises(h.MAP().InvalidMap):
        a_problem(**changed)


@pytest.mark.parametrize(
    "changed",
    [
        {"table": None, "key": None},
        {"key": None},
        {"table": "a.b_c-1", "key": "x" * 64},
        {"reason": "scenarios", "table": None, "key": None},
    ],
)
def test_lf1_11_the_constructor_takes_none_or_a_plain_name(changed: dict[str, Any]) -> None:
    a_problem(**changed)


def test_lf1_11_no_sentence_shows_a_path_or_a_citation_of_its_file() -> None:
    shown = 0
    for text in h.corpus_texts(SEEDS):
        problem = h.MAP().check_setup(text)
        if not problem:
            continue
        for value in h.declared_paths_and_citations(text):
            assert value not in problem[0].sentence, (value, problem[0].sentence)
            shown += 1
    assert shown > 10_000
    expect = json.loads((h.BAD / "expect.json").read_text())
    for name, case in expect.items():
        sentence = h.MAP().check_setup((h.BAD / f"{name}.toml").read_text())[0].sentence
        for hidden in case["hidden"]:
            assert hidden not in sentence, (name, sentence)


# --- LF1.12 ---------------------------------------------------------------------------------------

GOOD = (h.BAD / "_good.toml").read_text()


@pytest.mark.parametrize(
    "data,reason,line",
    [
        (b"this is [ not toml", "not_toml", NOT_TOML),
        (GOOD.encode("utf-8") + b"\n# caf\xe9\n", "not_toml", NOT_TOML),
        (
            GOOD.replace('[system]\nname = "shop"\nid = "shop"\n', "").encode(),
            "no_system_name",
            NO_NAME,
        ),
        (GOOD.replace('name = "shop"', 'name = ""').encode(), "no_system_name", NO_NAME),
        (GOOD.replace('name = "shop"', "name = 7").encode(), "no_system_name", NO_NAME),
        (GOOD.replace('name = "shop"', "label = 'shop'").encode(), "no_system_name", NO_NAME),
        (
            (
                'system = "shop"\n' + GOOD.replace('[system]\nname = "shop"\nid = "shop"\n', "")
            ).encode(),
            "no_system_name",
            NO_NAME,
        ),
        (
            (
                'system = ["shop"]\n' + GOOD.replace('[system]\nname = "shop"\nid = "shop"\n', "")
            ).encode(),
            "no_system_name",
            NO_NAME,
        ),
    ],
    ids=[
        "not-toml",
        "not-utf-8",
        "no-system",
        "empty-name",
        "name-a-number",
        "no-name",
        "system-a-text",
        "system-a-list",
    ],
)
def test_lf1_12_the_parse_s_two_refusals_reach_downstream_s_callers_as_the_same_setup_errors(
    data: bytes, reason: str, line: str
) -> None:
    down = h.DOWN()
    error = h.reader(data)
    assert type(error) is down.SetupError
    assert isinstance(error, down.DownstreamError) and not isinstance(error, h.MAP().InvalidMap)
    assert (error.reason, str(error)) == (reason, line)


@pytest.mark.parametrize(
    "data,line",
    [
        (
            b'depends = "everything"\n[system]\nname = "shop"\n',
            "[depends] is not a table of tables",
        ),
        (('scenarios = "all"\n' + GOOD).encode(), "[[scenarios]] is not a list of tables"),
        (("scenarios = [1, 2]\n" + GOOD).encode(), "[[scenarios]] is not a list of tables"),
    ],
    ids=["depends-a-text", "scenarios-a-text", "scenarios-numbers"],
)
def test_lf1_12_the_parse_s_refusals_of_the_tables_reach_downstream_s_callers_as_the_map_s_error(
    data: bytes, line: str
) -> None:
    error = h.reader(data)
    assert type(error) is h.MAP().InvalidMap
    assert str(error) == line


def test_lf1_12_a_missing_setup_file_is_still_not_found(tmp_path: Any) -> None:
    down = h.DOWN()
    with pytest.raises(down.SetupError) as refused:
        down.downstream(
            setup=str(tmp_path / "poisson.toml"),
            map_file=None,
            ask=down.AskNode(name="shop", change_kind=None),
            environment="local",
            repos={},
            home="shop",
            layer=None,
            core_changed_at=None,
            min_runs=30,
            as_of=h.AS_OF,
        )
    assert (refused.value.reason, str(refused.value)) == (
        "not_found",
        "there is no setup file at the path given",
    )
