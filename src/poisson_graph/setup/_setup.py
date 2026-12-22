"""The setup source, `poisson_graph.setup:SetupSource`.

Each registered repo's `declared` list names the files that hold a node's version: a prompt, a
tool schema, a config, an index id or a memory id. The source reads those files as committed at
the two tips of each movement of a watched ref, through git and never from the working tree,
hashes them on this machine, and emits only the hash, or a declared id that is an identifier.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from poisson_graph import Change, Pin, Scope, Sighting, SourceInfo
from poisson_graph.git._git import (
    Clone,
    Failed,
    Movement,
    check_git,
    environment,
    guarded,
    movements,
    watched_logs,
)
from poisson_graph.git._registry import Refusal, Repo, is_identifier, read_registry

KINDS = ("prompt", "tool_schema", "config", "index", "memory")
PINNED_KINDS = ("prompt", "tool_schema", "config")
READS = ("hash", "id")
ABSENT = "absent"
INFO = SourceInfo(
    name="setup",
    kinds=frozenset(KINDS),
    modes=frozenset({"poll"}),
    precision="approximate",
    pins=True,
    judges=False,
)
UNKNOWN_SCOPE = Scope(fraction=1.0, random=None)


@dataclass(frozen=True)
class Node:
    """One declared node: a service and a kind, the files that hold its version, and how they
    are read."""

    service: str
    kind: str
    files: tuple[str, ...]
    read: str
    key: tuple[str, ...] | None


def _one_form(path: str) -> str:
    """A path as the setup file's reader keeps it, to count files: no `.` part, no doubled slash
    and no trailing slash, so one file written two ways is one file."""
    return "/".join(part for part in path.split("/") if part not in ("", ".")) or path


def read_nodes(repo: Repo, seen: set[tuple[str, str]]) -> tuple[Node, ...]:
    """Check a repo's declared entries; a bad one is refused when the source is built."""
    label = f"repo {repo.name}"
    nodes: list[Node] = []
    for raw in repo.declared:
        service, kind, files = raw.get("service"), raw.get("kind"), raw.get("files", ())
        if not is_identifier(service):
            raise Refusal(f"{label}: a declared entry's service is not an identifier")
        assert isinstance(service, str)
        where = f"{label}: the declared entry of {service}"
        if kind not in KINDS:
            raise Refusal(f"{where} has a kind that is not one of {', '.join(KINDS)}")
        assert isinstance(kind, str)
        if "read" not in raw:
            raise Refusal(f"{where} has no read; it is hash or id, with no default")
        read = raw["read"]
        if read not in READS:
            raise Refusal(f"{where} has a read that is neither hash nor id")
        if not files:
            raise Refusal(f"{where} names no file")
        key: tuple[str, ...] | None = None
        if "key" in raw:
            if read != "id":
                raise Refusal(f"{where} has a key, which only read = id may have")
            if len(files) != 1:
                raise Refusal(f"{where} has a key and more than one file")
            if not str(files[0]).endswith((".json", ".toml")):
                raise Refusal(f"{where} has a key in a file that is neither .json nor .toml")
            if not isinstance(raw["key"], str) or raw["key"] == "":
                raise Refusal(f"{where} has a key that is not a dotted key")
            key = tuple(raw["key"].split("."))
        if read == "id" and len({_one_form(str(path)) for path in files}) != 1:
            raise Refusal(
                f"{where} has read = id and more than one file: an id is one file's text, and "
                "several files are read with read = hash"
            )
        if (service, kind) in seen:
            raise Refusal(f"{where}: the node {service} of kind {kind} is declared twice")
        seen.add((service, kind))
        nodes.append(Node(service=service, kind=kind, files=tuple(files), read=read, key=key))
    return tuple(nodes)


# --- the version of a declared node ------------------------------------------------------------


def _digest(data: bytes, key: bytes | None) -> bytes:
    return (
        hashlib.sha256(data).digest()
        if key is None
        else hmac.new(key, data, hashlib.sha256).digest()
    )


def _named(digest: bytes, key: bytes | None) -> str:
    return ("sha256:" if key is None else "hmac-sha256:") + digest.hex()


