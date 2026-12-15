"""The whole path (CS1.40): a source written in the test tree, outside `poisson_graph`, is
found by its import path and driven through every `run_*` function and `join`, with no file of
the package changed, and the result is what the test scripted.

The source is `tests/outside/acme.py`, an adapter for a made-up deploy service. Everything
expected below is built by hand from the public names, not by calling the adapter's own code.

The last test runs the whole path in a fresh interpreter and asks what it loaded there. What the
test run's own process has loaded depends on which tests ran before it, so it is not read.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests.outside import acme

SECRET = "test-secret-for-the-acme-fake"
SINCE, UNTIL = h.at(-30), h.at(60)

DEPLOYS = [
    {
        "id": "d1",
        "service": "pricing",
        "env": "production",
        "from": "aaa1",
        "to": "bbb2",
        "at": h.at(3),
    },
    {
        "id": "d2",
        "service": "search",
        "env": "production",
        "from": "ccc3",
        "to": "ddd4",
        "at": h.at(10),
    },
    {
        "id": "d3",
        "service": "pricing",
        "env": "staging",
        "from": "aaa1",
        "to": "bbb2",
        "at": h.at(-20),
    },
    {
        "id": "d4",
        "service": "pricing",
        "env": "production",
        "from": "bbb2",
        "to": "eee5",
        "at": h.at(120),
    },
]
IMAGES = {
    "aaa1": "registry/pricing:aaa1",
    "bbb2": "registry/pricing:bbb2",
    "ddd4": "registry/search:ddd4",
}
VERDICTS = {"bbb2": "Stable"}

PARTNERS = ("ddtrace", "datadog", "sentry_sdk", "ldclient", "launchdarkly")
ROOT = Path(__file__).resolve().parent.parent

#: Run in a fresh interpreter: the whole path, then the name of every module it loaded that is a
#: partner's or an adapter's (any module of the core's four subpackages).
FRESH = """
import json, sys
sys.path.insert(0, {root!r})
import tests.test_cs1_whole_path as path
path.whole_path()
partners = {partners!r}
print(json.dumps(sorted(
    name for name in sys.modules
    if name.split(".")[0] in partners or ".".join(name.split(".")[:2]) in ("poisson_graph.git", "poisson_graph.setup", "poisson_graph.otel", "poisson_graph.downstream")
)))
"""


def loaded() -> Any:
    return pu.load_source(
        "tests.outside.acme:AcmeDeploys",
        settings={"deploys": DEPLOYS, "secret": SECRET, "images": IMAGES, "verdicts": VERDICTS},
    )


def scripted(deploy_id: str, *, pinnable: frozenset[str]) -> Any:
    d = next(d for d in DEPLOYS if d["id"] == deploy_id)
    return pu.Change(
        service=d["service"],
        kind="code_deploy",
        environment=d["env"],
        before=d["from"],
        after=d["to"],
        scope=pu.Scope(fraction=1.0, random=None),
        pinnable=pinnable,
        sightings=(
            pu.Sighting(
                source="acme", id=d["id"], effective_at=d["at"], precision="minute", evidence=None
            ),
        ),
    )


def d1() -> Any:
    return scripted("d1", pinnable=h.BOTH)


def d2() -> Any:
    return scripted("d2", pinnable=frozenset({"after"}))


def d3() -> Any:
    return scripted("d3", pinnable=h.BOTH)


def push(deploy_id: str, *, secret: str = SECRET) -> tuple[dict[str, str], bytes]:
    body = f"deploy:{deploy_id}".encode()
    return {"X-Acme-Signature": acme.sign(secret, body), "Content-Type": "text/plain"}, body


def test_cs1_40_the_source_lives_outside_the_package_and_is_found_by_its_import_path() -> None:
    package = Path(pu.__file__).resolve().parent
    assert package not in Path(acme.__file__).resolve().parents
    assert not [p for p in package.rglob("*") if "acme" in p.name.lower()]
    source = loaded()
    assert isinstance(source.source, acme.AcmeDeploys)
    assert source.info == pu.SourceInfo(
        name="acme",
        kinds=frozenset({"code_deploy"}),
        modes=frozenset({"poll", "push"}),
        precision="minute",
        pins=True,
        judges=True,
    )


def test_cs1_40_a_poll_gives_what_the_test_scripted() -> None:
    intake = pu.run_poll(h.handle(loaded()), since=SINCE, until=UNTIL)
    assert intake == pu.Intake(
        source="acme", changes=(d3(), d1(), d2()), refused=(), error=None, covered=(SINCE, UNTIL)
    )


def test_cs1_40_a_signed_push_gives_what_the_test_scripted() -> None:
    headers, body = push("d1")
    intake = pu.run_receive(h.handle(loaded()), headers=headers, body=body)
    assert intake == pu.Intake(source="acme", changes=(d1(),), refused=(), error=None, covered=None)


def test_cs1_40_a_push_signed_with_the_wrong_secret_is_refused() -> None:
    headers, body = push("d1", secret="not-the-secret")
    intake = pu.run_receive(h.handle(loaded()), headers=headers, body=body)
    assert (intake.changes, intake.error, intake.covered) == ((), None, None)
    assert len(intake.refused) == 1


def test_cs1_40_pins_are_what_the_test_scripted() -> None:
    source = h.handle(loaded())
    assert pu.run_pin(source, change=d1(), side="before") == pu.Pin(
        side="before", kind="image", ref="registry/pricing:aaa1"
    )
    assert pu.run_pin(source, change=d1(), side="after") == pu.Pin(
        side="after", kind="image", ref="registry/pricing:bbb2"
    )
    assert pu.run_pin(source, change=d2(), side="after") == pu.Pin(
        side="after", kind="image", ref="registry/search:ddd4"
    )
    assert (
        pu.run_pin(source, change=h.change(after="zzz9", pinnable={"after"}), side="after") is None
    )
    with pytest.raises(ValueError):
        pu.run_pin(source, change=d2(), side="before")


def test_cs1_40_evidence_is_what_the_test_scripted() -> None:
    source = h.handle(loaded())
    assert pu.run_evidence(source, change=d1()) == pu.Evidence(
        word="Stable", detail={"checks": 3, "failed": []}
    )
    assert pu.run_evidence(source, change=d2()) is None


def test_cs1_40_the_whole_path_ends_in_the_join_the_test_scripted() -> None:
    source = h.handle(loaded())
    polled = pu.run_poll(source, since=SINCE, until=UNTIL)
    headers, body = push("d1")
    pushed = pu.run_receive(source, headers=headers, body=body)
    from_git = pu.Change(
        service="pricing",
        kind="code_deploy",
        environment="production",
        before="aaa1",
        after="bbb2",
        scope=pu.Scope(fraction=1.0, random=None),
        pinnable=frozenset(),
        sightings=(
            pu.Sighting(
                source="git",
                id="push-88",
                effective_at=h.at(2, 30),
                precision="exact",
                evidence=None,
            ),
        ),
    )

    joined = pu.join([*polled.changes, *pushed.changes, from_git])

    seen_by_both = pu.Change(
        service="pricing",
        kind="code_deploy",
        environment="production",
        before="aaa1",
        after="bbb2",
        scope=pu.Scope(fraction=1.0, random=None),
        pinnable=h.BOTH,
        sightings=(
            pu.Sighting(
                source="git",
                id="push-88",
                effective_at=h.at(2, 30),
                precision="exact",
                evidence=None,
            ),
            pu.Sighting(
                source="acme", id="d1", effective_at=h.at(3), precision="minute", evidence=None
            ),
        ),
    )
    assert joined.changes == (d3(), seen_by_both, d2())
    assert joined.conflicts == ()
    assert joined.changes[1].sources == ("git", "acme")
    assert (joined.changes[1].effective_at, joined.changes[1].precision) == (h.at(2, 30), "exact")

    for c in joined.changes:
        assert pu.from_json(pu.to_json(c)) == c
        assert pu.public(c) == c  # no evidence rode on any sighting


def test_cs1_40_the_adapter_passes_the_kit_an_adapter_author_runs() -> None:
    headers, body = push("d1")
    report = h.kit().check_source(
        loaded(), sample_push=(headers, body), window=(SINCE, UNTIL), markers=[SECRET]
    )
    assert report.failed == ()
    assert set(report.passed) == {str(n) for n in range(1, 11)}
    assert len(report.passed) == 10


def whole_path() -> None:
    """Every step of the acceptance above. Run by the test below in an interpreter of its own."""
    test_cs1_40_the_source_lives_outside_the_package_and_is_found_by_its_import_path()
    test_cs1_40_a_poll_gives_what_the_test_scripted()
    test_cs1_40_a_signed_push_gives_what_the_test_scripted()
    test_cs1_40_a_push_signed_with_the_wrong_secret_is_refused()
    test_cs1_40_pins_are_what_the_test_scripted()
    test_cs1_40_evidence_is_what_the_test_scripted()
    test_cs1_40_the_whole_path_ends_in_the_join_the_test_scripted()
    test_cs1_40_the_adapter_passes_the_kit_an_adapter_author_runs()


def test_cs1_40_the_acceptance_needs_no_partner_s_module() -> None:
    # The acceptance runs with no Datadog, Sentry or LaunchDarkly module installed.
    # The whole path above, run in a fresh interpreter, may not
    # pull one in, nor any adapter. What an earlier test of this run loaded cannot reach it.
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
        "the acceptance loaded a partner's module or an adapter"
    )
