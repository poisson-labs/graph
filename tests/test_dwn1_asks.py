"""The node ask and the files ask, the map they are walked on, and which repo a checkout is.

DWN1.1, 3, 6, 7, 11 to 16, 21, 37, 38, 45, 47 to 50, and the worked examples that need no git.

Every expected answer is the reference's (`tests/support/dwn1_kit/reference.py`): GR1's own
`from_setup`, `walk` and `receipt`, called directly, with what DWN1 adds worked out a second time.
Most tests compare the whole envelope byte for byte, and then say what the case is about.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D, G

DEMO, PLATFORM = b.text("demo/poisson.toml"), b.text("platform/poisson.toml")
ONE = b.text("today/one-dependency.toml")
SOLO = b.text("more/solo.toml")
DEMO_REPOS = ("cs-agents", "pricing-service", "booking-service")
DEMO_NAMES = [
    "pricing",
    "booking",
    "gpt-4.1-mini",
    "agent-model",
    "customer-model",
    "claude-sonnet-5-5",
    "cs-agents",
    "faq_lookup_tool",
    "quote_refund",
    "get_trip_details",
    "issue_compensation",
    "refund_request",
    "pricng",
    "Pricing",
    "",
    "no such thing",
]


def same(answer: Any, want: str) -> dict[str, Any]:
    got = D().to_json(answer)
    if got != want:
        g, w = json.loads(got), json.loads(want)
        for key in ref.KEYS:
            assert g.get(key) == w.get(key), f"the envelope's {key!r} differs"
        assert got == want, "the envelope's bytes differ though its values are equal"
    return json.loads(got)


# --- DWN1.1, DWN1.3: the node ask ----------------------------------------------------------------


@pytest.mark.parametrize("layer", [None, "demo/layer.json"])
@pytest.mark.parametrize("name", DEMO_NAMES)
def test_dwn1_01_a_node_ask_gives_gr1_s_walk_for_the_name_as_given_byte_for_byte(
    name: str, layer: str | None, tmp_path: Path
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    answer = b.ask(
        b.node(name), setup=setup, home="cs-agents", layer=None if layer is None else b.FIX / layer
    )
    want = ref.envelope(
        ask="node",
        setup=DEMO,
        name=name,
        home="cs-agents",
        home_from="home",
        layer=None if layer is None else b.text(layer),
        parts=True,
    )
    same(answer, want["text"])
    assert answer.walk == want["walk"] and answer.map == want["map"]
    assert D().to_json(answer).count(G().to_json(want["walk"])) == 1


@pytest.mark.parametrize(
    "kind",
    sorted(["code_deploy", "model", "prompt", "config", "tool_schema", "memory", "index", "flag"]),
)
@pytest.mark.parametrize("name", ["pricing", "agent-model", "faq_lookup_tool"])
def test_dwn1_01_a_node_ask_passes_the_change_kind_as_given(
    name: str, kind: str, tmp_path: Path
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    got = same(
        b.ask(b.node(name, kind), setup=setup, home="cs-agents"),
        ref.envelope(
            ask="node", setup=DEMO, name=name, change_kind=kind, home="cs-agents", home_from="home"
        ),
    )
    assert got["asked"]["change_kind"] == kind and got["asked"]["name"] == name
    assert [i["change_kind"] for i in got["walk"]["input"]["items"]] == [kind] * len(
        got["walk"]["input"]["items"]
    )


def test_dwn1_01_a_name_is_never_lowercased_trimmed_or_matched_by_likeness(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    for name in ("Pricing", "PRICING", " pricing", "pricing ", "pricin"):
        got = b.doc(b.ask(b.node(name), setup=setup, home="cs-agents"))
        direct = G().changed_from_node(
            ref.setup_map(DEMO, home="cs-agents"), name=name, change_kind=None
        )
        assert [i["name"] for i in got["walk"]["input"]["items"]] == [c.name for c in direct]
        assert got["asked"]["name"] == name


def test_dwn1_03_a_name_that_matches_no_node_is_listed_with_gr1_s_nearest_names_and_placed_nowhere(
    tmp_path: Path,
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    got = b.doc(b.ask(b.node("pricng"), setup=setup, home="cs-agents"))
    assert got["walk"]["not_on_map"] == [
        {
            "name": "pricng",
            "change_kind": None,
            "keys": [],
            "reason": "no_match",
            "nearest": ["pricing"],
        }
    ]
    assert (
        got["walk"]["changed"] == []
        and got["walk"]["downstream"] == []
        and got["walk"]["connected"] is False
    )
    assert (
        got["walk"]["scenarios"] == []
        and got["counts"]["not_on_map"] == 1
        and got["counts"]["changed"] == 0
    )
    assert got["counts"]["scenarios"]["reached"] == 0 and got["counts"]["scenarios"]["total"] == 2


def test_dwn1_03_a_scenario_s_name_is_not_a_node_a_walk_starts_from(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    got = b.doc(b.ask(b.node("refund_request"), setup=setup, home="cs-agents"))
    assert [n["name"] for n in got["walk"]["not_on_map"]] == ["refund_request"] and got["walk"][
        "changed"
    ] == []


def test_dwn1_05_the_function_takes_exactly_one_ask_of_the_four_kinds(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    for bad in (
        None,
        "pricing",
        [b.node("pricing")],
        (b.node("pricing"), b.tree()),
        {"name": "pricing"},
    ):
        with pytest.raises(TypeError):
            b.ask(bad, setup=setup, home="cs-agents")


# --- DWN1.6, DWN1.7, DWN1.11: the map -----------------------------------------------------------


@pytest.mark.parametrize(
    "example,home",
    [
        ("demo", "cs-agents"),
        ("platform", "platform"),
        ("lab", "mono"),
        ("today/several.toml", "cs-agents"),
        ("today/local-stack.toml", "support-bot"),
        ("today/no-depends.toml", "bare-agent"),
        ("more/solo.toml", "solo"),
        ("more/trio.toml", "app"),
    ],
)
def test_dwn1_06_the_map_is_from_setup_of_the_file_s_three_things_and_nothing_else(
    example: str, home: str, tmp_path: Path
) -> None:
    file = example if "/" in example else f"{example}/poisson.toml"
    setup = b.place_setup(b.checkout(tmp_path / "home"), file)
    answer = b.ask(b.node("anything"), setup=setup, home=home)
    assert answer.map == ref.setup_map(b.text(file), home=home)
    assert G().to_json(answer.map) == G().to_json(ref.setup_map(b.text(file), home=home))
    assert (
        b.doc(answer)["asked"]["environment"] == "local"
        and b.doc(answer)["asked"]["as_of"] == "2026-11-12T10:00:00Z"
    )


def test_dwn1_06_the_environment_and_the_confirmation_time_given_are_the_map_s(
    tmp_path: Path,
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    when = b.at("2026-03-04T05:06:07Z")
    answer = b.ask(
        b.node("pricing"), setup=setup, home="cs-agents", environment="staging", as_of=when
    )
    assert answer.map == ref.setup_map(DEMO, home="cs-agents", environment="staging", as_of=when)
    same(
        answer,
        ref.envelope(
            ask="node",
            setup=DEMO,
            name="pricing",
            home="cs-agents",
            home_from="home",
            environment="staging",
            as_of=when,
        ),
    )


def test_dwn1_06_a_key_elsewhere_in_the_file_changes_nothing(tmp_path: Path) -> None:
    plain = b.place_setup(b.checkout(tmp_path / "a"), "demo")
    noisy = b.checkout(tmp_path / "b") / b.SETUP_NAME
    noisy.write_text(
        'title = "a key at the top"\n'
        + DEMO.replace('id = "cs-agents"', 'id = "another-id"\nowner = "nobody"', 1)
        + '\n[providers.openai]\nmodel = "gpt-9"\n\n[[arms]]\nname = "x"\n\n[trigger]\nenabled = true\n'
    )
    assert b.text("demo/poisson.toml") != noisy.read_text()
    for what in (
        b.node("pricing"),
        b.node("gpt-4.1-mini"),
        b.files(pairs=[("pricing-service", "app/x.py")]),
    ):
        assert D().to_json(b.ask(what, setup=plain, home="cs-agents")) == D().to_json(
            b.ask(what, setup=noisy, home="cs-agents")
        )


def test_dwn1_06_28_the_order_of_the_file_s_tables_changes_nothing(tmp_path: Path) -> None:
    head, *tables = DEMO.split("\n[depends.")
    scen = tables[-1].split("\n[[scenarios]]")
    tables[-1] = scen[0]
    blocks: dict[str, list[str]] = {}
    for t in tables:
        blocks.setdefault(t.split("]")[0].split(".")[0], []).append("\n[depends." + t)
    turned = (
        head
        + "".join("".join(blocks[k]) for k in reversed(list(blocks)))
        + "".join("\n[[scenarios]]" + s for s in scen[1:])
    )
    assert ref.setup_parts(turned)[1] == ref.setup_parts(DEMO)[1] and list(
        ref.setup_parts(turned)[1]
    ) != list(ref.setup_parts(DEMO)[1])
    plain = b.place_setup(b.checkout(tmp_path / "a"), "demo")
    other = b.checkout(tmp_path / "b") / b.SETUP_NAME
    other.write_text(turned)
    for what in (
        b.node("pricing"),
        b.files(pairs=[("cs-agents", "x.py"), ("booking-service", "y.py")]),
    ):
        assert D().to_json(b.ask(what, setup=plain, home="cs-agents")) == D().to_json(
            b.ask(what, setup=other, home="cs-agents")
        )


@pytest.mark.parametrize(
    "name", [n[:-5] for n in b.names("bad", ".toml") if n.startswith("refused-")]
)
def test_dwn1_06_whatever_from_setup_refuses_is_raised_unchanged(name: str, tmp_path: Path) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), f"bad/{name}.toml")
    with pytest.raises(G().InvalidMap) as direct:
        ref.setup_map(b.text(f"bad/{name}.toml"), home="shop")
    with pytest.raises(G().InvalidMap) as got:
        b.ask(b.node("shop"), setup=setup, home="shop")
    assert str(got.value) == str(direct.value) and type(got.value) is type(direct.value)


def test_dwn1_06_a_file_with_no_depends_tables_gives_the_agent_and_the_scenarios(
    tmp_path: Path,
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), "today/no-depends.toml")
    got = b.doc(b.ask(b.node("bare-agent"), setup=setup))
    assert sorted(n["id"] for n in got["map"]["nodes"]) == ["agent:bare-agent", "scenario:hello"]
    assert got["declared"] == {} and got["asked"]["home"] is None and got["asked"]["repos"] == []
    assert b.doc(b.ask(b.node("pricing"), setup=setup))["counts"]["not_on_map"] == 1


@pytest.mark.parametrize(
    "example,home,name",
    [
        ("demo", "cs-agents", "pricing"),
        ("demo", "cs-agents", "booking"),
        ("platform", "platform", "rates"),
        ("platform", "platform", "orders"),
        ("lab", "mono", "front"),
    ],
)
def test_dwn1_07_with_no_run_layer_the_map_has_no_rows_and_a_connected_walk_with_no_core_reads_unknown_no_runs(
    example: str, home: str, name: str, tmp_path: Path
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), example)
    got = same(
        b.ask(b.node(name), setup=setup, home=home),
        ref.envelope(
            ask="node",
            setup=b.text(f"{example}/poisson.toml"),
            name=name,
            home=home,
            home_from="home",
        ),
    )
    assert got["layer"] == {
        "state": "none",
        "id": None,
        "runs": 0,
        "scenarios": 0,
        "since": None,
        "last_at": None,
        "core_changed_at": None,
        "core_changed_at_known": False,
        "core_changed_at_from": None,
    }
    assert got["map"]["scenarios"] == [] and got["map"]["observes"] == []
    assert got["walk"]["connected"] is True and got["walk"]["core"] == []
    assert got["walk"]["scenarios"] and all(
        (s["outcome"], s["reason"], s["runs"]) == ("unknown", "no_runs", 0)
        for s in got["walk"]["scenarios"]
    )
    assert (
        got["counts"]["scenarios"]["unknown_by_reason"]["no_runs"]
        == got["counts"]["scenarios"]["total"]
        == len(got["walk"]["scenarios"])
    )
    assert got["counts"]["scenarios"]["not_seen"] == 0 and got["counts"]["core"] is False


@pytest.mark.parametrize(
    "example,home,name",
    [
        ("demo", "cs-agents", "gpt-4.1-mini"),
        ("demo", "cs-agents", "cs-agents"),
        ("demo", "cs-agents", "customer-model"),
        ("platform", "platform", "support-flow"),
    ],
)
def test_dwn1_07_with_no_run_layer_a_change_on_every_run_s_path_reads_reached_core_with_no_runs(
    example: str, home: str, name: str, tmp_path: Path
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), example)
    got = same(
        b.ask(b.node(name), setup=setup, home=home),
        ref.envelope(
            ask="node",
            setup=b.text(f"{example}/poisson.toml"),
            name=name,
            home=home,
            home_from="home",
        ),
    )
    assert (
        got["layer"]["state"] == "none"
        and got["walk"]["core"] != []
        and got["counts"]["core"] is True
    )
    assert got["walk"]["scenarios"] and all(
        (s["outcome"], s["reason"], s["runs"]) == ("reached", "core", 0)
        for s in got["walk"]["scenarios"]
    )
    assert (
        got["counts"]["scenarios"]["reached"] == got["counts"]["scenarios"]["total"]
        and got["counts"]["scenarios"]["with_runs"] == 0
    )


@pytest.mark.parametrize(
    "example,home", [("demo", "cs-agents"), ("platform", "platform"), ("lab", "mono")]
)
@pytest.mark.parametrize("layer", [False, True])
def test_dwn1_11_no_edge_is_stale_on_a_map_built_from_a_setup_file(
    example: str, home: str, layer: bool, tmp_path: Path
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "home"), example)
    answer = b.ask(
        b.files(pairs=[(home, "anything/at/all.py")]),
        setup=setup,
        home=home,
        layer=b.FIX / example / "layer.json" if layer else None,
        core_changed_at=b.at("2026-11-12T12:00:00Z"),
    )
    assert answer.map.edges and not [e for e in answer.map.edges if e.stale]
    assert not [d for d in answer.walk.downstream if d.through_stale]


# --- DWN1.12, DWN1.50: a map file ---------------------------------------------------------------


def _map_file(tmp_path: Path, public: bool = False) -> Path:
    target = tmp_path / "stored-map.json"
    target.write_text(b.stored_map(public=public))
    return target


@pytest.mark.parametrize(
    "name", ["rates", "orders", "tools-svc", "common", "refund_quote", "nothing-here"]
)
def test_dwn1_12_a_map_file_is_walked_as_it_is_read_with_its_edges_its_rows_and_its_stale_marks(
    name: str, tmp_path: Path
) -> None:
    stored = b.stored_map()
    answer = b.ask(b.node(name), map_file=_map_file(tmp_path))
    got = same(answer, ref.envelope(ask="node", map_text=stored, name=name))
    assert G().to_json(answer.map) == stored
    assert [e for e in answer.map.edges if e.stale], "the stored map's stale marks are gone"
    assert {o.origin for e in answer.map.edges for o in e.origins} == {
        "declared",
        "trace",
        "partner",
    }
    assert (
        got["layer"]["state"] == "in_map"
        and got["layer"]["runs"] == 108
        and got["layer"]["id"] is None
    )
    assert got["declared"] is None and got["asked"]["declaration_from"] == "map_file"
    assert (
        got["asked"]["environment"] is None
        and got["asked"]["as_of"] is None
        and got["asked"]["home"] is None
    )


def test_dwn1_12_a_stale_mark_in_a_map_file_changes_the_answer_as_gr1_says(tmp_path: Path) -> None:
    import dataclasses

    stored = G().from_json(b.stored_map())
    assert [e for e in stored.edges if e.stale]
    cleared = dataclasses.replace(
        stored, edges=tuple(dataclasses.replace(e, stale=False) for e in stored.edges)
    )

    def outcomes(m: Any) -> list[tuple[str, str, Any]]:
        changed = G().changed_from_node(m, name="rates", change_kind=None)
        walk = G().walk(
            m,
            door="node",
            changed=changed,
            min_runs=30,
            core_changed_at=None,
            change_set=None,
            unmatched_paths=(),
            declaration_changed=False,
        )
        return [(s.scenario, s.outcome, s.reason) for s in walk.scenarios]

    answer = b.ask(b.node("rates"), map_file=_map_file(tmp_path))
    got = [(s.scenario, s.outcome, s.reason) for s in answer.walk.scenarios]
    assert got == outcomes(stored) and got != outcomes(cleared), (
        "the walk was made on a map whose stale marks were cleared"
    )
    assert "stale_map" in [s.reason for s in answer.walk.scenarios]


def test_dwn1_12_a_files_ask_on_a_map_file_places_pairs_and_files_under_repos_only(
    tmp_path: Path,
) -> None:
    platform = b.checkout(tmp_path / "platform")
    answer = b.ask(
        b.files(platform / "services/rates/app.py", pairs=[("orders-service", "x.py")]),
        map_file=_map_file(tmp_path),
        repos={"platform": platform},
    )
    got = same(
        answer,
        ref.envelope(
            ask="files",
            map_text=b.stored_map(),
            touches={"platform": ["services/rates/app.py"], "orders-service": ["x.py"]},
            files=(2, 2, []),
            known=["platform"],
            pair_repos=["orders-service"],
        ),
    )
    assert (
        got["walk"]["input"]["declaration_changed"] is False
        and got["asked"]["declaration_from"] == "map_file"
    )
    nowhere = b.doc(
        b.ask(b.files(platform / "services/rates/app.py"), map_file=_map_file(tmp_path))
    )
    assert (
        nowhere["asked"]["unplaced"] == [{"position": 0, "reason": "repo_unknown"}]
        and nowhere["walk"]["changed"] == []
    )


def test_dwn1_12_a_core_changed_time_may_be_given_with_a_map_file(tmp_path: Path) -> None:
    when = b.at("2026-11-13T00:00:00Z")
    got = same(
        b.ask(b.node("rates"), map_file=_map_file(tmp_path), core_changed_at=when),
        ref.envelope(ask="node", map_text=b.stored_map(), name="rates", core_changed_at=when),
    )
    assert (
        got["layer"]["core_changed_at_from"] == "given"
        and got["walk"]["core_changed_at"] == "2026-11-13T00:00:00Z"
    )


def test_dwn1_12_a_public_form_map_is_refused(tmp_path: Path) -> None:
    with pytest.raises(b.refusals()):
        b.ask(b.node("rates"), map_file=_map_file(tmp_path, public=True))


@pytest.mark.parametrize(
    "extra", ["layer", "pull_request", "home", "since", "environment", "as_of"]
)
def test_dwn1_12_50_with_a_map_file_a_run_layer_a_pull_request_home_since_the_environment_and_the_time_are_each_refused(
    extra: str, tmp_path: Path
) -> None:
    stored, what, kw = _map_file(tmp_path), b.node("rates"), {}
    if extra == "layer":
        kw["layer"] = b.FIX / "platform" / "layer.json"
    elif extra == "pull_request":
        what = b.pull(base="main")
    elif extra == "home":
        kw["home"] = "platform"
    elif extra == "since":
        what = b.tree("HEAD")
    elif extra == "environment":
        kw["environment"] = "production"
    else:
        kw["as_of"] = b.at("2026-11-12T10:00:01Z")
    with pytest.raises(ValueError):
        b.ask(what, map_file=stored, repos={"platform": b.checkout(tmp_path / "platform")}, **kw)


def test_dwn1_12_both_or_neither_of_setup_and_map_file_is_refused(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    with pytest.raises(ValueError):
        D().downstream(
            setup=str(setup),
            map_file=str(_map_file(tmp_path)),
            ask=b.node("x"),
            environment=None,
            repos={},
            home=None,
            layer=None,
            core_changed_at=None,
            min_runs=30,
            as_of=None,
        )
    with pytest.raises(ValueError):
        D().downstream(
            setup=None,
            map_file=None,
            ask=b.node("x"),
            environment="local",
            repos={},
            home=None,
            layer=None,
            core_changed_at=None,
            min_runs=30,
            as_of=b.AS_OF,
        )


@pytest.mark.parametrize("missing", ["environment", "as_of"])
def test_dwn1_12_with_a_setup_file_the_environment_and_the_time_are_required(
    missing: str, tmp_path: Path
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    with pytest.raises((ValueError, TypeError)):
        b.ask(b.node("pricing"), setup=setup, home="cs-agents", **{missing: None})


# --- DWN1.13, DWN1.37: which repo the home checkout is -------------------------------------------


def _home(answer: Any) -> tuple[Any, Any]:
    asked = b.doc(answer)["asked"]
    return asked["home"], asked["home_from"]


def test_dwn1_13_the_caller_s_mapping_names_the_home_checkout_first(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    assert _home(b.ask(b.node("pricing"), setup=setup, repos=repos)) == ("cs-agents", "repos")
    assert _home(b.ask(b.node("pricing"), setup=setup, repos=repos, home="cs-agents")) == (
        "cs-agents",
        "repos",
    )
    solo = b.place_setup(b.checkout(tmp_path / "x"), "more/solo.toml")
    assert _home(b.ask(b.node("svc"), setup=solo, repos={"renamed": tmp_path / "x"})) == (
        "renamed",
        "repos",
    )


def test_dwn1_13_then_the_caller_s_name_for_it(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    assert _home(b.ask(b.node("pricing"), setup=setup, home="cs-agents")) == ("cs-agents", "home")
    others = {k: v for k, v in repos.items() if k != "cs-agents"}
    assert _home(b.ask(b.node("pricing"), setup=setup, repos=others, home="cs-agents")) == (
        "cs-agents",
        "home",
    )
    solo = b.place_setup(b.checkout(tmp_path / "x"), "more/solo.toml")
    assert _home(b.ask(b.node("svc"), setup=solo, home="another-name")) == ("another-name", "home")


def test_dwn1_13_37_then_the_agent_s_own_repo_when_it_is_the_only_repo(tmp_path: Path) -> None:
    solo = b.place_setup(b.checkout(tmp_path / "some-folder-name"), "more/solo.toml")
    answer = b.ask(b.files(tmp_path / "some-folder-name" / "agent" / "main.py"), setup=solo)
    assert _home(answer) == ("solo", "agent_repo")
    got = same(
        answer,
        ref.envelope(
            ask="files",
            setup=SOLO,
            touches={"solo": ["agent/main.py"]},
            files=(1, 1, []),
            home="solo",
            home_from="agent_repo",
        ),
    )
    assert [c["node"] for c in got["walk"]["changed"]] == ["agent:solo"]


@pytest.mark.parametrize("folder", ["cs-agents", "pricing-service", "booking-service", "elsewhere"])
def test_dwn1_13_with_several_repos_named_and_nothing_given_the_home_checkout_has_no_name_whatever_its_folder_is_called(
    folder: str, tmp_path: Path
) -> None:
    home = b.checkout(tmp_path / folder, "demo")
    (home / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = git@example.invalid:acme/cs-agents.git\n'
    )
    answer = b.ask(
        b.files(home / "python-backend" / "airline" / "tools.py"), setup=home / b.SETUP_NAME
    )
    assert _home(answer) == (None, None)
    got = same(answer, ref.envelope(ask="files", setup=DEMO, files=(1, 0, [0])))
    assert got["walk"]["input"]["items"] == [] and got["walk"]["input"]["unmatched_paths"] == []
    assert [r["known"] for r in got["asked"]["repos"]] == [False, False, False]


@pytest.mark.parametrize(
    "file", ["today/one-dependency.toml", "today/local-stack.toml", "today/several.toml"]
)
@pytest.mark.parametrize("folder", ["cs-agents", "pricing-service"])
def test_dwn1_37_with_no_agent_table_a_dependency_s_repo_is_never_the_home_checkout_s_name(
    file: str, folder: str, tmp_path: Path
) -> None:
    home = b.checkout(tmp_path / folder, file)
    answer = b.ask(
        b.files(home / "python-backend" / "airline" / "tools.py", home / "app" / "pricing.py"),
        setup=home / b.SETUP_NAME,
    )
    assert _home(answer) == (None, None)
    text = D().to_json(answer)
    got = same(answer, ref.envelope(ask="files", setup=b.text(file), files=(2, 0, [0, 1])))
    assert (
        got["walk"]["changed"] == []
        and got["walk"]["input"]["unmatched_paths"] == []
        and got["counts"]["files"]["repo_unknown"] == 2
    )
    assert (
        "pricing-service:python-backend" not in text
        and "pricing-service:app/pricing.py" not in text
    )


def test_dwn1_37_an_agent_table_does_not_name_the_checkout_when_another_table_names_another_repo(
    tmp_path: Path,
) -> None:
    for file in ("demo/poisson.toml", "platform/poisson.toml", "more/trio.toml"):
        home = b.checkout(tmp_path / file.replace("/", "-"))
        b.place_setup(home, file)
        assert _home(b.ask(b.node("x"), setup=home / b.SETUP_NAME)) == (None, None)


def test_dwn1_37_an_agent_table_with_no_repo_names_nothing(tmp_path: Path) -> None:
    home = b.checkout(tmp_path / "h")
    no_repo = SOLO.replace(
        'kind = "agent"\nrepo = "solo"\npaths = ["agent"]\n', 'kind = "agent"\n', 1
    )
    assert no_repo != SOLO
    (home / b.SETUP_NAME).write_text(no_repo)
    with pytest.raises(G().InvalidMap, match=r"\[depends\.solo\], repo"):
        b.ask(b.node("svc"), setup=home / b.SETUP_NAME)


def test_dwn1_13_repos_and_home_giving_the_home_checkout_two_names_is_refused(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    with pytest.raises(ValueError):
        b.ask(b.node("pricing"), setup=setup, repos=repos, home="pricing-service")
    with pytest.raises(ValueError):
        b.ask(
            b.node("pricing"),
            setup=setup,
            repos={"one-name": tmp_path / "cs-agents"},
            home="another-name",
        )


def test_dwn1_13_the_home_checkout_is_the_nearest_folder_above_the_setup_file_with_a_git_entry(
    tmp_path: Path,
) -> None:
    top = b.checkout(tmp_path / "platform")
    setup = b.place_setup(top / "deploy" / "agent", "platform")
    got = same(
        b.ask(
            b.files(top / "services" / "rates" / "app.py", top / "deploy" / "agent" / b.SETUP_NAME),
            setup=setup,
            home="platform",
        ),
        ref.envelope(
            ask="files",
            setup=PLATFORM,
            touches={"platform": ["services/rates/app.py", "deploy/agent/poisson.toml"]},
            files=(2, 2, []),
            home="platform",
            home_from="home",
            declaration_changed=True,
        ),
    )
    assert got["walk"]["input"]["declaration_changed"] is True
    as_file = tmp_path / "worktree"
    as_file.mkdir()
    (as_file / ".git").write_text("gitdir: /somewhere/else\n")
    setup2 = b.place_setup(as_file / "sub", "platform")
    got2 = b.doc(
        b.ask(b.files(as_file / "services" / "rates" / "app.py"), setup=setup2, home="platform")
    )
    assert [c["node"] for c in got2["walk"]["changed"]] == ["service:rates"]


def test_dwn1_13_with_no_git_entry_above_it_the_home_root_is_the_setup_file_s_own_folder(
    tmp_path: Path,
) -> None:
    probe = tmp_path
    while probe != probe.parent:
        if (probe / ".git").exists():
            pytest.skip("the temporary folder is inside a checkout")
        probe = probe.parent
    setup = b.place_setup(tmp_path / "plain" / "inner", "platform")
    got = b.doc(
        b.ask(
            b.files(
                tmp_path / "plain" / "inner" / "services" / "rates" / "a.py",
                tmp_path / "plain" / "services" / "rates" / "a.py",
            ),
            setup=setup,
            home="platform",
        )
    )
    assert [c["node"] for c in got["walk"]["changed"]] == ["service:rates"] and got["asked"][
        "unplaced"
    ] == [{"position": 1, "reason": "repo_unknown"}]


# --- DWN1.14, DWN1.49: a file to a path ---------------------------------------------------------


def test_dwn1_14_a_file_s_path_is_its_place_under_its_repo_s_root_with_slashes_compared_byte_for_byte(
    tmp_path: Path,
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "platform"), "platform")
    root = tmp_path / "platform"
    got = same(
        b.ask(
            b.files(
                root / "services/rates/app.py", root / "libs/common/money.py", root / "Makefile"
            ),
            setup=setup,
            home="platform",
        ),
        ref.envelope(
            ask="files",
            setup=PLATFORM,
            touches={"platform": ["services/rates/app.py", "libs/common/money.py", "Makefile"]},
            files=(3, 3, []),
            home="platform",
            home_from="home",
        ),
    )
    assert got["walk"]["input"]["unmatched_paths"] == ["platform:Makefile"]
    assert {"service:rates", "shared:common"} <= {c["node"] for c in got["walk"]["changed"]}


def test_dwn1_14_a_file_whose_case_differs_from_the_declaration_s_is_not_that_path(
    tmp_path: Path,
) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "platform"), "platform")
    root = tmp_path / "platform"
    layer = b.FIX / "platform" / "layer.json"
    for given in ("Services/rates/app.py", "services/Rates/app.py", "SERVICES/RATES/APP.PY"):
        got = same(
            b.ask(b.files(root / given), setup=setup, home="platform", layer=layer),
            ref.envelope(
                ask="files",
                setup=PLATFORM,
                touches={"platform": [given]},
                files=(1, 1, []),
                home="platform",
                home_from="home",
                layer=b.text("platform/layer.json"),
            ),
        )
        assert (
            got["walk"]["input"]["unmatched_paths"] == [f"platform:{given}"]
            and got["walk"]["changed"] == []
        )
        assert all(
            (s["outcome"], s["reason"]) == ("unknown", "unmatched_path")
            for s in got["walk"]["scenarios"]
        )


def test_dwn1_14_a_file_that_does_not_exist_is_placed_like_one_that_does(tmp_path: Path) -> None:
    setup = b.place_setup(b.checkout(tmp_path / "platform"), "platform")
    root = tmp_path / "platform"
    (root / "services" / "rates").mkdir(parents=True)
    (root / "services" / "rates" / "here.py").write_text("x\n")
    here = b.doc(b.ask(b.files(root / "services/rates/here.py"), setup=setup, home="platform"))
    gone = b.doc(
        b.ask(
            b.files(root / "services/rates/gone.py", root / "no/such/folder/at/all.py"),
            setup=setup,
            home="platform",
        )
    )
    assert here["counts"]["files"] == {"given": 1, "placed": 1, "repo_unknown": 0}
    assert gone["counts"]["files"] == {"given": 2, "placed": 2, "repo_unknown": 0}
    assert [c["node"] for c in gone["walk"]["changed"]] == ["service:rates"] and gone["walk"][
        "input"
    ]["unmatched_paths"] == ["platform:no/such/folder/at/all.py"]


def test_dwn1_14_a_file_given_with_dot_parts_or_through_a_link_to_its_folder_gives_the_same_path(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "platform", "platform")
    (root / "services" / "rates").mkdir(parents=True)
    (tmp_path / "shortcut").symlink_to(root / "services", target_is_directory=True)
    plain = D().to_json(
        b.ask(b.files(root / "services/rates/app.py"), setup=root / b.SETUP_NAME, home="platform")
    )
    for given in (
        f"{root}/services/./rates/app.py",
        f"{root}/libs/../services/rates/app.py",
        f"{root}/services/rates/../../services/rates/app.py",
        f"{tmp_path}/shortcut/rates/app.py",
        f"{root}//services/rates/app.py",
    ):
        assert (
            D().to_json(b.ask(b.files(given), setup=root / b.SETUP_NAME, home="platform")) == plain
        ), given


def test_dwn1_14_a_file_that_is_itself_a_link_is_a_path_in_the_repo_and_is_not_followed(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "platform", "platform")
    (root / "services" / "rates").mkdir(parents=True)
    (root / "services" / "rates" / "real.py").write_text("x\n")
    (root / "linked.py").symlink_to(root / "services" / "rates" / "real.py")
    (tmp_path / "outside.py").write_text("x\n")
    (root / "services" / "rates" / "out.py").symlink_to(tmp_path / "outside.py")
    got = b.doc(
        b.ask(
            b.files(root / "linked.py", root / "services/rates/out.py"),
            setup=root / b.SETUP_NAME,
            home="platform",
        )
    )
    assert got["walk"]["input"]["unmatched_paths"] == ["platform:linked.py"] and [
        c["node"] for c in got["walk"]["changed"]
    ] == ["service:rates"]
    assert got["counts"]["files"] == {"given": 2, "placed": 2, "repo_unknown": 0}


def test_dwn1_14_the_current_folder_takes_no_part_in_placing_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = b.checkout(tmp_path / "platform", "platform")
    other = b.checkout(tmp_path / "orders")
    (root / "services" / "rates").mkdir(parents=True)
    what = b.files(root / "services/rates/app.py", other / "services/rates/app.py")
    want = ref.envelope(
        ask="files",
        setup=PLATFORM,
        touches={
            "platform": ["services/rates/app.py"],
            "orders-service": ["services/rates/app.py"],
        },
        files=(2, 2, []),
        known=["orders-service"],
        home="platform",
        home_from="home",
    )
    for folder in (tmp_path, root, root / "services", root / "services" / "rates", other):
        monkeypatch.chdir(folder)
        same(
            b.ask(
                what, setup=root / b.SETUP_NAME, home="platform", repos={"orders-service": other}
            ),
            want,
        )


def test_dwn1_49_a_root_given_as_a_link_to_a_folder_places_the_same_files_at_the_same_paths(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "real" / "platform", "platform")
    orders = b.checkout(tmp_path / "real" / "orders")
    (tmp_path / "links").mkdir()
    (tmp_path / "links" / "orders-link").symlink_to(orders, target_is_directory=True)
    (tmp_path / "links" / "platform-link").symlink_to(root, target_is_directory=True)
    what = b.files(orders / "app/x.py", root / "services/rates/a.py")
    direct = D().to_json(
        b.ask(what, setup=root / b.SETUP_NAME, home="platform", repos={"orders-service": orders})
    )
    linked = D().to_json(
        b.ask(
            what,
            setup=root / b.SETUP_NAME,
            home="platform",
            repos={"orders-service": tmp_path / "links" / "orders-link"},
        )
    )
    through = D().to_json(
        b.ask(
            b.files(
                tmp_path / "links" / "orders-link" / "app/x.py",
                tmp_path / "links" / "platform-link" / "services/rates/a.py",
            ),
            setup=tmp_path / "links" / "platform-link" / b.SETUP_NAME,
            home="platform",
            repos={"orders-service": tmp_path / "links" / "orders-link"},
        )
    )
    assert direct == linked == through
    assert json.loads(direct)["counts"]["files"] == {"given": 2, "placed": 2, "repo_unknown": 0}
    assert (
        json.loads(direct)["walk"]["input"]["unmatched_paths"] == []
        and len(json.loads(direct)["walk"]["changed"]) == 2
    )


BAD_NAMES = [
    "Pricing",
    "pricing service",
    "a:b",
    "",
    "-lead",
    ".lead",
    "x" * 65,
    "pricing/service",
    "prïcing",
    "a\nb",
]


@pytest.mark.parametrize("name", BAD_NAMES)
@pytest.mark.parametrize("where", ["repos", "home", "pair", "pull_request"])
def test_dwn1_49_a_repo_s_name_that_breaks_the_name_rule_is_refused_wherever_it_is_given(
    where: str, name: str, tmp_path: Path
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    what, kw = b.node("pricing"), {"repos": repos, "home": None}
    if where == "repos":
        kw["repos"] = {**repos, name: b.checkout(tmp_path / "extra")}
    elif where == "home":
        kw = {"repos": {}, "home": name}
    elif where == "pair":
        what = b.files(pairs=[(name, "app/x.py")])
    else:
        what = b.pull(repo=name, base="main")
    with pytest.raises(ValueError):
        b.ask(what, setup=setup, **kw)


@pytest.mark.parametrize("name", ["a", "0", "pricing-service", "a.b_c-d", "x" * 64, "9lives"])
def test_dwn1_49_a_name_that_meets_the_rule_is_taken(name: str, tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    got = b.doc(
        b.ask(
            b.files(pairs=[(name, "app/x.py")]),
            setup=setup,
            repos={**repos, name: b.checkout(tmp_path / "extra")},
        )
    )
    assert name in [r["repo"] for r in got["asked"]["repos"]]


def test_dwn1_13_two_repos_mapped_to_one_root_or_one_root_inside_another_are_refused_and_the_words_show_no_path(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    inner = b.checkout(tmp_path / "pricing-service" / "vendor" / "MARKED-PATH-77aa")
    (tmp_path / "alias").symlink_to(tmp_path / "pricing-service", target_is_directory=True)
    for extra in (
        {"twin": tmp_path / "pricing-service"},
        {"twin": tmp_path / "alias"},
        {"inner": inner},
        {"inner": tmp_path / "cs-agents" / "sub"},
    ):
        with pytest.raises(ValueError) as caught:
            b.ask(b.node("pricing"), setup=setup, repos={**repos, **extra})
        assert str(tmp_path) not in str(caught.value) and "MARKED-PATH-77aa" not in str(
            caught.value
        )


# --- DWN1.15, DWN1.16, DWN1.45: unplaced files, touches, pairs ------------------------------------


def test_dwn1_15_a_file_under_no_known_root_is_listed_by_position_takes_no_part_in_the_walk_and_its_path_is_nowhere(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    stray = tmp_path / "MARKED-PATH-77aa" / "deep" / "customers.csv"
    what = b.files(
        stray,
        repos["pricing-service"] / "app/pricing.py",
        tmp_path / "another-stray.py",
        pairs=[("booking-service", "app/routes.py")],
    )
    answer = b.ask(what, setup=setup, repos=repos)
    got = same(
        answer,
        ref.envelope(
            ask="files",
            setup=DEMO,
            touches={"pricing-service": ["app/pricing.py"], "booking-service": ["app/routes.py"]},
            files=(4, 2, [0, 2]),
            known=DEMO_REPOS,
            home="cs-agents",
            home_from="repos",
            pair_repos=["booking-service"],
        ),
    )
    assert got["asked"]["unplaced"] == [
        {"position": 0, "reason": "repo_unknown"},
        {"position": 2, "reason": "repo_unknown"},
    ]
    assert got["asked"]["files"] == {"given": 4, "placed": 2, "unplaced": 2} and got["counts"][
        "files"
    ] == {"given": 4, "placed": 2, "repo_unknown": 2}
    text = D().to_json(answer)
    for piece in ("MARKED-PATH-77aa", "customers.csv", "another-stray", str(tmp_path)):
        assert piece not in text
    assert sorted(c["node"] for c in got["walk"]["changed"]) == [
        "service:booking",
        "service:pricing",
    ]


def test_dwn1_15_a_files_ask_in_which_every_file_is_unplaced_is_an_answer_and_not_an_error(
    tmp_path: Path,
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    got = same(
        b.ask(b.files(tmp_path / "x.py", tmp_path / "cs-agents" / "y.py"), setup=setup),
        ref.envelope(ask="files", setup=DEMO, files=(2, 0, [0, 1])),
    )
    assert (
        got["walk"]["connected"] is False
        and got["walk"]["input"]["items"] == []
        and got["counts"]["files"]["repo_unknown"] == 2
    )


def test_dwn1_15_an_unplaced_file_is_never_walked_under_the_home_s_name(tmp_path: Path) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    got = b.doc(b.ask(b.files(tmp_path / "outside" / "tools.py"), setup=setup, home="cs-agents"))
    assert (
        got["walk"]["changed"] == []
        and got["walk"]["input"]["items"] == []
        and got["counts"]["core"] is False
    )
    assert got["asked"]["unplaced"] == [{"position": 0, "reason": "repo_unknown"}]


def test_dwn1_16_a_files_ask_is_the_paths_door_walk_of_one_touch_per_repo_holding_the_placed_paths_none_twice(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    p, k = repos["pricing-service"], repos["booking-service"]
    what = b.files(
        p / "app/pricing.py",
        k / "app/routes.py",
        k / "README.md",
        p / "app/pricing.py",
        p / "app/./pricing.py",
        pairs=[
            ("pricing-service", "app/pricing.py"),
            ("pricing-service", "docs/x.md"),
            ("booking-service", "README.md"),
        ],
    )
    answer = b.ask(what, setup=setup, repos=repos)
    m = ref.setup_map(DEMO, home="cs-agents")
    touches = [
        G().PathTouch(
            repo="booking-service",
            paths=("README.md", "app/routes.py"),
            renamed_from=(),
            whole=False,
        ),
        G().PathTouch(
            repo="pricing-service",
            paths=("app/pricing.py", "docs/x.md"),
            renamed_from=(),
            whole=False,
        ),
    ]
    changed, unmatched = G().changed_from_paths(m, touches=touches, services=())
    want = G().walk(
        m,
        door="paths",
        changed=changed,
        min_runs=30,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=False,
    )
    assert answer.walk == want and G().to_json(answer.walk) == G().to_json(want)


def test_dwn1_16_28_the_order_entries_are_given_in_changes_nothing(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    p, k, c = repos["pricing-service"], repos["booking-service"], repos["cs-agents"]
    paths = [
        p / "app/pricing.py",
        k / "app/routes.py",
        k / "README.md",
        c / "python-backend/airline/tools.py",
    ]
    pairs = [("pricing-service", "z.py"), ("booking-service", "a.py"), ("elsewhere", "q.py")]
    first = D().to_json(b.ask(b.files(*paths, pairs=pairs), setup=setup, repos=repos))
    again = D().to_json(
        b.ask(
            b.files(*reversed(paths), pairs=list(reversed(pairs))),
            setup=setup,
            repos=dict(reversed(list(repos.items()))),
        )
    )
    assert first == again


def test_dwn1_16_declaration_changed_is_true_exactly_when_the_setup_file_is_among_the_placed_paths(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    c = repos["cs-agents"]
    for what, want in (
        (b.files(setup), True),
        (b.files(c / "python-backend/x.py"), False),
        (b.files(pairs=[("cs-agents", "poisson.toml")]), True),
        (b.files(pairs=[("pricing-service", "poisson.toml")]), False),
        (b.files(c / "docs" / "poisson.toml"), False),
        (b.files(repos["pricing-service"] / "poisson.toml"), False),
        (b.files(c / "x.py", setup), True),
    ):
        answer = b.ask(what, setup=setup, repos=repos)
        assert answer.walk.input.declaration_changed is want
    unnamed = b.ask(b.files(setup), setup=setup)
    assert unnamed.walk.input.declaration_changed is False and b.doc(unnamed)["asked"][
        "unplaced"
    ] == [{"position": 0, "reason": "repo_unknown"}]


def test_dwn1_16_a_files_ask_with_no_entry_is_refused(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    with pytest.raises(ValueError):
        b.ask(b.files(), setup=setup, repos=repos)


def test_dwn1_45_38_a_pair_naming_a_repo_the_declaration_does_not_name_is_placed_and_unmatched(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    got = same(
        b.ask(b.files(pairs=[("somewhere-else", "a/b.py")]), setup=setup, repos=repos),
        ref.envelope(
            ask="files",
            setup=DEMO,
            touches={"somewhere-else": ["a/b.py"]},
            files=(1, 1, []),
            known=DEMO_REPOS,
            home="cs-agents",
            home_from="repos",
            pair_repos=["somewhere-else"],
        ),
    )
    entry = [r for r in got["asked"]["repos"] if r["repo"] == "somewhere-else"][0]
    assert (entry["declared"], entry["known"], entry["holds_node"]) == (False, False, False)
    assert (
        got["walk"]["input"]["unmatched_paths"] == ["somewhere-else:a/b.py"]
        and got["counts"]["unmatched_no_node"] == 1
    )
    assert got["walk"]["connected"] is False


BAD_PAIR_PATHS = [
    "",
    "/app/x.py",
    "app//x.py",
    "app/./x.py",
    "./x.py",
    "app/../x.py",
    "..",
    "../x.py",
    "app/..",
    "app/",
    "/",
    ".",
]


@pytest.mark.parametrize("path", BAD_PAIR_PATHS)
def test_dwn1_45_a_pair_s_path_that_is_empty_absolute_or_has_an_empty_dot_or_dot_dot_part_is_refused(
    path: str, tmp_path: Path
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    with pytest.raises(ValueError):
        b.ask(b.files(pairs=[("pricing-service", path)]), setup=setup, repos=repos)
    with pytest.raises(ValueError):
        b.ask(
            b.files(
                repos["pricing-service"] / "ok.py",
                pairs=[("pricing-service", "fine.py"), ("pricing-service", path)],
            ),
            setup=setup,
            repos=repos,
        )


def test_dwn1_45_a_pair_s_path_may_hold_a_colon_a_space_and_dots_inside_a_part(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    for path in ("a:b/c.py", "with space/x y.py", "...", ".hidden/..x", "app/x..py"):
        got = b.doc(b.ask(b.files(pairs=[("pricing-service", path)]), setup=setup, repos=repos))
        assert [c["node"] for c in got["walk"]["changed"]] == ["service:pricing"]


def test_dwn1_45_a_pair_touches_no_file_no_folder_and_no_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.support.dwn1_kit import repos as r

    setup, _ = b.demo_checkouts(tmp_path)
    real_stat, real_lstat, real_listdir, touched = os.stat, os.lstat, os.listdir, []

    def watch(real: Any) -> Any:
        def inner(path: Any, *a: Any, **k: Any) -> Any:
            touched.append(os.fspath(path) if not isinstance(path, int) else "")
            return real(path, *a, **k)

        return inner

    started = r.spawns(monkeypatch)
    monkeypatch.setattr(os, "stat", watch(real_stat))
    monkeypatch.setattr(os, "lstat", watch(real_lstat))
    monkeypatch.setattr(os, "listdir", watch(real_listdir))
    b.ask(
        b.files(
            pairs=[
                ("pricing-service", "MARKED-PATH-77aa/pricing.py"),
                ("ghost-repo", "MARKED-PATH-77aa/x.py"),
            ]
        ),
        setup=setup,
    )
    monkeypatch.undo()
    assert started == [] and not [
        t for t in touched if "MARKED-PATH-77aa" in str(t) or "ghost-repo" in str(t)
    ]


def test_dwn1_45_a_directory_given_as_a_file_is_placed_as_its_own_path_and_not_refused(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "platform", "platform")
    (root / "services" / "rates" / "inner").mkdir(parents=True)
    (root / "vendor" / "lib").mkdir(parents=True)
    got = same(
        b.ask(
            b.files(root / "services" / "rates", root / "vendor" / "lib", root / "services"),
            setup=root / b.SETUP_NAME,
            home="platform",
        ),
        ref.envelope(
            ask="files",
            setup=PLATFORM,
            touches={"platform": ["services/rates", "vendor/lib", "services"]},
            files=(3, 3, []),
            home="platform",
            home_from="home",
        ),
    )
    assert [c["node"] for c in got["walk"]["changed"]] == ["service:rates"]
    assert got["walk"]["input"]["unmatched_paths"] == ["platform:services", "platform:vendor/lib"]


# --- DWN1.21, DWN1.38, DWN1.47: asked.repos, holds_node, granted --------------------------------


def test_dwn1_21_every_repo_declared_mapped_named_as_home_or_named_by_a_pair_is_listed_once_sorted(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    extra = b.checkout(tmp_path / "zz-extra")
    got = b.doc(
        b.ask(
            b.files(pairs=[("aa-pair", "x.py"), ("pricing-service", "y.py")]),
            setup=setup,
            repos={"zz-extra": extra, "pricing-service": repos["pricing-service"]},
            home="my-own-name",
        )
    )
    rows = got["asked"]["repos"]
    assert [r["repo"] for r in rows] == [
        "aa-pair",
        "booking-service",
        "cs-agents",
        "my-own-name",
        "pricing-service",
        "zz-extra",
    ]
    assert [list(r) for r in rows] == [ref.REPO_KEYS] * 6
    by = {r["repo"]: r for r in rows}
    assert [by[n]["declared"] for n in by] == [False, True, True, False, True, False]
    assert [by[n]["known"] for n in by] == [False, False, False, True, True, True]
    assert all(
        r["looked_at"] is False and r["reason"] == "not_asked" and r["compared_from"] is None
        for r in rows
    )
    assert got["asked"]["home"] == "my-own-name" and got["counts"]["repos"] == {
        "declared": 3,
        "known": 3,
        "looked_at": 0,
        "holds_node": 3,
    }
    node = b.doc(b.ask(b.node("pricing"), setup=setup))["asked"]["repos"]
    assert [r["repo"] for r in node] == ["booking-service", "cs-agents", "pricing-service"] and all(
        r["reason"] == "not_asked" for r in node
    )


def test_dwn1_38_holds_node_is_true_exactly_when_some_node_of_the_map_has_that_repo(
    tmp_path: Path,
) -> None:
    for file, home, extra in (
        ("demo/poisson.toml", "cs-agents", "other"),
        ("today/one-dependency.toml", "cs-agents", "other"),
        ("today/several.toml", "elsewhere", "other"),
        ("platform/poisson.toml", "platform", "auth-lib"),
    ):
        root = b.checkout(tmp_path / file.replace("/", "-"))
        b.place_setup(root, file)
        answer = b.ask(b.files(pairs=[(extra, "x.py")]), setup=root / b.SETUP_NAME, home=home)
        holders = {n.repo for n in answer.map.nodes if n.repo is not None}
        rows = b.doc(answer)["asked"]["repos"]
        assert rows and all(r["holds_node"] is (r["repo"] in holders) for r in rows)
        assert b.doc(answer)["counts"]["repos"]["holds_node"] == sum(
            1 for r in rows if r["repo"] in holders
        )
    assert not [r for r in rows if r["repo"] == "platform" and not r["holds_node"]]


def test_dwn1_38_unmatched_no_node_counts_only_the_unmatched_paths_in_a_repo_no_node_belongs_to(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "platform", "platform")
    what = b.files(
        root / "Makefile",
        root / "docs/a.md",
        pairs=[
            ("nobody", "x.py"),
            ("nobody", "y.py"),
            ("auth-lib", "z.py"),
            ("platform", "services/rates/q.py"),
        ],
    )
    got = b.doc(b.ask(what, setup=root / b.SETUP_NAME, home="platform"))
    assert sorted(got["walk"]["input"]["unmatched_paths"]) == [
        "nobody:x.py",
        "nobody:y.py",
        "platform:Makefile",
        "platform:docs/a.md",
    ]
    assert got["counts"]["unmatched_paths"] == 4 and got["counts"]["unmatched_no_node"] == 2
    none = b.doc(b.ask(b.files(root / "Makefile"), setup=root / b.SETUP_NAME, home="platform"))
    assert none["counts"]["unmatched_paths"] == 1 and none["counts"]["unmatched_no_node"] == 0


def test_dwn1_47_granted_is_every_repo_the_declaration_names_and_the_home_s_name_whatever_is_on_the_machine(
    tmp_path: Path,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    want = G().to_json(ref.setup_map(DEMO, home="cs-agents"))
    texts = set()
    for mapping in (
        {},
        {"pricing-service": repos["pricing-service"]},
        {k: v for k, v in repos.items() if k != "cs-agents"},
        {"unrelated": b.checkout(tmp_path / "unrelated")},
    ):
        answer = b.ask(b.node("pricing"), setup=setup, repos=mapping, home="cs-agents")
        texts.add(G().to_json(answer.map))
        assert all(n.code for n in answer.map.nodes if n.repo is not None)
    assert texts == {want}
    assert G().to_json(b.ask(b.node("pricing"), setup=setup, repos=repos).map) == want
    assert (
        b.ask(b.node("pricing"), setup=setup, repos=repos).map.id
        == ref.setup_map(DEMO, home="cs-agents").id
    )


def test_dwn1_47_the_home_s_name_is_granted_though_the_declaration_does_not_name_it(
    tmp_path: Path,
) -> None:
    root = b.checkout(tmp_path / "h", "today/one-dependency.toml")
    named = b.ask(b.node("pricing"), setup=root / b.SETUP_NAME, home="cs-agents").map
    unnamed = b.ask(b.node("pricing"), setup=root / b.SETUP_NAME).map
    assert named == ref.setup_map(ONE, home="cs-agents") and unnamed == ref.setup_map(
        ONE, home=None
    )
    assert G().to_json(named) == G().to_json(ref.setup_map(ONE, home="cs-agents"))


# --- DWN1.48: absolute paths only ---------------------------------------------------------------


@pytest.mark.parametrize("which", ["setup", "map_file", "layer", "repos", "file"])
def test_dwn1_48_a_relative_path_given_to_downstream_is_refused(
    which: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup, _ = b.demo_checkouts(tmp_path)
    (tmp_path / "stored-map.json").write_text(b.stored_map())
    (tmp_path / "layer.json").write_text(b.text("demo/layer.json"))
    monkeypatch.chdir(tmp_path)
    args: dict[str, Any] = {
        "setup": str(setup),
        "map_file": None,
        "ask": b.node("pricing"),
        "environment": "local",
        "repos": {},
        "home": "cs-agents",
        "layer": None,
        "core_changed_at": None,
        "min_runs": 30,
        "as_of": b.AS_OF,
    }
    if which == "setup":
        args["setup"] = "cs-agents/poisson.toml"
    elif which == "map_file":
        args.update(setup=None, map_file="stored-map.json", environment=None, as_of=None, home=None)
    elif which == "layer":
        args["layer"] = "layer.json"
    elif which == "repos":
        args["repos"] = {"pricing-service": "pricing-service"}
    else:
        args["ask"] = b.files("cs-agents/python-backend/tools.py")
    with pytest.raises(ValueError):
        D().downstream(**args)
    for dotted in ("./", "../" + tmp_path.name + "/"):
        if which == "file":
            args["ask"] = b.files(dotted + "cs-agents/x.py")
            with pytest.raises(ValueError):
                D().downstream(**args)


def test_dwn1_48_a_path_like_object_is_taken_when_it_is_absolute(tmp_path: Path) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    answer = D().downstream(
        setup=setup,
        map_file=None,
        ask=b.node("pricing"),
        environment="local",
        repos=repos,
        home=None,
        layer=b.FIX / "demo" / "layer.json",
        core_changed_at=None,
        min_runs=30,
        as_of=b.AS_OF,
    )
    assert D().to_json(answer) == D().to_json(
        b.ask(b.node("pricing"), setup=setup, repos=repos, layer=b.FIX / "demo" / "layer.json")
    )


def test_dwn1_48_with_the_current_folder_changed_between_two_calls_the_answers_are_the_same_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    what = b.files(
        repos["pricing-service"] / "app/pricing.py",
        repos["cs-agents"] / "x.py",
        tmp_path / "stray.py",
    )
    monkeypatch.chdir(repos["cs-agents"])
    first = D().to_json(b.ask(what, setup=setup, repos=repos, layer=b.FIX / "demo" / "layer.json"))
    monkeypatch.chdir(repos["pricing-service"])
    second = D().to_json(b.ask(what, setup=setup, repos=repos, layer=b.FIX / "demo" / "layer.json"))
    monkeypatch.chdir("/")
    third = D().to_json(b.ask(what, setup=setup, repos=repos, layer=b.FIX / "demo" / "layer.json"))
    assert first == second == third


# --- the worked examples that need no git -------------------------------------------------------

CASES = b.read("asks/worked-examples.json")


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_the_worked_examples_that_need_no_git(case: dict[str, Any], tmp_path: Path) -> None:
    folders = {name: b.checkout(tmp_path / name) for name in case["checkouts"]}
    setup = b.place_setup(folders[case["in"]], case["setup"])
    if "name" in case:
        what = b.node(case["name"])
    else:
        what = b.files(*[tmp_path / f for f in case.get("files", [])], pairs=case.get("pairs", []))
    answer = b.ask(
        what,
        setup=setup,
        repos={n: folders[n] for n in case.get("repos", [])},
        home=case.get("home"),
        layer=b.FIX / case["layer"] if case.get("layer") else None,
        core_changed_at=b.at(case.get("core_changed_at")),
    )
    assert D().to_json(answer) == case["envelope"], "the answer is not the fixture's envelope"
    got, want = b.doc(answer), case["expect"]
    assert sorted(c["node"] for c in got["walk"]["changed"]) == want["changed"]
    assert {s["scenario"]: [s["outcome"], s["reason"]] for s in got["walk"]["scenarios"]} == want[
        "scenarios"
    ]
    for dotted, value in want.get("values", {}).items():
        at: Any = got
        for part in dotted.split("."):
            at = at[int(part)] if isinstance(at, list) else at[part]
        assert at == value, dotted


def reference_envelope(case: dict[str, Any]) -> str:
    """The reference's envelope for one worked example, from the case's own values. A file is
    placed by the checkout folder its path starts with: a mapped repo's by that name, the home
    checkout's by the home's name, and any other is unplaced."""
    setup = b.text(case["setup"] if "/" in case["setup"] else f"{case['setup']}/poisson.toml")
    repos = case.get("repos", [])
    home, home_from = ref.home_of(
        ref.setup_parts(setup)[1],
        repos_name=case["in"] if case["in"] in repos else None,
        home=case.get("home"),
    )
    common: dict[str, Any] = dict(
        setup=setup,
        known=repos,
        home=home,
        home_from=home_from,
        layer=b.text(case["layer"]) if case.get("layer") else None,
        core_changed_at=b.at(case.get("core_changed_at")),
    )
    if "name" in case:
        return str(ref.envelope(ask="node", name=case["name"], **common))
    touches: dict[str, list[str]] = {}
    unplaced = []
    for position, file in enumerate(case.get("files", [])):
        folder, _, path = file.partition("/")
        repo = folder if folder in repos else home if folder == case["in"] else None
        if repo is None:
            unplaced.append(position)
        else:
            touches.setdefault(repo, []).append(path)
    pairs = case.get("pairs", [])
    for repo, path in pairs:
        touches.setdefault(repo, []).append(path)
    given = len(case.get("files", [])) + len(pairs)
    return str(
        ref.envelope(
            ask="files",
            touches=touches,
            files=(given, given - len(unplaced), unplaced),
            pair_repos=[repo for repo, _ in pairs],
            **common,
        )
    )


def test_the_fixture_s_envelopes_are_what_the_reference_gives_and_carry_their_own_ids() -> None:
    assert [c["id"] for c in CASES] == [
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
        "7",
        "10",
        "11",
        "12",
        "15",
        "16",
        "18",
        "21",
    ]
    for case in CASES:
        assert case["envelope"] == reference_envelope(case), (
            f"case {case['id']}: the fixture's envelope is not the reference's"
        )
        assert ref.id_of(case["envelope"]) == json.loads(case["envelope"])["id"]
        raw = ref.raw_values(case["envelope"])
        assert list(raw) == ref.KEYS
        for key in ("receipt", "walk", "map"):
            assert ref.id_of(raw[key]) == json.loads(raw[key])["id"]
