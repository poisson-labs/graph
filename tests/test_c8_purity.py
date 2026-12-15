"""The defect engine is pure (C8.3, C8.4): importing it loads none of Graph's other subpackages and
no network module, and it reads no clock, no file, no environment and no program.

Each probe runs in a fresh interpreter started with `-I`, so no environment variable and no
current directory changes what is found. `EXERCISE` calls every public function and rebuilds
every object through its own constructor, once over inputs that reach every rule.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests import c8_helpers as h
from tests.test_cs1_imports import NETWORK_MODULES

#: Defines `exercise(d)`, which runs every function of the engine and every object's
#: constructor and returns everything it got back.
EXERCISE = """
def exercise(d):
    import dataclasses
    import datetime as dt

    utc = dt.timezone.utc
    t0 = dt.datetime(2026, 12, 1, 12, 0, 0, tzinfo=utc)
    hour = dt.timedelta(hours=1)

    def ident(n):
        return format(n, "040x")

    inner = "c" + format(1, "039x")
    product = d.Paths(product=1, tests_ci=0, docs=0)
    parsed = d.parse_repairs("Repairs #1\\n- Repairs #9.\\nRepairs other/repo#3\\nrepairs #5", repo="acme/shop")
    landings = (
        d.Landing(id=ident(1), at=t0, pr=1, commits=(ident(1), inner), fix_signal=False, repairs=(),
                  reverts=(), paths=product, rewrites=(), nodes=("api",)),
        d.Landing(id=ident(2), at=t0 + hour, pr=2, commits=(ident(2),), fix_signal=d.fix_signal("Fix the crash"),
                  repairs=parsed.refs, reverts=(), paths=product,
                  rewrites=(d.Rewrite(target=ident(1), cls="product", lines=5),), nodes=("api", "web")),
        d.Landing(id=ident(3), at=t0 + 2 * hour, pr=None, commits=(ident(3),), fix_signal=True, repairs=(),
                  reverts=(inner,), paths=d.Paths(product=0, tests_ci=2, docs=0),
                  rewrites=(d.Rewrite(target=ident(2), cls="tests_ci", lines=3),), nodes=()),
        d.Landing(id=ident(4), at=t0 + 3 * hour, pr=4, commits=(ident(4),), fix_signal=True, repairs=(),
                  reverts=(), paths=d.Paths(product=0, tests_ci=0, docs=1),
                  rewrites=(d.Rewrite(target=ident(2), cls="product", lines=4),), nodes=()),
    )
    linked = d.link(landings, known={9: "issue"}, confirmed=((ident(4), ident(1)), (ident(9), ident(1))),
                    inferred=True, window_days=30, min_lines=1)
    as_of = t0 + dt.timedelta(days=40)
    tallies = tuple(
        d.tally(landings, linked=d.Linked(links=linked.links, unresolved=tuple(u for u in linked.unresolved if u.repairing != ident(9))),
                as_of=as_of, window_days=30, by=by)
        for by in (None, "class", "node", {ident(1): ("a",), ident(2): ("b", "a")})
    )
    releases = (
        d.Release(tag="v1.0.0", at=t0 + dt.timedelta(days=1), landing=ident(1)),
        d.Release(tag="v1.1.0", at=t0 + dt.timedelta(days=2), landing=ident(4)),
    )
    shipped = d.escapes(linked.links, landings=landings, releases=releases)
    document = d.Document(repo="acme/shop", branch="main", head=ident(4), known=((9, "issue"),),
                          skipped_files=0, releases=releases, landings=landings)
    text = d.to_json(document)
    back = d.from_json(text)
    built = [
        *landings, *(x.paths for x in landings), *(r for x in landings for r in x.repairs),
        *(w for x in landings for w in x.rewrites), *releases, document, parsed, linked, *linked.links,
        *linked.unresolved, *(t for group in tallies for t in group), shipped, *shipped.escapes,
    ]
    rebuilt = tuple(type(x)(**{f.name: getattr(x, f.name) for f in dataclasses.fields(x)}) for x in built)
    words = tuple(d.fix_signal(title) for title in ("prefix", "bug-fix", None, "Hotfix: the build"))
    return (parsed, linked, tallies, shipped, text, back, rebuilt, words)
"""

PROBE_IMPORTS = (
    EXERCISE
    + """
import json, sys
before = set(sys.modules)
import poisson_graph
with_core = sorted(set(sys.modules) - before)
import poisson_graph.defects as d
with_engine = sorted(set(sys.modules) - before)
exercise(d)
after_running = sorted(set(sys.modules) - before)
print(json.dumps({"with_core": with_core, "with_engine": with_engine, "after_running": after_running}))
"""
)

PROBE_NO_CLOCK = (
    """
import builtins, datetime, io, json, os, socket, subprocess, sys, time


class Refused(Exception):
    pass


def refuse(*args, **kwargs):
    raise Refused("read the clock, a file, the network, a program or the environment")


