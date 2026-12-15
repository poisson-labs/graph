"""Shared builders for the tests of the system map.

`poisson_graph.map` is reached through `M()`, an import made when a test runs, never when a
module is imported, so a missing module fails the test that needs it and nothing fails at
collection. The change record and change sets are reached through `poisson_graph` and
`poisson_graph.sets`.

How the module is held to the reference (`tests/map_reference.py`). The reference works on plain
dicts in the shape of the JSON documents. A map or a walk the module gives is laid beside it as
`doc(x)`, the module's own `to_json` read back as a dict. Each function is checked on its own: the
reference is handed the module's own map (as that dict) and must give what the module gives next.
So one function's difference from the reference fails its own comparison (`same`) and never
spoils the next.

`same` leaves out one thing: a document's own `id`, which is never compared with the reference's
and is checked against the SHA-256 of the module's own text (GR1.43). Everything else is
compared: a node's `unit`, `deploys` on a further version, and every origin a node carries.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
import tomllib
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tests import map_reference as ref

MAP = "poisson_graph.map"
FIXTURES = Path(__file__).parent / "fixtures"
FIX = FIXTURES / "map"
SURFACE = json.loads((FIXTURES / "map_surface.json").read_text())

ENV = "production"
#: The product's default. The system map has none; this is the suite's.
MIN_RUNS = 30


def M() -> Any:
    """`poisson_graph.map`, imported when a test asks for it."""
    return importlib.import_module(MAP)


def invalid() -> tuple[type[BaseException], ...]:
    """A declaration, an object or a file that breaks a rule."""
    return (M().InvalidMap,)


def bad_call() -> tuple[type[BaseException], ...]:
    """An object built with a missing keyword or a positional argument."""
    return (TypeError, M().InvalidMap)


def at(text: str | None) -> datetime | None:
    """A time written as the documents write it."""
    return (
        None
        if text is None
        else datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    )


def read(name: str) -> Any:
    """A fixture under `tests/fixtures/map/`: TOML or JSON by its name."""
    path = FIX / name
    return (
        tomllib.loads(path.read_text()) if name.endswith(".toml") else json.loads(path.read_text())
    )


def names(folder: str, ending: str) -> list[str]:
    return sorted(p.name for p in (FIX / folder).iterdir() if p.name.endswith(ending))


# --- a declaration, and what from_setup is given ---------------------------------------------------


def setup_args(example: str, *, file: str = "declaration.toml", edit: Any = None) -> dict[str, Any]:
    """What `from_setup` takes for one of the two worked examples. `edit` changes the tables first."""
    decl, given = copy.deepcopy(read(f"{example}/{file}")), read(f"{example}/given.json")
    if edit is not None:
        edit(decl["depends"])
    return {
        "system": decl["system"]["name"],
        "environment": given["environment"],
        "depends": decl["depends"],
        "scenarios": [s["id"] for s in decl.get("scenarios", [])],
        "granted": given["granted"],
        "as_of": at(given["as_of"]),
    }


def args_of(
    decl: Mapping[str, Any],
    *,
    granted: Iterable[str] = (),
    environment: str = ENV,
    as_of: str = "2026-11-12T10:00:00Z",
) -> dict[str, Any]:
    """What `from_setup` takes for a declaration read from one file."""
    return {
        "system": decl["system"]["name"],
        "environment": environment,
        "depends": decl.get("depends", {}),
        "scenarios": [s["id"] for s in decl.get("scenarios", [])],
        "granted": list(granted),
        "as_of": at(as_of),
    }


def runs_of(example: str) -> list[dict[str, Any]]:
    """The run records of an example: each run's scenario, time and tool names."""
    return [
        {"scenario": r["scenario"], "at": at(r["at"]), "tools": r["tools"]}
        for r in read(f"{example}/runs.json")
    ]


def ref_map(
    example: str,
    *,
    file: str = "declaration.toml",
    edit: Any = None,
    layer: bool = True,
    observes: Iterable[str] = ("tool",),
) -> dict[str, Any]:
    """The example's map by the reference alone: the declaration, then the layer of its runs."""
    m = ref.from_setup(**setup_args(example, file=file, edit=edit))
    if layer:
        m = ref.layer(
            m, runs=[ref.run_reach(m, **r) for r in runs_of(example)], observes=list(observes)
        )
    return m


def mod_map(
    example: str,
    *,
    file: str = "declaration.toml",
    edit: Any = None,
    layer: bool = True,
    observes: Iterable[str] = ("tool",),
) -> Any:
    """The example's map by the module alone."""
    mod = M()
    m = mod.from_setup(**setup_args(example, file=file, edit=edit))
    if layer:
        m = mod.layer(
            m, runs=[mod.run_reach(m, **r) for r in runs_of(example)], observes=tuple(observes)
        )
    return m


