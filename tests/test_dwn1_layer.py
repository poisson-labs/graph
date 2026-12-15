"""The run layer, `poisson.run_layer/1`: its bytes, its writer, its reader, and what it does to
an answer. DWN1.8, 9, 10, 51, 52, 53 (the writer's half) and 54.
"""

from __future__ import annotations

import inspect
import json
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import poisson_graph as pu
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D, G

DEMO = b.text("demo/poisson.toml")
GOOD = b.text("layers/good.json")
T0 = datetime(2026, 11, 12, 11, 0, 0, tzinfo=UTC)


def run(
    scenario: str = "refund_request",
    minute: int = 0,
    tools: Any = ("quote_refund",),
    count: int = 1,
    at: Any = None,
) -> Any:
    return D().LayerRun(
        scenario=scenario,
        at=at if at is not None else T0 + timedelta(minutes=minute),
        tools=tuple(tools),
        count=count,
    )


def plain(layer_run: Any) -> dict[str, Any]:
    return {
        "scenario": layer_run.scenario,
        "at": layer_run.at,
        "tools": list(layer_run.tools),
        "count": layer_run.count,
    }


def write(
    path: Path,
    runs: Any,
    *,
    system: Any = "cs-agents",
    environment: Any = "local",
    core_changed_at: Any = None,
) -> str:
    return D().write_layer(
        str(path),
        system=system,
        environment=environment,
        core_changed_at=core_changed_at,
        runs=runs,
    )


def layered(tmp_path: Path, file: str, name: str = "booking", **kw: Any) -> Any:
    setup, _ = b.demo_checkouts(tmp_path)
    return b.ask(b.node(name), setup=setup, home="cs-agents", layer=b.FIX / file, **kw)


# --- DWN1.8 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "example,home", [("demo", "cs-agents"), ("platform", "platform"), ("lab", "mono")]
)
def test_dwn1_08_with_a_run_layer_the_map_is_layer_over_one_run_reach_per_run_counted_observing_tools_only(
    example: str, home: str, tmp_path: Path
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), example)
    text = b.text(f"{example}/poisson.toml")
    layer = b.read(f"{example}/layer.json")
    answer = b.ask(b.node(home), setup=setup, home=home, layer=b.FIX / example / "layer.json")
    want = ref.with_layer(ref.setup_map(text, home=home), layer)
    assert answer.map == want and G().to_json(answer.map) == G().to_json(want)
    assert answer.map.observes == ("tool",) and sum(row.runs for row in answer.map.rows) >= 1
    got = b.doc(answer)["layer"]
    assert (
        got["state"] == "read"
        and got["id"] == layer["id"]
        and got["runs"] == sum(e["count"] for e in layer["runs"])
    )
    assert got["scenarios"] == len({e["scenario"] for e in layer["runs"]})
    assert got["since"] == min(e["at"] for e in layer["runs"]) and got["last_at"] == max(
        e["at"] for e in layer["runs"]
    )


def test_dwn1_08_a_run_s_count_is_that_many_runs(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    counted = tmp_path / "a" / "layer.json"
    apart = tmp_path / "b" / "layer.json"
    write(
        counted,
        [
            run("refund_request", 0, ["quote_refund"], 31),
            run("flight_cancellation", 1, ["faq_lookup_tool"], 40),
        ],
    )
    write(
        apart,
        [run("refund_request", 0, ["quote_refund"], 1)] * 31
        + [run("flight_cancellation", 1, ["faq_lookup_tool"], 1)] * 40,
    )
    assert counted.read_text() == apart.read_text()
    answer = b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=counted)
    assert {row.scenario: row.runs for row in answer.map.rows} == {
        "refund_request": 31,
        "flight_cancellation": 40,
    }
    got = b.doc(answer)
    assert got["layer"]["runs"] == 71
    assert {s["scenario"]: (s["outcome"], s["runs"]) for s in got["walk"]["scenarios"]} == {
        "refund_request": ("not_seen", 31),
        "flight_cancellation": ("not_seen", 40),
    }
    once = tmp_path / "c" / "layer.json"
    write(
        once,
        [
            run("refund_request", 0, ["quote_refund"], 1),
            run("flight_cancellation", 1, ["faq_lookup_tool"], 1),
        ],
    )
    few = b.doc(b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=once))
    assert {s["outcome"] for s in few["walk"]["scenarios"]} == {"unknown"} and {
        s["reason"] for s in few["walk"]["scenarios"]
    } == {"too_few_runs"}


