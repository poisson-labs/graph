"""A slow reference for the branch source and the setup source: what they must report for a
history, worked out from a plain model of that history and never from git. It is the oracle of
the generated histories (CS2.17, CS2.41, CS2.42) and is itself held to every hand-written case by
`tests/test_cs2_reference.py`, which needs no adapter.

The model: for each registered repo, the entries of each watched ref's log as `(tip before, tip
after, time)` in the log's order, the files at each commit, and the commits that can no longer be
read. Everything else is the sources' own rules, written out a second time:

- an entry that created the ref, or whose two tips are equal, reports nothing;
- the event id, with its ordinal;
- touched, the record, `before` as the service's own previous version;
- the version of a declared node, and its record.

How the version of a declared node is read:

- a node declared over several files is `absent` when any one of them is missing at a tip;
- a `read = "id"` value that is not an identifier is the hash of the value's own text;
- a keyed hash uses the UTF-8 bytes of the variable's value as its key.

Three more rules are written out here:

- the setup source reports nothing at a movement whose later tip cannot be read; the next
  movement, whose earlier tip is that same commit, reports every node with no `before`;
- where a log with an entry missing from its middle would give a service a `before` equal to
  its `after`, `before` is the movement's own earlier tip;
- a declared id whose value is neither text nor a whole number fails the poll (`Fails`).

What a poll may reach back to is not a matter of rows: `reaches` says whether a log lets a poll
start at a given time.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

Entry = tuple[str | None, str, datetime]  # the tip before (None: the ref was created), after, when
Files = Mapping[str, bytes]
Row = dict[str, Any]

BOTH = frozenset({"before", "after"})
UNPINNED_KINDS = ("index", "memory")


class Fails(Exception):
    """A poll over this history is an instrument error: no rows, nothing vouched for."""


@dataclass(frozen=True)
class Service:
    service: str
    paths: tuple[str, ...] = ()
    deploys: str = "branch"


@dataclass(frozen=True)
class Declared:
    service: str
    kind: str
    files: tuple[str, ...]
    read: str = "hash"
    key: str | None = None


@dataclass
class Model:
    """One registered repo, as the oracle sees it."""

    name: str
    watches: tuple[tuple[str, str], ...]  # (ref, environment)
    services: tuple[Service, ...]
    declared: tuple[Declared, ...]
    entries: Mapping[str, Sequence[Entry]]  # by ref, in the log's order
    trees: Mapping[str, Files]  # the files at each commit
    gone: frozenset[str] = field(default_factory=frozenset)  # commits that cannot be read


@dataclass(frozen=True)
class Movement:
    old: str
    new: str
    when: datetime
    id: str


# --- movements and their ids ---------------------------------------------------------------------------------


def movement_id(name: str, ref: str, old: str, new: str, when: datetime, ordinal: int = 0) -> str:
    digest = hashlib.sha256()
    for part in (name, ref, old, new, str(int(when.timestamp())), str(ordinal)):
        digest.update(part.encode("utf-8") + b"\x00")
    return "mv-" + digest.hexdigest()[:16]


def movements(name: str, ref: str, entries: Iterable[Entry]) -> list[Movement]:
    seen: Counter[tuple[str | None, str, datetime]] = Counter()
    found = []
    for old, new, when in entries:
        ordinal = seen[(old, new, when)]
        seen[(old, new, when)] += 1
        if old is None or old == new:
            continue
        found.append(
            Movement(
                old=old, new=new, when=when, id=movement_id(name, ref, old, new, when, ordinal)
            )
        )
    return found


def reaches(entries: Sequence[Entry], since: datetime) -> bool:
    """Whether a poll that starts at `since` may be answered from this log: the log holds an
    entry, and either its oldest entry created the ref, so the log is whole, or the poll does not
    start before that oldest entry."""
    if not entries:
        return False
    old, _, when = entries[0]
    return old is None or since >= when


# --- the branch source -----------------------------------------------------------------------------------------


def under(paths: Sequence[str], files: Files) -> dict[str, bytes]:
    return {
        path: content
        for path, content in files.items()
        if any(path == p or path.startswith(p.rstrip("/") + "/") for p in paths)
    }


def touched(
    service: Service, m: Movement, trees: Mapping[str, Files], gone: frozenset[str]
) -> bool:
    if not service.paths:
        return True
    if m.old in gone or m.new in gone:
        return True
    return under(service.paths, trees[m.old]) != under(service.paths, trees[m.new])


def branch_rows(model: Model) -> list[Row]:
    rows: list[Row] = []
    for ref, environment in model.watches:
        last: dict[str, str] = {}
        for m in movements(model.name, ref, model.entries[ref]):
            for service in model.services:
                if not touched(service, m, model.trees, model.gone):
                    continue
                before = last.get(service.service, m.old)
                if before == m.new:
                    # Only a log with an entry missing from its middle gives this.
                    before = m.old
                last[service.service] = m.new
                if service.deploys != "branch":
                    continue
                sides = {
                    side
                    for side, tip in (("before", before), ("after", m.new))
                    if tip not in model.gone
                }
                rows.append(
                    row(
                        service.service,
                        before,
                        m.new,
                        m.when,
                        m.id,
                        environment=environment,
                        pinnable=sides,
                    )
                )
    return rows


# --- the setup source -----------------------------------------------------------------------------------------


def is_identifier(text: str) -> bool:
    return 1 <= len(text) <= 200 and all(0x21 <= ord(ch) <= 0x7E for ch in text)


def _digest(data: bytes, key: bytes | None) -> bytes:
    if key is None:
        return hashlib.sha256(data).digest()
    return hmac.new(key, data, hashlib.sha256).digest()


def _named(digest: bytes, key: bytes | None) -> str:
    return ("sha256:" if key is None else "hmac-sha256:") + digest.hex()


def hashed(files: Sequence[tuple[str, bytes]], key: bytes | None = None) -> str:
    """One file is the hash of its bytes; several are the hash of each path, a zero byte
    and that file's digest, in the paths' sorted order."""
    if len(files) == 1:
        return _named(_digest(files[0][1], key), key)
    joined = b"".join(
        path.encode("utf-8") + b"\x00" + _digest(content, key) for path, content in sorted(files)
    )
    return _named(_digest(joined, key), key)


def version(node: Declared, files: Files, key: bytes | None = None) -> str:
    if any(path not in files for path in node.files):
        return "absent"
    if node.read == "hash":
        return hashed([(path, files[path]) for path in node.files], key)
    text = files[node.files[0]].decode("utf-8")
    if node.key is None:
        value: Any = text.strip()
    else:
        value = tomllib.loads(text) if node.files[0].endswith(".toml") else json.loads(text)
        for part in node.key.split("."):
            if not isinstance(value, Mapping) or part not in value:
                return "absent"
            value = value[part]
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise Fails("a declared id that is neither text nor a whole number")
        value = str(value)
    return value if is_identifier(value) else _named(_digest(value.encode("utf-8"), key), key)


def setup_rows(model: Model, key: bytes | None = None) -> list[Row]:
    rows: list[Row] = []
    for ref, environment in model.watches:
        for m in movements(model.name, ref, model.entries[ref]):
            if m.new in model.gone:
                continue  # nothing here; the next movement reports every node
            for node in model.declared:
                after = version(node, model.trees[m.new], key)
                before = None if m.old in model.gone else version(node, model.trees[m.old], key)
                if before == after:
                    continue
                sides = (
                    set()
                    if node.kind in UNPINNED_KINDS
                    else {"after"} | ({"before"} if before is not None else set())
                )
                rows.append(
                    row(
                        node.service,
                        before,
                        after,
                        m.when,
                        m.id,
                        kind=node.kind,
                        environment=environment,
                        pinnable=sides,
                        source="setup",
                    )
                )
    return rows


# --- rows -----------------------------------------------------------------------------------------


def row(
    service: str,
    before: str | None,
    after: str,
    when: datetime,
    id: str,
    *,
    kind: str = "code_deploy",
    environment: str = "production",
    pinnable: Iterable[str] = BOTH,
    source: str = "git",
    precision: str = "approximate",
) -> Row:
    """One change as plain values: what a test states, the reference computes and a source's
    change is reduced to."""
    return {
        "service": service,
        "kind": kind,
        "environment": environment,
        "before": before,
        "after": after,
        "pinnable": frozenset(pinnable),
        "source": source,
        "id": id,
        "at": when,
        "precision": precision,
    }


def key_of(r: Row) -> str:
    digest = hashlib.sha256()
    for part in (r["environment"], r["service"], r["kind"], r["after"]):
        digest.update(part.encode("utf-8") + b"\x00")
    return digest.hexdigest()[:16]


def ordered(rows: Iterable[Row]) -> list[Row]:
    """The core's order of changes (the time, then the key), then the event id."""
    return sorted(rows, key=lambda r: (r["at"], key_of(r), r["id"]))


def inside(rows: Iterable[Row], since: datetime, until: datetime) -> list[Row]:
    return ordered(r for r in rows if since <= r["at"] < until)


def branch(models: Iterable[Model]) -> list[Row]:
    return ordered(r for model in models for r in branch_rows(model))


def setup(models: Iterable[Model], key: bytes | None = None) -> list[Row]:
    return ordered(r for model in models for r in setup_rows(model, key))
