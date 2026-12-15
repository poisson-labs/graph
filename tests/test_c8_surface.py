"""The defect engine's public surface (C8.1), its functions' signatures (C8.2), and the fields of
its objects (C8.23 and C8.59).

`tests/fixtures/lf1/surface.json` holds, under `"0.2.0"`, the module `poisson_graph.defects` with
its 27 public names. Every module that was public before keeps exactly the names it had: the
lists under `"before"`, `"new"` and `"0.1.1"` in the same file.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import json
import subprocess
import sys
import types
from datetime import datetime
from typing import Any

import pytest

from tests import c8_helpers as h

ROOT = h.FIXTURES.parent.parent.parent
SURFACE = json.loads((ROOT / "tests" / "fixtures" / "lf1" / "surface.json").read_text())

NAMES = sorted(
    [
        "DEFECTS_FORMAT",
        "BASES",
        "CLASSES",
        "FAMILIES",
        "UNRESOLVED_REASONS",
        "FIX_WORDS",
        "Landing",
        "Paths",
        "RepairRef",
        "Rewrite",
        "Release",
        "Document",
        "Link",
        "Unresolved",
        "Parsed",
        "Linked",
        "Tally",
        "Escape",
        "Escapes",
        "InvalidLanding",
        "parse_repairs",
        "fix_signal",
        "link",
        "escapes",
        "tally",
        "from_json",
        "to_json",
    ]
)

CONSTANTS: dict[str, Any] = {
    "DEFECTS_FORMAT": "poisson-graph.landings/1",
    "BASES": ("labeled", "revert", "inferred", "confirmed"),
    "CLASSES": ("product", "tests_ci", "docs"),
    "FAMILIES": ("labeled", "revert", "inferred", "confirmed", "code"),
    "UNRESOLVED_REASONS": (
        "self",
        "issue",
        "not_merged",
        "not_on_branch",
        "later",
        "unknown",
        "other_repo",
    ),
    "FIX_WORDS": (
        "bug",
        "correct",
        "corrects",
        "crash",
        "fix",
        "fixed",
        "fixes",
        "hotfix",
        "regression",
        "repair",
        "repairs",
        "restate",
    ),
}

#: Each function: (the first argument, the keyword-only ones after it).
SIGNATURES = {
    "parse_repairs": (["body"], ["repo"]),
    "fix_signal": (["title"], []),
    "link": (["landings"], ["known", "confirmed", "inferred", "window_days", "min_lines"]),
    "tally": (["landings"], ["linked", "as_of", "window_days", "by"]),
    "escapes": (["links"], ["landings", "releases"]),
    "to_json": (["document"], []),
    "from_json": (["text"], []),
}

#: Each object's fields, in order.
FIELDS = {
    "Landing": [
        "id",
        "at",
        "pr",
        "commits",
        "fix_signal",
        "repairs",
        "reverts",
        "paths",
        "rewrites",
        "nodes",
    ],
    "Paths": ["product", "tests_ci", "docs"],
    "RepairRef": ["repo", "number"],
    "Rewrite": ["target", "cls", "lines"],
    "Release": ["tag", "at", "landing"],
    "Document": ["repo", "branch", "head", "known", "skipped_files", "releases", "landings"],
    "Link": ["repairing", "repaired", "basis", "days", "cls"],
    "Unresolved": ["repairing", "target", "basis", "reason"],
    "Parsed": ["refs", "near_misses"],
    "Linked": ["links", "unresolved"],
    "Tally": [
        "family",
        "group",
        "landings",
        "matured",
        "repairing",
        "issue_repairs",
        "repaired",
        "repaired_in_window",
        "days",
        "observed",
    ],
    "Escape": ["link", "release"],
    "Escapes": ["escapes", "shipped"],
}

#: Words that would name a statistic. No public name or field of the engine holds one.
STATISTIC_WORDS = (
    "rate",
    "interval",
    "p_value",
    "pvalue",
    "confidence",
    "lower",
    "upper",
    "ratio",
    "percent",
    "share",
)


def earlier_surface() -> dict[str, list[str]]:
    """Every public module of Graph 0.1.1 and its names."""
    modules: dict[str, list[str]] = {}
    for part in ("before", "new", "0.1.1"):
        for module, names in SURFACE[part].items():
            modules.setdefault(module, []).extend(names)
    return {module: sorted(names) for module, names in modules.items()}


def public_names(module: Any) -> list[str]:
    """A module's names that do not start with `_` and are not a module or a `__future__` feature."""
    return sorted(
        n
        for n in dir(module)
        if not n.startswith("_")
        and not isinstance(getattr(module, n), types.ModuleType)
        and type(getattr(module, n)).__name__ != "_Feature"
    )


# --- C8.1 ------------------------------------------------------------------------------------------


def test_c8_01_all_is_exactly_the_27_names_the_fixture_holds_under_0_2_0() -> None:
    defects = h.D()
    assert SURFACE["0.2.0"] == {"poisson_graph.defects": NAMES}
    assert len(NAMES) == 27 and len(set(NAMES)) == 27
    assert sorted(defects.__all__) == SURFACE["0.2.0"]["poisson_graph.defects"]
    assert len(defects.__all__) == len(set(defects.__all__))
    for name in defects.__all__:
        assert hasattr(defects, name), name


