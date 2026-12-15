"""Generated histories for the branch, setup and pipeline sources:
two registered repos, a few services, a small pool of commits per repo so a return to an earlier
commit is common, and times on a grid of whole minutes so ties are common, within one ref and
across the two repos.

A `World` is a plain description; `build` makes it real in a folder: a monorepo with five
services (two with overlapping paths, one that is the whole repo, one recorded) and five declared
nodes, and a second repo with one service. The histories hold, by construction and by chance:

- force-pushes: a commit of the pool may have no parent, or a parent that is not the tip, and the
  ref may move to any commit of the pool, back as well as forward;
- a commit off the watched branch: a commit of the pool the ref never points at, which a deploy
  report may name;
- a monorepo with several services and declared paths; a movement that touches no service with
  paths (only `docs/` changes); a version reached twice;
- two repos moving in the same second, and one ref moving twice in one second;
- a deploy, a rollback and a redeploy of one version, as report lines and as movements;
- a short id: every report line may name its commits by a prefix (`shorten`);
- a shallow clone: `build_cloned` makes the same history in two real clones, one of depth one.

`test_cs2_properties.py::test_the_generated_histories_hold_every_case` finds each of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from hypothesis import strategies as st

from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_git import Spec
from tests.own_helpers import at, decl, entry, svc

MONO, SOLO = "mono", "solo"
CREATED = at(-20)
AREAS = (
    "pricing",
    "search",
    "common",
    "billing",
    "docs",
    "prompt",
    "tools",
    "config",
    "index",
    "memory",
)

MONO_SERVICES = [
    svc("pricing", ["services/pricing"]),
    svc("search", ["services/search"]),
    svc("platform", ["libs", "services/search"]),
    svc("web", []),
    svc("billing", ["services/billing"], deploys="recorded"),
]
MONO_DECLARED = [
    decl("support-prompt", "prompt", ["prompts/system.md"]),
    decl("support-tools", "tool_schema", ["tools/a.json", "tools/b.json"]),
    decl("app-config", "config", ["config/app.toml"]),
    decl("kb-index", "index", ["index/build.json"], read="id", key="index.build"),
    decl("agent-memory", "memory", ["memory/id.txt"], read="id"),
]
SOLO_SERVICES = [svc("notifier", [])]
SOLO_DECLARED = [decl("notifier-prompt", "prompt", ["prompt.md"])]


@dataclass(frozen=True)
class Commit:
    state: tuple[int, ...]  # one small number for each of AREAS
    parent: int | None  # an earlier commit of the pool, or None for a commit with no history
    salt: int  # so two commits may hold the same files


@dataclass(frozen=True)
class RepoHistory:
    pool: tuple[Commit, ...]
    start: int  # the commit the ref is created at
    moves: tuple[tuple[int, int], ...]  # (commit of the pool, minute), minutes never decreasing


@dataclass(frozen=True)
class Deploy:
    service: str
    commit: int  # of the pool of the repo that registers the service
    before: int | None
    minute: int
    second: int


@dataclass(frozen=True)
class World:
    mono: RepoHistory
    solo: RepoHistory
    deploys: tuple[Deploy, ...]


def mono_files(commit: Commit) -> dict[str, bytes]:
    v = dict(zip(AREAS, commit.state))
    files = {
        "services/pricing/app.py": f"PRICING = {v['pricing']}\n",
        "services/search/app.py": f"SEARCH = {v['search']}\n",
        "libs/common/util.py": f"COMMON = {v['common']}\n",
        "services/billing/app.py": f"BILLING = {v['billing']}\n",
        "docs/readme.md": f"docs {v['docs']} salt {commit.salt}\n",
        "tools/a.json": '{"name": "refund"}\n',
        "tools/b.json": '{"name": "lookup", "v": ' + str(v["tools"]) + "}\n",
        "config/app.toml": f"limit = {v['config']}\r\n",
        "index/build.json": '{"index": {"build": "'
        + ("idx 48" if v["index"] == 2 else f"idx-48{v['index']}")
        + '"}}\n',
        "memory/id.txt": f"  mem-{v['memory']}\n",
    }
    if v["prompt"]:  # at 0 the prompt's file is not there
        files["prompts/system.md"] = f"You are a support agent. Version {v['prompt']}.\n"
    return {path: content.encode() for path, content in files.items()}


def solo_files(commit: Commit) -> dict[str, bytes]:
    return {
        "app.py": f"v{commit.state[0]} salt {commit.salt}\n".encode(),
        "prompt.md": f"notify {commit.state[1]}\n".encode(),
    }


def commits(n_areas: int, top: int) -> st.SearchStrategy[tuple[Commit, ...]]:
    @st.composite
    def pool(draw: st.DrawFn) -> tuple[Commit, ...]:
        size = draw(st.integers(2, 5))
        made: list[Commit] = []
        for i in range(size):
            if made and draw(st.integers(0, 3)):
                # most commits change one or two areas of an earlier one
                parent = draw(st.sampled_from([i - 1, i - 1, *range(i)]))
                state = list(made[parent].state)
                for area in draw(st.lists(st.integers(0, n_areas - 1), min_size=0, max_size=2)):
                    state[area] = draw(st.integers(0, top))
            else:
                parent = None if not made or draw(st.booleans()) else draw(st.integers(0, i - 1))
                state = [draw(st.integers(0, top)) for _ in range(n_areas)]
            made.append(Commit(state=tuple(state), parent=parent, salt=draw(st.integers(0, 1))))
        return tuple(made)

    return pool()


@st.composite
def histories(draw: st.DrawFn, n_areas: int, top: int, max_moves: int) -> RepoHistory:
    pool = draw(commits(n_areas, top))
    targets = draw(st.lists(st.integers(0, len(pool) - 1), min_size=1, max_size=max_moves))
    minutes = sorted(
        draw(st.lists(st.integers(1, 6), min_size=len(targets), max_size=len(targets)))
    )
    return RepoHistory(
        pool=pool, start=draw(st.integers(0, len(pool) - 1)), moves=tuple(zip(targets, minutes))
    )


@st.composite
def worlds(draw: st.DrawFn) -> World:
    mono = draw(histories(len(AREAS), 2, 6))
    solo = draw(histories(2, 1, 3))
    deploys = []
    for _ in range(draw(st.integers(0, 5))):
        service = draw(
            st.sampled_from(["pricing", "pricing", "search", "billing", "notifier", "checkout"])
        )
        pool = solo.pool if service == "notifier" else mono.pool
        deploys.append(
            Deploy(
                service=service,
                commit=draw(st.integers(0, len(pool) - 1)),
                before=draw(st.one_of(st.none(), st.integers(0, len(pool) - 1))),
                minute=draw(st.integers(1, 6)),
                second=draw(st.sampled_from([0, 0, 30])),
            )
        )
    if len(mono.pool) > 1 and draw(st.integers(0, 3)) == 0:
        # one version deployed, rolled back and deployed again, each its own report
        service = draw(st.sampled_from(["pricing", "billing", "checkout"]))
        b, a = draw(
            st.lists(st.integers(0, len(mono.pool) - 1), min_size=2, max_size=2, unique=True)
        )
        first = draw(st.integers(1, 4))
        deploys += [
            Deploy(service=service, commit=c, before=None, minute=first + n, second=15)
            for n, c in enumerate((b, a, b))
        ]
    return World(mono=mono, solo=solo, deploys=tuple(deploys))


@st.composite
def windows(draw: st.DrawFn) -> tuple[datetime, datetime, datetime]:
    """`(since, seam, until)` on the grid, with the seam strictly inside."""
    a, b, c = sorted(draw(st.lists(st.integers(-1, 16), min_size=3, max_size=3, unique=True)))
    return at(a / 2), at(b / 2), at(c / 2)


# --- making a world real ----------------------------------------------------------------------------


@dataclass
class Built:
    world: World
    repos: dict[str, og.Repo]
    ids: dict[str, list[str]]  # each repo's pool, as commit ids
    registry: list[dict[str, Any]]

    def models(self) -> list[ref.Model]:
        return [oh.model_of(self.repos[r["name"]], r) for r in self.registry]

    def lines(self, *, short: bool = False) -> list[str]:
        """The world's deploys as report lines, each under its own event id."""
        texts = []
        for n, d in enumerate(self.world.deploys):
            pool = self.ids[SOLO if d.service == "notifier" else MONO]
            after, before = pool[d.commit], None if d.before is None else pool[d.before]
            if after == before:
                before = None
            if short and d.service != "checkout":
                after, before = after[:14], None if before is None else before[:14]
            texts.append(
                oh.line(
                    after,
                    service=d.service,
                    before=before,
                    id=f"run-{n}",
                    when=at(d.minute, d.second),
                )
            )
        return texts


