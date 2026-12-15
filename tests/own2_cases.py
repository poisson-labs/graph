"""Hand-written cases for the GitHub source and the trace detector: deployments for the one and
observations for the other, each with what must be reported written out by hand.

Each case is held twice: by the adapter's tests, and by the slow reference
(`tests/test_cs2b_reference.py`), which needs no adapter. Every expected value is written here and
never taken from the reference.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tests import own2_github as gh
from tests import own2_reference as ref2
from tests import own_git as og
from tests import own_reference as ref
from tests.own2_github import Ids, deployed, succeeded, success_id
from tests.own2_helpers import gh_row, model_obs, svc_obs
from tests.own_git import Spec
from tests.own_helpers import at, entry, svc

NAME = "pricing-service"
SLUG = "acme/pricing-service"
BOTH = ref.BOTH
AFTER = frozenset({"after"})


@dataclass
class GHCase:
    registry: list[dict[str, Any]]  # the `repos` setting
    repos: dict[str, list[gh.Deployment]]  # what the fake GitHub holds, by `owner/name`
    ids: dict[str, str]  # the commits by the names the case uses
    rows: list[ref.Row]  # what GitHubSource must report over the whole of `oh.SINCE` to `oh.UNTIL`
    clones: list[og.Repo] = field(default_factory=list)
    notes: dict[str, Any] = field(default_factory=dict)

    def model(self) -> list[ref2.GitHubRepo]:
        """The reference's model of the case, read from the same registry the source is given."""
        made = []
        for registered, clone in zip(self.registry, self.clones):
            if "github" not in registered:
                continue
            known = tuple(clone.trees)
            made.append(
                ref2.GitHubRepo(
                    name=registered["name"],
                    slug=registered["github"],
                    services=tuple(
                        (s["service"], s.get("github_environments", {}))
                        for s in registered["services"]
                    ),
                    deployments=tuple(self.repos.get(registered["github"], ())),
                    readable=frozenset(c for c in known if clone.readable(c)),
                    known=known,
                )
            )
        return made


def clone_with(root: Path, n: int, name: str = NAME) -> tuple[og.Repo, list[str]]:
    """A clone holding `n` commits of one history, dated a year before anything is deployed."""
    r = og.Repo(root / name)
    specs = [Spec({"app.py": f"v{i}\n"}, parent=None if i == 0 else i - 1) for i in range(n)]
    ids = r.commits(specs)
    r.move(ids[0], at(-20))
    return r, ids


def registered(
    r: og.Repo,
    environments: dict[str, dict[str, str]],
    *,
    name: str = NAME,
    slug: str = SLUG,
    services: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    base = entry(r, name, services=services or [svc("pricing", deploys="recorded")])
    return gh.github_entry(base, slug, environments)


PROD = {"pricing": {"production": "production", "staging": "staging"}}


def basic(root: Path) -> GHCase:
    """Three deployments to production: one superseded, one current, one that failed and never
    succeeded; and one to staging. Every commit is in the clone."""
    r, (c0, c1, c2, c3) = clone_with(root, 4)
    ids = Ids()
    d1 = succeeded(ids, c1, 2, superseded=4)
    d4 = succeeded(ids, c2, 3, environment="staging")
    d2 = succeeded(ids, c2, 4)
    d3 = deployed(
        ids,
        c3,
        created=at(5),
        states=[("pending", at(5)), ("in_progress", at(5.2)), ("failure", at(5.5))],
    )
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [d1, d4, d2, d3]},
        ids={"c0": c0, "c1": c1, "c2": c2, "c3": c3},
        clones=[r],
        rows=[
            gh_row("pricing", None, c1, 2, success_id(d1), pinnable=AFTER),
            gh_row("pricing", None, c2, 3, success_id(d4), environment="staging", pinnable=AFTER),
            gh_row("pricing", c1, c2, 4, success_id(d2)),
        ],
    )


def rollback(root: Path) -> GHCase:
    """A is deployed, then B, then a rollback to A (a new deployment of the older commit), then B
    again: four successes, B's twice (CS2.25)."""
    r, (a, b) = clone_with(root, 2)
    ids = Ids()
    d0, d1, d2, d3 = (
        succeeded(ids, a, 0.5),
        succeeded(ids, b, 1),
        succeeded(ids, a, 2),
        succeeded(ids, b, 3),
    )
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [d0, d1, d2, d3]},
        ids={"a": a, "b": b},
        clones=[r],
        rows=[
            gh_row("pricing", None, a, 0.5, success_id(d0), pinnable=AFTER),
            gh_row("pricing", a, b, 1, success_id(d1)),
            gh_row("pricing", b, a, 2, success_id(d2)),
            gh_row("pricing", a, b, 3, success_id(d3)),
        ],
    )


