"""Generated histories (hypothesis) for the GitHub source and the trace detector: deployments for the
GitHub source and observations for the trace detector.

Versions come from small pools, so a return to an earlier version is common, and times sit on a
coarse grid, so ties are common. `CASES` names what the generated histories must hold,
and `tests/test_cs2b_properties.py` finds each.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from hypothesis import strategies as st

from tests import own2_github as gh
from tests import own2_reference as ref2
from tests import own_git as og
from tests.own_git import Spec
from tests.own_helpers import at, entry, svc

# --- GitHub -----------------------------------------------------------------------------------------

REPOS = (
    (
        "pricing-service",
        "acme/pricing-service",
        [
            ("pricing", {"production": "production", "staging": "staging"}),
            ("pricing-eu", {"prod-eu": "production"}),
        ],
    ),
    ("search-service", "acme/search-service", [("search", {"production": "production"})]),
)
GH_ENVIRONMENTS = ("production", "staging", "prod-eu", "preview")
POOL = 5  # four commits the clone holds, and one it does not
STATE_POOL = (
    "pending",
    "in_progress",
    "queued",
    "success",
    "success",
    "failure",
    "error",
    "inactive",
)


@dataclass(frozen=True)
class Planned:
    repo: int
    environment: str
    commit: int
    created: int  # half-minutes after the suite's zero
    statuses: tuple[tuple[str, int], ...]  # (state, half-minutes after the deployment was created)


@dataclass(frozen=True)
class GHWorld:
    deployments: tuple[Planned, ...]


@st.composite
def gh_worlds(draw: st.DrawFn) -> GHWorld:
    planned = draw(
        st.lists(
            st.builds(
                Planned,
                repo=st.integers(0, len(REPOS) - 1),
                environment=st.sampled_from(GH_ENVIRONMENTS),
                commit=st.integers(0, POOL - 1),
                created=st.integers(0, 16),
                statuses=st.lists(
                    st.tuples(st.sampled_from(STATE_POOL), st.integers(0, 6)), max_size=4
                ).map(lambda s: tuple(sorted(s, key=lambda x: x[1]))),
            ),
            max_size=14,
        )
    )
    return GHWorld(deployments=tuple(planned))


@dataclass
class GHBuilt:
    world: GHWorld
    registry: list[dict[str, Any]]
    repos: dict[str, list[gh.Deployment]]
    clones: list[og.Repo]
    pools: list[list[str]]

    def model(self) -> list[ref2.GitHubRepo]:
        made = []
        for (name, slug, services), clone in zip(REPOS, self.clones):
            known = tuple(clone.trees)
            made.append(
                ref2.GitHubRepo(
                    name=name,
                    slug=slug,
                    services=tuple((s, dict(m)) for s, m in services),
                    deployments=tuple(self.repos[slug]),
                    readable=frozenset(c for c in known if clone.readable(c)),
                    known=known,
                )
            )
        return made


def gh_build(world: GHWorld, root: Path) -> GHBuilt:
    """The world as clones, a registry and what the fake GitHub holds. GitHub's status ids rise
    with the time of the status, in the order generated where two share a time."""
    clones, pools, registry = [], [], []
    for number, (name, slug, services) in enumerate(REPOS):
        r = og.Repo(root / name)
        ids = r.commits(
            [
                Spec({"app.py": f"{name} {i}\n"}, parent=None if i == 0 else i - 1)
                for i in range(POOL - 1)
            ]
        )
        r.move(ids[0], at(-20))
        missing = format(number + 10, "x") * 40  # a full id the clone does not hold
        clones.append(r)
        pools.append([*ids, missing])
        base = entry(r, name, services=[svc(s, deploys="recorded") for s, _ in services])
        base["github"] = slug
        for made, (_, environments) in zip(base["services"], services):
            made["github_environments"] = dict(environments)
        registry.append(base)
    deployments: dict[str, list[gh.Deployment]] = {slug: [] for _, slug, _ in REPOS}
    timed: list[tuple[datetime, int, gh.Deployment, str]] = []
    ids = gh.Ids()
    for p in world.deployments:
        created = at(p.created / 2)
        d = gh.Deployment(
            id=ids.deployment(),
            sha=pools[p.repo][p.commit],
            environment=p.environment,
            created_at=created,
        )
        deployments[REPOS[p.repo][1]].append(d)
        for state, delay in p.statuses:
            timed.append((at((p.created + delay) / 2), len(timed), d, state))
    for when, _, d, state in sorted(timed, key=lambda t: (t[0], t[1])):
        d.statuses.append(gh.Status(id=ids.status(), state=state, created_at=when))
    return GHBuilt(world=world, registry=registry, repos=deployments, clones=clones, pools=pools)


def _successes(world: GHWorld) -> list[tuple[int, str, int, int]]:
    return sorted(
        (p.repo, p.environment, p.created + d, p.commit)
        for p in world.deployments
        for s, d in p.statuses
        if s == "success"
    )


def gh_has_deploy_rollback_redeploy(world: GHWorld) -> bool:
    by_env: dict[tuple[int, str], list[int]] = {}
    for repo, environment, _, commit in _successes(world):
        seq = by_env.setdefault((repo, environment), [])
        if not seq or seq[-1] != commit:
            seq.append(commit)
    return any(any(seq[i] == seq[i + 2] for i in range(len(seq) - 2)) for seq in by_env.values())


def gh_has_same_second_in_two_repos(world: GHWorld) -> bool:
    times: dict[int, set[int]] = {}
    for repo, environment, when, _ in _successes(world):
        if environment != "preview":
            times.setdefault(when, set()).add(repo)
    return any(len(repos) > 1 for repos in times.values())


def gh_has_redeploy_of_the_live_commit(world: GHWorld) -> bool:
    by_env: dict[tuple[int, str], list[int]] = {}
    for repo, environment, _, commit in _successes(world):
        by_env.setdefault((repo, environment), []).append(commit)
    return any(any(a == b for a, b in zip(seq, seq[1:])) for seq in by_env.values())


def gh_has_a_deployment_that_never_succeeds(world: GHWorld) -> bool:
    return any(p.statuses and all(s != "success" for s, _ in p.statuses) for p in world.deployments)


def gh_has_a_commit_the_clone_does_not_hold(world: GHWorld) -> bool:
    return any(
        p.commit == POOL - 1 and any(s == "success" for s, _ in p.statuses)
        for p in world.deployments
    )


def gh_has_successes_out_of_creation_order(world: GHWorld) -> bool:
    by_env: dict[tuple[int, str], list[tuple[int, int]]] = {}
    for p in world.deployments:
        for s, d in p.statuses:
            if s == "success":
                by_env.setdefault((p.repo, p.environment), []).append((p.created, p.created + d))
    return any(
        any(a[0] < b[0] and a[1] > b[1] for a in seq for b in seq) for seq in by_env.values()
    )


def gh_has_two_successes_on_one_deployment(world: GHWorld) -> bool:
    return any(sum(1 for s, _ in p.statuses if s == "success") > 1 for p in world.deployments)


GH_CASES: dict[str, Callable[[GHWorld], bool]] = {
    "a deploy, a rollback and a redeploy of one version": gh_has_deploy_rollback_redeploy,
    "two repos succeeding in the same second": gh_has_same_second_in_two_repos,
    "a redeploy of the commit that is live": gh_has_redeploy_of_the_live_commit,
    "a deployment that never succeeds": gh_has_a_deployment_that_never_succeeds,
    "a deploy of a commit the clone does not hold": gh_has_a_commit_the_clone_does_not_hold,
    "successes in another order than their deployments were made": gh_has_successes_out_of_creation_order,
    "two successes on one deployment": gh_has_two_successes_on_one_deployment,
}


# --- traces -------------------------------------------------------------------------------------------

NAMES = ("pricing", "pricing", "search", None, "", "unknown_service:java")
VERSIONS = ("v1", "v2", "v3", "v1", "v2", None, "release 2")
ENVIRONMENTS = ("production", "production", "staging", None)
REQUESTS = ("gpt-a", "gpt-a", "gpt-b", None)
RESPONSES = ("snap-1", "snap-2", "snap-1", "snap-3", None)


@st.composite
def trace_worlds(draw: st.DrawFn, *, ties: bool = False) -> tuple[list[ref2.Obs], dict[str, Any]]:
    """Observations and the detector's settings. Without `ties` every observation has a time of
    its own, so the order of one node's observations is fixed by time alone; with `ties`, times
    repeat."""
    n = draw(st.integers(0, 24))
    if ties:
        times = draw(st.lists(st.integers(0, 8), min_size=n, max_size=n))
    else:
        times = sorted(draw(st.lists(st.integers(0, 60), min_size=n, max_size=n, unique=True)))
    obs = [
        ref2.Obs(
            at=at(t / 4),
            environment=draw(st.sampled_from(ENVIRONMENTS)),
            service_name=draw(st.sampled_from(NAMES)),
            service_version=draw(st.sampled_from(VERSIONS)),
            request_model=draw(st.sampled_from(REQUESTS)),
            response_model=draw(st.sampled_from(RESPONSES)),
        )
        for t in times
    ]
    settings = {
        "settle": draw(st.integers(1, 3)),
        "environment_when_missing": draw(st.sampled_from([None, "production"])),
        "only": draw(
            st.sampled_from(
                ["all", "all", ["pricing", "gpt-a"], ["search", "gpt-b", "pricing-svc"]]
            )
        ),
        "names": draw(st.sampled_from([None, {"pricing": "pricing-svc"}])),
    }
    return obs, settings


def _sequences(obs: list[ref2.Obs], settings: dict[str, Any]) -> dict[tuple[Any, ...], list[str]]:
    nodes: dict[tuple[Any, ...], list[str]] = {}
    for o in obs:
        if ref2.nameless(o.service_name):
            continue
        environment = ref2.given(o.environment) or settings["environment_when_missing"]
        if environment is None:
            continue
        if ref2.given(o.service_version):
            nodes.setdefault((environment, o.service_name, "code_deploy"), []).append(
                o.service_version
            )  # type: ignore[arg-type]
        if ref2.given(o.request_model) and ref2.given(o.response_model):
            nodes.setdefault((environment, o.request_model, "model"), []).append(o.response_model)  # type: ignore[arg-type]
    return nodes


def t_has_a_settled_change_and_a_return(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, settings = world
    found = ref2.detect(obs, **{**settings, "only": "all"})
    by_node: dict[tuple[str, str, str], list[tuple[str, str]]] = {}
    for r in found.rows:
        by_node.setdefault((r["environment"], r["service"], r["kind"]), []).append(
            (r["before"], r["after"])
        )
    return any(len(seq) >= 2 and seq[0][0] == seq[1][1] for seq in by_node.values())


def t_has_a_flip_shorter_than_settle(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, settings = world
    if settings["settle"] < 2:
        return False
    for seq in _sequences(obs, settings).values():
        established, run = seq[0] if seq else None, 0
        for v in seq[1:]:
            if v != established:
                run += 1
            elif 0 < run < settings["settle"]:
                return True
            else:
                run = 0
    return False


def t_has_a_model_change(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, settings = world
    return any(r["kind"] == "model" for r in ref2.detect(obs, **{**settings, "only": "all"}).rows)


def t_has_a_nameless_span_with_a_version(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, _ = world
    return any(ref2.nameless(o.service_name) and ref2.given(o.service_version) for o in obs)


def t_has_each_count(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, settings = world
    found = ref2.detect(obs, **settings)
    return found.unnamed > 0 and found.unversioned > 0 and found.no_environment > 0


def t_has_a_label_to_hash(world: tuple[list[ref2.Obs], dict[str, Any]]) -> bool:
    obs, settings = world
    return any(
        r["after"].startswith("sha256:")
        for r in ref2.detect(obs, **{**settings, "only": "all"}).rows
    )


TRACE_CASES: dict[str, Callable[[tuple[list[ref2.Obs], dict[str, Any]]], bool]] = {
    "a node that changes and returns to an earlier version": t_has_a_settled_change_and_a_return,
    "a flip shorter than settle": t_has_a_flip_shorter_than_settle,
    "a model change": t_has_a_model_change,
    "a nameless span with a version": t_has_a_nameless_span_with_a_version,
    "every count above zero": t_has_each_count,
    "a version that is not an identifier": t_has_a_label_to_hash,
}
