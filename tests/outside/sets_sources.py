"""Two scripted sources for the change sets' acceptance test (CS4.52), written in the test tree.

Each is the kit's `ScriptedSource`, found by its import path the way a product would find an
adapter. Neither is a partner's: no Datadog, Sentry or LaunchDarkly module is involved.
The names say what each stands for, nothing more.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import poisson_graph as pu
from poisson_graph.testing import ScriptedSource

T0 = datetime(2026, 11, 12, 14, 0, 0, tzinfo=UTC)
PUSH_BODY = b'{"deployment": "dep-81c2", "service": "pricing", "commit": "v2"}'


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def change(
    service: str,
    kind: str,
    before: str | None,
    after: str,
    *,
    source: str,
    id: str,
    minutes: float,
    precision: str,
    evidence: pu.Evidence | None = None,
) -> pu.Change:
    return pu.Change(
        service=service,
        kind=kind,
        environment="production",
        before=before,
        after=after,
        scope=pu.Scope(fraction=1.0, random=None),
        pinnable=frozenset(),
        sightings=(
            pu.Sighting(
                source=source,
                id=id,
                effective_at=at(minutes),
                precision=precision,
                evidence=evidence,
            ),
        ),
    )


#: A source of exact times that polls: a branch or a deploy record of our own.
REPO = ScriptedSource(
    info=pu.SourceInfo(
        name="repo",
        kinds=frozenset({"code_deploy"}),
        modes=frozenset({"poll"}),
        precision="exact",
        pins=False,
        judges=False,
    ),
    polls=[
        change(
            "pricing",
            "code_deploy",
            "v0",
            "v1",
            source="repo",
            id="push-1",
            minutes=5,
            precision="exact",
        ),
        change(
            "pricing",
            "code_deploy",
            "v1",
            "v2",
            source="repo",
            id="push-2",
            minutes=12,
            precision="exact",
        ),
        change(
            "search",
            "code_deploy",
            "s0",
            "s1",
            source="repo",
            id="push-3",
            minutes=50,
            precision="exact",
        ),
    ],
)

#: A source that is pushed to and polls, with coarser times and its own one-word judgement.
MONITOR = ScriptedSource(
    info=pu.SourceInfo(
        name="monitor",
        kinds=frozenset({"code_deploy", "config"}),
        modes=frozenset({"poll", "push"}),
        precision="minute",
        pins=False,
        judges=True,
    ),
    polls=[
        change(
            "pricing",
            "config",
            "c0",
            "c1",
            source="monitor",
            id="cfg-7",
            minutes=21,
            precision="approximate",
        ),
    ],
    pushes=[
        (
            PUSH_BODY,
            [
                change(
                    "pricing",
                    "code_deploy",
                    "v1",
                    "v2",
                    source="monitor",
                    id="dep-81c2",
                    minutes=12,
                    precision="minute",
                    evidence=pu.Evidence(word="Stable", detail={"checks": 3}),
                )
            ],
        ),
    ],
)
