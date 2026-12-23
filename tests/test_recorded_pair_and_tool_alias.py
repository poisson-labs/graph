"""The unit of a pair that is run as a recording, and a run's tool found by its alias."""

from __future__ import annotations

import poisson_graph.map as sysmap
from tests.public_form_helpers import DEPENDS, T1, full_map, seen_edge, seen_node


def test_a_pair_run_as_a_recording_keeps_its_unit() -> None:
    m = full_map({**DEPENDS, "api": {**DEPENDS["api"], "run": "recording"}})
    pins = {(p.service, p.kind): p for p in sysmap.pin_nodes(m, measured=[])}
    assert pins[("api", "code_deploy")].how == "recording"
    assert pins[("api", "code_deploy")].units == ("api",)


def test_run_reach_finds_a_tool_by_its_alias() -> None:
    m = full_map()
    tool = seen_node("tool", "search", names=("find",))
    m = sysmap.merge(
        m, edges=[seen_edge("tool:search", "service:api", relation="served_by")], nodes=[tool]
    )
    run = sysmap.run_reach(m, scenario="refund", at=T1, tools=["find"])
    assert run.nodes == frozenset({"tool:search"})