def test_dwn1_08_a_run_layer_with_no_runs_is_read_and_every_scenario_off_the_core_is_unknown_no_runs(
    tmp_path: Path,
) -> None:
    answer = layered(tmp_path, "layers/no-runs.json", "pricing")
    got = b.doc(answer)
    assert (
        got["layer"]["state"] == "read"
        and got["layer"]["runs"] == 0
        and got["layer"]["since"] is None
        and got["layer"]["id"] == b.read("layers/no-runs.json")["id"]
    )
    assert answer.map.rows == () and answer.map.observes == ("tool",)
    assert {(s["outcome"], s["reason"]) for s in got["walk"]["scenarios"]} == {
        ("unknown", "no_runs")
    }
    assert D().to_json(answer) == ref.envelope(
        ask="node",
        setup=DEMO,
        name="pricing",
        home="cs-agents",
        home_from="home",
        layer=b.text("layers/no-runs.json"),
    )


def test_dwn1_08_a_run_layer_written_under_an_older_setup_gives_unlisted_rows_and_undeclared_tool_never_not_seen(
    tmp_path: Path,
) -> None:
    answer = layered(tmp_path, "layers/old-names.json", "booking")
    got = b.doc(answer)
    assert D().to_json(answer) == ref.envelope(
        ask="node",
        setup=DEMO,
        name="booking",
        home="cs-agents",
        home_from="home",
        layer=b.text("layers/old-names.json"),
    )
    assert got["map"]["counts"]["unlisted_rows"] == 1
    by = {s["scenario"]: (s["outcome"], s["reason"]) for s in got["walk"]["scenarios"]}
    assert by == {
        "refund_request": ("unknown", "undeclared_tool"),
        "flight_cancellation": ("not_seen", None),
    }
    assert got["layer"]["runs"] == 90 and got["layer"]["scenarios"] == 3


def test_dwn1_08_the_walk_s_stale_time_is_the_run_layer_s_when_none_is_given(
    tmp_path: Path,
) -> None:
    answer = layered(tmp_path, "layers/good.json", "booking")
    assert answer.walk.core_changed_at == datetime(2026, 11, 12, 10, 30, tzinfo=UTC)
    assert D().to_json(answer) == ref.envelope(
        ask="node", setup=DEMO, name="booking", home="cs-agents", home_from="home", layer=GOOD
    )


# --- DWN1.9, DWN1.51, DWN1.54: the reader's refusals ------------------------------------------

READ_REFUSALS = {
    "cut-short": "damaged",
    "hand-edited": "damaged",
    "not-this-format": "damaged",
    "not-json": "damaged",
    "observes-service": "damaged",
    "observes-nothing": "damaged",
    "equal-entries": "damaged",
    "count-zero": "damaged",
    "count-not-whole": "damaged",
    "out-of-order": "damaged",
    "tools-unsorted": "damaged",
    "time-not-utc": "damaged",
    "key-missing": "damaged",
    "too-many": "too_many_runs",
}
ASK_REFUSALS = {
    **READ_REFUSALS,
    "other-system": "other_system",
    "other-environment": "other_environment",
}


def test_the_layer_fixtures_are_all_named_here() -> None:
    named = {
        *ASK_REFUSALS,
        "good",
        "no-runs",
        "newer",
        "unknown-key",
        "old-names",
        "at-the-bound",
        "quiet-early",
        "quiet-no-time",
    }
    assert {n[:-5] for n in b.names("layers", ".json")} == named


@pytest.mark.parametrize("name", sorted(READ_REFUSALS))
def test_dwn1_09_54_read_layer_refuses_a_damaged_file_with_its_reason(name: str) -> None:
    with pytest.raises(D().LayerError) as caught:
        D().read_layer(str(b.FIX / "layers" / f"{name}.json"))
    assert caught.value.reason == READ_REFUSALS[name]
    with pytest.raises(
        b.refusals()
    ):  # `from_json` cannot tell that a text that is no layer was meant as one
        D().from_json(b.text(f"layers/{name}.json"))