def specs(history: RepoHistory, files: Any) -> list[Spec]:
    return [
        Spec(files(c), parent=c.parent, message=f"commit {i}") for i, c in enumerate(history.pool)
    ]


def registry_of(repos: dict[str, og.Repo]) -> list[dict[str, Any]]:
    return [
        entry(repos[MONO], MONO, services=MONO_SERVICES, declared=MONO_DECLARED),
        entry(repos[SOLO], SOLO, services=SOLO_SERVICES, declared=SOLO_DECLARED),
    ]


def build(world: World, root: Path) -> Built:
    """The world as two repositories whose watched refs moved as it says, each movement one
    update of the ref at its minute."""
    repos, ids = {}, {}
    for name, history, files in ((MONO, world.mono, mono_files), (SOLO, world.solo, solo_files)):
        r = og.Repo(root / name)
        ids[name] = r.commits(specs(history, files))
        r.move(ids[name][history.start], CREATED)
        for target, minute in history.moves:
            r.move(ids[name][target], at(minute))
        repos[name] = r
    return Built(world=world, repos=repos, ids=ids, registry=registry_of(repos))


def build_cloned(world: World, root: Path, *, depth: int | None) -> Built:
    """The same world as real clones of real repositories over `file://`, fetched after every
    push; with `depth`, shallow clones."""
    repos, ids = {}, {}
    for name, history, files in ((MONO, world.mono, mono_files), (SOLO, world.solo, solo_files)):
        origin = og.Repo(root / f"origin-{name}")
        ids[name] = origin.commits(specs(history, files))
        origin.branch(ids[name][history.start])
        clone = og.clone(origin, root / name, depth=depth)
        # A fresh clone keeps no log of its remote branch: the first fetch that moves it starts one.
        for target, minute in history.moves:
            origin.branch(ids[name][target])
            clone.fetch(at(minute))
        repos[name] = clone
    return Built(world=world, repos=repos, ids=ids, registry=registry_of(repos))