def two_repos(root: Path) -> GHCase:
    """Two registered repos whose deployments succeed in the same second (CS2.21), and a third
    registered repo with no `github` key, which is never asked about."""
    r1, (p0, p1) = clone_with(root, 2, "pricing-service")
    r2, (s0, s1) = clone_with(root, 2, "search-service")
    r3, _ = clone_with(root, 1, "docs-site")
    ids = Ids()
    dp = succeeded(ids, p1, 2)
    ds = succeeded(ids, s1, 2)
    return GHCase(
        registry=[
            registered(r1, PROD),
            registered(
                r2,
                {"search": {"production": "production"}},
                name="search-service",
                slug="acme/search-service",
                services=[svc("search", deploys="recorded")],
            ),
            entry(r3, "docs-site", services=[svc("docs")]),
        ],
        repos={"acme/pricing-service": [dp], "acme/search-service": [ds]},
        ids={"p1": p1, "s1": s1},
        clones=[r1, r2, r3],
        rows=[
            gh_row("pricing", None, p1, 2, success_id(dp), pinnable=AFTER),
            gh_row("search", None, s1, 2, success_id(ds), pinnable=AFTER),
        ],
    )


def mapping(root: Path) -> GHCase:
    """A GitHub environment no service lists reports nothing; two services that list one GitHub
    environment each get a change under the one event id; one service that maps two GitHub
    environments to one of ours takes each `before` from its own GitHub environment."""
    r, (c0, c1, c2, c3) = clone_with(root, 4)
    environments = {
        "pricing": {"production": "production", "prod-eu": "production"},
        "pricing-worker": {"production": "production"},
    }
    services = [
        svc("pricing", deploys="recorded"),
        svc("pricing-worker", ["worker"], deploys="branch"),
        svc("docs"),
    ]
    ids = Ids()
    preview = succeeded(ids, c3, 1, environment="preview")
    us1 = succeeded(ids, c1, 2)
    eu1 = succeeded(ids, c2, 3, environment="prod-eu")
    us2 = succeeded(ids, c3, 4)
    return GHCase(
        registry=[registered(r, environments, services=services)],
        repos={SLUG: [preview, us1, eu1, us2]},
        ids={"c1": c1, "c2": c2, "c3": c3},
        clones=[r],
        rows=[
            gh_row("pricing", None, c1, 2, success_id(us1), pinnable=AFTER),
            gh_row("pricing-worker", None, c1, 2, success_id(us1), pinnable=AFTER),
            gh_row("pricing", None, c2, 3, success_id(eu1), pinnable=AFTER),
            gh_row("pricing", c1, c3, 4, success_id(us2)),
            gh_row("pricing-worker", c1, c3, 4, success_id(us2)),
        ],
    )


def same_commit(root: Path) -> GHCase:
    """The commit that is live is deployed again, and one deployment succeeds twice: neither
    changes anything (CS1.5), and the next real change takes its `before` from them."""
    r, (c0, c1, c2) = clone_with(root, 3)
    ids = Ids()
    d1 = succeeded(ids, c1, 1)
    d2 = succeeded(ids, c1, 2)
    d3 = deployed(
        ids,
        c2,
        created=at(2.5),
        states=[("success", at(3)), ("inactive", at(3.5)), ("success", at(4))],
    )
    d4 = succeeded(ids, c1, 5)
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [d1, d2, d3, d4]},
        ids={"c1": c1, "c2": c2},
        clones=[r],
        rows=[
            gh_row("pricing", None, c1, 1, success_id(d1), pinnable=AFTER),
            gh_row("pricing", c1, c2, 3, success_id(d3, 0)),
            gh_row("pricing", c2, c1, 5, success_id(d4)),
        ],
    )


