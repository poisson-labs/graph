"""The marker test of the system map: GR1.44, with what GR1.59 and GR1.60 say of the public form and
the receipt (no content leaves the customer's side).

In the shape of CS2.2's. A marked prompt, payload, absolute path and key
(`tests/fixtures/map/markers.json`, the change sets' four) are planted everywhere content can reach the module:

- in a declaration's values: as the system's name, a table's name, a scenario's id, a tool's name, an
  alias, and as the value of every key of a table (`kind`, `repo`, `version_from`, `paths`, `files`,
  `read`, `key`, `cited`, `names`, `unit`, `form`, `run`, `deploys`, `role`, each edge key, a `cites`
  entry, a `versions` entry);
- in span facts: as a service name, a namespace, a destination, a remote name and an operation, and
  (the two that are identifiers) as an environment, a trace id, a span id and a link;
- in run records: as the scenario and as tool names;
- in what is asked of a walk: as a changed item's name, environment and event, and as an unmatched
  path; and, where a name, a key or a word is asked for, as every argument;
- in what a reader of traces or a partner states to `merge`, and in a JSON text given to `from_json`.

No marker may appear in the text of any exception the module raises (with everything chained beneath
it), in the public form of any map or walk, in any receipt, in any log record at any level, or in
anything printed. In the full form a marker appears only where it was given as a name: where markers
were planted as names, in span facts and in run records, the full document with every name taken out
holds none. (A declaration's own paths, files, config key and citations are held by the full form as
they were given, and are dropped by the public form: GR1.59.)

Two things the public form keeps as given are left out of the search: a changed
item's change keys and its sightings' event ids. They are ids, and no marker is planted as a key.

A refusal may name a word of a closed list when the word is an identifier (GR1.62), so a marker that
is itself an identifier (the path, the key) is not planted as such a word; the prompt and the
payload, which are not identifiers, are.
"""

from __future__ import annotations

import copy
import json
import logging
from typing import Any

import pytest

from tests import helpers as h
from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

MARKERS = mh.read("markers.json")
PROMPT, PAYLOAD, PATH, KEY = MARKERS["prompt"], MARKERS["payload"], MARKERS["path"], MARKERS["key"]
ALL = (PROMPT, PAYLOAD, PATH, KEY)
IDS = ["prompt", "payload", "path", "key"]
SEARCHED = tuple(MARKERS["searched"])
NAMES = (PATH, KEY)  # identifiers: kept as names in the full form
NOT_IDENTIFIERS = (PROMPT, PAYLOAD)  # hashed wherever a name is made of them
GOOD = mh.read("bad/_good.toml")
T = "2026-11-12T11:00:00Z"
#: Where a name is written in a full document.
NAME_KEYS = {
    "id",
    "name",
    "names",
    "dependent",
    "dependency",
    "nodes",
    "node",
    "reached_from",
    "via",
    "serves",
    "waits_on",
    "dead_ends",
    "folded_into",
    "nearest",
    "cycles",
    "scenario",
    "system",
}


def absent(*emitted: Any) -> None:
    h.assert_absent(SEARCHED, *emitted)


def raised_text(error: BaseException | None) -> str:
    """Everything an exception shows, with what is chained beneath it."""
    parts: list[str] = []
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        parts += [str(error), repr(error), *(repr(a) for a in error.args)]
        error = error.__cause__ or error.__context__
    return "\n".join(parts)


def tried(attempt: Any) -> Any:
    """What an attempt gives, or `None` when the module refused it; either way with no marker in what was raised."""
    try:
        return attempt()
    except (*mh.invalid(), ValueError, TypeError) as error:
        absent(raised_text(error))
        return None


