"""Generated changes for the property tests of CS1.13, CS1.14, CS1.36, CS1.39 and CS1.45.

The generated changes must include three cases, or the properties hold trivially: changes that
share three of the four key fields and differ in the fourth, sightings that tie on time, and a
`before` of `None` on one side only. `reported()` draws every field from a pool of two or three
values, so all three happen in most generated lists, and `tests/test_cs1_join.py` adds each as an
explicit example as well.

Nothing here touches `poisson_graph` until a test draws from a strategy.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from hypothesis import strategies as st

import poisson_graph as pu
from tests import helpers as h

KEY_FIELDS = ("environment", "service", "kind", "after")
KINDS = sorted(h.ALL_KINDS)
PRECISIONS = ("exact", "minute", "approximate")
PRINTABLE = "".join(chr(c) for c in range(0x21, 0x7F))

#: A marker no identifier can hold (it has spaces), so finding it anywhere means content leaked.
PROMPT_MARKER = "MARKED PROMPT 7c1e you are a refunds agent"

SCOPES = [(1.0, None), (1.0, False), (0.5, True), (0.25, False), (0.1, None)]


def identifiers(max_size: int = 24) -> st.SearchStrategy[str]:
    return st.text(alphabet=PRINTABLE, min_size=1, max_size=max_size)


# --- wide: any valid change, for the key and the JSON round trip -------------------------------


def key_fields() -> st.SearchStrategy[dict[str, str]]:
    return st.fixed_dictionaries(
        {
            "environment": identifiers(),
            "service": identifiers(),
            "kind": st.sampled_from(KINDS),
            "after": identifiers(),
        }
    )


def json_values() -> st.SearchStrategy[Any]:
    leaves = (
        st.none()
        | st.booleans()
        | st.integers()
        | st.floats(allow_nan=False, allow_infinity=False)
        | st.text(max_size=12)
    )
    return st.recursive(
        leaves,
        lambda inner: (
            st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=6), inner, max_size=3)
        ),
        max_leaves=8,
    )


def details() -> st.SearchStrategy[dict[str, Any]]:
    return st.dictionaries(st.text(max_size=6), json_values(), max_size=3)


def marked_details() -> st.SearchStrategy[dict[str, Any]]:
    """A detail mapping with the marker at every leaf, and sometimes as a key, at any depth."""
    leaf = st.just(PROMPT_MARKER) | st.text(max_size=6).map(lambda s: f"{s}{PROMPT_MARKER}{s}")
    keys = (
        st.text(max_size=6)
        | st.just(PROMPT_MARKER)
        | st.text(max_size=3).map(lambda s: f"{s} {PROMPT_MARKER}")
    )
    tree = st.recursive(
        leaf,
        lambda inner: (
            st.lists(inner, min_size=1, max_size=3)
            | st.dictionaries(keys, inner, min_size=1, max_size=3)
        ),
        max_leaves=6,
    )
    return st.dictionaries(keys, tree, min_size=1, max_size=3)


def evidences() -> st.SearchStrategy[Any]:
    return st.builds(
        lambda word, d: pu.Evidence(word=word, detail=d),
        identifiers(12),
        details(),
    )


def utc_times() -> st.SearchStrategy[datetime]:
    return st.datetimes(
        min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.just(UTC)
    )


def rest_of_a_change() -> st.SearchStrategy[dict[str, Any]]:
    """Everything about a change that its key must not depend on."""
    return st.fixed_dictionaries(
        {
            "before": st.none() | identifiers(),
            "scope": st.sampled_from(SCOPES),
            "pin_before": st.booleans(),
            "pin_after": st.booleans(),
            "source": identifiers(12),
            "id": identifiers(12),
            "when": utc_times(),
            "precision": st.sampled_from(PRECISIONS),
            "evidence": st.none() | evidences(),
        }
    )


def build(parts: dict[str, str], rest: dict[str, Any]) -> Any:
    """One valid single-sighting change from the four key fields and the rest."""
    before = rest["before"]
    if before == parts["after"]:
        before = None
    sides = set()
    if rest["pin_after"]:
        sides.add("after")
    if rest["pin_before"] and before is not None:
        sides.add("before")
    fraction, random = rest["scope"]
    return pu.Change(
        service=parts["service"],
        kind=parts["kind"],
        environment=parts["environment"],
        before=before,
        after=parts["after"],
        scope=pu.Scope(fraction=fraction, random=random),
        pinnable=frozenset(sides),
        sightings=(
            pu.Sighting(
                source=rest["source"],
                id=rest["id"],
                effective_at=rest["when"],
                precision=rest["precision"],
                evidence=rest["evidence"],
            ),
        ),
    )


def any_change() -> st.SearchStrategy[Any]:
    return st.builds(build, key_fields(), rest_of_a_change())


# --- narrow: reports that collide, for join ---------------------------------------------------

POOL = {
    "environment": ["production", "staging"],
    "service": ["pricing", "search"],
    "kind": ["prompt", "config"],
    "after": ["h1", "h2"],
}
BEFORES = [None, "h0", "h9"]
SOURCES = ["git", "hub", "otel"]
IDS = ["e1", "e2"]
#: Two of the four are the same instant, so sightings tie on time.
TIMES = [
    h.T0,
    h.T0 + timedelta(minutes=1),
    h.T0 + timedelta(minutes=1),
    h.T0 + timedelta(seconds=90),
]

#: What a source says about an event is fixed per (source, id): two copies of one sighting may
#: differ in time and precision, never in evidence alone. Which copy is kept when they differ in
#: evidence only has its own tests in tests/test_cs1_join.py
#: (`test_cs1_32_*evidence*`); the generated lists leave that case to them.
JUDGED = {
    ("hub", "e1"): ("Stable", {"checks": 3}),
    ("hub", "e2"): (
        "Failing",
        {"findings": [{"rule": "latency", "p95": 1.5}], "note": PROMPT_MARKER},
    ),
}


def judgement(source: str, id: str) -> Any:
    if (source, id) not in JUDGED:
        return None
    word, detail = JUDGED[(source, id)]
    return pu.Evidence(word=word, detail=detail)


def pooled_sighting(source: str, id: str, when: datetime, precision: str) -> Any:
    return pu.Sighting(
        source=source, id=id, effective_at=when, precision=precision, evidence=judgement(source, id)
    )


def report(
    environment: str,
    service: str,
    kind: str,
    after: str,
    before: str | None,
    scope: tuple[float, bool | None],
    pin_before: bool,
    pin_after: bool,
    source: str,
    id: str,
    when: datetime,
    precision: str,
) -> Any:
    sides = set()
    if pin_after:
        sides.add("after")
    if pin_before and before is not None:
        sides.add("before")
    return pu.Change(
        service=service,
        kind=kind,
        environment=environment,
        before=before,
        after=after,
        scope=pu.Scope(fraction=scope[0], random=scope[1]),
        pinnable=frozenset(sides),
        sightings=(pooled_sighting(source, id, when, precision),),
    )


def reported() -> st.SearchStrategy[Any]:
    """One source's report of one change, drawn from the small pools."""
    return st.builds(
        report,
        st.sampled_from(POOL["environment"]),
        st.sampled_from(POOL["service"]),
        st.sampled_from(POOL["kind"]),
        st.sampled_from(POOL["after"]),
        st.sampled_from(BEFORES),
        st.sampled_from(SCOPES[:4]),
        st.booleans(),
        st.booleans(),
        st.sampled_from(SOURCES),
        st.sampled_from(IDS),
        st.sampled_from(TIMES),
        st.sampled_from(PRECISIONS),
    )


