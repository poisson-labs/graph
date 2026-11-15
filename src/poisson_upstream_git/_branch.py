"""The branch source, `poisson_upstream_git:BranchSource` (CS2 §5).

For each registered repo, each watched ref, each movement of the ref in the interval, and each
service of that repo whose `deploys` is `"branch"` and which the movement touched: one change,
at the time the clone's own log recorded the movement, `approximate`. The version is the full id
of the tip; `before` is the service's own previous version.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from poisson_upstream import Change, Pin, Scope, Sighting, SourceInfo

from ._git import (
    Clone,
    Failed,
    Movement,
    check_git,
    environment,
    guarded,
    is_full_id,
    movements,
    watched_logs,
)
from ._registry import Repo, Service, read_registry, repo_of_service, under

INFO = SourceInfo(
    name="git",
    kinds=frozenset({"code_deploy"}),
    modes=frozenset({"poll"}),
    precision="approximate",
    pins=True,
    judges=False,
)
UNKNOWN_SCOPE = Scope(fraction=1.0, random=None)


def touched(service: Service, changed: Sequence[str] | None) -> bool:
    """§5.3: a service with no paths is touched by every movement; one with paths when a file
    under them differs between the two tips. `None` means a tip cannot be read, and what the
    source cannot read it does not rule out."""
    if not service.paths or changed is None:
        return True
    return any(under(path, service.paths) for path in changed)


def branch_changes(
    clone: Clone, entries_by_ref: dict[str, Any], since: datetime, until: datetime
) -> list[Change]:
    """The changes one clone's watched refs give over the interval."""
    repo = clone.repo
    found: list[Change] = []
    with_paths = any(service.paths for service in repo.services)
    for watch in repo.watch:
        moves: list[Movement] = movements(repo.name, watch.ref, entries_by_ref[watch.ref])
        readable = clone.readable({tip for m in moves for tip in (m.old, m.new)})
        last: dict[str, str] = {}
        for m in moves:
            changed: list[str] | None = None
            if m.old not in readable or m.new not in readable:
                changed = None
            elif with_paths:
                changed = clone.changed_paths(m.old, m.new)
            else:
                changed = []
            for service in repo.services:
                if not touched(service, changed):
                    continue
                # §5.2: the later tip of the latest earlier movement that touched this service;
                # ruling 16: never a `before` equal to `after`.
                before = last.get(service.service, m.old)
                if before == m.new:
                    before = m.old
                last[service.service] = m.new
                if service.deploys != "branch" or not since <= m.when < until:
                    continue
                pinnable = frozenset(
                    side for side, tip in (("before", before), ("after", m.new)) if tip in readable
                )
                found.append(
                    Change(
                        service=service.service,
                        kind="code_deploy",
                        environment=watch.environment,
                        before=before,
                        after=m.new,
                        scope=UNKNOWN_SCOPE,
                        pinnable=pinnable,
                        sightings=(
                            Sighting(
                                source="git",
                                id=m.id,
                                effective_at=m.when,
                                precision="approximate",
                                evidence=None,
                            ),
                        ),
                    )
                )
    return found


def commit_pin(repos: Sequence[Repo], change: Change, side: str) -> Pin | None:
    """§5.4: the side's commit, when it can be read in the clone of the repo that registers the
    service at the moment of asking; `None` when it cannot. It builds and checks out nothing."""
    ref = change.before if side == "before" else change.after
    repo = repo_of_service(repos, change.service)
    if repo is None or ref is None or not is_full_id(ref):
        return None
    try:
        held = ref in Clone(repo).readable([ref])
    except Failed:
        held = False
    return Pin(side=side, kind="commit", ref=ref) if held else None


class BranchSource:
    """Movements of each registered repo's watched refs, as code deploys at approximate times."""

    def __init__(self, *, repos: Any) -> None:
        self._repos = read_registry(repos)

    def describe(self) -> SourceInfo:
        return INFO

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        return guarded(lambda: self._poll(since, until))

    def _poll(self, since: datetime, until: datetime) -> list[Change]:
        check_git(environment())
        found: list[Change] = []
        for repo in self._repos:  # one repo's failure fails the whole poll (§5.5)
            clone = Clone(repo)
            found += branch_changes(clone, watched_logs(clone, since), since, until)
        return found

    def pin(self, *, change: Change, side: str) -> Pin | None:
        return guarded(lambda: commit_pin(self._repos, change, side))
