"""The graph export: GR1.38 to GR1.43 and GR1.59 to GR1.62.

Two documents, the map and the walk, and a receipt. `demo/map.json` and `demo/walk-change-set.json`
are the demo's map and its change-set walk with their real ids; `public/*.json` are the public form and the
receipt of each example, and `public/planted.json` names a URL, a host name and an absolute path
to plant as names.

The id of a document the module writes is checked by the test's own SHA-256 of the text
(`mh.own_id`). A document is changed for a test by reading it as JSON, changing it, and writing it
again by the byte rules with the id of the new text (`sealed`), so that a refusal is the reader's
and not a wrong id's. `sealed` takes that id from the reference (`ref.seal`): it builds what a
reader is given, and no assertion compares an id with it.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import timedelta
from typing import Any

import pytest

import poisson_graph as pu
from tests import map_helpers as mh
from tests import map_reference as ref
from tests.map_helpers import M

K = mh.SURFACE["keys"]
PLANTED = mh.read("public/planted.json")
HEX = set("0123456789abcdef")


def sealed(document: dict[str, Any]) -> str:
    """A document written by the byte rules, with the id of its own text."""
    return ref.text_of(ref.seal(copy.deepcopy(document)))


def lab_walk_case() -> dict[str, Any]:
    return {
        "door": "changes",
        "change_set": "c41f0a2e9b7d3355",
        "items": [
            {
                "name": "side",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c2"],
                "events": ["e2"],
            },
            {
                "name": "gpt-x",
                "change_kind": "model",
                "environment": "production",
                "keys": ["00000000000000c4"],
            },
            {
                "name": "nope",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c5"],
            },
            {
                "name": "libc",
                "change_kind": "code_deploy",
                "environment": "production",
                "keys": ["00000000000000c6"],
            },
        ],
    }


def rich() -> tuple[Any, Any]:
    """A map and a walk in which every list holds something: the small `lab` example, with a trace origin and a stale edge."""
    mod = M()
    m = mh.mod_map("lab")
    m = mod.merge(
        m,
        edges=[
            mh.edge_obj(
                mh.seen_edge("agent:lab", "service:front", "calls", count=3, by_caller=True)
            ),
            mh.edge_obj(
                mh.seen_edge(
                    "service:front", "service:back", "calls", origin="partner", source="hub"
                )
            ),
        ],
        nodes=[],
    )
    m = mod.layer(m, runs=[mod.run_reach(m, **r) for r in mh.runs_of("lab")], observes=("tool",))
    m = mod.mark_stale(
        m, touched={"mono": [("services/ping.py", mh.at("2026-11-12T10:30:00Z"))]}, changed_at={}
    )
    return m, mh.mod_walk(m, lab_walk_case())


def documents() -> dict[str, Any]:
    mod = M()
    m, w = rich()
    demo = mh.mod_map("demo")
    return {
        "map": m,
        "walk": w,
        "public-map": mod.public_map(m),
        "public-walk": mod.public_walk(w, m=m),
        "demo-map": demo,
        "platform-map": mh.mod_map("platform"),
        "empty-map": mod.from_setup(**mh.setup_args("demo")),
        "empty-walk": mh.mod_walk(demo, {"door": "changes", "items": []}),
    }


NAMES = [
    "map",
    "walk",
    "public-map",
    "public-walk",
    "demo-map",
    "platform-map",
    "empty-map",
    "empty-walk",
]


# --- GR1.39: the bytes -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_gr1_39_to_json_writes_one_line_by_the_byte_rules_with_schema_first_and_id_second(
    name: str,
) -> None:
    mod = M()
    x = documents()[name]
    text = mod.to_json(x)
    assert isinstance(text, str) and "\n" not in text and text == text.strip() and text.isascii()
    assert text == json.dumps(
        json.loads(text), ensure_ascii=True, allow_nan=False
    )  # Python's default separators, nothing else
    schema = mod.WALK_FORMAT if "walk" in name else mod.MAP_FORMAT
    assert text.startswith(f'{{"schema": "{schema}", "id": "')
    written = text[len(f'{{"schema": "{schema}", "id": "') :][:16]
    assert set(written) <= HEX and text[len(f'{{"schema": "{schema}", "id": "') + 16 :].startswith(
        '", '
    )
    assert (
        mod.to_json(x) == text == mod.to_json(documents()[name])
    )  # the same value always gives the same bytes


def in_order(values: list[Any], key: Any = None) -> bool:
    return values == sorted(values, key=key)


def none_first(value: Any) -> tuple[bool, str]:
    return (value is not None, value or "")


@pytest.mark.parametrize("name", ["map", "public-map", "demo-map", "platform-map", "empty-map"])
def test_gr1_39_a_map_s_keys_and_lists_are_in_the_documented_order(name: str) -> None:
    mod = M()
    d, public = mh.doc(documents()[name]), name.startswith("public")
    absent = K["public_absent"] if public else {"node": [], "version": [], "origin": []}
    assert list(d) == K["map"]
    assert d["observes"] == [k for k in mod.NODE_KINDS if k in d["observes"]]
    assert in_order([n["id"] for n in d["nodes"]]) and in_order(
        [(e["dependent"], e["dependency"], e["relation"]) for e in d["edges"]]
    )
    assert (
        in_order([r["scenario"] for r in d["scenarios"]])
        and list(d["counts"]) == mh.SURFACE["fields"]["Counts"]
    )
    for n in d["nodes"]:
        assert list(n) == [k for k in K["node"] if k not in absent["node"]]
        assert (
            in_order(n["names"])
            and in_order(n["origins"])
            and in_order([v["change_kind"] for v in n["versions"]])
        )
        assert public or in_order(n["paths"])
        for v in n["versions"]:
            assert list(v) == [k for k in K["version"] if k not in absent["version"]] and (
                public or in_order(v["files"])
            )
    for e in d["edges"]:
        assert list(e) == K["edge"] and in_order([(o["origin"], o["source"]) for o in e["origins"]])
        for o in e["origins"]:
            assert list(o) == [k for k in K["origin"] if k not in absent["origin"]]
            if not public:
                assert all(list(c) == K["cited"] for c in o["cited"]) and in_order(
                    [(c["end"], c["at"]) for c in o["cited"]]
                )
    for r in d["scenarios"]:
        assert list(r) == K["row"] and all(
            list(x) == K["reach"] and in_order(x["nodes"]) for x in r["reaches"]
        )
        assert in_order([x["nodes"] for x in r["reaches"]])


@pytest.mark.parametrize("name", ["walk", "public-walk", "empty-walk"])
def test_gr1_39_a_walk_s_keys_and_lists_are_in_the_documented_order(name: str) -> None:
    w, public = mh.doc(documents()[name]), name.startswith("public")
    assert list(w) == K["walk"]
    assert list(w["input"]) == [k for k in K["input"] if not (public and k == "unmatched_paths")]
    assert in_order([(i["name"], none_first(i["change_kind"])) for i in w["input"]["items"]])
    assert all(in_order(i["keys"]) and in_order(i["events"]) for i in w["input"]["items"])
    assert in_order([(c["node"], none_first(c["change_kind"])) for c in w["changed"]]) and all(
        in_order(c["keys"]) and in_order(c["folded_into"]) for c in w["changed"]
    )
    assert in_order([d["node"] for d in w["downstream"]]) and all(
        in_order(d["reached_from"]) and in_order(d["via"]) for d in w["downstream"]
    )
    assert in_order([(p["dependent"], p["dependency"], p["relation"]) for p in w["path"]]) and all(
        in_order(p["serves"]) for p in w["path"]
    )
    assert (
        in_order([(c["node"], c["how"]) for c in w["core"]])
        and in_order([p["node"] for p in w["pending"]])
        and all(in_order(p["waits_on"]) for p in w["pending"])
    )
    assert (
        in_order(w["dead_ends"])
        and in_order([s["scenario"] for s in w["scenarios"]])
        and all(in_order([p["node"] for p in s["per_change"]]) for s in w["scenarios"])
    )
    assert (
        in_order([(n["name"], none_first(n["change_kind"])) for n in w["not_on_map"]])
        and all(in_order(c) for c in w["cycles"])
        and in_order([c[0] for c in w["cycles"]])
    )


def test_gr1_39_a_time_is_written_in_utc_with_a_z_and_a_fraction_only_when_it_is_not_zero() -> None:
    mod, m = M(), mh.mod_map("demo", layer=False)
    base = mh.at("2026-11-12T11:00:00Z")
    runs = [
        mod.run_reach(
            m, scenario="refund_request", at=base + timedelta(microseconds=250000), tools=[]
        ),
        mod.run_reach(m, scenario="refund_request", at=base + timedelta(seconds=90), tools=[]),
        mod.run_reach(m, scenario="flight_cancellation", at=base, tools=[]),
    ]
    rows = {
        r["scenario"]: (r["since"], r["last_at"])
        for r in mh.doc(mod.layer(m, runs=runs, observes=("tool",)))["scenarios"]
    }
    assert rows == {
        "refund_request": ("2026-11-12T11:00:00.250000Z", "2026-11-12T11:01:30Z"),
        "flight_cancellation": ("2026-11-12T11:00:00Z", "2026-11-12T11:00:00Z"),
    }
    assert mh.doc(m)["edges"][0]["origins"][0]["as_of"] == "2026-11-12T10:00:00Z"


@pytest.mark.parametrize("name", NAMES)
def test_gr1_39_from_json_of_to_json_is_the_same_object(name: str) -> None:
    mod = M()
    x = documents()[name]
    back = mod.from_json(mod.to_json(x))
    assert back == x and type(back) is type(x) and hash(back) == hash(x) and back.id == x.id
    assert mod.to_json(back) == mod.to_json(x)


def test_gr1_39_from_json_reads_the_fixtures_and_writes_them_back_byte_for_byte() -> None:
    mod = M()
    for name in (
        "demo/map.json",
        "demo/walk-change-set.json",
        "public/demo-map.json",
        "public/demo-walk.json",
    ):
        text = (mh.FIX / name).read_text()
        assert mod.to_json(mod.from_json(text)) == text, name
    assert isinstance(mod.from_json((mh.FIX / "demo/map.json").read_text()), mod.SystemMap)
    assert isinstance(mod.from_json((mh.FIX / "demo/walk-change-set.json").read_text()), mod.Walk)


#: A node kind, a relation, an origin, an outcome, a form, a status or a reason the reader does not know is refused, and named.
NAMED = [
    ("map", "nodes/0/kind", "database"),
    ("map", "edges/0/relation", "talks_to"),
    ("map", "edges/0/origins/0/origin", "seen"),
    ("map", "form", "partial"),
    ("walk", "scenarios/0/outcome", "skipped"),
    ("walk", "scenarios/0/reason", "because"),
    ("walk", "changed/0/status", "maybe"),
    ("walk", "form", "partial"),
    ("walk", "scenarios/0/per_change/0/outcome", "skipped"),
    ("walk", "scenarios/0/per_change/0/reason", "because"),
]
#: The other closed lists: an object cannot be built with a word outside one, so the file is refused.
CLOSED = [
    ("map", "edges/0/origins/0/cited/0/end", "middle"),
    ("map", "nodes/0/versions/0/how", "magic"),
    ("map", "nodes/0/versions/0/change_kind", "weights"),
    ("walk", "changed/0/kind_status", "odd"),
    ("walk", "not_on_map/0/reason", "lost"),
    ("walk", "core/0/how", "luck"),
    ("walk", "input/door", "window"),
]


def put(document: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    out = copy.deepcopy(document)
    at: Any = out
    *parents, last = path.split("/")
    for part in parents:
        at = at[int(part)] if part.isdigit() else at[part]
    at[int(last) if last.isdigit() else last] = value
    return out


def changed_word(which: str, path: str, word: str) -> str:
    m, w = rich()
    document = mh.doc(m if which == "map" else w)
    assert M().from_json(sealed(document)) is not None  # the same text, unchanged, reads
    out = put(document, path, word)
    if (
        path == "nodes/0/kind"
    ):  # keep the node's id in step with its kind, so the kind is what is wrong
        old = out["nodes"][0]["id"]
        new = f"{word}:{out['nodes'][0]['name']}"
        return sealed(json.loads(json.dumps(out).replace(f'"{old}"', f'"{new}"')))
    return sealed(out)


@pytest.mark.parametrize("which,path,word", NAMED)
def test_gr1_39_from_json_refuses_an_unknown_kind_relation_origin_outcome_form_status_or_reason_and_names_it(
    which: str, path: str, word: str
) -> None:
    mod = M()
    with pytest.raises(mh.invalid()) as refused:
        mod.from_json(changed_word(which, path, word))
    assert word in str(refused.value)  # named, because the word is an identifier
    with pytest.raises(mh.invalid()) as hidden:
        mod.from_json(changed_word(which, path, "two words"))
    assert "two words" not in str(hidden.value)  # and never shown when it is not


@pytest.mark.parametrize("which,path,word", CLOSED)
def test_gr1_39_from_json_refuses_a_word_outside_any_other_closed_list(
    which: str, path: str, word: str
) -> None:
    with pytest.raises(mh.invalid()):
        M().from_json(changed_word(which, path, word))


def test_gr1_39_from_json_refuses_a_schema_not_of_this_family_and_raises_newer_format_for_a_newer_major() -> (
    None
):
    mod = M()
    document = mh.doc(mh.mod_map("demo"))
    for schema in (
        "poisson.change/1",
        "poisson.change_set/1",
        "poisson.system_map",
        "something.else/1",
        "",
    ):
        with pytest.raises(mh.invalid()):
            mod.from_json(sealed({**document, "schema": schema}))
    for schema in ("poisson.system_map/2", "poisson.system_map/10", "poisson.walk/2"):
        with pytest.raises(pu.NewerFormat):
            mod.from_json(sealed({**document, "schema": schema}))
    assert issubclass(pu.NewerFormat, pu.ChangeError) and not issubclass(
        mod.InvalidMap, pu.NewerFormat
    )
    for text in ("", "{}", "not json", "[]", '{"schema": "poisson.system_map/1"}', "null"):
        with pytest.raises(mh.invalid()):
            mod.from_json(text)
    with pytest.raises(TypeError):
        mod.from_json(None)
    with pytest.raises(TypeError):
        mod.to_json({"schema": mod.MAP_FORMAT})


@pytest.mark.parametrize("which", ["map", "walk"])
def test_gr1_39_from_json_ignores_a_key_it_does_not_know_at_any_level(which: str) -> None:
    mod = M()
    m, w = rich()
    x = m if which == "map" else w
    document = mh.doc(x)
    extra = copy.deepcopy(document)
    extra["later_addition"] = {"any": ["thing"]}
    spots = (
        [
            extra["nodes"][0],
            extra["edges"][0],
            extra["edges"][0]["origins"][0],
            extra["counts"],
            extra["scenarios"][0],
        ]
        if which == "map"
        else [
            extra["input"],
            extra["changed"][0],
            extra["scenarios"][0],
            extra["scenarios"][0]["per_change"][0],
            extra["counts"],
        ]
    )
    for spot in spots:
        spot["later_addition"] = 1
    text = sealed(extra)
    back = mod.from_json(text)
    assert back.id == mh.own_id(text) != x.id  # it carries the id of the text it was read from
    assert {**mh.doc(back), "id": ""} == {**document, "id": ""}  # and says what the document said


# --- GR1.43, GR1.61: the id ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_gr1_43_a_document_s_id_is_the_first_16_hex_of_the_sha_256_of_its_bytes_with_the_id_s_16_characters_removed(
    name: str,
) -> None:
    mod = M()
    x = documents()[name]
    text = mod.to_json(x)
    document = json.loads(text)
    emptied = text.replace(f'"id": "{document["id"]}"', '"id": ""', 1)
    assert emptied.startswith(f'{{"schema": "{document["schema"]}", "id": "", ')
    assert (
        document["id"]
        == hashlib.sha256(emptied.encode("utf-8")).hexdigest()[:16]
        == x.id
        == mh.own_id(text)
    )
    zeros = text.replace(f'"id": "{document["id"]}"', '"id": "0000000000000000"', 1)
    assert document["id"] != hashlib.sha256(zeros.encode("utf-8")).hexdigest()[:16]


def test_gr1_43_changing_any_node_edge_origin_or_row_changes_the_id_and_equal_maps_have_equal_ids() -> (
    None
):
    mod = M()
    m = mh.mod_map("platform")
    assert mh.mod_map("platform").id == m.id and mh.mod_map("platform") == m
    seen = set()
    changed = [
        mod.from_setup(
            **mh.setup_args(
                "platform", edit=lambda d: d["rates"].__setitem__("names", ["rates-svc"])
            )
        ),  # a node
        mod.from_setup(
            **mh.setup_args("platform", edit=lambda d: d["rates"].__setitem__("calls", ["orders"]))
        ),  # an edge
        mod.from_setup(
            **mh.setup_args(
                "platform",
                edit=lambda d: d["rates"].__setitem__(
                    "cited", ["platform:services/rates/routes.py:10"]
                ),
            )
        ),  # a citation
        mod.from_setup(
            **{**mh.setup_args("platform"), "as_of": mh.at("2026-11-12T10:00:01Z")}
        ),  # an origin's time
        mod.from_setup(**{**mh.setup_args("platform"), "environment": "staging"}),
        mod.merge(
            m,
            edges=[mh.edge_obj(mh.seen_edge("agent:support-flow", "service:tools-svc", "calls"))],
            nodes=[],
        ),  # an origin
        mod.layer(
            m,
            runs=[mod.run_reach(m, scenario="refund", at=mh.at("2026-11-12T11:00:00Z"), tools=[])],
            observes=("tool",),
        ),  # a row
        mod.layer(
            m,
            runs=[mod.run_reach(m, **r) for r in mh.runs_of("platform")]
            + [mod.run_reach(m, scenario="refund", at=mh.at("2026-11-12T12:00:00Z"), tools=[])],
            observes=("tool",),
        ),  # one more run
        mod.layer(
            m,
            runs=[mod.run_reach(m, **r) for r in mh.runs_of("platform")],
            observes=("tool", "memory"),
        ),
        mod.mark_stale(
            m,
            touched={
                "platform": [("services/tools/rates_client.py", mh.at("2026-11-12T10:30:00Z"))]
            },
            changed_at={},
        ),
    ]
    for other in changed:
        assert other.id != m.id and other != m and mh.own_id(mod.to_json(other)) == other.id
        seen.add(other.id)
    assert len(seen) == len(changed)


def test_gr1_61_from_json_verifies_the_id_on_the_text_as_read() -> None:
    mod = M()
    m = mh.mod_map("demo")
    text = mod.to_json(m)
    document = json.loads(text)
    with_key = ref.text_of(
        {**document, "later_addition": True}
    )  # the same id, a key more: the id is no longer the text's
    with pytest.raises(mh.invalid()):
        mod.from_json(with_key)
    good_id = mh.own_id(with_key)
    assert good_id != document["id"]
    read = mod.from_json(with_key.replace(f'"id": "{document["id"]}"', f'"id": "{good_id}"', 1))
    assert read.id == good_id
    for wrong in (
        "0" * 16,
        document["id"][::-1],
        document["id"].upper(),
        document["id"][:15] + ("0" if document["id"][15] != "0" else "1"),
    ):
        if wrong != document["id"]:
            with pytest.raises(mh.invalid()):
                mod.from_json(text.replace(f'"id": "{document["id"]}"', f'"id": "{wrong}"', 1))
    with pytest.raises(mh.invalid()):
        mod.from_json(
            text.replace('"environment": "production"', '"environment": "productiom"', 1)
        )  # the text changed, the id did not
    for moved in (
        json.dumps({"id": document["id"], **{k: v for k, v in document.items() if k != "id"}}),
        json.dumps(document, separators=(",", ":")),
        json.dumps(document, indent=1),
        text + "\n",
        " " + text,
    ):
        with pytest.raises(mh.invalid()):
            mod.from_json(moved)  # a text that does not begin with the schema and then the id


def test_gr1_61_check_pair_returns_none_for_a_walk_and_its_map_and_raises_for_any_other() -> None:
    mod = M()
    demo, platform = mh.mod_map("demo"), mh.mod_map("platform")
    w = mh.mod_walk(
        demo, {"door": "changes", "items": [{"name": "pricing", "change_kind": "code_deploy"}]}
    )
    assert mod.check_pair(demo, walk=w) is None
    refreshed = mod.layer(
        demo,
        runs=[
            mod.run_reach(
                demo, scenario="refund_request", at=mh.at("2026-11-12T13:00:00Z"), tools=[]
            )
        ],
        observes=("tool",),
    )
    for other in (platform, refreshed, mod.from_setup(**mh.setup_args("demo"))):
        with pytest.raises(mh.invalid()):
            mod.check_pair(other, walk=w)  # the walk's `map` is not this map's id
    public_map, public_walk = mod.public_map(demo), mod.public_walk(w, m=demo)
    assert mod.check_pair(public_map, walk=public_walk) is None
    for a, b in ((demo, public_walk), (public_map, w)):
        with pytest.raises(mh.invalid()):
            mod.check_pair(a, walk=b)  # the two forms differ
    fields = {f: getattr(w, f) for f in mh.SURFACE["fields"]["Walk"]}
    with pytest.raises(mh.invalid()):
        mod.check_pair(
            demo, walk=type(w)(**{**fields, "environment": "staging"})
        )  # the two environments differ
    with pytest.raises(TypeError):
        mod.check_pair(demo, w)


# --- GR1.62: every field must be present ------------------------------------------------------------------------------------------


def every_key(document: Any, where: str = "") -> list[tuple[str, str]]:
    """Each (path, key) of a document, taking the first entry of every list."""
    found = []
    if isinstance(document, dict):
        for key, value in document.items():
            found.append((where, key))
            found += every_key(value, f"{where}/{key}" if where else key)
    elif isinstance(document, list) and document:
        found += every_key(document[0], f"{where}/0")
    return found


def without(document: dict[str, Any], where: str, key: str) -> dict[str, Any]:
    out = copy.deepcopy(document)
    at: Any = out
    for part in filter(None, where.split("/")):
        at = at[int(part)] if part.isdigit() else at[part]
    del at[key]
    return out


def test_gr1_62_the_documents_the_missing_key_tests_cut_from_hold_every_documented_key() -> None:
    m, w = rich()
    map_keys, walk_keys = {k for _, k in every_key(mh.doc(m))}, {k for _, k in every_key(mh.doc(w))}
    assert map_keys >= {
        *K["map"],
        *K["node"],
        *K["version"],
        *K["edge"],
        *K["origin"],
        *K["cited"],
        *K["row"],
        *K["reach"],
        *mh.SURFACE["fields"]["Counts"],
    }
    assert walk_keys >= {
        *K["walk"],
        *K["input"],
        *K["item"],
        *K["changed"],
        *K["downstream"],
        *K["path"],
        *K["core"],
        *K["pending"],
        *K["scenario"],
        *K["per_change"],
        *K["not_on_map"],
    }


@pytest.mark.parametrize("which", ["map", "walk", "public-map", "public-walk"])
def test_gr1_62_a_file_that_lacks_any_documented_key_is_refused(which: str) -> None:
    mod = M()
    document = mh.doc(documents()[which])
    assert mod.from_json(sealed(document)) is not None
    for where, key in every_key(document):
        with pytest.raises(mh.invalid()):
            mod.from_json(sealed(without(document, where, key)))


def test_gr1_62_a_key_held_as_null_where_null_is_allowed_is_read() -> None:
    mod = M()
    m, w = rich()
    d, x = mh.doc(m), mh.doc(mh.mod_walk(m, {"door": "changes", "items": [{"name": "t_side"}]}))
    assert (
        d["full_id"] is None
        and d["nodes"][0]["role"] is None
        and x["input"]["change_set"] is None
        and x["core_changed_at"] is None
    )
    assert (
        x["changed"][0]["change_kind"] is None
        and x["input"]["items"][0]["environment"] is None
        and None in [s["reason"] for s in x["scenarios"]]
    )
    declared = d["edges"][0]["origins"][0]
    assert (
        declared["count"] is None
        and declared["first_seen"] is None
        and declared["last_seen"] is None
    )
    assert mod.from_json(sealed(d)) == m and mh.doc(mod.from_json(sealed(x))) == x
    empty = mh.doc(mod.from_setup(**mh.setup_args("demo")))
    assert (
        empty["scenarios"] == []
        and empty["observes"] == []
        and mod.from_json(sealed(empty)).rows == ()
    )
    no_row = [s for s in mh.doc(w)["scenarios"] if s["runs"] == 0]
    assert no_row and no_row[0]["last_at"] is None


def test_gr1_62_a_full_document_whose_declared_origin_carries_no_citation_is_refused_and_a_public_one_is_read() -> (
    None
):
    mod = M()
    m, _ = rich()
    d = mh.doc(m)
    stripped = copy.deepcopy(d)
    stripped["edges"][0]["origins"][0].update(cited=[], cited_count=0)
    with pytest.raises(mh.invalid()):
        mod.from_json(
            sealed(stripped)
        )  # GR1.1: in the full form a declared origin carries at least one
    miscounted = copy.deepcopy(d)
    miscounted["edges"][0]["origins"][0]["cited_count"] += 1
    with pytest.raises(mh.invalid()):
        mod.from_json(sealed(miscounted))  # and cited_count equals their number
    public = mod.public_map(m)
    assert mod.from_json(mod.to_json(public)) == public  # GR1.59: the citations are gone on purpose


# --- GR1.42, GR1.59: the public form --------------------------------------------------------------------------------------------------


def test_gr1_59_the_demo_s_public_forms_and_receipt_are_the_fixtures_byte_for_byte() -> None:
    mod = M()
    m = mh.mod_map("demo")
    printed = mh.read("demo/printed-walk.json")
    w = mh.mod_walk(
        m,
        {
            "door": "changes",
            "items": printed["input"]["items"],
            "change_set": printed["input"]["change_set"],
            "min_runs": 30,
            "core_changed_at": printed["core_changed_at"],
        },
    )
    assert mod.to_json(mod.public_map(m)) == (mh.FIX / "public/demo-map.json").read_text()
    assert mod.to_json(mod.public_walk(w, m=m)) == (mh.FIX / "public/demo-walk.json").read_text()
    assert mod.receipt(w, m=m) == (mh.FIX / "public/demo-receipt.json").read_text()


def test_gr1_59_the_platform_s_public_forms_and_receipt_are_what_the_fixtures_say() -> None:
    mod = M()
    m = mh.mod_map("platform")
    w = mh.mod_walk(m, mh.read("platform/walks.json")[0])
    mh.same(mh.doc(mod.public_map(m)), {**mh.read("public/platform-map.json"), "full_id": m.id})
    pw = mh.doc(mod.public_walk(w, m=m))
    mh.same(pw, {**mh.read("public/platform-walk-a.json"), "full_id": w.id, "map": pw["map"]})
    receipt = json.loads(mod.receipt(w, m=m))
    assert {**receipt, "id": "", "walk": "", "map": ""} == {
        **mh.read("public/platform-receipt-a.json"),
        "id": "",
        "walk": "",
        "map": "",
    }
    assert (receipt["walk"], receipt["map"]) == (w.id, m.id)


@pytest.mark.parametrize("example", ["demo", "platform", "lab"])
def test_gr1_59_in_the_public_form_the_dropped_keys_are_absent_and_its_id_is_over_its_own_bytes(
    example: str,
) -> None:
    mod = M()
    m = mh.mod_map(example)
    w = mh.mod_walk(
        m,
        {
            "door": "paths",
            "touches": [
                {
                    "repo": "a-repo-with-no-node",
                    "paths": ["no/such/file.txt"],
                    "renamed_from": [],
                    "whole": False,
                }
            ],
        },
    )
    assert mh.doc(w)["input"]["unmatched_count"] == 1
    pm, pw = mod.public_map(m), mod.public_walk(w, m=m)
    map_text, walk_text = mod.to_json(pm), mod.to_json(pw)
    for text in (map_text, walk_text):
        for key in ("repo", "paths", "files", "key", "cited", "unmatched_paths"):
            assert f'"{key}":' not in text, key
        assert "no/such/file.txt" not in text
    d, x = json.loads(map_text), json.loads(walk_text)
    assert (d["form"], x["form"]) == ("public", "public") == (pm.form, pw.form)
    assert d["id"] == mh.own_id(map_text) == pm.id != m.id and d["full_id"] == m.id == pm.full_id
    assert (
        x["id"] == mh.own_id(walk_text) == pw.id != w.id
        and x["full_id"] == w.id
        and x["map"] == pm.id == pw.map
    )
    assert x["input"]["unmatched_count"] == 1 and all(
        "cited_count" in o for e in d["edges"] for o in e["origins"]
    )
    assert [o["cited_count"] for e in d["edges"] for o in e["origins"]] == [
        len(o["cited"]) for e in mh.doc(m)["edges"] for o in e["origins"]
    ]
    assert all(
        n.repo is None
        and n.paths is None
        and all(v.files is None and v.key is None for v in n.versions)
        for n in pm.nodes
    )
    assert (
        all(o.cited is None for e in pm.edges for o in e.origins)
        and pw.input.unmatched_paths is None
    )
    assert (
        mod.check_pair(pm, walk=pw) is None
        and mod.from_json(map_text) == pm
        and mod.from_json(walk_text) == pw
    )


@pytest.mark.parametrize("example", ["demo", "platform", "lab"])
def test_gr1_59_a_name_that_is_declared_and_plain_is_kept(example: str) -> None:
    mod, m = M(), mh.mod_map(example)
    full, public = mh.doc(m), mh.doc(mod.public_map(m))
    declared = {n["id"] for n in full["nodes"] if "declared" in n["origins"]}
    assert all(ref.is_plain(i.split(":", 1)[1]) for i in declared) and len(declared) >= 11
    assert declared <= {
        n["id"] for n in public["nodes"]
    }  # every node the declaration made keeps its id
    kept = {(e["dependent"], e["dependency"], e["relation"]) for e in public["edges"]}
    assert all(
        (e["dependent"], e["dependency"], e["relation"]) in kept
        for e in full["edges"]
        if {e["dependent"], e["dependency"]} <= declared
    )
    assert public["system"] == full["system"] and public["environment"] == full["environment"]
    listed = {n["name"] for n in full["nodes"] if n["kind"] == "scenario"}
    assert [r["scenario"] for r in public["scenarios"] if r["scenario"] in listed] == [
        r["scenario"] for r in full["scenarios"] if r["scenario"] in listed
    ]
    for n in full["nodes"]:  # and a node a run made, which nobody declared, is hashed
        if "declared" not in n["origins"]:
            assert n["id"] not in [
                p["id"] for p in public["nodes"]
            ] and f"{n['kind']}:{ref.hashed(n['name'])}" in [p["id"] for p in public["nodes"]]


def planted_map() -> tuple[Any, list[dict[str, Any]]]:
    """The platform's map with the URL, the host name and the path planted as destinations, remote services and tools seen in runs."""
    mod = M()
    m = mh.mod_map("platform", layer=False)
    spans = []
    for i, name in enumerate(PLANTED["as_destinations"]):
        spans.append(
            mh.span(
                f"d{i}",
                "tools-svc",
                trace=f"d{i}",
                kind="PRODUCER",
                operation="send",
                destination=name,
            )
        )
    for i, name in enumerate(PLANTED["as_remote_services"]):
        spans.append(
            mh.span(f"r{i}", "rates", trace=f"r{i}", kind="CLIENT", remote=name + "/remote")
        )  # another name, with the planted text in it
    m = mod.edges_from_spans(
        m, spans=[mh.span_obj(s) for s in spans], origin="trace", source="trace"
    )
    runs = [mod.run_reach(m, **r) for r in mh.runs_of("platform")]
    runs += [
        mod.run_reach(m, scenario="refund", at=mh.at("2026-11-12T12:50:00Z"), tools=[name])
        for name in PLANTED["as_tools_in_runs"]
    ]
    m = mod.layer(m, runs=runs, observes=("tool",))
    changed = [
        {"name": name + ".changed", "change_kind": "code_deploy", "environment": "production"}
        for name in PLANTED["as_changed_names"]
    ]  # on no node
    changed += [{"name": "rates", "change_kind": "code_deploy", "environment": "production"}]
    return m, changed