@pytest.mark.parametrize("name", sorted(ASK_REFUSALS))
@pytest.mark.parametrize("name_asked", ["pricing", "gpt-4.1-mini", "pricng"])
def test_dwn1_09_a_refused_run_layer_is_never_read_as_no_runs(
    name: str, name_asked: str, tmp_path: Path
) -> None:
    with pytest.raises(D().LayerError) as caught:
        layered(tmp_path, f"layers/{name}.json", name_asked)
    assert caught.value.reason == ASK_REFUSALS[name]


def test_dwn1_09_a_run_layer_missing_at_the_path_given_is_refused_not_found(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    for missing in (
        tmp_path / "no" / "such" / "layer.json",
        tmp_path / "cs-agents" / ".poisson" / "upstream" / "layer.json",
    ):
        with pytest.raises(D().LayerError) as caught:
            b.ask(b.node("pricing"), setup=setup, home="cs-agents", layer=missing)
        assert caught.value.reason == "not_found"
        with pytest.raises(D().LayerError) as direct:
            D().read_layer(str(missing))
        assert direct.value.reason == "not_found"


def test_dwn1_09_a_newer_major_is_cs1_s_newer_format(tmp_path: Path) -> None:
    with pytest.raises(pu.NewerFormat):
        D().read_layer(str(b.FIX / "layers" / "newer.json"))
    with pytest.raises(pu.NewerFormat):
        layered(tmp_path, "layers/newer.json")


def test_dwn1_09_a_run_layer_of_the_same_system_under_another_environment_s_ask_is_refused(
    tmp_path: Path,
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    with pytest.raises(D().LayerError) as caught:
        b.ask(
            b.node("pricing"),
            setup=setup,
            home="cs-agents",
            layer=b.FIX / "layers" / "good.json",
            environment="production",
        )
    assert caught.value.reason == "other_environment"
    other = b.place_setup(b.checkout(tmp_path / "plat"), "platform")
    with pytest.raises(D().LayerError) as caught:
        b.ask(b.node("rates"), setup=other, home="platform", layer=b.FIX / "layers" / "good.json")
    assert caught.value.reason == "other_system"


def test_dwn1_09_every_key_must_be_present_and_an_unknown_key_is_ignored() -> None:
    good, extra = (
        D().read_layer(str(b.FIX / "layers" / "good.json")),
        D().read_layer(str(b.FIX / "layers" / "unknown-key.json")),
    )
    assert (
        good == extra
        and good.system == "cs-agents"
        and len(good.runs) == len(json.loads(GOOD)["runs"])
    )
    for key in ref.LAYER_KEYS[2:]:

        def drop(document: dict[str, Any], key: str = key) -> None:
            del document[key]

        with pytest.raises(D().LayerError) as caught:
            D().from_json(ref.resealed(GOOD, drop))
        assert caught.value.reason == "damaged"
    for key in ref.RUN_KEYS:

        def drop_in_run(document: dict[str, Any], key: str = key) -> None:
            del document["runs"][0][key]

        with pytest.raises(D().LayerError):
            D().from_json(ref.resealed(GOOD, drop_in_run))


def test_dwn1_10_a_file_with_one_character_changed_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "layer" / "layer.json"
    write(
        target,
        [
            run("refund_request", 0, ["quote_refund"], 2),
            run("flight_cancellation", 5, ["faq_lookup_tool", "get_trip_details"], 1),
        ],
        core_changed_at=T0 - timedelta(hours=1),
    )
    text = target.read_text()
    assert D().read_layer(str(target)).runs
    for at in range(len(text)):
        swap = "x" if text[at] != "x" else "y"
        if text[at].isdigit():
            swap = "7" if text[at] != "7" else "8"
        changed = tmp_path / "changed.json"
        changed.write_text(text[:at] + swap + text[at + 1 :])
        with pytest.raises((D().LayerError, pu.NewerFormat)):
            D().read_layer(str(changed))
    for cut in (1, len(text) // 3, len(text) - 1):
        (tmp_path / "cut.json").write_text(text[:cut])
        with pytest.raises(D().LayerError):
            D().read_layer(str(tmp_path / "cut.json"))


# --- DWN1.10, DWN1.51, DWN1.54: the writer ------------------------------------------------------


def test_dwn1_10_write_layer_writes_the_format_s_bytes_and_returns_the_file_s_id(
    tmp_path: Path,
) -> None:
    target = tmp_path / "x" / "layer.json"
    runs = [
        run("refund_request", 3, ["quote_refund", "get_trip_details"], 2),
        run("flight_cancellation", 1, ["faq_lookup_tool"], 5),
        run("refund_request", 3, [], 1),
    ]
    when = datetime(2026, 11, 12, 9, 0, 0, 250000, tzinfo=UTC)
    got = write(target, runs, core_changed_at=when)
    text = target.read_text()
    assert text == ref.layer_text(
        system="cs-agents", environment="local", core_changed_at=when, runs=[plain(x) for x in runs]
    )
    assert got == ref.id_of(text) == json.loads(text)["id"] and "\n" not in text and text.isascii()
    document = json.loads(text)
    assert (
        list(document) == ref.LAYER_KEYS
        and [list(e) for e in document["runs"]] == [ref.RUN_KEYS] * 3
    )
    assert (
        document["observes"] == ["tool"]
        and document["schema"] == "poisson.run_layer/1"
        and document["core_changed_at"] == "2026-11-12T09:00:00.250000Z"
    )
    assert [(e["scenario"], e["at"], e["tools"]) for e in document["runs"]] == [
        ("flight_cancellation", "2026-11-12T11:01:00Z", ["faq_lookup_tool"]),
        ("refund_request", "2026-11-12T11:03:00Z", []),
        ("refund_request", "2026-11-12T11:03:00Z", ["get_trip_details", "quote_refund"]),
    ]


def test_dwn1_10_a_name_outside_ascii_is_written_with_escapes(tmp_path: Path) -> None:
    target = tmp_path / "x" / "layer.json"
    write(target, [run("réservé", 0, ["outil_é", "tool"], 1)], system="système")
    text = target.read_text()
    assert (
        text.isascii()
        and "\\u00e9" in text
        and text
        == ref.layer_text(
            system="système",
            runs=[{"scenario": "réservé", "at": T0, "tools": ["outil_é", "tool"], "count": 1}],
        )
    )
    assert D().read_layer(str(target)).runs[0].scenario == "réservé"


def test_dwn1_10_54_the_same_runs_in_any_order_and_split_any_way_give_the_same_bytes(
    tmp_path: Path,
) -> None:
    a = [
        run("s1", 0, ["t1", "t2"], 3),
        run("s1", 0, ["t2"], 2),
        run("s2", 4, [], 1),
        run("s1", 9, ["t1"], 4),
    ]
    b_ = [
        run("s1", 9, ["t1"], 1),
        run("s2", 4, [], 1),
        run("s1", 0, ["t2", "t1", "t2"], 1),
        run("s1", 9, ["t1"], 3),
        run("s1", 0, ["t2"], 1),
        run("s1", 0, ["t1", "t2"], 2),
        run("s1", 0, ("t2",), 1),
    ]
    first, second, third = (
        tmp_path / "1" / "l.json",
        tmp_path / "2" / "l.json",
        tmp_path / "3" / "l.json",
    )
    ids = {write(first, a), write(second, b_), write(third, iter(reversed(b_)))}
    assert first.read_text() == second.read_text() == third.read_text() and len(ids) == 1
    back = D().read_layer(str(second))
    assert back.runs == (
        run("s1", 0, ["t1", "t2"], 3),
        run("s1", 0, ["t2"], 2),
        run("s1", 9, ["t1"], 4),
        run("s2", 4, [], 1),
    )
    assert (
        back.system == "cs-agents"
        and back.environment == "local"
        and back.core_changed_at is None
        and back.id == ids.pop()
    )


SCENARIOS, TOOLS = ["s1", "s2", "s3"], ["t1", "t2", "t3", "t4"]
RUNS = st.lists(
    st.tuples(
        st.sampled_from(SCENARIOS),
        st.integers(0, 4),
        st.lists(st.sampled_from(TOOLS), max_size=3),
        st.integers(1, 6),
    ),
    max_size=12,
)


@settings(max_examples=60, deadline=None)
@given(runs=RUNS, data=st.data())
def test_dwn1_10_any_runs_handed_over_in_any_order_and_split_any_way_give_the_same_bytes_and_read_back_merged(
    runs: list[Any], data: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    base = tmp_path_factory.mktemp("layers")
    whole = [run(s, m, t, c) for s, m, t, c in runs]
    split = []
    for s, m, t, c in runs:
        cut = data.draw(st.integers(0, c))
        split += [run(s, m, list(reversed(t)) + t, n) for n in (cut, c - cut) if n > 0]
    split = data.draw(st.permutations(split))
    one, two = base / "one" / "layer.json", base / "two" / "layer.json"
    assert write(one, whole) == write(two, split)
    assert (
        one.read_bytes()
        == two.read_bytes()
        == ref.layer_text(system="cs-agents", runs=[plain(x) for x in whole]).encode()
    )
    merged: dict[Any, int] = {}
    for s, m, t, c in runs:
        key = (s, T0 + timedelta(minutes=m), tuple(sorted(set(t))))
        merged[key] = merged.get(key, 0) + c
    back = D().read_layer(str(one))
    assert [(x.scenario, x.at, x.tools, x.count) for x in back.runs] == [
        (*k, merged[k]) for k in sorted(merged)
    ]
    assert D().to_json(back) == one.read_text() and D().from_json(one.read_text()) == back


def test_dwn1_10_read_layer_of_what_write_layer_wrote_gives_the_values_back_and_to_json_gives_the_bytes(
    tmp_path: Path,
) -> None:
    layer = D().read_layer(str(b.FIX / "layers" / "good.json"))
    assert (
        D().to_json(layer) == GOOD
        and D().from_json(GOOD) == layer
        and layer.id == json.loads(GOOD)["id"]
    )
    again = tmp_path / "again" / "layer.json"
    assert (
        write(
            again,
            layer.runs,
            system=layer.system,
            environment=layer.environment,
            core_changed_at=layer.core_changed_at,
        )
        == layer.id
    )
    assert again.read_text() == GOOD
    rebuilt = D().RunLayer(
        system="cs-agents",
        environment="local",
        core_changed_at=layer.core_changed_at,
        runs=layer.runs,
    )
    assert rebuilt == layer and rebuilt.id == layer.id


def test_dwn1_10_write_layer_writes_through_one_rename_in_the_layer_s_own_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "own" / "layer.json"
    write(target, [run(count=2)])
    before = target.read_text()
    moves: list[tuple[str, str, bool, str]] = []
    real_replace, real_rename = os.replace, os.rename

    def watch(real: Any) -> Any:
        def inner(src: Any, dst: Any, *a: Any, **k: Any) -> Any:
            moves.append(
                (
                    os.fspath(src),
                    os.fspath(dst),
                    target.read_text() == before,
                    Path(src).read_text(),
                )
            )
            return real(src, dst, *a, **k)

        return inner

    monkeypatch.setattr(os, "replace", watch(real_replace))
    monkeypatch.setattr(os, "rename", watch(real_rename))
    new_id = write(target, [run(count=3)])
    monkeypatch.undo()
    assert len(moves) == 1, "the layer is not written through exactly one rename"
    src, dst, untouched_until_then, written = moves[0]
    assert os.path.realpath(dst) == os.path.realpath(target) and os.path.dirname(
        os.path.realpath(src)
    ) == os.path.realpath(target.parent)
    assert untouched_until_then, "the layer's own file was written before the rename"
    assert written == target.read_text() and ref.id_of(written) == new_id
    assert sorted(p.name for p in target.parent.iterdir()) == [".gitignore", "layer.json"]


def test_dwn1_10_a_writer_that_stops_before_its_rename_leaves_the_old_layer_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "own" / "layer.json"
    write(target, [run(count=2)])
    before = target.read_bytes()

    def stop(*_a: Any, **_k: Any) -> None:
        raise OSError("stopped")

    monkeypatch.setattr(os, "replace", stop)
    monkeypatch.setattr(os, "rename", stop)
    with pytest.raises(OSError):
        write(target, [run(count=9)])
    monkeypatch.undo()
    assert target.read_bytes() == before and D().read_layer(str(target)).runs[0].count == 2


def test_dwn1_51_every_file_written_observes_tools_only_and_nothing_can_say_otherwise(
    tmp_path: Path,
) -> None:
    target = tmp_path / "own" / "layer.json"
    write(target, [run()])
    assert json.loads(target.read_text())["observes"] == ["tool"] == list(D().LAYER_OBSERVES)
    assert (
        "observes" not in inspect.signature(D().write_layer).parameters
        and "observes" not in b.SURFACE["fields"]["RunLayer"]
    )
    with pytest.raises(TypeError):
        D().write_layer(
            str(target),
            system="cs-agents",
            environment="local",
            core_changed_at=None,
            runs=[run()],
            observes=("tool", "service"),
        )
    with pytest.raises(TypeError):
        D().RunLayer(
            system="cs-agents",
            environment="local",
            core_changed_at=None,
            runs=(),
            observes=("service",),
        )
    for words in (["tool", "service"], ["service"], [], "tool", None, ["tool", "tool"]):

        def say(document: dict[str, Any], words: Any = words) -> None:
            document["observes"] = words

        with pytest.raises(D().LayerError) as caught:
            D().from_json(ref.resealed(GOOD, say))
        assert caught.value.reason == "damaged"


BAD_RUNS = [
    ("count 0", lambda: run(count=0)),
    ("count below 0", lambda: run(count=-3)),
    ("count not whole", lambda: run(count=1.5)),
    ("count true", lambda: run(count=True)),
    ("count a text", lambda: run(count="3")),
    ("count none", lambda: run(count=None)),
    ("time with no zone", lambda: run(at=datetime(2026, 11, 12, 11, 0, 0))),
    (
        "time not UTC",
        lambda: run(at=datetime(2026, 11, 12, 11, tzinfo=timezone(timedelta(hours=1)))),
    ),
    ("time a text", lambda: run(at="2026-11-12T11:00:00Z")),
    ("scenario not a text", lambda: run(scenario=7)),
    ("scenario none", lambda: run(scenario=None)),
    ("a tool not a text", lambda: run(tools=("ok", 3))),
    ("tools one text", lambda: D().LayerRun(scenario="s", at=T0, tools="quote_refund", count=1)),
]


@pytest.mark.parametrize("label,bad", BAD_RUNS, ids=[x[0] for x in BAD_RUNS])
def test_dwn1_54_write_layer_checks_every_value_before_it_writes_anything(
    label: str, bad: Any, tmp_path: Path
) -> None:
    fresh = tmp_path / "not-made-yet" / "layer.json"
    with pytest.raises((ValueError, TypeError)):
        write(fresh, [run(count=2), bad(), run("flight_cancellation")])
    assert not fresh.parent.exists(), "something was written before a bad value was found"
    kept = tmp_path / "kept" / "layer.json"
    write(kept, [run(count=2)])
    before = r.tree_state(kept.parent)
    with pytest.raises((ValueError, TypeError)):
        write(kept, [run(count=5), bad()])
    assert r.tree_state(kept.parent) == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("system", None),
        ("system", 5),
        ("environment", None),
        ("environment", b"local"),
        ("core_changed_at", datetime(2026, 1, 1)),
        ("core_changed_at", "2026-01-01T00:00:00Z"),
        ("core_changed_at", datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=-5)))),
    ],
)
def test_dwn1_54_a_name_that_is_not_text_or_a_time_not_in_utc_is_refused_and_nothing_is_written(
    field: str, value: Any, tmp_path: Path
) -> None:
    fresh = tmp_path / "not-made-yet" / "layer.json"
    with pytest.raises((ValueError, TypeError)):
        write(fresh, [run()], **{field: value})
    assert not fresh.parent.exists()


