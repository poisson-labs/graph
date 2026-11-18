"""No clock, no file, no socket, no environment variable (GR1.2), and what an import brings in (GR1.45, GR1.49).

GR1.2 runs in a fresh interpreter in which `datetime` is the standard library's pure-Python
implementation (the C one, `_datetime`, is kept out before anything imports it), because a method of
the C type cannot be patched: there `datetime.datetime.now`, `utcnow` and `today` and
`datetime.date.today` are made to raise, as are `time.time` and its kin, `os.environ`, `os.getenv`,
`socket.socket` and `open`. Every one of the 21 functions of §10 is run on the same inputs before and
after, and the answers must be the same. The inputs are read from the fixtures before anything is
patched. The same rule is also read from the module's source, as CS4's purity test reads CS4's:
that test already scans every `_*.py` of the package that is not CS1's, so the map's private files
fall under it too (the spec's §2), and GR1.45's test here holds them to the name `_map_*.py`.

GR1.45 and GR1.49 run `import poisson_upstream.map` and `import poisson_upstream` each in a fresh
interpreter started with `-I`. The list of network modules is CS1's suite's own
(`tests/test_cs1_imports.py`, ruled 2026-11-12).

Written by Session A; Session B changes none.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import poisson_upstream as pu
from tests import map_helpers as mh
from tests.map_helpers import M
from tests.test_cs1_imports import NETWORK_MODULES

ROOT = Path(__file__).resolve().parent.parent
CS1_FILES = {"__init__.py", "_join.py", "_json.py", "_record.py", "_source.py", "testing.py"}
FUNCTIONS = sorted(mh.SURFACE["signatures"])

PATCHED = r"""
import sys
assert "datetime" not in sys.modules, "datetime was imported before the probe could choose it"
sys.modules["_datetime"] = None  # the pure-Python datetime, whose methods can be patched
sys.path.insert(0, ROOT)
import builtins, datetime, io, json, os, socket, time

from tests import map_helpers as mh
from tests import sets_helpers as sh
import poisson_upstream as pu

mod = mh.M()
assert datetime.datetime.__module__ in ("datetime", "_pydatetime"), datetime.datetime.__module__

# everything read from the fixtures, before anything is patched
SETUP = mh.setup_args("platform")
RUNS = mh.runs_of("platform")
SPANS = [mh.span_obj(s) for s in mh.read("platform/spans.json")]
CASES = mh.read("platform/walks.json")
MEASURED = mh.measured(*(tuple(pair) for pair in mh.read("platform/pin.json")["measured"]))
SEEN = [mh.edge_obj(mh.seen_edge("agent:support-flow", "service:orders", "calls", origin="partner", source="hud")),
        mh.edge_obj(mh.seen_edge("service:rates", "service:fx", "calls"))]
FX = [mh.node_obj(mh.seen_node("service", "fx"))]
TOUCHED = {"platform": [("services/tools/rates_client.py", mh.at("2026-11-12T10:30:00Z"))]}
CHANGED_AT = {"service:rates": mh.at("2026-11-12T12:30:00Z")}
CHANGES = [sh.ch("r0", "r1", 5, node=("rates", "code_deploy"), id="mv-1"), sh.ch("c0", "c1", 6, node=("common", "code_deploy"), id="mv-1")]
TOUCHES = [mh.touch_obj({"repo": "platform", "paths": ["libs/common/money.py", "Makefile"], "renamed_from": ["services/rates/old.py"], "whole": False})]
AT = mh.at("2026-11-12T11:00:00Z")
called = []


