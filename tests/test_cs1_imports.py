"""What `import poisson_graph` brings in (CS1.19 and CS1.48), and what the core depends on.
The import checks read one fresh interpreter, started with `-I` so that no environment variable
and no current directory changes what is found.

`NETWORK_MODULES` is this suite's own list.
"""

from __future__ import annotations

import ast
import functools
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import poisson_graph as pu
from tests import helpers as h

#: Modules that open a connection, or exist to. None may be loaded by `import poisson_graph`,
#: and none may be imported anywhere in the core, at the top of a file or inside a function.
NETWORK_MODULES = (
    "socket",
    "ssl",
    "select",
    "selectors",
    "socketserver",
    "asyncio",
    "http.client",
    "http.server",
    "urllib.request",
    "ftplib",
    "smtplib",
    "poplib",
    "imaplib",
    "nntplib",
    "telnetlib",
    "xmlrpc.client",
    "xmlrpc.server",
    "webbrowser",
    "requests",
    "urllib3",
    "httpx",
    "httpcore",
    "h11",
    "h2",
    "aiohttp",
    "websockets",
    "websocket",
    "grpc",
    "boto3",
    "botocore",
    "pycurl",
    "paramiko",
)

#: The core's four subpackages. Each counts as a unit of its own: the core imports none of them,
#: and `import poisson_graph` loads none of them.
SUBPACKAGES = (
    "poisson_graph.git",
    "poisson_graph.setup",
    "poisson_graph.otel",
    "poisson_graph.downstream",
)

PROBE = """
import json, sys
before = set(sys.modules)
import poisson_graph
after = set(sys.modules)
print(json.dumps({
    "new": sorted(after - before),
    "all": sorted(after),
    "stdlib": sorted(sys.stdlib_module_names),
    "has_change": hasattr(poisson_graph, "Change"),
    "has_load_source": hasattr(poisson_graph, "load_source"),
    "public": sorted(n for n in dir(poisson_graph) if not n.startswith("_")),
    "declared": sorted(getattr(poisson_graph, "__all__", [])),
    "kinds_of_public": {
        n: type(getattr(poisson_graph, n)).__name__
        for n in dir(poisson_graph) if not n.startswith("_")
    },
}))
"""


@functools.cache
def fresh_import() -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-I", "-c", PROBE],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def top(name: str) -> str:
    """The unit a module belongs to: one of `SUBPACKAGES`, or else its top-level package."""
    for sub in SUBPACKAGES:
        if name == sub or name.startswith(sub + "."):
            return sub
    return name.split(".", 1)[0]


def test_cs1_19_the_package_is_there_to_be_imported() -> None:
    # The checks below are all "nothing unwanted was loaded", which an empty package passes.
    # This one fails until the package has its record and its loader.
    seen = fresh_import()
    assert seen["has_change"] is True
    assert seen["has_load_source"] is True


def test_cs1_19_import_loads_only_the_standard_library_and_the_package() -> None:
    seen = fresh_import()
    stdlib = set(seen["stdlib"])
    strangers = [
        name for name in seen["new"] if top(name) != "poisson_graph" and top(name) not in stdlib
    ]
    assert strangers == []


def test_cs1_19_import_loads_no_network_module() -> None:
    seen = fresh_import()
    loaded = [name for name in seen["new"] if name in NETWORK_MODULES]
    assert loaded == []


def test_cs1_19_import_loads_no_source() -> None:
    seen = fresh_import()
    adapters = [
        name
        for name in seen["all"]
        if top(name).startswith("poisson_graph.") or top(name) == "tests"
    ]
    assert adapters == []


def test_cs1_48_import_does_not_load_the_kit() -> None:
    seen = fresh_import()
    assert "poisson_graph.testing" not in seen["all"]
    assert "testing" not in seen["public"]
    assert h.kit().ScriptedSource is not None  # and the kit is there when asked for


def test_cs1_31_the_public_names_in_a_fresh_interpreter_are_exactly_the_documented_ones() -> None:
    seen = fresh_import()
    assert seen["declared"] == sorted(h.SURFACE["names"])
    extra = {
        name: kind
        for name, kind in seen["kinds_of_public"].items()
        if name not in h.SURFACE["names"] and kind not in ("module", "_Feature")
    }
    assert extra == {}
    missing = [name for name in h.SURFACE["names"] if name not in seen["public"]]
    assert missing == []


# --- the same rule, read from the source: an import inside a function counts ------------------


def core_files() -> list[Path]:
    root = Path(pu.__file__).parent
    files = sorted(
        p
        for p in root.rglob("*.py")
        if p.name != "testing.py"
        and "testing" not in p.relative_to(root).parts
        and f"poisson_graph.{p.relative_to(root).parts[0]}" not in SUBPACKAGES
    )
    assert files, "no core file was found to read"
    return files


def imported_names(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module)
            names.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_cs1_19_no_core_file_imports_outside_the_standard_library_anywhere() -> None:
    assert hasattr(pu, "load_source")  # there is a core to read
    for path in core_files():
        for name in imported_names(path):
            assert top(name) in sys.stdlib_module_names or top(name) == "poisson_graph", (
                f"{path.name} imports {name}"
            )


def test_cs1_19_no_core_file_imports_a_network_module_anywhere() -> None:
    assert hasattr(pu, "load_source")
    for path in core_files():
        for name in imported_names(path):
            assert name not in NETWORK_MODULES, f"{path.name} imports {name}"


def test_cs1_19_no_core_file_names_the_environment() -> None:
    # CS1.20's other half, read from the source: the core never reads a key, a token or an
    # environment variable.
    assert hasattr(pu, "load_source")
    for path in core_files():
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("environ", "environb", "getenv", "getenvb"), (
                    f"{path.name} line {node.lineno} reads the environment"
                )
            if isinstance(node, ast.ImportFrom) and node.module == "os":
                assert not {a.name for a in node.names} & {
                    "environ",
                    "environb",
                    "getenv",
                    "getenvb",
                }