def hashed(files: Sequence[tuple[str, bytes]], key: bytes | None) -> str:
    """One file: the hash of its bytes. Several: the hash of, for each path in sorted order, the
    path's UTF-8 bytes, a zero byte and that file's 32-byte digest."""
    if len(files) == 1:
        return _named(_digest(files[0][1], key), key)
    joined = b"".join(
        path.encode("utf-8") + b"\x00" + _digest(data, key) for path, data in sorted(files)
    )
    return _named(_digest(joined, key), key)


def hash_files(files: Sequence[tuple[str, bytes | None]], *, key: bytes | None) -> str:
    """The version of a node read by hash, from its declared files at one commit.

    `files` is a list or a tuple of `(path, data)` pairs, one per declared file: `data` is the
    file's bytes exactly as git stores them at the commit, or `None` when the file is not there.
    Any file that is not there gives `"absent"`. Otherwise, one file gives `sha256:` and the hex
    SHA-256 of its bytes (its path is not hashed); several give the SHA-256 of, for each pair in
    sorted order, the path's UTF-8 bytes, a zero byte and that file's 32-byte digest. A path given
    twice is hashed twice. With a `key`, HMAC-SHA256 under that key is used throughout and the
    prefix is `hmac-sha256:`.

    It reads nothing: the caller reads the files and, for a key, the variable that holds it.
    Raises `TypeError` for `files` that are not a list or a tuple of `(text, bytes or None)`
    pairs, or a `key` that is neither bytes nor None; `ValueError` for no pair, an empty key, or
    a path that cannot be written as UTF-8.
    """
    if not isinstance(files, (list, tuple)):
        raise TypeError("files is not a list or a tuple of (path, data) pairs")
    for entry in files:
        if (
            not isinstance(entry, tuple)
            or len(entry) != 2
            or not isinstance(entry[0], str)
            or not (entry[1] is None or isinstance(entry[1], bytes))
        ):
            raise TypeError("an entry of files is not a tuple of a path and bytes or None")
    if key is not None and not isinstance(key, bytes):
        raise TypeError("key is neither bytes nor None")
    if not files:
        raise ValueError("files holds no pair: a declared node names at least one file")
    if key is not None and not key:
        raise ValueError("key is empty")
    for path, _ in files:
        path.encode("utf-8")
    present: list[tuple[str, bytes]] = []
    for path, data in files:
        if data is None:
            return ABSENT
        present.append((path, data))
    return hashed(present, key)


def _not_an_id() -> Failed:
    return Failed("a declared id is neither text nor a whole number, or its file does not parse")


def _value_at(text: str, node: Node) -> str | None:
    """The value at a node's key, as text, or None when the key is not there. A value
    that is neither text nor a whole number, as written, fails the poll."""
    assert node.key is not None
    parsed: Any = None
    broken = False
    try:
        parsed = tomllib.loads(text) if node.files[0].endswith(".toml") else json.loads(text)
    except (ValueError, RecursionError):
        broken = True
    if broken:
        raise _not_an_id()
    for part in node.key:
        if not isinstance(parsed, Mapping) or part not in parsed:
            return None
        parsed = parsed[part]
    if isinstance(parsed, bool) or not isinstance(parsed, (str, int)):
        raise _not_an_id()
    return str(parsed)


def version(node: Node, files: Mapping[str, bytes], key: bytes | None) -> str:
    """A node's version at a commit; `files` holds the node's files that are there at it."""
    if any(path not in files for path in node.files):
        return ABSENT
    if node.read == "hash":
        return hash_files([(path, files.get(path)) for path in node.files], key=key)
    text = ""
    broken = False
    try:
        text = files[node.files[0]].decode("utf-8")
    except UnicodeDecodeError:
        broken = True
    if broken:
        raise _not_an_id()
    if node.key is None:
        value: str | None = text.strip()
    else:
        value = _value_at(text, node)
        if value is None:
            return ABSENT
    assert value is not None
    return value if is_identifier(value) else _named(_digest(value.encode("utf-8"), key), key)


class _Versions:
    """The versions of a repo's nodes at each commit, read once per poll."""

    def __init__(self, clone: Clone, nodes: Sequence[Node], key: bytes | None) -> None:
        self.clone, self.nodes, self.key = clone, nodes, key
        self.at: dict[str, tuple[str, ...]] = {}

    def of(self, commit: str) -> tuple[str, ...]:
        if commit not in self.at:
            listed = self.clone.files_at(commit)
            wanted = {path for node in self.nodes for path in node.files if path in listed}
            blobs = self.clone.blobs(listed[path] for path in wanted)
            files = {path: blobs[listed[path]] for path in wanted}
            self.at[commit] = tuple(version(node, files, self.key) for node in self.nodes)
        return self.at[commit]


