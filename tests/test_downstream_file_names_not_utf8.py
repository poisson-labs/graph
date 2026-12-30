"""A file in a folder whose name is not UTF-8, asked about by its path.

A file's name is bytes. Python holds each byte that is not UTF-8 as half of a surrogate pair, which
strict JSON cannot write, so the answer writes U+FFFD in its place, as it does for a path git
printed. The folders of the first tests are only named, never made: a files ask opens no file it is
given. The last tests make one and run the command on it. Linux takes such a name and macOS
refuses it, so those tests are there on Linux only.

U+FFFD is a character a folder's name can really hold. So a path is placed by the name it has, and
the name it is written as places it nowhere.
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
from tests.support.dwn1_kit import repos as r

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


# --- a node whose own path holds U+FFFD ------------------------------------------------------------

#: A service in the folder `caf\ufffd`, a prompt that is one file of `docs`, and the agent.
SHOWN = (
    SETUP
    + """
[depends.pay]
kind = "service"
repo = "app"
paths = ["caf\ufffd"]
tools = ["charge"]
version_from = "git"
cited = ["app:agent/main.py:1"]

[depends.note]
kind = "prompt"
repo = "app"
files = ["docs/caf\ufffd.md"]
version_from = "setup"
read = "hash"
cited = ["app:agent/main.py:1"]
"""
)
#: A path as Python holds it, the node that holds it, and the path as it is written on no node.
PLACED: dict[str, tuple[str, str | None, str | None]] = {
    "a folder written like the service's": ("caf\udce9/p.py", None, "caf\ufffd/p.py"),
    "a folder of another byte": ("caf\udce8/p.py", None, "caf\ufffd/p.py"),
    "the service's own folder": ("caf\ufffd/p.py", "service:pay", None),
    "a name not UTF-8 in the service's own folder": ("caf\ufffd/\udce9.py", "service:pay", None),
    "a name not UTF-8 in a good folder": ("agent/caf\udce9.py", "agent:bot", None),
    "a file written like the prompt's": ("docs/caf\udce9.md", None, "docs/caf\ufffd.md"),
    "the prompt's own file": ("docs/caf\ufffd.md", "prompt:note", None),
}


def _placed(answer: Any) -> tuple[list[str], tuple[str, ...]]:
    return [entry.node for entry in answer.walk.changed], _unmatched(answer)


def _expected(node: str | None, written: str | None) -> tuple[list[str], tuple[str, ...]]:
    return [] if node is None else [node], () if written is None else (f"app:{written}",)


@pytest.mark.parametrize("case", PLACED)
def test_a_file_is_placed_by_the_name_it_has(case: str, setup: Path) -> None:
    held, node, written = PLACED[case]
    setup.write_text(SHOWN, encoding="utf-8")
    by_file = b.ask(b.files(setup.parent / held), setup=setup)
    by_pair = b.ask(b.files(pairs=[("app", held)]), setup=setup)
    assert _placed(by_file) == _placed(by_pair) == _expected(node, written)


@pytest.mark.parametrize("case", PLACED)
def test_a_path_git_prints_is_placed_by_the_name_it_has(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file is in git's index and never on disk, so every system can hold it."""
    held, node, written = PLACED[case]
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    repo = world.build("app", [["write", "agent/main.py"], ["write", "poisson.toml", SHOWN]])
    repo.commit("base")
    repo.index_raw(os.fsencode(held).hex())
    repo.commit("head")
    setup = repo.root / "poisson.toml"
    tree = b.ask(b.tree(), setup=setup)
    pull = b.ask(b.pull(base=repo.id("base"), head=repo.id("head")), setup=setup)
    assert _placed(tree) == _placed(pull) == _expected(node, written)


def test_two_files_written_alike_are_one_path_on_no_node_and_the_service_s_own_still_lands(
    setup: Path,
) -> None:
    setup.write_text(SHOWN, encoding="utf-8")
    held = ["caf\udce9/p.py", "caf\udce8/p.py", "caf\ufffd/p.py"]
    answer = b.ask(b.files(*[setup.parent / path for path in held]), setup=setup)
    assert _placed(answer) == (["service:pay"], ("app:caf\ufffd/p.py",))
    assert answer.asked.files == {"given": 3, "placed": 3, "unplaced": 0}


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

    def test_a_real_file_written_like_a_service_s_folder_is_on_no_node(tmp_path: Path) -> None:
        """Both folders are on disk, one named by the bytes of U+FFFD and one by a lone byte. Each
        is asked about from inside it: a word of the command line has to be UTF-8 text."""
        root = tmp_path / "app"
        root.mkdir()
        env = c.clean_environment()
        (root / "poisson.toml").write_text(SHOWN, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)

        def answered(folder: bytes, *words: str) -> tuple[list[str], list[str]]:
            here = Path(os.fsdecode(os.path.join(os.fsencode(root), folder)))
            done = c.process(("downstream", *words), here)
            assert done.code in (0, 1), done.err
            walk = c.strict(done.out.removesuffix("\n"))["walk"]
            return [e["node"] for e in walk["changed"]], walk["input"]["unmatched_paths"]

        def made(folder: bytes) -> bytes:
            os.mkdir(os.path.join(os.fsencode(root), folder))
            path = os.path.join(os.fsencode(root), folder, b"p.py")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("x = 1\n")
            return folder

        shown = "app:caf\ufffd/p.py"
        other = made(b"caf\xe9")
        assert answered(other, "--file", "p.py") == ([], [shown])
        assert answered(other, "--working-tree") == ([], [shown, "app:poisson.toml"])
        own = made("caf\ufffd".encode())
        assert answered(own, "--file", "p.py") == (["service:pay"], [])
        assert answered(own, "--working-tree") == (["service:pay"], [shown, "app:poisson.toml"])
