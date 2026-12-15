"""What importing and calling the new names loads (LF1.3, LF1.4), and that each is pure and uses
the standard library only (LF1.5).

Each probe runs in a fresh interpreter started with `-I`. The purity probe is the system map's
own (`tests/test_gr1_purity.py`, GR1.02), extended to the four new functions: `datetime` is the
standard library's pure-Python implementation so its methods can be patched; clocks, `open`,
file-system reads, sockets and the environment are made to raise; and every function runs on the
same inputs before and after, giving the same answers. `poisson_graph.setup` is imported before
anything is patched, since importing it loads the git package.
"""

from __future__ import annotations

import ast
import functools
import importlib
import inspect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests import lf1_helpers as h
from tests.test_cs1_imports import NETWORK_MODULES
from tests.test_cs1_imports import top as unit_of

ROOT = Path(__file__).resolve().parent.parent
FOUR = (
    "poisson_graph.git",
    "poisson_graph.setup",
    "poisson_graph.otel",
    "poisson_graph.downstream",
)


def run_child(code: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"ROOT = {str(ROOT)!r}\n" + code],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(ROOT),
    )
    assert done.returncode == 0, done.stderr[-3000:]
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def under(name: str, packages: tuple[str, ...]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in packages)


# --- LF1.3 ----------------------------------------------------------------------------------------

TOP_PROBE = r"""
import json, sys
before = set(sys.modules)
import poisson_graph
after = set(sys.modules)
found = poisson_graph.is_identifier
after_reading = set(sys.modules)
import poisson_graph._record as record
print(json.dumps({"new": sorted(after - before), "more": sorted(after_reading - after), "same": found is record.is_identifier,
                  "answers": [found("a"), found(""), found("x" * 200), found("x" * 201), found("two words"), found(None)]}))
"""


@functools.cache
def top_probe() -> dict[str, Any]:
    return run_child(TOP_PROBE)


def test_lf1_03_importing_the_package_loads_none_of_the_four_subpackages_nor_the_map_nor_the_command() -> (
    None
):
    seen = top_probe()
    assert [
        n for n in seen["new"] if under(n, (*FOUR, "poisson_graph.map", "poisson_graph.cli"))
    ] == []
    assert [n for n in seen["new"] if n.startswith("poisson_graph._map")] == []


def test_lf1_03_is_identifier_is_there_after_importing_the_package_and_reading_it_loads_nothing() -> (
    None
):
    seen = top_probe()
    assert seen["more"] == []
    assert seen["same"] is True
    assert seen["answers"] == [True, False, True, False, False, False]


# --- LF1.4 ----------------------------------------------------------------------------------------

MAP_PROBE = r"""
import json, sys
sys.path.insert(0, ROOT)
from tests import lf1_helpers as h
good = (h.FIXTURES / "map" / "platform" / "declaration.toml").read_text()
refused = (h.BAD / "kind-unknown.toml").read_text()
# one file for each reason a file is refused: not TOML, no name, a scenario id twice, the tables
others = [b"\xff not toml", "[system]\nlabel = 'x'\n", h.write("solo", {}, ["a", "a"]), 'depends = "x"\n[system]\nname = "solo"\n']
before = set(sys.modules)
import poisson_graph.map as sysmap
answers = [repr(sysmap.check_setup(good)), repr(sysmap.check_setup(refused)), repr(sysmap.core_paths(good, repo=None))]
try:
    sysmap.core_paths(refused, repo=None)
    answers.append("loaded")
except sysmap.InvalidMap as error:
    answers.append(str(error))
for text in others:
    answers.append(repr(sysmap.check_setup(text)))
    try:
        sysmap.core_paths(text, repo=None)
        answers.append("loaded")
    except sysmap.InvalidMap as error:
        answers.append(str(error))
after = set(sys.modules)
print(json.dumps({"new": sorted(after - before), "stdlib": sorted(sys.stdlib_module_names), "answers": answers}))
"""


@functools.cache
def map_probe() -> dict[str, Any]:
    return run_child(MAP_PROBE)


def test_lf1_04_the_map_and_both_calls_load_none_of_the_four_subpackages() -> None:
    seen = map_probe()
    assert seen["answers"][0] == "()" and seen["answers"][3] != "loaded"
    assert (
        len(seen["answers"]) == 12
        and "loaded" not in seen["answers"][4:]
        and "()" not in seen["answers"][4:]
    )
    assert [n for n in seen["new"] if under(n, FOUR)] == []


def test_lf1_04_the_map_and_both_calls_load_no_network_module_and_nothing_outside_the_standard_library_and_the_package() -> (
    None
):
    seen = map_probe()
    assert [n for n in seen["new"] if n in NETWORK_MODULES] == []
    stdlib = set(seen["stdlib"])
    assert [
        n for n in seen["new"] if unit_of(n) not in stdlib and unit_of(n) != "poisson_graph"
    ] == []


def test_lf1_04_the_map_and_both_calls_load_from_the_package_only_the_core_the_change_sets_and_the_map_s_files() -> (
    None
):
    seen = map_probe()
    cs1 = {
        "poisson_graph",
        "poisson_graph._join",
        "poisson_graph._json",
        "poisson_graph._record",
        "poisson_graph._source",
    }
    cs4 = {
        "poisson_graph.sets",
        "poisson_graph._sets_json",
        "poisson_graph._sets_objects",
        "poisson_graph._sets_rules",
    }
    ours = [n for n in seen["new"] if unit_of(n) == "poisson_graph"]
    others = [
        n
        for n in ours
        if n not in cs1 | cs4
        and n != "poisson_graph.map"
        and not n.startswith(("poisson_graph._map_", "poisson_graph.map."))
    ]
    assert others == []


