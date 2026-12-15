"""Shared builders for the tests of the GitHub source, of the trace source and its detector, and of
clones whose refs git keeps in a reftable.

As in `tests/own_helpers.py`, the adapter's modules are reached when a test runs (`G()` there, and
`OT()` here), never when a test module is imported, so a missing module fails the test that needs
it and nothing fails at collection.
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import poisson_graph as pu
from tests import own2_github as gh
from tests import own2_reference as ref2
from tests import own_helpers as oh
from tests import own_reference as ref

OTEL = "poisson_graph.otel"
GITHUB = f"{oh.GIT}:GitHubSource"
TRACE = f"{OTEL}:TraceSource"
DETECTED = "tests.outside.detected:DetectedSource"
PROBE = Path(__file__).resolve().parent / "own2_probe.py"
ID = re.compile(r"^ob-[0-9a-f]{16}$")
OURS = ("poisson_graph", "poisson_graph.git", "poisson_graph.setup", "poisson_graph.otel")

at = oh.at


def OT() -> Any:
    """`poisson_graph.otel`, imported when a test asks for it."""
    return importlib.import_module(OTEL)


# --- the GitHub source ----------------------------------------------------------------------------


def github(
    repos: Sequence[Mapping[str, Any]],
    fake: gh.FakeGitHub | None = None,
    *,
    api: str | None = None,
    lookback_s: Any = gh.LOOKBACK,
    token_env: str = gh.TOKEN_ENV,
    **more: Any,
) -> Any:
    settings: dict[str, Any] = {
        "repos": list(repos),
        "token_env": token_env,
        "lookback_s": lookback_s,
        **more,
    }
    if api is not None or fake is not None:
        settings["api"] = api if api is not None else fake.api  # type: ignore[union-attr]
    return pu.load_source(GITHUB, settings=settings)


def gh_row(
    service: str,
    before: str | None,
    after: str,
    minutes: float,
    id: str,
    *,
    environment: str = "production",
    pinnable: Iterable[str] = ref.BOTH,
) -> ref.Row:
    return ref.row(
        service,
        before,
        after,
        at(minutes),
        id,
        environment=environment,
        pinnable=pinnable,
        source="github",
        precision="exact",
    )


# --- observations and the detector ----------------------------------------------------------------


def observation(o: ref2.Obs) -> Any:
    return OT().Observation(
        at=o.at,
        environment=o.environment,
        service_name=o.service_name,
        service_version=o.service_version,
        request_model=o.request_model,
        response_model=o.response_model,
    )


def observations(obs: Iterable[ref2.Obs]) -> list[Any]:
    return [observation(o) for o in obs]


def svc_obs(
    minutes: float,
    name: str | None,
    version: str | None,
    environment: str | None = "production",
    **more: Any,
) -> ref2.Obs:
    return ref2.Obs(
        at=at(minutes), environment=environment, service_name=name, service_version=version, **more
    )


def model_obs(
    minutes: float,
    request: str | None,
    response: str | None,
    environment: str | None = "production",
    name: str | None = "support-agent",
    **more: Any,
) -> ref2.Obs:
    return ref2.Obs(
        at=at(minutes),
        environment=environment,
        service_name=name,
        request_model=request,
        response_model=response,
        **more,
    )


def detect(
    obs: Iterable[ref2.Obs],
    *,
    settle: int = 1,
    environment_when_missing: str | None = None,
    only: Any = "all",
    names: Mapping[str, str] | None = None,
) -> Any:
    return OT().detect(
        observations(obs),
        settle=settle,
        environment_when_missing=environment_when_missing,
        only=only,
        names=names,
    )


def expected(obs: Iterable[ref2.Obs], **settings: Any) -> ref2.Found:
    settings.setdefault("settle", 1)
    settings.setdefault("environment_when_missing", None)
    settings.setdefault("only", "all")
    return ref2.detect(obs, **settings)


def trace_row(change: Any) -> ref.Row:
    """A change from the detector as plain values, its id kept for the tests that look at it."""
    assert len(change.sightings) == 1
    s = change.sightings[0]
    assert s.evidence is None and (change.scope.fraction, change.scope.random) == (1.0, None)
    return ref.row(
        change.service,
        change.before,
        change.after,
        s.effective_at,
        s.id,
        kind=change.kind,
        environment=change.environment,
        pinnable=change.pinnable,
        source=s.source,
        precision=s.precision,
    )


def found(result: Any) -> ref2.Found:
    """What `detect` returned, as the reference states it: the rows with their ids left out."""
    rows = [trace_row(c) for c in result.changes]
    assert all(ID.match(r["id"]) for r in rows), [r["id"] for r in rows]
    return ref2.Found(
        rows=tuple(ref2.without_ids(rows)),
        unnamed=result.unnamed,
        unversioned=result.unversioned,
        no_environment=result.no_environment,
    )


def trace_source(obs: Iterable[ref2.Obs] = (), **settings: Any) -> Any:
    settings.setdefault("settle", 1)
    settings.setdefault("environment_when_missing", None)
    settings.setdefault("only", "all")
    return pu.load_source(TRACE, settings={"observations": observations(obs), **settings})


def detected_source(obs: Iterable[ref2.Obs] = (), **settings: Any) -> Any:
    """The stand-in written in the test tree (`tests/outside/detected.py`): a source whose poll is
    `detect` over a list of observations, for the kit (CS2.1) until the trace reader exists."""
    settings.setdefault("settle", 1)
    settings.setdefault("environment_when_missing", None)
    settings.setdefault("only", "all")
    return pu.load_source(DETECTED, settings={"observations": observations(obs), **settings})


# --- a fresh interpreter --------------------------------------------------------------------------


def probe(
    tmp_path: Path,
    job: Mapping[str, Any],
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Run `tests/own2_probe.py` in a fresh interpreter with the job, and return what it saw."""
    path = tmp_path / f"job2-{len(list(tmp_path.glob('job2-*')))}.json"
    path.write_text(json.dumps(job, default=str))
    done = subprocess.run(
        [sys.executable, "-I", str(PROBE), str(path)],
        cwd=cwd or tmp_path,
        env=oh.clean_environment(
            GIT_CEILING_DIRECTORIES=str((cwd or tmp_path).parent), **dict(env or {})
        ),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    seen: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    seen["printed"] = "\n".join(done.stdout.splitlines()[:-1]) + "\n" + done.stderr
    return seen


def obs_json(obs: Iterable[ref2.Obs]) -> list[dict[str, Any]]:
    return [
        {
            "at": o.at.isoformat(),
            "environment": o.environment,
            "service_name": o.service_name,
            "service_version": o.service_version,
            "request_model": o.request_model,
            "response_model": o.response_model,
        }
        for o in obs
    ]


def poll_window(since: datetime = oh.SINCE, until: datetime = oh.UNTIL) -> list[str]:
    return [since.isoformat(), until.isoformat()]
