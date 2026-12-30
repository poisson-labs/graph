"""What the answer could not place or read is said before anything else.

An edited file that is on no node, a file in no repo the command was told of, and a repo whose
working tree was not read each leave the lines below them partial. A scenario may then read
`not reached` while something that changed was never looked at, so `incomplete` is the first
detail line, names what was left out, and says the rest is not the whole answer.

It is printed exactly when the answer's JSON holds one of the three:

- `walk.input.unmatched_paths` holds a path;
- `asked.unplaced` holds an entry;
- the ask is about the working tree, and an entry of `asked.repos` has `looked_at` false.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests import map_strategies as gen
from tests import plain_helpers as p
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

kit, many = p.kit, p.many
CLOSING = "what that reaches is not known, so the lines below are not the whole answer"
NO_REPO = "in no repo this command was told of (--here NAME, --repo NAME=PATH)"


def left_out(answer: Any) -> list[str]:
    """What stands under `incomplete`, held to be the first detail line and to end with the
    closing sentence; empty when the label is not printed."""
    got = p.page(p.plain(answer))
    lines = got.under("incomplete")
    if lines:
        assert got.labels[0] == "incomplete", got.labels
        assert lines[-1] == CLOSING and lines.count(CLOSING) == 1, lines
        return lines[:-1]
    assert got.labels[0] == "asked" and CLOSING not in p.plain(answer)
    return []


def due(document: dict[str, Any]) -> bool:
    """Whether the answer's JSON says something was left out."""
    asked = document["asked"]
    return bool(
        document["walk"]["input"]["unmatched_paths"]
        or asked["unplaced"]
        or (asked["ask"] == "working_tree" and not all(e["looked_at"] for e in asked["repos"]))
    )


def no_match(document: dict[str, Any]) -> bool:
    return document["asked"]["ask"] == "node" and bool(document["walk"]["not_on_map"])


# --- exactly when ---------------------------------------------------------------------------------


