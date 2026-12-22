"""Small builders for the tests of the public form: one declaration, spans, and a walk."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import poisson_graph.map as sysmap
from poisson_graph._map_objects import Changed, Edge, Node, Origin, SpanFacts

T0 = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)
T1 = datetime(2026, 11, 13, 10, 0, tzinfo=UTC)

DEPENDS: dict[str, Any] = {
    "bot": {
        "kind": "agent",
        "cited": ["app:agent/main.py:1"],
        "repo": "app",
        "paths": ["agent"],
        "version_from": "git",
        "calls": ["api"],
    },
    "api": {
        "kind": "service",
        "cited": ["app:api/server.py:1"],
        "repo": "app",
        "paths": ["api"],
        "version_from": "git",
        "tools": ["lookup"],
    },
}


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def full_map(
    depends: dict[str, Any] | None = None, scenarios: tuple[str, ...] = ("refund",)
) -> Any:
    return sysmap.from_setup(
        system="bot",
        environment="production",
        depends=copy.deepcopy(DEPENDS if depends is None else depends),
        scenarios=list(scenarios),
        granted=["app"],
        as_of=T0,
    )


def span(**over: Any) -> SpanFacts:
    facts: dict[str, Any] = {
        "trace_id": "t1",
        "span_id": "s1",
        "parent_id": None,
        "service": "api",
        "namespace": None,
        "environment": "production",
        "span_kind": "CLIENT",
        "remote_service": None,
        "destination": None,
        "operation": None,
        "links": (),
        "at": T1,
    }
    facts.update(over)
    return SpanFacts(**facts)


def with_remote(m: Any, remote: str, *, origin: str = "trace", source: str = "trace") -> Any:
    """The map after one client span of `api` names a remote service."""
    return sysmap.edges_from_spans(
        m, spans=[span(remote_service=remote)], origin=origin, source=source
    )


def seen_node(kind: str, name: str, **over: Any) -> Node:
    fields: dict[str, Any] = {
        "id": f"{kind}:{name}",
        "kind": kind,
        "name": name,
        "names": (),
        "code": False,
        "core": False,
        "role": None,
        "repo": None,
        "paths": (),
        "form": None,
        "unit": None,
        "versions": (),
        "origins": ("trace",),
    }
    fields.update(over)
    return Node(**fields)


def seen_edge(
    dependent: str, dependency: str, relation: str = "calls", source: str = "trace"
) -> Edge:
    return Edge(
        dependent=dependent,
        dependency=dependency,
        relation=relation,
        released=False,
        unconfirmed=False,
        stale=False,
        origins=(
            Origin(
                origin="trace",
                source=source,
                as_of=None,
                cited=(),
                cited_count=0,
                count=1,
                first_seen=T1,
                last_seen=T1,
                named_by_caller=False,
                through_unnamed=False,
            ),
        ),
    )


def item(name: str, kind: str | None = None) -> Changed:
    return Changed(name=name, change_kind=kind, environment=None, keys=(), events=())


def walk_of(m: Any, *names: str) -> Any:
    return sysmap.walk(
        m,
        door="node",
        changed=[item(name) for name in names],
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=[],
        declaration_changed=False,
    )


def doc(x: Any) -> dict[str, Any]:
    text = x if isinstance(x, str) else sysmap.to_json(x)
    loaded: dict[str, Any] = json.loads(text)
    return loaded


def texts_in(value: Any) -> set[str]:
    """Every text anywhere in a JSON value: keys' values, list entries, and the parts of an id."""
    found: set[str] = set()
    if isinstance(value, str):
        found.add(value)
        if ":" in value:
            found.update(value.split(":", 1))
    elif isinstance(value, dict):
        for held in value.values():
            found |= texts_in(held)
    elif isinstance(value, list):
        for held in value:
            found |= texts_in(held)
    return found
