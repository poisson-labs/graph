"""The whole path with no partner (CS4.52; the plan's rule 4).

Two of CS1's `ScriptedSource`, written in the test tree (`tests/outside/sets_sources.py`), are
found by their import paths and driven through `run_poll` and `run_receive`. Their intakes'
changes go through `close_time`, `build`, `next_before` and `to_json`, twice, and the result is
what the test scripted, built by hand from the scripts. No adapter is installed, no partner's
module is imported, and no file of `poisson_upstream` is changed.

Frozen by Session A; Session B changes none.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import poisson_upstream as pu
from tests import sets_helpers as sh
from tests.outside import sets_sources as scripted
from tests.sets_helpers import S, at

PARTNERS = ("hud", "datadog", "ddtrace", "sentry_sdk", "ldclient", "launchdarkly", "launchdarkly_server_sdk")
ADAPTERS = ("poisson_upstream_git", "poisson_upstream_hud", "poisson_upstream_otel", "poisson_upstream_setup")


def test_cs4_52_no_adapter_and_no_partner_is_installed() -> None:
    for name in (*ADAPTERS, *PARTNERS):
        assert importlib.util.find_spec(name) is None, name
    installed = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
    assert not [n for n in installed if n.startswith("poisson-upstream-")]
    package = Path(pu.__file__).parent
    assert not [p for p in package.rglob("*") if "sets_sources" in p.name or "monitor" in p.name.lower()]


def test_cs4_52_two_scripted_sources_through_close_time_build_next_before_and_to_json() -> None:
    sets = S()
    repo = pu.load_source("tests.outside.sets_sources:REPO")
    monitor = pu.load_source("tests.outside.sets_sources:MONITOR")

    first_intakes = [
        pu.run_poll(repo, since=at(-60), until=at(40)),
        pu.run_receive(monitor, headers={"X-Signature": "scripted"}, body=scripted.PUSH_BODY),
        pu.run_poll(monitor, since=at(-60), until=at(40)),
    ]
    assert [len(i.changes) for i in first_intakes] == [2, 1, 1]
    assert all(i.error is None and i.refused == () for i in first_intakes)
    held: list[Any] = [c for i in first_intakes for c in i.changes]
    infos = [repo.info, monitor.info]
    before = sh.before_point({sh.PRICING: "v0"})

    close = sets.close_time(held, environment="production", before=before, quiet=sh.QUIET, longest_wait=sh.LONGEST)
    assert close == sets.Close(at=at(22), by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    first = sets.build(held, environment="production", before=before, close=close, approximate_within=sh.WIDTH,
                       intakes=first_intakes, sources=infos)

    v1 = scripted.change("pricing", "code_deploy", "v0", "v1", source="repo", id="push-1", minutes=5, precision="exact")
    v2 = pu.join([
        scripted.change("pricing", "code_deploy", "v1", "v2", source="repo", id="push-2", minutes=12, precision="exact"),
        scripted.change("pricing", "code_deploy", "v1", "v2", source="monitor", id="dep-81c2", minutes=12, precision="minute",
                        evidence=pu.Evidence(word="Stable", detail={"checks": 3})),
    ]).changes[0]
    config = scripted.change("pricing", "config", "c0", "c1", source="monitor", id="cfg-7", minutes=21, precision="approximate")

    (candidate,) = first.candidates
    assert (candidate.service, candidate.kind, candidate.before, candidate.after) == ("pricing", "code_deploy", "v0", "v2")
    assert [s.change for s in candidate.steps] == [v1, v2]
    assert [(s.at, s.precision, s.late) for s in candidate.steps] == [(at(5), "exact", False), (at(12), "exact", False)]
    assert (candidate.versions, candidate.sources, candidate.breaks) == (("v1",), ("repo", "monitor"), ())
    assert [(h.change, h.reason) for h in first.held] == [(config, "straddles_close")]
    assert first.rolled_back == () and first.gaps == () and first.refusals == () and first.conflicts == ()
    first_text = sets.to_json(first)
    assert json.loads(first_text)["id"] == first.id == sh.expected_id(first)

    point = sets.next_before(first)
    assert (point.at, point.ref, sh.versions_of(point)) == (at(22), first.id, {sh.PRICING: "v2"})

    second_intake = pu.run_poll(repo, since=at(40), until=at(60))
    assert [c.service for c in second_intake.changes] == ["search"]
    held += list(second_intake.changes)
    close = sets.close_time(held, environment="production", before=point, quiet=sh.QUIET, longest_wait=sh.LONGEST)
    assert close == sets.Close(at=at(60), by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    second = sets.build(held, environment="production", before=point, close=close, approximate_within=sh.WIDTH,
                        intakes=[*first_intakes, second_intake], sources=infos)

    (candidate,) = second.candidates
    assert (candidate.service, candidate.before, candidate.after, candidate.late) == ("search", "s0", "s1", False)
    assert [(h.change, h.reason) for h in second.held] == [(config, "straddles_before")]
    assert [(g.source, g.since, g.until, g.why) for g in second.gaps] == [("monitor", at(40), at(60), "not_polled")]
    second_text = sets.to_json(second)
    assert sets.from_json(second_text) == second
    assert sets.from_json(first_text) == first
    assert sets.to_json(first) == first_text

    assert not [m for m in sys.modules if m.split(".")[0] in PARTNERS or m.split(".")[0] in ADAPTERS]