def test_c8_01_the_engine_has_no_other_attribute_without_a_leading_underscore() -> None:
    defects = h.D()
    assert sorted(n for n in dir(defects) if not n.startswith("_")) == NAMES


@pytest.mark.parametrize("module", sorted(earlier_surface()))
def test_c8_01_with_the_engine_loaded_every_earlier_module_keeps_exactly_its_0_1_1_names(
    module: str,
) -> None:
    h.D()
    loaded = importlib.import_module(module)
    assert sorted(loaded.__all__) == earlier_surface()[module]
    if module == "poisson_graph":
        assert public_names(loaded) == earlier_surface()[module]


@pytest.mark.parametrize("module", sorted(earlier_surface()))
def test_c8_01_no_earlier_module_holds_an_object_of_the_engine(module: str) -> None:
    defects = h.D()
    loaded = importlib.import_module(module)
    for name in NAMES:
        if hasattr(loaded, name):
            assert getattr(loaded, name) is not getattr(defects, name), (
                f"{module}.{name} is the engine's"
            )


PROBE_BEFORE = """
import json, sys
import poisson_graph
first = {"has_defects": hasattr(poisson_graph, "defects"), "loaded": "poisson_graph.defects" in sys.modules}
import poisson_graph.defects
first["after"] = hasattr(poisson_graph, "defects")
print(json.dumps(first))
"""


def test_c8_01_before_the_engine_is_imported_poisson_graph_has_no_attribute_defects() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-c", PROBE_BEFORE],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"has_defects": False, "loaded": False, "after": True}


@pytest.mark.parametrize("name", sorted(CONSTANTS))
def test_c8_01_each_constant_has_its_value(name: str) -> None:
    value = getattr(h.D(), name)
    assert value == CONSTANTS[name]
    if name == "DEFECTS_FORMAT":
        assert type(value) is str
    else:
        assert type(value) is tuple
        assert all(type(item) is str for item in value)


def test_c8_01_invalid_landing_is_a_change_error_and_a_value_error() -> None:
    defects = h.D()
    assert issubclass(defects.InvalidLanding, h.core().ChangeError)
    assert issubclass(defects.InvalidLanding, ValueError)


# --- C8.2 ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_c8_02_each_function_takes_its_first_argument_by_position_and_the_rest_by_keyword_with_no_default(
    name: str,
) -> None:
    function = getattr(h.D(), name)
    params = list(inspect.signature(function).parameters.values())
    positional, keyword = SIGNATURES[name]
    assert [p.name for p in params] == positional + keyword
    assert [p.kind for p in params[: len(positional)]] == [
        inspect.Parameter.POSITIONAL_OR_KEYWORD
    ] * len(positional)
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params[len(positional) :])
    assert all(p.default is inspect.Parameter.empty for p in params), [
        p.name for p in params if p.default is not inspect.Parameter.empty
    ]


def test_c8_02_a_keyword_only_argument_given_by_position_is_refused() -> None:
    defects = h.D()
    with pytest.raises(TypeError):
        defects.parse_repairs("Repairs #4", "acme/shop")
    with pytest.raises(TypeError):
        defects.link((), {}, (), False, 30, 1)
    with pytest.raises(TypeError):
        defects.tally((), defects.Linked(links=(), unresolved=()), h.T0, 30, None)
    with pytest.raises(TypeError):
        defects.escapes((), (), ())


def test_c8_02_a_missing_keyword_argument_is_refused() -> None:
    defects = h.D()
    with pytest.raises(TypeError):
        defects.parse_repairs("Repairs #4")
    with pytest.raises(TypeError):
        defects.link((), known={}, confirmed=(), window_days=30, min_lines=1)
    with pytest.raises(TypeError):
        defects.tally((), linked=defects.Linked(links=(), unresolved=()), window_days=30, by=None)
    with pytest.raises(TypeError):
        defects.escapes((), landings=())


@pytest.mark.parametrize("as_of", [None, datetime(2026, 12, 1, 12, 0, 0)], ids=["none", "naive"])
def test_c8_02_tally_refuses_an_as_of_that_is_none_or_naive(as_of: Any) -> None:
    defects = h.D()
    landings = (h.landing(1),)
    linked = h.run_link(landings)
    with pytest.raises(ValueError) as refused:
        defects.tally(landings, linked=linked, as_of=as_of, window_days=30, by=None)
    assert h.is_plain_value_error(refused.value)


# --- the objects' fields (C8.23, C8.59) ------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(FIELDS))
def test_c8_59_each_object_is_a_dataclass_with_exactly_its_fields(name: str) -> None:
    kind = getattr(h.D(), name)
    assert dataclasses.is_dataclass(kind) and isinstance(kind, type)
    assert [f.name for f in dataclasses.fields(kind)] == FIELDS[name]


def test_c8_23_nothing_public_names_a_rate_an_interval_or_a_p_value() -> None:
    defects = h.D()
    names = list(defects.__all__)
    for kind in FIELDS:
        names.extend(f.name for f in dataclasses.fields(getattr(defects, kind)))
    assert len(names) > 60
    for name in names:
        for word in STATISTIC_WORDS:
            assert word not in name.lower(), name
