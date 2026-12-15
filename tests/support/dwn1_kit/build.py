"""The door to the package under test, the fixtures, and the one way a test puts an ask.

The package is reached through `D()` when a test runs, so a missing package fails the test that
needs it and nothing fails at collection.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PACKAGE = "poisson_graph.downstream"
KIT = Path(__file__).parent
FIX = KIT.parent.parent / "fixtures" / "downstream"
SURFACE = json.loads((KIT / "surface.json").read_text())

ENV = "local"
MIN_RUNS = 30
AS_OF = datetime(2026, 11, 12, 10, 0, 0, tzinfo=UTC)
SETUP_NAME = "poisson.toml"


def D() -> Any:
    """The package under test."""
    return importlib.import_module(PACKAGE)


def G() -> Any:
    """The system map's module, which every expected walk is worked out with."""
    return importlib.import_module("poisson_graph.map")


def at(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text.replace("Z", "+00:00"))


def read(name: str) -> Any:
    return json.loads((FIX / name).read_text())


def text(name: str) -> str:
    return (FIX / name).read_text()


def names(folder: str, ending: str) -> list[str]:
    return sorted(p.name for p in (FIX / folder).iterdir() if p.name.endswith(ending))


def refusals() -> tuple[type[BaseException], ...]:
    """What a reader may raise for a document it refuses: the system map's `InvalidMap` (a
    `ValueError`) or one of this package's own errors. No one class is fixed for the envelope's
    reader."""
    import poisson_graph as pu

    return (ValueError, pu.ChangeError)


def node(name: str, kind: str | None = None) -> Any:
    return D().AskNode(name=name, change_kind=kind)


def files(*paths: Any, pairs: Any = ()) -> Any:
    return D().AskFiles(
        paths=tuple(str(p) for p in paths), repo_paths=tuple(tuple(p) for p in pairs)
    )


def tree(since: str | None = None) -> Any:
    return D().AskWorkingTree(since=since)


def pull(repo: str | None = None, base: str | None = None, head: str | None = None) -> Any:
    return D().AskPullRequest(repo=repo, base=base, head=head)


def ask(
    what: Any,
    *,
    setup: Any = None,
    map_file: Any = None,
    repos: Mapping[str, Any] | None = None,
    home: str | None = None,
    layer: Any = None,
    core_changed_at: datetime | None = None,
    environment: Any = ENV,
    min_runs: int = MIN_RUNS,
    as_of: Any = AS_OF,
) -> Any:
    """`downstream`, with the suite's usual values for what a test does not vary. With a map file
    the environment and the confirmation time are `None`, as `downstream` requires."""
    if map_file is not None and setup is None:
        environment = None if environment == ENV else environment
        as_of = None if as_of == AS_OF else as_of
    return D().downstream(
        setup=None if setup is None else str(setup),
        map_file=None if map_file is None else str(map_file),
        ask=what,
        environment=environment,
        repos={k: str(v) for k, v in (repos or {}).items()},
        home=home,
        layer=None if layer is None else str(layer),
        core_changed_at=core_changed_at,
        min_runs=min_runs,
        as_of=as_of,
    )


def doc(answer: Any) -> dict[str, Any]:
    """An answer as the plain document its JSON holds."""
    return json.loads(D().to_json(answer))


def place_setup(folder: Path, example: str = "demo", *, name: str = SETUP_NAME) -> Path:
    """Copy an example's setup file into a folder, and give the path."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(text(f"{example}/poisson.toml") if "/" not in example else text(example))
    return target


RUNNER = "import sys\n{guard}from poisson_graph.cli import main\nsys.exit(main())\n"
GUARD = (
    "import socket\n"
    "def _no(*a, **k):\n"
    "    open({log!r}, 'a').write('socket\\n'); raise OSError('no network in this test')\n"
    "for _n in ('socket', 'create_connection', 'getaddrinfo', 'socketpair', 'create_server'):\n"
    "    setattr(socket, _n, _no)\n"
)


def command(
    *args: Any, cwd: Path, env: Mapping[str, str] | None = None, socket_log: Path | None = None
) -> Any:
    """Run `poisson-graph downstream` as its console script would: the dispatcher's `main`, in a
    fresh interpreter, with the environment the test set."""
    guard = "" if socket_log is None else GUARD.format(log=str(socket_log))
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(
        [sys.executable, "-c", RUNNER.format(guard=guard), "downstream", *[str(a) for a in args]],
        cwd=cwd,
        env=full,
        capture_output=True,
        timeout=180,
        check=False,
    )


def the_line(done: Any) -> dict[str, Any]:
    """The one envelope on the command's standard output: exactly one line and a newline."""
    out = done.stdout.decode("utf-8")
    assert out.endswith("\n") and out.count("\n") == 1, (
        f"standard output is not exactly one line: {out[:200]!r}"
    )
    return json.loads(out[:-1])


