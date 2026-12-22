"""A slow reference for the system map, written in the test tree.

It is the oracle the generated tests compare `poisson_graph.map` against, and a mechanical
check of the worked examples under `tests/fixtures/map/`. It builds no object of
`poisson_graph.map` and imports nothing of it: a map and a walk are plain dicts in the shape of
the JSON documents (keys in the documents' order), and every other value is a plain dict, list or
tuple, so a test can lay what the module gives beside it.

Clarity over speed: every set is worked out from scratch by its definition, nothing is cached, and
a walk of several changes really does walk each alone.

One rule worth knowing before reading on: a model or a prompt that nothing joins to the agent is
taken as the agent's.
"""

from __future__ import annotations

import copy
import hashlib
import json
import posixpath
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

MAP_FORMAT = "poisson.system_map/1"
WALK_FORMAT = "poisson.walk/1"
RECEIPT_FORMAT = "poisson.walk_receipt/1"
NODE_KINDS = (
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
    "scenario",
)
TABLE_KINDS = NODE_KINDS[:9]
RELATIONS = ("served_by", "calls", "reads", "consumes", "fed_by", "uses")
CLASS_OF = {
    "served_by": "sync",
    "calls": "sync",
    "reads": "sync",
    "consumes": "async",
    "fed_by": "async",
    "uses": "shared_code",
}
HOW = ("container", "recording", "snapshot", "tree", "outside", "overlay")
SHARED_FORMS = ("path", "lockfile", "submodule", "library")
DOORS = ("changes", "paths", "node")
CHANGE_KINDS = (
    "code_deploy",
    "model",
    "prompt",
    "tool_schema",
    "index",
    "memory",
    "flag",
    "config",
)
STATUSES = ("connected", "dead_end", "pending_only", "no_path")
OUTCOMES = ("reached", "not_seen", "unknown")
COUNTS = (
    "other_environment",
    "unnamed",
    "unnamed_remote",
    "no_destination",
    "message_unsided",
    "refused_pairs",
    "release_unpinned",
    "new_nodes",
    "hashed_names",
    "unlisted_rows",
)
SPAN_COUNTS = COUNTS[:6]

#: The change kinds a node kind is expected to carry, and its primary one.
EXPECTED = {
    "agent": ("code_deploy", "prompt", "tool_schema", "config"),
    "service": ("code_deploy", "config", "flag"),
    "job": ("code_deploy", "config"),
    "channel": ("config",),
    "shared": ("code_deploy", "config"),
    "memory": ("memory",),
    "index": ("index",),
    "model": ("model",),
    "prompt": ("prompt",),
    "tool": ("tool_schema",),
    "scenario": (),
}
PRIMARY = {
    "agent": "code_deploy",
    "service": "code_deploy",
    "job": "code_deploy",
    "channel": None,
    "shared": "code_deploy",
    "memory": "memory",
    "index": "index",
    "model": "model",
    "prompt": "prompt",
    "tool": None,
    "scenario": None,
}

#: Relation, the kinds the dependent may be, the kinds the dependency may be.
ALLOWED = (
    ("served_by", ("tool",), ("agent", "service", "memory", "index")),
    ("served_by", ("prompt", "index", "memory", "model"), ("service",)),
    ("calls", ("agent", "service", "job"), ("agent", "service", "model", "memory", "index")),
    ("reads", ("agent", "service", "job"), ("prompt", "index", "memory")),
    ("consumes", ("agent", "service", "job"), ("channel",)),
    ("fed_by", ("channel",), ("agent", "service", "job")),
    ("fed_by", ("agent", "service", "memory", "index"), ("agent", "service", "job")),
    ("uses", ("agent", "service", "job", "shared"), ("shared",)),
)

#: Where each key is required (R), optional (o) or refused (-), by kind in `TABLE_KINDS`' order.
KEYS = {
    "kind": "RRRRRRRRR",
    "cited": "RRRRRRRRR",
    "tools": "oo---oooo",
    "repo": "Roo-Roooo",
    "version_from": "RRR-oRRRR",
    "paths": "ooo-o----",
    "deploys": "ooo------",
    "files": "ooo-ooooo",
    "read": "ooo-ooooo",
    "key": "ooo-ooooo",
    "versions": "ooooo----",
    "names": "ooooooooo",
    "calls": "ooo------",
    "reads": "ooo------",
    "consumes": "ooo------",
    "publishes": "ooo------",
    "writes": "ooo------",
    "serves": "-o-------",
    "uses": "ooo-o----",
    "uses_release": "ooo-o----",
    "cites": "ooo-ooo--",
    "core": "-o---oooo",
    "role": "-o-----o-",
    "form": "----R----",
    "run": "ooooooooo",
    "unit": "ooo--oooo",
}
NEVER = ("version", "commit", "sha", "ref")
#: An edge key: the relation it makes, and whether the declaring table is the dependent.
EDGE_KEYS = {
    "calls": ("calls", True),
    "reads": ("reads", True),
    "consumes": ("consumes", True),
    "uses": ("uses", True),
    "uses_release": ("uses", True),
    "publishes": ("fed_by", False),
    "writes": ("fed_by", False),
    "serves": ("served_by", False),
}

PLAIN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
HASH = re.compile(r"sha256:[0-9a-f]{64}\Z")


class Refused(Exception):
    """What the module refuses with `InvalidMap`. `table` and `key` are what the refusal names."""

    def __init__(self, why: str, *, table: str | None = None, key: str | None = None) -> None:
        super().__init__(why)
        self.table, self.key = table, key


# --- names, times, the bytes ---------------------------------------------------------------------


def is_identifier(value: object) -> bool:
    """The change record's identifier rule: 1 to 200 characters of printable ASCII, no space."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 200
        and all("\x21" <= ch <= "\x7e" for ch in value)
    )


def is_plain(value: object) -> bool:
    """The name rule for a table, a repo and a unit: lowercase letters, digits, `.`, `_`, `-`; at most 64."""
    return isinstance(value, str) and PLAIN.match(value) is not None


def hashed(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def name_of(text: str) -> str:
    """A name that is not an identifier is hashed, never refused."""
    return text if is_identifier(text) else hashed(text)


def is_hash(name: str) -> bool:
    return HASH.match(name) is not None


def time_text(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


def time_of(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text[:-1]).replace(tzinfo=UTC)


def text_of(doc: Mapping[str, Any]) -> str:
    """One line, Python's default separators, ASCII only."""
    return json.dumps(doc, ensure_ascii=True, allow_nan=False)


def seal(doc: dict[str, Any]) -> dict[str, Any]:
    """The document with its id written over its own bytes."""
    doc["id"] = ""
    doc["id"] = hashlib.sha256(text_of(doc).encode("utf-8")).hexdigest()[:16]
    return doc


# --- reading a declaration -----------------------------------------------------------------------


def bad_path(path: object) -> bool:
    return (
        not isinstance(path, str)
        or path == ""
        or path.startswith("/")
        or ".." in path.split("/")
        or "\\" in path
        or posixpath.normpath(path) == "."
    )


def one_form(path: str) -> str:
    """A path as the map keeps it: no `.` part, no doubled slash, no trailing slash."""
    return posixpath.normpath(path)


def cited_at(text: str) -> str:
    """A citation's text with its path in one form."""
    repo, rest = text.split(":", 1)
    path, line = rest.rsplit(":", 1)
    return f"{repo}:{one_form(path)}:{line}"


def citation(text: object, table: str, key: str) -> tuple[str, str, int]:
    """`repo:path:line`: the repo ends at the first colon and the line starts after the last."""
    if not isinstance(text, str) or text.count(":") < 2:
        raise Refused("a citation is not repo:path:line", table=table, key=key)
    repo, rest = text.split(":", 1)
    path, line = rest.rsplit(":", 1)
    if (
        not is_plain(repo)
        or bad_path(path)
        or not line.isascii()
        or not line.isdigit()
        or int(line) < 1
    ):
        raise Refused(
            "a citation is not repo:path:line with a relative path and a line from 1",
            table=table,
            key=key,
        )
    return repo, one_form(path), int(line)


def covers(declared: Sequence[str], path: str) -> bool:
    """A declared path equals it or is a directory above it; no `paths` covers everything."""
    return not declared or any(path == p or path.startswith(p.rstrip("/") + "/") for p in declared)


def _strings(value: object, table: str, key: str, *, empty: bool = True) -> list[str]:
    if (
        not isinstance(value, list)
        or not all(isinstance(item, str) and item for item in value)
        or (not empty and not value)
    ):
        raise Refused("not a list of non-empty strings", table=table, key=key)
    return list(value)