def everything():
    out = []
    def did(name, value):
        called.append(name)
        out.append(repr(value) if not isinstance(value, str) else value)
        return value
    m = did("from_setup", mod.from_setup(**SETUP))
    m = did("merge", mod.merge(m, edges=SEEN, nodes=FX))
    m = did("edges_from_spans", mod.edges_from_spans(m, spans=SPANS, origin="trace", source="trace"))
    reaches = [did("run_reach", mod.run_reach(m, **r)) for r in RUNS[:5]] + [mod.run_reach(m, **r) for r in RUNS[5:]]
    m = did("layer", mod.layer(m, runs=reaches, observes=("tool",)))
    m = did("mark_stale", mod.mark_stale(m, touched=TOUCHED, changed_at=CHANGED_AT))
    by_changes = did("changed_from_changes", mod.changed_from_changes(CHANGES))
    by_paths, unmatched = did("changed_from_paths", mod.changed_from_paths(m, touches=TOUCHES, services=["orders"]))
    by_node = did("changed_from_node", mod.changed_from_node(m, name="rates", change_kind=None))
    walks = []
    for door, changed, left in (("changes", by_changes, ()), ("paths", by_paths, unmatched), ("node", by_node, ())):
        walks.append(did("walk", mod.walk(m, door=door, changed=changed, min_runs=30, core_changed_at=mh.at("2026-11-12T09:00:00Z"), change_set=None,
                                          unmatched_paths=left, declaration_changed=False)))
    did("nearest", mod.nearest(m, name="ratez"))
    did("versioned", mod.versioned(m))
    did("missing", mod.missing(m, measured=MEASURED[:4]))
    did("pin_nodes", mod.pin_nodes(m, measured=MEASURED))
    did("watched_paths", mod.watched_paths(m))
    for w in walks:
        did("check_pair", mod.check_pair(m, walk=w))
        text = did("to_json", mod.to_json(w))
        did("from_json", mod.from_json(text) == w)
        did("public_walk", mod.to_json(mod.public_walk(w, m=m)))
        did("receipt", mod.receipt(w, m=m))
    text = did("to_json", mod.to_json(m))
    did("from_json", mod.from_json(text) == m)
    did("public_map", mod.to_json(mod.public_map(m)))
    return out


first = everything()
ran = sorted(set(called))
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

sys.stdout.write(json.dumps({"touched": touched, "same": first == second, "error": error, "ran": ran, "outputs": len(first)}))
"""


def test_gr1_02_no_function_reads_a_clock_a_file_a_socket_or_the_environment() -> None:
    assert hasattr(M(), "walk")  # the module is there to be run
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"ROOT = {str(ROOT)!r}\n" + PATCHED],
        capture_output=True, text=True, timeout=300, check=False, cwd=str(ROOT),
    )
    assert done.returncode == 0, done.stderr[-3000:]
    seen = json.loads(done.stdout)
    assert seen["ran"] == FUNCTIONS and len(FUNCTIONS) == 21, seen["ran"]     # every function of §10 was run
    assert seen["touched"] == [], seen
    assert seen["error"] is None, seen
    assert seen["same"] is True and seen["outputs"] >= 21


# --- the same rule, read from the module's source ---------------------------------------------------


def map_files() -> list[Path]:
    """The files `poisson_upstream.map` is made of: the module (or package) itself, and the private
    files of the package the spec names `_map_*.py`."""
    mod = M()
    root = Path(pu.__file__).parent
    own = Path(mod.__file__)
    files = sorted(own.parent.rglob("*.py")) if own.name == "__init__.py" and own.parent != root else [own]
    files += [p for p in sorted(root.glob("_map*.py")) if p not in files]
    return files


def test_gr1_02_the_module_s_source_names_no_clock_no_environment_no_file_and_no_network() -> None:
    files = map_files()
    assert files
    for path in files:
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("now", "utcnow", "today", "environ", "environb", "getenv", "time_ns", "monotonic",
                                         "perf_counter"), f"{path.name} line {node.lineno}: {node.attr}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("open", "input", "exec", "eval"), f"{path.name} line {node.lineno}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert alias.name not in NETWORK_MODULES and top not in ("time", "socket"), f"{path.name} imports {alias.name}"
                    assert top in sys.stdlib_module_names or top == "poisson_upstream", f"{path.name} imports {alias.name}"
                    assert alias.name != "poisson_upstream.testing", f"{path.name} imports the kit"
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".")[0]
                assert node.module not in NETWORK_MODULES and top not in ("time", "socket"), f"{path.name} imports {node.module}"
                assert top in sys.stdlib_module_names or top == "poisson_upstream", f"{path.name} imports {node.module}"
                assert node.module != "poisson_upstream.testing", f"{path.name} imports the kit"
                if node.module == "os":
                    assert not {a.name for a in node.names} & {"environ", "environb", "getenv"}
            if isinstance(node, ast.ImportFrom) and node.level > 0:
                assert (node.module or "") != "testing" and "testing" not in {a.name for a in node.names}, f"{path.name} imports the kit"


# --- GR1.45, GR1.49 -----------------------------------------------------------------------------------

PROBE = """
import json, sys
before = set(sys.modules)
import {what}
after = set(sys.modules)
found = sys.modules.get("poisson_upstream.map")
print(json.dumps({{
    "new": sorted(after - before),
    "stdlib": sorted(sys.stdlib_module_names),
    "has_walk": bool(found is not None and hasattr(found, "walk")),
}}))
"""


def fresh(what: str) -> dict[str, Any]:
    done = subprocess.run([sys.executable, "-I", "-c", PROBE.format(what=what)], capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr[-3000:]
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def test_gr1_49_import_of_the_package_alone_does_not_load_the_module() -> None:
    assert fresh("poisson_upstream.map")["has_walk"] is True
    seen = fresh("poisson_upstream")
    assert "poisson_upstream.map" not in seen["new"] and not [n for n in seen["new"] if n.startswith("poisson_upstream._map")]
    assert seen["has_walk"] is False


def test_gr1_49_import_of_the_module_loads_only_the_standard_library_and_the_package() -> None:
    seen = fresh("poisson_upstream.map")
    assert seen["has_walk"] is True
    stdlib = set(seen["stdlib"])
    strangers = [n for n in seen["new"] if n.split(".")[0] not in stdlib and n.split(".")[0] != "poisson_upstream"]
    assert strangers == []


def test_gr1_49_import_of_the_module_loads_no_adapter_no_network_module_and_not_the_kit() -> None:
    seen = fresh("poisson_upstream.map")
    assert seen["has_walk"] is True
    assert [n for n in seen["new"] if n in NETWORK_MODULES] == []
    assert "poisson_upstream.testing" not in seen["new"]
    assert [n for n in seen["new"] if n.startswith("poisson_upstream_")] == []


def test_gr1_45_the_module_imports_only_cs1_s_core_the_change_sets_and_the_standard_library() -> None:
    seen = fresh("poisson_upstream.map")
    assert seen["has_walk"] is True
    ours = sorted(n for n in seen["new"] if n.split(".")[0] == "poisson_upstream")
    cs1 = {"poisson_upstream", "poisson_upstream._join", "poisson_upstream._json", "poisson_upstream._record", "poisson_upstream._source"}
    cs4 = {"poisson_upstream.sets", "poisson_upstream._sets_json", "poisson_upstream._sets_objects", "poisson_upstream._sets_rules"}
    others = [n for n in ours if n not in cs1 | cs4 and n != "poisson_upstream.map" and not n.startswith(("poisson_upstream._map_", "poisson_upstream.map."))]
    assert others == []


END_TO_END = r"""
import sys
sys.path.insert(0, ROOT)


