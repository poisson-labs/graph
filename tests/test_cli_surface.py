"""`poisson_graph.cli.main` is public: the console script's entry point.

`tests/fixtures/lf1/surface.json` holds, under `"0.1.1"`, the module `poisson_graph.cli` with its
one public name, `main`. The module's `__all__` and its public attributes are exactly that, the
`poisson-graph` script runs it, and the README's "What is in it" table names it as that entry
point.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import tomllib
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SURFACE = json.loads((ROOT / "tests" / "fixtures" / "lf1" / "surface.json").read_text())


def public_names(module: object) -> list[str]:
    """A module's names that do not start with `_` and are not a module or a `__future__` feature."""
    return sorted(
        n
        for n in dir(module)
        if not n.startswith("_")
        and not isinstance(getattr(module, n), types.ModuleType)
        and type(getattr(module, n)).__name__ != "_Feature"
    )


def test_poisson_graph_cli_s_public_names_are_exactly_the_fixture_s_main_alone() -> None:
    assert SURFACE["0.1.1"] == {"poisson_graph.cli": ["main"]}
    cli = importlib.import_module("poisson_graph.cli")
    names = SURFACE["0.1.1"]["poisson_graph.cli"]
    assert sorted(getattr(cli, "__all__", [])) == names, (
        "poisson_graph.cli.__all__ is not exactly ['main']"
    )
    assert public_names(cli) == names
    assert callable(cli.main)
    parameters = list(inspect.signature(cli.main).parameters.values())
    assert [p.name for p in parameters] == ["argv"] and parameters[0].default is None


def what_is_in_it() -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    start = text.index("\n## What is in it\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_the_script_runs_poisson_graph_cli_main_and_the_readme_s_table_names_it_as_that_entry_point() -> (
    None
):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"] == {"poisson-graph": "poisson_graph.cli:main"}
    rows = [
        line
        for line in what_is_in_it().splitlines()
        if line.startswith("|") and "`poisson_graph.cli:main`" in line
    ]
    assert len(rows) == 1, "the What is in it table has no row for `poisson_graph.cli:main`"
    assert re.search(r"`poisson-graph`", rows[0]), (
        "the row does not name the `poisson-graph` script it runs"
    )
