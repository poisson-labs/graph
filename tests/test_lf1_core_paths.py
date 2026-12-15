"""`poisson_graph.map.core_paths`: a setup file's core paths for one repo (LF1.13 against the walk,
LF1.14 to LF1.18).

A path of a repo is core when a change to it alone, placed on the map by Graph's path door, gives a
walk whose `core` list is not empty (`tests/lf1_helpers.py`, `walk_says_core`). `core_paths`
reports declared paths: a path is covered when the result is `whole`, or when a reported path
equals it or is a directory above it.
"""

from __future__ import annotations

import dataclasses
import functools
import random
import tomllib
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import lf1_helpers as h

SEEDS = range(300)


def core_paths(text: str | bytes, repo: str | None) -> Any:
    return h.MAP().core_paths(text, repo=repo)


def CorePaths(repo: str | None, paths: tuple[str, ...], whole: bool) -> Any:
    return h.MAP().CorePaths(repo=repo, paths=paths, whole=whole)


@functools.cache
def loaded_with_agent() -> tuple[str, ...]:
    texts = [h.write(*h.gen(random.Random(seed))) for seed in SEEDS] + h.fixed_texts()
    return tuple(t for t in texts if h.reader(t) is None and h.has_agent_table(t))


def same_as_walk(text: str) -> int:
    """Check every repo the file names and `repo=None` against the walk; the number of paths."""
    m = h.built_map(text)
    checked = 0
    for repo in [None, *h.repos_named(text)]:
        got = core_paths(text, repo)
        exact, under = h.candidates(text)
        for path in exact:
            assert h.covered(got, path) is h.walk_says_core(m, got.repo, path), (repo, path, got)
            checked += 1
        for path in under:
            if h.walk_says_core(m, got.repo, path):
                assert h.covered(got, path), (repo, path, got)
            checked += 1
    return checked


# --- LF1.13 (X) -----------------------------------------------------------------------------------


def test_lf1_13_on_the_set_a_path_is_covered_exactly_when_the_walk_of_it_alone_is_core() -> None:
    texts = loaded_with_agent()
    assert len(texts) > 280
    assert sum(same_as_walk(text) for text in texts) > 20_000


@settings(max_examples=80)
@given(seed=st.integers(min_value=10_000, max_value=10**9))
def test_lf1_13_on_generated_files_a_path_is_covered_exactly_when_the_walk_of_it_alone_is_core(
    seed: int,
) -> None:
    text = h.write(*h.gen(random.Random(seed)))
    if h.reader(text) is None:
        same_as_walk(text)


# --- LF1.14 ---------------------------------------------------------------------------------------


def cite(path: str, line: int = 1, repo: str = "home") -> str:
    return f"{repo}:{path}:{line}"


def base() -> dict[str, Any]:
    return {
        "app": {
            "kind": "agent",
            "repo": "home",
            "paths": ["agent"],
            "version_from": "git",
            "tools": ["ask"],
            "cited": [cite("agent/main.py")],
        }
    }


def service(path: str, repo: str = "home", **keys: Any) -> dict[str, Any]:
    return {
        "kind": "service",
        "repo": repo,
        "paths": [path],
        "version_from": "git",
        "cited": [cite(path + "/app.py", repo=repo)],
        **keys,
    }


def _agent_version(d: dict[str, Any]) -> None:
    d["app"]["versions"] = {
        "prompt": {"from": "setup", "files": ["prompts/system.md"], "read": "hash"}
    }


def _prompt_read(d: dict[str, Any]) -> None:
    d["system-prompt"] = {
        "kind": "prompt",
        "repo": "home",
        "version_from": "setup",
        "files": ["prompts/system.md"],
        "read": "hash",
        "cited": [cite("agent/main.py", 4)],
    }
    d["app"]["reads"] = ["system-prompt"]


def _prompt_alone(d: dict[str, Any]) -> None:
    d["judge-prompt"] = {
        "kind": "prompt",
        "repo": "home",
        "version_from": "setup",
        "files": ["prompts/judge.md"],
        "read": "hash",
        "cited": [cite("eval/judge.py")],
    }


def _shared_used(d: dict[str, Any]) -> None:
    d["money"] = {
        "kind": "shared",
        "form": "path",
        "repo": "home",
        "paths": ["libs/money"],
        "cited": [cite("pyproject.toml", 3)],
    }
    d["app"]["uses"] = ["money"]


def _shared_of_shared(d: dict[str, Any]) -> None:
    _shared_used(d)
    d["kernel"] = {
        "kind": "shared",
        "form": "path",
        "repo": "home",
        "paths": ["libs/kernel"],
        "cited": [cite("libs/money/pyproject.toml", 2)],
    }
    d["money"]["uses"] = ["kernel"]


