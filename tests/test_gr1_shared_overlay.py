"""How a shared node's version is run, on fixed declarations.

A shared node is `overlay` when a node that has a unit (an agent, a service or a job) uses it
through unreleased `uses` edges, directly or through other shared nodes; otherwise it is
`outside`, because no unit runs it. Shared and channel nodes have no unit of their own. Each case
is checked against the module and against the reference, so it does not depend on what the
generated declarations happen to hold.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

AGENT: dict[str, Any] = {
    "kind": "agent",
    "repo": "r0",
    "version_from": "git",
    "paths": ["agent"],
    "tools": [],
    "cited": ["r0:src/sys/main.py:1"],
}


def shared(name: str, *, uses: list[str] | None = None) -> dict[str, Any]:
    table: dict[str, Any] = {
        "kind": "shared",
        "form": "path",
        "repo": "r0",
        "paths": [f"libs/{name}"],
        "version_from": "git",
        "cited": [f"r0:src/{name}/main.py:1"],
    }
    if uses is not None:
        table["uses"] = uses
    return table


def service(name: str, **keys: Any) -> dict[str, Any]:
    return {
        "kind": "service",
        "repo": name,
        "tools": [f"{name}_tool"],
        "version_from": "git",
        "cited": [f"{name}:app.py:1"],
        **keys,
    }


def args(depends: dict[str, Any]) -> dict[str, Any]:
    return mh.args_of({"system": {"name": "sys"}, "depends": {"sys": AGENT, **depends}})


# The issue's case: sh3 is used only by sh4, and nothing uses sh4.
ISSUE = {"sh3": shared("sh3"), "sh4": shared("sh4", uses=["sh3"])}
# A chain that reaches a unit: base is used by middle, middle by the api service.
CHAIN = {
    "base": shared("base"),
    "middle": shared("middle", uses=["base"]),
    "api": service("api", uses=["middle"]),
}
# The api service uses the shared node itself.
DIRECT = {"lib": shared("lib"), "api": service("api", uses=["lib"])}
# The api service uses the shared node only through an exact pin in its own lockfile.
RELEASED = {
    "lib": shared("lib"),
    "api": service("api", uses_release=["lib"], cites={"lib": {"dependent": ["api:uv.lock:3"]}}),
}
# Two shared nodes that use each other, and no unit uses either.
CYCLE = {"one": shared("one", uses=["two"]), "two": shared("two", uses=["one"])}

CASES = [
    pytest.param(ISSUE, {"shared:sh3": "outside", "shared:sh4": "outside"}, id="used-only-by-an-unused-shared-node"),
    pytest.param(CHAIN, {"shared:base": "overlay", "shared:middle": "overlay"}, id="chain-that-reaches-a-service"),
    pytest.param(DIRECT, {"shared:lib": "overlay"}, id="used-directly-by-a-service"),
    pytest.param(RELEASED, {"shared:lib": "outside"}, id="used-only-through-a-released-edge"),
    pytest.param(CYCLE, {"shared:one": "outside", "shared:two": "outside"}, id="cycle-that-no-unit-uses"),
]  # fmt: skip


def hows(m: dict[str, Any]) -> dict[str, list[str]]:
    return {n["id"]: [v["how"] for v in n["versions"]] for n in m["nodes"] if n["kind"] == "shared"}


@pytest.mark.parametrize(("depends", "expected"), CASES)
def test_a_shared_node_is_overlay_only_when_a_unit_uses_it(
    depends: dict[str, Any], expected: dict[str, str]
) -> None:
    given = args(copy.deepcopy(depends))
    got = mh.doc(M().from_setup(**copy.deepcopy(given)))
    want = ref.from_setup(**copy.deepcopy(given))
    assert hows(got) == {node: [how] for node, how in expected.items()}
    assert hows(want) == {node: [how] for node, how in expected.items()}
    mh.same(got, want)


def test_the_released_case_has_a_released_edge() -> None:
    edges = mh.doc(M().from_setup(**args(copy.deepcopy(RELEASED))))["edges"]
    assert [e["released"] for e in edges if e["relation"] == "uses"] == [True]