def checkout(folder: Path, example: str | None = None) -> Path:
    """A folder that looks like a checkout to the home-checkout rule: it holds a `.git`
    entry. No git is run in it. With `example`, the example's setup file is put at its top."""
    (folder / ".git").mkdir(parents=True, exist_ok=True)
    if example is not None:
        place_setup(folder, example)
    return folder


def demo_checkouts(base: Path) -> tuple[Path, dict[str, Path]]:
    """The demo laid out on disk: its setup file in a checkout of cs-agents, and all three repos
    mapped. Gives the setup file and the mapping."""
    repos = {
        name: checkout(base / name) for name in ("cs-agents", "pricing-service", "booking-service")
    }
    return place_setup(repos["cs-agents"], "demo"), repos


def toml(value: Mapping[str, Any]) -> str:
    """A setup file's text from plain values: `system`, `depends` and `scenarios`. Enough TOML
    for a generated declaration: text, whole numbers, true and false, lists, and tables."""

    def one(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v)
        if isinstance(v, str):
            return json.dumps(v)
        if isinstance(v, (list, tuple)):
            return "[" + ", ".join(one(x) for x in v) + "]"
        raise TypeError(f"no TOML for {type(v).__name__}")

    def key(k: str) -> str:
        return k if k.replace("-", "").replace("_", "").isalnum() and k.isascii() else json.dumps(k)

    def table(path: list[str], body: Mapping[str, Any]) -> list[str]:
        lines = ["[" + ".".join(key(p) for p in path) + "]"]
        lines += [f"{key(k)} = {one(v)}" for k, v in body.items() if not isinstance(v, Mapping)]
        lines.append("")
        for k, v in body.items():
            if isinstance(v, Mapping):
                lines += table([*path, k], v)
        return lines

    lines = table(["system"], {"name": value["system"]})
    for name, body in value.get("depends", {}).items():
        lines += table(["depends", name], body)
    for scenario in value.get("scenarios", []):
        lines += ["[[scenarios]]", f"id = {one(scenario)}", ""]
    return "\n".join(lines)


def stored_map(*, public: bool = False) -> str:
    """A full `poisson.system_map/1` document as the product would store it: the platform's map
    with its rows, an edge our own traces saw, one a partner stated, and stale marks."""
    from tests import map_helpers as mh

    g = G()
    m = mh.mod_map("platform")
    m = g.merge(
        m,
        edges=[
            mh.edge_obj(mh.seen_edge("service:tools-svc", "service:orders", "calls", count=4)),
            mh.edge_obj(
                mh.seen_edge(
                    "service:orders",
                    "service:rates",
                    "calls",
                    origin="partner",
                    source="hub",
                    count=2,
                )
            ),
        ],
        nodes=[],
    )
    m = g.mark_stale(
        m,
        touched={"platform": [("services/tools/rates_client.py", at("2026-11-12T10:30:00Z"))]},
        changed_at={},
    )
    return g.to_json(g.public_map(m) if public else m)


BLOCK = (
    "import sys\n"
    "class _NoNetwork:\n"
    "    def find_spec(self, name, path=None, target=None):\n"
    "        if name in {names!r}:\n"
    "            raise ImportError('no network module in this test: ' + name)\n"
    "        return None\n"
    "for _name in {names!r}:\n"
    "    sys.modules.pop(_name, None)\n"
    "sys.meta_path.insert(0, _NoNetwork())\n"
)


def offline_command(
    *args: Any, cwd: Path, names: tuple[str, ...], env: Mapping[str, str] | None = None
) -> Any:
    """`command`, in an interpreter where every network module named cannot be imported."""
    full = dict(os.environ)
    full.update(env or {})
    code = BLOCK.format(names=tuple(names)) + RUNNER.format(guard="")
    return subprocess.run(
        [sys.executable, "-c", code, "downstream", *[str(a) for a in args]],
        cwd=cwd,
        env=full,
        capture_output=True,
        timeout=180,
        check=False,
    )
