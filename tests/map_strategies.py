"""Generated declarations, evidence, layers and changed items for the tests of the system map.

A `world` is everything one map and one walk are made from: a declaration of up
to forty tables over every node kind, with edges of every allowed pair and cycles among them;
edges and nodes a reader of traces and a partner state, to merge; a batch of spans; up to 300 runs
over up to eight scenarios; what was touched and when, for staleness; up to six changed items, some
unmatched and some of another environment; and a pull request's touches.

Every declaration generated is one `from_setup` accepts. The generators keep away from a few
inputs, so no generated test rests on one: a producer's destination named like a declared agent, service, memory store or
index; a message span of kind CLIENT; a message span with neither a side nor a destination; a
span of another environment with children; a released `uses` edge out of a shared node; two
changed items with one name and kind; a memory store, index, model or prompt with a `repo` whose
version is not read by `setup`.

`mod_built` and `ref_built` make the same map, stage by stage, by the module and by the reference.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st

from tests import map_helpers as mh
from tests import map_reference as ref

ENV = mh.ENV
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)  # when the declaration was confirmed
REPOS = ("r0", "r1", "r2")
KINDS = (
    "service",
    "service",
    "service",
    "job",
    "channel",
    "shared",
    "memory",
    "index",
    "model",
    "prompt",
)
SHORT = {
    "agent": "ag",
    "service": "sv",
    "job": "jb",
    "channel": "ch",
    "shared": "sh",
    "memory": "me",
    "index": "ix",
    "model": "mo",
    "prompt": "pr",
}
TOOLS = ("t0", "t1", "t2", "t3", "t4", "look up order")
SCENARIOS = ("sc0", "sc1", "sc2", "sc3", "sc4", "sc5", "sc6", "refund request")
SOURCES = {"trace": ("trace", "otel"), "partner": ("hub", "datadog")}


def examples(n: int) -> settings:
    """Derandomised, as the suite's conftest says: a mutation is caught, or survives, the same way on every run."""
    return settings(
        max_examples=n,
        deadline=None,
        derandomize=True,
        database=None,
        suppress_health_check=list(HealthCheck),
    )


def minutes(n: int) -> datetime:
    return T0 + timedelta(minutes=n)


