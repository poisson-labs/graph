"""DWN1.27, as Taylor's ruling 2 of 2026-11-20 reads it: `declared` holds the agent's table even
when the system's name is not a plain identifier (§9.5: "each node made from a `[depends]`
table").

GR1 names the agent's node after the system, not after its table: `agent:` and the system's name
when that name is an identifier, and `agent:` and the name's hash when it is not. So for system
"Sys Flow" with table "the-agent" the agent's node is `agent:sha256:...` of "Sys Flow", and for
system "SYS_FLOW" (an identifier, but not plain) it is `agent:SYS_FLOW`. The agent's table is
listed under that id, with its own `cited` as written, sorted; never under the table's name and
never under a hash the map does not use.

Added by the session that carried out ruling 2. The plain system is the control: there the
agent's table is named as the system and the answer was right before the ruling too.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D

AGENT_CITED = ["the-repo:agent/main.py:7", "the-repo:agent/main.py:3"]
PRICING_CITED = ["the-repo:agent/tools.py:12", "pricing-service:app/routes.py:40"]
SPACED = "agent:sha256:" + hashlib.sha256(b"Sys Flow").hexdigest()


def _setup(system: str, table: str) -> str:
    return b.toml(
        {
            "system": system,
            "depends": {
                table: {
                    "kind": "agent",
                    "repo": "the-repo",
                    "version_from": "git",
                    "cited": AGENT_CITED,
                },
                "pricing": {
                    "kind": "service",
                    "tools": ["quote"],
                    "repo": "pricing-service",
                    "version_from": "git",
                    "cited": PRICING_CITED,
                },
                "the-model": {
                    "kind": "model",
                    "version_from": "measurement",
                    "cited": ["the-repo:agent/model.toml:1"],
                },
            },
            "scenarios": ["refund"],
        }
    )


@pytest.mark.parametrize(
    "system,table,agent_id",
    [
        ("Sys Flow", "the-agent", SPACED),
        ("SYS_FLOW", "the-agent", "agent:SYS_FLOW"),
        ("sys-flow", "sys-flow", "agent:sys-flow"),
    ],
    ids=["spaced-hashed", "identifier-not-plain", "plain-control"],
)
def test_dwn1_27_declared_holds_the_agent_s_table_under_the_agent_s_node_id_whatever_the_system_s_name(
    system: str, table: str, agent_id: str, tmp_path: Path
) -> None:
    text = _setup(system, table)
    root = b.checkout(tmp_path / "h")
    (root / b.SETUP_NAME).write_text(text)
    answer = b.ask(b.node("pricing"), setup=root / b.SETUP_NAME)
    want = {
        agent_id: sorted(AGENT_CITED),
        "model:the-model": ["the-repo:agent/model.toml:1"],
        "service:pricing": sorted(PRICING_CITED),
    }
    got = b.doc(answer)
    assert got["declared"] == want, (
        "the agent's table is left out, or listed under an id the map does not use"
    )
    assert list(got["declared"]) == sorted(want)
    assert {k: list(v) for k, v in answer.declared.items()} == want
    agents = [n for n in answer.map.nodes if n.kind == "agent"]
    assert len(agents) == 1 and agents[0].id == agent_id, "the expected id is not the map's agent"
    assert table in agents[0].names or agents[0].name == table, (
        "the map's agent does not answer to its table's name"
    )
    ids = {n.id for n in answer.map.nodes}
    assert set(got["declared"]) <= ids
    assert len(got["declared"]) == len(ref.setup_parts(text)[1]), "a table is missing from declared"
    if table != system:
        assert f"agent:{table}" not in got["declared"]
    # the frozen reference, as ruling 2 changed it, gives the same envelope, byte for byte
    home, home_from = ref.home_of(ref.setup_parts(text)[1], repos_name=None, home=None)
    reference = ref.envelope(ask="node", setup=text, name="pricing", home=home, home_from=home_from)
    assert D().to_json(answer) == reference
    assert D().from_json(reference) == answer
