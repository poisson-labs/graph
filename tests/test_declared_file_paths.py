"""A declared file's path in a registry is read in one form, as the setup file's reader keeps it:
one file written `conf/id.txt`, `./conf/id.txt` or `conf//id.txt` has one version."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from poisson_graph.git._registry import Refusal, read_registry
from poisson_graph.setup import SetupSource
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_cases import CREATED
from tests.own_git import Spec
from tests.own_helpers import at, decl, entry


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha_of_files(files: dict[str, bytes]) -> str:
    """The version of several files read by hash, written out here by hand."""
    joined = b"".join(
        path.encode() + b"\x00" + hashlib.sha256(data).digest()
        for path, data in sorted(files.items())
    )
    return sha(joined)


BEFORE = {
    "conf/id.txt": b"idx-480\n",
    "conf/other.txt": b"one\n",
    "conf/ids.json": json.dumps({"index": {"id": "idx-480"}}).encode(),
}
AFTER = {
    "conf/id.txt": b"idx-481\n",
    "conf/other.txt": b"one\n",
    "conf/ids.json": json.dumps({"index": {"id": "idx-481"}}).encode(),
}


def _versions(tmp_path: Path, declared: dict[str, Any]) -> list[tuple[str | None, str]]:
    """The `(before, after)` of each change of the declared node, in a real repo whose watched ref
    moves once."""
    r = og.Repo(tmp_path / "app")
    old, new = r.commits([Spec(BEFORE), Spec(AFTER, parent=0)])
    r.move(old, CREATED)
    r.move(new, at(1))
    return [
        (c.before, c.after) for c in oh.polled(oh.setup([entry(r, "app", declared=[declared])]))
    ]


#: Ways to write a path with a directory: the one form first.
WAYS = ("{d}/{f}", "./{d}/{f}", "{d}//{f}", "{d}/./{f}", ".//{d}/{f}/")


def _written(way: str, path: str) -> str:
    directory, name = path.split("/")
    return way.format(d=directory, f=name)


@pytest.mark.parametrize("way", WAYS)
def test_an_id_is_read_however_its_files_path_is_written(tmp_path: Path, way: str) -> None:
    declared = decl("kb", "index", [_written(way, "conf/id.txt")], read="id")
    assert _versions(tmp_path, declared) == [("idx-480", "idx-481")]


@pytest.mark.parametrize("way", WAYS)
def test_one_file_is_hashed_however_its_path_is_written(tmp_path: Path, way: str) -> None:
    declared = decl("kb", "config", [_written(way, "conf/id.txt")])
    assert _versions(tmp_path, declared) == [
        (sha(BEFORE["conf/id.txt"]), sha(AFTER["conf/id.txt"]))
    ]


@pytest.mark.parametrize("way", WAYS)
def test_several_files_are_hashed_under_their_paths_in_one_form(tmp_path: Path, way: str) -> None:
    names = ("conf/id.txt", "conf/other.txt")
    want = [tuple(sha_of_files({n: tree[n] for n in names}) for tree in (BEFORE, AFTER))]
    declared = decl("kb", "config", [_written(way, names[0]), names[1]])
    assert _versions(tmp_path, declared) == want


@pytest.mark.parametrize("way", WAYS)
def test_the_value_at_a_key_is_read_however_its_files_path_is_written(
    tmp_path: Path, way: str
) -> None:
    declared = decl("kb", "index", [_written(way, "conf/ids.json")], read="id", key="index.id")
    assert _versions(tmp_path, declared) == [("idx-480", "idx-481")]


@pytest.mark.parametrize("files", [["conf/id.txt", "./conf//id.txt"], ["./conf/id.txt"] * 2])
def test_one_file_written_two_ways_is_hashed_as_one_file(tmp_path: Path, files: list[str]) -> None:
    assert _versions(tmp_path, decl("kb", "config", files)) == [
        (sha(BEFORE["conf/id.txt"]), sha(AFTER["conf/id.txt"]))
    ]


def test_a_path_listed_twice_in_its_one_form_keeps_the_version_it_had(tmp_path: Path) -> None:
    # such an entry has always hashed the file twice, and that version is on record
    def twice(data: bytes) -> str:
        part = b"conf/id.txt\x00" + hashlib.sha256(data).digest()
        return sha(part + part)

    assert _versions(tmp_path, decl("kb", "config", ["conf/id.txt"] * 2)) == [
        (twice(BEFORE["conf/id.txt"]), twice(AFTER["conf/id.txt"]))
    ]


# --- the two readers ------------------------------------------------------------------------------

_SETUP = """
[system]
name = "bot"

[depends.bot]
kind = "agent"
cited = ["app:agent/main.py:1"]
repo = "app"
paths = ["agent"]
version_from = "git"
reads = ["kb"]

[depends.kb]
kind = "index"
cited = ["app:conf/ids.json:1"]
repo = "app"
version_from = "setup"
files = {files}
read = "id"
"""


@pytest.mark.parametrize(
    "files",
    [
        ["conf/ids.json", "./conf//ids.json"],
        ["./conf/ids.json", "conf/./ids.json", "conf/ids.json"],
        ["conf/ids.json", "conf/ids.json"],
        ["conf/ids.json/"],
    ],
)
def test_one_file_beside_a_key_is_taken_by_both_readers(tmp_path: Path, files: list[str]) -> None:
    setup_file = _SETUP.format(files=json.dumps(files)) + 'key = "index.id"\n'
    assert sysmap.check_setup(setup_file) == ()
    declared = decl("kb", "index", files, read="id", key="index.id")
    assert _versions(tmp_path, declared) == [("idx-480", "idx-481")]


def _refusal(declared: dict[str, Any]) -> str | None:
    try:
        SetupSource(repos=[entry("/nowhere", "app", declared=[declared])])
    except Refusal as refusal:
        return str(refusal)
    return None


def test_two_files_are_still_two_files_in_any_form() -> None:
    files = ["./conf/a.json", "conf//b.json"]
    assert _refusal(decl("kb", "index", files, read="id", key="index.id")) == (
        "repo app: the declared entry of kb has a key and more than one file"
    )
    said = _refusal(decl("kb", "index", files, read="id"))
    assert said is not None and "has read = id and more than one file" in said


# --- what the registry keeps ----------------------------------------------------------------------


def _kept(files: list[str]) -> tuple[str, ...]:
    declared = decl("kb", "config", files)
    (repo,) = read_registry([entry("/nowhere", "app", declared=[declared])])
    assert declared["files"] == files, "what was given is not changed"
    kept: tuple[str, ...] = repo.declared[0]["files"]
    return kept


@pytest.mark.parametrize(
    "files",
    [
        ["conf/id.txt"],
        ["z.txt", "a.txt", "m/n.txt"],
        ["conf/id.txt", "conf/id.txt"],
        [".github/x.yml", "a/.hidden", "a/b.", "..a/b", " a/b "],
        ["conf\\id.txt"],
    ],
)
def test_paths_already_in_one_form_are_kept_as_they_were_given(files: list[str]) -> None:
    assert _kept(files) == tuple(files)


def test_an_entry_that_names_nothing_is_kept_as_written_and_not_refused(tmp_path: Path) -> None:
    for path in (".", "./", ".//."):
        assert _kept([path]) == (path,)
        assert _refusal(decl("kb", "config", [path])) is None
    assert _versions(tmp_path, decl("kb", "config", ["."])) == []
