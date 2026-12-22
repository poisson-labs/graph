"""How a setup file's `[depends]` tables are read: the `key` settings the setup source would
refuse, two tool names that give one node, and a path written in more than one way."""

from __future__ import annotations

import dataclasses
import hashlib
import tomllib
from datetime import UTC, datetime
from typing import Any

import pytest

import poisson_graph.map as sysmap
from poisson_graph._map_setup import covers
from poisson_graph.git._branch import touched
from poisson_graph.git._registry import Refusal, Service, under
from poisson_graph.setup import SetupSource

T1 = datetime(2026, 11, 13, 10, 0, tzinfo=UTC)


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the check and the setup source ---------------------------------------------------------------

_HEAD = """
[system]
name = "bot"

[depends.bot]
kind = "agent"
cited = ["app:agent/main.py:1"]
repo = "app"
paths = ["agent"]
version_from = "git"
reads = ["greeting"]

[depends.greeting]
kind = "prompt"
cited = ["app:prompts/greeting.md:1"]
repo = "app"
version_from = "setup"
"""

COMBINATIONS: dict[str, dict[str, Any]] = {
    "key-with-read-hash": {"files": ["conf/ids.json"], "read": "hash", "key": "prompt.id"},
    "key-with-two-files": {
        "files": ["conf/a.json", "conf/b.json"],
        "read": "id",
        "key": "prompt.id",
    },
    "key-in-a-txt-file": {"files": ["conf/id.txt"], "read": "id", "key": "prompt.id"},
    "id-no-key-two-files": {"files": ["conf/a.json", "conf/b.json"], "read": "id"},
    "id-no-key-txt-file": {"files": ["conf/id.txt"], "read": "id"},
    # the controls: what both take
    "hash-one-file": {"files": ["prompts/greeting.md"], "read": "hash"},
    "hash-two-files": {"files": ["prompts/a.md", "prompts/b.md"], "read": "hash"},
    "id-key-one-json": {"files": ["conf/ids.json"], "read": "id", "key": "prompt.id"},
    "id-key-one-toml": {"files": ["conf/ids.toml"], "read": "id", "key": "prompt.id"},
}
REFUSED = ("key-in-a-txt-file", "key-with-read-hash", "key-with-two-files")
#: an id is one file's text: refused by both, with no key to name
REFUSED_WITHOUT_A_KEY = ("id-no-key-two-files",)


def _lines(entry: dict[str, Any]) -> str:
    lines = [f"files = {entry['files']!r}".replace("'", '"'), f'read = "{entry["read"]}"']
    if "key" in entry:
        lines.append(f'key = "{entry["key"]}"')
    return "\n".join(lines) + "\n"


def _toml(entry: dict[str, Any]) -> str:
    return _HEAD + _lines(entry)


def _toml_in_versions(entry: dict[str, Any]) -> str:
    """The same settings on an entry of `versions`: the agent's prompt, read by setup."""
    own = _HEAD + 'files = ["prompts/greeting.md"]\nread = "hash"\n'
    return own + '\n[depends.bot.versions.prompt]\nfrom = "setup"\n' + _lines(entry)


def _source_takes(entry: dict[str, Any]) -> str | None:
    """The setup source's refusal of the declared entry the declaration gives, or None."""
    declared = {"service": "greeting", "kind": "prompt", **entry}
    repo = {"name": "app", "path": "/nowhere", "fetch": None, "watch": [], "services": [],
            "declared": [declared]}  # fmt: skip
    try:
        SetupSource(repos=[repo])
    except Refusal as refusal:
        return str(refusal)
    return None


@pytest.mark.parametrize("name", sorted(COMBINATIONS))
def test_check_setup_passes_only_what_the_setup_source_takes(name: str) -> None:
    entry = COMBINATIONS[name]
    refusal = _source_takes(entry)
    problems = sysmap.check_setup(_toml(entry))
    assert (problems == ()) == (refusal is None), (
        f"check_setup gave {problems!r} and the setup source said {refusal!r}"
    )
    assert (name in REFUSED + REFUSED_WITHOUT_A_KEY) == (refusal is not None)