def test_for_every_ask_of_the_kit_it_is_printed_exactly_when_the_json_says_something_was_left_out(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    seen = {True: 0, False: 0}
    asks = set()
    for asked in kit.asked:
        p.calm(monkeypatch, asked.cwd)
        document = json.loads(p.piped(capsys, *asked.words).out)
        labels = p.page(p.at_terminal(capsys, monkeypatch, *asked.words).out).labels
        wanted = due(document) and not no_match(document)
        assert ("incomplete" in labels) == wanted, asked.name
        assert not wanted or labels[0] == "incomplete", asked.name
        seen[wanted] += 1
        if wanted:
            asks.add(document["asked"]["ask"])
    assert min(seen.values()) >= 20, seen
    assert asks == {"files", "working_tree", "pull_request"}


@settings(
    max_examples=80,
    deadline=None,
    suppress_health_check=[*HealthCheck],
)
@given(world=gen.worlds(max_tables=10, max_runs=120), data=st.data())
def test_on_generated_declarations_runs_and_asks_it_is_printed_exactly_when_something_was_left_out(
    world: dict[str, Any], data: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    for answer in p.generated(world, data, tmp_path_factory.mktemp("generated")):
        document = b.doc(answer)
        if no_match(document):
            assert "incomplete" not in p.page(p.plain(answer)).labels
        else:
            assert bool(left_out(answer)) == due(document)


STATES: dict[str, dict[str, Any]] = {
    "nothing changed": {"connected": False, "changed": (), "downstream": (), "scenarios": ()},
    "no path to the agent": {
        "connected": False,
        "changed": (p.changed("service:svc-01", status="no_path"),),
        "downstream": (),
        "scenarios": (),
    },
    "every scenario reached": {"scenarios": (p.scenario("case-01", "reached", "core"),)},
    "reached and not": {
        "scenarios": (
            p.scenario("case-01", "reached", runs=42, reaching=31),
            p.scenario("case-02", "not_seen", runs=40),
        )
    },
    "none reached": {"scenarios": (p.scenario("case-01", "not_seen", runs=40),)},
    "not known": {"scenarios": (p.scenario("case-01", "unknown", "no_runs"),)},
}


@pytest.mark.parametrize("ask", ["node", "files", "working_tree", "pull_request"])
@pytest.mark.parametrize("state", list(STATES))
def test_it_goes_by_the_three_keys_alone_whatever_the_ask_and_whatever_was_reached(
    state: str, ask: str, many: Any
) -> None:
    walk = {"core": (p.core("service:svc-01"),), **STATES[state]}
    for paths, unplaced, unread, declared in itertools.product(range(3), repeat=4):
        repos = [p.repo("app"), p.repo("other", looked_at=False, reason="not_asked")][
            : 1 + (ask != "working_tree")
        ]
        repos += [
            p.repo(f"unread-{n}", looked_at=False, reason="not_known", declared=n < declared)
            for n in range(unread)
        ]
        answer = p.remade(
            many,
            walk=walk,
            paths=[f"app:docs/{n}.md" for n in range(paths)],
            asked={
                **p.given(9, unplaced),
                "ask": ask,
                "repos": tuple(repos),
                "merge_bases": ("a" * 40,),
                "head": "b" * 40,
            },
        )
        lines = []
        if paths:
            names = ", ".join(f"app:docs/{n}.md" for n in range(paths))
            lines.append(f"{paths} file{'s' * (paths > 1)} on no node of the map: {names}")
        if unplaced:
            known = ", ".join(entry["repo"] for entry in repos if entry["declared"])
            lines.append(
                f"{unplaced} file{'s' * (unplaced > 1)} {NO_REPO}; the map's repos: {known}"
            )
        if unread and ask == "working_tree":
            names = ", ".join(f"unread-{n}" for n in range(unread))
            lines.append(f"{unread} repo{'s' * (unread > 1)} not read (--repo NAME=PATH): {names}")
        assert left_out(answer) == lines, (paths, unplaced, unread, declared)


# --- files on no node -----------------------------------------------------------------------------


def test_a_file_on_no_node_is_named_as_the_json_names_it(kit: p.Kit) -> None:
    assert left_out(kit.answer("a file on no node, with runs")) == [
        "1 file on no node of the map: platform:notes.md"
    ]


def test_a_pull_request_that_touches_a_node_and_a_file_on_none_says_so_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = r.World(tmp_path).build(
        "app",
        [
            ["setup", "more/trio.toml"],
            ["write", "agent/main.py", "1\n"],
            ["commit", "base"],
            ["write", "agent/main.py", "2\n"],
            ["write", "notes.md", "2\n"],
            ["commit", "second"],
            ["settle"],
        ],
    )
    p.calm(monkeypatch, app.root)
    words = ["--pr", "--base", "HEAD~1", "--head", "HEAD", "--here", "app"]
    got = p.page(p.at_terminal(capsys, monkeypatch, *words).out)
    assert got.labels[:3] == ["incomplete", "asked", "changed"]
    assert got.under("incomplete")[0] == "1 file on no node of the map: app:notes.md"
    assert got.under("changed") == ["1 agent: trio"]
    assert got.under("reached")[0] == "2 scenarios: alpha, beta"


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> p.TwoRepos:
    made = p.TwoRepos(tmp_path / "two")
    p.calm(monkeypatch, made.agents.root)
    return made


NO_AGENTS = [
    "1 file on no node of the map: agents:agent/tools.py; the map has",
    "no repo named agents, it has: pricing-service",
]
SAFE_LOOKING = [
    "1 scenario: order_status (0 of 40 runs)",
    "none of its recorded runs called what changed on the map or",
    "anything it reaches",
]


@pytest.mark.parametrize(
    ("words", "items"),
    [
        (
            ["--path", "pricing-service:app/pricing.py", "--path", "agents:agent/tools.py"],
            NO_AGENTS,
        ),
        (
            ["--path", "pricing-service:app/pricing.py", "--file", "{stray}"],
            [
                "1 file in no repo this command was told of (--here NAME,",
                "--repo NAME=PATH); the map's repos: pricing-service",
            ],
        ),
        (["--working-tree", "{both}"], NO_AGENTS),
    ],
    ids=["a file on no node", "a file in no known repo", "the working tree"],
)
def test_a_scenario_reads_not_reached_only_under_what_was_left_out(
    words: list[str],
    items: list[str],
    two: p.TwoRepos,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    filled = [w.format(stray=tmp_path / "stray.py", both="{both}") for w in words if w != "{both}"]
    more = two.both if "{both}" in words else two.home
    got = p.page(p.at_terminal(capsys, monkeypatch, *filled, *more).out)
    assert got.labels[0] == "incomplete"
    assert got.under("incomplete")[: len(items)] == items
    assert got.under("reached") == ["1 scenario: refund_request (31 of 42 runs)"]
    assert got.under("not reached") == SAFE_LOOKING


# --- files in no known repo -----------------------------------------------------------------------


def test_a_file_in_no_known_repo_is_counted_and_never_named(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    line = f"1 file {NO_REPO}; the map's repos: app, booking-service, pricing-service"
    for name in ("a file in no known repo", "a pair, then a file in no known repo"):
        answer = kit.answer(name)
        assert left_out(answer) == [line], name
        text = p.plain(answer)
        assert "stray" not in text and str(kit.stray.parent) not in text
        for word in ("1st", "2nd", "first", "second", "position"):
            assert word not in text, f"{name}: the lines point at one of the files: {word}"
    assert p.page(p.plain(kit.answer("a pair, then a file in no known repo"))).under("asked") == [
        "2 files; environment local"
    ]


def test_with_no_repo_on_the_map_no_words_are_said_of_the_map_s_repos(many: Any) -> None:
    asked = p.given(2, 2)
    none = p.remade(many, asked={**asked, "repos": ()})
    assert left_out(none) == [f"2 files {NO_REPO}"]
    given = p.remade(many, asked={**asked, "repos": (p.repo("extra", declared=False),)})
    assert left_out(given) == [f"2 files {NO_REPO}"], "a repo the map does not name is offered"
    both = p.remade(
        many, asked={**asked, "repos": (p.repo("extra", declared=False), p.repo("mine"))}
    )
    assert left_out(both) == [f"2 files {NO_REPO}; the map's repos: mine"]


# --- repos that were not read ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "line"),
    [
        (
            "one repo read of three",
            "2 repos not read (--repo NAME=PATH): booking-service, pricing-service",
        ),
        ("a folder that is no checkout", "1 repo not read (--repo NAME=PATH): extra"),
        (
            "a working tree on a stored map, nothing read",
            "3 repos not read (--repo NAME=PATH): auth-lib, orders-service, platform",
        ),
        (
            "a working tree on a stored map, one repo read",
            "2 repos not read (--repo NAME=PATH): auth-lib, orders-service",
        ),
        ("one repo of two", "1 repo not read (--repo NAME=PATH): pricing-service"),
    ],
)
def test_a_working_tree_ask_names_each_repo_it_did_not_read(
    name: str, line: str, kit: p.Kit
) -> None:
    assert line in left_out(kit.answer(name))


def test_a_repo_given_that_is_no_checkout_is_named_though_the_map_does_not_name_it(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every repo the map names was read and is clean: the one thing left out is the folder."""
    answer = kit.answer("a folder that is no checkout")
    entries = {entry["repo"]: entry for entry in answer.asked.repos}
    assert entries["extra"]["declared"] is False and entries["extra"]["looked_at"] is False
    assert all(entry["looked_at"] for name, entry in entries.items() if name != "extra")
    [asked] = [one for one in kit.asked if one.name == "a folder that is no checkout"]
    p.calm(monkeypatch, asked.cwd)
    got = p.at_terminal(capsys, monkeypatch, *asked.words)
    assert got.out.split("\n\n", 1)[1].startswith(
        "  incomplete   1 repo not read (--repo NAME=PATH): extra\n"
    )


def test_a_declared_repo_given_as_a_folder_that_is_no_checkout_is_named(
    kit: p.Kit,
) -> None:
    repos = {"pricing-service": kit.no_checkout, "booking-service": kit.trio["booking-service"]}
    answer = b.ask(b.tree(), setup=kit.trio["app"] / "poisson.toml", home="app", repos=repos)
    assert left_out(answer) == ["1 repo not read (--repo NAME=PATH): pricing-service"]


def test_a_scenario_not_reached_stands_under_a_repo_that_was_not_read(
    kit: p.Kit, tmp_path: Path
) -> None:
    layer = tmp_path / "own" / "layer.json"
    run = D().LayerRun
    D().write_layer(
        str(layer),
        system="trio",
        environment="local",
        core_changed_at=None,
        runs=[
            run(scenario="alpha", at=p.AT, tools=("quote",), count=31),
            run(scenario="beta", at=p.AT, tools=("own_tool",), count=31),
        ],
    )
    app = kit.trio["app"]
    repos = {"pricing-service": kit.edited["pricing-service"]}
    answer = b.ask(b.tree(), setup=app / "poisson.toml", home="app", repos=repos, layer=layer)
    got = p.page(p.plain(answer))
    assert left_out(answer) == ["1 repo not read (--repo NAME=PATH): booking-service"]
    assert got.under("changed") == ["1 service: pricing"]
    assert got.under("not reached")[0] == "1 scenario: beta (0 of 31 runs)"


@pytest.mark.parametrize(
    "name",
    [
        "a pull request beside two repos",
        "history, a pull request from feature",
        "demo/poisson.toml node pricing",
        "a stored map, a node",
        "three repos read, nothing changed",
        "a stored map, a path",
    ],
)
def test_no_repo_is_listed_as_not_read_where_none_was_asked_to_be(name: str, kit: p.Kit) -> None:
    answer = kit.answer(name)
    if answer.asked.ask != "working_tree":
        assert [e for e in answer.asked.repos if not e["looked_at"]], "the case shows nothing"
    assert "not read" not in p.plain(answer)
    if not answer.walk.input.unmatched_paths:
        assert left_out(answer) == []


# --- together -------------------------------------------------------------------------------------


def test_all_three_stand_in_one_order_each_on_its_own_line(many: Any) -> None:
    answer = p.remade(
        many,
        paths=["app:docs/a.md", "app:docs/b.md"],
        asked={
            **p.given(3, 1),
            "ask": "working_tree",
            "repos": (p.repo("app"), p.repo("other", looked_at=False, reason="not_known")),
        },
    )
    assert left_out(answer) == [
        "2 files on no node of the map: app:docs/a.md, app:docs/b.md",
        f"1 file {NO_REPO}; the map's repos: app, other",
        "1 repo not read (--repo NAME=PATH): other",
    ]
    assert (
        p.plain(answer, 80)
        .split("\n\n", 1)[1]
        .startswith(
            "  incomplete   2 files on no node of the map: app:docs/a.md, app:docs/b.md\n"
            "               1 file in no repo this command was told of (--here NAME,\n"
            "               --repo NAME=PATH); the map's repos: app, other\n"
            "               1 repo not read (--repo NAME=PATH): other\n"
            "               what that reaches is not known, so the lines below are not the\n"
            "               whole answer\n"
            "  asked        "
        )
    )


def test_a_name_that_matches_no_node_leaves_nothing_out(kit: p.Kit) -> None:
    for asked in kit.asked:
        if asked.answer.asked.ask == "node":
            assert "incomplete" not in p.page(p.plain(asked.answer)).labels, asked.name