class NoAdapterAndNoPartner:
    # as on a machine where no adapter and no partner's module is installed
    blocked = ("poisson_upstream_", "hud", "ddtrace", "datadog", "sentry_sdk", "ldclient", "launchdarkly", "opentelemetry")

    def find_spec(self, name, path=None, target=None):
        if name.startswith(self.blocked):
            raise ImportError("not installed here: " + name)
        return None


sys.meta_path.insert(0, NoAdapterAndNoPartner())
from tests import map_helpers as mh

mod = mh.M()
m = mh.mod_map("demo")
printed = mh.read("demo/spec-12-3.json")
w = mh.mod_walk(m, {"door": "changes", "items": printed["input"]["items"], "change_set": printed["input"]["change_set"], "min_runs": 30,
                    "core_changed_at": printed["core_changed_at"]})
loaded = sorted(n for n in sys.modules if n.startswith(NoAdapterAndNoPartner.blocked))
sys.stdout.write(mod.to_json(w) + "\n" + ",".join(loaded))
"""


def test_gr1_45_with_no_adapter_and_no_partner_installed_a_declaration_a_layer_and_a_walk_run_end_to_end() -> None:
    assert hasattr(M(), "walk")
    done = subprocess.run([sys.executable, "-I", "-c", f"ROOT = {str(ROOT)!r}\n" + END_TO_END], capture_output=True, text=True, timeout=300,
                          check=False, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr[-3000:]
    text, loaded = done.stdout.split("\n")
    assert loaded == ""
    assert text == (mh.FIX / "demo/walk-change-set.json").read_text()