def _setup_read(
    body: Mapping[str, Any], table: str, key: str, *, wanted: bool
) -> tuple[list[str], str | None, str | None]:
    """`files`, `read` and `key`: only beside a version read by `setup`, where the first two are required."""
    if not wanted:
        for k in ("files", "read", "key"):
            if k in body:
                raise Refused(
                    "only where the version is read by setup",
                    table=table,
                    key=k if key == "" else key,
                )
        return [], None, None
    for k in ("files", "read"):
        if k not in body:
            raise Refused("missing", table=table, key=k if key == "" else key)
    files = _strings(body["files"], table, "files" if key == "" else key, empty=False)
    if any(bad_path(p) for p in files):
        raise Refused(
            "a path is absolute, has a .. part or is empty",
            table=table,
            key="files" if key == "" else key,
        )
    if body["read"] not in ("hash", "id"):
        raise Refused("read is not hash or id", table=table, key="read" if key == "" else key)
    dotted = body.get("key")
    if dotted is not None and (not isinstance(dotted, str) or not dotted):
        raise Refused("key is not a dotted key", table=table, key="key" if key == "" else key)
    files = sorted({one_form(p) for p in files})
    if dotted is not None and (
        body["read"] != "id" or len(files) != 1 or not files[0].endswith((".json", ".toml"))
    ):
        raise Refused(
            "a key goes with read = id and one .json or .toml file",
            table=table,
            key="key" if key == "" else key,
        )
    if body["read"] == "id" and len(files) != 1:
        raise Refused("an id is one file's text", table=table, key="files" if key == "" else key)
    return files, body["read"], dotted


def a_node(kind: str, name: str, **fields: Any) -> dict[str, Any]:
    """A node as the map document writes it, in its key order."""
    made = {
        "id": f"{kind}:{name}",
        "kind": kind,
        "name": name,
        "names": [],
        "code": False,
        "core": False,
        "role": None,
        "repo": None,
        "paths": [],
        "form": None,
        "unit": None,
        "versions": [],
        "origins": ["declared"],
    }
    made.update(fields)
    return made


def an_origin(kind: str, source: str, **fields: Any) -> dict[str, Any]:
    made = {
        "origin": kind,
        "source": source,
        "as_of": None,
        "cited": [],
        "cited_count": 0,
        "count": None,
        "first_seen": None,
        "last_seen": None,
        "named_by_caller": False,
        "through_unnamed": False,
    }
    made.update(fields)
    return made


def an_edge(
    dependent: str, dependency: str, relation: str, origins: list[dict[str, Any]], **fields: Any
) -> dict[str, Any]:
    made = {
        "dependent": dependent,
        "dependency": dependency,
        "relation": relation,
        "class": CLASS_OF[relation],
        "released": False,
        "unconfirmed": False,
        "stale": False,
        "origins": origins,
    }
    made.update(fields)
    return made


def allowed(relation: str, dependent_kind: str, dependency_kind: str) -> bool:
    return any(
        r == relation and dependent_kind in a and dependency_kind in b for r, a, b in ALLOWED
    )


def default_how(kind: str, change_kind: str) -> str | None:
    """How a version is run, for the kinds whose `how` does not depend on the edges."""
    if kind == "agent":
        return "tree"
    if kind in ("service", "job"):
        return "outside" if change_kind == "flag" else "container"
    if kind in ("channel", "memory", "index"):
        return "outside"
    if kind == "model":
        return "snapshot"
    return None  # a prompt and a shared node: by who reads or uses it