@pytest.mark.parametrize("name", sorted(COMBINATIONS))
def test_a_versions_entry_passes_only_what_the_setup_source_takes(name: str) -> None:
    entry = COMBINATIONS[name]
    problems = sysmap.check_setup(_toml_in_versions(entry))
    assert (problems == ()) == (_source_takes(entry) is None), problems


@pytest.mark.parametrize("name", REFUSED)
def test_a_refused_key_setting_names_the_table_and_the_key(name: str) -> None:
    entry = COMBINATIONS[name]
    (own,) = sysmap.check_setup(_toml(entry))
    assert (own.reason, own.table, own.key) == ("depends", "greeting", "key")
    (further,) = sysmap.check_setup(_toml_in_versions(entry))
    assert (further.reason, further.table, further.key) == ("depends", "bot", "versions")
    for problem in (own, further):
        assert not any(path in problem.sentence for path in entry["files"])
        assert entry["key"] not in problem.sentence


def test_the_three_key_settings_are_told_apart() -> None:
    sentences = {sysmap.check_setup(_toml(COMBINATIONS[name]))[0].sentence for name in REFUSED}
    assert len(sentences) == 3


@pytest.mark.parametrize("name", ["id-no-key-txt-file"])
def test_setup_source_takes_read_id_without_a_key(name: str) -> None:
    assert _source_takes(COMBINATIONS[name]) is None
    assert sysmap.check_setup(_toml(COMBINATIONS[name])) == ()


def test_one_file_written_twice_beside_a_key_is_one_file() -> None:
    entry = {"files": ["conf/ids.json", "./conf//ids.json"], "read": "id", "key": "prompt.id"}
    assert sysmap.check_setup(_toml(entry)) == ()
    greeting = next(n for n in _built(_toml(entry)).nodes if n.id == "prompt:greeting")
    assert greeting.versions[0].files == ("conf/ids.json",)


# --- paths written in more than one way -----------------------------------------------------------

_PATHS = """
[system]
name = "bot"

[depends.bot]
kind = "agent"
cited = ["app:agent/main.py:1"]
repo = "app"
paths = {paths}
version_from = "git"
"""

#: Each accepted way of writing a path, and the one form it is kept in.
CORRECTED = {
    "plain": ("agent", "agent"),
    "trailing-slash": ("agent/", "agent"),
    "dot-slash": ("./agent", "agent"),
    "double-slash": ("agent//tools", "agent/tools"),
    "double-slash-at-the-end": ("agent//", "agent"),
    "dot-part": ("agent/./tools", "agent/tools"),
    "all-at-once": (".//agent/.//tools/./", "agent/tools"),
}
#: What is refused: a backslash, and a path that names nothing once its `.` parts are gone.
REFUSED_FORMS = {
    "backslash": "zq-agent\\zq-tools",
    "backslash-at-the-end": "zq-agent\\",
    "dot": ".",
    "dot-slash-alone": "./",
    "dots-and-slashes": ".//./",
}
#: What was refused before, and still is, with the sentence it had.
STILL_REFUSED = ["/agent", "../agent", "agent/../x", "./../agent", ""]
TOUCHED = "agent/tools/search.py"


def _paths_file(*paths: str) -> str:
    return _PATHS.format(paths="[" + ", ".join(f"'{p}'" for p in paths) + "]")


def _built(text: str) -> Any:
    parsed = tomllib.loads(text)
    return sysmap.from_setup(
        system="bot",
        environment="production",
        depends=parsed["depends"],
        scenarios=[],
        granted=["app"],
        as_of=T1,
    )


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("./agent", "agent"),
        ("agent/", "agent"),
        ("agent//", "agent"),
        ("a/./b", "a/b"),
        ("a//b", "a/b"),
        ("a/b", "a/b"),
        (".a/b.", ".a/b."),
        ("...", "..."),
        (".", None),
        ("./", None),
        ("a\\b", None),
    ],
)
def test_the_one_form_of_a_path(written: str, kept: str | None) -> None:
    from poisson_graph._map_setup import one_form

    assert one_form(written) == kept
    if kept is not None:
        assert one_form(kept) == kept