def off_branch(root: Path) -> GHCase:
    """A deployment of a commit that is on no watched ref, and one of a commit the clone does not
    hold (CS2.20): each is reported with that commit, and a side the clone cannot read is not
    offered for pinning."""
    r, (c0, c1) = clone_with(root, 2)
    side = r.commit({"app.py": "hotfix\n"}, parent=c0, message="hotfix")
    elsewhere = "e" * 40
    ids = Ids()
    d1 = succeeded(ids, side, 1)
    d2 = succeeded(ids, elsewhere, 2)
    d3 = succeeded(ids, c1, 3)
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [d1, d2, d3]},
        ids={"side": side, "elsewhere": elsewhere, "c1": c1},
        clones=[r],
        rows=[
            gh_row("pricing", None, side, 1, success_id(d1), pinnable=AFTER),
            gh_row("pricing", side, elsewhere, 2, success_id(d2), pinnable={"before"}),
            gh_row("pricing", elsewhere, c1, 3, success_id(d3), pinnable=AFTER),
        ],
    )


def slow(root: Path) -> GHCase:
    """A deployment created an hour before the window that succeeds inside it, and two that
    succeed in the other order from the one they were created in: `before` follows the order of
    the successes."""
    r, (c0, c1, c2, c3) = clone_with(root, 4)
    ids = Ids()
    long = deployed(ids, c1, created=at(-90), states=[("pending", at(-90)), ("success", at(1))])
    first_made = deployed(ids, c2, created=at(2), states=[("pending", at(2)), ("success", at(6))])
    second_made = deployed(ids, c3, created=at(3), states=[("pending", at(3)), ("success", at(4))])
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [long, first_made, second_made]},
        ids={"c1": c1, "c2": c2, "c3": c3},
        clones=[r],
        rows=[
            gh_row("pricing", None, c1, 1, success_id(long), pinnable=AFTER),
            gh_row("pricing", c1, c3, 4, success_id(second_made)),
            gh_row("pricing", c3, c2, 6, success_id(first_made)),
        ],
    )


def tie(root: Path) -> GHCase:
    """Two deployments to one environment succeed in the same second: the one whose status GitHub
    numbered first came first."""
    r, (c0, c1, c2) = clone_with(root, 3)
    ids = Ids()
    d1 = deployed(ids, c1, created=at(1), states=[("pending", at(1))])
    d2 = deployed(ids, c2, created=at(1), states=[("pending", at(1))])
    d1.statuses.append(gh.Status(id=ids.status(), state="success", created_at=at(2)))
    d2.statuses.append(gh.Status(id=ids.status(), state="success", created_at=at(2)))
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: [d1, d2]},
        ids={"c1": c1, "c2": c2},
        clones=[r],
        rows=[
            gh_row("pricing", None, c1, 2, success_id(d1), pinnable=AFTER),
            gh_row("pricing", c1, c2, 2, success_id(d2)),
        ],
    )


def many(root: Path) -> GHCase:
    """More than a page of everything: 130 deployments, every one a success (pages of 30 by
    default, 100 at most), the last of them with 120 statuses, its success among the oldest."""
    r, pool = clone_with(root, 3)
    ids = Ids()
    made: list[gh.Deployment] = []
    rows: list[ref.Row] = []
    previous: str | None = None
    for n in range(130):
        sha = pool[n % 3]
        minute = -150 + n
        d = succeeded(ids, sha, minute, took=0.25)
        made.append(d)
        rows.append(
            gh_row(
                "pricing",
                previous,
                sha,
                minute,
                success_id(d),
                pinnable=BOTH if previous else AFTER,
            )
        )
        previous = sha
    last = deployed(
        ids, pool[1], created=at(-15), states=[("pending", at(-15)), ("success", at(-14))]
    )
    last.statuses += [
        gh.Status(id=ids.status(), state="in_progress", created_at=at(-13, n)) for n in range(118)
    ]
    made.append(last)
    rows.append(gh_row("pricing", previous, pool[1], -14, success_id(last)))
    return GHCase(
        registry=[registered(r, PROD)],
        repos={SLUG: made},
        ids={str(n): c for n, c in enumerate(pool)},
        clones=[r],
        rows=rows,
        notes={"since": at(-160)},
    )


GH_CASES: dict[str, Callable[[Path], GHCase]] = {
    "basic": basic,
    "rollback": rollback,
    "two_repos": two_repos,
    "mapping": mapping,
    "same_commit": same_commit,
    "off_branch": off_branch,
    "slow": slow,
    "tie": tie,
    "many": many,
}


# --- traces -----------------------------------------------------------------------------------------


@dataclass
class TraceCase:
    observations: list[ref2.Obs]
    settings: dict[str, Any]
    rows: list[ref.Row]  # with no ids: the reference leaves the id's bytes out
    unnamed: int = 0
    unversioned: int = 0
    no_environment: int = 0


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def t_row(
    service: str,
    before: str,
    after: str,
    minutes: float,
    *,
    kind: str = "code_deploy",
    environment: str = "production",
) -> ref.Row:
    return ref.row(
        service,
        before,
        after,
        at(minutes),
        None,
        kind=kind,
        environment=environment,  # type: ignore[arg-type]
        pinnable=BOTH if kind == "model" else (),
        source="otel",
        precision="approximate",
    )


