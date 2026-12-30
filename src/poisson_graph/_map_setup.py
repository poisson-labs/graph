"""Reading the declaration: the setup's `[depends]` tables as a map whose every edge is declared.

A refusal names the table and the key. A table's name, a key and a name inside a list are shown
only when they meet the setup file's name rule; anything else is named by its place and its
value is never shown. No refusal shows a path, a citation or any other value.

A path is kept in one form, whichever way the file writes it: `./agent`, `agent/` and `agent//`
are all `agent`. The same holds for a table's `paths`, a version's `files` and the path of a
citation, so a changed file is matched against one spelling only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from ._map_objects import (
    CHANGE_KINDS,
    DEPLOYS,
    HOW,
    READS,
    SHARED_FORMS,
    Citation,
    Counts,
    Edge,
    InvalidMap,
    Node,
    Origin,
    SystemMap,
    Version,
    is_hashed,
    is_plain,
    name_of,
    pair_allowed,
    relative_path,
)
from ._record import is_identifier, is_utc

TABLE_KINDS: tuple[str, ...] = (
    "agent", "service", "job", "channel", "shared", "memory", "index", "model", "prompt",
)  # fmt: skip

#: The change kinds each node kind is expected to carry, the primary one first.
EXPECTED: dict[str, tuple[str, ...]] = {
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
PRIMARY: dict[str, str | None] = {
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

_ALL = frozenset(TABLE_KINDS)
_CODE = frozenset({"agent", "service", "job"})
#: Which kinds of table may carry each key.
_MAY: dict[str, frozenset[str]] = {
    "kind": _ALL,
    "cited": _ALL,
    "tools": frozenset({"agent", "service", "memory", "index", "model", "prompt"}),
    "repo": _ALL - {"channel"},
    "version_from": _ALL - {"channel"},
    "paths": _CODE | {"shared"},
    "deploys": _CODE,
    "files": _ALL - {"channel"},
    "read": _ALL - {"channel"},
    "key": _ALL - {"channel"},
    "versions": _CODE | {"channel", "shared"},
    "names": _ALL,
    "calls": _CODE,
    "reads": _CODE,
    "consumes": _CODE,
    "publishes": _CODE,
    "writes": _CODE,
    "serves": frozenset({"service"}),
    "uses": _CODE | {"shared"},
    "uses_release": _CODE | {"shared"},
    "cites": _CODE | {"shared", "memory", "index"},
    "core": frozenset({"service", "memory", "index", "model", "prompt"}),
    "role": frozenset({"service", "model"}),
    "form": frozenset({"shared"}),
    "run": _ALL,
    "unit": _ALL - {"channel", "shared"},
}
_REQUIRED: dict[str, tuple[str, ...]] = {
    "agent": ("cited", "repo", "version_from"),
    "service": ("cited", "version_from"),
    "job": ("cited", "version_from"),
    "channel": ("cited",),
    "shared": ("cited", "form", "repo"),
    "memory": ("cited", "version_from"),
    "index": ("cited", "version_from"),
    "model": ("cited", "version_from"),
    "prompt": ("cited", "version_from"),
}
_NEVER = ("version", "commit", "sha", "ref")
#: The kinds whose table may list `tools` only as an empty list: neither serves a tool.
_NO_TOOLS = ("model", "prompt")
#: The kinds whose table must serve a tool or be an end of an edge, each with what to add to one
#: that does neither. Every cure is a key that kind may carry.
_JOINED_BY: dict[str, str] = {
    "service": "give it tools, or list it under calls in the table that calls it",
    "job": "give it calls, reads, consumes, publishes, writes or uses",
    "memory": "give it tools, or list it under reads or writes in the table that uses it",
    "index": "give it tools, or list it under reads or writes in the table that uses it",
}
#: Each edge key: its relation, and whether the declaring table is the dependent.
_EDGE_KEYS: dict[str, tuple[str, bool]] = {
    "calls": ("calls", True),
    "reads": ("reads", True),
    "consumes": ("consumes", True),
    "uses": ("uses", True),
    "uses_release": ("uses", True),
    "publishes": ("fed_by", False),
    "writes": ("fed_by", False),
    "serves": ("served_by", False),
}
_PLACES = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")


def _place(index: int) -> str:
    return _PLACES[index] if index < len(_PLACES) else f"{index + 1}th"


_NAMED = "_setup_named"
_ONE_NODE = "two scenario ids, or two tool names, give one node"


def marked(error: InvalidMap, *, part: str, table: object = None, key: object = None) -> InvalidMap:
    """The refusal with the part of the setup file it is about (`depends` or `scenarios`) and the
    table and key it names, each kept only when it meets the name rule, as its sentence shows
    it."""
    setattr(
        error,
        _NAMED,
        (part, table if is_plain(table) else None, key if is_plain(key) else None),
    )
    return error


def named_in(error: InvalidMap) -> tuple[str, str | None, str | None]:
    """The part, table and key a refusal is about; `depends` with neither when none was given."""
    found: tuple[str, str | None, str | None] = getattr(error, _NAMED, ("depends", None, None))
    return found


class _Refuse:
    """Builds refusals for one table."""

    def __init__(self, table: object) -> None:
        self.table = table
        self.label = (
            f"[depends.{table}]"
            if is_plain(table)
            else "a [depends] table whose name does not meet the name rule"
        )

    def __call__(self, key: object, what: str) -> InvalidMap:
        if key is None:
            return marked(InvalidMap(f"{self.label}: {what}"), part="depends", table=self.table)
        shown = str(key) if is_plain(key) else "a key that does not meet the name rule"
        return marked(
            InvalidMap(f"{self.label}, {shown}: {what}"), part="depends", table=self.table, key=key
        )


def _shown(word: object) -> str:
    return f" ({word})" if is_identifier(word) else ""


def _texts(table: Mapping[str, Any], key: str, refuse: _Refuse) -> list[str]:
    value = table.get(key, [])
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise refuse(key, "it is not a list of texts")
    return list(value)


def one_form(path: str) -> str | None:
    """A relative path as it is kept: no `.` part, no doubled slash and no trailing slash, so
    `./agent`, `agent/`, `agent//` and `a/./b` are `agent`, `agent`, `agent` and `a/b`. None for a
    path that has a backslash, which is not a separator here, and for one that names nothing once
    its `.` parts are gone (`.`, `./`)."""
    if "\\" in path:
        return None
    return "/".join(part for part in path.split("/") if part not in ("", ".")) or None


def _is_relative(path: str) -> bool:
    """Whether a path is relative with no `..` part, both as written and in its one form:
    `./C:/agent` is kept as `C:/agent`, which begins with a drive letter."""
    return relative_path(path) and relative_path(one_form(path) or path)


def _paths(holder: Mapping[str, Any], key: str, refuse: _Refuse, shown_key: str) -> tuple[str, ...]:
    value = holder.get(key, [])
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise refuse(shown_key, f"{key} is not a list of paths")
    kept = set()
    for index, path in enumerate(value):
        if not _is_relative(path):
            raise refuse(
                shown_key,
                f"the {_place(index)} entry of {key} is not a relative path with no .. part",
            )
        formed = one_form(path)
        if formed is None:
            raise refuse(
                shown_key,
                f"the {_place(index)} entry of {key} has a backslash, or names nothing under "
                "the repo's root",
            )
        kept.add(formed)
    return tuple(sorted(kept))


def _citations(value: object, end: str, refuse: _Refuse, key: str, what: str) -> list[Citation]:
    if not isinstance(value, (list, tuple)):
        raise refuse(key, f"{what} is not a list of citations")
    out = []
    for index, text in enumerate(value):
        fault = refuse(
            key,
            f"the {_place(index)} entry of {what} is not repo:path:line with a relative path "
            "and a line from 1",
        )
        if not isinstance(text, str) or text.count(":") < 2:
            raise fault
        repo, rest = text.split(":", 1)
        path, line = rest.rsplit(":", 1)
        try:
            number = int(line) if line.isascii() and line.isdigit() else 0
        except ValueError:  # more digits than Python reads
            number = 0
        if number < 1:
            raise fault
        if not is_plain(repo) or not _is_relative(path) or "://" in text:
            raise fault
        formed = one_form(path)
        if formed is None:
            raise refuse(
                key,
                f"the path of the {_place(index)} entry of {what} has a backslash, or names "
                "nothing under the repo's root",
            )
        out.append(Citation(repo=repo, path=formed, line=number, end=end))
    return out


def _setup_read(
    holder: Mapping[str, Any], source: str, refuse: _Refuse, key: str | None
) -> tuple[tuple[str, ...], str | None, str | None]:
    """The `files`, `read` and `key` beside a version, which only a version read by `setup`
    carries, and which it must carry."""
    present = [name for name in ("files", "read", "key") if name in holder]
    if source != "setup":
        if present:
            raise refuse(
                key if key is not None else present[0],
                "files, read and key belong beside a version that setup reads, and this one "
                "is read from elsewhere",
            )
        return (), None, None
    if "files" not in holder or "read" not in holder:
        raise refuse(key, "a version that setup reads needs files and read")
    files = _paths(holder, "files", refuse, key if key is not None else "files")
    if not files:
        raise refuse(key if key is not None else "files", "files is empty")
    read = holder["read"]
    if not isinstance(read, str) or read not in READS:
        raise refuse(
            key if key is not None else "read", f"read{_shown(read)} is not one of: hash, id"
        )
    dotted = holder.get("key")
    if dotted is not None and (not isinstance(dotted, str) or not dotted):
        raise refuse(key if key is not None else "key", "key is not a dotted key")
    if dotted is not None:
        # What the setup source refuses when it is built from this version: a file that passed
        # here and failed there would be refused later, and somewhere else.
        if read != "id":
            raise refuse(
                key if key is not None else "key",
                "a key is only read with read = id: with read = hash, take the key out",
            )
        if len(files) != 1:
            raise refuse(
                key if key is not None else "key",
                "a key is read from one file, and files names more than one",
            )
        if not files[0].endswith((".json", ".toml")):
            raise refuse(
                key if key is not None else "key",
                "a key is read from a .json or a .toml file, and files names another kind",
            )
    if read == "id" and len(files) != 1:
        # an id is one file's text; the setup source refuses the same entry when it is built
        raise refuse(
            key if key is not None else "files",
            "read = id reads one file's text, and files names more than one: name one file, "
            "or read them with read = hash",
        )
    return files, read, dotted


_Further = tuple[str, tuple[str, ...], str | None, str | None, str | None]


def _may_carry(kind: str) -> str:
    """The keys a table of this kind may carry, as a refusal lists them, with the keys among
    them that are taken only in one case. A list alone would send a person from one refusal into
    the next."""
    line = "it may carry: " + ", ".join(sorted(key for key in _MAY if kind in _MAY[key]))
    if kind in _MAY["files"]:
        line += '; files, read and key only beside version_from = "setup"'
    if kind in _NO_TOOLS:
        line += "; tools only as an empty list"
    return line


def _must_carry(kind: str) -> str:
    """The keys a table of this kind must carry, as a refusal lists them. `kind` is not among
    them: a table without it is refused before, by a line that lists the kinds."""
    line = "it must carry: " + ", ".join(_REQUIRED[kind])
    if kind == "shared":
        line += ", and version_from when form is library"
    return line


class _Table:
    """One `[depends]` table, checked on its own."""

    def __init__(self, name: str, table: Mapping[str, Any]) -> None:
        refuse = self.refuse = _Refuse(name)
        self.name = name
        if not is_plain(name):
            raise refuse(None, "the table's name does not meet the name rule")
        if not isinstance(table, Mapping):
            raise refuse(None, "it is not a table")
        for key in _NEVER:
            if key in table:
                raise refuse(key, "the file never holds a version, a commit, a sha or a ref")
        kind = table.get("kind")
        if not isinstance(kind, str) or kind not in TABLE_KINDS:
            raise refuse("kind", f"the kind{_shown(kind)} is not one of: {', '.join(TABLE_KINDS)}")
        self.kind: str = kind
        for key in sorted(table, key=str):
            if not isinstance(key, str) or key not in _MAY or kind not in _MAY[key]:
                raise refuse(
                    key, f"a table of kind {kind} may not carry this key; {_may_carry(kind)}"
                )
        for key in _REQUIRED[kind]:
            if key not in table:
                raise refuse(
                    key, f"a table of kind {kind} must carry this key; {_must_carry(kind)}"
                )
        self.tools = sorted(set(_texts(table, "tools", refuse)))
        if any(not tool for tool in self.tools):
            raise refuse("tools", "a tool's name is empty")
        if kind in _NO_TOOLS and self.tools:
            raise refuse("tools", f"a {kind} serves no tool: tools may only be empty")
        self.repo: str | None = table.get("repo")
        if self.repo is not None and not is_plain(self.repo):
            raise refuse("repo", "the repo's name does not meet the name rule")
        self.form: str | None = table.get("form")
        if kind == "shared" and (not isinstance(self.form, str) or self.form not in SHARED_FORMS):
            raise refuse(
                "form", f"the form{_shown(self.form)} is not one of: {', '.join(SHARED_FORMS)}"
            )
        source = table.get("version_from")
        if source is None and kind == "shared":
            if self.form == "library":
                raise refuse(
                    "version_from", "a shared node of form library must say where its version is"
                )
            source = "git"
        if source is not None and not is_plain(source):
            raise refuse("version_from", "the source's name does not meet the name rule")
        self.source: str | None = source
        self.paths = _paths(table, "paths", refuse, "paths")
        deploys = table.get("deploys")
        if deploys is not None and (not isinstance(deploys, str) or deploys not in DEPLOYS):
            raise refuse("deploys", f"deploys{_shown(deploys)} is not one of: branch, recorded")
        if kind in _CODE or kind == "shared":
            self.deploys: str | None = deploys or ("branch" if source == "git" else "recorded")
        else:
            self.deploys = None
        if source is not None:
            self.files, self.read, self.key = _setup_read(table, source, refuse, None)
        else:
            self.files, self.read, self.key = (), None, None
        run = table.get("run")
        if run is not None and (not isinstance(run, str) or run not in HOW):
            raise refuse("run", f"run{_shown(run)} is not one of: {', '.join(HOW)}")
        self.run: str | None = run
        unit = table.get("unit")
        if unit is not None and not is_plain(unit):
            raise refuse("unit", "the unit's name does not meet the name rule")
        self.unit: str | None = unit
        self.aliases = sorted(set(_texts(table, "names", refuse)))
        for index, alias in enumerate(self.aliases):
            if not is_identifier(alias):
                raise refuse("names", f"the {_place(index)} name, sorted, is not an identifier")
        core = table.get("core")
        if core is not None and not isinstance(core, bool):
            raise refuse("core", "core is not true or false")
        self.core: bool | None = core
        role = table.get("role")
        if role is not None and role != "harness":
            raise refuse("role", f"the role{_shown(role)} is not harness")
        self.role: str | None = role
        own = table["cited"]
        if not isinstance(own, (list, tuple)) or not own:
            raise refuse("cited", "cited is empty: every table carries at least one citation")
        self.own_cited = own
        _citations(own, "dependent", refuse, "cited", "cited")
        self.edge_names: dict[str, list[str]] = {}
        for key in _EDGE_KEYS:
            self.edge_names[key] = sorted(set(_texts(table, key, refuse)))
        self.further = self._versions(table.get("versions", {}))
        self.cites = self._cites(table.get("cites", {}))

    def _versions(self, entries: object) -> dict[str, _Further]:
        refuse = self.refuse
        if not isinstance(entries, Mapping):
            raise refuse("versions", "versions is not a table")
        out: dict[str, _Further] = {}
        for change_kind in sorted(entries, key=str):
            entry = entries[change_kind]
            if change_kind not in CHANGE_KINDS or change_kind not in EXPECTED[self.kind]:
                raise refuse(
                    "versions",
                    f"a {self.kind} is not expected to carry the change kind"
                    f"{_shown(change_kind)} of this versions entry",
                )
            if change_kind == PRIMARY[self.kind]:
                raise refuse(
                    "versions",
                    f"{change_kind} is the primary change kind of a {self.kind}: it is read "
                    "from where version_from says",
                )
            where = f"versions.{change_kind}"
            if not isinstance(entry, Mapping):
                raise refuse("versions", f"{where} is not a table")
            for key in sorted(entry, key=str):
                if key not in ("from", "files", "read", "key", "run"):
                    raise refuse("versions", f"{where} holds a key it may not carry")
            source = entry.get("from")
            if not isinstance(source, str) or not is_plain(source):
                raise refuse("versions", f"{where} does not say where the version is read from")
            files, read, key = _setup_read(entry, source, refuse, "versions")
            run = entry.get("run")
            if run is not None and (not isinstance(run, str) or run not in HOW):
                raise refuse(
                    "versions", f"{where}: run{_shown(run)} is not one of {', '.join(HOW)}"
                )
            out[change_kind] = (source, files, read, key, run)
        return out

    def _cites(self, entries: object) -> dict[str, tuple[list[Citation], bool]]:
        refuse = self.refuse
        if not isinstance(entries, Mapping):
            raise refuse("cites", "cites is not a table")
        out = {}
        for name in sorted(entries, key=str):
            entry = entries[name]
            shown = f"cites.{name}" if is_plain(name) else "a cites entry"
            if not isinstance(entry, Mapping):
                raise refuse("cites", f"{shown} is not a table")
            for key in sorted(entry, key=str):
                if key not in ("dependent", "dependency", "unconfirmed"):
                    raise refuse("cites", f"{shown} holds a key it may not carry")
            cited = _citations(
                entry.get("dependent", []), "dependent", refuse, "cites", f"{shown}.dependent"
            ) + _citations(
                entry.get("dependency", []), "dependency", refuse, "cites", f"{shown}.dependency"
            )
            if not cited:
                raise refuse("cites", f"{shown} holds no citation on either end")
            unconfirmed = entry.get("unconfirmed", False)
            if not isinstance(unconfirmed, bool):
                raise refuse("cites", f"{shown}.unconfirmed is not true or false")
            out[name] = (cited, unconfirmed)
        return out

    def covers(self, repo: str, path: str) -> bool:
        """Whether this node's own code holds a path of a repo."""
        return self.repo == repo and (not self.paths or any(covers(p, path) for p in self.paths))