def with_names(case: Mapping[str, Any]) -> Any:
    """An edit that gives tables the aliases a case asks for, or `None`."""
    if "names" not in case:
        return None
    return lambda depends: [
        depends[table].__setitem__("names", list(aliases))
        for table, aliases in case["names"].items()
    ]


def touched_of(case: Mapping[str, Any]) -> dict[str, list[tuple[str, datetime]]]:
    """What a case says was touched, and when, as `mark_stale` takes it."""
    return {
        repo: [(path, at(when)) for path, when in pairs]
        for repo, pairs in case.get("touched", {}).items()
    }


def case_ref_map(example: str, case: Mapping[str, Any]) -> dict[str, Any]:
    """The map a case of `<example>/walks.json` is walked on, by the reference."""
    m = ref_map(
        example,
        file=case.get("declaration", "declaration.toml"),
        edit=with_names(case),
        observes=case.get("observes", ("tool",)),
    )
    return ref.mark_stale(m, touched=touched_of(case), changed_at={}) if "touched" in case else m


def case_mod_map(example: str, case: Mapping[str, Any]) -> Any:
    """The same map, by the module."""
    m = mod_map(
        example,
        file=case.get("declaration", "declaration.toml"),
        edit=with_names(case),
        observes=case.get("observes", ("tool",)),
    )
    return M().mark_stale(m, touched=touched_of(case), changed_at={}) if "touched" in case else m


def walk_cases() -> list[tuple[str, dict[str, Any]]]:
    """Every walk written out by hand, for each of the three examples."""
    return [
        (example, case)
        for example in ("demo", "platform", "lab")
        for case in read(f"{example}/walks.json")
    ]


# --- the module's objects from plain values, and back ----------------------------------------------


def doc(x: Any) -> dict[str, Any]:
    """A map or a walk of the module's, as the dict its own `to_json` reads back to."""
    return json.loads(M().to_json(x))