def versions(
    name: str, start: float, *labels: str, environment: str | None = "production"
) -> list[ref2.Obs]:
    """One observation a minute, from `start`, each with the next version."""
    return [svc_obs(start + n, name, v, environment) for n, v in enumerate(labels)]


def canary() -> TraceCase:
    """A rolling deploy with both versions live for a while, under `settle` 3: interleaved spans of
    the new version are not a change until three in a row carry it (CS2.32's canary)."""
    obs = versions("pricing", 0, "v1", "v1", "v2", "v1", "v2", "v1", "v2", "v2", "v2", "v2")
    return TraceCase(
        observations=obs, settings={"settle": 3}, rows=[t_row("pricing", "v1", "v2", 6)]
    )


def alias() -> TraceCase:
    """A model alias that flips back and forth, each version holding for `settle` 2 observations:
    X, then Y, then X, then Y. Three changes; the first and the third have one key (CS2.32)."""
    flips = ["snap-x", "snap-x", "snap-y", "snap-y", "snap-x", "snap-x", "snap-y", "snap-y"]
    obs = [model_obs(n, "gpt-alias", r) for n, r in enumerate(flips)]
    return TraceCase(
        observations=obs,
        settings={"settle": 2},
        rows=[
            t_row("gpt-alias", "snap-x", "snap-y", 2, kind="model"),
            t_row("gpt-alias", "snap-y", "snap-x", 4, kind="model"),
            t_row("gpt-alias", "snap-x", "snap-y", 6, kind="model"),
        ],
        unversioned=0,
    )


def short_flips() -> TraceCase:
    """Flips shorter than `settle` 3: Y twice, Z once, X: nothing is reported."""
    flips = ["snap-x", "snap-y", "snap-y", "snap-x", "snap-z", "snap-x", "snap-y", "snap-y"]
    return TraceCase(
        observations=[model_obs(n, "gpt-alias", r) for n, r in enumerate(flips)],
        settings={"settle": 3},
        rows=[],
    )


def every_flip() -> TraceCase:
    """With `settle` 1 every flip is a change."""
    flips = ["snap-x", "snap-y", "snap-x", "snap-x", "snap-y"]
    return TraceCase(
        observations=[model_obs(n, "gpt-alias", r) for n, r in enumerate(flips)],
        settings={"settle": 1},
        rows=[
            t_row("gpt-alias", "snap-x", "snap-y", 1, kind="model"),
            t_row("gpt-alias", "snap-y", "snap-x", 2, kind="model"),
            t_row("gpt-alias", "snap-x", "snap-y", 4, kind="model"),
        ],
    )


def request_model() -> TraceCase:
    """A change of request model is a different node, not a change (CS2.4): model-a always answered
    by snap-a, then model-b always answered by snap-b. Nothing is reported."""
    obs = [model_obs(n, "model-a", "snap-a") for n in range(3)] + [
        model_obs(3 + n, "model-b", "snap-b") for n in range(3)
    ]
    return TraceCase(observations=obs, settings={"settle": 1}, rows=[])


def response_model() -> TraceCase:
    """The response model differs under an unchanged request model: a model change, `service` the
    request model and `before` and `after` the two response models (CS2.4). Spans with a request
    model and no response model, or the other way round, are no pair."""
    obs = [
        model_obs(0, "gpt-4o", "gpt-4o-2024-08-06"),
        model_obs(1, "gpt-4o", "gpt-4o-2024-08-06"),
        model_obs(2, "gpt-4o", None),
        model_obs(3, None, "gpt-4o-2024-11-20"),
        model_obs(4, "gpt-4o", "gpt-4o-2024-11-20"),
        model_obs(5, "gpt-4o", "gpt-4o-2024-11-20"),
    ]
    return TraceCase(
        observations=obs,
        settings={"settle": 2},
        rows=[
            t_row("gpt-4o", "gpt-4o-2024-08-06", "gpt-4o-2024-11-20", 4, kind="model"),
        ],
        unversioned=2,
    )


