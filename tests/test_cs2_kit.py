"""CS2.1: the branch, setup and pipeline sources each pass the core's kit
(`poisson_graph.testing.check_source`), run against a fake of its upstream: a real git
repository made in the test's temporary folder, a spool directory, a signed request. Every check
that applies passes, the tenth included, and the rest are skipped with a reason. The eighth (a
source's own judgement) applies to none of them: no source of this module judges (CS2.44).

Every socket call is patched to raise for the whole of each run, so no kit run opens a connection.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import helpers as h
from tests import own_cases as cases
from tests import own_helpers as oh
from tests.own_helpers import SECRET, SECRET_ENV, at, body_of, line, signed, spool_of


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


#: Movements and deploys at minutes 1, 2 and 3: the kit's seam, half way, falls on the second.
WINDOW = (at(0), at(4))
POLLS = ("1", "2", "3", "4", "5", "7", "9", "10")


def numbers(skipped: tuple[str, ...]) -> list[str]:
    assert all(": " in entry and entry.split(": ", 1)[1].strip() for entry in skipped), (
        "each is skipped with a reason"
    )
    return [entry.split(":", 1)[0] for entry in skipped]


def check(loaded: Any, monkeypatch: pytest.MonkeyPatch, **given: Any) -> Any:
    attempts = oh.no_sockets(monkeypatch)
    report = h.kit().check_source(loaded, **given)
    assert attempts == [], "the kit's run opened no connection"
    assert report.failed == (), [f"{f.check}: {f.reason}" for f in report.failed]
    assert len(report.passed) + len(report.skipped) == 10
    return report


def deploys(case: cases.Case) -> list[str]:
    c0, c1, c2, c3 = (case.ids[f"c{n}"] for n in range(4))
    return [
        line(c1, 1, service="agent", before=c0, id="run-1"),
        line(c2, 2, service="agent", before=c1, id="run-2"),
        line(c1, 2.5, service="agent", before=c2, id="run-3"),
        line(c2, 3, service="agent", before=c1, id="run-4"),
        line(c3, 3, service="billing", id="run-5"),
    ]


def test_cs2_01_the_branch_source_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    report = check(
        oh.branch(case.registry), monkeypatch, window=WINDOW, markers=case.notes["markers"]
    )
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


def test_cs2_01_the_setup_source_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    report = check(
        oh.setup(case.registry), monkeypatch, window=WINDOW, markers=case.notes["markers"]
    )
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


def test_cs2_01_the_setup_source_with_a_hash_key_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    key = "MARK7HASHKEY7Q"
    monkeypatch.setenv(oh.HASH_KEY_ENV, key)
    report = check(
        oh.setup(case.registry, hash_key_env=oh.HASH_KEY_ENV),
        monkeypatch,
        window=WINDOW,
        markers=[*case.notes["markers"], key],
    )
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


def test_cs2_01_the_pipeline_source_passes_the_kit_in_both_modes_at_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    secret = "MARK7PUSHSECRET7Q"
    monkeypatch.setenv(SECRET_ENV, secret)
    spool = spool_of(tmp_path / "spool-MARK7SPOOL7Q", deploys=deploys(case))
    loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV, spool=str(spool))
    body = body_of(*deploys(case))
    report = check(
        loaded,
        monkeypatch,
        window=WINDOW,
        sample_push=(signed(body, secret), body),
        markers=[*case.notes["markers"], secret, "MARK7SPOOL7Q"],
    )
    assert report.passed == ("1", "2", "3", "4", "5", "6", "7", "9", "10") and numbers(
        report.skipped
    ) == ["8"]


def test_cs2_01_the_pipeline_source_that_only_polls_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    loaded = oh.pipeline(
        case.registry, spool=str(spool_of(tmp_path / "spool", deploys=deploys(case)))
    )
    report = check(loaded, monkeypatch, window=WINDOW, markers=case.notes["markers"])
    assert report.passed == POLLS and numbers(report.skipped) == ["6", "8"]


def test_cs2_01_the_pipeline_source_that_only_takes_pushes_passes_the_kit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    monkeypatch.setenv(SECRET_ENV, SECRET)
    loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV)
    body = body_of(*deploys(case))
    report = check(
        loaded,
        monkeypatch,
        window=WINDOW,
        sample_push=(signed(body), body),
        markers=[*case.notes["markers"], SECRET],
    )
    assert report.passed == ("1", "2", "6", "7", "9") and numbers(report.skipped) == [
        "3",
        "4",
        "5",
        "8",
        "10",
    ]


@pytest.mark.parametrize(
    "name",
    [
        "force",
        "same_second",
        "monorepo",
        "two_repos",
        "two_environments",
        "earlier_gone",
        "middle_gone",
    ],
)
def test_cs2_01_the_branch_source_passes_the_kit_s_tenth_check_on_every_hand_written_history(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases.CASES[name](tmp_path)
    report = check(oh.branch(case.registry), monkeypatch, window=(at(0), at(8)))
    assert "10" in report.passed and {"3", "4", "5"} <= set(report.passed)


@pytest.mark.parametrize("name", ["declared", "declared_earlier_gone"])
def test_cs2_01_the_setup_source_passes_the_kit_s_tenth_check_on_a_version_that_returns(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases.CASES[name](tmp_path)
    report = check(oh.setup(case.registry), monkeypatch, window=(at(0), at(8)))
    assert "10" in report.passed and {"3", "4", "5"} <= set(report.passed)