def from_setup(
    *,
    system: str,
    environment: str,
    depends: Mapping[str, Mapping[str, Any]],
    scenarios: Sequence[str],
    granted: Iterable[str],
    as_of: datetime,
) -> dict[str, Any]:
    granted = set(granted)
    agent_name = name_of(system)
    for table, body in depends.items():
        if not is_plain(table):
            raise Refused("a table's name breaks the name rule")
        if not isinstance(body, Mapping):
            raise Refused("not a table", table=table)
        for key in NEVER:
            if key in body:
                raise Refused("the file never holds a version", table=table, key=key)
        if "kind" not in body:
            raise Refused("missing", table=table, key="kind")
        if body["kind"] not in TABLE_KINDS:
            raise Refused("kind is not one of the nine", table=table, key="kind")
    kinds = {table: body["kind"] for table, body in depends.items()}
    agents = [table for table, kind in kinds.items() if kind == "agent"]
    if len(agents) > 1:
        raise Refused("a second agent table", table=sorted(agents)[1], key="kind")
    if is_plain(system):
        if agents and agents[0] != system:
            raise Refused(
                "the agent's table is not named as the system", table=agents[0], key="kind"
            )
        if system in kinds and kinds[system] != "agent":
            raise Refused(
                "a table has the agent's name and is not the agent's", table=system, key="kind"
            )

    def name_for(table: str) -> str:
        return agent_name if kinds[table] == "agent" else table

    def id_for(table: str) -> str:
        return f"{kinds[table]}:{name_for(table)}"

    # each table's own keys and values
    nodes: dict[str, dict[str, Any]] = {}
    held: dict[
        str, list[str]
    ] = {}  # a name or alias among the table names, and the tables that hold it
    for table, body in depends.items():
        kind = kinds[table]
        column = TABLE_KINDS.index(kind)
        for key in body:
            if key not in KEYS or KEYS[key][column] == "-":
                raise Refused("not a key of a table of this kind", table=table, key=key)
        for key, rule in KEYS.items():
            if rule[column] == "R" and key not in body:
                raise Refused("missing", table=table, key=key)
        if kind == "shared":
            if body["form"] not in SHARED_FORMS:
                raise Refused("form is not one of its words", table=table, key="form")
            if body["form"] == "library" and "version_from" not in body:
                raise Refused("missing", table=table, key="version_from")
        cited = _strings(body["cited"], table, "cited", empty=False)
        for text in cited:
            citation(text, table, "cited")
        tools = _strings(body.get("tools", []), table, "tools")
        if kind in ("model", "prompt") and tools:
            raise Refused("a model or a prompt serves no tool", table=table, key="tools")
        for key in ("repo", "version_from", "unit"):
            if key in body and not is_plain(body[key]):
                raise Refused("not a name", table=table, key=key)
        paths = _strings(body.get("paths", []), table, "paths")
        if any(bad_path(p) for p in paths):
            raise Refused("a path is absolute, has a .. part or is empty", table=table, key="paths")
        if "deploys" in body and body["deploys"] not in ("branch", "recorded"):
            raise Refused("deploys is not branch or recorded", table=table, key="deploys")
        if "run" in body and body["run"] not in HOW:
            raise Refused("run is not one of its words", table=table, key="run")
        if "core" in body and not isinstance(body["core"], bool):
            raise Refused("core is not true or false", table=table, key="core")
        if "role" in body and body["role"] != "harness":
            raise Refused("role is not harness", table=table, key="role")
        aliases = _strings(body.get("names", []), table, "names")
        if not all(is_identifier(alias) for alias in aliases):
            raise Refused("an alias is not an identifier", table=table, key="names")
        if kind == "agent" and table != agent_name:
            aliases.append(table)
        for key in EDGE_KEYS:
            for other in _strings(body.get(key, []), table, key):
                if other == table:
                    raise Refused("a node names itself", table=table, key=key)
                if other not in depends:
                    raise Refused("not another table's name", table=table, key=key)

        source = body.get("version_from", "git" if kind == "shared" else None)
        versions = []
        files, read, dotted = _setup_read(body, table, "", wanted=source == "setup")
        if source is not None:
            carries = kind in ("agent", "service", "job", "shared")
            deploys = (
                body.get("deploys", "branch" if source == "git" else "recorded")
                if carries
                else None
            )
            versions.append(
                {
                    "change_kind": PRIMARY[kind],
                    "source": source,
                    "deploys": deploys,
                    "files": files,
                    "read": read,
                    "key": dotted,
                    "how": body.get("run", default_how(kind, PRIMARY[kind])),
                }
            )
        further = body.get("versions", {})
        if not isinstance(further, Mapping):
            raise Refused("versions is not a table", table=table, key="versions")
        for change_kind, entry in further.items():
            if (
                change_kind not in EXPECTED[kind]
                or change_kind == PRIMARY[kind]
                or not isinstance(entry, Mapping)
            ):
                raise Refused(
                    "a version the node kind does not carry, or its primary one",
                    table=table,
                    key="versions",
                )
            if set(entry) - {"from", "files", "read", "key", "run"} or not is_plain(
                entry.get("from")
            ):
                raise Refused(
                    "a further version names where it is read from", table=table, key="versions"
                )
            if "run" in entry and entry["run"] not in HOW:
                raise Refused("run is not one of its words", table=table, key="versions")
            f, r, k = _setup_read(entry, table, "versions", wanted=entry["from"] == "setup")
            versions.append(
                {
                    "change_kind": change_kind,
                    "source": entry["from"],
                    "deploys": None,
                    "files": f,
                    "read": r,
                    "key": k,
                    "how": entry.get("run", default_how(kind, change_kind)),
                }
            )

        name = name_for(table)
        nodes[table] = a_node(
            kind,
            name,
            names=sorted(set(aliases)),
            code=body.get("repo") in granted if "repo" in body else False,
            core=bool(body.get("core", body.get("role") == "harness")),
            role=body.get("role"),
            repo=body.get("repo"),
            paths=sorted({one_form(p) for p in paths}),
            form=body.get("form"),
            unit=None if kind in ("channel", "shared") else body.get("unit", table),
            versions=sorted(versions, key=lambda v: v["change_kind"]),
        )
        for held_name in {name, *aliases}:
            held.setdefault(held_name, []).append(table)
    for held_name, tables in held.items():
        if len(tables) > 1:
            shared_alias = all(kinds[t] == "model" and held_name != t for t in tables)
            if not shared_alias:
                raise Refused(
                    "a name or an alias is held by two nodes", table=sorted(tables)[1], key="names"
                )
    if not agents:
        if agent_name in held:
            raise Refused(
                "a name or an alias equals the agent's",
                table=sorted(held[agent_name])[0],
                key="names",
            )
        nodes[""] = a_node("agent", agent_name)  # exactly one agent per map, table or no table

    # two tool names that give one node, in one table or across tables
    tool_names = {tool for body in depends.values() for tool in body.get("tools", [])}
    if len({name_of(tool) for tool in tool_names}) != len(tool_names):
        raise Refused("two tool names give one node")

    # the edges
    made: dict[tuple[str, str, str], dict[str, Any]] = {}
    unpinned = 0

    def state(
        table: str,
        target: str,
        dependent: str,
        dependency: str,
        relation: str,
        mine: str,
        released: bool | None = None,
    ) -> None:
        nonlocal unpinned
        body = depends[table]
        cites = body.get("cites", {})
        entry = cites.get(target)
        if entry is None:
            cited = [(mine, cited_at(text)) for text in body["cited"]]
            unconfirmed = False
        else:
            cited = [
                (end, cited_at(text))
                for end in ("dependent", "dependency")
                for text in entry.get(end, [])
            ]
            unconfirmed = bool(entry.get("unconfirmed", False))
        if released is not None:
            user = nodes[table]
            pinned = entry is not None and any(
                end == "dependent"
                and citation(text, table, "cites")[0] == user["repo"]
                and covers(user["paths"], citation(text, table, "cites")[1])
                for end, text in cited
            )
            if released and not pinned:
                unpinned += 1
            released = released and pinned
        identity = (dependent, dependency, relation)
        if identity in made:
            cited = sorted(
                set(cited) | {(c["end"], c["at"]) for c in made[identity]["origins"][0]["cited"]}
            )
            unconfirmed = unconfirmed or made[identity]["unconfirmed"]
            released = bool(released) and made[identity]["released"]
        cited = sorted(set(cited))
        made[identity] = an_edge(
            dependent,
            dependency,
            relation,
            [
                an_origin(
                    "declared",
                    "setup",
                    as_of=time_text(as_of),
                    cited=[{"end": end, "at": at} for end, at in cited],
                    cited_count=len(cited),
                )
            ],
            released=bool(released),
            unconfirmed=unconfirmed,
        )

    tools: dict[str, list[str]] = {}
    for table, body in depends.items():
        kind = kinds[table]
        cites = body.get("cites", {})
        if not isinstance(cites, Mapping):
            raise Refused("cites is not a table", table=table, key="cites")
        targets = set(body.get("tools", [])) | {o for key in EDGE_KEYS for o in body.get(key, [])}
        for target, entry in cites.items():
            if target not in targets:
                raise Refused(
                    "neither one of the table's tools nor a table this table has an edge to",
                    table=table,
                    key="cites",
                )
            if not isinstance(entry, Mapping) or set(entry) - {
                "dependent",
                "dependency",
                "unconfirmed",
            }:
                raise Refused(
                    "a cites entry holds dependent, dependency and unconfirmed",
                    table=table,
                    key="cites",
                )
            texts = [
                t
                for end in ("dependent", "dependency")
                for t in _strings(entry.get(end, []), table, "cites")
            ]
            if not texts:
                raise Refused("both lists are empty", table=table, key="cites")
            for text in texts:
                citation(text, table, "cites")
        for tool in body.get("tools", []):
            tool_name = name_of(tool)
            tools.setdefault(tool_name, []).append(table)
            state(table, tool, f"tool:{tool_name}", id_for(table), "served_by", "dependency")
        for key, (relation, is_dependent) in EDGE_KEYS.items():
            for other in body.get(key, []):
                dependent, dependency = (table, other) if is_dependent else (other, table)
                if (key == "publishes") != (kinds[other] == "channel") and key in (
                    "publishes",
                    "writes",
                ):
                    raise Refused(
                        "publishes names channels only, and writes never names one",
                        table=table,
                        key=key,
                    )
                if not allowed(relation, kinds[dependent], kinds[dependency]):
                    raise Refused(
                        "a pair of kinds the relation does not allow", table=table, key=key
                    )
                state(
                    table,
                    other,
                    id_for(dependent),
                    id_for(dependency),
                    relation,
                    "dependent" if is_dependent else "dependency",
                    released=(key == "uses_release") if relation == "uses" else None,
                )
    ends = {end for identity in made for end in identity[:2]}
    for table, kind in kinds.items():
        if kind in ("service", "job", "memory", "index") and id_for(table) not in ends:
            raise Refused("serves no tool and is an end of no edge", table=table)

    # what depends on the edges: core, and how a prompt and a shared node are run
    agent_table = agents[0] if agents else None
    agent_unit = nodes[agent_table]["unit"] if agent_table else agent_name
    for table, body in depends.items():
        made_node, kind = nodes[table], kinds[table]
        if "core" not in body and agent_table is not None:
            if (kind == "model" and table in depends[agent_table].get("calls", [])) or (
                kind == "prompt" and table in depends[agent_table].get("reads", [])
            ):
                made_node["core"] = True
        if kind in ("prompt", "shared"):
            units = _units(
                {"nodes": list(nodes.values()), "edges": list(made.values())},
                made_node["id"],
                agent_unit,
            )
            if kind == "shared":
                how = "overlay" if units else "outside"
            else:
                how = (
                    "tree"
                    if units == [agent_unit]
                    else "container"
                    if len(units) == 1
                    else "overlay"
                )
            for version in made_node["versions"]:
                if version["how"] is None:
                    version["how"] = how
    # A model or a prompt whose own walk reaches no tool, no agent and no core node is taken
    # as the agent's. It is core whatever its `core` key says, so a change to it reaches every scenario.
    walked = [e for e in made.values() if not (e["relation"] == "uses" and e["released"])]
    joined = {n["id"] for n in nodes.values() if n["kind"] == "agent" or n["core"]}
    alone = [
        n
        for n in nodes.values()
        if n["kind"] in ("model", "prompt")
        and not any(
            other in joined or other.startswith("tool:") for other in _down(walked, [n["id"]])
        )
    ]
    for n in alone:
        n["core"] = True
    all_nodes = list(nodes.values())
    for tool_name, tables in tools.items():
        all_nodes.append(a_node("tool", tool_name, code=any(nodes[t]["code"] for t in tables)))
    seen = set()
    for scenario in scenarios:
        scenario_name = name_of(scenario)
        if scenario_name in seen:
            raise Refused("a scenario is listed twice")
        seen.add(scenario_name)
        all_nodes.append(a_node("scenario", scenario_name))
    doc = {
        "schema": MAP_FORMAT,
        "id": "",
        "form": "full",
        "full_id": None,
        "system": agent_name,
        "environment": environment,
        "observes": [],
        "nodes": all_nodes,
        "edges": list(made.values()),
        "scenarios": [],
        "counts": {**dict.fromkeys(COUNTS, 0), "release_unpinned": unpinned},
    }
    return finish(doc)


def finish(doc: dict[str, Any]) -> dict[str, Any]:
    """Sorted as the map document is, the derived counts worked out, and the id written."""
    doc["nodes"] = sorted(doc["nodes"], key=lambda n: n["id"])
    doc["edges"] = sorted(
        doc["edges"], key=lambda e: (e["dependent"], e["dependency"], e["relation"])
    )
    for e in doc["edges"]:
        e["origins"] = sorted(e["origins"], key=lambda o: (o["origin"], o["source"]))
    doc["scenarios"] = sorted(doc["scenarios"], key=lambda r: r["scenario"])
    declared = {
        n["name"] for n in doc["nodes"] if n["kind"] == "scenario" and "declared" in n["origins"]
    }
    doc["counts"]["new_nodes"] = sum("declared" not in n["origins"] for n in doc["nodes"])
    doc["counts"]["hashed_names"] = sum(is_hash(n["name"]) for n in doc["nodes"])
    doc["counts"]["unlisted_rows"] = sum(r["scenario"] not in declared for r in doc["scenarios"])
    return seal(doc)