def nameless() -> TraceCase:
    """Spans with no service name, an empty one, or one an OpenTelemetry SDK wrote for want of
    one, interleaved with a named service's: counted, and given to no node (CS2.33)."""
    obs = versions("pricing", 0, "v1", "v1", "v2", "v2")
    obs += [
        svc_obs(0.5, None, "v9"),
        svc_obs(1.5, "", "v9"),
        svc_obs(2.5, "unknown_service", "v9"),
        svc_obs(3.5, "unknown_service:python3.12", "v9"),
        model_obs(4.5, "gpt-4o", "snap-q", name=None),
        model_obs(5, "gpt-4o", "snap-r", name="unknown_service:node"),
        model_obs(5.5, "gpt-4o", "snap-r", name=""),
    ]
    # Were the nameless spans' model pairs read, gpt-4o would change from snap-q to snap-r at 5.
    return TraceCase(
        observations=obs, settings={"settle": 2}, rows=[t_row("pricing", "v1", "v2", 2)], unnamed=7
    )


def environments() -> TraceCase:
    """No environment: `environment_when_missing` when it is a name; each environment is its own
    node; an environment that is not an identifier is hashed."""
    obs = versions("pricing", 0, "v1", "v2", environment=None) + versions(
        "pricing", 2, "v1", "v3", environment="staging"
    )
    obs += versions("pricing", 4, "v1", "v4", environment="eu west")
    return TraceCase(
        observations=obs,
        settings={"settle": 1, "environment_when_missing": "production"},
        rows=[
            t_row("pricing", "v1", "v2", 1),
            t_row("pricing", "v1", "v3", 3, environment="staging"),
            t_row("pricing", "v1", "v4", 5, environment=sha("eu west")),
        ],
    )


def dropped_for_environment() -> TraceCase:
    """With `environment_when_missing` None, an observation with no environment, or an empty one,
    is dropped and counted; the rest are read as usual."""
    obs = versions("pricing", 0, "v1", "v2") + [
        svc_obs(2, "pricing", "v3", None),
        svc_obs(3, "pricing", "v4", ""),
    ]
    return TraceCase(
        observations=obs,
        settings={"settle": 1},
        rows=[t_row("pricing", "v1", "v2", 1)],
        no_environment=2,
    )


def unversioned() -> TraceCase:
    """Named with no version and no model pair: counted. Named with no version and a pair: a
    model observation only, not counted. An empty version is no version."""
    obs = versions("pricing", 0, "v1", "v2") + [
        svc_obs(2, "pricing", None),
        svc_obs(3, "pricing", ""),
        svc_obs(4, "search", None, request_model="gpt-4o"),
        model_obs(5, "gpt-4o", "snap-a", name="pricing"),
        model_obs(6, "gpt-4o", "snap-b", name="pricing"),
    ]
    return TraceCase(
        observations=obs,
        settings={"settle": 1},
        rows=[
            t_row("pricing", "v1", "v2", 1),
            t_row("gpt-4o", "snap-a", "snap-b", 6, kind="model"),
        ],
        unversioned=3,
    )


def labels() -> TraceCase:
    """A version, a name and a model that are not identifiers are each replaced by `sha256:` and
    the hash of their text; `names` maps a span's service name to the setup's name; `only` keeps
    the nodes it names, by the name the change carries."""
    long = "build-" + "9" * 220
    obs = [
        svc_obs(0, "pricing-svc", "release 1"),
        svc_obs(1, "pricing-svc", "release 2"),
        svc_obs(2, "search api", "1.0"),
        svc_obs(3, "search api", long),
        svc_obs(4, "billing", "b1"),
        svc_obs(5, "billing", "b2"),
        model_obs(6, "my model", "snap a"),
        model_obs(7, "my model", "snap b"),
    ]
    return TraceCase(
        observations=obs,
        settings={
            "settle": 1,
            "names": {"pricing-svc": "pricing"},
            "only": ["pricing", sha("search api"), sha("my model")],
        },
        rows=[
            t_row("pricing", sha("release 1"), sha("release 2"), 1),
            t_row(sha("search api"), "1.0", sha(long), 3),
            t_row(sha("my model"), sha("snap a"), sha("snap b"), 7, kind="model"),
        ],
    )


TRACE_CASES: dict[str, Callable[[], TraceCase]] = {
    "canary": canary,
    "alias": alias,
    "short_flips": short_flips,
    "every_flip": every_flip,
    "request_model": request_model,
    "response_model": response_model,
    "nameless": nameless,
    "environments": environments,
    "dropped_for_environment": dropped_for_environment,
    "unversioned": unversioned,
    "labels": labels,
}
