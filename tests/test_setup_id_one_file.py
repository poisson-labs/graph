"""A version read with `read = "id"` is one file's text: more than one file is refused by the
setup file's reader and by the setup source, for a table's own version and for an entry of
`versions`. Files are counted once their paths are in one form."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from typing import Any

import pytest

import poisson_graph.map as sysmap
from poisson_graph.git._registry import Refusal
from poisson_graph.setup import SetupSource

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

TWO_FILES = ["conf/index-id.txt", "conf/build-id.txt"]
ONE_FILE_TWO_WAYS = ["conf/index-id.txt", "./conf//index-id.txt"]


def _lines(files: list[str], read: str, key: str | None = None) -> str:
    lines = [f"files = {files!r}".replace("'", '"'), f'read = "{read}"']
    if key is not None:
        lines.append(f'key = "{key}"')
    return "\n".join(lines) + "\n"


def _own(files: list[str], read: str = "id", key: str | None = None) -> str:
    """The prompt's own version, read by setup."""
    return _HEAD + _lines(files, read, key)


def _in_versions(files: list[str], read: str = "id", key: str | None = None) -> str:
    """The same settings on an entry of `versions`: the agent's prompt, read by setup."""
    own = _HEAD + 'files = ["prompts/greeting.md"]\nread = "hash"\n'
    return own + '\n[depends.bot.versions.prompt]\nfrom = "setup"\n' + _lines(files, read, key)


def _source(files: list[str], read: str = "id", key: str | None = None) -> str | None:
    """The setup source's refusal of such a declared entry, when it is built, or None."""
    declared: dict[str, Any] = {"service": "greeting", "kind": "prompt", "files": files}
    declared["read"] = read
    if key is not None:
        declared["key"] = key
    repo = {"name": "app", "path": "/nowhere", "fetch": None, "watch": [], "services": [],
            "declared": [declared]}  # fmt: skip
    try:
        SetupSource(repos=[repo])
    except Refusal as refusal:
        return str(refusal)
    return None


# --- refused -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "files", [TWO_FILES, ["conf/a.json", "conf/b.json"], ["a.md", "b.md", "c.md"]]
)
def test_the_setup_file_reader_refuses_read_id_with_two_files_for_a_tables_own_version(
    files: list[str],
) -> None:
    (problem,) = sysmap.check_setup(_own(files))
    assert (problem.reason, problem.table, problem.key) == ("depends", "greeting", "files")


@pytest.mark.parametrize("files", [TWO_FILES, ["conf/a.json", "conf/b.json"]])
def test_the_setup_file_reader_refuses_read_id_with_two_files_for_an_entry_of_versions(
    files: list[str],
) -> None:
    (problem,) = sysmap.check_setup(_in_versions(files))
    assert (problem.reason, problem.table, problem.key) == ("depends", "bot", "versions")


def _built(text: str) -> Any:
    return sysmap.from_setup(
        system="bot",
        environment="production",
        depends=tomllib.loads(text)["depends"],
        scenarios=[],
        granted=["app"],
        as_of=datetime(2026, 11, 13, 10, 0, tzinfo=UTC),
    )


@pytest.mark.parametrize("make", [_own, _in_versions])
def test_from_setup_refuses_read_id_with_two_files(make: Any) -> None:
    with pytest.raises(sysmap.InvalidMap, match="read = id reads one file's text"):
        _built(make(TWO_FILES))


@pytest.mark.parametrize("make", [_own, _in_versions])
def test_from_setup_keeps_one_file_written_two_ways_once(make: Any) -> None:
    m = _built(make(ONE_FILE_TWO_WAYS))
    files = {v.files for node in m.nodes for v in node.versions if v.change_kind == "prompt"}
    assert ("conf/index-id.txt",) in files


def test_the_setup_source_refuses_read_id_with_two_files_and_names_the_entry() -> None:
    said = _source(TWO_FILES)
    assert said is not None
    assert said.startswith("repo app: the declared entry of greeting has read = id")


@pytest.mark.parametrize("make", [_own, _in_versions])
def test_the_refusal_shows_no_path(make: Any) -> None:
    (problem,) = sysmap.check_setup(make(TWO_FILES))
    said = _source(TWO_FILES)
    assert said is not None
    for path in TWO_FILES:
        for text in (problem.sentence, said):
            assert path not in text
            assert path.rsplit("/", 1)[-1] not in text


def test_both_readers_say_what_to_write_instead() -> None:
    (problem,) = sysmap.check_setup(_own(TWO_FILES))
    said = _source(TWO_FILES)
    assert said is not None
    for text in (problem.sentence, said):
        assert "read = hash" in text


def test_a_key_with_two_files_keeps_its_own_sentence() -> None:
    (problem,) = sysmap.check_setup(_own(["conf/a.json", "conf/b.json"], key="prompt.id"))
    assert problem.sentence.endswith("a key is read from one file, and files names more than one")
    assert problem.key == "key"
    said = _source(["conf/a.json", "conf/b.json"], key="prompt.id")
    assert said == "repo app: the declared entry of greeting has a key and more than one file"


# --- taken ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("make", [_own, _in_versions])
def test_one_file_written_two_ways_is_one_file_to_both_readers(make: Any) -> None:
    assert sysmap.check_setup(make(ONE_FILE_TWO_WAYS)) == ()
    assert _source(ONE_FILE_TWO_WAYS) is None


@pytest.mark.parametrize(
    "files", [["conf/index-id.txt"], ["prompts/greeting.md"], ["conf/ids.json"], ["ids"]]
)
def test_read_id_with_one_file_of_any_kind_is_taken(files: list[str]) -> None:
    for make in (_own, _in_versions):
        assert sysmap.check_setup(make(files)) == ()
    assert _source(files) is None


@pytest.mark.parametrize("files", [TWO_FILES, ["a.md", "b.md", "c.md"]])
def test_read_hash_with_several_files_is_taken(files: list[str]) -> None:
    for make in (_own, _in_versions):
        assert sysmap.check_setup(make(files, read="hash")) == ()
    assert _source(files, read="hash") is None


def test_read_id_with_a_key_in_one_file_is_taken() -> None:
    for make in (_own, _in_versions):
        assert sysmap.check_setup(make(["conf/ids.json"], key="prompt.id")) == ()
    assert _source(["conf/ids.json"], key="prompt.id") is None