@pytest.mark.parametrize("form", sorted(CORRECTED))
def test_a_declared_path_in_any_accepted_form_covers_a_file_under_it(form: str) -> None:
    written, kept = CORRECTED[form]
    text = _paths_file(written)
    assert sysmap.check_setup(text) == ()
    m = _built(text)
    assert next(n for n in m.nodes if n.kind == "agent").paths == (kept,)
    touch = sysmap.PathTouch(repo="app", paths=(TOUCHED,), renamed_from=(), whole=False)
    items, unmatched = sysmap.changed_from_paths(m, touches=[touch], services=[])
    assert unmatched == () and [i.name for i in items] == ["bot"], (
        f"paths = [{written!r}] loads, and a file under it matches no node: {unmatched}"
    )


@pytest.mark.parametrize("form", sorted(CORRECTED))
def test_core_paths_gives_a_path_the_registry_rule_matches(form: str) -> None:
    written, kept = CORRECTED[form]
    core = sysmap.core_paths(_paths_file(written), repo=None)
    assert core.paths == (kept,)
    assert under(TOUCHED, core.paths), f"core paths {core.paths} do not hold {TOUCHED}"


@pytest.mark.parametrize("form", sorted(REFUSED_FORMS))
def test_a_backslash_and_a_path_that_names_nothing_are_refused(form: str) -> None:
    written = REFUSED_FORMS[form]
    (problem,) = sysmap.check_setup(_paths_file(written))
    assert (problem.reason, problem.table, problem.key) == ("depends", "bot", "paths")
    assert "zq-" not in problem.sentence and "\\" not in problem.sentence
    assert "./" not in problem.sentence
    with pytest.raises(sysmap.InvalidMap) as raised:
        sysmap.core_paths(_paths_file(written), repo=None)
    assert str(raised.value) == problem.sentence


@pytest.mark.parametrize("form", sorted(REFUSED_FORMS))
def test_a_refused_form_is_refused_in_files_and_in_a_citation(form: str) -> None:
    written = REFUSED_FORMS[form]
    in_files = _HEAD + f"files = ['{written}']\nread = \"hash\"\n"
    (problem,) = sysmap.check_setup(in_files)
    assert (problem.reason, problem.table, problem.key) == ("depends", "greeting", "files")
    assert "zq-" not in problem.sentence and "\\" not in problem.sentence
    cited = _paths_file("agent").replace('"app:agent/main.py:1"', f"'app:{written}:1'")
    (problem,) = sysmap.check_setup(cited)
    assert (problem.reason, problem.table, problem.key) == ("depends", "bot", "cited")
    assert "zq-" not in problem.sentence and "\\" not in problem.sentence


@pytest.mark.parametrize("written", STILL_REFUSED)
def test_an_absolute_path_and_a_dot_dot_part_are_refused_as_before(written: str) -> None:
    (problem,) = sysmap.check_setup(_paths_file(written))
    assert problem.sentence == (
        "[depends.bot], paths: the first entry of paths is not a relative path with no .. part"
    )


def test_core_paths_gives_one_directory_once() -> None:
    core = sysmap.core_paths(_paths_file("agent", "agent/"), repo=None)
    assert core.paths == ("agent",), "one directory is listed twice"


def test_one_folder_written_three_ways_is_one_entry() -> None:
    text = _paths_file("./agent", "agent/", "agent//", "tools/./x", "tools//x", "agent")
    assert sysmap.core_paths(text, repo=None).paths == ("agent", "tools/x")
    assert next(n for n in _built(text).nodes if n.kind == "agent").paths == ("agent", "tools/x")


def test_watched_paths_gives_one_directory_once() -> None:
    watched = sysmap.watched_paths(_built(_paths_file("agent", "agent/")))
    assert watched[0].paths == ("agent",)