def test_dwn1_54_counts_adding_up_to_more_than_the_bound_are_refused_by_the_writer_and_the_bound_itself_is_taken(
    tmp_path: Path,
) -> None:
    assert D().MAX_LAYER_RUNS == 1_000_000
    over = tmp_path / "over" / "layer.json"
    with pytest.raises(ValueError):
        write(over, [run(count=600_000), run("flight_cancellation", count=400_001)])
    with pytest.raises(ValueError):
        write(over, [run(count=1_000_000), run(count=1)])
    assert not over.parent.exists()
    at = tmp_path / "at" / "layer.json"
    write(at, [run(count=600_000), run("flight_cancellation", count=400_000)])
    assert sum(x.count for x in D().read_layer(str(at)).runs) == 1_000_000
    assert D().read_layer(str(b.FIX / "layers" / "at-the-bound.json")).runs[0].count == 1_000_000
    with pytest.raises(D().LayerError) as caught:
        D().read_layer(str(b.FIX / "layers" / "too-many.json"))
    assert caught.value.reason == "too_many_runs"


def test_dwn1_54_the_reader_refuses_what_the_writer_never_writes() -> None:
    def tools_twice(document: dict[str, Any]) -> None:
        document["runs"][0]["tools"] = document["runs"][0]["tools"] * 2

    with pytest.raises(D().LayerError) as caught:
        D().from_json(ref.resealed(GOOD, tools_twice))
    assert caught.value.reason == "damaged"


