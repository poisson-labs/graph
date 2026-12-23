"""The unit of a prompt whose readers were seen only in traces: the agent's, as for a prompt nothing
reads, because no reader has a unit of its own."""

from __future__ import annotations

from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import map_reference as ref
from tests.public_form_helpers import DEPENDS, doc, full_map, seen_edge, seen_node

PROMPT = {
    "kind": "prompt",
    "cited": ["app:prompts/greeting.txt:1"],
    "repo": "app",
    "files": ["prompts/greeting.txt"],
    "version_from": "setup",
    "read": "hash",
    "core": False,
}


def _declared(*readers: str, **agent: Any) -> Any:
    """The map of a prompt that these tables read; `agent` is added to the agent's table."""
    tables = {name: dict(table) for name, table in DEPENDS.items()}
    tables["bot"].update(agent)
    for name in readers:
        tables[name]["reads"] = ["greeting"]
    return full_map({**tables, "greeting": PROMPT})


def _read_in_traces(m: Any, *services: str) -> Any:
    """The map after traces show services with no table reading the prompt."""
    return sysmap.merge(
        m,
        edges=[seen_edge(f"service:{s}", "prompt:greeting", relation="reads") for s in services],
        nodes=[seen_node("service", s) for s in services],
    )


def _pin(m: Any) -> tuple[str, tuple[str, ...]]:
    """How the prompt is run and its units, held against the reference."""
    (got,) = [p for p in sysmap.pin_nodes(m, measured=[]) if p.service == "greeting"]
    (want,) = [p for p in ref.pin_nodes(doc(m), measured=[]) if p["service"] == "greeting"]
    assert (got.kind, got.how, list(got.units)) == (want["kind"], want["how"], want["units"])
    return got.how, got.units


def test_a_prompt_nothing_reads_runs_in_the_agents_unit() -> None:
    assert _pin(_declared()) == ("tree", ("bot",))


def test_a_prompt_read_only_by_a_node_seen_only_in_traces_keeps_a_unit() -> None:
    m = _read_in_traces(_declared(), "worker")
    assert {n.id: n.unit for n in m.nodes}["service:worker"] is None
    assert _pin(m) == ("tree", ("bot",)), "the prompt's pair is run in no unit"


def test_a_prompt_read_by_several_nodes_seen_only_in_traces_has_the_agents_unit_once() -> None:
    assert _pin(_read_in_traces(_declared(), "worker", "mailer")) == ("tree", ("bot",))


@pytest.mark.parametrize(
    ("readers", "want"),
    [
        (("bot",), ("tree", ("bot",))),
        (("api",), ("container", ("api",))),
        (("bot", "api"), ("overlay", ("api", "bot"))),
    ],
)
def test_a_reader_seen_in_traces_beside_a_declared_one_changes_no_unit(
    readers: tuple[str, ...], want: tuple[str, tuple[str, ...]]
) -> None:
    m = _declared(*readers)
    assert _pin(m) == want
    assert _pin(_read_in_traces(m, "worker")) == want


def test_the_agents_own_unit_key_is_the_prompts_unit() -> None:
    m = _declared(unit="backend")
    assert _pin(m) == ("tree", ("backend",))
    assert _pin(_read_in_traces(m, "worker")) == ("tree", ("backend",))


def test_the_agent_of_a_file_with_no_agent_table_gives_the_prompt_its_name() -> None:
    m = full_map({"api": DEPENDS["api"], "greeting": PROMPT})
    assert _pin(m) == ("tree", ("bot",))
    assert _pin(_read_in_traces(m, "worker")) == ("tree", ("bot",))


def test_new_traces_change_no_entry_of_the_pin_list_but_add_the_service_they_saw() -> None:
    m = _declared()
    before = sysmap.pin_nodes(m, measured=[])
    after = sysmap.pin_nodes(_read_in_traces(m, "worker"), measured=[])
    assert set(before) < set(after)
    assert {(p.service, p.how, p.units) for p in set(after) - set(before)} == {
        ("worker", "outside", ())
    }