# --- LF1.5 ----------------------------------------------------------------------------------------

PURE_PROBE = r"""
import sys
assert "datetime" not in sys.modules, "datetime was imported before the probe could choose it"
sys.modules["_datetime"] = None  # the pure-Python datetime, whose methods can be patched
sys.path.insert(0, ROOT)
import builtins, datetime, io, json, os, socket, time

from tests import lf1_helpers as h
import poisson_graph as pg
import poisson_graph.map as sysmap
import poisson_graph.setup as setup
assert datetime.datetime.__module__ in ("datetime", "_pydatetime"), datetime.datetime.__module__

# everything read from the fixtures, before anything is patched
TEXTS = [(h.FIXTURES / "map" / f / "declaration.toml").read_text() for f in ("demo", "platform", "lab")]
TEXTS += [(h.BAD / "_good.toml").read_text(), (h.BAD / "kind-unknown.toml").read_text(), (h.BAD / "cited-parent-path.toml").read_text(),
          "not [ toml", h.write("solo", {}, ["a"]), h.write("solo", {}, ["a", "a"])]
REPOS = [None, "platform", "cs-agents", "mono", "shop", "nowhere"]
FILES = [[("a.txt", b"a\n")], [("b.txt", b"b"), ("a.txt", b"a")], [("a.txt", b"a"), ("b.txt", None)]]
VALUES = ["a", "", "x" * 200, "x" * 201, "two words", None, 7, b"a"]


def everything():
    out = []
    for text in TEXTS:
        out.append(repr(sysmap.check_setup(text)))
        out.append(repr(sysmap.check_setup(text.encode("utf-8"))))
        for repo in REPOS:
            try:
                out.append(repr(sysmap.core_paths(text, repo=repo)))
            except sysmap.InvalidMap as error:
                out.append("refused: " + str(error))
    for files in FILES:
        out.append(setup.hash_files(files, key=None))
        out.append(setup.hash_files(files, key=b"k"))
    out.extend(repr(pg.is_identifier(v)) for v in VALUES)
    return out


first = everything()
touched = []


def refuse(what):
    def refused(*args, **kwargs):
        touched.append(what)
        raise AssertionError("the function used " + what)
    return refused


class NoEnvironment(dict):
    def __getitem__(self, key):
        touched.append("os.environ")
        raise AssertionError("the function read the environment")
    get = __contains__ = __iter__ = keys = items = values = copy = __getitem__


for cls, names in ((datetime.datetime, ("now", "utcnow", "today")), (datetime.date, ("today",))):
    for name in names:
        setattr(cls, name, classmethod(refuse("datetime." + cls.__name__ + "." + name)))
for name in ("time", "time_ns", "monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns", "localtime", "gmtime"):
    setattr(time, name, refuse("time." + name))
os.environ = NoEnvironment()
os.getenv = refuse("os.getenv")
socket.socket = refuse("socket.socket")
socket.create_connection = refuse("socket.create_connection")
socket.getaddrinfo = refuse("socket.getaddrinfo")
builtins.open = refuse("open")
io.open = refuse("io.open")
os.open = refuse("os.open")
for name in ("stat", "lstat", "listdir", "scandir", "access", "getcwd"):
    setattr(os, name, refuse("os." + name))
for name in ("exists", "isfile", "isdir", "lexists"):
    setattr(os.path, name, refuse("os.path." + name))

try:
    second = everything()
    error = None
except Exception as raised:
    second, error = None, type(raised).__name__ + ": " + str(raised)

sys.stdout.write(json.dumps({"touched": touched, "same": first == second, "error": error, "outputs": len(first)}))
"""


@functools.cache
def pure_probe() -> dict[str, Any]:
    return run_child(PURE_PROBE)


def test_lf1_05_no_new_function_reads_a_clock_a_file_a_socket_or_the_environment_and_each_answers_the_same_twice() -> (
    None
):
    seen = pure_probe()
    assert seen["touched"] == [], seen
    assert seen["error"] is None, seen
    assert seen["same"] is True and seen["outputs"] == 9 * (2 + 6) + 3 * 2 + 8


def new_sources() -> list[Path]:
    """The files that hold the new names, and the modules that make them public."""
    files = {
        Path(importlib.import_module(m).__file__ or "")
        for m in ("poisson_graph", "poisson_graph.map", "poisson_graph.setup")
    }
    for function in (
        h.MAP().check_setup,
        h.MAP().core_paths,
        h.MAP().SetupProblem,
        h.MAP().CorePaths,
        h.SETUP().hash_files,
        h.TOP().is_identifier,
    ):
        files.add(Path(inspect.getsourcefile(function) or ""))
    return sorted(files)


def test_lf1_05_every_file_that_holds_a_new_name_imports_only_the_standard_library_and_the_package() -> (
    None
):
    files = new_sources()
    assert len(files) >= 4
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in sys.stdlib_module_names or top == "poisson_graph", (
                        f"{path.name} imports {alias.name}"
                    )
                    assert alias.name not in NETWORK_MODULES, f"{path.name} imports {alias.name}"
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".")[0]
                assert top in sys.stdlib_module_names or top == "poisson_graph", (
                    f"{path.name} imports {node.module}"
                )
                assert node.module not in NETWORK_MODULES, f"{path.name} imports {node.module}"


def test_lf1_05_the_map_s_new_functions_are_written_in_the_map_s_own_files() -> None:
    for function in (
        h.MAP().check_setup,
        h.MAP().core_paths,
        h.MAP().SetupProblem,
        h.MAP().CorePaths,
    ):
        name = Path(inspect.getsourcefile(function) or "").name
        assert name == "map.py" or name.startswith("_map_"), name