@pytest.mark.parametrize("which", ["read_layer", "write_layer"])
def test_dwn1_48_the_layer_s_functions_take_an_absolute_path_only(
    which: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "layer.json").write_text(GOOD)
    for relative in ("own/layer.json", "./own/layer.json", "layer.json"):
        with pytest.raises(ValueError) as caught:
            if which == "read_layer":
                D().read_layer(relative)
            else:
                D().write_layer(
                    relative,
                    system="cs-agents",
                    environment="local",
                    core_changed_at=None,
                    runs=[run()],
                )
        assert not isinstance(caught.value, D().LayerError.__mro__[0])
    assert (tmp_path / "own" / "layer.json").read_text() == GOOD and sorted(
        p.name for p in tmp_path.iterdir()
    ) == ["own"]


# --- DWN1.53: the writer's folder --------------------------------------------------------------


def test_dwn1_53_write_layer_makes_a_missing_folder_and_writes_the_ignore_file_before_the_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "repo" / ".poisson" / "upstream" / "layer.json"
    seen: list[bool] = []
    real_replace = os.replace

    def watch(src: Any, dst: Any, *a: Any, **k: Any) -> Any:
        seen.append((target.parent / ".gitignore").read_bytes() in (b"*\n", b"*"))
        return real_replace(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", watch)
    monkeypatch.setattr(os, "rename", watch)
    write(target, [run()])
    monkeypatch.undo()
    assert seen == [True], "the ignore file was not there when the layer arrived"
    assert (target.parent / ".gitignore").read_text().splitlines() == ["*"]
    assert sorted(p.name for p in target.parent.iterdir()) == [".gitignore", "layer.json"]


@pytest.mark.parametrize("held", ["empty", "own-name", "ignored-already", "ignored-with-others"])
def test_dwn1_53_write_layer_takes_a_folder_that_is_the_layer_s_own(
    held: str, tmp_path: Path
) -> None:
    folder = tmp_path / "own"
    folder.mkdir()
    if held == "own-name":
        (folder / "layer.json").write_text("an older layer\n")
    elif held == "ignored-already":
        (folder / ".gitignore").write_text("*\n")
    elif held == "ignored-with-others":
        (folder / ".gitignore").write_text("*")
        (folder / "something-else.db").write_text("kept\n")
        (folder / "sub").mkdir()
    write(folder / "layer.json", [run()])
    assert D().read_layer(str(folder / "layer.json")).runs == (run(),)
    assert (folder / ".gitignore").read_text().strip() == "*"
    if held == "ignored-with-others":
        assert (folder / "something-else.db").read_text() == "kept\n" and (
            folder / ".gitignore"
        ).read_text() == "*"


@pytest.mark.parametrize(
    "held",
    [
        "another-file",
        "another-folder",
        "another-ignore",
        "ignore-with-more",
        "own-and-another",
        "a-dotfile",
    ],
)
def test_dwn1_53_write_layer_refuses_a_folder_that_holds_anything_else_and_leaves_it_as_it_was(
    held: str, tmp_path: Path
) -> None:
    folder = tmp_path / "shared"
    folder.mkdir()
    if held == "another-file":
        (folder / "notes.txt").write_text("mine\n")
    elif held == "another-folder":
        (folder / "src").mkdir()
    elif held == "another-ignore":
        (folder / ".gitignore").write_text("*.pyc\n")
    elif held == "ignore-with-more":
        (folder / ".gitignore").write_text("*\n!keep.txt\n")
        (folder / "keep.txt").write_text("kept\n")
    elif held == "own-and-another":
        (folder / "layer.json").write_text("an older layer\n")
        (folder / "main.py").write_text("print()\n")
    else:
        (folder / ".env").write_text("X=1\n")
    before = r.tree_state(folder)
    with pytest.raises(D().LayerError) as caught:
        write(folder / "layer.json", [run()])
    assert caught.value.reason == "folder_not_own"
    assert r.tree_state(folder) == before, "the folder was changed though the writer refused it"


def test_dwn1_53_write_layer_never_puts_its_ignore_file_at_a_checkout_s_top(tmp_path: Path) -> None:
    top = b.checkout(tmp_path / "repo", "demo")
    before = r.tree_state(top)
    with pytest.raises(D().LayerError) as caught:
        write(top / "layer.json", [run()])
    assert (
        caught.value.reason == "folder_not_own"
        and r.tree_state(top) == before
        and not (top / ".gitignore").exists()
    )


# --- DWN1.52: when the agent or a core node last changed ----------------------------------------

EARLY, NOON, DAWN = (
    datetime(2026, 11, 12, 9, 0, tzinfo=UTC),
    datetime(2026, 11, 12, 12, 0, tzinfo=UTC),
    datetime(2026, 11, 12, 8, 0, tzinfo=UTC),
)


@pytest.mark.parametrize(
    "file,given,used,origin,outcome",
    [
        ("layers/quiet-no-time.json", None, None, None, ("not_seen", None)),
        ("layers/quiet-early.json", None, EARLY, "file", ("not_seen", None)),
        ("layers/quiet-no-time.json", NOON, NOON, "given", ("unknown", "stale")),
        ("layers/quiet-early.json", NOON, NOON, "given", ("unknown", "stale")),
        ("layers/quiet-early.json", DAWN, EARLY, "file", ("not_seen", None)),
        ("layers/quiet-early.json", EARLY, EARLY, "file", ("not_seen", None)),
        ("layers/quiet-no-time.json", DAWN, DAWN, "given", ("not_seen", None)),
        (None, None, None, None, ("unknown", "no_runs")),
        (None, NOON, NOON, "given", ("unknown", "no_runs")),
    ],
)
def test_dwn1_52_the_walk_s_stale_time_is_the_later_of_the_run_layer_s_and_the_one_given(
    file: Any, given: Any, used: Any, origin: Any, outcome: Any, tmp_path: Path
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    answer = b.ask(
        b.node("booking"),
        setup=setup,
        home="cs-agents",
        layer=None if file is None else b.FIX / file,
        core_changed_at=given,
    )
    assert answer.walk.core_changed_at == used
    got = b.doc(answer)
    assert got["layer"]["core_changed_at"] == ref.when(used) and got["layer"][
        "core_changed_at_known"
    ] is (used is not None)
    assert got["layer"]["core_changed_at_from"] == origin
    by = {s["scenario"]: (s["outcome"], s["reason"]) for s in got["walk"]["scenarios"]}
    assert by["flight_cancellation"] == outcome
    assert D().to_json(answer) == ref.envelope(
        ask="node",
        setup=DEMO,
        name="booking",
        home="cs-agents",
        home_from="home",
        layer=None if file is None else b.text(file),
        core_changed_at=given,
    )


def test_dwn1_52_a_row_first_run_between_the_file_s_time_and_a_later_one_given_is_stale_where_the_file_alone_gives_not_seen(
    tmp_path: Path,
) -> None:
    alone = b.doc(layered(tmp_path / "a", "layers/quiet-early.json", "booking"))
    told = b.doc(
        layered(tmp_path / "b", "layers/quiet-early.json", "booking", core_changed_at=NOON)
    )
    row = [s for s in alone["map"]["scenarios"] if s["scenario"] == "flight_cancellation"][0]
    assert EARLY < b.at(row["since"]) < NOON and row["runs"] == 30
    assert [
        (s["outcome"], s["reason"], s["stale"])
        for s in alone["walk"]["scenarios"]
        if s["scenario"] == "flight_cancellation"
    ] == [("not_seen", None, False)]
    assert [
        (s["outcome"], s["reason"], s["stale"])
        for s in told["walk"]["scenarios"]
        if s["scenario"] == "flight_cancellation"
    ] == [("unknown", "stale", True)]
    assert (
        told["counts"]["scenarios"]["not_seen"] == 0
        and told["counts"]["scenarios"]["unknown_by_reason"]["stale"] == 1
    )


@pytest.mark.parametrize(
    "bad",
    [
        datetime(2026, 11, 12, 12, 0),
        datetime(2026, 11, 12, 12, tzinfo=timezone(timedelta(hours=2))),
        "2026-11-12T12:00:00Z",
        1_800_000_000,
    ],
)
def test_dwn1_52_a_time_given_that_is_not_in_utc_is_refused(bad: Any, tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    with pytest.raises((ValueError, TypeError)):
        b.ask(b.node("booking"), setup=setup, home="cs-agents", core_changed_at=bad)
    with pytest.raises((ValueError, TypeError)):
        b.ask(b.node("booking"), setup=setup, home="cs-agents", as_of=bad)