def text(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat() + "Z"


def some(draw: Any, values: Any, most: int = 2) -> list[Any]:
    values = list(values)
    if not values:
        return []
    return [
        values[i]
        for i in draw(st.lists(st.integers(0, len(values) - 1), max_size=most, unique=True))
    ]


def chance(draw: Any, one_in: int) -> bool:
    return draw(st.integers(0, one_in - 1)) == 0


@st.composite
def declarations(draw: Any, max_tables: int = 40) -> dict[str, Any]:
    """What `from_setup` takes: a declaration it accepts, its tables in a drawn order."""
    system = draw(st.sampled_from(["sys", "sys", "sys", "sys", "Sys Flow", "SYS_FLOW"]))
    plain = ref.is_plain(system)
    kinds = draw(st.lists(st.sampled_from(KINDS), min_size=0, max_size=max_tables - 1))
    tables: dict[str, dict[str, Any]] = {}
    if draw(st.integers(0, 9)) > 0:
        body: dict[str, Any] = {
            "kind": "agent",
            "repo": draw(st.sampled_from(REPOS)),
            "version_from": draw(st.sampled_from(["git", "pipeline"])),
        }
        if chance(draw, 2):
            body["paths"] = ["agent"]
        if chance(draw, 3):
            body["tools"] = some(draw, TOOLS)
        if chance(draw, 4):
            body["versions"] = {
                draw(st.sampled_from(["prompt", "tool_schema", "config"])): {
                    "from": "setup",
                    "files": ["agent/extra.toml"],
                    "read": "hash",
                }
            }
        tables[system if plain else "the-agent"] = body
    shared_alias = False
    for i, kind in enumerate(kinds):
        name = f"{SHORT[kind]}{i}"
        body = {"kind": kind}
        if kind in ("service", "job"):
            if chance(draw, 4) is False:
                body["repo"] = draw(st.sampled_from(REPOS))
            body["version_from"] = draw(st.sampled_from(["git", "pipeline", "github"]))
            if "repo" in body and chance(draw, 2):
                body["paths"] = [f"{kind}s/{name}"]
            if chance(draw, 5):
                body["deploys"] = draw(st.sampled_from(["branch", "recorded"]))
            if chance(draw, 5):
                body["unit"] = draw(st.sampled_from(["u0", "u1"]))
            further = {}
            if chance(draw, 4):
                further["config"] = (
                    {"from": "setup", "files": [f"{kind}s/{name}/config.toml"], "read": "hash"}
                    if "repo" in body
                    else {"from": "configs"}
                )
            if kind == "service" and "repo" not in body and chance(draw, 5):
                further["flag"] = {"from": "flags"}
            if further:
                body["versions"] = further
            if kind == "service":
                body["tools"] = some(draw, TOOLS)
                if chance(draw, 12):
                    body["core"] = True
        elif kind == "channel":
            if chance(draw, 5):
                body["versions"] = {"config": {"from": "broker"}}
        elif kind == "shared":
            form = draw(st.sampled_from(["path", "lockfile", "submodule", "library"]))
            body["form"] = form
            if form == "library":
                body.update(repo=f"{name}-repo", version_from="github")
            else:
                body.update(
                    repo=draw(st.sampled_from(REPOS)),
                    paths=[f"libs/{name}" if form != "lockfile" else f"{name}.lock"],
                )
                if chance(draw, 3):
                    body["version_from"] = "git"
        elif kind in ("memory", "index", "prompt"):
            if chance(draw, 2):
                body.update(
                    repo=draw(st.sampled_from(REPOS)),
                    version_from="setup",
                    files=[f"config/{name}.toml"],
                    read=draw(st.sampled_from(["hash", "id"])),
                )
            else:
                body["version_from"] = draw(st.sampled_from(["git", "vendor"]))
            if kind != "prompt":
                body["tools"] = some(draw, TOOLS, 1)
            elif chance(draw, 4):
                body["tools"] = []
            if chance(draw, 8):
                body["core"] = draw(st.booleans())
        else:  # a model
            body["version_from"] = "measurement"
            if chance(draw, 3):
                shared_alias = shared_alias or chance(draw, 2)
                body["names"] = ["gpt-shared"] if shared_alias and chance(draw, 2) else [f"gpt-{i}"]
            if chance(draw, 5):
                body["core"] = draw(st.booleans())
            if chance(draw, 6):
                body["role"] = "harness"
            if chance(draw, 4):
                body["tools"] = []
        if kind in ("service", "job", "channel", "shared") and chance(draw, 8):
            body["names"] = [f"alias-of-{name}"]
        tables[name] = body

    # Most worlds also hold a small system of fixed shape, each part of it more often than not, so that every rule of
    # the walk has something to act on: a service behind a tool that calls another, a queue with a consumer nothing
    # depends on, a shared directory, a library taken as a released version, a memory store a job writes.
    agent = next((name for name, body in tables.items() if body["kind"] == "agent"), None)
    if not chance(draw, 5):

        def part() -> bool:
            return not chance(draw, 4)

        front: dict[str, Any] = {
            "kind": "service",
            "repo": "r0",
            "paths": ["services/k-svc"],
            "version_from": "git",
            "tools": ["kt0"],
        }
        tables["k-svc"] = front
        if part():
            tables["k-back"] = {"kind": "service", "version_from": "git"}
            front["calls"] = ["k-back"]
        if part():
            tables["k-q"] = {"kind": "channel"}
            front["publishes"] = ["k-q"]
            tables["k-worker"] = {
                "kind": "service",
                "version_from": "pipeline",
                "consumes": ["k-q"],
            }
            if chance(draw, 3):
                tables["k-worker"]["tools"] = ["kt2"]
        if part():
            tables["k-lib"] = {
                "kind": "shared",
                "form": "path",
                "repo": "r0",
                "paths": ["libs/k-lib"],
            }
            front["uses"] = ["k-lib"]
            if agent is not None and chance(draw, 3):
                tables[agent]["uses"] = ["k-lib"]
        if part():
            tables["k-rel"] = {
                "kind": "shared",
                "form": "library",
                "repo": "k-rel-repo",
                "version_from": "github",
            }
            front["uses_release"] = ["k-rel"]
        if part():
            tables["k-mem"] = {"kind": "memory", "version_from": "git", "tools": ["kt1"]}
            tables["k-job"] = {"kind": "job", "version_from": "git", "writes": ["k-mem"]}
            if agent is not None and chance(draw, 2):
                tables[agent]["reads"] = ["k-mem"]
        if agent is not None and chance(draw, 5):
            tables[agent]["calls"] = ["k-svc"]

    of_kind = {k: [t for t, b in tables.items() if b["kind"] == k] for k in ref.TABLE_KINDS}

    def those(*wanted: str) -> list[str]:
        return [t for k in wanted for t in of_kind[k]]

    targets = {
        "calls": those("agent", "service", "model", "memory", "index"),
        "reads": those("prompt", "index", "memory"),
        "consumes": those("channel"),
        "publishes": those("channel"),
        "writes": those("agent", "service", "memory", "index"),
        "uses": those("shared"),
        "uses_release": those("shared"),
        "serves": those("prompt", "index", "memory", "model"),
    }
    for name, body in tables.items():
        kind = body["kind"]
        keys = {
            "agent": ("calls", "reads", "consumes", "publishes", "writes", "uses", "uses_release"),
            "service": (
                "calls",
                "reads",
                "consumes",
                "publishes",
                "writes",
                "uses",
                "uses_release",
                "serves",
            ),
            "job": ("calls", "reads", "consumes", "publishes", "writes", "uses", "uses_release"),
            "shared": ("uses",),
        }.get(kind, ())
        for key in keys:
            often = (
                5
                if kind == "agent"
                else 2
                if key in ("consumes", "publishes", "writes", "uses_release")
                else 3
            )
            if key not in body and not name.startswith("k-") and chance(draw, often):
                picked = [
                    t
                    for t in some(draw, targets[key])
                    if t != name and not (key == "uses_release" and t in body.get("uses", ()))
                ]
                if picked:
                    body[key] = picked

    def cite(repo: str | None, where: str, line: int) -> str:
        return f"{repo or 'r0'}:{where}:{line}"

    for name, body in tables.items():
        body["cited"] = [
            cite(body.get("repo"), f"src/{name}/main.py", n + 1)
            for n in range(draw(st.integers(1, 2)))
        ]
        if ref.KEYS["cites"][ref.TABLE_KINDS.index(body["kind"])] != "-":
            entries = {}
            for key in ("tools", *ref.EDGE_KEYS):
                for target in body.get(key, ()):
                    if key != "uses_release" and not chance(draw, 3):
                        continue
                    entry: dict[str, Any] = {}
                    if key == "uses_release" and not chance(draw, 3) and "repo" in body:
                        covered = (body["paths"][0] + "/") if body.get("paths") else ""
                        entry["dependent"] = [
                            cite(body["repo"], f"{covered}pins.lock", 7)
                        ]  # the line that pins
                    elif chance(draw, 2):
                        entry["dependent"] = [
                            cite(
                                draw(st.sampled_from(REPOS)),
                                f"src/{name}/calls.py",
                                draw(st.integers(1, 3)),
                            )
                        ]
                    if "dependent" not in entry or chance(draw, 2):
                        entry["dependency"] = [
                            cite(
                                tables.get(target, {}).get("repo"),
                                f"src/{name}/serves_{len(entries)}.py",
                                4,
                            )
                        ]
                    if chance(draw, 5):
                        entry["unconfirmed"] = True
                    entries[target] = entry
            if entries:
                body["cites"] = entries

    # a service, a job, a memory store or an index serves a tool or is an end of an edge
    ends = {t for body in tables.values() for key in ref.EDGE_KEYS for t in body.get(key, ())}
    ends |= {
        name
        for name, body in tables.items()
        if any(body.get(key) for key in ("tools", *ref.EDGE_KEYS))
    }
    for name in [
        n
        for n, b in tables.items()
        if b["kind"] in ("service", "job", "memory", "index") and n not in ends
    ]:
        if tables[name]["kind"] == "job":
            others = those("agent", "service", "memory", "index")
            if others:
                tables[name]["writes"] = [others[0]]
            else:
                del tables[name]
        else:
            tables[name]["tools"] = [f"tool_of_{name}"]
    order = draw(st.permutations(sorted(tables)))
    repos = sorted({b["repo"] for b in tables.values() if "repo" in b})
    return {
        "system": system,
        "environment": ENV,
        "depends": {name: tables[name] for name in order},
        "scenarios": draw(st.lists(st.sampled_from(SCENARIOS), max_size=8, unique=True)),
        "granted": some(draw, repos, 4),
        "as_of": T0,
    }


def raw_tools(args: dict[str, Any]) -> list[str]:
    return sorted({t for body in args["depends"].values() for t in body.get("tools", ())})


@st.composite
def seen(draw: Any, m: dict[str, Any], most: int = 6) -> list[dict[str, Any]]:
    """Batches a reader of traces or a partner states, for `merge`: each with its edges and the new nodes they need."""
    new = [
        mh.seen_node("service", "x0"),
        mh.seen_node("service", "x1"),
        mh.seen_node("channel", "q0"),
    ]
    kinds = {n["id"]: n["kind"] for n in [*m["nodes"], *new]}
    ids = sorted(kinds)
    batches = []
    for _ in range(draw(st.integers(0, 3))):
        origin = draw(st.sampled_from(["trace", "partner"]))
        source = draw(st.sampled_from(SOURCES[origin]))
        edges = []
        for _ in range(draw(st.integers(0, most))):
            relation = draw(st.sampled_from(ref.RELATIONS))
            a, b = draw(st.sampled_from(ids)), draw(st.sampled_from(ids))
            if a == b or not ref.allowed(relation, kinds[a], kinds[b]):
                continue
            first = draw(st.integers(20, 200))
            edges.append(
                mh.seen_edge(
                    a,
                    b,
                    relation,
                    origin=origin,
                    source=source,
                    count=draw(st.integers(1, 9)),
                    first=text(minutes(first)),
                    last=text(minutes(first + draw(st.integers(0, 60)))),
                    by_caller=draw(st.booleans()),
                    bridged=draw(st.booleans()),
                )
            )
        before = [e for b in batches for e in b["edges"]]
        if before and chance(
            draw, 2
        ):  # an edge an earlier batch stated, stated again: often by the other origin
            again = before[draw(st.integers(0, len(before) - 1))]
            first = draw(st.integers(20, 200))
            edges.append(
                mh.seen_edge(
                    again["dependent"],
                    again["dependency"],
                    again["relation"],
                    origin=origin,
                    source=source,
                    count=draw(st.integers(1, 9)),
                    first=text(minutes(first)),
                    last=text(minutes(first + draw(st.integers(0, 60)))),
                    by_caller=draw(st.booleans()),
                    bridged=draw(st.booleans()),
                )
            )
        used = {end for e in edges for end in (e["dependent"], e["dependency"])}
        batches.append(
            {"edges": edges, "nodes": [{**n, "origins": [origin]} for n in new if n["id"] in used]}
        )
    return batches


@st.composite
def span_batches(draw: Any, m: dict[str, Any]) -> list[dict[str, Any]]:
    """One batch of spans, as plain dicts in the fixtures' shape."""

    def named(*kinds: str) -> list[str]:
        return [
            name
            for n in m["nodes"]
            if n["kind"] in kinds and "declared" in n["origins"]
            for name in (n["name"], *n["names"])
            if not ref.is_hash(name)
        ]

    services = named("agent", "service") or ["x0"]
    pool = [
        *services,
        *services,
        "x0",
        "x1",
        "has space",
        *named("channel", "shared", "job", "memory")[:3],
    ]
    nameless = [None, "", "unknown_service", "unknown_service:python"]
    destinations = [
        *named("channel"),
        *named("channel"),
        "q0",
        "q1",
        "refund events eu",
        *named("job", "shared")[:2],
    ]
    spans: list[dict[str, Any]] = []
    for t in range(draw(st.integers(1, 3))):
        mine: list[dict[str, Any]] = []
        for i in range(draw(st.integers(1, 7))):
            service = (
                draw(st.sampled_from(nameless)) if chance(draw, 5) else draw(st.sampled_from(pool))
            )
            parent = (
                draw(st.sampled_from(mine))["span_id"] if mine and not chance(draw, 4) else None
            )
            shape = draw(
                st.sampled_from(
                    ["plain", "plain", "plain", "client", "producer", "consumer", "sideless"]
                )
            )
            s = mh.span(
                f"s{t}-{i}",
                service,
                trace=f"tr{t}",
                parent=parent,
                kind=draw(st.sampled_from(["SERVER", "INTERNAL"])),
                environment=draw(st.sampled_from([ENV, ENV, None])),
                at=text(minutes(300 + len(spans))),
            )
            if shape == "client":
                s["span_kind"] = "CLIENT"
                remote = draw(st.sampled_from([None, "ext0", "ext1", *services]))
                s["remote_service"] = None if remote == service else remote
            elif shape in ("producer", "consumer"):
                upper = shape.upper()
                operation = draw(
                    st.sampled_from(
                        {
                            "producer": ["send", "create", None],
                            "consumer": ["process", "receive", None],
                        }[shape]
                    )
                )
                s["span_kind"] = (
                    upper if operation is None else draw(st.sampled_from([upper, None, "INTERNAL"]))
                )
                s["operation"] = operation
                s["destination"] = (
                    draw(st.sampled_from(destinations)) if chance(draw, 3) is False else None
                )
                if s["destination"] is None:
                    s["at"] = text(
                        minutes(300)
                    )  # a pair with no destination is seen at one time, whichever span gives it
                if shape == "consumer":
                    producers = [
                        p
                        for p in spans + mine
                        if p["operation"] in ("send", "create") or p["span_kind"] == "PRODUCER"
                    ]
                    s["links"] = [[p["trace_id"], p["span_id"]] for p in some(draw, producers, 2)]
            elif shape == "sideless":
                s.update(
                    operation="settle",
                    destination=draw(st.sampled_from(destinations)),
                    span_kind=None,
                )
            mine.append(s)
        spans.extend(mine)
    for j in range(draw(st.integers(0, 2))):  # another environment's spans: leaves nothing links to
        spans.append(
            mh.span(
                f"other-{j}",
                draw(st.sampled_from(pool)),
                trace="tr0",
                parent=spans[0]["span_id"] if spans[0]["trace_id"] == "tr0" else None,
                kind="SERVER",
                environment="staging",
                at=text(minutes(400 + j)),
            )
        )
    return list(draw(st.permutations(spans)))


@st.composite
def worlds(draw: Any, max_tables: int = 12, max_runs: int = 300) -> dict[str, Any]:
    args = draw(declarations(max_tables))
    m = ref.from_setup(**args)
    batches = draw(seen(m))
    spans = draw(span_batches(m)) if chance(draw, 2) else []
    tools = [*raw_tools(args), "ghost_tool", "look up ghost"]
    scenarios = [*args["scenarios"], "unlisted"]
    runs, budget = [], max_runs
    groups = [s for s in args["scenarios"] if not chance(draw, 4)] + some(draw, scenarios, 3)
    for scenario in groups:
        called = some(draw, tools[:-2], 3) + (
            [draw(st.sampled_from(tools[-2:]))] if chance(draw, 10) else []
        )
        count = min(budget, draw(st.sampled_from([1, 2, 3, 29, 30, 31, 40])))
        start = draw(st.integers(60, 180))
        runs += [
            {"scenario": scenario, "at": minutes(start + k), "tools": called} for k in range(count)
        ]
        budget -= count
    cited = sorted(
        {
            (c["at"].split(":", 1)[0], c["at"].split(":", 1)[1].rsplit(":", 1)[0])
            for e in m["edges"]
            for o in e["origins"]
            for c in o["cited"]
        }
    )
    touched: dict[str, list[tuple[str, datetime]]] = {}
    for repo, path in (
        cited if chance(draw, 4) else some(draw, cited, 4)
    ):  # now and then every cited file is touched
        touched.setdefault(repo, []).append(
            (path, minutes(draw(st.sampled_from([-30, 0, 1, 90, 90]))))
        )
    touched.setdefault("r0", []).append(("docs/never-cited.md", minutes(500)))
    node_ids = sorted(n["id"] for n in m["nodes"]) + ["service:x0", "channel:q0"]
    changed_at = {i: minutes(draw(st.integers(0, 260))) for i in some(draw, node_ids, 4)}
    held = sorted(
        {name for n in m["nodes"] if n["kind"] != "scenario" for name in (n["name"], *n["names"])}
    )
    primary = {
        name: ref.PRIMARY[n["kind"]]
        for n in m["nodes"]
        if n["kind"] in ref.TABLE_KINDS
        for name in (n["name"], *n["names"])
    }
    behind = sorted(
        name
        for name, n in ((n["name"], n) for n in m["nodes"])
        if n["kind"] in ("service", "job", "shared", "channel", "memory")
    )
    fixed = [name for name in held if name.startswith("k-")]
    name_pool = [
        *held,
        *behind,
        *behind,
        *fixed,
        *fixed,
        *fixed,
        "x0",
        "q0",
        "nope",
        "sv0x",
        "ghost_tool",
    ]
    items, taken = [], set()
    moved = [(e["dependent"], e["dependency"]) for e in m["edges"] if e["relation"] == "uses"]
    together = []
    if moved and chance(
        draw, 3
    ):  # one movement reported on a shared node and on a node that uses it
        user, shared = (by.split(":", 1)[1] for by in draw(st.sampled_from(moved)))
        if not ref.is_hash(user):
            together = [
                (shared, "code_deploy", ["ev-move"]),
                (user, "code_deploy", ["ev-move"] if chance(draw, 4) is False else ["ev-own"]),
            ]
    waited_on = sorted(
        {
            e["dependency"].split(":", 1)[1]
            for e in m["edges"]
            if e["relation"] == "uses" and e["released"]
        }
    )
    if (
        waited_on and not together and chance(draw, 2)
    ):  # a shared node some user takes as a released version
        together = [(draw(st.sampled_from(waited_on)), "code_deploy", [])]
    for i in range(draw(st.integers(1 if together else 0, 6))):
        if together:
            name, kind, events = together.pop()
        else:
            name = draw(st.sampled_from(name_pool))
            kind = (
                primary.get(name)
                if chance(draw, 2)
                else draw(st.sampled_from([*ref.CHANGE_KINDS, None]))
            )
            events = some(draw, ["ev0", "ev1"], 2)
        if (name, kind) in taken:
            continue
        taken.add((name, kind))
        items.append(
            ref.item(
                name,
                kind,
                environment=draw(st.sampled_from([ENV, ENV, ENV, ENV, ENV, None, "staging"])),
                keys=[f"{i:016x}"],
                events=events,
            )
        )
    repos = sorted({n["repo"] for n in m["nodes"] if n["repo"]})
    paths = sorted(
        {p + "/x.py" for n in m["nodes"] for p in n["paths"]}
        | {f for n in m["nodes"] for v in n["versions"] for f in v["files"]}
        | {p for n in m["nodes"] for p in n["paths"]}
        | {"Makefile", "libs/shx.py", "README.md"}
    )
    touches = []
    for repo in some(draw, [*repos, "elsewhere"], 2):
        touches.append(
            {
                "repo": repo,
                "paths": some(draw, paths, 3),
                "renamed_from": some(draw, paths, 1),
                "whole": chance(draw, 6),
            }
        )
    return {
        "args": args,
        "batches": batches,
        "spans": spans,
        "runs": runs,
        "observes": draw(st.sampled_from([["tool"], ["tool"], ["tool", "memory"]])),
        "touched": touched,
        "changed_at": changed_at,
        "items": items,
        "touches": touches,
        "min_runs": draw(st.sampled_from([1, 1, 3, 30])),
        "core_changed_at": draw(
            st.sampled_from([None, None, minutes(0), minutes(100), minutes(400)])
        ),
    }


# --- the same map, stage by stage, by the module and by the reference --------------------------------


def ref_built(world: dict[str, Any]) -> dict[str, Any]:
    m = ref.from_setup(**world["args"])
    for batch in world["batches"]:
        m = ref.merge(m, edges=batch["edges"], nodes=batch["nodes"])
    if world["spans"]:
        m = ref.edges_from_spans(
            m, spans=[mh.span_ref(s) for s in world["spans"]], origin="trace", source="trace"
        )
    m = ref.layer(
        m, runs=[ref.run_reach(m, **r) for r in world["runs"]], observes=world["observes"]
    )
    return ref.mark_stale(m, touched=world["touched"], changed_at=world["changed_at"])


def mod_built(world: dict[str, Any], upto: str = "stale") -> Any:
    mod = mh.M()
    m = mod.from_setup(**world["args"])
    if upto == "setup":
        return m
    for batch in world["batches"]:
        m = mod.merge(
            m,
            edges=[mh.edge_obj(e) for e in batch["edges"]],
            nodes=[mh.node_obj(n) for n in batch["nodes"]],
        )
    if upto == "merged":
        return m
    if world["spans"]:
        m = mod.edges_from_spans(
            m, spans=[mh.span_obj(s) for s in world["spans"]], origin="trace", source="trace"
        )
    if upto == "spans":
        return m
    m = mod.layer(
        m, runs=[mod.run_reach(m, **r) for r in world["runs"]], observes=tuple(world["observes"])
    )
    if upto == "layer":
        return m
    return mod.mark_stale(m, touched=world["touched"], changed_at=world["changed_at"])


def walk_args(world: dict[str, Any], door: str = "changes") -> dict[str, Any]:
    return {
        "door": door,
        "min_runs": world["min_runs"],
        "core_changed_at": world["core_changed_at"],
        "change_set": None,
        "declaration_changed": False,
    }


def ref_walk(m: dict[str, Any], world: dict[str, Any]) -> dict[str, Any]:
    return ref.walk(m, changed=world["items"], unmatched_paths=[], **walk_args(world))


def mod_walk(m: Any, world: dict[str, Any], items: Any = None) -> Any:
    items = world["items"] if items is None else items
    return mh.M().walk(
        m, changed=[mh.changed_obj(i) for i in items], unmatched_paths=(), **walk_args(world)
    )