def _called_by_core(d: dict[str, Any]) -> None:
    d["billing"] = service("svc/billing", core=True, tools=["bill"], calls=["ledger"])
    d["ledger"] = service("svc/ledger")


def _only_called(d: dict[str, Any]) -> None:
    d["pricing"] = service("svc/pricing")
    d["app"]["calls"] = ["pricing"]


def _pinned_release(d: dict[str, Any]) -> None:
    d["auth"] = {
        "kind": "shared",
        "form": "path",
        "repo": "home",
        "paths": ["libs/auth"],
        "cited": [cite("agent/uv.lock", 3)],
    }
    d["app"]["uses_release"] = ["auth"]
    d["app"]["cites"] = {"auth": {"dependent": [cite("agent/uv.lock", 3)]}}


def _prompt_no_repo(d: dict[str, Any]) -> None:
    d["loose"] = {
        "kind": "prompt",
        "version_from": "setup",
        "files": ["prompts/loose.md"],
        "read": "hash",
        "cited": [cite("agent/main.py", 6)],
    }
    d["app"]["reads"] = ["loose"]


ROWS: dict[str, tuple[Callable[[dict[str, Any]], None], tuple[str, ...]]] = {
    "core-the-agent-s-paths": (lambda d: None, ("agent",)),
    "core-a-version-file-the-agent-declares": (_agent_version, ("agent", "prompts/system.md")),
    "core-a-service-marked-core": (
        lambda d: d.update(billing=service("svc/billing", core=True, tools=["bill"])),
        ("agent", "svc/billing"),
    ),
    "core-a-harness-service": (
        lambda d: d.update(customer=service("harness/customer", role="harness", tools=["sim"])),
        ("agent", "harness/customer"),
    ),
    "core-the-file-of-a-prompt-the-agent-reads": (_prompt_read, ("agent", "prompts/system.md")),
    "core-the-file-of-a-prompt-nothing-joins-to-the-agent": (
        _prompt_alone,
        ("agent", "prompts/judge.md"),
    ),
    "core-a-shared-node-the-agent-uses": (_shared_used, ("agent", "libs/money")),
    "core-a-shared-node-that-shared-node-uses": (
        _shared_of_shared,
        ("agent", "libs/kernel", "libs/money"),
    ),
    "core-a-service-a-core-service-calls": (
        _called_by_core,
        ("agent", "svc/billing", "svc/ledger"),
    ),
    "not-a-service-marked-not-core": (
        lambda d: d.update(reports=service("svc/reports", core=False, tools=["report"])),
        ("agent",),
    ),
    "not-a-service-the-agent-only-calls": (_only_called, ("agent",)),
    "not-a-shared-node-taken-by-a-pinned-release": (_pinned_release, ("agent",)),
    "not-a-core-service-in-another-repo": (
        lambda d: d.update(remote=service("svc/remote", repo="other", core=True, tools=["r"])),
        ("agent",),
    ),
    "not-a-prompt-with-no-repo": (_prompt_no_repo, ("agent",)),
}


def row_text(name: str) -> str:
    d = base()
    ROWS[name][0](d)
    return h.write("app", d, ["s1"])


@pytest.mark.parametrize("name", sorted(ROWS))
def test_lf1_14_each_part_is_core_or_not_as_written(name: str) -> None:
    text = row_text(name)
    assert h.reader(text) is None
    assert core_paths(text, None) == CorePaths("home", ROWS[name][1], False)
    assert core_paths(text, "home") == CorePaths("home", ROWS[name][1], False)


def test_lf1_14_a_core_service_in_another_repo_is_core_in_that_repo() -> None:
    assert core_paths(row_text("not-a-core-service-in-another-repo"), "other") == CorePaths(
        "other", ("svc/remote",), False
    )


def worked(example: str) -> str:
    return (h.FIXTURES / "map" / example / "declaration.toml").read_text()


@pytest.mark.parametrize(
    "example,repo,expect",
    [
        ("demo", None, ("cs-agents", (), True)),
        ("demo", "cs-agents", ("cs-agents", (), True)),
        ("demo", "pricing-service", ("pricing-service", (), False)),
        ("demo", "booking-service", ("booking-service", (), False)),
        ("platform", None, ("platform", ("services/flow", "uv.lock"), False)),
        ("platform", "platform", ("platform", ("services/flow", "uv.lock"), False)),
        ("platform", "orders-service", ("orders-service", (), False)),
        ("platform", "auth-lib", ("auth-lib", (), False)),
    ],
)
def test_lf1_14_the_worked_maps_give_their_core_paths(
    example: str, repo: str | None, expect: tuple[Any, ...]
) -> None:
    assert core_paths(worked(example), repo) == CorePaths(*expect)


# --- LF1.15 ---------------------------------------------------------------------------------------


def _agent_no_paths(d: dict[str, Any]) -> None:
    d["app"].pop("paths")


