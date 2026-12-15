"""No clock, no environment, no file, no socket (CS4.15), and what an import brings in (CS4.16).

CS4.15 runs in a fresh interpreter in which `datetime` is the standard library's pure-Python
implementation (the C one, `_datetime`, is kept out before anything imports it), because a method
of the C type cannot be patched: there `datetime.datetime.now`, `utcnow` and `today` and
`datetime.date.today` are made to raise, as are `time.time` and its kin, `os.environ`,
`os.getenv`, `socket.socket` and `open`. Every public function is run on the same inputs before and
after, and the answers must be the same. The same rule is also read from the module's source.

CS4.16 runs `import poisson_graph.sets` and `import poisson_graph` each in a fresh
interpreter started with `-I`. The list of network modules is the one
`tests/test_cs1_imports.py` holds.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import poisson_graph as pu
from tests.sets_helpers import S
from tests.test_cs1_imports import NETWORK_MODULES
from tests.test_cs1_imports import top as unit_of

ROOT = Path(__file__).resolve().parent.parent
CS1_FILES = {"__init__.py", "_join.py", "_json.py", "_record.py", "_source.py", "testing.py"}

PATCHED = r"""
import sys
assert "datetime" not in sys.modules, "datetime was imported before the probe could choose it"
sys.modules["_datetime"] = None  # the pure-Python datetime, whose methods can be patched
sys.path.insert(0, ROOT)
import builtins, datetime, io, json, os, socket, time

from tests import sets_helpers as sh
from tests.sets_helpers import PRICING, SEARCH, approx, at, ch
import poisson_graph as pu

sets = sh.S()
assert datetime.datetime.__module__ in ("datetime", "_pydatetime"), datetime.datetime.__module__

changes = [
    ch("v0", "v1", -10), ch("v1", "v2", -5),            # late, after the anchor
    ch("v2", "v3", 5, source="hub"), approx("v3", "v4", 14), ch("v4", "v5", 15),
    ch("s0", "s1", 10, node=SEARCH), ch("s0", "s2", 10, node=SEARCH),   # a tie, held
    approx("c0", "c1", 29, node=sh.PRICING_CONFIG),     # straddles the close
    ch("v0", "v1", 7, environment="staging"),
]
before = sh.before_point({PRICING: "v1", SEARCH: "s0"})
intakes = [sh.intake("git", covered=(at(-5), at(20))), sh.intake("hub", error="the source raised", refused=["one"])]
sources = [sh.source_info("git"), sh.source_info("hub"), sh.source_info("otel", modes=("push",))]


def everything():
    out = []
    out.append(repr(sets.environments(changes)))
    closing = sets.close_time(changes, environment=sh.ENV, before=before, quiet=sh.QUIET, longest_wait=sh.LONGEST)
    out.append(repr(closing))
    made = sets.build(changes, environment=sh.ENV, before=before, close=closing, approximate_within=sh.WIDTH,
                      intakes=intakes, sources=sources)
    text = sets.to_json(made)
    out.append(text)
    out.append(repr(sets.next_before(made)))
    out.append(sets.to_json(sets.public(made)))
    out.append(repr(sets.from_json(text) == made))
    point = sets.next_before(made)
    out.append(repr(sets.close_time(changes, environment=sh.ENV, before=point, quiet=sh.QUIET, longest_wait=sh.LONGEST)))
    return out


first = everything()
touched = []


def refuse(what):
    def refused(*args, **kwargs):
        touched.append(what)
        raise AssertionError("the module used " + what)
    return refused


class NoEnvironment(dict):
    def __getitem__(self, key):
        touched.append("os.environ")
        raise AssertionError("the module read the environment")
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

try:
    second = everything()
    error = None
except Exception as raised:
    second, error = None, type(raised).__name__ + ": " + str(raised)

sys.stdout.write(json.dumps({"touched": touched, "same": first == second, "error": error}))
"""


def test_cs4_15_no_function_reads_a_clock_the_environment_a_file_or_a_socket() -> None:
    assert hasattr(S(), "build")  # the module is there to be run
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"ROOT = {str(ROOT)!r}\n" + PATCHED],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(ROOT),
    )
    assert done.returncode == 0, done.stderr[-3000:]
    seen = json.loads(done.stdout)
    assert seen["touched"] == [], seen
    assert seen["error"] is None, seen
    assert seen["same"] is True


# --- the same rule, read from the module's source ---------------------------------------------------


def set_files() -> list[Path]:
    """The files `poisson_graph.sets` is made of: the module itself, and any private module
    of the package that is not CS1's."""
    root = Path(pu.__file__).parent
    files = [Path(S().__file__)]
    files += [p for p in sorted(root.glob("_*.py")) if p.name not in CS1_FILES]
    return files


def test_cs4_15_the_module_s_source_names_no_clock_no_environment_and_no_network() -> None:
    files = set_files()
    assert files
    for path in files:
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in (
                    "now",
                    "utcnow",
                    "today",
                    "environ",
                    "environb",
                    "getenv",
                    "time_ns",
                    "monotonic",
                    "perf_counter",
                ), f"{path.name} line {node.lineno}: {node.attr}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("open", "input", "exec", "eval"), (
                    f"{path.name} line {node.lineno}"
                )
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = unit_of(alias.name)
                    assert alias.name not in NETWORK_MODULES and top not in ("time", "socket"), (
                        f"{path.name} imports {alias.name}"
                    )
                    assert top in sys.stdlib_module_names or top == "poisson_graph", (
                        f"{path.name} imports {alias.name}"
                    )
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = unit_of(node.module)
                assert node.module not in NETWORK_MODULES and top not in ("time", "socket"), (
                    f"{path.name} imports {node.module}"
                )
                assert top in sys.stdlib_module_names or top == "poisson_graph", (
                    f"{path.name} imports {node.module}"
                )
                if node.module == "os":
                    assert not {a.name for a in node.names} & {"environ", "environb", "getenv"}


# --- CS4.16 ---------------------------------------------------------------------------------------

PROBE = """
import json, sys
before = set(sys.modules)
import {what}
after = set(sys.modules)
sets = sys.modules.get("poisson_graph.sets")
print(json.dumps({{
    "new": sorted(after - before),
    "stdlib": sorted(sys.stdlib_module_names),
    "has_build": bool(sets is not None and hasattr(sets, "build")),
}}))
"""


def fresh(what: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-I", "-c", PROBE.format(what=what)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def test_cs4_16_import_of_the_module_loads_only_the_standard_library_and_the_package() -> None:
    seen = fresh("poisson_graph.sets")
    assert seen["has_build"] is True
    stdlib = set(seen["stdlib"])
    strangers = [
        n for n in seen["new"] if unit_of(n) not in stdlib and unit_of(n) != "poisson_graph"
    ]
    assert strangers == []


def test_cs4_16_import_of_the_module_loads_no_network_module_and_not_the_kit() -> None:
    seen = fresh("poisson_graph.sets")
    assert [n for n in seen["new"] if n in NETWORK_MODULES] == []
    assert "poisson_graph.testing" not in seen["new"]
    assert [n for n in seen["new"] if unit_of(n).startswith("poisson_graph.")] == []


def test_cs4_16_import_of_the_package_alone_does_not_load_the_module() -> None:
    seen = fresh("poisson_graph")
    assert "poisson_graph.sets" not in seen["new"]
    assert seen["has_build"] is False