def plain(x: Any) -> Any:
    """Any object of the module's as plain values: a dict of its fields, lists for tuples, text for times."""
    if isinstance(x, datetime):
        return ref.time_text(x)
    if isinstance(x, (tuple, list)):
        return [plain(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted(plain(v) for v in x)
    fields = SURFACE["fields"].get(type(x).__name__)
    if fields is not None:
        return {f: plain(getattr(x, f)) for f in fields}
    return x


def changed_obj(i: Mapping[str, Any]) -> Any:
    return M().Changed(
        name=i["name"],
        change_kind=i.get("change_kind"),
        environment=i.get("environment"),
        keys=tuple(i.get("keys", ())),
        events=tuple(i.get("events", ())),
    )


def items_of(changed: Iterable[Any]) -> list[dict[str, Any]]:
    """The module's `Changed` records as the reference's items."""
    return ref.sort_items(
        ref.item(c.name, c.change_kind, environment=c.environment, keys=c.keys, events=c.events)
        for c in changed
    )


def span(
    span_id: str,
    service: str | None = None,
    *,
    trace: str = "t1",
    parent: str | None = None,
    kind: str | None = "INTERNAL",
    namespace: str | None = None,
    environment: str | None = ENV,
    remote: str | None = None,
    destination: str | None = None,
    operation: str | None = None,
    links: Iterable[Iterable[str]] = (),
    at: str = "2026-11-12T11:00:00Z",
) -> dict[str, Any]:
    """One span's facts as a plain dict, in the fixtures' shape."""
    return {
        "trace_id": trace,
        "span_id": span_id,
        "parent_id": parent,
        "service": service,
        "namespace": namespace,
        "environment": environment,
        "span_kind": kind,
        "remote_service": remote,
        "destination": destination,
        "operation": operation,
        "links": [list(link) for link in links],
        "at": at,
    }


def span_obj(s: Mapping[str, Any]) -> Any:
    return M().SpanFacts(
        trace_id=s["trace_id"],
        span_id=s["span_id"],
        parent_id=s["parent_id"],
        service=s["service"],
        namespace=s["namespace"],
        environment=s["environment"],
        span_kind=s["span_kind"],
        remote_service=s["remote_service"],
        destination=s["destination"],
        operation=s["operation"],
        links=tuple(tuple(link) for link in s["links"]),
        at=at(s["at"]),
    )


def span_ref(s: Mapping[str, Any]) -> dict[str, Any]:
    """The same span for the reference, its time read."""
    return {**s, "at": at(s["at"])}


def touch_obj(t: Mapping[str, Any]) -> Any:
    return M().PathTouch(
        repo=t["repo"],
        paths=tuple(t["paths"]),
        renamed_from=tuple(t["renamed_from"]),
        whole=t["whole"],
    )


def touches_of(listing: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A pull request's file list, as GitHub's API gives it, as the touches the path door takes."""
    if listing.get("whole"):
        return [{"repo": listing["repo"], "paths": [], "renamed_from": [], "whole": True}]
    files = listing["files"]
    return [
        {
            "repo": listing["repo"],
            "paths": [f["filename"] for f in files],
            "renamed_from": [f["previous_filename"] for f in files if f.get("previous_filename")],
            "whole": False,
        }
    ]


def citation_obj(c: Mapping[str, Any]) -> Any:
    repo, rest = c["at"].split(":", 1)
    path, line = rest.rsplit(":", 1)
    return M().Citation(repo=repo, path=path, line=int(line), end=c["end"])


def origin_obj(o: Mapping[str, Any]) -> Any:
    return M().Origin(
        origin=o["origin"],
        source=o["source"],
        as_of=at(o["as_of"]),
        cited=None if o.get("cited") is None else tuple(citation_obj(c) for c in o["cited"]),
        cited_count=o["cited_count"],
        count=o["count"],
        first_seen=at(o["first_seen"]),
        last_seen=at(o["last_seen"]),
        named_by_caller=o["named_by_caller"],
        through_unnamed=o["through_unnamed"],
    )


def edge_obj(e: Mapping[str, Any]) -> Any:
    return M().Edge(
        dependent=e["dependent"],
        dependency=e["dependency"],
        relation=e["relation"],
        released=e["released"],
        unconfirmed=e["unconfirmed"],
        stale=e["stale"],
        origins=tuple(origin_obj(o) for o in e["origins"]),
    )


def version_obj(v: Mapping[str, Any]) -> Any:
    return M().Version(
        change_kind=v["change_kind"],
        source=v["source"],
        deploys=v["deploys"],
        files=None if v.get("files") is None else tuple(v["files"]),
        read=v["read"],
        key=v.get("key"),
        how=v["how"],
    )


def node_obj(n: Mapping[str, Any]) -> Any:
    return M().Node(
        id=n["id"],
        kind=n["kind"],
        name=n["name"],
        names=tuple(n["names"]),
        code=n["code"],
        core=n["core"],
        role=n["role"],
        repo=n.get("repo"),
        paths=None if n.get("paths") is None else tuple(n["paths"]),
        form=n["form"],
        unit=n["unit"],
        versions=tuple(version_obj(v) for v in n["versions"]),
        origins=tuple(n["origins"]),
    )


def seen_edge(
    dependent: str,
    dependency: str,
    relation: str,
    *,
    origin: str = "trace",
    source: str = "trace",
    count: int = 1,
    first: str = "2026-11-12T11:00:00Z",
    last: str = "2026-11-12T11:00:00Z",
    by_caller: bool = False,
    bridged: bool = False,
) -> dict[str, Any]:
    """An edge a reader of traces or a partner states, in the documents' shape."""
    return ref.an_edge(
        dependent,
        dependency,
        relation,
        [
            ref.an_origin(
                origin,
                source,
                count=count,
                first_seen=first,
                last_seen=last,
                named_by_caller=by_caller,
                through_unnamed=bridged,
            )
        ],
    )


def seen_node(kind: str, name: str, *, origin: str = "trace") -> dict[str, Any]:
    return ref.a_node(kind, name, origins=[origin])


def measured(*pairs: tuple[str, str]) -> list[Any]:
    """Change sets' `Measured` records, one per (service, kind)."""
    sets = importlib.import_module("poisson_graph.sets")
    return [sets.Measured(service=service, kind=kind, version="v1") for service, kind in pairs]


# --- laying the module beside the reference -------------------------------------------------------


def masked(document: Mapping[str, Any]) -> dict[str, Any]:
    """A document without its own id (this module's docstring says why)."""
    out = copy.deepcopy(dict(document))
    out.pop("id", None)
    return out


def same(got: Mapping[str, Any], want: Mapping[str, Any]) -> None:
    """Two documents say the same, key for key and in the same order, but for their own ids."""
    a, b = masked(got), masked(want)
    assert json.dumps(a) == json.dumps(b), first_difference(a, b)


def first_difference(a: Any, b: Any, where: str = "") -> str:
    if type(a) is not type(b):
        return f"{where}: {a!r} is not {b!r}"
    if isinstance(a, dict):
        if list(a) != list(b):
            return f"{where}: keys {list(a)} are not {list(b)}"
        for k in a:
            found = first_difference(a[k], b[k], f"{where}/{k}")
            if found:
                return found
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{where}: {len(a)} entries, not {len(b)}: {json.dumps(a)[:300]} against {json.dumps(b)[:300]}"
        for i, (x, y) in enumerate(zip(a, b)):
            found = first_difference(x, y, f"{where}[{i}]")
            if found:
                return found
    elif a != b:
        return f"{where}: {a!r} is not {b!r}"
    return ""


def own_id(text: str) -> str:
    """The id a document's text should carry, by the test's own SHA-256 (GR1.43's oracle)."""
    marker = '"id": "'
    start = text.index(marker) + len(marker)
    return hashlib.sha256((text[:start] + text[start + 16 :]).encode("utf-8")).hexdigest()[:16]


# --- walks from the fixtures' cases ----------------------------------------------------------------


def case_changed_ref(
    m: Mapping[str, Any], case: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    """What a case's front door gives, by the reference: the changed items and the unmatched paths."""
    if case["door"] == "paths":
        return ref.changed_from_paths(m, touches=case["touches"], services=[])
    if case["door"] == "node":
        return ref.changed_from_node(m, name=case["name"], change_kind=case.get("change_kind")), []
    return [
        ref.item(
            i["name"],
            i.get("change_kind"),
            environment=i.get("environment"),
            keys=i.get("keys", ()),
            events=i.get("events", ()),
        )
        for i in case["items"]
    ], []


def case_changed_mod(m: Any, case: Mapping[str, Any]) -> tuple[tuple[Any, ...], tuple[str, ...]]:
    mod = M()
    if case["door"] == "paths":
        return mod.changed_from_paths(
            m, touches=[touch_obj(t) for t in case["touches"]], services=[]
        )
    if case["door"] == "node":
        return mod.changed_from_node(m, name=case["name"], change_kind=case.get("change_kind")), ()
    return tuple(changed_obj(i) for i in case["items"]), ()


def walk_args(case: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "door": case["door"],
        "min_runs": case.get("min_runs", MIN_RUNS),
        "core_changed_at": at(case.get("core_changed_at")),
        "change_set": case.get("change_set"),
        "declaration_changed": case.get("declaration_changed", False),
    }


def ref_walk(m: Mapping[str, Any], case: Mapping[str, Any]) -> dict[str, Any]:
    changed, unmatched = case_changed_ref(m, case)
    return ref.walk(m, changed=changed, unmatched_paths=unmatched, **walk_args(case))


def mod_walk(m: Any, case: Mapping[str, Any]) -> Any:
    changed, unmatched = case_changed_mod(m, case)
    return M().walk(m, changed=changed, unmatched_paths=unmatched, **walk_args(case))


def ref_walk_of(m: Any, w: Any) -> dict[str, Any]:
    """The reference's walk of the module's own map, from the module's own walk's inputs."""
    d = doc(w)
    return ref.walk(
        doc(m),
        door=d["input"]["door"],
        changed=d["input"]["items"],
        min_runs=d["min_runs"],
        core_changed_at=at(d["core_changed_at"]),
        change_set=d["input"]["change_set"],
        unmatched_paths=d["input"]["unmatched_paths"],
        declaration_changed=d["input"]["declaration_changed"],
    )


def expect_walk(w: Mapping[str, Any], expect: Mapping[str, Any]) -> None:
    """A walk document against a case's expectation, written out by hand. Only what the case says is checked."""
    for key, want in expect.items():
        if key == "connected":
            assert w["connected"] is want
        elif key == "items":
            assert [[i["name"], i["change_kind"]] for i in w["input"]["items"]] == want
        elif key == "changed":
            got = [
                [
                    c["node"],
                    c["change_kind"],
                    c["kind_status"],
                    c["status"],
                    c["async_only"],
                    c["folded_into"],
                ]
                for c in w["changed"]
            ]
            assert got == want, got
        elif key == "downstream":
            assert [d["node"] for d in w["downstream"]] == sorted(want)
        elif key == "through_async":
            assert [d["node"] for d in w["downstream"] if d["through_async"]] == sorted(want)
        elif key == "through_stale":
            assert [d["node"] for d in w["downstream"] if d["through_stale"]] == sorted(want)
        elif key == "via":
            assert {d["node"]: d["via"] for d in w["downstream"] if d["via"]} == want
        elif key == "reached_from":
            assert {d["node"]: d["reached_from"] for d in w["downstream"]} == want
        elif key == "path":
            assert [[p["dependent"], p["dependency"], p["relation"]] for p in w["path"]] == sorted(
                want
            )
        elif key == "serves":
            assert {
                f"{p['dependent']} {p['relation']} {p['dependency']}": p["serves"]
                for p in w["path"]
            } == want
        elif key == "core":
            assert [[c["node"], c["harness"], c["how"]] for c in w["core"]] == want
        elif key == "pending":
            assert {p["node"]: p["waits_on"] for p in w["pending"]} == want
        elif key == "dead_ends":
            assert w["dead_ends"] == want
        elif key == "scenarios":
            assert {
                s["scenario"]: [s["outcome"], s["reason"], s["runs"], s["reaching"]]
                for s in w["scenarios"]
            } == want
        elif key == "per_change":
            got_per = {
                s["scenario"]: {
                    p["node"]: [p["outcome"], p["reason"], p["reaching"]] for p in s["per_change"]
                }
                for s in w["scenarios"]
            }
            assert got_per == want, got_per
        elif key == "stale_rows":
            assert sorted(s["scenario"] for s in w["scenarios"] if s["stale"]) == sorted(want)
        elif key == "not_on_map":
            assert [[n["name"], n["reason"], n["nearest"]] for n in w["not_on_map"]] == want
        elif key == "unmatched":
            assert w["input"]["unmatched_paths"] == want and w["input"]["unmatched_count"] == len(
                want
            )
        elif key == "cycles":
            assert w["cycles"] == want
        else:
            raise AssertionError(f"the case expects {key}, which this suite does not know")


def expect_edges(m: Mapping[str, Any], expect: Mapping[str, Any], *, origin: str = "trace") -> None:
    """A map after a batch of spans against a case's expectation, written out by hand."""
    if "edges" in expect:
        got = sorted(
            [
                e["dependent"],
                e["dependency"],
                e["relation"],
                o["named_by_caller"],
                o["through_unnamed"],
            ]
            for e in m["edges"]
            for o in e["origins"]
            if o["origin"] == origin
        )
        assert got == sorted(expect["edges"]), got
    if "new_nodes" in expect:
        assert sorted(n["id"] for n in m["nodes"] if "declared" not in n["origins"]) == sorted(
            expect["new_nodes"]
        )
    for name, value in expect.get("counts", {}).items():
        assert m["counts"][name] == value, (name, m["counts"][name])


# --- oracles written here, independent of the reference --------------------------------------------


def followed(m: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """The edges a walk follows, as (dependent, dependency, relation): every edge but a released `uses`."""
    return [
        (e["dependent"], e["dependency"], e["relation"])
        for e in m["edges"]
        if not (e["relation"] == "uses" and e["released"])
    ]


def closure(m: Mapping[str, Any], starts: Iterable[str]) -> set[str]:
    """The reverse transitive closure by brute force: grow the set until nothing more depends on it."""
    reached = set(starts)
    while True:
        more = {a for a, b, _ in followed(m) if b in reached} - reached
        if not more:
            return reached
        reached |= more


def components(m: Mapping[str, Any], inside: set[str]) -> list[list[str]]:
    """Strongly connected components of more than one node among `inside`: mutual reach, pair by pair."""
    reach = {n: closure(m, [n]) & inside for n in inside}
    found = {tuple(sorted(o for o in inside if o in reach[n] and n in reach[o])) for n in inside}
    return sorted(list(c) for c in found if len(c) > 1)


def levenshtein(a: str, b: str) -> int:
    """By its definition, with no table shared with the reference's."""
    if not a or not b:
        return len(a) + len(b)
    memo: dict[tuple[int, int], int] = {}

    def d(i: int, j: int) -> int:
        if i == 0 or j == 0:
            return i + j
        if (i, j) not in memo:
            memo[(i, j)] = min(
                d(i - 1, j) + 1, d(i, j - 1) + 1, d(i - 1, j - 1) + (a[i - 1] != b[j - 1])
            )
        return memo[(i, j)]

    return d(len(a), len(b))


def without_partner(m: Mapping[str, Any]) -> dict[str, Any]:
    """A map document with every `partner` origin removed, sealed again (GR1.23)."""
    out = copy.deepcopy(dict(m))
    for e in out["edges"]:
        e["origins"] = [o for o in e["origins"] if o["origin"] != "partner"]
    out["edges"] = [e for e in out["edges"] if e["origins"]]
    for n in out["nodes"]:
        n["origins"] = [o for o in n["origins"] if o != "partner"]
    out["nodes"] = [n for n in out["nodes"] if n["origins"]]
    return ref.finish(out)