def _unit_of(n: Mapping[str, Any]) -> str:
    return n["unit"] if n["unit"] is not None else n["name"]


def _units(m: Mapping[str, Any], node_id: str, agent_unit: str) -> list[str]:
    """The units a prompt or a shared node runs in."""
    by_id = {n["id"]: n for n in m["nodes"]}
    if by_id[node_id]["kind"] == "prompt":
        readers = [
            e["dependent"]
            for e in m["edges"]
            if e["dependency"] == node_id and e["relation"] == "reads"
        ]
        return sorted({_unit_of(by_id[r]) for r in readers}) or [agent_unit]
    users, frontier = set(), [node_id]
    while frontier:
        current = frontier.pop()
        for e in m["edges"]:
            if (
                e["dependency"] == current
                and e["relation"] == "uses"
                and not e["released"]
                and e["dependent"] not in users
            ):
                users.add(e["dependent"])
                frontier.append(e["dependent"])
    return sorted({_unit_of(by_id[u]) for u in users if by_id[u]["kind"] != "shared"})


# --- merging, spans, the layer, staleness --------------------------------------------------------


def _combine(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """The same origin and source stated twice: the earlier, the later, the larger, a mark only if both."""

    def pick(key: str, choose: Any) -> Any:
        both = [v for v in (a[key], b[key]) if v is not None]
        return choose(both) if both else None

    return {
        **a,
        "first_seen": pick("first_seen", min),
        "last_seen": pick("last_seen", max),
        "count": pick("count", max),
        "named_by_caller": a["named_by_caller"] and b["named_by_caller"],
        "through_unnamed": a["through_unnamed"] and b["through_unnamed"],
    }


def merge(
    m: Mapping[str, Any], *, edges: Iterable[Mapping[str, Any]], nodes: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    doc = copy.deepcopy(dict(m))
    by_id = {n["id"]: n for n in doc["nodes"]}
    for given in nodes:
        if "declared" in given["origins"]:
            raise Refused("only from_setup makes a declared node")
        if given["id"] in by_id:
            by_id[given["id"]]["origins"] = sorted(
                set(by_id[given["id"]]["origins"]) | set(given["origins"])
            )
        else:
            by_id[given["id"]] = copy.deepcopy(dict(given))
    by_identity = {(e["dependent"], e["dependency"], e["relation"]): e for e in doc["edges"]}
    for given in edges:
        identity = (given["dependent"], given["dependency"], given["relation"])
        if any(o["origin"] == "declared" for o in given["origins"]):
            raise Refused("only from_setup makes a declared edge")
        if identity[0] not in by_id or identity[1] not in by_id:
            raise Refused("an end is not a node of the map")
        if identity[0] == identity[1] or not allowed(
            identity[2], by_id[identity[0]]["kind"], by_id[identity[1]]["kind"]
        ):
            raise Refused("a pair of kinds the relation does not allow")
        if identity not in by_identity:
            by_identity[identity] = an_edge(
                *identity, [], released=given["released"], unconfirmed=given["unconfirmed"]
            )
        target = by_identity[identity]
        for stated in given["origins"]:
            same = [
                o
                for o in target["origins"]
                if (o["origin"], o["source"]) == (stated["origin"], stated["source"])
            ]
            if same:
                target["origins"][target["origins"].index(same[0])] = _combine(
                    same[0], dict(stated)
                )
            else:
                target["origins"].append(copy.deepcopy(dict(stated)))
    doc["nodes"], doc["edges"] = list(by_id.values()), list(by_identity.values())
    for e in doc["edges"]:
        e["stale"] = False  # new evidence has arrived
    return finish(doc)


def span_name(span: Mapping[str, Any]) -> str | None:
    """A span's service name, or `None` when it has no usable one."""
    service = span.get("service")
    if not service or service.startswith("unknown_service"):
        return None
    return name_of(f"{span['namespace']}/{service}" if span.get("namespace") else service)


def span_side(span: Mapping[str, Any]) -> str | None:
    """Which side of a message a span is on. `None` for a span that is no message span; `""` for a message span with no side."""
    operation, kind = span.get("operation"), span.get("span_kind")
    if (
        operation is None
        and span.get("destination") is None
        and kind not in ("PRODUCER", "CONSUMER")
    ):
        return None
    if operation is not None:
        return {
            "create": "producer",
            "send": "producer",
            "receive": "consumer",
            "process": "consumer",
        }.get(operation, "")
    return {"PRODUCER": "producer", "CONSUMER": "consumer"}.get(kind, "")


_SPAN_FACTS = (
    "parent_id", "service", "namespace", "environment", "span_kind", "remote_service",
    "destination", "operation",
)  # fmt: skip


def _links(s: Mapping[str, Any]) -> list[tuple[str, str]]:
    return sorted({(a, b) for a, b in s.get("links") or []})


def _distinct(spans: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """A span given twice is one span: two with the same facts, links read as a set, are one."""
    seen: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    for s in spans:
        facts = (s["trace_id"], s["span_id"], s["at"], *(s.get(f) for f in _SPAN_FACTS))
        seen.setdefault((*facts, tuple(_links(s))), s)
    return list(seen.values())


def _one_per_id(spans: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """One span per trace id and span id. Of two with one id, the one kept has the earliest
    start, then, fact by fact, a given fact before a missing one and the smaller text first, then
    links given before none and the smaller list of links first."""

    def rank(s: Mapping[str, Any]) -> tuple[Any, ...]:
        links = _links(s)
        facts = [(0, s[f]) if s.get(f) is not None else (1,) for f in _SPAN_FACTS]
        return (s["at"], *facts, (0, links) if links else (1,))

    kept: dict[tuple[str, str], Mapping[str, Any]] = {}
    for s in spans:
        here = kept.get((s["trace_id"], s["span_id"]))
        if here is None or rank(s) < rank(here):
            kept[(s["trace_id"], s["span_id"])] = s
    return list(kept.values())


def edges_from_spans(
    m: Mapping[str, Any], *, spans: Iterable[Mapping[str, Any]], origin: str, source: str
) -> dict[str, Any]:
    if origin not in ("trace", "partner"):
        raise ValueError("origin is trace or partner")
    counts = dict.fromkeys(SPAN_COUNTS, 0)
    read = []
    for span in _distinct(spans):
        if span.get("environment") is not None and span["environment"] != m["environment"]:
            counts["other_environment"] += 1  # rule 1: it takes no part in any rule below
        else:
            read.append(span)
    read = _one_per_id(read)
    by_key = {(s["trace_id"], s["span_id"]): s for s in read}
    children: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for s in read:
        if s.get("parent_id") is not None:
            children.setdefault((s["trace_id"], s["parent_id"]), []).append(s)

    # A name or alias among the table names, and every node that holds it, in node order, each
    # once. Read from the map given only: a node made by this batch is never a holder.
    table_names: dict[str, list[str]] = {}
    by_id = {n["id"]: n for n in m["nodes"]}
    for n in m["nodes"]:
        if n["kind"] in TABLE_KINDS:
            for held in dict.fromkeys((n["name"], *n["names"])):
                table_names.setdefault(held, []).append(n["id"])
    new_nodes: dict[str, dict[str, Any]] = {}

    def holders(name: str, kind: str) -> list[str]:
        """The nodes a name is placed on. Where a channel and a node that is not a channel hold one
        name, a destination goes to the channels alone and a service name to the others alone;
        otherwise every holder. Empty when no node holds the name: the caller makes one."""
        held = table_names.get(name, [])
        mine = [i for i in held if (by_id[i]["kind"] == "channel") == (kind == "channel")]
        return mine or held

    def kind_of(node_id: str) -> str:
        # a node made by this batch has the kind of the end it was made for, its id's prefix
        return by_id[node_id]["kind"] if node_id in by_id else node_id.split(":", 1)[0]

    sightings: dict[tuple[str, str, str], list[tuple[datetime, bool, bool]]] = {}

    def give(
        dependent: tuple[str, str],
        dependency: tuple[str, str],
        relation: str,
        at: datetime,
        *,
        by_caller: bool = False,
        bridged: bool = False,
    ) -> bool:
        """One sighting of a pair of names. False when the pair is two service names inside one
        node (equal, or placed on a node they share): traffic within that node, so no edge, no
        node and no count. Otherwise every pair of their holders is judged: one that is a single
        node, of kinds the relation does not allow, or that puts a destination on a node that is
        not a channel is refused; every other gives the sighting to its edge. A sighting with any
        pair refused is counted once in `refused_pairs`. True: the pair took part."""
        two_services = dependent[1] == "service" and dependency[1] == "service"
        # rule 7: a name no node holds lands on a node of its own, of kind service for a service
        # name and channel for a destination (two nodes when the two share a name), made only
        # when an allowed pair names it
        on_a = holders(*dependent) or [f"{dependent[1]}:{dependent[0]}"]
        on_b = holders(*dependency) or [f"{dependency[1]}:{dependency[0]}"]
        if two_services and (dependent[0] == dependency[0] or set(on_a) & set(on_b)):
            return False
        refused = False
        for a in on_a:
            for b in on_b:
                if (
                    a == b
                    or not allowed(relation, kind_of(a), kind_of(b))
                    or (dependent[1] == "channel" and kind_of(a) != "channel")
                    or (dependency[1] == "channel" and kind_of(b) != "channel")
                ):
                    refused = True  # a refused pair makes no node
                    continue
                for node_id, end in ((a, dependent), (b, dependency)):
                    if node_id not in by_id:
                        new_nodes.setdefault(node_id, a_node(end[1], end[0], origins=[origin]))
                sightings.setdefault((a, b, relation), []).append((at, by_caller, bridged))
        if refused:
            counts["refused_pairs"] += 1
        return True

    paired: set[tuple[str, str]] = (
        set()
    )  # message spans with no destination that took part in an edge
    for s in read:
        name, side = span_name(s), span_side(s)
        if name is None or side is None or s.get("destination") is not None or side != "consumer":
            continue
        partners = (
            [by_key.get((s["trace_id"], s["parent_id"]))] if s.get("parent_id") is not None else []
        )
        partners += [by_key.get(tuple(link)) for link in s.get("links", ())]
        for p in partners:
            if p is None or span_side(p) != "producer" or p.get("destination") is not None:
                continue
            other = span_name(p)
            if other is None:
                continue
            if give((name, "service"), (other, "service"), "fed_by", s["at"]):  # rule 6
                paired.update({(s["trace_id"], s["span_id"]), (p["trace_id"], p["span_id"])})
    for s in read:
        name, side = span_name(s), span_side(s)
        if name is None:
            counts["unnamed"] += 1  # rule 2: counted once, given to no node
            continue
        if side is not None:
            destination = s.get("destination")
            if destination is not None and side == "producer":
                give(
                    (name_of(destination), "channel"), (name, "service"), "fed_by", s["at"]
                )  # rule 5
            elif destination is not None and side == "consumer":
                give((name, "service"), (name_of(destination), "channel"), "consumes", s["at"])
            elif destination is None and (s["trace_id"], s["span_id"]) not in paired:
                counts["no_destination"] += 1
            elif destination is not None:
                counts["message_unsided"] += 1
            continue
        # rule 3: the nearest named ancestor, in the same trace
        bridged, up = (
            False,
            by_key.get((s["trace_id"], s["parent_id"])) if s.get("parent_id") is not None else None,
        )
        hops = 0
        while up is not None and span_name(up) is None and hops <= len(read):
            bridged, hops = True, hops + 1
            up = (
                by_key.get((up["trace_id"], up["parent_id"]))
                if up.get("parent_id") is not None
                else None
            )
        if up is not None and span_name(up) is not None and span_side(up) is None:
            give((span_name(up), "service"), (name, "service"), "calls", s["at"], bridged=bridged)
        # rule 4: a client span to a callee that is not instrumented
        if s.get("span_kind") == "CLIENT":
            named_child = any(
                span_name(c) is not None for c in children.get((s["trace_id"], s["span_id"]), ())
            )
            if not named_child:
                if s.get("remote_service"):
                    give(
                        (name, "service"),
                        (name_of(s["remote_service"]), "service"),
                        "calls",
                        s["at"],
                        by_caller=True,
                    )
                else:
                    counts["unnamed_remote"] += 1

    stated = []
    for (a, b, relation), seen in sightings.items():
        times = [at for at, _, _ in seen]
        stated.append(
            an_edge(
                a,
                b,
                relation,
                [
                    an_origin(
                        origin,
                        source,
                        count=len(seen),
                        first_seen=time_text(min(times)),
                        last_seen=time_text(max(times)),
                        named_by_caller=all(c for _, c, _ in seen),
                        through_unnamed=all(u for _, _, u in seen),
                    )
                ],
            )
        )
    used = {end for e in stated for end in (e["dependent"], e["dependency"])}
    named = [
        new_nodes[i] if i in new_nodes else {**by_id[i], "origins": [origin]} for i in sorted(used)
    ]
    doc = merge(
        m, edges=stated, nodes=named
    )  # a node an edge of this batch names gains the batch's origin
    doc["counts"].update(counts)  # this call's, not running totals
    return seal(doc)


def run_reach(
    m: Mapping[str, Any], *, scenario: str, at: datetime, tools: Iterable[str]
) -> dict[str, Any]:
    held = {
        name: n["id"]
        for n in m["nodes"]
        if n["kind"] == "tool"
        for name in (n["name"], *n["names"])
    }
    return {
        "scenario": name_of(scenario),
        "at": at,
        "nodes": sorted({held.get(t, f"tool:{name_of(t)}") for t in tools}),
    }


def layer(
    m: Mapping[str, Any], *, runs: Iterable[Mapping[str, Any]], observes: Sequence[str]
) -> dict[str, Any]:
    if any(word not in NODE_KINDS for word in observes):
        raise ValueError("observes holds a word that is no node kind")
    doc = copy.deepcopy(dict(m))
    have = {n["id"] for n in doc["nodes"]}
    rows: dict[str, dict[str, Any]] = {}
    for run in runs:
        row = rows.setdefault(run["scenario"], {"times": [], "reaches": {}})
        row["times"].append(run["at"])
        signature = tuple(sorted(run["nodes"]))
        row["reaches"][signature] = (
            row["reaches"].get(signature, 0) + 1
        )  # each run once, in exactly its own set
        for node_id in signature:
            if node_id not in have and node_id.startswith("tool:"):
                have.add(node_id)
                doc["nodes"].append(a_node("tool", node_id[len("tool:") :], origins=["trace"]))
    doc["scenarios"] = [
        {
            "scenario": scenario,
            "runs": len(row["times"]),
            "since": time_text(min(row["times"])),
            "last_at": time_text(max(row["times"])),
            "reaches": [
                {"nodes": list(signature), "runs": count}
                for signature, count in sorted(row["reaches"].items())
            ],
        }
        for scenario, row in rows.items()
    ]
    doc["observes"] = [kind for kind in NODE_KINDS if kind in observes]
    for e in doc["edges"]:
        e["stale"] = False
    return finish(doc)


def mark_stale(
    m: Mapping[str, Any],
    *,
    touched: Mapping[str, Iterable[tuple[str, datetime]]],
    changed_at: Mapping[str, datetime],
) -> dict[str, Any]:
    doc = copy.deepcopy(dict(m))
    touches = {repo: list(pairs) for repo, pairs in touched.items()}

    def stale(e: Mapping[str, Any], o: Mapping[str, Any]) -> bool:
        if o["origin"] == "declared":
            as_of = time_of(o["as_of"])
            for cited in o["cited"]:
                repo, rest = cited["at"].split(":", 1)
                path = rest.rsplit(":", 1)[0]
                if any(p == path and when > as_of for p, when in touches.get(repo, ())):
                    return True
            return False
        last = time_of(o["last_seen"])
        return last is not None and any(
            end in changed_at and last < changed_at[end]
            for end in (e["dependent"], e["dependency"])
        )

    for e in doc["edges"]:
        e["stale"] = all(stale(e, o) for o in e["origins"])
    return finish(doc)


# --- the front doors -----------------------------------------------------------------------------


def item(
    name: str,
    change_kind: str | None = None,
    *,
    environment: str | None = None,
    keys: Iterable[str] = (),
    events: Iterable[str] = (),
) -> dict[str, Any]:
    return {
        "name": name,
        "change_kind": change_kind,
        "environment": environment,
        "keys": sorted(set(keys)),
        "events": sorted(set(events)),
    }


def changed_from_changes(changes: Iterable[Any]) -> list[dict[str, Any]]:
    """One item per change or change-set candidate (the package's own objects)."""
    out = []
    for c in changes:
        if hasattr(c, "steps"):
            last = c.steps[-1].change
            out.append(
                item(
                    c.service,
                    c.kind,
                    environment=last.environment,
                    keys=[c.key],
                    events=[s.id for step in c.steps for s in step.change.sightings],
                )
            )
        else:
            out.append(
                item(
                    c.service,
                    c.kind,
                    environment=c.environment,
                    keys=[c.key],
                    events=[s.id for s in c.sightings],
                )
            )
    return out


def changed_from_paths(
    m: Mapping[str, Any], *, touches: Iterable[Mapping[str, Any]], services: Iterable[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    found: set[tuple[str, str | None]] = set()
    unmatched: set[str] = set()
    for touch in touches:
        here = [n for n in m["nodes"] if n["repo"] == touch["repo"]]
        if touch[
            "whole"
        ]:  # the node's code, and a version read by git or by setup; none read elsewhere
            found.update(
                (n["name"], v["change_kind"])
                for n in here
                for v in n["versions"]
                if v["source"] in ("git", "setup")
                or (
                    v["change_kind"] == PRIMARY[n["kind"]]
                    and n["kind"] in ("agent", "service", "job", "shared")
                )
            )
            continue
        for path in (*touch["paths"], *touch["renamed_from"]):
            gave = False
            for n in here:
                for v in n["versions"]:
                    primary = v["change_kind"] == PRIMARY[n["kind"]]
                    by_paths = (
                        primary
                        and n["kind"] in ("agent", "service", "job", "shared")
                        and covers(n["paths"], path)
                    )
                    if by_paths or path in v["files"]:
                        found.add((n["name"], v["change_kind"]))
                        gave = True
            if not gave:
                unmatched.add(f"{touch['repo']}:{path}")
    for stated in services:
        kinds = {
            PRIMARY[n["kind"]]
            for n in m["nodes"]
            if n["kind"] != "scenario" and stated in (n["name"], *n["names"])
        }
        found.update((stated, kind) for kind in (kinds or {None}))
    return sort_items([item(name, kind) for name, kind in found]), sorted(unmatched)


def changed_from_node(
    m: Mapping[str, Any], *, name: str, change_kind: str | None
) -> list[dict[str, Any]]:
    if change_kind is not None:
        return [item(name, change_kind)]
    kinds = {
        v["change_kind"]
        for n in m["nodes"]
        if n["kind"] != "scenario" and name in (n["name"], *n["names"])
        for v in n["versions"]
    }
    return sort_items([item(name, kind) for kind in (kinds or {None})])


def sort_items(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    def order(i: Mapping[str, Any]) -> tuple[Any, ...]:
        return (
            i["name"],
            i["change_kind"] is not None,
            i["change_kind"] or "",
            i["environment"] is not None,
            i["environment"] or "",
            i["keys"],
            i["events"],
        )

    return [dict(i) for i in sorted(items, key=order)]


# --- the walk ------------------------------------------------------------------------------------


def nearest(m: Mapping[str, Any], *, name: str) -> list[str]:
    def norm(text: str) -> str:
        return text.lower().replace("-", "").replace("_", "").replace(".", "")

    def distance(a: str, b: str) -> int:
        row = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            new = [i]
            for j, y in enumerate(b, 1):
                new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y)))
            row = new
        return row[-1]

    asked, kept = norm(name), {}
    for n in m["nodes"]:
        if n["kind"] == "scenario":
            continue
        for written in (n["name"], *n["names"]):
            other = norm(written)
            d = distance(asked, other)
            if d <= 2 or (asked and other and (asked in other or other in asked)):
                kept[written] = d
    return [written for written, _ in sorted(kept.items(), key=lambda pair: (pair[1], pair[0]))][:3]


def _down(edges: Iterable[Mapping[str, Any]], starts: Iterable[str]) -> set[str]:
    """Every node that depends, by any chain of the edges given, on one of `starts`, those included."""
    reached, frontier = set(starts), list(starts)
    while frontier:
        current = frontier.pop()
        for e in edges:
            if e["dependency"] == current and e["dependent"] not in reached:
                reached.add(e["dependent"])
                frontier.append(e["dependent"])
    return reached


def _components(nodes: set[str], edges: Iterable[Mapping[str, Any]]) -> list[list[str]]:
    """The strongly connected components of more than one node, each sorted."""
    inside = [e for e in edges if e["dependency"] in nodes and e["dependent"] in nodes]
    reach = {n: _down(inside, [n]) for n in nodes}
    found = {tuple(sorted(o for o in nodes if o in reach[n] and n in reach[o])) for n in nodes}
    return sorted(list(c) for c in found if len(c) > 1)


class _Walked:
    """What the walk from one set of changed nodes is, by the definitions of the walk."""

    def __init__(self, m: Mapping[str, Any], starts: Iterable[str]) -> None:
        self.m = m
        self.by_id = {n["id"]: n for n in m["nodes"]}
        self.starts = set(starts)
        self.followed = [e for e in m["edges"] if not (e["relation"] == "uses" and e["released"])]
        self.down = _down(self.followed, self.starts)
        self.path = [e for e in self.followed if e["dependency"] in self.down]
        self.not_async = _down([e for e in self.followed if e["class"] != "async"], self.starts)
        self.fresh = _down([e for e in self.followed if not e["stale"]], self.starts)
        depended_on = {e["dependency"] for e in m["edges"]}
        self.dead_ends = sorted(
            {e["dependent"] for e in self.path if e["class"] == "async"} - depended_on
        )
        waits: dict[str, set[str]] = {}
        for e in m["edges"]:
            if (
                e["relation"] == "uses"
                and e["released"]
                and e["dependency"] in self.down
                and e["dependent"] not in self.down
            ):
                waits.setdefault(e["dependent"], set()).add(e["dependency"])
        self.pending = {n: sorted(on) for n, on in sorted(waits.items())}
        self.agent = next(n["id"] for n in m["nodes"] if n["kind"] == "agent")

    def special(self, node_id: str) -> bool:
        n = self.by_id[node_id]
        return n["kind"] in ("tool", "agent") or n["core"]

    def core(self) -> list[dict[str, Any]]:
        """The core rows: a changed agent or core node, a core node downstream, and the agent by `uses`."""
        rows = set()
        for c in self.starts:
            if self.by_id[c]["kind"] == "agent" or self.by_id[c]["core"]:
                rows.add((c, "changed"))
        for n in self.down - self.starts:
            if self.by_id[n]["core"]:
                rows.add((n, "downstream"))
        if self.agent in self.down and any(
            e["dependent"] == self.agent and e["relation"] == "uses" for e in self.path
        ):
            rows.add((self.agent, "uses"))
        return [
            {"node": n, "harness": self.by_id[n]["role"] == "harness", "how": how}
            for n, how in sorted(rows)
        ]

    def status(self) -> str:
        """The status of the walk from one node alone."""
        if any(self.special(n) for n in self.down):
            return "connected"
        if self.dead_ends:
            return "dead_end"
        if all(self.by_id[n]["kind"] == "shared" for n in self.down) and self.pending:
            return "pending_only"
        return "no_path"

    def async_only(self) -> bool:
        (start,) = self.starts
        return (
            self.status() == "connected"
            and not self.special(start)
            and all(n not in self.not_async for n in self.down if self.special(n))
        )

    def entry_nodes(self) -> set[str]:
        tools = {n for n in self.down if self.by_id[n]["kind"] == "tool"}
        return tools | {
            e["dependency"]
            for e in self.path
            if e["dependent"] == self.agent and e["relation"] != "uses"
        }

    def judge(
        self,
        row: Mapping[str, Any] | None,
        *,
        min_runs: int,
        core_changed_at: datetime | None,
        unmatched_in_a_mapped_repo: bool,
    ) -> tuple[str, str | None, int]:
        """The outcome rules, in their order: the outcome, the reason, and how many runs reached the set."""
        runs = row["runs"] if row else 0
        if self.core():
            return "reached", "core", runs
        reaching = (
            sum(r["runs"] for r in row["reaches"] if set(r["nodes"]) & self.down) if row else 0
        )
        if reaching:
            return "reached", None, reaching
        if runs == 0:
            return "unknown", "no_runs", 0
        if runs < min_runs:
            return "unknown", "too_few_runs", 0
        if row_stale(row, core_changed_at):
            return "unknown", "stale", 0
        if any(self.by_id[n]["kind"] not in self.m["observes"] for n in self.entry_nodes()):
            return "unknown", "not_observed", 0
        served = {e["dependent"] for e in self.m["edges"] if e["relation"] == "served_by"}
        called = {n for r in row["reaches"] for n in r["nodes"] if n.startswith("tool:")}
        if called - served:
            return "unknown", "undeclared_tool", 0
        if any(e["stale"] for e in self.path):
            return "unknown", "stale_map", 0
        if self.dead_ends:
            return "unknown", "dead_end", 0
        if unmatched_in_a_mapped_repo:
            return "unknown", "unmatched_path", 0
        return "not_seen", None, 0


def row_stale(row: Mapping[str, Any] | None, core_changed_at: datetime | None) -> bool:
    """A stale row: its first run is from before the last change to the agent or a core node."""
    return (
        bool(row)
        and core_changed_at is not None
        and row["since"] is not None
        and time_of(row["since"]) < core_changed_at
    )


def walk(
    m: Mapping[str, Any],
    *,
    door: str,
    changed: Iterable[Mapping[str, Any]],
    min_runs: int,
    core_changed_at: datetime | None,
    change_set: str | None,
    unmatched_paths: Iterable[str],
    declaration_changed: bool,
) -> dict[str, Any]:
    if door not in DOORS:
        raise ValueError("door is not one of the doors")
    if isinstance(min_runs, bool) or not isinstance(min_runs, int):
        raise TypeError("min_runs is not a whole number")
    if min_runs < 1:
        raise ValueError("min_runs is below 1")
    items = sort_items(changed)
    unmatched = sorted(set(unmatched_paths))
    by_id = {n["id"]: n for n in m["nodes"]}
    holders: dict[str, list[str]] = {}
    for n in m["nodes"]:
        if n["kind"] != "scenario":
            for held in {n["name"], *n["names"]}:
                holders.setdefault(held, []).append(n["id"])

    placed: dict[tuple[str, str | None], dict[str, set[str]]] = {}
    lost: dict[tuple[str, str | None, str], set[str]] = {}
    for i in items:
        if i["environment"] is not None and i["environment"] != m["environment"]:
            lost.setdefault((i["name"], i["change_kind"], "other_environment"), set()).update(
                i["keys"]
            )
        elif i["name"] not in holders:
            lost.setdefault((i["name"], i["change_kind"], "no_match"), set()).update(i["keys"])
        else:
            for node_id in holders[i["name"]]:
                entry = placed.setdefault(
                    (node_id, i["change_kind"]), {"keys": set(), "events": set()}
                )
                entry["keys"].update(i["keys"])
                entry["events"].update(i["events"])
    starts = sorted({node_id for node_id, _ in placed})
    whole = _Walked(m, starts)
    alone = {c: _Walked(m, [c]) for c in starts}
    events = {
        c: set().union(*(entry["events"] for (node_id, _), entry in placed.items() if node_id == c))
        for c in starts
    }

    def kind_status(node_id: str, change_kind: str | None) -> str:
        n = by_id[node_id]
        if change_kind is None:
            return "none"
        if any(v["change_kind"] == change_kind for v in n["versions"]):
            return "declared"
        return "undeclared" if change_kind in EXPECTED[n["kind"]] else "unexpected"

    def folded(node_id: str, change_kind: str | None) -> list[str]:
        """Per entry: the changed shared nodes it uses, where an item on each shares an event."""
        uses = [e for e in whole.followed if e["relation"] == "uses"]
        shared, frontier = set(), [node_id]
        while frontier:
            current = frontier.pop()
            for e in uses:
                if e["dependent"] == current and e["dependency"] not in shared:
                    shared.add(e["dependency"])
                    frontier.append(e["dependency"])
        mine = placed[(node_id, change_kind)]["events"]
        return sorted(s for s in shared if s in events and s != node_id and mine & events[s])

    def none_first(value: str | None) -> tuple[bool, str]:
        return (value is not None, value or "")

    mapped_repos = {n["repo"] for n in m["nodes"] if n["repo"] is not None}
    unmatched_mapped = any(path.split(":", 1)[0] in mapped_repos for path in unmatched)
    judged = [c for c in starts if alone[c].status() in ("connected", "dead_end")]
    connected = bool(judged) or unmatched_mapped
    rows = {r["scenario"]: r for r in m["scenarios"]}
    outcomes = []
    if connected:
        for n in m["nodes"]:
            if n["kind"] != "scenario":
                continue
            row = rows.get(n["name"])
            outcome, reason, reaching = whole.judge(
                row,
                min_runs=min_runs,
                core_changed_at=core_changed_at,
                unmatched_in_a_mapped_repo=unmatched_mapped,
            )
            per_change = []
            for c in judged:
                o, r, k = alone[c].judge(
                    row,
                    min_runs=min_runs,
                    core_changed_at=core_changed_at,
                    unmatched_in_a_mapped_repo=False,
                )
                per_change.append({"node": c, "outcome": o, "reason": r, "reaching": k})
            outcomes.append(
                {
                    "scenario": n["name"],
                    "outcome": outcome,
                    "reason": reason,
                    "runs": row["runs"] if row else 0,
                    "reaching": reaching,
                    "last_at": row["last_at"] if row else None,
                    "stale": row_stale(row, core_changed_at),
                    "per_change": per_change,
                }
            )

    doc = {
        "schema": WALK_FORMAT,
        "id": "",
        "form": "full",
        "full_id": None,
        "map": m["id"],
        "environment": m["environment"],
        "input": {
            "door": door,
            "change_set": change_set,
            "declaration_changed": declaration_changed,
            "items": items,
            "unmatched_paths": unmatched,
            "unmatched_count": len(unmatched),
        },
        "min_runs": min_runs,
        "core_changed_at": time_text(core_changed_at),
        "connected": connected,
        "changed": [
            {
                "node": node_id,
                "change_kind": change_kind,
                "keys": sorted(entry["keys"]),
                "kind_status": kind_status(node_id, change_kind),
                "status": alone[node_id].status(),
                "async_only": alone[node_id].async_only(),
                "folded_into": folded(node_id, change_kind),
            }
            for (node_id, change_kind), entry in sorted(
                placed.items(), key=lambda p: (p[0][0], none_first(p[0][1]))
            )
        ],
        "downstream": [
            {
                "node": n,
                "reached_from": [c for c in starts if n in alone[c].down],
                "through_async": n not in whole.starts and n not in whole.not_async,
                "via": sorted(
                    e["dependency"]
                    for e in whole.followed
                    if e["relation"] == "uses"
                    and e["dependent"] == n
                    and e["dependency"] in whole.down
                ),
                "through_stale": n not in whole.starts and n not in whole.fresh,
            }
            for n in sorted(whole.down)
        ],
        "path": [
            {
                "dependent": e["dependent"],
                "dependency": e["dependency"],
                "relation": e["relation"],
                "serves": [c for c in starts if e["dependency"] in alone[c].down],
            }
            for e in sorted(
                whole.path, key=lambda e: (e["dependent"], e["dependency"], e["relation"])
            )
        ],
        "core": whole.core(),
        "pending": [{"node": n, "waits_on": on} for n, on in whole.pending.items()],
        "dead_ends": whole.dead_ends,
        "scenarios": sorted(outcomes, key=lambda o: o["scenario"]),
        "not_on_map": [
            {
                "name": name,
                "change_kind": change_kind,
                "keys": sorted(keys),
                "reason": reason,
                "nearest": nearest(m, name=name) if reason == "no_match" else [],
            }
            for (name, change_kind, reason), keys in sorted(
                lost.items(), key=lambda p: (p[0][0], none_first(p[0][1]), p[0][2])
            )
        ],
        "cycles": _components(whole.down, whole.followed),
        "counts": dict(m["counts"]),
    }
    return seal(doc)


# --- the lists other parts of the product read ---------------------------------------------------


def versioned(m: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "node": n["id"],
            "change_kind": v["change_kind"],
            "source": v["source"],
            "names": sorted({n["name"], *n["names"]}),
        }
        for n in sorted(m["nodes"], key=lambda n: n["id"])
        for v in sorted(n["versions"], key=lambda v: v["change_kind"])
    ]


def missing(m: Mapping[str, Any], *, measured: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """`measured` is (service, kind) pairs. The versioned pairs none of them covers."""
    measured = set(measured)
    return [
        (p["node"], p["change_kind"])
        for p in versioned(m)
        if not any((name, p["change_kind"]) in measured for name in p["names"])
    ]


def pin_nodes(m: Mapping[str, Any], *, measured: Iterable[tuple[str, str]]) -> list[dict[str, Any]]:
    measured = set(measured)
    agent = next(n for n in m["nodes"] if n["kind"] == "agent")
    out = set()
    for n in m["nodes"]:
        if n["kind"] in ("tool", "scenario") or n["role"] == "harness":
            continue
        if not n["versions"]:
            out.add((n["name"], PRIMARY[n["kind"]] or "config", "outside", ()))
        for v in n["versions"]:
            if v["how"] == "outside":
                units: tuple[str, ...] = ()
            elif n["kind"] in ("prompt", "shared"):
                units = tuple(_units(m, n["id"], _unit_of(agent)))
            else:
                units = (_unit_of(n),)
            covering = sorted(
                name for name in {n["name"], *n["names"]} if (name, v["change_kind"]) in measured
            )
            for service in covering or [n["name"]]:
                out.add((service, v["change_kind"], v["how"], units))
    return [{"service": s, "kind": k, "how": h, "units": list(u)} for s, k, h, u in sorted(out)]


def watched_paths(m: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_id = {n["id"]: n for n in m["nodes"]}
    out = []
    for n in m["nodes"]:
        if n["kind"] not in ("agent", "service", "job", "shared") or n["repo"] is None:
            continue
        paths, whole = set(n["paths"]), not n["paths"]
        used, frontier = set(), [n["id"]]
        while frontier:
            current = frontier.pop()
            for e in m["edges"]:
                if (
                    e["dependent"] == current
                    and e["relation"] == "uses"
                    and not e["released"]
                    and e["dependency"] not in used
                ):
                    used.add(e["dependency"])
                    frontier.append(e["dependency"])
        for shared in used:
            if by_id[shared]["repo"] == n["repo"]:
                paths.update(by_id[shared]["paths"])
                whole = whole or not by_id[shared]["paths"]
        primary = [v for v in n["versions"] if v["change_kind"] == PRIMARY[n["kind"]]]
        out.append(
            {
                "name": n["name"],
                "repo": n["repo"],
                "paths": [] if whole else sorted(paths),
                "whole": whole,
                "deploys": primary[0]["deploys"] if primary else None,
            }
        )
    return sorted(out, key=lambda w: w["name"])


# --- what may leave the customer's side ----------------------------------------------------------


def check_pair(m: Mapping[str, Any], w: Mapping[str, Any]) -> None:
    if w["map"] != m["id"] or w["form"] != m["form"] or w["environment"] != m["environment"]:
        raise Refused("the walk is not this map's")


def _keeper(m: Mapping[str, Any]) -> Any:
    """The public form's rule for a name: kept only if it is declared and plain, or already a hash."""
    declared = {m["system"], m["environment"]}
    declared |= {
        name for n in m["nodes"] if "declared" in n["origins"] for name in (n["name"], *n["names"])
    }

    def keep(name: str) -> str:
        return name if is_hash(name) or (name in declared and is_plain(name)) else hashed(name)

    return keep


def _keep_id(keep: Any, node_id: str) -> str:
    kind, name = node_id.split(":", 1)
    return f"{kind}:{keep(name)}"


def public_map(m: Mapping[str, Any]) -> dict[str, Any]:
    if m["form"] == "public":
        return copy.deepcopy(dict(m))
    keep = _keeper(m)
    held = {name for n in m["nodes"] for name in (n["name"], *n["names"])}
    doc = copy.deepcopy(dict(m))
    doc["form"], doc["full_id"] = "public", m["id"]
    doc["system"], doc["environment"] = keep(m["system"]), keep(m["environment"])
    for n in doc["nodes"]:
        n["name"], n["names"] = keep(n["name"]), sorted({keep(name) for name in n["names"]})
        n["id"] = f"{n['kind']}:{n['name']}"
        if n["unit"] is not None and (n["unit"] in held or not is_plain(n["unit"])):
            n["unit"] = keep(n["unit"])  # a unit that is no node's name is kept when it is plain
        del n["repo"], n["paths"]
        for v in n["versions"]:
            del v["files"], v["key"]
    for e in doc["edges"]:
        e["dependent"], e["dependency"] = (
            _keep_id(keep, e["dependent"]),
            _keep_id(keep, e["dependency"]),
        )
        for o in e["origins"]:
            # a source is no name of the map: a plain word stays as written, any other is hashed
            if not (is_plain(o["source"]) or is_hash(o["source"])):
                o["source"] = hashed(o["source"])
            del o["cited"]
    for r in doc["scenarios"]:
        r["scenario"] = keep(r["scenario"])
        for reach in r["reaches"]:
            reach["nodes"] = sorted(_keep_id(keep, n) for n in reach["nodes"])
        r["reaches"] = sorted(r["reaches"], key=lambda reach: reach["nodes"])
    return finish(doc)


def public_walk(w: Mapping[str, Any], *, m: Mapping[str, Any]) -> dict[str, Any]:
    check_pair(m, w)
    if w["form"] == "public":
        return copy.deepcopy(dict(w))
    keep = _keeper(m)
    shown = public_map(m)
    public_items = copy.deepcopy(dict(w))
    for i in public_items["input"]["items"]:
        i["name"] = keep(i["name"])
        i["environment"] = None if i["environment"] is None else keep(i["environment"])
    # an item on no node that the public map would hold: the two receipts would differ
    if any(
        not_placed({"input": {"items": [full]}}, m)
        and not not_placed({"input": {"items": [made]}}, shown)
        for full, made in zip(w["input"]["items"], public_items["input"]["items"], strict=True)
    ):
        raise Refused("an item on no node has a public name the public map holds")

    def ids(values: Iterable[str]) -> list[str]:
        return sorted(_keep_id(keep, v) for v in values)

    doc = copy.deepcopy(dict(w))
    doc["form"], doc["full_id"], doc["map"] = "public", w["id"], shown["id"]
    doc["environment"] = keep(w["environment"])
    for i in doc["input"]["items"]:
        i["name"] = keep(i["name"])
        i["environment"] = None if i["environment"] is None else keep(i["environment"])
    doc["input"]["items"] = sort_items(doc["input"]["items"])
    del doc["input"]["unmatched_paths"]

    def none_first(value: str | None) -> tuple[bool, str]:
        return (value is not None, value or "")

    for c in doc["changed"]:
        c["node"], c["folded_into"] = _keep_id(keep, c["node"]), ids(c["folded_into"])
    doc["changed"].sort(key=lambda c: (c["node"], none_first(c["change_kind"])))
    for d in doc["downstream"]:
        d["node"], d["reached_from"], d["via"] = (
            _keep_id(keep, d["node"]),
            ids(d["reached_from"]),
            ids(d["via"]),
        )
    doc["downstream"].sort(key=lambda d: d["node"])
    for p in doc["path"]:
        p["dependent"], p["dependency"], p["serves"] = (
            _keep_id(keep, p["dependent"]),
            _keep_id(keep, p["dependency"]),
            ids(p["serves"]),
        )
    doc["path"].sort(key=lambda p: (p["dependent"], p["dependency"], p["relation"]))
    for c in doc["core"]:
        c["node"] = _keep_id(keep, c["node"])
    doc["core"].sort(key=lambda c: (c["node"], c["how"]))
    for p in doc["pending"]:
        p["node"], p["waits_on"] = _keep_id(keep, p["node"]), ids(p["waits_on"])
    doc["pending"].sort(key=lambda p: p["node"])
    doc["dead_ends"] = ids(doc["dead_ends"])
    for s in doc["scenarios"]:
        s["scenario"] = keep(s["scenario"])
        for p in s["per_change"]:
            p["node"] = _keep_id(keep, p["node"])
        s["per_change"].sort(key=lambda p: p["node"])
    doc["scenarios"].sort(key=lambda s: s["scenario"])
    for n in doc["not_on_map"]:
        n["name"], n["nearest"] = keep(n["name"]), [keep(name) for name in n["nearest"]]
    doc["not_on_map"].sort(key=lambda n: (n["name"], none_first(n["change_kind"]), n["reason"]))
    doc["cycles"] = sorted(ids(c) for c in doc["cycles"])
    return seal(doc)


def receipt(w: Mapping[str, Any], *, m: Mapping[str, Any]) -> dict[str, Any]:
    """Ids, change keys and counts. No name of any kind."""
    check_pair(m, w)
    by_node = {c["node"]: c["status"] for c in w["changed"]}
    return seal(
        {
            "schema": RECEIPT_FORMAT,
            "id": "",
            "walk": w["full_id"] or w["id"],
            "map": m["full_id"] or m["id"],
            "change_set": w["input"]["change_set"],
            "door": w["input"]["door"],
            "keys": sorted({k for i in w["input"]["items"] for k in i["keys"]}),
            "connected": w["connected"],
            "statuses": {s: sum(status == s for status in by_node.values()) for s in STATUSES},
            "not_on_map": not_placed(w, m),
            "outcomes": {o: sum(s["outcome"] == o for s in w["scenarios"]) for o in OUTCOMES},
            "nodes": len(m["nodes"]),
            "edges": len(m["edges"]),
            "scenarios": len(m["scenarios"]),
            "counts": {**w["counts"], "unmatched_count": w["input"]["unmatched_count"]},
        }
    )


def not_placed(w: Mapping[str, Any], m: Mapping[str, Any]) -> int:
    """How many input items were not placed."""
    held = {
        name for n in m["nodes"] if n["kind"] != "scenario" for name in (n["name"], *n["names"])
    }
    return sum(
        (i["environment"] is not None and i["environment"] != m["environment"])
        or i["name"] not in held
        for i in w["input"]["items"]
    )