def reports(max_size: int = 8) -> st.SearchStrategy[list[Any]]:
    return st.lists(reported(), max_size=max_size)


def distinct_sightings() -> st.SearchStrategy[list[Any]]:
    """One to six sightings, no two sharing both source and id, with ties on time."""
    return st.lists(
        st.tuples(
            st.sampled_from(SOURCES),
            st.sampled_from(IDS),
            st.sampled_from(TIMES),
            st.sampled_from(PRECISIONS),
        ),
        min_size=1,
        max_size=6,
        unique_by=lambda t: (t[0], t[1]),
    ).map(lambda rows: [pooled_sighting(*row) for row in rows])


# --- the three cases that must be among the generated changes ---------------------------------


def differing_in_one_key_field() -> list[list[Any]]:
    """For each of the four key fields: two reports alike in the other three."""
    base = dict(
        environment="production",
        service="pricing",
        kind="prompt",
        after="h1",
        before="h0",
        scope=(1.0, None),
        pin_before=True,
        pin_after=True,
        source="git",
        id="e1",
        when=h.T0,
        precision="exact",
    )
    pairs = []
    for field in KEY_FIELDS:
        other = dict(base)
        other[field] = POOL[field][1]
        pairs.append([report(**base), report(**other)])
    return pairs


def tying_on_time() -> list[Any]:
    base = dict(
        environment="production",
        service="pricing",
        kind="prompt",
        after="h1",
        before="h0",
        scope=(1.0, None),
        pin_before=False,
        pin_after=True,
        when=h.T0,
        precision="minute",
    )
    return [
        report(**base, source="hub", id="e2"),
        report(**base, source="git", id="e1"),
        report(**base, source="hub", id="e1"),
        report(**{**base, "after": "h2"}, source="git", id="e1"),
    ]


def before_known_to_one_side_only() -> list[Any]:
    base = dict(
        environment="production",
        service="pricing",
        kind="prompt",
        after="h1",
        scope=(1.0, None),
        pin_after=True,
        when=h.T0,
        precision="exact",
    )
    return [
        report(**base, before=None, pin_before=False, source="otel", id="e1"),
        report(**base, before="h0", pin_before=True, source="git", id="e1"),
    ]
