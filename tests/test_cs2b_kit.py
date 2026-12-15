"""CS2.1 for the GitHub source and the trace source: each run through the core's kit
(`poisson_graph.testing.check_source`), each against a fake of its upstream: the fake GitHub on
this machine, and a list of observations. And the branch and setup sources over a clone whose
refs git keeps in a reftable.

The GitHub source passes every check that applies, the tenth included; the sixth (a push) and the
eighth (a judgement, CS2.44) are skipped with a reason.

The trace source's every poll is an instrument error until Trace keeps the facts it reads
(CS2.35), so the kit's checks that poll cannot pass for it, and the kit says so: it passes the two
checks that do not poll and fails those that do. Its rules are run through the kit by the stand-in
in the test tree (`tests/outside/detected.py`), whose poll is the adapter's own `detect` and whose
pin is the adapter's own `TraceSource.pin`: that passes every check that applies.

The GitHub source is shown its
deployments at dates counted from the day the suite runs, through `own2c_moved`, and what it
returns is moved back before it is compared.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import helpers as h
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_moved as mv
from tests import own2_reftable as rt
from tests import own_cases as cases
from tests import own_helpers as oh
from tests.own2_github import Ids, deployed
from tests.own_helpers import at
from tests.test_cs2_kit import POLLS, numbers
from tests.test_cs2b_marker import M, TRACE_MARKERS, marked_fake, marked_github, marked_observations


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


WINDOW = (at(0), at(4))


def run_kit(loaded: Any, **given: Any) -> Any:
    report = h.kit().check_source(loaded, **given)
    assert len(report.passed) + len(report.skipped) + len(report.failed) == 10
    return report


def passes(loaded: Any, **given: Any) -> Any:
    report = run_kit(loaded, **given)
    assert report.failed == (), [f"{f.check}: {f.reason}" for f in report.failed]
    return report


def test_cs2_01_the_github_source_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, M["token"])
    registered, repos, (c0, c1, c2) = marked_github(tmp_path)
    slug = registered["github"]
    ids = Ids(
        deployment=5000, status=95000
    )  # beyond the ids the marked repo's own deployments took
    # With the two the marked repo holds (c1 at 1, c2 at 2, on the seam): a rollback to c1 and a
    # redeploy of c2, so one version is deployed twice inside the window.
    for sha, minutes in ((c1, 3), (c2, 3.5)):
        made = deployed(
            ids,
            sha,
            environment=M["environment"],
            created=at(minutes - 0.25),
            states=[("pending", at(minutes - 0.25)), ("success", at(minutes))],
            description=M["description"],
        )
        repos[slug].append(made)
    local = gh.only_this_machine(monkeypatch)
    with marked_fake(repos) as fake:
        report = passes(
            o2.github([registered], fake), window=mv.window(*WINDOW), markers=list(M.values())
        )
    assert local == []
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


def test_cs2_01_the_github_source_passes_the_kit_s_tenth_check_on_every_hand_written_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tests import own2_cases as cases2

    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)
    for name, make in cases2.GH_CASES.items():
        case = make(tmp_path / name)
        with mv.Fake(case.repos) as fake:
            report = passes(
                o2.github(case.registry, fake),
                window=mv.window(case.notes.get("since", oh.SINCE), oh.UNTIL),
            )
        assert {"3", "4", "5", "10"} <= set(report.passed), name


def test_cs2_01_the_trace_source_passes_the_checks_that_do_not_poll_and_its_polls_fail_as_cs2_35_says() -> (
    None
):
    loaded = o2.trace_source(marked_observations(), settle=1)
    report = run_kit(loaded, window=WINDOW, markers=TRACE_MARKERS)
    # Check 4 compares two polls' intakes; two polls that fail alike may compare equal, which is
    # the core's to say. Every check that needs a change from a poll fails or is skipped.
    assert {"1", "2"} <= set(report.passed) <= {"1", "2", "4"}
    assert {"3", "5", "10"} <= {f.check for f in report.failed}
    assert "6" in numbers(report.skipped) and "8" in numbers(report.skipped)


def test_cs2_01_the_trace_source_s_rules_pass_the_kit_through_the_stand_in_in_the_test_tree() -> (
    None
):
    obs = [
        *marked_observations(),
        o2.model_obs(0.5, "gpt-4o", "snap-1"),
        o2.model_obs(1.5, "gpt-4o", "snap-2"),
        o2.model_obs(2.5, "gpt-4o", "snap-1"),
        o2.model_obs(3.5, "gpt-4o", "snap-2"),
    ]
    report = passes(o2.detected_source(obs, settle=1), window=WINDOW, markers=TRACE_MARKERS)
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


@pytest.mark.parametrize("settle", [1, 2, 3])
@pytest.mark.parametrize(
    "name", ["alias", "canary", "every_flip", "labels", "nameless", "unversioned"]
)
def test_cs2_01_the_stand_in_passes_the_kit_s_tenth_check_on_every_hand_written_trace_case(
    name: str, settle: int
) -> None:
    from tests import own2_cases as cases2

    case = cases2.TRACE_CASES[name]()
    report = passes(
        o2.detected_source(case.observations, **{**case.settings, "settle": settle}),
        window=(at(-1), at(12)),
    )
    assert {"1", "2", "3", "4", "5", "10"} <= set(report.passed)


# --- the git sources over a reftable clone -----------------------------------------------------------------


@pytest.mark.parametrize("which", ["branch", "setup"])
def test_reftable_the_git_sources_pass_the_kit_over_a_reftable_clone(
    which: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with rt.reftable_git(monkeypatch):
        case = cases.marked(tmp_path)
    assert all(rt.is_reftable(r.path) for r in case.repos)
    attempts = oh.no_sockets(monkeypatch)
    loaded = {"branch": oh.branch, "setup": oh.setup}[which](case.registry)
    report = passes(loaded, window=WINDOW, markers=case.notes["markers"])
    assert attempts == [] and report.passed == POLLS and numbers(report.skipped) == ["6", "8"]
