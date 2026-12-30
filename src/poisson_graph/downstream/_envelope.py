"""The envelope, `poisson.downstream/1`: its counts, its bytes and its reader.

The system map's three documents are embedded as their own bytes: the envelope's text is built
by joining texts, so the value of `walk` is exactly the map's `to_json(walk)`, and the same for
`map` and `receipt`. Each embedded document keeps its own id, and the envelope's id is made by
the same rule from its own text.

The envelope words nothing: it holds counts and words from closed lists, and every sentence a
person reads is the caller's.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import poisson_graph.map as sysmap
from poisson_graph import KINDS, NewerFormat
from poisson_graph._map_objects import COUNT_NAMES
from poisson_graph.map import InvalidMap, SystemMap, Walk

from ._layer import is_layer_text, layer_text, parse_layer
from ._objects import (
    ASKS,
    DOWNSTREAM_FORMAT,
    HOME_FROM,
    LAYER_STATES,
    NOT_LOOKED_AT,
    Answer,
    Asked,
    LayerUse,
    RunLayer,
    Tally,
    carry_id,
)
from ._text import dumps, moment, seal, sealed_id, when

_SCHEMA = re.compile(r"poisson\.downstream/(0|[1-9][0-9]{0,8})")
_MAJOR = 1
_KEYS = ("schema", "id", "asked", "layer", "counts", "declared", "receipt", "walk", "map")
_EMBEDDED = ("receipt", "walk", "map")
_SPACE = re.compile(r"[ \t\n\r]*")

DOORS = ("node", "paths")
DECLARATION_FROM = ("file", "head", "map_file")
BASE_FROM = ("given", "default")
CHANGED_AT_FROM = ("file", "given")
UNPLACED_REASON = "repo_unknown"
#: The system map's ten node kinds other than `scenario`, in its order.
KINDS10 = tuple(kind for kind in sysmap.NODE_KINDS if kind != "scenario")

_FILES_KEYS = ("given", "placed", "unplaced")
_UNPLACED_KEYS = ("position", "reason")
REPO_KEYS = ("repo", "declared", "known", "holds_node", "looked_at", "reason", "compared_from")
_SCENARIO_KEYS = (
    "total",
    "classified",
    "reached",
    "not_seen",
    "unknown",
    "unknown_by_reason",
    "with_runs",
)
_COUNT_FILES_KEYS = ("given", "placed", "repo_unknown")
_RECEIPT_KEYS = (
    *("walk", "map", "change_set", "door", "keys", "connected", "statuses", "not_on_map"),
    *("outcomes", "nodes", "edges", "scenarios", "counts"),
)
_COUNT_REPOS_KEYS = ("declared", "known", "looked_at", "holds_node")


# --- the counts ---------------------------------------------------------------------------------


def tally(
    walk: Walk,
    m: SystemMap,
    *,
    files: Mapping[str, int] | None,
    repos: tuple[Mapping[str, Any], ...],
) -> Tally:
    """Every count of the envelope, each from what the walk and the map already hold."""
    kind = {node.id: node.kind for node in m.nodes}
    holders = {node.repo for node in m.nodes if node.repo is not None}
    status_of = {entry.node: entry.status for entry in walk.changed}
    changed = sorted(status_of)
    unmatched = walk.input.unmatched_paths or ()
    return Tally(
        connected=walk.connected,
        core=len(walk.core) > 0,
        changed=len(changed),
        changed_by_kind={k: sum(1 for node in changed if kind.get(node) == k) for k in KINDS10},
        reaches={
            k: sum(1 for d in walk.downstream if kind.get(d.node) == k and d.node not in status_of)
            for k in KINDS10
        },
        scenarios={
            "total": sum(
                1 for node in m.nodes if node.kind == "scenario" and "declared" in node.origins
            ),
            "classified": walk.connected,
            "reached": sum(1 for s in walk.scenarios if s.outcome == "reached"),
            "not_seen": sum(1 for s in walk.scenarios if s.outcome == "not_seen"),
            "unknown": sum(1 for s in walk.scenarios if s.outcome == "unknown"),
            "unknown_by_reason": {
                reason: sum(
                    1 for s in walk.scenarios if s.outcome == "unknown" and s.reason == reason
                )
                for reason in sysmap.UNKNOWN_REASONS
            },
            "with_runs": sum(1 for s in walk.scenarios if s.runs > 0),
        },
        statuses={
            status: sum(1 for held in status_of.values() if held == status)
            for status in sysmap.STATUSES
        },
        not_on_map=len(walk.not_on_map),
        pending=len(walk.pending),
        dead_ends=len(walk.dead_ends),
        cycles=len(walk.cycles),
        unmatched_paths=walk.input.unmatched_count,
        unmatched_no_node=sum(1 for path in unmatched if path.split(":", 1)[0] not in holders),
        files={
            "given": 0 if files is None else files["given"],
            "placed": 0 if files is None else files["placed"],
            "repo_unknown": 0 if files is None else files["unplaced"],
        },
        repos={key: sum(1 for entry in repos if entry[key]) for key in _COUNT_REPOS_KEYS},
    )


# --- writing ------------------------------------------------------------------------------------


def _asked_doc(asked: Asked) -> dict[str, Any]:
    return {
        "ask": asked.ask,
        "door": asked.door,
        "name": asked.name,
        "change_kind": asked.change_kind,
        "files": None if asked.files is None else {k: asked.files[k] for k in _FILES_KEYS},
        "unplaced": [{k: entry[k] for k in _UNPLACED_KEYS} for entry in asked.unplaced],
        "repos": [{k: entry[k] for k in REPO_KEYS} for entry in asked.repos],
        "home": asked.home,
        "home_from": asked.home_from,
        "since": asked.since,
        "base": asked.base,
        "head": asked.head,
        "merge_bases": None if asked.merge_bases is None else list(asked.merge_bases),
        "base_from": asked.base_from,
        "declaration_from": asked.declaration_from,
        "environment": asked.environment,
        "min_runs": asked.min_runs,
        "as_of": when(asked.as_of),
    }


def _layer_doc(use: LayerUse) -> dict[str, Any]:
    return {
        "state": use.state,
        "id": use.id,
        "runs": use.runs,
        "scenarios": use.scenarios,
        "since": when(use.since),
        "last_at": when(use.last_at),
        "core_changed_at": when(use.core_changed_at),
        "core_changed_at_known": use.core_changed_at_known,
        "core_changed_at_from": use.core_changed_at_from,
    }


def _counts_doc(counts: Tally) -> dict[str, Any]:
    scenarios = {k: counts.scenarios[k] for k in _SCENARIO_KEYS}
    scenarios["unknown_by_reason"] = {
        reason: counts.scenarios["unknown_by_reason"][reason] for reason in sysmap.UNKNOWN_REASONS
    }
    return {
        "connected": counts.connected,
        "core": counts.core,
        "changed": counts.changed,
        "changed_by_kind": {k: counts.changed_by_kind[k] for k in KINDS10},
        "reaches": {k: counts.reaches[k] for k in KINDS10},
        "scenarios": scenarios,
        "statuses": {status: counts.statuses[status] for status in sysmap.STATUSES},
        "not_on_map": counts.not_on_map,
        "pending": counts.pending,
        "dead_ends": counts.dead_ends,
        "cycles": counts.cycles,
        "unmatched_paths": counts.unmatched_paths,
        "unmatched_no_node": counts.unmatched_no_node,
        "files": {k: counts.files[k] for k in _COUNT_FILES_KEYS},
        "repos": {k: counts.repos[k] for k in _COUNT_REPOS_KEYS},
    }


def _embedded(answer: Answer) -> tuple[str, str, str]:
    """The receipt, the walk and the map as they are written. An answer that was read may have held
    a field this version does not know in its map or its walk. That document is written without it,
    under another id, and what names it here then names the id it is written with."""
    walk, map_text = answer.walk, sysmap.to_json(answer.map)
    map_id = sealed_id(map_text, sysmap.MAP_FORMAT)
    if walk.map == answer.map.id != map_id:
        assert map_id is not None
        walk = replace(walk, map=map_id)
    walk_text = sysmap.to_json(walk)
    walk_id = sealed_id(walk_text, sysmap.WALK_FORMAT)
    if (answer.walk.id, answer.map.id) == (walk_id, map_id):
        return answer.receipt, walk_text, map_text
    receipt = {**json.loads(answer.receipt), "id": "", "walk": walk_id, "map": map_id}
    return seal(dumps(receipt)), walk_text, map_text


def answer_text(answer: Answer) -> str:
    """The envelope as one line of JSON, the same bytes for the same answer."""
    if not isinstance(answer, Answer):
        raise TypeError("the document is not an Answer")
    declared = (
        None
        if answer.declared is None
        else {node: list(answer.declared[node]) for node in sorted(answer.declared)}
    )
    head = dumps(
        {
            "schema": DOWNSTREAM_FORMAT,
            "id": "",
            "asked": _asked_doc(answer.asked),
            "layer": _layer_doc(answer.layer),
            "counts": _counts_doc(answer.counts),
            "declared": declared,
        }
    )
    receipt, walk, m = _embedded(answer)
    return seal(head[:-1] + ', "receipt": ' + receipt + ', "walk": ' + walk + ', "map": ' + m + "}")


def answer_id(answer: Answer) -> str:
    found = sealed_id(answer_text(answer), DOWNSTREAM_FORMAT)
    assert found is not None
    return found


def to_json(doc: Answer | RunLayer) -> str:
    """An answer as its envelope, or a run layer as its file's text: one line of JSON, the same
    bytes for equal documents. The id written is the id of the bytes written."""
    if isinstance(doc, Answer):
        return answer_text(doc)
    if isinstance(doc, RunLayer):
        return layer_text(doc)
    raise TypeError("to_json takes an Answer or a RunLayer")


# --- reading ------------------------------------------------------------------------------------


def _refuse(line: str) -> InvalidMap:
    return InvalidMap(line)


def _skip(text: str, at: int) -> int:
    """The place of the first character at or after `at` that is not JSON's white space."""
    found = _SPACE.match(text, at)
    return at if found is None else found.end()