class NoClockDateTime(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        refuse()

    @classmethod
    def utcnow(cls):
        refuse()

    @classmethod
    def today(cls):
        refuse()


class NoClockDate(datetime.date):
    @classmethod
    def today(cls):
        refuse()


class NoEnvironment:
    def __getattr__(self, name):
        refuse()

    def __getitem__(self, key):
        refuse()

    def __contains__(self, key):
        refuse()

    def __iter__(self):
        refuse()

    def __len__(self):
        refuse()


datetime.datetime = NoClockDateTime
datetime.date = NoClockDate
for name in ("time", "time_ns", "monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns"):
    setattr(time, name, refuse)
builtins.open = refuse
io.open = refuse
os.open = refuse
socket.socket = refuse
os.getenv = refuse
os.environ = NoEnvironment()
subprocess.Popen = refuse

patched = []
for attempt in (
    lambda: datetime.datetime.now(), lambda: datetime.datetime.utcnow(), lambda: datetime.datetime.today(),
    lambda: datetime.date.today(), lambda: time.time(), lambda: time.time_ns(), lambda: time.monotonic(),
    lambda: open("x"), lambda: os.open("x", 0), lambda: socket.socket(), lambda: os.getenv("HOME"),
    lambda: os.environ["HOME"], lambda: os.environ.get("HOME"), lambda: "HOME" in os.environ,
    lambda: subprocess.Popen(["true"]),
):
    try:
        attempt()
    except Refused:
        patched.append(True)
    else:
        patched.append(False)

import poisson_graph.defects as d
"""
    + EXERCISE
    + """
first = exercise(d)
second = exercise(d)
sys.stdout.write(json.dumps({"patched": patched, "equal": first == second, "ran": len(first)}))
"""
)


def fresh(probe: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def is_under(name: str, roots: tuple[str, ...]) -> bool:
    return any(name == root or name.startswith(root + ".") for root in roots)


# --- C8.3 ------------------------------------------------------------------------------------------


def test_c8_03_import_poisson_graph_does_not_load_the_engine_and_importing_the_engine_loads_none_of_the_others() -> (
    None
):
    seen = fresh(PROBE_IMPORTS)
    assert "poisson_graph.defects" not in seen["with_core"]
    assert "poisson_graph.defects" in seen["with_engine"]
    for stage in ("with_engine", "after_running"):
        assert [name for name in seen[stage] if is_under(name, h.NOT_LOADED)] == [], stage
        assert [name for name in seen[stage] if is_under(name, NETWORK_MODULES)] == [], stage


def test_c8_03_the_engine_loads_only_the_standard_library_and_graph_s_core() -> None:
    seen = fresh(PROBE_IMPORTS)
    stdlib = set(sys.stdlib_module_names)
    strangers = [
        n
        for n in seen["after_running"]
        if n.split(".", 1)[0] not in stdlib and n.split(".", 1)[0] != "poisson_graph"
    ]
    assert strangers == []


# --- C8.4 ------------------------------------------------------------------------------------------


def test_c8_04_with_the_clock_files_network_programs_and_environment_shut_off_every_function_and_constructor_runs_and_repeats() -> (
    None
):
    seen = fresh(PROBE_NO_CLOCK)
    assert seen["patched"] == [True] * 15
    assert seen["ran"] == 8
    assert seen["equal"] is True


def engine_files() -> list[Path]:
    defects = h.D()
    assert hasattr(defects, "__path__"), "poisson_graph.defects is not a package"
    files = sorted(Path(defects.__file__).parent.rglob("*.py"))
    assert files
    return files


def imported(path: Path) -> list[str]:
    """Every module a file imports, at the top or inside a function, relative imports resolved."""
    names: list[str] = []
    package = [
        "poisson_graph",
        "defects",
        *path.relative_to(Path(h.D().__file__).parent).parts[:-1],
    ]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = package[: len(package) - node.level + 1]
                base = ".".join([*parent, *([base] if base else [])])
            names.append(base)
            names.extend(f"{base}.{alias.name}" for alias in node.names)
    return names


def test_c8_04_the_engine_s_source_imports_only_the_standard_library_and_poisson_graph() -> None:
    for path in engine_files():
        for name in imported(path):
            top = name.split(".", 1)[0]
            assert top in sys.stdlib_module_names or top == "poisson_graph", (
                f"{path.name} imports {name}"
            )
            assert not is_under(name, h.NOT_LOADED), f"{path.name} imports {name}"
            assert not is_under(name, NETWORK_MODULES), f"{path.name} imports {name}"


def test_c8_04_the_engine_s_source_names_no_clock_and_no_environment() -> None:
    for path in engine_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            named = []
            if isinstance(node, ast.Name):
                named.append(node.id)
            elif isinstance(node, ast.Attribute):
                named.append(node.attr)
            elif isinstance(node, ast.alias):
                named.extend(n for n in (node.name.rsplit(".", 1)[-1], node.asname) if n)
            for name in named:
                assert name not in h.CLOCK_AND_ENVIRONMENT, (
                    f"{path.name} line {getattr(node, 'lineno', '?')} names {name}"
                )