class SetupSource:
    """The setup's declared versions, as changes at the movements of the watched refs."""

    def __init__(self, *, repos: Any, hash_key_env: str | None = None) -> None:
        self._repos = read_registry(repos)
        seen: set[tuple[str, str]] = set()
        self._nodes = {repo.name: read_nodes(repo, seen) for repo in self._repos}
        if hash_key_env is not None and (not isinstance(hash_key_env, str) or hash_key_env == ""):
            raise ValueError("hash_key_env is not the name of an environment variable")
        self._hash_key_env = hash_key_env

    def describe(self) -> SourceInfo:
        return INFO

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        return guarded(lambda: self._poll(since, until))

    def _key(self) -> bytes | None:
        """The hash key, read from the variable the settings name at the moment of use."""
        if self._hash_key_env is None:
            return None
        value = os.environ.get(self._hash_key_env, "")
        if value == "":
            raise Failed("the variable that holds the hash key is unset or empty")
        return value.encode("utf-8")

    def _poll(self, since: datetime, until: datetime) -> list[Change]:
        key = self._key()
        check_git(environment())
        found: list[Change] = []
        for repo in self._repos:  # one repo's failure fails the whole poll
            clone = Clone(repo)
            logs = watched_logs(clone, since)
            nodes = self._nodes[repo.name]
            versions = _Versions(clone, nodes, key)
            for watch in repo.watch:
                moves = [
                    m
                    for m in movements(repo.name, watch.ref, logs[watch.ref])
                    if since <= m.when < until
                ]
                readable = clone.readable({tip for m in moves for tip in (m.old, m.new)})
                for m in moves:
                    found += self._changes(m, watch.environment, nodes, versions, readable)
        return found

    @staticmethod
    def _changes(
        m: Movement,
        environment_name: str,
        nodes: Sequence[Node],
        versions: _Versions,
        readable: set[str],
    ) -> list[Change]:
        if not nodes or m.new not in readable:
            return []  # the version at a commit that cannot be read is not made up
        after = versions.of(m.new)
        before = versions.of(m.old) if m.old in readable else None
        found: list[Change] = []
        for n, node in enumerate(nodes):
            was = None if before is None else before[n]
            if was == after[n]:
                continue
            if node.kind in PINNED_KINDS:
                pinnable = frozenset({"after"} | ({"before"} if was is not None else set()))
            else:
                pinnable = frozenset()
            found.append(
                Change(
                    service=node.service,
                    kind=node.kind,
                    environment=environment_name,
                    before=was,
                    after=after[n],
                    scope=UNKNOWN_SCOPE,
                    pinnable=pinnable,
                    sightings=(
                        Sighting(
                            source="setup",
                            id=m.id,
                            effective_at=m.when,
                            precision="approximate",
                            evidence=None,
                        ),
                    ),
                )
            )
        return found

    def pin(self, *, change: Change, side: str) -> Pin | None:
        return guarded(lambda: self._pin(change, side))

    def _pin(self, change: Change, side: str) -> Pin | None:
        """The movement whose id is the change's first setup sighting's, found again in the
        log; its later tip for "after", its earlier tip for "before"; None when the movement has
        left the log or the commit cannot be read."""
        event = next((s.id for s in change.sightings if s.source == "setup"), None)
        if event is None:
            return None
        for repo in self._repos:
            if not any(
                n.service == change.service and n.kind == change.kind
                for n in self._nodes[repo.name]
            ):
                continue
            clone = Clone(repo)
            for watch in repo.watch:
                if watch.environment != change.environment:
                    continue
                try:
                    entries = clone.log(watch.ref) or []
                except Failed:
                    entries = []
                for m in movements(repo.name, watch.ref, entries):
                    if m.id == event:
                        tip = m.new if side == "after" else m.old
                        try:
                            held = tip in clone.readable([tip])
                        except Failed:
                            held = False
                        return Pin(side=side, kind="commit", ref=tip) if held else None
        return None
