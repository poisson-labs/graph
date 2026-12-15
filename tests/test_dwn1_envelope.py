"""The envelope, `poisson.downstream/1`: its keys and bytes, its reader, its counts and what it
never holds. DWN1.24 to DWN1.29.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D, G

K = b.SURFACE["keys"]


def answers(tmp_path: Path) -> dict[str, Any]:
    """A spread of answers that need no git: both doors, with and without runs, core and not,
    unmatched, unplaced, not on the map, several changed nodes, and a map file."""
    setup, repos = b.demo_checkouts(tmp_path / "demo")
    layer = b.FIX / "demo" / "layer.json"
    plat = b.checkout(tmp_path / "platform", "platform")
    lab = b.checkout(tmp_path / "lab", "lab")
    stored = tmp_path / "stored.json"
    stored.write_text(b.stored_map())
    p, k, c = repos["pricing-service"], repos["booking-service"], repos["cs-agents"]
    out = {
        "node": b.ask(b.node("pricing"), setup=setup, repos=repos),
        "node-runs": b.ask(b.node("pricing"), setup=setup, repos=repos, layer=layer),
        "node-core": b.ask(b.node("gpt-4.1-mini"), setup=setup, repos=repos, layer=layer),
        "node-missing": b.ask(b.node("pricng"), setup=setup, repos=repos, layer=layer),
        "files-two-nodes": b.ask(
            b.files(p / "app/a.py", k / "app/b.py"), setup=setup, repos=repos, layer=layer
        ),
        "files-three-nodes": b.ask(
            b.files(p / "app/a.py", k / "app/b.py", c / "x.py", pairs=[("nobody", "q.py")]),
            setup=setup,
            repos=repos,
            layer=layer,
        ),
        "files-unplaced": b.ask(
            b.files(tmp_path / "stray.py", p / "a.py"), setup=setup, repos=repos
        ),
        "files-unmatched": b.ask(
            b.files(plat / "Makefile", plat / "services/rates/x.py"),
            setup=plat / b.SETUP_NAME,
            home="platform",
            layer=b.FIX / "platform" / "layer.json",
        ),
        "platform-shared": b.ask(
            b.node("common"),
            setup=plat / b.SETUP_NAME,
            home="platform",
            layer=b.FIX / "platform" / "layer.json",
        ),
        "platform-lock": b.ask(
            b.node("platform-lock"),
            setup=plat / b.SETUP_NAME,
            home="platform",
            layer=b.FIX / "platform" / "layer.json",
        ),
        "lab-front": b.ask(
            b.node("front"),
            setup=lab / b.SETUP_NAME,
            home="mono",
            layer=b.FIX / "lab" / "layer.json",
        ),
        "lab-libs": b.ask(
            b.files(
                lab / "libs/a/x.py",
                lab / "libs/b/y.py",
                lab / "services/side/z.py",
                lab / "uv.lock",
            ),
            setup=lab / b.SETUP_NAME,
            home="mono",
            layer=b.FIX / "lab" / "layer.json",
        ),
        "map-file": b.ask(b.node("rates"), map_file=stored),
        "map-file-files": b.ask(
            b.files(pairs=[("platform", "libs/common/a.py"), ("platform", "zzz.txt")]),
            map_file=stored,
        ),
    }
    for name in (
        "q",
        "worker",
        "mem",
        "idx",
        "nightly",
        "llm",
        "sp",
        "store",
        "deep",
        "libc",
        "t_front",
        "recall",
        "gpt-x",
    ):
        out[f"lab-{name}"] = b.ask(
            b.node(name), setup=lab / b.SETUP_NAME, home="mono", layer=b.FIX / "lab" / "layer.json"
        )
    return out


# --- DWN1.24 ---------------------------------------------------------------------------------------


def test_dwn1_24_the_envelope_s_keys_are_the_documented_in_their_order_at_every_level(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        got = b.doc(answer)
        assert list(got) == K["envelope"], name
        assert (
            list(got["asked"]) == K["asked"]
            and list(got["layer"]) == K["layer"]
            and list(got["counts"]) == K["counts"]
        )
        assert all(list(entry) == K["asked.repos"] for entry in got["asked"]["repos"])
        assert all(list(entry) == K["asked.unplaced"] for entry in got["asked"]["unplaced"])
        assert got["asked"]["files"] is None or list(got["asked"]["files"]) == K["asked.files"]
        assert (
            list(got["counts"]["scenarios"]) == K["counts.scenarios"]
            and list(got["counts"]["files"]) == K["counts.files"]
        )
        assert list(got["counts"]["repos"]) == K["counts.repos"]
        assert (
            list(got["counts"]["changed_by_kind"]) == ref.KINDS10 == list(got["counts"]["reaches"])
        )
        assert (
            list(got["counts"]["scenarios"]["unknown_by_reason"])
            == ref.REASONS8
            == list(G().UNKNOWN_REASONS)
        )
        assert list(got["counts"]["statuses"]) == ref.STATUSES4 == list(G().STATUSES)
        assert got["schema"] == "poisson.downstream/1" == D().DOWNSTREAM_FORMAT
        assert got["declared"] is None or list(got["declared"]) == sorted(got["declared"])


def test_dwn1_24_the_three_gr1_documents_are_embedded_as_their_own_bytes_each_with_its_own_id(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        text = D().to_json(answer)
        raw = ref.raw_values(text)
        assert list(raw) == K["envelope"], name
        assert raw["walk"] == G().to_json(answer.walk) and raw["map"] == G().to_json(answer.map)
        assert raw["receipt"] == G().receipt(answer.walk, m=answer.map) == answer.receipt
        assert (
            text.count(raw["walk"]) == 1
            and text.count(raw["map"]) == 1
            and text.count(raw["receipt"]) == 1
        )
        assert text.endswith(
            ', "receipt": '
            + raw["receipt"]
            + ', "walk": '
            + raw["walk"]
            + ', "map": '
            + raw["map"]
            + "}"
        )
        ids = {key: ref.id_of(raw[key]) for key in ("walk", "map", "receipt")}
        assert ids["walk"] == answer.walk.id and ids["map"] == answer.map.id
        receipt = json.loads(raw["receipt"])
        assert (
            receipt["walk"] == ids["walk"]
            and receipt["map"] == ids["map"]
            and json.loads(raw["walk"])["map"] == ids["map"]
        )


def test_dwn1_24_the_envelope_s_id_follows_gr1_s_rule_over_its_own_text_and_the_text_follows_gr1_s_byte_rules(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        text = D().to_json(answer)
        assert re.match(
            r'\{"schema": "poisson\.downstream/1", "id": "[0-9a-f]{16}", "asked": \{', text
        ), name
        assert ref.id_of(text) == answer.id == json.loads(text)["id"]
        assert "\n" not in text and text.isascii()
        head = {k: v for k, v in json.loads(text).items() if k not in ("receipt", "walk", "map")}
        assert text.startswith(ref.dumps(head)[:-1] + ', "receipt": ')
        assert (
            len({answer.id, answer.walk.id, answer.map.id, json.loads(answer.receipt)["id"]}) == 4
        )


def test_dwn1_24_a_name_outside_ascii_is_written_with_escapes(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    answer = b.ask(b.node("prïcing ünknown"), setup=setup, repos=repos)
    text = D().to_json(answer)
    assert (
        text.isascii()
        and "pr\\u00efcing \\u00fcnknown" in text
        and b.doc(answer)["asked"]["name"] == "prïcing ünknown"
    )
    assert D().from_json(text) == answer


# --- DWN1.25 ---------------------------------------------------------------------------------------


def test_dwn1_25_reading_an_envelope_back_gives_the_answer(tmp_path: Path) -> None:
    for name, answer in answers(tmp_path).items():
        text = D().to_json(answer)
        back = D().from_json(text)
        assert back == answer, name
        assert D().to_json(back) == text and back.id == answer.id
        assert (
            back.walk == answer.walk and back.map == answer.map and back.receipt == answer.receipt
        )
        assert (
            isinstance(back, D().Answer)
            and isinstance(back.asked, D().Asked)
            and isinstance(back.counts, D().Tally)
            and isinstance(back.layer, D().LayerUse)
        )


def _texts(tmp_path: Path) -> tuple[str, str]:
    got = answers(tmp_path)
    return D().to_json(got["files-three-nodes"]), D().to_json(got["platform-shared"])


def test_dwn1_25_reading_refuses_a_wrong_id_on_any_of_the_four_documents(tmp_path: Path) -> None:
    text, _ = _texts(tmp_path)
    raw = ref.raw_values(text)
    own = json.loads(text)["id"]
    wrong = text.replace(own, "0" * 16 if own != "0" * 16 else "1" * 16, 1)
    with pytest.raises(b.refusals()):
        D().from_json(wrong)
    with pytest.raises(b.refusals()):
        D().from_json(text.replace('"min_runs": 30', '"min_runs": 31', 1))
    for key in ("walk", "map", "receipt"):
        inner = json.loads(raw[key])["id"]
        tampered = raw[key].replace(inner, "f" * 16 if inner != "f" * 16 else "e" * 16, 1)
        with pytest.raises(b.refusals()):
            D().from_json(ref.rebuild(text, **{key: tampered}))
    edited_walk = raw["walk"].replace('"min_runs": 30', '"min_runs": 29', 1)
    assert edited_walk != raw["walk"]
    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, walk=edited_walk))
    edited_map = raw["map"].replace('"environment": "local"', '"environment": "other"', 1)
    assert edited_map != raw["map"]
    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, map=edited_map))


def test_dwn1_25_reading_refuses_a_walk_that_is_not_its_map_s(tmp_path: Path) -> None:
    text, other = _texts(tmp_path)
    foreign = ref.raw_values(other)
    assert D().from_json(ref.rebuild(text)) == D().from_json(text)
    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, map=foreign["map"]))
    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, walk=foreign["walk"]))


@pytest.mark.parametrize(
    "key", ["schema", "asked", "layer", "counts", "declared", "receipt", "walk", "map"]
)
def test_dwn1_25_reading_requires_every_key(key: str, tmp_path: Path) -> None:
    text, _ = _texts(tmp_path)
    if key in ("receipt", "walk", "map"):
        values = ref.raw_values(text)
        head = {k: json.loads(v) for k, v in values.items() if k not in ("receipt", "walk", "map")}
        head["id"] = ""
        tail = "".join(f', "{k}": {values[k]}' for k in ("receipt", "walk", "map") if k != key)
        cut = ref.seal(ref.dumps(head)[:-1] + tail + "}")
    else:

        def drop(head: dict[str, Any]) -> None:
            del head[key]

        cut = ref.rebuild(text, drop)
    with pytest.raises(b.refusals()):
        D().from_json(cut)


@pytest.mark.parametrize(
    "where,key",
    [("asked", k) for k in K["asked"]]
    + [("layer", k) for k in K["layer"]]
    + [("counts", k) for k in K["counts"]],
)
def test_dwn1_25_reading_requires_every_key_of_asked_layer_and_counts(
    where: str, key: str, tmp_path: Path
) -> None:
    text, _ = _texts(tmp_path)

    def drop(head: dict[str, Any]) -> None:
        del head[where][key]

    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, drop))


WORDS = [
    ("asked", "ask", "banana"),
    ("asked", "door", "changes"),
    ("asked", "home_from", "guess"),
    ("asked", "declaration_from", "disk"),
    ("asked", "base_from", "main"),
    ("layer", "state", "fresh"),
    ("layer", "core_changed_at_from", "clock"),
]


@pytest.mark.parametrize("where,key,word", WORDS)
def test_dwn1_25_reading_refuses_an_unknown_word_of_a_closed_list(
    where: str, key: str, word: str, tmp_path: Path
) -> None:
    text, _ = _texts(tmp_path)

    def say(head: dict[str, Any]) -> None:
        head[where][key] = word

    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, say))


def test_dwn1_25_reading_refuses_an_unknown_reason_for_a_repo_not_looked_at_or_a_file_unplaced(
    tmp_path: Path,
) -> None:
    got = answers(tmp_path)
    text = D().to_json(got["files-unplaced"])

    def repo_reason(head: dict[str, Any]) -> None:
        head["asked"]["repos"][0]["reason"] = "asleep"

    def file_reason(head: dict[str, Any]) -> None:
        head["asked"]["unplaced"][0]["reason"] = "lost"

    for edit in (repo_reason, file_reason):
        with pytest.raises(b.refusals()):
            D().from_json(ref.rebuild(text, edit))


def test_dwn1_25_reading_ignores_an_unknown_key(tmp_path: Path) -> None:
    text, _ = _texts(tmp_path)
    answer = D().from_json(text)

    def top(head: dict[str, Any]) -> None:
        head["later"] = {"anything": [1, 2, 3]}

    def inside(head: dict[str, Any]) -> None:
        head["asked"]["later"] = "x"
        head["layer"]["later"] = None
        head["counts"]["later"] = 0
        head["asked"]["repos"][0]["later"] = True

    for edit in (top, inside):
        back = D().from_json(ref.rebuild(text, edit))
        assert (
            back.walk == answer.walk and back.map == answer.map and back.receipt == answer.receipt
        )
        assert back.layer == answer.layer and back.declared == answer.declared
        assert json.loads(D().to_json(back))["asked"]["ask"] == "files"


def test_dwn1_25_a_newer_major_is_cs1_s_newer_format_and_another_schema_is_refused(
    tmp_path: Path,
) -> None:
    text, _ = _texts(tmp_path)

    def newer(head: dict[str, Any]) -> None:
        head["schema"] = "poisson.downstream/2"

    def other(head: dict[str, Any]) -> None:
        head["schema"] = "poisson.graph/1"

    with pytest.raises(pu.NewerFormat):
        D().from_json(ref.rebuild(text, newer))
    with pytest.raises(b.refusals()):
        D().from_json(ref.rebuild(text, other))
    for junk in (
        "",
        "{}",
        "[]",
        "not json",
        text[:-1],
        text + " ",
        " " + text,
        text.replace(", ", ",", 1),
    ):
        with pytest.raises(b.refusals()):
            D().from_json(junk)
    with pytest.raises(TypeError):
        D().to_json({"schema": "poisson.downstream/1"})


# --- DWN1.26 ---------------------------------------------------------------------------------------


def test_dwn1_26_every_count_is_its_definition_recomputed_from_the_walk_and_the_map(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        got = b.doc(answer)
        want = ref.counts(
            got["walk"], got["map"], files=got["asked"]["files"], repo_entries=got["asked"]["repos"]
        )
        assert got["counts"] == want, name
        assert ref.dumps(got["counts"]) == ref.dumps(want), name


def test_dwn1_26_the_counts_the_receipt_also_holds_are_equal_to_the_receipt_s(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        got = b.doc(answer)
        receipt, counts = got["receipt"], got["counts"]
        assert counts["statuses"] == receipt["statuses"], name
        assert {o: counts["scenarios"][o] for o in ("reached", "not_seen", "unknown")} == receipt[
            "outcomes"
        ], name
        assert (
            counts["not_on_map"] == receipt["not_on_map"]
            and counts["connected"] == receipt["connected"]
        )
        assert counts["unmatched_paths"] == receipt["counts"]["unmatched_count"]


def test_dwn1_26_the_three_outcome_counts_add_up_to_the_total_when_connected_and_are_zero_when_not(
    tmp_path: Path,
) -> None:
    seen = set()
    for name, answer in answers(tmp_path).items():
        s = b.doc(answer)["counts"]["scenarios"]
        seen.add(s["classified"])
        assert s["classified"] is answer.walk.connected
        assert s["reached"] + s["not_seen"] + s["unknown"] == (
            s["total"] if answer.walk.connected else 0
        ), name
        assert (
            sum(s["unknown_by_reason"].values()) == s["unknown"]
            and 0 <= s["with_runs"] <= s["total"]
        )
        assert s["total"] == sum(
            1 for n in answer.map.nodes if n.kind == "scenario" and "declared" in n.origins
        )
    assert seen == {True, False}


def test_dwn1_26_an_outcome_is_counted_once_for_the_walk_as_a_whole_however_many_nodes_changed(
    tmp_path: Path,
) -> None:
    got = b.doc(answers(tmp_path)["files-three-nodes"])
    assert got["counts"]["changed"] == 3 and len(got["walk"]["changed"]) == 3
    assert all(len(s["per_change"]) == 3 for s in got["walk"]["scenarios"])
    assert got["counts"]["scenarios"]["reached"] == 2 == got["counts"]["scenarios"]["total"]
    two = b.doc(answers(tmp_path / "again")["files-two-nodes"])
    assert (
        two["counts"]["changed"] == 2
        and two["counts"]["scenarios"]["reached"] == 2
        and two["counts"]["scenarios"]["not_seen"] == 0
    )


def test_dwn1_26_reaches_never_counts_a_changed_node_and_changed_counts_each_node_once(
    tmp_path: Path,
) -> None:
    one = b.doc(answers(tmp_path / "x")["node"])
    assert (
        one["counts"]["reaches"]["service"] == 0
        and one["counts"]["reaches"]["tool"] == 1
        and one["counts"]["changed_by_kind"]["service"] == 1
    )
    core = b.doc(answers(tmp_path / "y")["node-core"])
    assert (
        core["counts"]["reaches"]["model"] == 0
        and core["counts"]["reaches"]["agent"] == 1
        and core["counts"]["reaches"]["tool"] == 2
    )


def test_dwn1_26_the_lists_lengths_and_the_repo_counts_are_what_the_documents_hold(
    tmp_path: Path,
) -> None:
    lab = {
        n: b.doc(a)["counts"] for n, a in answers(tmp_path / "z").items() if n.startswith("lab-")
    }
    assert (
        any(c["pending"] for c in lab.values())
        or any(c["dead_ends"] for c in lab.values())
        or any(c["cycles"] for c in lab.values())
    )


# --- DWN1.27 ---------------------------------------------------------------------------------------


def test_dwn1_27_declared_holds_exactly_the_nodes_made_from_a_depends_table_each_with_its_own_cited_sorted(
    tmp_path: Path,
) -> None:
    got = b.doc(answers(tmp_path)["node"])
    assert got["declared"] == {
        "agent:cs-agents": ["cs-agents:python-backend/airline/tools.py:299"],
        "model:agent-model": ["cs-agents:python-backend/airline/agents.py:49"],
        "model:customer-model": ["cs-agents:poisson.toml:30"],
        "service:booking": ["booking-service:app/routes.py:12"],
        "service:pricing": ["pricing-service:app/routes.py:40"],
    }
    assert list(got["declared"]) == sorted(got["declared"])
    assert not [k for k in got["declared"] if k.startswith(("tool:", "scenario:"))]
    on_edges = {
        c["at"] for e in got["map"]["edges"] for o in e["origins"] for c in (o.get("cited") or [])
    }
    assert "cs-agents:poisson.toml:30" not in on_edges, (
        "the demo's customer-model is cited on no edge: that is why `declared` exists"
    )
    assert (
        "cs-agents:python-backend/airline/tools.py:310" in on_edges
        and "cs-agents:python-backend/airline/tools.py:310" not in sum(got["declared"].values(), [])
    )


@pytest.mark.parametrize(
    "file,home",
    [
        ("demo/poisson.toml", "cs-agents"),
        ("platform/poisson.toml", "platform"),
        ("lab/poisson.toml", "mono"),
        ("today/several.toml", "cs-agents"),
        ("today/one-dependency.toml", None),
        ("today/no-depends.toml", None),
    ],
)
def test_dwn1_27_declared_is_each_table_s_cited_as_written_and_a_node_with_no_table_is_not_in_it(
    file: str, home: Any, tmp_path: Path
) -> None:
    root = b.checkout(tmp_path / "h")
    b.place_setup(root, file)
    answer = b.ask(b.node("x"), setup=root / b.SETUP_NAME, home=home)
    depends = ref.setup_parts(b.text(file))[1]
    want = {f"{t['kind']}:{n}": sorted(t.get("cited", [])) for n, t in depends.items()}
    assert b.doc(answer)["declared"] == dict(sorted(want.items()))
    assert {k: list(v) for k, v in answer.declared.items()} == want
    ids = {n.id for n in answer.map.nodes}
    assert set(want) <= ids and len(want) == len(depends)
    if not any(t.get("kind") == "agent" for t in depends.values()):
        assert not [k for k in want if k.startswith("agent:")] and [
            i for i in ids if i.startswith("agent:")
        ]


def test_dwn1_27_a_cited_list_written_out_of_order_is_sorted_and_declared_is_null_with_a_map_file(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "h")
    text = b.text("today/one-dependency.toml")
    (root / b.SETUP_NAME).write_text(
        text.replace(
            'cited = ["cs-agents:python-backend/airline/tools.py:310", "pricing-service:app/routes.py:40"]',
            'cited = ["pricing-service:app/routes.py:40", "cs-agents:python-backend/airline/tools.py:310"]',
        )
    )
    assert b.doc(b.ask(b.node("pricing"), setup=root / b.SETUP_NAME))["declared"] == {
        "service:pricing": [
            "cs-agents:python-backend/airline/tools.py:310",
            "pricing-service:app/routes.py:40",
        ]
    }
    got = answers(tmp_path / "more")
    assert (
        got["map-file"].declared is None
        and b.doc(got["map-file"])["declared"] is None
        and b.doc(got["map-file-files"])["declared"] is None
    )


# --- DWN1.28, DWN1.29 --------------------------------------------------------------------------------


def test_dwn1_28_the_same_inputs_give_the_same_bytes(tmp_path: Path) -> None:
    first = {name: D().to_json(a) for name, a in answers(tmp_path).items()}
    second = {name: D().to_json(a) for name, a in answers(tmp_path).items()}
    assert first == second
    elsewhere = {
        name: D().to_json(a)
        for name, a in answers(tmp_path / "moved" / "to" / "another" / "place").items()
    }
    assert elsewhere == first, "where the checkouts are on this machine changed the answer"


def test_dwn1_29_the_envelope_holds_no_absolute_path_and_no_checkout_s_location(
    tmp_path: Path,
) -> None:
    base = tmp_path / "MARKED-PATH-77aa" / "home of someone"
    for name, answer in answers(base).items():
        text = D().to_json(answer)
        assert (
            "MARKED-PATH-77aa" not in text
            and str(tmp_path) not in text
            and "home of someone" not in text
        ), name
        for value in _strings(json.loads(text)):
            assert not value.startswith(("/", "~", "file:")) and not re.match(
                r"[A-Za-z]:\\", value
            ), f"{name}: {value[:60]}"


def _strings(value: Any) -> Any:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def test_dwn1_29_an_envelope_for_a_node_or_a_files_ask_holds_no_commit_and_no_ref(
    tmp_path: Path,
) -> None:
    for name, answer in answers(tmp_path).items():
        asked = b.doc(answer)["asked"]
        assert (
            asked["since"],
            asked["base"],
            asked["head"],
            asked["merge_bases"],
            asked["base_from"],
        ) == (None, None, None, None, None), name
        assert all(r["compared_from"] is None for r in asked["repos"])