def test_gr1_59_a_url_a_host_name_and_an_absolute_path_planted_four_ways_appear_nowhere_in_the_public_form() -> (
    None
):
    mod = M()
    m, changed = planted_map()
    w = mh.mod_walk(m, {"door": "changes", "items": changed})
    full_map, full_walk = mod.to_json(m), mod.to_json(w)
    public_map, public_walk = mod.to_json(mod.public_map(m)), mod.to_json(mod.public_walk(w, m=m))
    receipt = mod.receipt(w, m=m)
    for name in PLANTED["planted"]:
        assert (
            name in full_map and name in full_walk
        )  # in the full form each is where it was given as a name
        for text in (public_map, public_walk, receipt):
            assert name not in text, name
        assert PLANTED["hashes"][name] in public_map and PLANTED["hashes"][name] not in receipt
    host = PLANTED["planted"][1]
    assert ref.is_plain(
        host
    )  # the host name meets the name rule and is hashed all the same: nobody declared it
    d = json.loads(public_map)
    new = [n for n in d["nodes"] if "declared" not in n["origins"]]
    assert len(new) == 9 and all(
        n["name"].startswith("sha256:") and n["id"] == f"{n['kind']}:{n['name']}" for n in new
    )
    x = json.loads(public_walk)
    declared = {
        name
        for n in mh.doc(m)["nodes"]
        if "declared" in n["origins"]
        for name in (n["name"], *n["names"])
    }
    assert (
        all(n["name"].startswith("sha256:") for n in x["not_on_map"]) and len(x["not_on_map"]) == 3
    )
    assert all(
        near.startswith("sha256:") or near in declared
        for n in x["not_on_map"]
        for near in n["nearest"]
    )  # a nearest name is hashed too, unless it was declared
    assert all(i["name"].startswith("sha256:") or i["name"] == "rates" for i in x["input"]["items"])
    assert (
        "service:rates" in [c["node"] for c in x["changed"]] and "tools-svc" in public_map
    )  # what was declared and is plain stays readable


