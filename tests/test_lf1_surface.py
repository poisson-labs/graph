"""The new public names, where they are and what they take (LF1.1, LF1.2), the changelog's entry
for them (LF1.25), and what does not move with them (LF1.26).

`tests/fixtures/lf1/surface.json` holds, for each public module, its names before these were
added (`before`) and the names each of three modules gains (`new`). Every other module gains
nothing.
"""

from __future__ import annotations

import importlib
import inspect
import json
import tomllib
import types
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest

from tests import lf1_helpers as h

ROOT = Path(__file__).resolve().parent.parent
SURFACE = json.loads((h.FIXTURES / "lf1" / "surface.json").read_text())
BEFORE: dict[str, list[str]] = SURFACE["before"]
NEW: dict[str, list[str]] = SURFACE["new"]
EVERY_NEW = sorted({n for names in NEW.values() for n in names})


def public_names(module: Any) -> list[str]:
    """A module's names that do not start with `_` and are not a module or a `__future__` feature."""
    return sorted(
        n
        for n in dir(module)
        if not n.startswith("_")
        and not isinstance(getattr(module, n), types.ModuleType)
        and type(getattr(module, n)).__name__ != "_Feature"
    )


# --- LF1.1 ----------------------------------------------------------------------------------------


def test_lf1_01_the_fixture_names_seven_new_names_in_three_modules() -> None:
    assert NEW == {
        "poisson_graph": ["is_identifier"],
        "poisson_graph.map": [
            "CorePaths",
            "SETUP_REASONS",
            "SetupProblem",
            "check_setup",
            "core_paths",
        ],
        "poisson_graph.setup": ["hash_files"],
    }
    assert len(EVERY_NEW) == 7
    assert sorted(BEFORE) == sorted(
        [
            "poisson_graph",
            "poisson_graph.map",
            "poisson_graph.setup",
            "poisson_graph.git",
            "poisson_graph.otel",
            "poisson_graph.downstream",
            "poisson_graph.sets",
            "poisson_graph.testing",
        ]
    )


@pytest.mark.parametrize("module", sorted(BEFORE))
def test_lf1_01_each_module_s_names_are_its_earlier_names_and_exactly_the_new_ones(
    module: str,
) -> None:
    loaded = importlib.import_module(module)
    assert sorted(loaded.__all__) == sorted(BEFORE[module] + NEW.get(module, []))
    assert len(loaded.__all__) == len(set(loaded.__all__))
    gained = sorted(set(loaded.__all__) - set(BEFORE[module]))
    assert gained == NEW.get(module, [])
    for name in loaded.__all__:
        assert hasattr(loaded, name), f"{module}.{name}"


@pytest.mark.parametrize("module", sorted(BEFORE))
def test_lf1_01_no_new_name_is_a_public_attribute_of_a_module_it_does_not_belong_to(
    module: str,
) -> None:
    importlib.import_module("poisson_graph.map")
    importlib.import_module("poisson_graph.setup")
    loaded = importlib.import_module(module)
    own = set(NEW.get(module, []))
    for name in EVERY_NEW:
        if name not in own:
            assert not hasattr(loaded, name), f"{name} is reachable from {module}"


@pytest.mark.parametrize("module", ["poisson_graph", "poisson_graph.setup"])
def test_lf1_01_the_public_attributes_of_the_top_level_and_the_setup_module_are_exactly_their_names(
    module: str,
) -> None:
    importlib.import_module("poisson_graph.map")
    loaded = importlib.import_module(module)
    assert public_names(loaded) == sorted(loaded.__all__)


def test_lf1_01_the_map_s_public_attributes_are_its_names() -> None:
    loaded = importlib.import_module("poisson_graph.map")
    assert public_names(loaded) == sorted(loaded.__all__)


def test_lf1_01_the_setup_module_s_private_names_stay_private() -> None:
    setup = h.SETUP()
    assert "ABSENT" not in setup.__all__ and "hashed" not in setup.__all__
    assert not hasattr(setup, "ABSENT") and not hasattr(setup, "hashed")
    assert hasattr(setup, "hash_files")


# --- LF1.2 ----------------------------------------------------------------------------------------

SIGNATURES = {
    ("poisson_graph", "is_identifier"): (["value"], []),
    ("poisson_graph.map", "check_setup"): (["text"], []),
    ("poisson_graph.map", "core_paths"): (["text"], ["repo"]),
    ("poisson_graph.setup", "hash_files"): (["files"], ["key"]),
}


@pytest.mark.parametrize("where", sorted(SIGNATURES), ids=lambda w: w[1])
def test_lf1_02_each_function_takes_its_first_argument_by_position_and_the_rest_by_keyword_with_no_default(
    where: tuple[str, str],
) -> None:
    module, name = where
    function = getattr(importlib.import_module(module), name)
    params = list(inspect.signature(function).parameters.values())
    positional, keyword = SIGNATURES[where]
    assert [p.name for p in params] == positional + keyword
    assert [p.kind for p in params[: len(positional)]] == [
        inspect.Parameter.POSITIONAL_OR_KEYWORD
    ] * len(positional)
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params[len(positional) :])
    assert all(p.default is inspect.Parameter.empty for p in params)


def test_lf1_02_a_keyword_only_argument_given_by_position_is_refused() -> None:
    with pytest.raises(TypeError):
        h.MAP().core_paths(h.write("a", {}, []), None)
    with pytest.raises(TypeError):
        h.SETUP().hash_files([("a.txt", b"a")], None)
    with pytest.raises(TypeError):
        h.MAP().core_paths(h.write("a", {}, []))
    with pytest.raises(TypeError):
        h.SETUP().hash_files([("a.txt", b"a")])


# --- LF1.25 ---------------------------------------------------------------------------------------


def release_section() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    start = text.index("\n## 0.1.0")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


@pytest.mark.parametrize(
    "named",
    [
        "poisson_graph.is_identifier",
        "poisson_graph.map.check_setup",
        "poisson_graph.map.core_paths",
        "poisson_graph.setup.hash_files",
    ],
)
def test_lf1_25_the_changelog_s_0_1_0_section_names_each_function_with_its_module(
    named: str,
) -> None:
    assert f"`{named}`" in release_section()


# --- LF1.26 ---------------------------------------------------------------------------------------


def test_lf1_26_the_run_layer_s_default_place_is_poisson_graph_then_poisson_upstream() -> None:
    command = importlib.import_module("poisson_graph.downstream._command")
    assert command.LAYER_PLACE == (".poisson", "graph", "layer.json")
    assert command.OLD_LAYER_PLACE == (".poisson", "upstream", "layer.json")


@pytest.mark.parametrize("word", ["hash", "check", "core", "setup", "hash-files"])
def test_lf1_26_the_command_takes_no_new_first_word(
    word: str, capsys: pytest.CaptureFixture[str]
) -> None:
    cli = importlib.import_module("poisson_graph.cli")
    assert cli.main([word]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert (
        captured.err
        == "error: the subcommands are deploy and downstream\n  next: poisson-graph --help\n"
    )


def test_lf1_26_the_command_s_first_words_are_still_deploy_downstream_and_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = importlib.import_module("poisson_graph.cli")
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.startswith("poisson-graph ")
    assert cli.main(["downstream", "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("usage: poisson-graph downstream ") and captured.err == ""
    assert cli.main(["deploy", "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("usage: poisson-graph deploy ") and captured.err == ""


def test_lf1_26_the_package_depends_on_nothing() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == []
    required = metadata.requires("poisson-graph") or []
    assert [r for r in required if "extra ==" not in r] == []
