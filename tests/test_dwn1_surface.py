"""The public surface of `poisson_graph.downstream`, held as a fixture (DWN1.33), what loads
with it (DWN1.34), and what it never names (DWN1.36).

`tests/support/dwn1_kit/surface.json` holds the public surface: the 28 public names, the constants with
their values, each object's fields, each function's parameters, the errors with their reason
words, and the keys of the envelope's documents in their order.
"""

from __future__ import annotations

import dataclasses
import inspect
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit.build import D
from tests.test_cs1_imports import NETWORK_MODULES
from tests.test_cs1_imports import top as unit_of

# `subprocess`, which this package may use, loads `select` and `selectors` itself. The built-in
# sources' network test leaves the two out for the same reason (tests/test_cs2_network.py), and so
# does this.
NETWORK = tuple(name for name in NETWORK_MODULES if name not in ("select", "selectors"))

F = b.SURFACE


def test_dwn1_33_the_fixture_is_the_documented_list() -> None:
    assert len(F["names"]) == len(set(F["names"])) == 28
    assert (
        len(F["constants"]) == 8
        and len(F["fields"]) == 10
        and len(F["signatures"]) == 6
        and len(F["exceptions"]) == 4
    )
    assert sorted(F["names"]) == sorted(
        [*F["constants"], *F["fields"], *F["signatures"], *F["exceptions"]]
    )
    assert (
        F["fields"]["Asked"] == F["keys"]["asked"] and F["fields"]["LayerUse"] == F["keys"]["layer"]
    )
    assert F["fields"]["Tally"] == F["keys"]["counts"]
    assert F["keys"]["envelope"][2:] == [
        "asked",
        "layer",
        "counts",
        "declared",
        "receipt",
        "walk",
        "map",
    ]


def test_dwn1_33_the_public_names_are_exactly_the_documented_ones() -> None:
    mod = D()
    assert sorted(mod.__all__) == sorted(F["names"]) and len(mod.__all__) == len(set(mod.__all__))
    public = {n: getattr(mod, n) for n in dir(mod) if not n.startswith("_")}
    extra = sorted(
        n
        for n, v in public.items()
        if n not in F["names"]
        and not isinstance(v, types.ModuleType)
        and type(v).__name__ != "_Feature"
    )
    assert extra == []
    assert [n for n in F["names"] if n not in public] == []


def test_dwn1_33_no_name_is_added_to_the_core_s_top_level_or_to_the_map_s() -> None:
    import poisson_graph.map as sysmap

    own = set(F["names"]) - {"to_json", "from_json"}
    assert not own & set(pu.__all__) and not own & set(sysmap.__all__)
    assert D().to_json is not pu.to_json and D().to_json is not sysmap.to_json


@pytest.mark.parametrize("name", sorted(F["constants"]))
def test_dwn1_33_every_constant_is_the_documented_ones(name: str) -> None:
    value, want = getattr(D(), name), F["constants"][name]
    if isinstance(want, list):
        assert isinstance(value, tuple) and list(value) == want
    else:
        assert value == want and type(value) is type(want)


@pytest.mark.parametrize("name", sorted(F["fields"]))
def test_dwn1_33_every_object_has_exactly_the_documented_fields_and_is_frozen_and_keyword_only(
    name: str,
) -> None:
    cls = getattr(D(), name)
    assert dataclasses.is_dataclass(cls)
    public = [f.name for f in dataclasses.fields(cls) if not f.name.startswith("_")]
    assert public == F["fields"][name]
    params = [p for p in inspect.signature(cls).parameters.values() if not p.name.startswith("_")]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params)
    assert all(p.default is inspect.Parameter.empty for p in params), "no field has a default"
    for derived in F["derived"].get(name, []):
        assert isinstance(inspect.getattr_static(cls, derived), property)


@pytest.mark.parametrize(
    "name", ["AskNode", "AskFiles", "AskWorkingTree", "AskPullRequest", "LayerRun"]
)
def test_dwn1_33_an_object_is_frozen_built_with_keywords_and_compares_by_value(name: str) -> None:
    values: dict[str, dict[str, Any]] = {
        "AskNode": {"name": "pricing", "change_kind": None},
        "AskFiles": {"paths": ("/a/b.py",), "repo_paths": (("r", "x/y.py"),)},
        "AskWorkingTree": {"since": None},
        "AskPullRequest": {"repo": None, "base": "main", "head": None},
        "LayerRun": {"scenario": "s", "at": b.AS_OF, "tools": ("t",), "count": 2},
    }
    cls = getattr(D(), name)
    one, two = cls(**values[name]), cls(**values[name])
    assert one == two and one is not two
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(one, F["fields"][name][0], "other")
    with pytest.raises(TypeError):
        cls(*values[name].values())
    first = F["fields"][name][0]
    with pytest.raises(TypeError):
        cls(**{k: v for k, v in values[name].items() if k != first})


@pytest.mark.parametrize("name", sorted(F["signatures"]))
def test_dwn1_33_every_function_takes_the_documented_arguments_keyword_only_after_the_first_and_with_no_default(
    name: str,
) -> None:
    params = list(inspect.signature(getattr(D(), name)).parameters.values())
    assert [p.name for p in params] == F["signatures"][name]
    positional = F["positional"][name]
    for index, p in enumerate(params):
        assert p.default is inspect.Parameter.empty, (
            f"{name}'s {p.name} has a default, and none may"
        )
        if index >= positional:
            assert p.kind is inspect.Parameter.KEYWORD_ONLY, (
                f"{name}'s {p.name} is not keyword-only"
            )
        else:
            assert p.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )


