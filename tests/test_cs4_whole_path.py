"""The whole path with no partner (CS4.52).

Two `ScriptedSource`s of the source kit, written in the test tree (`tests/outside/sets_sources.py`), are
found by their import paths and driven through `run_poll` and `run_receive`. Their intakes'
changes go through `close_time`, `build`, `next_before` and `to_json`, twice, and the result is
what the test scripted, built by hand from the scripts. The path loads no partner's module and
no adapter, and no file of `poisson_graph` is changed.

The purpose of CS4.52 is that change sets work with no partner's adapter loaded. Our
own adapter ships in the core's own distribution, so its modules can be found once it is
built; what must hold is that the path loads none of them. The path is run in a fresh interpreter,
so the test does not depend on what an earlier test of the same run loaded.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import poisson_graph as pu
from tests import sets_helpers as sh
from tests.outside import sets_sources as scripted
from tests.sets_helpers import S, at

PARTNERS = (
    "datadog",
    "ddtrace",
    "sentry_sdk",
    "ldclient",
    "launchdarkly",
    "launchdarkly_server_sdk",
)
ROOT = Path(__file__).resolve().parent.parent

#: Run in a fresh interpreter: the whole path, then the name of every module it loaded that is a
#: partner's or an adapter's (any module of the core's four subpackages).
FRESH = """
import json, sys
sys.path.insert(0, {root!r})
import tests.test_cs4_whole_path as path
path.whole_path()
partners = {partners!r}
print(json.dumps(sorted(
    name for name in sys.modules
    if name.split(".")[0] in partners or ".".join(name.split(".")[:2]) in ("poisson_graph.git", "poisson_graph.setup", "poisson_graph.otel", "poisson_graph.downstream")
)))
"""


def test_cs4_52_the_core_holds_no_scripted_source() -> None:
    package = Path(pu.__file__).parent
    assert not [
        p for p in package.rglob("*") if "sets_sources" in p.name or "monitor" in p.name.lower()
    ]


def test_cs4_52_two_scripted_sources_through_close_time_build_next_before_and_to_json() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-c", FRESH.format(root=str(ROOT), partners=PARTNERS)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == [], (
        "the whole path loaded a partner's module or an adapter"
    )


def whole_path() -> None:
    """The whole path, with what it must give. Run by the test above in an interpreter of its own."""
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

    close = sets.close_time(
        held, environment="production", before=before, quiet=sh.QUIET, longest_wait=sh.LONGEST
    )
    assert close == sets.Close(at=at(22), by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    first = sets.build(
        held,
        environment="production",
        before=before,
        close=close,
        approximate_within=sh.WIDTH,
        intakes=first_intakes,
        sources=infos,
    )

    v1 = scripted.change(
        "pricing",
        "code_deploy",
        "v0",
        "v1",
        source="repo",
        id="push-1",
        minutes=5,
        precision="exact",
    )
    v2 = pu.join(
        [
            scripted.change(
                "pricing",
                "code_deploy",
                "v1",
                "v2",
                source="repo",
                id="push-2",
                minutes=12,
                precision="exact",
            ),
            scripted.change(
                "pricing",
                "code_deploy",
                "v1",
                "v2",
                source="monitor",
                id="dep-81c2",
                minutes=12,
                precision="minute",
                evidence=pu.Evidence(word="Stable", detail={"checks": 3}),
            ),
        ]
    ).changes[0]
    config = scripted.change(
        "pricing",
        "config",
        "c0",
        "c1",
        source="monitor",
        id="cfg-7",
        minutes=21,
        precision="approximate",
    )

    (candidate,) = first.candidates
    assert (candidate.service, candidate.kind, candidate.before, candidate.after) == (
        "pricing",
        "code_deploy",
        "v0",
        "v2",
    )
    assert [s.change for s in candidate.steps] == [v1, v2]
    assert [(s.at, s.precision, s.late) for s in candidate.steps] == [
        (at(5), "exact", False),
        (at(12), "exact", False),
    ]
    assert (candidate.versions, candidate.sources, candidate.breaks) == (
        ("v1",),
        ("repo", "monitor"),
        (),
    )
    assert [(h.change, h.reason) for h in first.held] == [(config, "straddles_close")]
    assert (
        first.rolled_back == ()
        and first.gaps == ()
        and first.refusals == ()
        and first.conflicts == ()
    )
    first_text = sets.to_json(first)
    assert json.loads(first_text)["id"] == first.id == sh.expected_id(first)

    point = sets.next_before(first)
    assert (point.at, point.ref, sh.versions_of(point)) == (at(22), first.id, {sh.PRICING: "v2"})

    second_intake = pu.run_poll(repo, since=at(40), until=at(60))
    assert [c.service for c in second_intake.changes] == ["search"]
    held += list(second_intake.changes)
    close = sets.close_time(
        held, environment="production", before=point, quiet=sh.QUIET, longest_wait=sh.LONGEST
    )
    assert close == sets.Close(at=at(60), by="quiet", quiet=sh.QUIET, longest_wait=sh.LONGEST)
    second = sets.build(
        held,
        environment="production",
        before=point,
        close=close,
        approximate_within=sh.WIDTH,
        intakes=[*first_intakes, second_intake],
        sources=infos,
    )

    (candidate,) = second.candidates
    assert (candidate.service, candidate.before, candidate.after, candidate.late) == (
        "search",
        "s0",
        "s1",
        False,
    )
    assert [(h.change, h.reason) for h in second.held] == [(config, "straddles_before")]
    assert [(g.source, g.since, g.until, g.why) for g in second.gaps] == [
        ("monitor", at(40), at(60), "not_polled")
    ]
    second_text = sets.to_json(second)
    assert sets.from_json(second_text) == second
    assert sets.from_json(first_text) == first
    assert sets.to_json(first) == first_text