def test_gr1_59_a_declared_name_that_is_not_plain_is_hashed_and_a_name_already_a_hash_is_left_as_it_is() -> (
    None
):
    mod = M()
    decl = copy.deepcopy(mh.read("bad/_good.toml"))
    decl["depends"]["agent"] = decl["depends"].pop("shop")
    decl["depends"]["api"]["names"] = ["API_Gateway", "api-gw"]
    decl["depends"]["api"]["tools"] = ["lookup", "LookUp", "look up order"]
    decl["system"]["name"] = "Shop Agents"
    decl["scenarios"] = [{"id": "plain_one"}, {"id": "Not_Plain"}, {"id": "two words"}]
    m = mod.from_setup(**mh.args_of(decl, environment="Production"))
    full, public = mh.doc(m), mh.doc(mod.public_map(m))
    assert full["environment"] == "Production" and public["environment"] == ref.hashed("Production")
    assert (
        public["system"] == full["system"] == ref.hashed("Shop Agents")
    )  # hashed once, when the map was made
    names = {n["name"] for n in public["nodes"]}
    assert {
        "api",
        "lookup",
        "plain_one",
        ref.hashed("LookUp"),
        ref.hashed("Not_Plain"),
        ref.hashed("two words"),
        ref.hashed("look up order"),
    } <= names
    assert not {"LookUp", "Not_Plain"} & names
    (api,) = [n for n in public["nodes"] if n["id"] == "service:api"]
    assert api["names"] == sorted(["api-gw", ref.hashed("API_Gateway")])
    assert ref.hashed(ref.hashed("two words")) not in mod.to_json(
        mod.public_map(m)
    )  # never hashed twice