def _agent_empty_paths(d: dict[str, Any]) -> None:
    d["app"]["paths"] = []


def _core_service_no_paths(d: dict[str, Any]) -> None:
    d["billing"] = service("x", core=True, tools=["bill"])
    d["billing"].pop("paths")


def _job_no_paths(d: dict[str, Any]) -> None:
    d["billing"] = service("svc/billing", core=True, tools=["bill"])
    d["sync"] = {
        "kind": "job",
        "repo": "home",
        "version_from": "git",
        "writes": ["billing"],
        "cited": [cite("jobs/sync.py")],
    }


def _shared_no_paths(d: dict[str, Any]) -> None:
    d["vendored"] = {
        "kind": "shared",
        "form": "path",
        "repo": "home",
        "cited": [cite("pyproject.toml", 9)],
    }
    d["app"]["uses"] = ["vendored"]


@pytest.mark.parametrize(
    "edit",
    [_agent_no_paths, _agent_empty_paths, _core_service_no_paths, _job_no_paths, _shared_no_paths],
    ids=[
        "agent-no-paths",
        "agent-empty-paths",
        "core-service-no-paths",
        "job-no-paths-reaching-core",
        "shared-no-paths-used",
    ],
)
def test_lf1_15_a_code_node_of_the_repo_that_reaches_core_with_no_paths_makes_the_repo_whole(
    edit: Callable[[dict[str, Any]], None],
) -> None:
    d = base()
    edit(d)
    text = h.write("app", d, ["s1"])
    assert h.reader(text) is None
    assert core_paths(text, None) == CorePaths("home", (), True)


def test_lf1_15_a_code_node_with_no_paths_that_does_not_reach_core_or_is_in_another_repo_does_not() -> (
    None
):
    d = base()
    d["reports"] = service("x", tools=["report"])
    d["reports"].pop("paths")
    d["remote"] = service("x", repo="other", core=True, tools=["r"])
    d["remote"].pop("paths")
    text = h.write("app", d, [])
    assert core_paths(text, None) == CorePaths("home", ("agent",), False)
    assert core_paths(text, "other") == CorePaths("other", (), True)


@pytest.mark.parametrize("repo", [None, "home", "elsewhere"])
def test_lf1_15_a_file_with_no_agent_table_is_whole_whatever_the_repo_and_gives_the_repo_back(
    repo: str | None,
) -> None:
    d = base()
    d.pop("app")
    d["billing"] = service("svc/billing", core=True, tools=["bill"])
    for text in (h.write("app", d, ["s1"]), h.write("app", {}, [])):
        assert h.reader(text) is None
        assert core_paths(text, repo) == CorePaths(repo, (), True)


def test_lf1_15_whole_always_comes_with_no_paths() -> None:
    for text in loaded_with_agent():
        for repo in [None, *h.repos_named(text)]:
            got = core_paths(text, repo)
            assert not got.whole or got.paths == ()


# --- LF1.16 ---------------------------------------------------------------------------------------


def test_lf1_16_no_repo_means_the_agent_table_s_repo() -> None:
    for text in loaded_with_agent():
        agent_repo = next(
            t["repo"] for t in tomllib.loads(text)["depends"].values() if t.get("kind") == "agent"
        )
        got = core_paths(text, None)
        assert got == core_paths(text, agent_repo)
        assert got.repo == agent_repo


def test_lf1_16_a_repo_no_table_names_has_no_core_paths() -> None:
    assert core_paths(worked("platform"), "nowhere") == CorePaths("nowhere", (), False)


@pytest.mark.parametrize("repo", [5, b"home", ["home"], 1.0, True])
def test_lf1_16_a_repo_that_is_neither_a_text_nor_none_raises_type_error(repo: Any) -> None:
    with pytest.raises(TypeError):
        h.MAP().core_paths(worked("platform"), repo=repo)


@pytest.mark.parametrize("repo", ["Home", "", "two words", "a/b", "x" * 65, "-lead", "café"])
def test_lf1_16_a_repo_that_breaks_the_name_rule_raises_value_error(repo: str) -> None:
    with pytest.raises(ValueError) as refused:
        h.MAP().core_paths(worked("platform"), repo=repo)
    assert not isinstance(refused.value, h.MAP().InvalidMap)


@pytest.mark.parametrize(
    "text", [None, 1, bytearray(b"[system]"), memoryview(b"[system]"), ["[system]"]]
)
def test_lf1_16_a_text_that_is_neither_a_text_nor_bytes_raises_type_error(text: Any) -> None:
    with pytest.raises(TypeError):
        h.MAP().core_paths(text, repo=None)


def test_lf1_16_bytes_give_what_the_text_gives() -> None:
    for text in loaded_with_agent()[:60]:
        assert core_paths(text.encode("utf-8"), None) == core_paths(text, None)


