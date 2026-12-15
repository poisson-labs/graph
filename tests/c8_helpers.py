"""Shared builders for the tests of the defect engine, `poisson_graph.defects`.

Everything here reaches the engine through `D()`, called when a test runs, never when a module
is imported. On a Graph without the engine each test fails on its own with "No module named
'poisson_graph.defects'", and nothing fails at collection.

Ids are written from small numbers so a test can name a landing by its number: `ident(3)` is the
40-character id of landing 3, and `cid(3, 1)` is the id of a second commit that landing 3 brought
to the branch. A landing's place is its position in the list a test builds.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "c8"

#: Noon UTC on the first day of the month the examples are dated in.
T0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)

#: The names a module of the engine may not take from the clock or the environment.
CLOCK_AND_ENVIRONMENT = ("now", "utcnow", "today", "environ", "getenv")

#: The subpackages and modules of Graph the engine must not load.
NOT_LOADED = (
    "poisson_graph.git",
    "poisson_graph.setup",
    "poisson_graph.otel",
    "poisson_graph.downstream",
    "poisson_graph.cli",
    "poisson_graph.testing",
)


def D() -> ModuleType:
    """The engine, imported when a test asks for it."""
    return importlib.import_module("poisson_graph.defects")


def core() -> ModuleType:
    return importlib.import_module("poisson_graph")


def at(days: float = 0, hours: float = 0, minutes: float = 0, seconds: float = 0) -> datetime:
    return T0 + timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


def ident(n: int) -> str:
    """The id of landing `n`: 40 lower-case hex characters."""
    return f"{n:040x}"


def cid(n: int, k: int) -> str:
    """The id of commit `k` (from 1) of landing `n`, other than the landing's own id."""
    return f"c{n:031x}{k:08x}"


def number(landing_id: str) -> int:
    """The landing number back from an id `ident` made."""
    return int(landing_id, 16)


def paths(product: int = 0, tests_ci: int = 0, docs: int = 0) -> Any:
    return D().Paths(product=product, tests_ci=tests_ci, docs=docs)


def ref(n: int, repo: str | None = None) -> Any:
    return D().RepairRef(repo=repo, number=n)


def rw(target: int, lines: int, cls: str = "product") -> Any:
    return D().Rewrite(target=ident(target), cls=cls, lines=lines)


def landing(
    n: int,
    *,
    when: datetime | None = None,
    pr: int | None = None,
    extra: int = 0,
    fix: bool = False,
    repairs: Sequence[Any] = (),
    reverts: Sequence[str] = (),
    product: int = 1,
    tests_ci: int = 0,
    docs: int = 0,
    rewrites: Sequence[Any] = (),
    nodes: Sequence[str] = (),
) -> Any:
    """Landing `n`, by default one hour after landing `n - 1`, changing one product file."""
    return D().Landing(
        id=ident(n),
        at=at(hours=n) if when is None else when,
        pr=pr,
        commits=(ident(n), *(cid(n, k) for k in range(1, extra + 1))),
        fix_signal=fix,
        repairs=tuple(repairs),
        reverts=tuple(reverts),
        paths=paths(product, tests_ci, docs),
        rewrites=tuple(rewrites),
        nodes=tuple(nodes),
    )


def run_link(
    landings: Sequence[Any],
    *,
    known: Mapping[int, str] | None = None,
    confirmed: Iterable[tuple[str, str]] = (),
    inferred: bool = False,
    window_days: int = 30,
    min_lines: int = 1,
) -> Any:
    return D().link(
        tuple(landings),
        known={} if known is None else dict(known),
        confirmed=tuple(confirmed),
        inferred=inferred,
        window_days=window_days,
        min_lines=min_lines,
    )


def run_tally(
    landings: Sequence[Any], *, linked: Any, as_of: datetime, window_days: int = 30, by: Any = None
) -> Any:
    return D().tally(tuple(landings), linked=linked, as_of=as_of, window_days=window_days, by=by)


def links_of(linked: Any) -> list[tuple[int, int, str]]:
    """Each link as (repairing number, repaired number, basis), in the order returned."""
    return [(number(x.repairing), number(x.repaired), x.basis) for x in linked.links]


def unresolved_of(linked: Any) -> list[tuple[str, str, str, str]]:
    return [(u.repairing, u.target, u.basis, u.reason) for u in linked.unresolved]


def one(tallies: Iterable[Any], family: str, group: str = "all") -> Any:
    found = [t for t in tallies if t.family == family and t.group == group]
    assert len(found) == 1, (family, group, [(t.family, t.group) for t in tallies])
    return found[0]


def counts(t: Any) -> tuple[Any, ...]:
    """Every field of a tally but its family and group."""
    return (
        t.landings,
        t.matured,
        t.repairing,
        t.issue_repairs,
        t.repaired,
        t.repaired_in_window,
        t.days,
        t.observed,
    )


def release(tag: str, landing_n: int, when: datetime | None = None) -> Any:
    return D().Release(
        tag=tag, at=at(days=1, hours=landing_n) if when is None else when, landing=ident(landing_n)
    )


def document(
    *,
    repo: str = "acme/shop",
    branch: str = "main",
    known: Sequence[tuple[int, str]] = (),
    skipped_files: int = 0,
    releases: Sequence[Any] = (),
    landings: Sequence[Any] = (),
) -> Any:
    return D().Document(
        repo=repo,
        branch=branch,
        head=landings[-1].id if landings else None,
        known=tuple(known),
        skipped_files=skipped_files,
        releases=tuple(releases),
        landings=tuple(landings),
    )


def is_plain_value_error(error: BaseException) -> bool:
    """A `ValueError` that is not the engine's record refusal."""
    return isinstance(error, ValueError) and not isinstance(error, D().InvalidLanding)
