"""A file in a folder whose name is not UTF-8, asked about by its path.

A file's name is bytes. Python holds each byte that is not UTF-8 as half of a surrogate pair, which
strict JSON cannot write, so the answer writes U+FFFD in its place, as it does for a path git
printed. The folders of the first tests are only named, never made: a files ask opens no file it is
given. The last test makes one and runs the command inside it. Linux takes such a name and macOS
refuses it, so that test is there on Linux only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

SETUP = """\
[system]
name = "bot"

[depends.bot]
kind = "agent"
repo = "app"
paths = ["agent"]
version_from = "git"
cited = ["app:agent/main.py:1"]
"""
#: What standard error holds after a files ask with a file on no node.
FILES_NOTE = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced\n"
#: A name as Python holds it, and as the answer writes it.
NAMES = {
    "one byte": ("caf\udce9", "caf\ufffd"),
    "two bytes": ("\udcff\udcfe-x", "\ufffd\ufffd-x"),
    "beside whole characters": ("é-日本語-\udce9-\U0001f600", "é-日本語-\ufffd-\U0001f600"),
    "UTF-8 throughout": ("é-日本語-\U0001f600-\ufffd", "é-日本語-\U0001f600-\ufffd"),
}


@pytest.fixture
def setup(tmp_path: Path) -> Path:
    """The setup file, at the top of a checkout of `app`."""
    path = b.checkout(tmp_path / "app") / "poisson.toml"
    path.write_text(SETUP, encoding="utf-8")
    return path


def _strict(text: str) -> Any:
    """The text's value, once every text in it is seen to hold whole characters only."""
    value = json.loads(text)
    json.dumps(value, ensure_ascii=False).encode("utf-8")
    return value


def _unmatched(answer: Any) -> tuple[str, ...]:
    """The answer's unmatched paths, its text read as strict JSON and read back whole."""
    text = b.D().to_json(answer)
    written = _strict(text)["walk"]["input"]
    assert b.D().from_json(text) == answer
    walk = answer.walk
    assert sysmap.from_json(sysmap.to_json(walk)) == walk
    paths: tuple[str, ...] = walk.input.unmatched_paths
    assert (written["unmatched_paths"], walk.input.unmatched_count) == (list(paths), len(paths))
    return paths


@pytest.mark.parametrize("name", NAMES)
def test_a_file_in_such_a_folder_is_written_in_whole_characters(name: str, setup: Path) -> None:
    held, written = NAMES[name]
    answer = b.ask(b.files(setup.parent / "docs" / held / "notes.md"), setup=setup)
    assert _unmatched(answer) == (f"app:docs/{written}/notes.md",)
    assert answer.asked.files == {"given": 1, "placed": 1, "unplaced": 0}


@pytest.mark.parametrize(
    ("held", "written"),
    [*NAMES.values(), ("\ud83d-x", "\ufffd-x")],
    ids=[*NAMES, "a half no file's name gives"],
)
def test_a_repo_and_a_path_given_from_python_are_written_in_whole_characters(
    held: str, written: str, setup: Path
) -> None:
    answer = b.ask(b.files(pairs=[("app", f"docs/{held}.md")]), setup=setup)
    assert _unmatched(answer) == (f"app:docs/{written}.md",)


def test_a_file_under_a_node_s_own_path_still_changes_that_node(setup: Path) -> None:
    agent = setup.parent / "agent"
    plain = b.ask(b.files(agent / "tools" / "x.py"), setup=setup)
    odd = b.ask(b.files(agent / "caf\udce9" / "x.py"), setup=setup)
    assert [entry.node for entry in odd.walk.changed] == ["agent:bot"]
    assert _unmatched(odd) == () and odd.walk == plain.walk


@pytest.mark.parametrize(
    ("folder", "changed"), [("caf\udce9", True), ("caf\udce8", False), ("caf\ufffd", False)]
)
def test_the_setup_file_is_known_by_its_own_name_not_by_the_one_written_for_it(
    folder: str, changed: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The setup file is in the first folder, and the names of all three are written the same."""
    from poisson_graph.downstream import _answer

    # Not every system can make the folder, so the one read of the setup file is stood in for.
    monkeypatch.setattr(
        _answer, "_read_setup", lambda path: _answer._parse_setup(SETUP.encode("utf-8"))
    )
    root = b.checkout(tmp_path / "app")
    answer = b.ask(
        b.files(root / folder / "poisson.toml"), setup=root / "caf\udce9" / "poisson.toml"
    )
    assert answer.walk.input.declaration_changed is changed
    assert _unmatched(answer) == ("app:caf\ufffd/poisson.toml",)


if sys.platform == "linux":

    @pytest.mark.parametrize("launcher", c.LAUNCHERS)
    def test_the_command_inside_such_a_folder_prints_strict_json_and_agrees_with_the_working_tree(
        launcher: str, tmp_path: Path
    ) -> None:
        root = tmp_path / "app"
        root.mkdir()
        (root / "poisson.toml").write_text(SETUP, encoding="utf-8")
        inside = os.path.join(os.fsencode(root), b"caf\xe9")
        os.mkdir(inside)
        with open(os.path.join(inside, b"notes.md"), "w", encoding="utf-8") as handle:
            handle.write("a note\n")
        subprocess.run(["git", "init", "-q"], cwd=root, env=c.clean_environment(), check=True)
        here = Path(os.fsdecode(inside))
        expected = ["app:caf\ufffd/notes.md"]

        def unmatched(*words: str) -> list[str]:
            note = FILES_NOTE if words[0] == "--file" else ""
            words = ("downstream", *words)
            plain = c.process(words, here, launcher=launcher)
            assert (plain.code, plain.err) == (0, note)
            answer = c.strict(plain.out.removesuffix("\n"))
            under = c.process(c.with_json(words), here, launcher=launcher)
            assert c.check_document("downstream", under)["answer"] == answer
            listed: list[str] = answer["walk"]["input"]["unmatched_paths"]
            return listed

        assert unmatched("--file", "notes.md") == expected
        assert unmatched("--working-tree") == [*expected, "app:poisson.toml"]