# --- LF1.17 ---------------------------------------------------------------------------------------


def test_lf1_17_core_paths_refuses_exactly_what_the_reader_refuses_with_the_one_sentence() -> None:
    texts = h.fixed_texts() + h.corpus_texts(SEEDS)
    refused = loaded = 0
    for text in texts:
        problem = h.MAP().check_setup(text)
        if problem:
            with pytest.raises(h.MAP().InvalidMap) as raised:
                core_paths(text, None)
            assert type(raised.value) is h.MAP().InvalidMap
            assert str(raised.value) == problem[0].sentence
            refused += 1
        else:
            for repo in [None, *h.repos_named(text)]:
                core_paths(text, repo)
            loaded += 1
    assert refused > 7000 and loaded > 800


@pytest.mark.parametrize(
    "data",
    [b"this is [ not toml", b"\xff\xfe", b'[system]\nlabel = "x"\n'],
    ids=["not-toml", "not-utf-8", "no-name"],
)
def test_lf1_17_a_file_the_parse_refuses_is_the_map_s_error_with_the_reader_s_words(
    data: bytes,
) -> None:
    error = h.reader(data)
    assert error is not None
    with pytest.raises(h.MAP().InvalidMap) as raised:
        core_paths(data, "home")
    assert str(raised.value) == str(error)


# --- LF1.18 ---------------------------------------------------------------------------------------


def test_lf1_18_core_paths_is_frozen_built_with_keywords_only_compared_by_value_and_hashable() -> (
    None
):
    got = CorePaths("home", ("agent", "libs/money"), False)
    assert [f.name for f in dataclasses.fields(got)] == ["repo", "paths", "whole"]
    again = CorePaths("home", ("agent", "libs/money"), False)
    assert got == again and hash(got) == hash(again) and len({got, again}) == 1
    assert got != CorePaths("home", ("agent",), False)
    with pytest.raises(dataclasses.FrozenInstanceError):
        got.whole = True
    with pytest.raises(TypeError):
        h.MAP().CorePaths("home", ("agent",), False)
    with pytest.raises((TypeError, h.MAP().InvalidMap)):
        h.MAP().CorePaths(repo="home", paths=("agent",))


@pytest.mark.parametrize(
    "changed",
    [
        {"repo": "Home"},
        {"repo": ""},
        {"repo": 5},
        {"repo": "two words"},
        {"paths": ("",)},
        {"paths": ("/abs",)},
        {"paths": ("../up",)},
        {"paths": ("a/../b",)},
        {"paths": (5,)},
        {"paths": ("b", "a")},
        {"paths": ("a", "a")},
        {"whole": True},
        {"whole": 1},
        {"whole": None},
    ],
    ids=lambda c: next(iter(c)) + "=" + repr(next(iter(c.values())))[:12],
)
def test_lf1_18_the_constructor_refuses_a_bad_repo_a_bad_path_unsorted_or_repeated_paths_and_whole_with_paths(
    changed: dict[str, Any],
) -> None:
    fields = {"repo": "home", "paths": ("a", "b"), "whole": False}
    with pytest.raises(h.MAP().InvalidMap):
        h.MAP().CorePaths(**{**fields, **changed})


@pytest.mark.parametrize(
    "fields",
    [
        {"repo": None, "paths": (), "whole": True},
        {"repo": "home", "paths": (), "whole": False},
        {"repo": "a.b_c-1", "paths": ("a", "a/b", "b"), "whole": False},
    ],
)
def test_lf1_18_the_constructor_takes_good_values(fields: dict[str, Any]) -> None:
    h.MAP().CorePaths(**fields)


def test_lf1_18_every_result_is_sorted_each_path_once_relative_and_not_empty() -> None:
    for text in loaded_with_agent():
        for repo in [None, *h.repos_named(text)]:
            paths = core_paths(text, repo).paths
            assert isinstance(paths, tuple) and list(paths) == sorted(set(paths))
            assert all(p and not p.startswith("/") and ".." not in p.split("/") for p in paths)


def test_lf1_18_the_same_file_in_another_order_gives_the_same_result() -> None:
    for index, text in enumerate(loaded_with_agent()):
        for seed in (index, index + 1000):
            other = h.reorder(text, seed)
            for repo in [None, *h.repos_named(text)]:
                assert core_paths(other, repo) == core_paths(text, repo)


@pytest.mark.parametrize("name", sorted(ROWS))
def test_lf1_18_the_rows_give_the_same_result_with_their_tables_written_backwards(
    name: str,
) -> None:
    d = base()
    ROWS[name][0](d)
    backwards = {k: dict(reversed(list(v.items()))) for k, v in reversed(list(d.items()))}
    assert core_paths(h.write("app", backwards, ["s1"]), None) == CorePaths(
        "home", ROWS[name][1], False
    )