def test_paths_already_in_one_form_give_the_same_map() -> None:
    one = _built(_paths_file("agent", "tools/x"))
    other = _built(_paths_file("./agent/", "tools//x"))
    assert sysmap.to_json(one) == sysmap.to_json(other)
    assert next(n for n in one.nodes if n.kind == "agent").paths == ("agent", "tools/x")


FILE_FORMS = [
    "./prompts/greeting.md",
    "prompts//greeting.md",
    "prompts/greeting.md/",
    "prompts/./greeting.md",
    "prompts/greeting.md//",
]


@pytest.mark.parametrize("written", FILE_FORMS)
def test_a_version_file_in_any_accepted_form_is_matched_by_its_path(written: str) -> None:
    text = _toml({"files": [written], "read": "hash"})
    assert sysmap.check_setup(text) == ()
    m = _built(text)
    greeting = next(n for n in m.nodes if n.id == "prompt:greeting")
    assert greeting.versions[0].files == ("prompts/greeting.md",)
    touch = sysmap.PathTouch(
        repo="app", paths=("prompts/greeting.md",), renamed_from=(), whole=False
    )
    items, unmatched = sysmap.changed_from_paths(m, touches=[touch], services=[])
    assert "greeting" in [i.name for i in items], (
        f"files = [{written!r}] loads and is never matched"
    )


@pytest.mark.parametrize("written", FILE_FORMS)
def test_a_file_of_a_versions_entry_is_kept_in_one_form(written: str) -> None:
    m = _built(_toml_in_versions({"files": [written], "read": "hash"}))
    agent = next(n for n in m.nodes if n.kind == "agent")
    prompt = next(v for v in agent.versions if v.change_kind == "prompt")
    assert prompt.files == ("prompts/greeting.md",)


def _cited_file(written: str) -> str:
    return (
        _paths_file("agent")
        .replace("app:agent/main.py:1", f"app:{written}:1")
        .replace(
            'version_from = "git"',
            'version_from = "git"\ncalls = ["api"]\n\n[depends.api]\nkind = "service"\n'
            'cited = ["app:api/server.py:1"]\nversion_from = "git"',
        )
    )


@pytest.mark.parametrize(
    "written",
    ["./agent/main.py", "agent//main.py", "agent/main.py/", "agent/./main.py", "agent/main.py//"],
)
def test_a_citation_in_any_accepted_form_goes_stale_when_its_file_is_touched(written: str) -> None:
    text = _cited_file(written)
    assert sysmap.check_setup(text) == ()
    m = _built(text)
    cited = {c.path for e in m.edges for o in e.origins for c in o.cited}
    assert cited == {"agent/main.py"}
    later = T1.replace(year=2027)
    after = sysmap.mark_stale(m, touched={"app": [("agent/main.py", later)]}, changed_at={})
    assert any(e.stale for e in after.edges), "the cited file was touched and no edge is stale"


def test_one_citation_written_two_ways_is_cited_once() -> None:
    text = _cited_file("agent/main.py").replace(
        'cited = ["app:agent/main.py:1"]',
        'cited = ["app:agent/main.py:1", "app:./agent//main.py:1"]',
    )
    m = _built(text)
    (edge,) = m.edges
    assert [(c.path, c.line) for c in edge.origins[0].cited] == [("agent/main.py", 1)]
    assert edge.origins[0].cited_count == 1


def test_the_objects_still_take_a_path_in_an_older_form() -> None:
    # a map stored before paths were kept in one form holds them as written, and must still load
    m = _built(_toml({"files": ["prompts/greeting.md"], "read": "hash"}))
    agent = next(n for n in m.nodes if n.kind == "agent")
    assert dataclasses.replace(agent, paths=("./agent/", "agent//tools")).paths == (
        "./agent/",
        "agent//tools",
    )
    version = next(n for n in m.nodes if n.id == "prompt:greeting").versions[0]
    assert dataclasses.replace(version, files=("./prompts//greeting.md",)).files == (
        "./prompts//greeting.md",
    )
    assert sysmap.Citation(repo="app", path="./agent/main.py", line=1, end="dependent").path == (
        "./agent/main.py"
    )
    assert sysmap.CorePaths(repo="app", paths=("agent/",), whole=False).paths == ("agent/",)