@pytest.fixture(autouse=True)
def _nothing_logged_or_printed(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> Any:
    caplog.set_level(logging.DEBUG)
    yield
    out, err = capfd.readouterr()
    absent(out, err, caplog.text, *(r.getMessage() for r in caplog.records))


def without_names(document: Any) -> Any:
    if isinstance(document, dict):
        return {k: without_names(v) for k, v in document.items() if k not in NAME_KEYS}
    if isinstance(document, list):
        return [without_names(v) for v in document]
    return document


def check_outputs(m: Any, *, as_names: bool) -> None:
    """A map that was made. Its public form, a public walk of it and a receipt hold no marker. With `as_names`, the
    markers were planted as names only, and the full documents with every name taken out hold none either."""
    mod = M()
    held = [n["name"] for n in mh.doc(m)["nodes"] if n["kind"] != "scenario"]
    w = mod.walk(
        m,
        door="changes",
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=(),
        declaration_changed=False,
        changed=[mh.changed_obj({"name": name, "change_kind": None}) for name in held[:8]],
    )
    public_map, public_walk = mod.public_map(m), mod.public_walk(w, m=m)
    absent(
        mod.to_json(public_map),
        mod.to_json(public_walk),
        mod.receipt(w, m=m),
        repr(public_map),
        repr(public_walk),
    )
    for marker in NOT_IDENTIFIERS:  # never a name: hashed where a name was made of it
        if as_names:
            h.assert_absent([SEARCHED[ALL.index(marker)]], mod.to_json(m), mod.to_json(w))
    if as_names:
        absent(json.dumps(without_names(mh.doc(m))), json.dumps(without_names(mh.doc(w))))


def test_the_markers_are_cs4_s_four_and_two_of_them_are_identifiers() -> None:
    assert len(ALL) == 4 == len(SEARCHED) and all(s in m for s, m in zip(SEARCHED, ALL))
    assert [ref.is_identifier(m) for m in ALL] == [False, False, True, True]
    assert not any(ref.is_plain(m) for m in ALL) and PATH.startswith("/")
    with pytest.raises(AssertionError):
        absent(f"a refusal that shows {KEY}")
    with pytest.raises(AssertionError):
        absent(raised_text(ValueError(f"bad value {PROMPT}")))


# --- a declaration's values --------------------------------------------------------------------------------------


def args(edit: Any = None, *, system: str = "shop", scenarios: Any = ()) -> dict[str, Any]:
    decl = copy.deepcopy(GOOD)
    if edit is not None:
        edit(decl["depends"])
    decl["system"]["name"] = system
    decl["scenarios"] = [{"id": s} for s in scenarios]
    return mh.args_of(decl, granted=["shop", "api"])


#: Keys whose value is a word of a closed list: a refusal may name such a word when it is an identifier (GR1.62).
WORD_KEYS = ["kind", "form", "run", "deploys", "role", "read"]
VALUE_KEYS = ["repo", "version_from", "unit", "key", "core"]
LIST_KEYS = [
    "paths",
    "files",
    "cited",
    "names",
    "tools",
    "calls",
    "reads",
    "consumes",
    "publishes",
    "writes",
    "serves",
    "uses",
    "uses_release",
]
PLANTED = [(key, marker) for key in VALUE_KEYS + LIST_KEYS for marker in ALL] + [
    (key, marker) for key in WORD_KEYS for marker in NOT_IDENTIFIERS
]


def may_carry(table: str, key: str) -> bool:
    """Whether a table of this kind may have the key at all. One it may not have is refused for the key, whatever its value."""
    return ref.KEYS[key][ref.TABLE_KINDS.index(GOOD["depends"][table]["kind"])] != "-"


PLANTED_IN = [
    (table, key, marker)
    for table in ("shop", "api", "lib", "notes", "llm", "events")
    for key, marker in PLANTED
    if may_carry(table, key)
]


@pytest.mark.parametrize(
    "table,key,marker",
    PLANTED_IN,
    ids=[f"{table}-{key}-{IDS[ALL.index(marker)]}" for table, key, marker in PLANTED_IN],
)
def test_gr1_44_a_marker_as_the_value_of_any_key_of_a_table_is_in_no_refusal_and_in_nothing_that_leaves(
    table: str, key: str, marker: str
) -> None:
    def edit(d: dict[str, Any]) -> None:
        d[table][key] = [marker] if key in LIST_KEYS else marker
        if key in ("files", "read", "key"):
            d[table].setdefault("files", ["config/x.toml"])
            d[table].setdefault("read", "hash")
            d[table]["version_from"] = "setup"

    try:
        ref.from_setup(**args(edit))
        loads = True
    except ref.Refused:
        loads = False
    m = tried(lambda: M().from_setup(**args(edit)))
    assert (
        m is not None
    ) is loads  # refused for the value, or loaded with it: as the reference says
    if m is not None:
        check_outputs(m, as_names=False)


def sub_table_edits(marker: str) -> list[Any]:
    edits = [
        lambda d: d["api"].__setitem__("cites", {marker: {"dependency": ["api:app.py:10"]}}),
        lambda d: d["api"].__setitem__("cites", {"lookup": {"dependent": [marker]}}),
        lambda d: d["api"].__setitem__("cites", {"lookup": {"dependency": [f"api:{marker}:3"]}}),
        lambda d: d["api"].__setitem__(
            "cites", {"lookup": {"dependency": ["api:app.py:10"], marker: True}}
        ),
        lambda d: d["api"].__setitem__("versions", {"config": {"from": marker}}),
        lambda d: d["api"].__setitem__(
            "versions", {"config": {"from": "setup", "files": [marker], "read": "hash"}}
        ),
        lambda d: d["api"].__setitem__(
            "versions",
            {
                "config": {
                    "from": "setup",
                    "files": ["config/api.toml"],
                    "read": "hash",
                    "key": marker,
                }
            },
        ),
        lambda d: d["api"].__setitem__("versions", {"config": {"from": "configs", marker: marker}}),
        lambda d: d.__setitem__(marker, d.pop("docs")),
        lambda d: d["api"].__setitem__(marker, "a value"),
        lambda d: d["api"].__setitem__("cited", [f"{marker}:app.py:10"]),
        lambda d: d["api"].__setitem__("cited", [f"api:app.py:{marker}"]),
        lambda d: d["api"].__setitem__("cited", [f"api:src/{marker}:10"]),
        lambda d: d["api"].__setitem__("version", marker),
        lambda d: d["api"].__setitem__("commit", marker),
        lambda d: d["api"].__setitem__("tools", {marker: marker}),
        lambda d: d["api"].__setitem__("cites", marker),
        lambda d: d["api"].__setitem__("versions", [marker]),
        lambda d: d.__setitem__("docs", marker),
    ]
    if marker in NOT_IDENTIFIERS:  # words of closed lists
        edits += [
            lambda d: d["api"].__setitem__("versions", {marker: {"from": "setup"}}),
            lambda d: d["api"].__setitem__(
                "versions",
                {"config": {"from": "setup", "files": ["config/api.toml"], "read": marker}},
            ),
            lambda d: d["api"].__setitem__(
                "versions", {"config": {"from": "configs", "run": marker}}
            ),
        ]
    return edits


@pytest.mark.parametrize("marker", ALL, ids=IDS)
def test_gr1_44_a_marker_in_a_sub_table_in_a_citation_or_as_a_table_s_name_is_in_no_refusal(
    marker: str,
) -> None:
    for edit in sub_table_edits(marker):
        m = tried(lambda edit=edit: M().from_setup(**args(edit)))
        if m is not None:
            check_outputs(m, as_names=False)


def test_gr1_44_markers_as_the_system_s_name_scenario_ids_tool_names_and_aliases_are_hashed_or_kept_as_names_only() -> (
    None
):
    mod = M()

    def edit(d: dict[str, Any]) -> None:
        d["the-agent"] = d.pop("shop")
        d["api"]["tools"] = ["lookup", *ALL]
        d["api"]["names"] = list(NAMES)

    m = mod.from_setup(**args(edit, system=PROMPT, scenarios=ALL))
    full = mod.to_json(m)
    assert all(
        marker in full for marker in NAMES
    )  # where it was given as a name, the full form holds it
    assert mh.doc(m)["counts"]["hashed_names"] == 5  # the system, two scenarios, two tools
    check_outputs(m, as_names=True)
    for system in ALL:
        made = mod.from_setup(
            **args(lambda d: d.__setitem__("the-agent", d.pop("shop")), system=system)
        )
        check_outputs(made, as_names=True)


# --- span facts and run records -------------------------------------------------------------------------------------


def test_gr1_44_markers_in_span_facts_and_run_records_are_in_nothing_that_leaves_and_in_the_full_form_only_as_names() -> (
    None
):
    mod = M()
    m = mh.mod_map("platform", layer=False)
    spans = [mh.span("root", "support-flow", kind="SERVER")]
    for i, marker in enumerate(ALL):
        spans += [
            mh.span(f"svc{i}", marker, parent="root", kind="SERVER"),  # as a service name
            mh.span(
                f"ns{i}", "api", namespace=marker, parent="root", kind="SERVER"
            ),  # as a namespace
            mh.span(
                f"dst{i}",
                "tools-svc",
                trace=f"d{i}",
                kind="PRODUCER",
                operation="send",
                destination=marker,
            ),  # as a destination
            mh.span(
                f"rem{i}", "rates", trace=f"r{i}", kind="CLIENT", remote=marker + ".remote"
            ),  # as a remote name
            mh.span(
                f"op{i}",
                "rates",
                trace=f"o{i}",
                kind="CONSUMER",
                operation=marker,
                destination="refund-events",
            ),  # as an operation
        ]
    for i, marker in enumerate(NAMES):
        spans += [
            mh.span(f"env{i}", "rates", trace=f"e{i}", environment=marker),  # as an environment
            mh.span(marker, "rates", trace=marker),  # as a span id and a trace id
            mh.span(
                f"link{i}",
                "ledger-worker",
                trace=f"l{i}",
                kind="CONSUMER",
                operation="process",
                links=[[marker, marker]],
            ),
        ]
    for origin, source in (("trace", "trace"), ("partner", "hub")):
        m = mod.edges_from_spans(
            m, spans=[mh.span_obj(s) for s in spans], origin=origin, source=source
        )
    runs = [
        mod.run_reach(m, scenario=marker, at=mh.at(T), tools=[*ALL, "refund_quote"])
        for marker in ALL
    ]
    runs += [mod.run_reach(m, scenario="refund", at=mh.at(T), tools=list(ALL))]
    m = mod.layer(m, runs=runs, observes=("tool",))
    d = mh.doc(m)
    assert (
        d["counts"]["new_nodes"] >= 16
        and d["counts"]["hashed_names"] >= 6
        and d["counts"]["unlisted_rows"] == 4
    )
    assert all(marker in mod.to_json(m) for marker in NAMES)
    check_outputs(m, as_names=True)
    stale = mod.mark_stale(
        m,
        touched={KEY: [(KEY, mh.at(T))], "platform": [(PAYLOAD, mh.at(T))]},
        changed_at={f"service:{KEY}": mh.at(T), KEY: mh.at(T)},
    )
    check_outputs(stale, as_names=True)


# --- what is asked of a walk ---------------------------------------------------------------------------------------------


def test_gr1_44_markers_in_what_is_asked_of_a_walk_are_in_no_public_walk_and_no_receipt() -> None:
    mod = M()
    m = mh.mod_map("platform")
    changed = [
        mh.changed_obj(
            {
                "name": marker,
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000aa"],
                "events": [PATH, KEY],
            }
        )
        for marker in NAMES
    ]
    changed += [
        mh.changed_obj(
            {
                "name": "rates",
                "change_kind": "code_deploy",
                "environment": KEY,
                "keys": ["00000000000000bb"],
            }
        ),
        mh.changed_obj(
            {
                "name": "orders",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000cc"],
            }
        ),
    ]
    w = mod.walk(
        m,
        door="paths",
        changed=changed,
        min_runs=30,
        core_changed_at=None,
        change_set=None,
        declaration_changed=True,
        unmatched_paths=[f"platform:{PATH}", f"{KEY}:{PATH}", f"platform:docs/{KEY}.md"],
    )
    full = mod.to_json(w)
    assert PATH in full and KEY in full and mh.doc(w)["input"]["unmatched_count"] == 3
    public = mh.doc(mod.public_walk(w, m=m))
    assert "unmatched_paths" not in public["input"] and public["input"]["unmatched_count"] == 3
    public["input"]["items"] = [
        {**i, "events": []} for i in public["input"]["items"]
    ]  # event ids are kept as given
    absent(json.dumps(public), mod.receipt(w, m=m))
    assert list(mod.nearest(m, name=PATH)) == ref.nearest(mh.doc(m), name=PATH)


@pytest.mark.parametrize("marker", NOT_IDENTIFIERS, ids=IDS[:2])
def test_gr1_44_a_marker_that_is_not_an_identifier_is_shown_by_no_refusal_wherever_a_name_a_key_or_a_word_is_asked_for(
    marker: str,
) -> None:
    mod = M()
    m = mh.mod_map("platform")
    w = mh.mod_walk(
        m, {"door": "changes", "items": [{"name": "rates", "change_kind": "code_deploy"}]}
    )
    d, x = mh.doc(m), mh.doc(w)

    def ok(**over: Any) -> dict[str, Any]:
        return {
            "door": "changes",
            "changed": [],
            "min_runs": 30,
            "core_changed_at": None,
            "change_set": None,
            "unmatched_paths": (),
            "declaration_changed": False,
            **over,
        }

    def sealed(document: dict[str, Any]) -> str:
        return ref.text_of(ref.seal(copy.deepcopy(document)))

    refusals = [
        lambda: mh.changed_obj({"name": marker, "change_kind": "code_deploy"}),
        lambda: mh.changed_obj({"name": "rates", "change_kind": marker}),
        lambda: mh.changed_obj(
            {"name": "rates", "change_kind": "code_deploy", "environment": marker}
        ),
        lambda: mh.changed_obj({"name": "rates", "change_kind": "code_deploy", "keys": [marker]}),
        lambda: mh.changed_obj({"name": "rates", "change_kind": "code_deploy", "events": [marker]}),
        lambda: mod.walk(m, **ok(door=marker)),
        lambda: mod.walk(m, **ok(change_set=marker)),
        lambda: mod.walk(m, **ok(min_runs=marker)),
        lambda: mod.walk(m, **ok(core_changed_at=marker)),
        lambda: mod.edges_from_spans(m, spans=[], origin=marker, source="trace"),
        lambda: mod.edges_from_spans(m, spans=[], origin="trace", source=marker),
        lambda: mod.layer(m, runs=[], observes=(marker,)),
        lambda: mod.from_setup(**{**mh.setup_args("platform"), "environment": marker}),
        lambda: mod.from_setup(
            **{**mh.setup_args("platform"), "granted": [marker], "as_of": marker}
        ),
        lambda: mod.changed_from_node(m, name="rates", change_kind=marker),
        lambda: mod.run_reach(m, scenario="refund", at=marker, tools=[marker]),
        lambda: mod.merge(
            m,
            edges=[mh.edge_obj(mh.seen_edge("service:rates", f"service:{marker}", "calls"))],
            nodes=[],
        ),
        lambda: mod.merge(
            m,
            edges=[
                mh.edge_obj(
                    {**mh.seen_edge("service:rates", "service:orders", "calls"), "relation": marker}
                )
            ],
            nodes=[],
        ),
        lambda: mod.merge(
            m,
            edges=[
                mh.edge_obj(mh.seen_edge("service:rates", "service:orders", "calls", source=marker))
            ],
            nodes=[],
        ),
        lambda: mod.merge(
            m,
            edges=[
                mh.edge_obj(mh.seen_edge("service:rates", "service:orders", "calls", origin=marker))
            ],
            nodes=[],
        ),
        lambda: mod.merge(m, edges=[], nodes=[mh.node_obj(mh.seen_node("service", marker))]),
        lambda: mod.merge(m, edges=[], nodes=[mh.node_obj(mh.seen_node(marker, "x"))]),
        lambda: mod.from_json(marker),
        lambda: mod.from_json(mod.to_json(m).replace('"full"', json.dumps(marker), 1)),
        lambda: mod.from_json(sealed({**d, "form": marker})),
        lambda: mod.from_json(sealed({**d, "schema": marker})),
        lambda: mod.from_json(sealed({**d, "environment": marker})),
        lambda: mod.from_json(
            sealed({**x, "scenarios": [{**s, "outcome": marker} for s in x["scenarios"]]})
        ),
        lambda: mod.from_json(
            sealed({**x, "scenarios": [{**s, "reason": marker} for s in x["scenarios"]]})
        ),
        lambda: mod.from_json(
            sealed({**x, "changed": [{**c, "status": marker} for c in x["changed"]]})
        ),
        lambda: mod.from_json(sealed({**d, "nodes": [{**n, "kind": marker} for n in d["nodes"]]})),
        lambda: mod.from_json(
            sealed({**d, "edges": [{**e, "relation": marker} for e in d["edges"]]})
        ),
        lambda: mod.from_json(
            sealed(
                {
                    **d,
                    "edges": [
                        {**e, "origins": [{**o, "origin": marker} for o in e["origins"]]}
                        for e in d["edges"]
                    ],
                }
            )
        ),
        lambda: mod.check_pair(
            m,
            walk=type(w)(
                **{**{f: getattr(w, f) for f in mh.SURFACE["fields"]["Walk"]}, "map": marker}
            ),
        ),
        lambda: mod.missing(m, measured=[marker]),
        lambda: mod.public_walk(w, m=marker),
        lambda: mod.receipt(marker, m=m),
    ]
    for attempt in refusals:
        with pytest.raises((*mh.invalid(), ValueError, TypeError)) as refused:
            attempt()
        absent(raised_text(refused.value))
    may_be_accepted = [  # content that is held or hashed today; were one refused, its refusal is searched too
        lambda: mh.touch_obj(
            {"repo": marker, "paths": [marker], "renamed_from": [marker], "whole": False}
        ),
        lambda: mh.span_obj(
            mh.span(marker, "rates", trace=marker, kind=marker, environment=marker)
        ),
        lambda: mod.walk(m, **ok(unmatched_paths=[marker])),
        lambda: mod.changed_from_paths(m, touches=[], services=[marker]),
        lambda: mod.from_json(sealed({**d, marker: marker})) and None,
    ]
    for attempt in may_be_accepted:
        tried(attempt)


@pytest.mark.parametrize("marker", NAMES, ids=IDS[2:])
def test_gr1_44_a_refusal_never_shows_a_name_that_does_not_meet_the_name_rule(marker: str) -> None:
    mod = M()
    m = mh.mod_map("platform")
    w = mh.mod_walk(
        m,
        {
            "door": "changes",
            "items": [
                {"name": marker, "change_kind": "code_deploy"},
                {"name": "rates", "change_kind": "code_deploy"},
            ],
        },
    )
    other = mh.mod_map("demo")
    attempts = [
        lambda: mod.check_pair(other, walk=w),  # a walk that carries the marker as a changed name
        lambda: mod.public_walk(w, m=other),
        lambda: mod.receipt(w, m=other),
        lambda: mod.merge(
            m,
            edges=[mh.edge_obj(mh.seen_edge("service:rates", f"service:{marker}", "calls"))],
            nodes=[],
        ),  # an end that is no node
        lambda: mod.merge(
            m,
            edges=[
                mh.edge_obj(mh.seen_edge(f"channel:{marker}", "channel:refund-events", "consumes"))
            ],
            nodes=[mh.node_obj(mh.seen_node("channel", marker))],
        ),  # a pair the table does not allow
        lambda: mod.merge(
            m,
            edges=[],
            nodes=[mh.node_obj({**mh.seen_node("service", marker), "origins": ["declared"]})],
        ),
        lambda: mod.from_setup(
            **mh.args_of({"system": {"name": "shop"}, "depends": {marker: {"kind": "service"}}})
        ),
        lambda: mod.from_setup(
            **mh.args_of(
                {
                    "system": {"name": marker},
                    "depends": {"one": {"kind": "agent"}, "two": {"kind": "agent"}},
                }
            )
        ),
        lambda: mod.from_setup(
            **mh.args_of(
                {
                    "system": {"name": "shop"},
                    "depends": {
                        "shop": {
                            "kind": "agent",
                            "repo": marker,
                            "version_from": marker,
                            "cited": [marker],
                            marker: marker,
                        }
                    },
                }
            )
        ),
        lambda: mod.from_json(mod.to_json(w)[:-1]),
        lambda: mod.from_json(mod.to_json(w).replace(marker, marker + "x", 1)),
    ]
    for attempt in attempts:
        with pytest.raises((*mh.invalid(), ValueError, TypeError)) as refused:
            attempt()
        absent(raised_text(refused.value))