@pytest.mark.parametrize("example", ["demo", "platform", "lab"])
def test_gr1_42_public_map_and_public_walk_are_idempotent(example: str) -> None:
    mod = M()
    m = mh.mod_map(example)
    w = mh.mod_walk(m, mh.read(f"{example}/walks.json")[0])
    pm, pw = mod.public_map(m), mod.public_walk(w, m=m)
    assert mod.public_map(pm) == pm and mod.to_json(mod.public_map(pm)) == mod.to_json(pm)
    assert mod.public_walk(pw, m=pm) == pw and mod.to_json(
        mod.public_walk(pw, m=pm)
    ) == mod.to_json(pw)
    planted, changed = planted_map()
    walk = mh.mod_walk(planted, {"door": "changes", "items": changed})
    once, once_walk = mod.public_map(planted), mod.public_walk(walk, m=planted)
    assert mod.to_json(mod.public_map(once)) == mod.to_json(once) and mod.to_json(
        mod.public_walk(once_walk, m=once)
    ) == mod.to_json(once_walk)


def test_gr1_42_public_walk_and_receipt_raise_when_the_map_given_is_not_the_walk_s() -> None:
    mod = M()
    demo, platform = mh.mod_map("demo"), mh.mod_map("platform")
    w = mh.mod_walk(
        demo, {"door": "changes", "items": [{"name": "pricing", "change_kind": "code_deploy"}]}
    )
    assert mod.public_walk(w, m=demo).form == "public" and isinstance(mod.receipt(w, m=demo), str)
    for other in (platform, mod.from_setup(**mh.setup_args("demo")), mod.public_map(demo)):
        with pytest.raises(mh.invalid()):
            mod.public_walk(w, m=other)
        with pytest.raises(mh.invalid()):
            mod.receipt(w, m=other)