@pytest.mark.parametrize("name", sorted(F["exceptions"]))
def test_dwn1_33_every_error_is_the_documented_one_and_carries_a_reason(name: str) -> None:
    cls = getattr(D(), name)
    for base in F["exceptions"][name]["bases"]:
        assert issubclass(cls, pu.ChangeError if base == "ChangeError" else getattr(D(), base))
    assert not issubclass(cls, ValueError), (
        "a downstream refusal is told apart from a wrong argument"
    )
    for reason in F["exceptions"][name]["reasons"] or ["a_reason"]:
        error = cls(reason, "one plain line")
        assert error.reason == reason and str(error) == "one plain line"


def test_dwn1_34_importing_the_core_or_the_map_alone_does_not_load_this_package() -> None:
    code = (
        "import sys\n"
        "import poisson_graph, poisson_graph.map\n"
        "assert not [m for m in sys.modules if m.startswith('poisson_graph.downstream')], 'loaded by the core'\n"
        "import poisson_graph.git\n"
        "assert not [m for m in sys.modules if m.startswith('poisson_graph.downstream')], 'loaded by the dispatcher'\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode()[-600:]


def test_dwn1_34_after_importing_it_every_loaded_module_is_the_standard_library_s_or_poisson_graph_s_and_none_is_a_network_module() -> (
    None
):
    code = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import poisson_graph.downstream\n"
        "new = sorted(set(sys.modules) - before)\n"
        "std = set(sys.stdlib_module_names)\n"
        "other = [m for m in new if m.split('.')[0] not in std and not m.split('.')[0].startswith('poisson_graph')]\n"
        "assert other == [], other\n"
        f"net = [m for m in sys.modules if m in {NETWORK!r}]\n"
        "assert net == [], net\n"
        "partner = [m for m in sys.modules if m.split('.')[0] in ('demostack', 'localstack', 'poisson_prove', 'poisson_trace', 'poisson_labs', 'prove', 'trace')]\n"
        "assert partner == [], partner\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode()[-600:]


def test_dwn1_34_the_setup_and_otel_packages_are_not_loaded_by_it() -> None:
    code = (
        "import sys\nimport poisson_graph.downstream\n"
        "bad = [m for m in sys.modules if '.'.join(m.split('.')[:2]) in ('poisson_graph.setup', 'poisson_graph.otel')]\n"
        "assert bad == [], bad\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode()[-600:]


def _sources() -> list[Path]:
    folder = Path(inspect.getfile(D())).parent
    return sorted(folder.rglob("*.py"))


def test_dwn1_36_nothing_in_the_package_names_a_history_a_ledger_or_poisson_cloud() -> None:
    """No name in the code (a function, a class, an argument, an attribute, a keyword, a key
    written as one word) is a history's, a ledger's or Poisson Cloud's, and no text names the
    ledger or Poisson Cloud. A sentence may still say that a clone holds git's history."""
    import ast
    import re

    assert _sources(), "the package has no source file"
    banned = ("history", "ledger", "cloud", "led1")
    for path in _sources():
        low = path.read_text().lower()
        for word in ("ledger", "poisson cloud", "poisson_cloud", "poissoncloud", "led1"):
            assert word not in low, f"{path.name} names {word!r}"
        for node in ast.walk(ast.parse(path.read_text())):
            names: list[str] = []
            if isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.arg):
                names = [node.arg]
            elif isinstance(node, ast.keyword) and node.arg:
                names = [node.arg]
            elif isinstance(node, ast.alias):
                names = [node.name, node.asname or ""]
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.fullmatch(r"[A-Za-z0-9_.\-]+", node.value)
            ):
                names = [node.value]
            for name in names:
                assert not [w for w in banned if w in name.lower()], f"{path.name} names {name!r}"


def test_dwn1_36_the_package_imports_no_partner_no_other_poisson_package_and_reads_no_account_or_key() -> (
    None
):
    import ast

    std = set(sys.stdlib_module_names)
    for path in _sources():
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            tops: list[str] = []
            if isinstance(node, ast.Import):
                tops = [unit_of(a.name) for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                tops = [unit_of(node.module)]
            for top in tops:
                assert top in std or top in (
                    "poisson_graph",
                    "poisson_graph.git",
                    "poisson_graph.downstream",
                ), f"{path.name} imports {top}"
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for word in ("API_KEY", "TOKEN", "POISSON_", "ANTHROPIC", "OPENAI"):
                    assert word not in node.value, f"{path.name} names {word!r}"


def test_dwn1_02_the_package_s_source_imports_no_network_module_and_starts_no_program_but_through_subprocess() -> (
    None
):
    import ast

    for path in _sources():
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert name not in NETWORK and name.split(".")[0] not in NETWORK, (
                    f"{path.name} imports {name}"
                )
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "os"
            ):
                assert node.attr not in (
                    "system",
                    "popen",
                    "execv",
                    "execvp",
                    "spawnv",
                    "posix_spawn",
                    "startfile",
                ), f"{path.name} uses os.{node.attr}"
            if isinstance(node, ast.keyword) and node.arg == "shell":
                assert isinstance(node.value, ast.Constant) and node.value.value is False, (
                    f"{path.name} passes shell="
                )