def _raw_values(text: str) -> dict[str, str]:
    """Each top-level key of a JSON object with the raw text of its value, as it was written:
    how an embedded document is read back as its own bytes."""
    decoder = json.JSONDecoder()
    out: dict[str, str] = {}
    try:
        at = _skip(text, 0)
        if text[at] != "{":
            raise ValueError
        at = _skip(text, at + 1)
        while text[at] != "}":
            key, at = decoder.raw_decode(text, at)
            at = _skip(text, at)
            if not isinstance(key, str) or text[at] != ":":
                raise ValueError
            at = _skip(text, at + 1)
            _, end = decoder.raw_decode(text, at)
            out[key] = text[at:end]
            at = _skip(text, end)
            if text[at] == ",":
                at = _skip(text, at + 1)
            elif text[at] != "}":
                raise ValueError
    except (ValueError, IndexError, RecursionError):
        raise _refuse("the text is not one JSON object") from None
    return out


def _object(value: Any, where: str, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _refuse(f"{where} is not an object")
    for key in keys:
        if key not in value:
            raise _refuse(f"{where} has no {key}")
    return value


def _word(value: Any, allowed: tuple[str, ...], where: str, *, optional: bool = False) -> Any:
    if value is None and optional:
        return None
    if not isinstance(value, str) or value not in allowed:
        raise _refuse(f"{where} is not a word this format knows")
    return value


def _text_or_none(value: Any, where: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise _refuse(f"{where} is not a text")
    return value


def _count(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _refuse(f"{where} is not a count")
    return value


def _flag(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise _refuse(f"{where} is not true or false")
    return value


def _time(value: Any, where: str) -> Any:
    if value is None:
        return None
    try:
        return moment(value)
    except ValueError:
        raise _refuse(f"{where} is not a time in UTC written with a Z") from None


def _counts_of(value: Any, where: str, keys: tuple[str, ...]) -> dict[str, int]:
    held = _object(value, where, keys)
    return {key: _count(held[key], f"{where}.{key}") for key in keys}


def _read_asked(value: Any) -> Asked:
    doc = _object(value, "asked", tuple(Asked.__dataclass_fields__))
    files = doc["files"]
    if files is not None:
        files = _counts_of(files, "asked.files", _FILES_KEYS)
    if not isinstance(doc["unplaced"], list) or not isinstance(doc["repos"], list):
        raise _refuse("asked.unplaced or asked.repos is not a list")
    unplaced = []
    for entry in doc["unplaced"]:
        held = _object(entry, "an entry of asked.unplaced", _UNPLACED_KEYS)
        if held["reason"] != UNPLACED_REASON:
            raise _refuse("an unplaced file's reason is not a word this format knows")
        unplaced.append(
            {
                "position": _count(held["position"], "an unplaced file's position"),
                "reason": UNPLACED_REASON,
            }
        )
    repos = []
    for entry in doc["repos"]:
        held = _object(entry, "an entry of asked.repos", REPO_KEYS)
        if not isinstance(held["repo"], str):
            raise _refuse("a repo's name is not a text")
        repos.append(
            {
                "repo": held["repo"],
                "declared": _flag(held["declared"], "a repo's declared"),
                "known": _flag(held["known"], "a repo's known"),
                "holds_node": _flag(held["holds_node"], "a repo's holds_node"),
                "looked_at": _flag(held["looked_at"], "a repo's looked_at"),
                "reason": _word(held["reason"], NOT_LOOKED_AT, "a repo's reason", optional=True),
                "compared_from": _text_or_none(held["compared_from"], "a repo's compared_from"),
            }
        )
    bases = doc["merge_bases"]
    if bases is not None:
        if not isinstance(bases, list) or not all(isinstance(one, str) for one in bases):
            raise _refuse("asked.merge_bases is not a list of commit ids")
        bases = tuple(bases)
    change_kind = doc["change_kind"]
    if change_kind is not None and change_kind not in KINDS:
        raise _refuse("asked.change_kind is not a word this format knows")
    if isinstance(doc["min_runs"], bool) or not isinstance(doc["min_runs"], int):
        raise _refuse("asked.min_runs is not a whole number")
    return Asked(
        ask=_word(doc["ask"], ASKS, "asked.ask"),
        door=_word(doc["door"], DOORS, "asked.door"),
        name=_text_or_none(doc["name"], "asked.name"),
        change_kind=change_kind,
        files=files,
        unplaced=tuple(unplaced),
        repos=tuple(repos),
        home=_text_or_none(doc["home"], "asked.home"),
        home_from=_word(doc["home_from"], HOME_FROM, "asked.home_from", optional=True),
        since=_text_or_none(doc["since"], "asked.since"),
        base=_text_or_none(doc["base"], "asked.base"),
        head=_text_or_none(doc["head"], "asked.head"),
        merge_bases=bases,
        base_from=_word(doc["base_from"], BASE_FROM, "asked.base_from", optional=True),
        declaration_from=_word(doc["declaration_from"], DECLARATION_FROM, "asked.declaration_from"),
        environment=_text_or_none(doc["environment"], "asked.environment"),
        min_runs=doc["min_runs"],
        as_of=_time(doc["as_of"], "asked.as_of"),
    )


def _read_layer_use(value: Any) -> LayerUse:
    doc = _object(value, "layer", tuple(LayerUse.__dataclass_fields__))
    return LayerUse(
        state=_word(doc["state"], LAYER_STATES, "layer.state"),
        id=_text_or_none(doc["id"], "layer.id"),
        runs=_count(doc["runs"], "layer.runs"),
        scenarios=_count(doc["scenarios"], "layer.scenarios"),
        since=_time(doc["since"], "layer.since"),
        last_at=_time(doc["last_at"], "layer.last_at"),
        core_changed_at=_time(doc["core_changed_at"], "layer.core_changed_at"),
        core_changed_at_known=_flag(doc["core_changed_at_known"], "layer.core_changed_at_known"),
        core_changed_at_from=_word(
            doc["core_changed_at_from"],
            CHANGED_AT_FROM,
            "layer.core_changed_at_from",
            optional=True,
        ),
    )


def _read_counts(value: Any) -> Tally:
    doc = _object(value, "counts", tuple(Tally.__dataclass_fields__))
    scenarios = _object(doc["scenarios"], "counts.scenarios", _SCENARIO_KEYS)
    read_scenarios: dict[str, Any] = {
        key: _count(scenarios[key], f"counts.scenarios.{key}")
        for key in _SCENARIO_KEYS
        if key not in ("classified", "unknown_by_reason")
    }
    read_scenarios["classified"] = _flag(scenarios["classified"], "counts.scenarios.classified")
    read_scenarios["unknown_by_reason"] = _counts_of(
        scenarios["unknown_by_reason"], "counts.scenarios.unknown_by_reason", sysmap.UNKNOWN_REASONS
    )
    return Tally(
        connected=_flag(doc["connected"], "counts.connected"),
        core=_flag(doc["core"], "counts.core"),
        changed=_count(doc["changed"], "counts.changed"),
        changed_by_kind=_counts_of(doc["changed_by_kind"], "counts.changed_by_kind", KINDS10),
        reaches=_counts_of(doc["reaches"], "counts.reaches", KINDS10),
        scenarios=read_scenarios,
        statuses=_counts_of(doc["statuses"], "counts.statuses", sysmap.STATUSES),
        not_on_map=_count(doc["not_on_map"], "counts.not_on_map"),
        pending=_count(doc["pending"], "counts.pending"),
        dead_ends=_count(doc["dead_ends"], "counts.dead_ends"),
        cycles=_count(doc["cycles"], "counts.cycles"),
        unmatched_paths=_count(doc["unmatched_paths"], "counts.unmatched_paths"),
        unmatched_no_node=_count(doc["unmatched_no_node"], "counts.unmatched_no_node"),
        files=_counts_of(doc["files"], "counts.files", _COUNT_FILES_KEYS),
        repos=_counts_of(doc["repos"], "counts.repos", _COUNT_REPOS_KEYS),
    )


def _read_declared(value: Any) -> dict[str, tuple[str, ...]] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _refuse("declared is not an object")
    out: dict[str, tuple[str, ...]] = {}
    for node, cited in value.items():
        if not isinstance(cited, list) or not all(isinstance(one, str) for one in cited):
            raise _refuse("a node's declared citations are not a list of texts")
        out[node] = tuple(cited)
    return out


def _read_receipt(raw: str, walk: Walk, m: SystemMap) -> None:
    """The embedded receipt's id is its own, it holds every key of its format, each of its own
    kind, and it is this walk's and this map's."""
    if sealed_id(raw, sysmap.RECEIPT_FORMAT) is None:
        raise _refuse("the receipt does not carry its own id")
    held = _object(json.loads(raw), "the receipt", _RECEIPT_KEYS)
    _text_or_none(held["change_set"], "the receipt's change_set")
    _word(held["door"], sysmap.DOORS, "the receipt's door")
    if not isinstance(held["keys"], list) or not all(isinstance(k, str) for k in held["keys"]):
        raise _refuse("the receipt's keys is not a list of texts")
    _flag(held["connected"], "the receipt's connected")
    for key in ("not_on_map", "nodes", "edges", "scenarios"):
        _count(held[key], f"the receipt's {key}")
    for key, names in (
        ("statuses", sysmap.STATUSES),
        ("outcomes", sysmap.OUTCOMES),
        ("counts", (*COUNT_NAMES, "unmatched_count")),
    ):
        _counts_of(held[key], f"the receipt's {key}", names)
    if held["walk"] != (walk.full_id or walk.id) or held["map"] != (m.full_id or m.id):
        raise _refuse("the receipt is not this walk's and this map's")


def parse_answer(text: str, document: Any) -> Answer:
    if not isinstance(document, dict):
        raise _refuse("the document is not an object")
    schema = document.get("schema")
    matched = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if matched is None:
        raise _refuse("schema is not poisson.downstream/<n> or poisson.run_layer/<n>")
    if int(matched.group(1)) > _MAJOR:
        raise NewerFormat(
            f"the document is written in a newer format than {DOWNSTREAM_FORMAT}, "
            "which is the one this reader knows"
        )
    if schema != DOWNSTREAM_FORMAT:
        raise _refuse(f"schema is not {DOWNSTREAM_FORMAT}")
    read_id = sealed_id(text, DOWNSTREAM_FORMAT)
    if read_id is None:
        raise _refuse("id is not the id of the text")
    _object(document, "the document", _KEYS)
    raw = _raw_values(text)
    if any(key not in raw for key in _EMBEDDED):
        raise _refuse("the document does not hold its three embedded documents")
    walk, m = sysmap.from_json(raw["walk"]), sysmap.from_json(raw["map"])
    if not isinstance(walk, Walk) or not isinstance(m, SystemMap):
        raise _refuse("walk is not a walk, or map is not a map")
    if walk.form != "full" or m.form != "full":
        raise _refuse("the walk and the map are not in the full form")
    sysmap.check_pair(m, walk=walk)
    _read_receipt(raw["receipt"], walk, m)
    answer = Answer(
        asked=_read_asked(document["asked"]),
        layer=_read_layer_use(document["layer"]),
        counts=_read_counts(document["counts"]),
        declared=_read_declared(document["declared"]),
        receipt=raw["receipt"],
        walk=walk,
        map=m,
    )
    carry_id(answer, read_id)
    return answer


def from_json(text: str) -> Answer | RunLayer:
    """Read an envelope or a run layer back. An envelope's four ids are checked on the text as
    it was read, and its walk must be its map's. Every key must be there, and an unknown key is
    ignored. Raises the system map's `InvalidMap` for an envelope that is refused, `LayerError`
    for a run layer that is refused, and the core's `NewerFormat` for a newer major of either."""
    if not isinstance(text, str):
        raise TypeError("from_json takes a text")
    try:
        document = json.loads(text)
    except (ValueError, RecursionError):
        raise _refuse("the text is not JSON") from None
    if is_layer_text(document):
        return parse_layer(text, document)
    return parse_answer(text, document)