# --- GR1.60: the receipt -----------------------------------------------------------------------------------------------------------------


def only_ids_keys_counts_and_closed_words(document: Any, words: set[str]) -> None:
    if isinstance(document, dict):
        for key, value in document.items():
            assert key in words, key
            only_ids_keys_counts_and_closed_words(value, words)
    elif isinstance(document, list):
        for value in document:
            only_ids_keys_counts_and_closed_words(value, words)
    elif isinstance(document, str):
        assert document in words or (len(document) == 16 and set(document) <= HEX), document
    else:
        assert document is None or isinstance(document, (bool, int))


@pytest.mark.parametrize(
    "name", sorted(f"{example}-{case['id']}" for example, case in mh.walk_cases())
)
def test_gr1_60_a_receipt_holds_only_ids_change_keys_counts_and_the_words_of_doors_statuses_and_outcomes(
    name: str,
) -> None:
    mod = M()
    example, case = {f"{e}-{c['id']}": (e, c) for e, c in mh.walk_cases()}[name]
    m = mh.case_mod_map(example, case)
    w = mh.mod_walk(
        m, {**case, "change_set": "c41f0a2e9b7d3355"} if case["door"] == "changes" else case
    )
    text = mod.receipt(w, m=m)
    receipt = json.loads(text)
    assert list(receipt) == K["receipt"] and text.startswith(
        f'{{"schema": "{mod.RECEIPT_FORMAT}", "id": "{mh.own_id(text)}", '
    )
    assert text == json.dumps(receipt, ensure_ascii=True, allow_nan=False)
    only_ids_keys_counts_and_closed_words(
        receipt,
        {
            *mod.DOORS,
            *mod.STATUSES,
            *mod.OUTCOMES,
            mod.RECEIPT_FORMAT,
            *K["receipt"],
            *mh.SURFACE["fields"]["Counts"],
            "unmatched_count",
        },
    )
    d, x = mh.doc(m), mh.doc(w)
    assert (
        receipt["walk"],
        receipt["map"],
        receipt["door"],
        receipt["change_set"],
        receipt["connected"],
    ) == (w.id, m.id, x["input"]["door"], x["input"]["change_set"], x["connected"])
    assert receipt["keys"] == sorted({k for i in x["input"]["items"] for k in i["keys"]})
    assert receipt["statuses"] == {
        s: len({c["node"] for c in x["changed"] if c["status"] == s}) for s in mod.STATUSES
    }
    assert receipt["outcomes"] == {
        o: sum(s["outcome"] == o for s in x["scenarios"]) for o in mod.OUTCOMES
    }
    assert (receipt["nodes"], receipt["edges"]) == (len(d["nodes"]), len(d["edges"]))
    assert receipt["counts"] == {**d["counts"], "unmatched_count": x["input"]["unmatched_count"]}
    assert text == ref.text_of(ref.receipt(x, m=d)) and mod.receipt(w, m=m) == text


