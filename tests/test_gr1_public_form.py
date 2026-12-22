"""The public form of a map and a walk, and the receipt.

The public form keeps a name only when a person wrote it into the declaration and it meets the
name rule. A map that is already public is not added to, and a map holds only the fields of its
own form.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import map_reference as ref
from tests.map_helpers import FIX, mod_map, own_id, same
from tests.public_form_helpers import (
    DEPENDS,
    doc,
    full_map,
    item,
    seen_edge,
    seen_node,
    sha,
    span,
    texts_in,
    walk_of,
    with_remote,
)

# --- a name seen only in traces that equals an origin's source ------------------------------------


@pytest.mark.parametrize(
    ("origin", "source"), [("trace", "trace"), ("partner", "acme-billing"), ("trace", "otel")]
)
def test_undeclared_service_named_as_a_source_is_hashed_in_the_public_map(
    origin: str, source: str
) -> None:
    m = with_remote(full_map(), source, origin=origin, source=source)
    assert f"service:{source}" in {n.id for n in m.nodes}
    public = doc(sysmap.public_map(m))
    names = {n["name"] for n in public["nodes"]}
    assert source not in names, "a service no declaration names is written plain"
    assert sha(source) in names


def test_the_same_name_is_hashed_when_the_source_differs() -> None:
    # the control: the same undeclared name under a source of another name
    hashed_form = doc(sysmap.public_map(with_remote(full_map(), "acme-billing")))
    assert "acme-billing" not in texts_in(hashed_form)


def test_undeclared_tool_and_scenario_named_as_a_source_are_hashed() -> None:
    m = with_remote(full_map(), "ledger")  # a trace origin with source "trace" is now on the map
    run = sysmap.run_reach(m, scenario="trace", at=span().at, tools=["trace"])
    m = sysmap.layer(m, runs=[run], observes=["tool"])
    public = doc(sysmap.public_map(m))
    assert "tool:trace" not in {n["id"] for n in public["nodes"]}
    assert "trace" not in {r["scenario"] for r in public["scenarios"]}


def test_changed_item_named_as_a_source_is_hashed_in_the_public_walk() -> None:
    m = with_remote(full_map(), "ledger")
    w = walk_of(m, "trace")  # nothing on the map is named "trace": the item is not placed
    assert [n.name for n in w.not_on_map] == ["trace"]
    public = doc(sysmap.public_walk(w, m=m))
    assert [i["name"] for i in public["input"]["items"]] == [sha("trace")]
    assert [n["name"] for n in public["not_on_map"]] == [sha("trace")]


def test_an_origins_source_itself_stays_plain() -> None:
    # the source field keeps a plain word as it was written
    m = with_remote(full_map(), "ledger", origin="partner", source="acme-billing")
    public = doc(sysmap.public_map(m))
    sources = {o["source"] for e in public["edges"] for o in e["origins"]}
    assert sources == {"setup", "acme-billing"}


def test_an_origins_source_that_is_not_plain_is_hashed() -> None:
    m = with_remote(full_map(), "ledger", origin="partner", source="Acme-Billing")
    public = doc(sysmap.public_map(m))
    sources = {o["source"] for e in public["edges"] for o in e["origins"]}
    assert sources == {"setup", sha("Acme-Billing")}
    assert "Acme-Billing" not in texts_in(public)


# --- a unit that is an undeclared node's alias ----------------------------------------------------


def _map_with_unit_alias() -> Any:
    depends = {**DEPENDS, "api": {**DEPENDS["api"], "unit": "billing-v1"}}
    m = full_map(depends)
    seen = seen_node("service", "billing", names=("billing-v1",))
    return sysmap.merge(m, edges=[seen_edge("service:api", "service:billing")], nodes=[seen])


def test_unit_that_is_an_undeclared_alias_is_hashed_with_the_alias() -> None:
    public = doc(sysmap.public_map(_map_with_unit_alias()))
    by_id = {n["id"]: n for n in public["nodes"]}
    assert by_id[f"service:{sha('billing')}"]["names"] == [sha("billing-v1")]
    assert by_id["service:api"]["unit"] == sha("billing-v1"), (
        "the alias is hashed and the unit is not"
    )


def test_unit_that_is_an_undeclared_name_is_hashed() -> None:
    # the control: the same unit against a node's name
    depends = {**DEPENDS, "api": {**DEPENDS["api"], "unit": "billing"}}
    m = sysmap.merge(
        full_map(depends),
        edges=[seen_edge("service:api", "service:billing")],
        nodes=[seen_node("service", "billing")],
    )
    by_id = {n["id"]: n for n in doc(sysmap.public_map(m))["nodes"]}
    assert by_id["service:api"]["unit"] == sha("billing")


def test_unit_that_is_no_nodes_name_stays_as_written() -> None:
    depends = {**DEPENDS, "api": {**DEPENDS["api"], "unit": "billing-v1"}}
    by_id = {n["id"]: n for n in doc(sysmap.public_map(full_map(depends)))["nodes"]}
    assert by_id["service:api"]["unit"] == "billing-v1"


# --- a name beside its own hash -------------------------------------------------------------------


def _refused_for_a_name_beside_its_hash(m: Any, name: str) -> None:
    with pytest.raises(sysmap.InvalidMap, match="a name and its own hash are both on the map") as e:
        sysmap.public_map(m)
    assert name not in str(e.value) and "sha256:" not in str(e.value)


def test_public_map_of_a_name_beside_its_own_hash_is_refused() -> None:
    m = with_remote(full_map(), "Billing")
    m = sysmap.edges_from_spans(
        m,
        spans=[span(remote_service="Billing"), span(span_id="s2", remote_service=sha("Billing"))],
        origin="trace",
        source="trace",
    )
    assert {"service:Billing", f"service:{sha('Billing')}"} <= {n.id for n in m.nodes}
    _refused_for_a_name_beside_its_hash(m, "Billing")


def test_public_map_of_a_plain_undeclared_name_beside_its_own_hash_is_refused() -> None:
    m = sysmap.edges_from_spans(
        full_map(),
        spans=[span(remote_service="billing"), span(span_id="s2", remote_service=sha("billing"))],
        origin="trace",
        source="trace",
    )
    _refused_for_a_name_beside_its_hash(m, "billing")


def test_public_map_of_an_alias_beside_its_own_hash_is_refused() -> None:
    seen = [
        seen_node("service", "billing", names=("billing-v1",)),
        seen_node("service", sha("billing-v1")),
    ]
    edges = [seen_edge("service:api", node.id) for node in seen]
    m = sysmap.merge(full_map(), edges=edges, nodes=seen)
    _refused_for_a_name_beside_its_hash(m, "billing-v1")


def test_public_walk_beside_a_map_with_a_name_and_its_own_hash_is_refused() -> None:
    m = sysmap.edges_from_spans(
        full_map(),
        spans=[span(remote_service="billing"), span(span_id="s2", remote_service=sha("billing"))],
        origin="trace",
        source="trace",
    )
    w = walk_of(m, "api")
    with pytest.raises(sysmap.InvalidMap, match="a name and its own hash are both on the map"):
        sysmap.public_walk(w, m=m)


def test_public_map_of_a_declared_name_beside_its_own_hash_keeps_both() -> None:
    # a declared, plain name is written as it is, so its hash beside it is a second name
    m = with_remote(full_map(), sha("api"))
    ids = {n["id"] for n in doc(sysmap.public_map(m))["nodes"]}
    assert {"service:api", f"service:{sha('api')}"} <= ids


def test_full_map_with_a_name_beside_its_own_hash_is_written_and_read() -> None:
    # the full form holds both names without complaint: only the public form refuses
    m = sysmap.edges_from_spans(
        full_map(),
        spans=[span(remote_service="billing"), span(span_id="s2", remote_service=sha("billing"))],
        origin="trace",
        source="trace",
    )
    assert sysmap.from_json(sysmap.to_json(m)) == m


def test_public_walk_of_an_item_beside_its_own_hash_does_not_crash() -> None:
    m = full_map()
    w = sysmap.walk(
        m,
        door="node",
        changed=[item("Billing"), item(sha("Billing"))],
        min_runs=1,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=[],
        declaration_changed=False,
    )
    sysmap.public_walk(w, m=m)  # two items become one: the walk's own rule merges equal items


# --- the receipt of a full pair and of its public pair --------------------------------------------


def test_receipt_of_the_public_pair_is_the_receipt_of_the_full_pair() -> None:
    m = with_remote(full_map(), "acme-billing")
    w = walk_of(m, "api")
    full = sysmap.receipt(w, m=m)
    public = sysmap.receipt(sysmap.public_walk(w, m=m), m=sysmap.public_map(m))
    assert json.loads(full)["walk"] == json.loads(public)["walk"] == w.id
    assert json.loads(full)["map"] == json.loads(public)["map"] == m.id
    assert json.loads(public)["counts"] == json.loads(full)["counts"]
    assert public == full


def test_receipts_agree_when_the_public_form_hashes_nothing() -> None:
    m = full_map()
    w = walk_of(m, "api")
    assert sysmap.receipt(sysmap.public_walk(w, m=m), m=sysmap.public_map(m)) == sysmap.receipt(
        w, m=m
    )


def test_receipt_of_a_public_pair_names_the_full_walk_and_the_full_map() -> None:
    m = with_remote(full_map(), "ledger")
    w = walk_of(m, "api")
    public_w, public_m = sysmap.public_walk(w, m=m), sysmap.public_map(m)
    assert public_w.id != w.id and public_m.id != m.id
    receipt = json.loads(sysmap.receipt(public_w, m=public_m))
    assert receipt["walk"] == w.id
    assert receipt["map"] == m.id


def test_receipt_of_a_full_pair_carries_the_maps_counts() -> None:
    m = with_remote(full_map(), "acme-billing")
    counts = json.loads(sysmap.receipt(walk_of(m, "api"), m=m))["counts"]
    assert counts.pop("unmatched_count") == 0
    assert counts == doc(m)["counts"]


def test_the_public_forms_and_the_receipt_are_what_the_reference_gives() -> None:
    # a second, independent writing of the rules, on a map with a name that is also a source
    m = with_remote(full_map(), "acme-billing", origin="partner", source="acme-billing")
    m = with_remote(m, "ledger", origin="partner", source="Acme-Billing")
    w = walk_of(m, "api", "acme-billing", "trace")
    public_m, public_w = sysmap.public_map(m), sysmap.public_walk(w, m=m)
    d, x = doc(m), doc(w)
    same(doc(public_m), ref.public_map(d))
    same(doc(public_w), {**ref.public_walk(x, m=d), "map": public_m.id})
    by_reference = ref.text_of(ref.receipt(x, m=d))
    assert sysmap.receipt(w, m=m) == by_reference
    assert ref.text_of(ref.receipt(doc(public_w), m=doc(public_m))) == by_reference
    assert sysmap.receipt(public_w, m=public_m) == by_reference


# --- functions that take a public map -------------------------------------------------------------


def _public() -> Any:
    return sysmap.public_map(with_remote(full_map(), "acme-billing"))


def test_walk_refuses_a_public_map() -> None:
    public = sysmap.public_map(full_map())
    with pytest.raises(ValueError, match="full map"):
        walk_of(public, "api")


def test_edges_from_spans_refuses_a_public_map() -> None:
    with pytest.raises(ValueError, match="full map"):
        sysmap.edges_from_spans(
            _public(),
            spans=[span(remote_service="payments-internal")],
            origin="trace",
            source="trace",
        )


def test_merge_refuses_a_public_map() -> None:
    with pytest.raises(ValueError, match="full map"):
        sysmap.merge(
            _public(),
            edges=[seen_edge("service:api", "service:payments-internal")],
            nodes=[seen_node("service", "payments-internal")],
        )


def test_layer_refuses_a_public_map() -> None:
    public = _public()
    run = sysmap.run_reach(public, scenario="vip-refund", at=span().at, tools=["wire-transfer"])
    with pytest.raises(ValueError, match="full map"):
        sysmap.layer(public, runs=[run], observes=["tool"])


def test_mark_stale_refuses_a_public_map() -> None:
    with pytest.raises(ValueError, match="full map"):
        sysmap.mark_stale(_public(), touched={}, changed_at={})


@pytest.mark.parametrize("call", ["edges_from_spans", "merge", "layer", "mark_stale"])
def test_a_refusal_of_a_public_map_is_not_an_invalid_map_and_shows_no_name(call: str) -> None:
    public = _public()
    calls: dict[str, Any] = {
        "edges_from_spans": lambda: sysmap.edges_from_spans(
            public, spans=[], origin="trace", source="trace"
        ),
        "merge": lambda: sysmap.merge(public, edges=[], nodes=[]),
        "layer": lambda: sysmap.layer(public, runs=[], observes=[]),
        "mark_stale": lambda: sysmap.mark_stale(public, touched={}, changed_at={}),
    }
    with pytest.raises(ValueError) as e:
        calls[call]()
    assert not isinstance(e.value, sysmap.InvalidMap)
    assert "public_map" in str(e.value), "the sentence says what to do instead"
    assert not any(name in str(e.value) for node in public.nodes for name in (node.name, node.id))


def test_mark_stale_on_a_full_map_sees_a_touched_citation() -> None:
    touched = {"app": [("api/server.py", span().at)]}
    stale = {e.stale for e in sysmap.mark_stale(full_map(), touched=touched, changed_at={}).edges}
    assert True in stale


# --- a map holds the fields of its own form -------------------------------------------------------


def _direct_public(**changes: object) -> Any:
    public = sysmap.public_map(full_map())
    return sysmap.SystemMap(
        form="public",
        full_id=public.full_id,
        system=public.system,
        environment=public.environment,
        observes=public.observes,
        nodes=tuple(changes.get("nodes", public.nodes)),  # type: ignore[arg-type]
        edges=tuple(changes.get("edges", public.edges)),  # type: ignore[arg-type]
        rows=public.rows,
        counts=public.counts,
    )


def _direct_full(m: Any, **changes: object) -> Any:
    return sysmap.SystemMap(
        form="full",
        full_id=None,
        system=m.system,
        environment=m.environment,
        observes=m.observes,
        nodes=tuple(changes.get("nodes", m.nodes)),  # type: ignore[arg-type]
        edges=tuple(changes.get("edges", m.edges)),  # type: ignore[arg-type]
        rows=m.rows,
        counts=m.counts,
    )


def test_public_map_built_directly_as_public_map_made_it_is_taken() -> None:
    assert _direct_public() == sysmap.public_map(full_map())


def test_public_map_built_directly_with_a_repo_and_paths_is_refused() -> None:
    public = sysmap.public_map(full_map())
    nodes = [
        replace(n, repo="secret-repo", paths=("src/secret.py",)) if n.kind == "agent" else n
        for n in public.nodes
    ]
    with pytest.raises(sysmap.InvalidMap):
        _direct_public(nodes=nodes)


def test_public_map_built_directly_with_files_and_a_key_is_refused() -> None:
    public = sysmap.public_map(full_map())
    nodes = [
        replace(
            n, versions=tuple(replace(v, files=("conf/x.toml",), key="a.b") for v in n.versions)
        )
        for n in public.nodes
    ]
    with pytest.raises(sysmap.InvalidMap):
        _direct_public(nodes=nodes)


def test_public_map_built_directly_with_citations_is_refused() -> None:
    m = full_map()
    with pytest.raises(sysmap.InvalidMap):
        _direct_public(edges=m.edges)


@pytest.mark.parametrize(
    ("field", "value"),
    [("repo", "secret-repo"), ("paths", ("src/secret.py",)), ("paths", ())],
)
def test_public_map_refuses_one_private_field_of_a_node(field: str, value: object) -> None:
    public = sysmap.public_map(full_map())
    nodes = [replace(n, **{field: value}) if n.kind == "agent" else n for n in public.nodes]
    with pytest.raises(sysmap.InvalidMap, match=f"public.*{field}") as e:
        _direct_public(nodes=nodes)
    assert "secret" not in str(e.value)


@pytest.mark.parametrize(
    ("field", "value"), [("files", ("conf/secret.toml",)), ("files", ()), ("key", "secret.key")]
)
def test_public_map_refuses_one_private_field_of_a_version(field: str, value: object) -> None:
    public = sysmap.public_map(full_map())
    assert any(n.versions for n in public.nodes)
    nodes = [
        replace(n, versions=tuple(replace(v, **{field: value}) for v in n.versions))
        for n in public.nodes
    ]
    with pytest.raises(sysmap.InvalidMap, match=f"public.*{field}") as e:
        _direct_public(nodes=nodes)
    assert "secret" not in str(e.value)


def test_public_map_refuses_an_empty_list_of_citations() -> None:
    public = sysmap.public_map(with_remote(full_map(), "ledger"))
    edges = [
        replace(e, origins=tuple(replace(o, cited=(), cited_count=0) for o in e.origins))
        for e in public.edges
    ]
    with pytest.raises(sysmap.InvalidMap, match="public.*cited"):
        sysmap.SystemMap(
            form="public",
            full_id=public.full_id,
            system=public.system,
            environment=public.environment,
            observes=public.observes,
            nodes=public.nodes,
            edges=tuple(edges),
            rows=public.rows,
            counts=public.counts,
        )


def test_full_map_built_directly_as_from_setup_made_it_is_taken() -> None:
    m = with_remote(full_map(), "ledger")
    assert _direct_full(m) == m


def test_full_map_built_directly_without_paths_is_refused() -> None:
    m = full_map()
    nodes = [replace(n, paths=None) for n in m.nodes]
    with pytest.raises(sysmap.InvalidMap, match="full.*paths"):
        _direct_full(m, nodes=nodes)


def test_full_map_built_directly_without_files_is_refused() -> None:
    m = full_map()
    assert any(n.versions for n in m.nodes)
    nodes = [
        replace(n, versions=tuple(replace(v, files=None) for v in n.versions)) for n in m.nodes
    ]
    with pytest.raises(sysmap.InvalidMap, match="full.*files"):
        _direct_full(m, nodes=nodes)


def test_full_map_built_directly_without_citations_is_refused() -> None:
    m = with_remote(full_map(), "ledger")
    edges = [
        replace(
            e,
            origins=tuple(replace(o, cited=None) if o.origin == "trace" else o for o in e.origins),
        )
        for e in m.edges
    ]
    with pytest.raises(sysmap.InvalidMap):
        _direct_full(m, edges=edges)


STORED_MAPS = sorted(
    path
    for path in FIX.rglob("*.json")
    if '"schema": "poisson.system_map/1"' in path.read_text(encoding="utf-8")[:200]
)


def test_the_stored_maps_are_the_four_this_test_knows() -> None:
    assert [str(path.relative_to(FIX)) for path in STORED_MAPS] == [
        "demo/map.json",
        "demo/printed-map.json",
        "public/demo-map.json",
        "public/platform-map.json",
    ]


@pytest.mark.parametrize("path", STORED_MAPS, ids=lambda path: str(path.relative_to(FIX)))
def test_every_stored_map_still_loads(path: Any) -> None:
    text = path.read_text(encoding="utf-8")
    if path.name.startswith("printed-"):
        # a printed document carries an illustrative id: it is read under the id of its own text
        held = json.loads(text)["id"]
        text = text.replace(f'"id": "{held}"', f'"id": "{own_id(text)}"', 1)
    m = sysmap.from_json(text)
    assert isinstance(m, sysmap.SystemMap)
    assert m.form == json.loads(text)["form"]
    assert sysmap.from_json(sysmap.to_json(m)) == m


@pytest.mark.parametrize("name", ["demo", "platform", "lab"])
def test_the_map_of_every_stored_declaration_is_built_and_made_public(name: str) -> None:
    m = mod_map(name, layer=name != "lab" or (FIX / "lab" / "runs.json").exists())
    assert m.form == "full"
    assert sysmap.from_json(sysmap.to_json(m)) == m
    public = sysmap.public_map(m)
    assert sysmap.from_json(sysmap.to_json(public)) == public
