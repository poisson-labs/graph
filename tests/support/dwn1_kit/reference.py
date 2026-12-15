"""What an answer must be, worked out a second time from plain values.

The downstream package adds no rule to the walk, so the map and the walk here are the system
map's own, called directly (`from_setup`, `run_reach`, `layer`, `changed_from_node`,
`changed_from_paths`, `walk`, `receipt`): that is what DWN1.1 asks to be compared with.
Everything the package adds is worked out here a second time, from plain values: which repo the
home checkout is, what `granted` is, the run layer's bytes, the time a row is stale against,
`asked`, `layer`, every count (from the walk's and the map's JSON, not from their objects),
`declared`, and the envelope's text and id.

It imports nothing of the package under test. What git would say (the changed paths, the commits)
is not worked out here: a test gives it, from `repos.py`'s oracles.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from .build import AS_OF, ENV, MIN_RUNS, G

DOWNSTREAM = "poisson.downstream/1"
LAYER = "poisson.run_layer/1"
KEYS = ["schema", "id", "asked", "layer", "counts", "declared", "receipt", "walk", "map"]
REPO_KEYS = ["repo", "declared", "known", "holds_node", "looked_at", "reason", "compared_from"]
LAYER_KEYS = ["schema", "id", "system", "environment", "observes", "core_changed_at", "runs"]
RUN_KEYS = ["scenario", "at", "tools", "count"]
KINDS10 = [
    "agent",
    "service",
    "job",
    "channel",
    "shared",
    "memory",
    "index",
    "model",
    "prompt",
    "tool",
]
REASONS8 = [
    "no_runs",
    "too_few_runs",
    "stale",
    "not_observed",
    "undeclared_tool",
    "stale_map",
    "dead_end",
    "unmatched_path",
]
STATUSES4 = ["connected", "dead_end", "pending_only", "no_path"]


# --- text and ids (the system map's byte rules, by this file's own hand) -------------------------


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def own_id(blank: str) -> str:
    """The first 16 hexadecimal characters of the SHA-256 of the text whose id is empty."""
    return hashlib.sha256(blank.encode("utf-8")).hexdigest()[:16]


def seal(blank: str) -> str:
    start = blank.index('"id": "') + len('"id": "')
    return blank[:start] + own_id(blank) + blank[start:]


def id_of(text: str) -> str:
    """The id a sealed text carries, checked to be the text's own."""
    start = text.index('"id": "') + len('"id": "')
    found = text[start : start + 16]
    assert own_id(text[:start] + text[start + 16 :]) == found, "the document's id is not its own"
    return found