def test_gr1_60_with_a_marker_planted_as_the_system_s_name_the_environment_s_name_and_every_node_s_name_none_is_in_the_receipt() -> (
    None
):
    mod = M()
    mark = "mark7q"
    depends = {
        f"{mark}-sys": {
            "kind": "agent",
            "repo": f"{mark}-repo",
            "version_from": "git",
            "tools": [f"{mark}_own_tool"],
            "calls": [f"{mark}-model"],
            "cited": [f"{mark}-repo:agent.py:1"],
        },
        f"{mark}-model": {
            "kind": "model",
            "names": [f"{mark}-request-name"],
            "version_from": "measurement",
            "cited": [f"{mark}-repo:agent.py:2"],
        },
        f"{mark}-svc": {
            "kind": "service",
            "tools": [f"{mark}_tool", f"{mark} spaced tool"],
            "publishes": [f"{mark}-queue"],
            "version_from": "git",
            "cited": [f"{mark}-repo:svc.py:1"],
        },
        f"{mark}-queue": {"kind": "channel", "cited": [f"{mark}-repo:svc.py:2"]},
    }
    m = mod.from_setup(
        system=f"{mark}-sys",
        environment=f"{mark}-env",
        depends=depends,
        scenarios=[f"{mark}_scenario", f"{mark} spaced scenario"],
        granted=[f"{mark}-repo"],
        as_of=mh.at("2026-11-12T10:00:00Z"),
    )
    m = mod.edges_from_spans(
        m,
        origin="partner",
        source=f"{mark}-partner",
        spans=[
            mh.span_obj(
                mh.span(
                    "a",
                    f"{mark}-svc",
                    kind="CLIENT",
                    remote=f"{mark}-seen",
                    environment=f"{mark}-env",
                )
            ),
            mh.span_obj(
                mh.span(
                    "b",
                    f"{mark} spaced service",
                    kind="PRODUCER",
                    operation="send",
                    destination=f"{mark}-seen-queue",
                    environment=f"{mark}-env",
                )
            ),
        ],
    )
    m = mod.layer(
        m,
        observes=("tool",),
        runs=[
            mod.run_reach(
                m,
                scenario=f"{mark}_scenario",
                at=mh.at("2026-11-12T11:00:00Z"),
                tools=[f"{mark}_tool", f"{mark}_ghost"],
            )
        ],
    )
    w = mod.walk(
        m,
        door="changes",
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=(),
        declaration_changed=False,
        changed=[
            mh.changed_obj(
                {
                    "name": f"{mark}-svc",
                    "change_kind": "code_deploy",
                    "environment": f"{mark}-env",
                    "keys": ["00000000000000aa"],
                    "events": [f"{mark}-event"],
                }
            ),
            mh.changed_obj(
                {
                    "name": f"{mark}-nope",
                    "change_kind": "code_deploy",
                    "environment": f"{mark}-env",
                    "keys": ["00000000000000bb"],
                }
            ),
            mh.changed_obj(
                {
                    "name": f"{mark}-request-name",
                    "change_kind": "model",
                    "environment": f"{mark}-other-env",
                    "keys": ["00000000000000cc"],
                }
            ),
        ],
    )
    assert mark in mod.to_json(m) and mark in mod.to_json(w)
    text = mod.receipt(w, m=m)
    assert mark not in text and "sha256" not in text
    receipt = json.loads(text)
    assert (
        receipt["keys"] == ["00000000000000aa", "00000000000000bb", "00000000000000cc"]
        and receipt["not_on_map"] == 2
    )
    assert (
        receipt["statuses"]["connected"] == 1
        and receipt["scenarios"] == 1
        and receipt["nodes"] == len(m.nodes)
        and receipt["counts"]["new_nodes"] == 4
    )