def covers(declared: str, path: str) -> bool:
    """A declared path covers a path when it equals it or is a directory above it."""
    declared = declared.rstrip("/")
    return path == declared or path.startswith(declared + "/")


def default_how(kind: str, change_kind: str) -> str:
    """How a versioned pair is run when nothing overrides it, for the kinds whose default does
    not depend on the edges."""
    if kind == "agent":
        return "tree"
    if kind in ("service", "job"):
        return "outside" if change_kind == "flag" else "container"
    if kind == "model":
        return "snapshot"
    return "outside"


def from_setup(
    *,
    system: str,
    environment: str,
    depends: Mapping[str, Mapping[str, Any]],
    scenarios: Sequence[str],
    granted: Iterable[str],
    as_of: datetime,
) -> SystemMap:
    """The map a confirmed declaration gives: every edge declared, no rows, nothing observed."""
    if not isinstance(system, str):
        raise TypeError("system is not a text")
    if not isinstance(environment, str):
        raise TypeError("environment is not a text")
    if not isinstance(depends, Mapping):
        raise TypeError("depends is not a mapping of tables")
    if isinstance(scenarios, (str, bytes)) or not isinstance(scenarios, Sequence):
        raise TypeError("scenarios is not a sequence of scenario ids")
    if isinstance(granted, (str, bytes)) or not isinstance(granted, Iterable):
        raise TypeError("granted is not an iterable of repo names")
    if not isinstance(as_of, datetime):
        raise TypeError("as_of is not a datetime")
    if not is_utc(as_of):
        raise ValueError("as_of is not a timezone-aware datetime in UTC")
    if not system:
        raise ValueError("system is empty")
    if not is_identifier(environment):
        raise ValueError("environment is not an identifier")
    granted_repos = set(granted)
    scenario_ids = list(scenarios)
    if not all(isinstance(s, str) and s for s in scenario_ids):
        raise marked(InvalidMap("a scenario id is not a non-empty text"), part="scenarios")
    if len(set(scenario_ids)) != len(scenario_ids):
        raise marked(InvalidMap("a scenario id is listed twice"), part="scenarios")

    for name in depends:
        if not isinstance(name, str):
            raise InvalidMap("a [depends] table's name is not a text")
    tables = {name: _Table(name, depends[name]) for name in sorted(depends)}
    agent_name = name_of(system)
    agent_tables = [t for t in tables.values() if t.kind == "agent"]
    if len(agent_tables) > 1:
        raise InvalidMap("there are two tables of kind agent: a map has one agent")
    agent_table = agent_tables[0] if agent_tables else None
    for table in tables.values():
        if table.kind != "agent" and table.name in (agent_name, system):
            raise table.refuse(None, "the table has the agent's name and is not of kind agent")
    if agent_table is not None and is_plain(system) and agent_table.name != system:
        raise agent_table.refuse(None, "the agent's table is not named as the system is")

    # --- the nodes of the tables, and the names each answers to
    node_name = {t.name: (agent_name if t.kind == "agent" else t.name) for t in tables.values()}
    node_id = {name: f"{tables[name].kind}:{node_name[name]}" for name in tables}
    agent_id = f"agent:{agent_name}"
    aliases: dict[str, list[str]] = {}
    for table in tables.values():
        held = list(table.aliases)
        if table.kind == "agent" and table.name != agent_name:
            held.append(table.name)
        aliases[table.name] = sorted(set(held) - {node_name[table.name]})
    holders: dict[str, list[tuple[str, bool]]] = {agent_name: [("agent", False)]}
    if agent_table is not None:
        holders = {}
    for table in tables.values():
        holders.setdefault(node_name[table.name], []).append((table.kind, False))
        for alias in aliases[table.name]:
            holders.setdefault(alias, []).append((table.kind, True))
    for held_by in holders.values():
        if len(held_by) > 1 and not all(kind == "model" and alias for kind, alias in held_by):
            raise InvalidMap(
                "a name or an alias is held by two nodes of the [depends] tables: only model "
                "nodes may share an alias"
            )

    # --- two tool names that give one node, in one table or across tables, before they are joined
    scenario_names = {name_of(scenario) for scenario in scenario_ids}
    tool_names = {tool for table in tables.values() for tool in table.tools}
    if len({name_of(tool) for tool in tool_names}) != len(tool_names):
        raise marked(
            InvalidMap(_ONE_NODE),
            part="scenarios" if len(scenario_names) != len(scenario_ids) else "depends",
        )

    # --- the edges
    as_of_origin: dict[tuple[str, str, str], dict[str, Any]] = {}
    release_unpinned = 0
    used_cites: dict[str, set[str]] = {name: set() for name in tables}

    def state(dependent: str, dependency: str, relation: str) -> dict[str, Any]:
        return as_of_origin.setdefault(
            (dependent, dependency, relation),
            {"cited": [], "unconfirmed": False, "released": None},
        )

    for table in tables.values():
        refuse = table.refuse
        for key, (relation, declarer_is_dependent) in _EDGE_KEYS.items():
            for index, other in enumerate(table.edge_names[key]):
                if other == table.name:
                    raise refuse(key, "the table names itself")
                if other not in tables:
                    raise refuse(
                        key, f"the {_place(index)} name, sorted, is not the name of another table"
                    )
                target = tables[other]
                if declarer_is_dependent:
                    dependent, dependency = table, target
                else:
                    dependent, dependency = target, table
                allowed = pair_allowed(relation, dependent.kind, dependency.kind)
                if key == "publishes" and target.kind != "channel":
                    allowed = False
                if key == "writes" and target.kind == "channel":
                    allowed = False
                if not allowed:
                    raise refuse(
                        key,
                        f"a {table.kind} may not name a {target.kind} here: the map has no "
                        f"{relation} edge between those two kinds",
                    )
                entry = state(node_id[dependent.name], node_id[dependency.name], relation)
                declared_end = "dependent" if declarer_is_dependent else "dependency"
                if other in table.cites:
                    cited, unconfirmed = table.cites[other]
                    used_cites[table.name].add(other)
                    entry["cited"].extend(cited)
                    entry["unconfirmed"] = entry["unconfirmed"] or unconfirmed
                else:
                    cited = []
                    entry["cited"].extend(
                        _citations(table.own_cited, declared_end, refuse, "cited", "cited")
                    )
                if relation == "uses":
                    pinned = key == "uses_release" and any(
                        c.end == "dependent" and table.covers(c.repo, c.path) for c in cited
                    )
                    if key == "uses_release" and not pinned:
                        release_unpinned += 1
                    entry["released"] = (
                        pinned if entry["released"] is None else (entry["released"] and pinned)
                    )
        for tool in table.tools:
            entry = state(f"tool:{name_of(tool)}", node_id[table.name], "served_by")
            if tool in table.cites:
                cited, unconfirmed = table.cites[tool]
                used_cites[table.name].add(tool)
                entry["cited"].extend(cited)
                entry["unconfirmed"] = entry["unconfirmed"] or unconfirmed
            else:
                entry["cited"].extend(
                    _citations(table.own_cited, "dependency", refuse, "cited", "cited")
                )
    for table in tables.values():
        for name in table.cites:
            if name not in used_cites[table.name]:
                raise table.refuse(
                    "cites",
                    "a cites entry names neither a table this table has an edge to nor one of "
                    "its tools",
                )

    edges = []
    for (end_a, end_b, its_relation), entry in as_of_origin.items():
        all_cited = tuple(dict.fromkeys(entry["cited"]))
        edges.append(
            Edge(
                dependent=end_a,
                dependency=end_b,
                relation=its_relation,
                released=bool(entry["released"]),
                unconfirmed=entry["unconfirmed"],
                stale=False,
                origins=(
                    Origin(
                        origin="declared",
                        source="setup",
                        as_of=as_of,
                        cited=all_cited,
                        cited_count=len(all_cited),
                        count=None,
                        first_seen=None,
                        last_seen=None,
                        named_by_caller=False,
                        through_unnamed=False,
                    ),
                ),
            )
        )
    ends = {e.dependent for e in edges} | {e.dependency for e in edges}
    for table in tables.values():
        if table.kind in _JOINED_BY and node_id[table.name] not in ends:
            raise table.refuse(
                None,
                f"a {table.kind} must serve a tool or be an end of at least one edge; "
                f"{_JOINED_BY[table.kind]}",
            )

    # --- core, from the keys and from what the agent calls and reads
    core: dict[str, bool] = {}
    for table in tables.values():
        this = node_id[table.name]
        if table.kind == "agent":
            core[this] = False
        elif table.core is not None:
            core[this] = table.core
        elif table.role == "harness":
            core[this] = True
        elif table.kind == "model":
            core[this] = (agent_id, this, "calls") in as_of_origin
        elif table.kind == "prompt":
            core[this] = (agent_id, this, "reads") in as_of_origin
        else:
            core[this] = False
    # a model or a prompt that nothing joins to the agent is the agent's
    dependents: dict[str, list[str]] = {}
    for edge in edges:
        if not (edge.relation == "uses" and edge.released):
            dependents.setdefault(edge.dependency, []).append(edge.dependent)
    taken = []
    for table in tables.values():
        this = node_id[table.name]
        if table.kind not in ("model", "prompt") or core[this]:
            continue
        seen, queue = {this}, [this]
        while queue:
            for nxt in dependents.get(queue.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        joined = any(n == agent_id or n.startswith("tool:") or core.get(n, False) for n in seen)
        if not joined:
            taken.append(this)
    for this in taken:
        core[this] = True

    # --- units, and how each pair is run
    def unit_of(table: _Table) -> str | None:
        if table.kind in ("channel", "shared"):
            return None
        if table.unit is not None:
            return table.unit
        return table.name

    agent_unit = unit_of(agent_table) if agent_table is not None else agent_name
    users: dict[str, set[str]] = {}
    for edge in edges:
        if edge.relation == "uses" and not edge.released:
            users.setdefault(edge.dependency, set()).add(edge.dependent)
    readers: dict[str, set[str]] = {}
    for edge in edges:
        if edge.relation == "reads":
            readers.setdefault(edge.dependency, set()).add(edge.dependent)
    table_of = {node_id[name]: tables[name] for name in tables}

    def reaches_a_unit(this: str) -> bool:
        """Whether a node with a unit uses `this` through unreleased `uses` edges, directly or
        through other shared nodes. A shared node that only other unused shared nodes use runs in
        no unit, so nothing can overlay it."""
        seen, queue = {this}, [this]
        while queue:
            for user in users.get(queue.pop(), ()):
                if user not in seen:
                    seen.add(user)
                    if unit_of(table_of[user]) is not None:
                        return True
                    queue.append(user)
        return False

    def how_of(table: _Table, change_kind: str) -> str:
        this = node_id[table.name]
        if table.kind == "shared":
            return "overlay" if reaches_a_unit(this) else "outside"
        if table.kind == "prompt":
            units = {unit_of(table_of[r]) for r in readers.get(this, ())} or {agent_unit}
            if len(units) > 1:
                return "overlay"
            return "tree" if units == {agent_unit} else "container"
        return default_how(table.kind, change_kind)

    nodes = []
    for table in tables.values():
        versions = []
        primary = PRIMARY[table.kind]
        if primary is not None and table.source is not None:
            versions.append(
                Version(
                    change_kind=primary,
                    source=table.source,
                    deploys=table.deploys,
                    files=table.files,
                    read=table.read,
                    key=table.key,
                    how=table.run or how_of(table, primary),
                )
            )
        for change_kind, (its_source, files, read, its_key, its_run) in table.further.items():
            versions.append(
                Version(
                    change_kind=change_kind,
                    source=its_source,
                    deploys=None,
                    files=files,
                    read=read,
                    key=its_key,
                    how=its_run or how_of(table, change_kind),
                )
            )
        nodes.append(
            Node(
                id=node_id[table.name],
                kind=table.kind,
                name=node_name[table.name],
                names=tuple(aliases[table.name]),
                code=table.repo is not None and table.repo in granted_repos,
                core=core[node_id[table.name]],
                role=table.role,
                repo=table.repo,
                paths=table.paths,
                form=table.form if table.kind == "shared" else None,
                unit=unit_of(table),
                versions=tuple(versions),
                origins=("declared",),
            )
        )
    if agent_table is None:
        nodes.append(_bare("agent", agent_name, code=False))
    code = {node.id: node.code for node in nodes}
    tools: dict[str, bool] = {}
    for edge in edges:
        if edge.dependent.startswith("tool:"):
            tools[edge.dependent] = tools.get(edge.dependent, False) or code[edge.dependency]
    for tool_id, has_code in tools.items():
        nodes.append(_bare("tool", tool_id.split(":", 1)[1], code=has_code))
    for scenario in scenario_ids:
        nodes.append(_bare("scenario", name_of(scenario), code=False))
    if len({node.id for node in nodes}) != len(nodes):
        # Tool names were checked before they were joined, so only scenario ids reach this.
        raise marked(InvalidMap(_ONE_NODE), part="scenarios")
    return SystemMap(
        form="full",
        full_id=None,
        system=agent_name,
        environment=environment,
        observes=(),
        nodes=tuple(nodes),
        edges=tuple(edges),
        rows=(),
        counts=Counts(
            other_environment=0,
            unnamed=0,
            unnamed_remote=0,
            no_destination=0,
            message_unsided=0,
            refused_pairs=0,
            release_unpinned=release_unpinned,
            new_nodes=0,
            hashed_names=sum(1 for node in nodes if is_hashed(node.name)),
            unlisted_rows=0,
        ),
    )


def _bare(kind: str, name: str, *, code: bool, origin: str = "declared") -> Node:
    """A node with no table: a tool, a scenario, the agent of a file with no agent table, or one
    seen only in traces."""
    return Node(
        id=f"{kind}:{name}",
        kind=kind,
        name=name,
        names=(),
        code=code,
        core=False,
        role=None,
        repo=None,
        paths=(),
        form=None,
        unit=None,
        versions=(),
        origins=(origin,),
    )