def when(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    out = moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    if moment.microsecond:
        out += f".{moment.microsecond:06d}"
    return out + "Z"


def moment(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text.replace("Z", "+00:00"))


# --- the setup file and which repo the home checkout is ------------------------------------------


def setup_parts(text: str) -> tuple[str, dict[str, Any], list[str]]:
    parsed = tomllib.loads(text)
    return (
        parsed["system"]["name"],
        parsed.get("depends", {}),
        [s["id"] for s in parsed.get("scenarios", [])],
    )


def declared_repos(depends: Mapping[str, Any]) -> list[str]:
    return sorted({table["repo"] for table in depends.values() if "repo" in table})


def agent_repo(depends: Mapping[str, Any]) -> str | None:
    """The agent table's repo, when every `repo` in every table is that name."""
    agents = [t["repo"] for t in depends.values() if t.get("kind") == "agent" and "repo" in t]
    if len(agents) != 1:
        return None
    return agents[0] if set(declared_repos(depends)) == {agents[0]} else None


def home_of(
    depends: Mapping[str, Any], *, repos_name: str | None, home: str | None
) -> tuple[str | None, str | None]:
    """The rules for the home checkout's name, in their order: the name, and how it was found."""
    if repos_name is not None:
        return repos_name, "repos"
    if home is not None:
        return home, "home"
    found = agent_repo(depends)
    return (found, "agent_repo") if found is not None else (None, None)


def setup_map(
    text: str, *, home: str | None, environment: str = ENV, as_of: datetime = AS_OF
) -> Any:
    """`from_setup` of the file's three things, `granted` being every repo the declaration
    names and the home checkout's name."""
    system, depends, scenarios = setup_parts(text)
    granted = sorted(set(declared_repos(depends)) | ({home} if home is not None else set()))
    return G().from_setup(
        system=system,
        environment=environment,
        depends=depends,
        scenarios=scenarios,
        granted=granted,
        as_of=as_of,
    )


# --- the run layer -------------------------------------------------------------------------------


def layer_text(
    *,
    system: str,
    environment: str = ENV,
    core_changed_at: datetime | None = None,
    runs: Iterable[Mapping[str, Any]] = (),
    observes: Any = ("tool",),
    raw: bool = False,
) -> str:
    """A run layer's bytes. `runs` are plain `{scenario, at, tools, count}`; equal entries are
    merged and all are sorted, as the writer must. `raw` writes the entries as given, for
    a file the reader must refuse."""
    if raw:
        entries = [dict(r) for r in runs]
    else:
        merged: dict[tuple[str, str, tuple[str, ...]], int] = {}
        for r in runs:
            key = (
                r["scenario"],
                when(moment(r["at"]) if isinstance(r["at"], str) else r["at"]),
                tuple(sorted(set(r["tools"]))),
            )
            merged[key] = merged.get(key, 0) + r.get("count", 1)
        order = sorted(merged, key=lambda k: (k[0], moment(k[1]), k[2]))
        entries = [
            {"scenario": s, "at": a, "tools": list(t), "count": merged[(s, a, t)]}
            for s, a, t in order
        ]
    return seal(
        dumps(
            {
                "schema": LAYER,
                "id": "",
                "system": system,
                "environment": environment,
                "observes": list(observes),
                "core_changed_at": when(core_changed_at),
                "runs": entries,
            }
        )
    )


def with_layer(m: Any, layer: Mapping[str, Any]) -> Any:
    """One `run_reach` per run counted, and `layer` over all of them, observing tools only."""
    reaches = []
    for run in layer["runs"]:
        reach = G().run_reach(m, scenario=run["scenario"], at=moment(run["at"]), tools=run["tools"])
        reaches.extend([reach] * run["count"])
    return G().layer(m, runs=reaches, observes=("tool",))


def stale_time(
    file_time: datetime | None, given: datetime | None
) -> tuple[datetime | None, str | None]:
    """The time the walk uses, and where it came from."""
    if file_time is None and given is None:
        return None, None
    if given is None:
        return file_time, "file"
    if file_time is None or given > file_time:
        return given, "given"
    return file_time, "file"


# --- the counts, from the walk's and the map's own JSON ------------------------------------------


def counts(
    walk: Mapping[str, Any],
    m: Mapping[str, Any],
    *,
    files: Mapping[str, int] | None,
    repo_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    kind = {n["id"]: n["kind"] for n in m["nodes"]}
    holders = {n["repo"] for n in m["nodes"] if n.get("repo") is not None}
    changed = sorted({c["node"] for c in walk["changed"]})
    outcomes = [s["outcome"] for s in walk["scenarios"]]
    return {
        "connected": walk["connected"],
        "core": len(walk["core"]) > 0,
        "changed": len(changed),
        "changed_by_kind": {k: sum(1 for c in changed if kind[c] == k) for k in KINDS10},
        "reaches": {
            k: sum(
                1 for d in walk["downstream"] if kind[d["node"]] == k and d["node"] not in changed
            )
            for k in KINDS10
        },
        "scenarios": {
            "total": sum(
                1 for n in m["nodes"] if n["kind"] == "scenario" and "declared" in n["origins"]
            ),
            "classified": walk["connected"],
            "reached": outcomes.count("reached"),
            "not_seen": outcomes.count("not_seen"),
            "unknown": outcomes.count("unknown"),
            "unknown_by_reason": {
                r: sum(
                    1 for s in walk["scenarios"] if s["outcome"] == "unknown" and s["reason"] == r
                )
                for r in REASONS8
            },
            "with_runs": sum(1 for s in walk["scenarios"] if s["runs"] > 0),
        },
        "statuses": {
            s: len({c["node"] for c in walk["changed"] if c["status"] == s}) for s in STATUSES4
        },
        "not_on_map": len(walk["not_on_map"]),
        "pending": len(walk["pending"]),
        "dead_ends": len(walk["dead_ends"]),
        "cycles": len(walk["cycles"]),
        "unmatched_paths": walk["input"]["unmatched_count"],
        "unmatched_no_node": sum(
            1 for p in walk["input"]["unmatched_paths"] if p.split(":", 1)[0] not in holders
        ),
        "files": {
            "given": files["given"],
            "placed": files["placed"],
            "repo_unknown": files["unplaced"],
        }
        if files is not None
        else {"given": 0, "placed": 0, "repo_unknown": 0},
        "repos": {
            k: sum(1 for e in repo_entries if e[k])
            for k in ("declared", "known", "looked_at", "holds_node")
        },
    }


# --- the envelope --------------------------------------------------------------------------------


def envelope(
    *,
    ask: str,
    setup: str | None = None,
    map_text: str | None = None,
    name: str | None = None,
    change_kind: str | None = None,
    touches: Mapping[str, Iterable[str]] | None = None,
    files: tuple[int, int, list[int]] | None = None,
    known: Iterable[str] = (),
    home: str | None = None,
    home_from: str | None = None,
    pair_repos: Iterable[str] = (),
    looked: Mapping[str, str | None] | None = None,
    not_looked: Mapping[str, str] | None = None,
    since: str | None = None,
    base: str | None = None,
    head: str | None = None,
    merge_bases: Iterable[str] | None = None,
    base_from: str | None = None,
    declaration_from: str | None = None,
    declaration_changed: bool = False,
    layer: str | None = None,
    core_changed_at: datetime | None = None,
    environment: str | None = ENV,
    min_runs: int = MIN_RUNS,
    as_of: datetime | None = AS_OF,
    parts: bool = False,
) -> Any:
    """The envelope's text for one ask, from what the test knows by construction.

    `setup` is the text of the declaration walked on (for a pull request in the home checkout,
    the file at head). `touches` is, per repo, the paths that go to the walk. `files` is a files
    ask's (given, placed, the unplaced positions). `known` is every repo whose root is known,
    the home's name included; `looked` maps each repo read with git to the commit it was compared
    from (or `None`); `not_looked` gives a known repo's reason when it is `not_a_checkout`.
    """
    g = G()
    looked, not_looked, touches = dict(looked or {}), dict(not_looked or {}), dict(touches or {})
    known = set(known) | ({home} if home is not None else set())
    layer_doc = None if layer is None else json.loads(layer)
    if setup is not None:
        _, depends, _ = setup_parts(setup)
        m = setup_map(setup, home=home, environment=environment, as_of=as_of)
        if layer_doc is not None:
            m = with_layer(m, layer_doc)
        named = declared_repos(depends)
    else:
        m = g.from_json(map_text)
        environment, as_of = None, None
        named = sorted({n.repo for n in m.nodes if n.repo is not None})
        depends = None
    file_time = None if layer_doc is None else moment(layer_doc["core_changed_at"])
    used, used_from = stale_time(file_time, core_changed_at)

    if ask == "node":
        door = "node"
        changed, unmatched = g.changed_from_node(m, name=name, change_kind=change_kind), ()
    else:
        door = "paths"
        path_touches = [
            g.PathTouch(repo=repo, paths=tuple(sorted(set(paths))), renamed_from=(), whole=False)
            for repo, paths in sorted(touches.items())
            if list(paths)
        ]
        changed, unmatched = g.changed_from_paths(m, touches=path_touches, services=())
    walk = g.walk(
        m,
        door=door,
        changed=changed,
        min_runs=min_runs,
        core_changed_at=used,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=declaration_changed,
    )
    walk_text, map_text_, receipt = g.to_json(walk), g.to_json(m), g.receipt(walk, m=m)
    walk_doc, map_doc = json.loads(walk_text), json.loads(map_text_)

    holders = {n["repo"] for n in map_doc["nodes"] if n.get("repo") is not None}
    entries = []
    for repo in sorted(set(named) | known | set(pair_repos)):
        seen = repo in looked
        reason = (
            None
            if seen
            else {
                "node": "not_asked",
                "files": "not_asked",
                "pull_request": "other_repo",
                "working_tree": not_looked.get(repo, "not_known"),
            }[ask]
        )
        entries.append(
            {
                "repo": repo,
                "declared": repo in named,
                "known": repo in known,
                "holds_node": repo in holders,
                "looked_at": seen,
                "reason": reason,
                "compared_from": looked.get(repo) if ask == "working_tree" else None,
            }
        )
    files_doc = (
        None
        if files is None
        else {"given": files[0], "placed": files[1], "unplaced": len(files[2])}
    )
    asked = {
        "ask": ask,
        "door": door,
        "name": name if ask == "node" else None,
        "change_kind": change_kind if ask == "node" else None,
        "files": files_doc,
        "unplaced": []
        if files is None
        else [{"position": p, "reason": "repo_unknown"} for p in files[2]],
        "repos": entries,
        "home": home,
        "home_from": home_from,
        "since": since,
        "base": base,
        "head": head,
        "merge_bases": None if merge_bases is None else sorted(merge_bases),
        "base_from": base_from,
        "declaration_from": declaration_from or ("file" if setup is not None else "map_file"),
        "environment": environment,
        "min_runs": min_runs,
        "as_of": when(as_of),
    }
    if layer_doc is not None:
        times = [moment(r["at"]) for r in layer_doc["runs"]]
        use = {
            "state": "read",
            "id": layer_doc["id"],
            "runs": sum(r["count"] for r in layer_doc["runs"]),
            "scenarios": len({r["scenario"] for r in layer_doc["runs"]}),
            "since": when(min(times)) if times else None,
            "last_at": when(max(times)) if times else None,
        }
    elif setup is None:
        rows = map_doc["scenarios"]
        sinces = [moment(r["since"]) for r in rows if r["since"] is not None]
        lasts = [moment(r["last_at"]) for r in rows if r["last_at"] is not None]
        use = {
            "state": "in_map",
            "id": None,
            "runs": sum(r["runs"] for r in rows),
            "scenarios": len(rows),
            "since": when(min(sinces)) if sinces else None,
            "last_at": when(max(lasts)) if lasts else None,
        }
    else:
        use = {
            "state": "none",
            "id": None,
            "runs": 0,
            "scenarios": 0,
            "since": None,
            "last_at": None,
        }
    use.update(
        {
            "core_changed_at": when(used),
            "core_changed_at_known": used is not None,
            "core_changed_at_from": used_from,
        }
    )
    declared = None
    if depends is not None:
        ids = {n["id"] for n in map_doc["nodes"]}
        node = {
            n: f"agent:{map_doc['system']}" if t["kind"] == "agent" else f"{t['kind']}:{n}"
            for n, t in depends.items()
        }
        declared = {
            node[n]: sorted(t.get("cited", [])) for n, t in depends.items() if node[n] in ids
        }
        declared = {k: declared[k] for k in sorted(declared)}
    head_doc = {
        "schema": DOWNSTREAM,
        "id": "",
        "asked": asked,
        "layer": use,
        "counts": counts(walk_doc, map_doc, files=files_doc, repo_entries=entries),
        "declared": declared,
    }
    blank = (
        dumps(head_doc)[:-1]
        + ', "receipt": '
        + receipt
        + ', "walk": '
        + walk_text
        + ', "map": '
        + map_text_
        + "}"
    )
    text = seal(blank)
    if parts:
        return {
            "text": text,
            "walk": walk,
            "map": m,
            "walk_text": walk_text,
            "map_text": map_text_,
            "receipt": receipt,
            "doc": json.loads(text),
        }
    return text


def raw_values(text: str) -> dict[str, str]:
    """Each top-level key of an envelope with the raw text of its value, read without a JSON
    parser's rewriting: how "embedded as its own bytes" is checked."""
    decoder, out, at = json.JSONDecoder(), {}, 1
    while True:
        key, at = decoder.raw_decode(text, at)
        assert text[at : at + 2] == ": ", "a key is not followed by a colon and one space"
        _, end = decoder.raw_decode(text, at + 2)
        out[key] = text[at + 2 : end]
        if text[end : end + 2] == ", ":
            at = end + 2
            continue
        assert text[end:] == "}", "the document does not end where its last value ends"
        return out


def rebuild(text: str, edit: Any = None, **raw: str) -> str:
    """An envelope's text made again with something changed, and its id made its own again.
    `edit` is given the document of every key but the three embedded ones, to change in place;
    `receipt`, `walk` and `map`, when given, replace those texts as they are."""
    values = raw_values(text)
    head = {k: json.loads(v) for k, v in values.items() if k not in ("receipt", "walk", "map")}
    head["id"] = ""
    if edit is not None:
        edit(head)
    tail = "".join(
        f', "{key}": {raw.get(key, values.get(key))}'
        for key in ("receipt", "walk", "map")
        if raw.get(key, values.get(key)) is not None
    )
    return seal(dumps(head)[:-1] + tail + "}")


def resealed(text: str, edit: Any) -> str:
    """One sealed JSON document (a walk, a map, a receipt, a run layer) changed and sealed again."""
    document = json.loads(text)
    edit(document)
    document["id"] = ""
    return seal(dumps(document))