# --- what a world holds, read from its description ---------------------------------------------------


def tips(history: RepoHistory) -> list[int]:
    return [history.start, *(target for target, _ in history.moves)]


def movements(history: RepoHistory) -> list[tuple[int, int, int]]:
    """`(from, to, minute)` for each move that changes the tip."""
    seq = tips(history)
    return [
        (old, new, minute)
        for old, new, (_, minute) in zip(seq, seq[1:], history.moves)
        if old != new
    ]


def ancestors(history: RepoHistory, commit: int) -> set[int]:
    seen: set[int] = set()
    current: int | None = commit
    while current is not None and current not in seen:
        seen.add(current)
        current = history.pool[current].parent
    return seen


def has_force_push(world: World) -> bool:
    return any(old not in ancestors(world.mono, new) for old, new, _ in movements(world.mono))


def has_rewind_and_re_push(world: World) -> bool:
    moves = [(old, new) for old, new, _ in movements(world.mono)]
    return any(
        moves[i] == moves[j] and moves[i][::-1] in moves[i + 1 : j]
        for i in range(len(moves))
        for j in range(i + 2, len(moves))
    )


def has_commit_off_the_branch(world: World) -> bool:
    return any(
        d.service != "notifier" and d.service != "checkout" and d.commit not in tips(world.mono)
        for d in world.deploys
    )


def has_same_second_in_two_repos(world: World) -> bool:
    return bool({m for _, _, m in movements(world.mono)} & {m for _, _, m in movements(world.solo)})


def has_same_second_in_one_ref(world: World) -> bool:
    minutes = [m for _, _, m in movements(world.mono)]
    return len(minutes) != len(set(minutes))


def has_movement_touching_no_service_with_paths(world: World) -> bool:
    code = slice(0, 4)  # pricing, search, common, billing
    return any(
        world.mono.pool[old].state[code] == world.mono.pool[new].state[code]
        for old, new, _ in movements(world.mono)
    )


def has_deploy_rollback_redeploy(world: World) -> bool:
    by_service: dict[str, list[int]] = {}
    for d in sorted(world.deploys, key=lambda d: (d.minute, d.second)):
        by_service.setdefault(d.service, []).append(d.commit)
    return any(
        seq[i] == seq[i + 2] != seq[i + 1]
        for seq in by_service.values()
        for i in range(len(seq) - 2)
    )


def has_declared_version_reached_twice(world: World) -> bool:
    seq = [world.mono.pool[t].state[AREAS.index("prompt")] for t in tips(world.mono)]
    return any(
        seq[i] == seq[j] and any(v != seq[i] for v in seq[i + 1 : j])
        for i in range(len(seq))
        for j in range(i + 2, len(seq))
    )


CASES = {
    "a force-push": has_force_push,
    "a rewind and a re-push of one version": has_rewind_and_re_push,
    "a deploy of a commit off the watched branch": has_commit_off_the_branch,
    "two repos moving in the same second": has_same_second_in_two_repos,
    "one ref moving twice in one second": has_same_second_in_one_ref,
    "a movement that touches no service with paths": has_movement_touching_no_service_with_paths,
    "a deploy, a rollback and a redeploy of one version": has_deploy_rollback_redeploy,
    "a declared version reached twice": has_declared_version_reached_twice,
}