# --- the registry's rule --------------------------------------------------------------------------


def test_the_two_cover_rules_agree_on_a_trailing_slash() -> None:
    assert covers("agent/", TOUCHED) is True
    assert under(TOUCHED, ["agent/"]) is True
    for declared in ("agent", "agent/", "agent//", "agen", "agent/tools/search.py", "tools"):
        for path in (TOUCHED, "agent", "agents/x.py", "tools/agent/x.py"):
            assert covers(declared, path) == under(path, [declared]), (declared, path)


def test_a_service_watched_under_a_path_with_a_trailing_slash_reports_its_deploy() -> None:
    service = Service(service="bot", paths=("agent/",), deploys="branch")
    assert touched(service, [TOUCHED]) is True
    assert touched(service, ["agents/other.py"]) is False
    assert touched(service, ["docs/readme.md", "agent"]) is True


# --- two tool names that give one node ------------------------------------------------------------


def _tools(*tools: str, second: tuple[str, ...] = ()) -> dict[str, Any]:
    depends: dict[str, Any] = {
        "api": {
            "kind": "service",
            "cited": ["app:api/server.py:1"],
            "version_from": "git",
            "tools": list(tools),
        }
    }
    if second:
        depends["rates"] = {
            "kind": "service",
            "cited": ["app:rates/server.py:1"],
            "version_from": "git",
            "tools": list(second),
        }
    return depends


def _from(depends: dict[str, Any], scenarios: tuple[str, ...] = ()) -> Any:
    return sysmap.from_setup(
        system="bot",
        environment="production",
        depends=depends,
        scenarios=list(scenarios),
        granted=[],
        as_of=T1,
    )


def test_two_tool_names_of_one_table_that_give_one_node_are_refused() -> None:
    with pytest.raises(sysmap.InvalidMap, match="two tool names"):
        _from(_tools("two words", sha("two words")))


def test_two_tool_names_of_two_tables_that_give_one_node_are_refused() -> None:
    with pytest.raises(sysmap.InvalidMap, match="two tool names"):
        _from(_tools("two words", second=(sha("two words"),)))


def test_two_scenario_ids_that_give_one_node_are_refused() -> None:
    with pytest.raises(sysmap.InvalidMap, match="two scenario ids"):
        _from(_tools("lookup"), scenarios=("two words", sha("two words")))


def test_one_tool_served_by_two_tables_is_one_node() -> None:
    # one name written in two tables, or twice in one, is one tool, and stays allowed
    m = _from(_tools("lookup", "lookup", second=("lookup",)))
    assert [n.id for n in m.nodes if n.kind == "tool"] == ["tool:lookup"]


def _tools_text(scenarios: str = "") -> str:
    return (
        '[system]\nname = "bot"\n\n[depends.api]\nkind = "service"\ncited = ["app:api/s.py:1"]\n'
        f'version_from = "git"\ntools = ["two words", "{sha("two words")}"]\n' + scenarios
    )


def test_check_setup_names_the_part_for_two_tool_names() -> None:
    (problem,) = sysmap.check_setup(_tools_text())
    assert (problem.reason, problem.table, problem.key) == ("depends", None, None)
    assert problem.sentence == "two scenario ids, or two tool names, give one node"


def test_two_tool_names_and_two_scenario_ids_at_once_are_a_refusal_of_the_scenarios() -> None:
    both = _tools_text(f'\n[[scenarios]]\nid = "a b"\n\n[[scenarios]]\nid = "{sha("a b")}"\n')
    (problem,) = sysmap.check_setup(both)
    assert (problem.reason, problem.table, problem.key) == ("scenarios", None, None)
    assert problem.sentence == "two scenario ids, or two tool names, give one node"