# --- GR1.38: order ---------------------------------------------------------------------------------------------------------------------------


def turned(x: Any) -> Any:
    """The same object with every tuple inside it reversed."""
    fields = mh.SURFACE["fields"].get(type(x).__name__)
    if fields is not None:
        return type(x)(**{f: turned(getattr(x, f)) for f in fields})
    if isinstance(x, tuple):
        return tuple(reversed([turned(v) for v in x]))
    return x


def test_gr1_38_the_order_of_changed_items_nodes_edges_origins_citations_and_runs_never_changes_a_walk_s_bytes() -> (
    None
):
    mod = M()
    m, w = rich()
    case = lab_walk_case()
    text = mod.to_json(w)
    for order in (
        list(reversed(case["items"])),
        case["items"][1:] + case["items"][:1],
        sorted(case["items"], key=lambda i: i["keys"][0], reverse=True),
    ):
        assert mod.to_json(mh.mod_walk(m, {**case, "items": order})) == text
    other = turned(m)
    assert (
        mod.to_json(other) == mod.to_json(m) and other.id == m.id
    )  # nodes, edges, origins, citations, rows and signatures in another order
    assert mod.to_json(mh.mod_walk(other, case)) == text
    assert mod.to_json(turned(w)) == text


def test_gr1_38_the_order_the_map_was_made_in_never_changes_a_walk_s_bytes() -> None:
    mod = M()
    args = mh.setup_args("lab")
    seen = [
        mh.seen_edge("agent:lab", "service:front", "calls", count=3),
        mh.seen_edge("service:front", "service:back", "calls", origin="partner", source="hub"),
        mh.seen_edge(
            "agent:lab", "service:front", "calls", origin="partner", source="hub", count=2
        ),  # the same edge, by a partner as well
        mh.seen_edge("service:side", "service:tax", "calls", origin="partner", source="hub"),
        mh.seen_edge("service:tax", "service:deep", "calls"),
    ]
    tax = mh.seen_node("service", "tax")

    def made(
        tables: Any, edges: list[dict[str, Any]], runs: list[dict[str, Any]], one_by_one: bool
    ) -> Any:
        m = mod.from_setup(
            **{
                **args,
                "depends": {name: args["depends"][name] for name in tables},
                "scenarios": list(reversed(args["scenarios"])),
            }
        )
        if one_by_one:
            for e in edges:
                m = mod.merge(m, edges=[mh.edge_obj(e)], nodes=[mh.node_obj(tax)])
        else:
            m = mod.merge(m, edges=[mh.edge_obj(e) for e in edges], nodes=[mh.node_obj(tax)])
        return mod.layer(m, runs=[mod.run_reach(m, **r) for r in runs], observes=("tool",))

    names, runs = list(args["depends"]), mh.runs_of("lab")
    first = made(names, seen, runs, False)
    case = {
        "door": "changes",
        "items": [
            {"name": n, "change_kind": "code_deploy", "environment": "production"}
            for n in ("deep", "tax", "liba")
        ],
    }
    text = mod.to_json(mh.mod_walk(first, case))
    for tables, edges, some_runs, one_by_one in (
        (list(reversed(names)), list(reversed(seen)), list(reversed(runs)), True),
        (sorted(names), seen[2:] + seen[:2], runs[50:] + runs[:50], False),
        (
            names[5:] + names[:5],
            [seen[1], seen[3], seen[0], seen[4], seen[2]],
            sorted(runs, key=lambda r: r["tools"]),
            True,
        ),
    ):
        again = made(tables, edges, some_runs, one_by_one)
        assert (
            mod.to_json(mh.mod_walk(again, case)) == text
            and mh.doc(again)["edges"] == mh.doc(first)["edges"]
        )
