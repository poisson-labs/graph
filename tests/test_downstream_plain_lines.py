"""What each line of the plain answer says, and which key of the answer it is read from.

`poisson-graph downstream` prints, at a terminal, a verdict line and then a few lines, each with
a label from a closed list. Here every label's line is held for every ask of the kit, and with
exact words for the shapes no fixture reaches. What is left out (`incomplete`) has a file of its
own, and so do the width of the lines and the characters in them.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests import plain_helpers as p
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b

kit, many = p.kit, p.many
GROUPS = {"reached": "reached", "not_seen": "not reached", "unknown": "not known"}


def shown(answer: Any, width: int = p.UNWRAPPED) -> p.Page:
    return p.page(p.plain(answer, width))


def kinds(line: str) -> dict[str, list[str]]:
    """`1 service: a; 2 tools: b, c` read back: each kind's word with its names."""
    out: dict[str, list[str]] = {}
    for part in line.split("; "):
        found = re.fullmatch(r"(\d+) ([a-z ]+): (.*)", part)
        assert found is not None, f"not a kind with its names: {part!r}"
        names = found[3].split(", ")
        assert int(found[1]) == len(names), part
        assert found[2] not in out, f"{found[2]!r} is printed twice"
        out[found[2]] = names
    return out


def words_for(answer: Any, ids: list[str]) -> dict[str, list[str]]:
    """The same, from the node ids of the answer."""
    held = {node.id: node for node in answer.map.nodes}
    out: dict[str, list[str]] = {}
    for kind, (one, several) in want.KIND_WORDS.items():
        names = [held[i].name for i in ids if held[i].kind == kind]
        if names:
            out[one if len(names) == 1 else several] = names
    return out


# --- the verdict line and the shape ---------------------------------------------------------------


def test_the_verdict_line_is_the_verdict_and_the_sentence_of_the_json_document(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests import cli2_helpers as c

    wrapped = 0
    for asked in kit.asked:
        p.calm(monkeypatch, asked.cwd)
        document, _ = c.one_document(p.piped(capsys, "--json", *asked.words).out)
        sentence, answer = document["sentence"], document["answer"]
        if document["verdict"] == "answered":
            none = not answer["walk"]["connected"] and answer["counts"]["scenarios"]["total"] > 0
            assert ("no scenario was looked at" in sentence) is none, asked.name
        line = f"{document['verdict']}  {sentence}"
        got = p.at_terminal(capsys, monkeypatch, *asked.words)
        assert got.out == p.plain(asked.answer, 80), asked.name
        for text in (got.out, p.plain(asked.answer, 40)):
            head = p.page(text).head
            assert " ".join([head[0], *[later[2:] for later in head[1:]]]) == line, asked.name
        if document["verdict"] == "answered":
            assert len(head) > 1 and all(len(one) <= 40 for one in head), asked.name
            wrapped += 1
    assert wrapped > 100


def test_the_labels_are_the_closed_list_s_in_its_order_each_at_most_once(kit: p.Kit) -> None:
    seen = set()
    for asked in kit.asked:
        labels = shown(asked.answer).labels
        assert labels == [label for label in want.LABELS if label in labels], asked.name
        seen |= set(labels)
    assert seen == set(want.LABELS), "an ask of the kit reaches every label"


def test_the_last_line_says_how_to_get_the_json_in_every_answer(kit: p.Kit) -> None:
    line = "  json         add --json, or pipe the output, to get the whole answer"
    for asked in kit.asked:
        printed = p.plain(asked.answer, 80).splitlines()
        assert printed[-1] == line and printed.count(line) == 1, asked.name


# --- asked ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("demo/poisson.toml node pricing", "the node pricing; environment local"),
        (
            "demo/poisson.toml node pricing with runs, five needed, at a time",
            "the node pricing; environment local; as of 2026-11-12T10:00:00Z",
        ),
        ("demo/poisson.toml no such node", "the node no-such-node-on-any-map; environment local"),
        ("demo/poisson.toml a path in no repo", "1 file; environment local"),
        ("demo/poisson.toml a path in pricing-service", "2 files; environment local"),
        ("solo, the working tree, nothing changed", "the uncommitted changes in solo; "),
        (
            "three repos read, files changed",
            "the uncommitted changes in app, booking-service, pricing-service; environment local",
        ),
        ("one repo read of three", "the uncommitted changes in app; environment local"),
        ("a stored map, a node", "the node rates"),
        ("a stored map, a path", "1 file"),
        (
            "a working tree on a stored map, nothing read",
            "the uncommitted changes; no repo was read",
        ),
        ("a working tree on a stored map, one repo read", "the uncommitted changes in platform"),
    ],
)
def test_asked_says_what_was_asked(name: str, line: str, kit: p.Kit) -> None:
    got = shown(kit.answer(name)).under("asked")
    whole = line + "environment local" if line.endswith("; ") else line
    assert got == [whole]


def test_an_answer_on_a_stored_map_shows_neither_an_environment_nor_a_date(kit: p.Kit) -> None:
    answer = kit.answer("a stored map, a node")
    assert (answer.asked.environment, answer.asked.as_of) == (None, None)
    assert answer.walk.environment, "the walk itself does hold one"
    text = p.plain(answer)
    assert "environment" not in text and "as of" not in text and "None" not in text


@pytest.mark.parametrize("kind", ["config", "index"])
def test_a_kind_of_change_is_named_exactly_when_one_was_given(kind: str, tmp_path: Any) -> None:
    setup = b.checkout(tmp_path / "app") / "poisson.toml"
    setup.write_text(p.many_of_each(2))
    kw: dict[str, Any] = {"setup": setup, "home": "app", "as_of": p.NO_DATE}
    got = shown(b.ask(b.node("search-01", kind), **kw)).under("asked")
    assert got == [f"the node search-01, change kind {kind}; environment local"]
    without = shown(b.ask(b.node("search-01"), **kw)).under("asked")
    assert without == ["the node search-01; environment local"]


def test_since_names_the_home_repo_once_and_the_commit_s_first_twelve_characters(
    kit: p.Kit,
) -> None:
    answer = kit.answer("since a commit, two repos")
    commit = answer.asked.since
    assert len(commit) >= 40
    assert shown(answer).under("asked") == [
        f"the uncommitted changes in agents, pricing-service, and the commits of agents since {commit[:12]}; environment local"
    ]


def test_where_no_repo_was_read_nothing_is_said_of_since(kit: p.Kit) -> None:
    answer = kit.answer("since a commit, two repos")
    unread = tuple({**entry, "looked_at": False} for entry in answer.asked.repos)
    got = shown(p.remade(answer, asked={"repos": unread}))
    assert got.under("asked") == ["the uncommitted changes; no repo was read; environment local"]


def test_a_pull_request_names_its_repo_the_merge_base_and_the_head(kit: p.Kit) -> None:
    answer = kit.answer("history, a pull request from feature")
    base, head = answer.asked.merge_bases[0], answer.asked.head
    assert len(answer.asked.merge_bases) == 1
    text = p.plain(answer)
    assert p.page(text).under("asked") == [
        f"the commits of app from {base[:12]} to {head[:12]}; environment local"
    ]
    assert not re.search(r"[0-9a-f]{13}", text), "a commit id is longer than twelve characters"
    for word in ("feature", "main", "refs/"):
        assert word not in text, f"a ref's name is printed: {word}"


@pytest.mark.parametrize(
    ("bases", "words"),
    [
        (1, ""),
        (2, " and 1 more merge base"),
        (3, " and 2 more merge bases"),
        (1_002, " and 1,001 more merge bases"),
    ],
)
def test_a_pull_request_with_several_merge_bases_names_the_first_and_counts_the_rest(
    bases: int, words: str, kit: p.Kit
) -> None:
    ids = tuple(f"{n:040x}" for n in range(1, bases + 1))
    answer = p.remade(
        kit.answer("history, a pull request from feature"), asked={"merge_bases": ids}
    )
    head = answer.asked.head[:12]
    assert shown(answer).under("asked") == [
        f"the commits of app from 000000000000{words} to {head}; environment local"
    ]


def test_a_pull_request_of_another_repo_names_that_repo_and_not_the_home_one(kit: p.Kit) -> None:
    repos = {name: root for name, root in kit.trio.items() if name != "app"}
    answer = b.ask(
        b.pull(repo="pricing-service", base="HEAD", head="HEAD"),
        setup=kit.trio["app"] / "poisson.toml",
        home="app",
        repos=repos,
        as_of=p.NO_DATE,
    )
    commit = answer.asked.head[:12]
    assert shown(answer).under("asked") == [
        f"the commits of pricing-service from {commit} to {commit}; environment local"
    ]


@pytest.mark.parametrize(
    ("asked", "line"),
    [
        ({"as_of": p.AT}, "the node svc-01; environment local; as of 2026-12-01T00:00:00Z"),
        ({"as_of": None}, "the node svc-01; environment local"),
        ({"as_of": p.AT, "environment": None}, "the node svc-01; as of 2026-12-01T00:00:00Z"),
        ({"environment": None}, "the node svc-01"),
    ],
)
def test_the_environment_and_the_date_are_each_shown_exactly_when_there_is_one(
    asked: dict[str, Any], line: str, many: Any
) -> None:
    assert shown(p.remade(many, asked=asked)).under("asked") == [line]


# --- changed and reaches --------------------------------------------------------------------------


def test_changed_and_reaches_name_exactly_the_walk_s_nodes_each_once_under_its_kind(
    kit: p.Kit,
) -> None:
    checked = 0
    for asked in kit.asked:
        walk = asked.answer.walk
        if walk.not_on_map and asked.answer.asked.ask == "node":
            continue
        got = shown(asked.answer)
        first = list(dict.fromkeys(entry.node for entry in walk.changed))
        then = [entry.node for entry in walk.downstream if entry.node not in first]
        if not first:
            assert got.under("changed") == ["nothing on the map"], asked.name
            assert "reaches" not in got.labels, asked.name
            continue
        for label, ids, none in (
            ("changed", first, None),
            ("reaches", then, "nothing else on the map"),
        ):
            words = words_for(asked.answer, ids)
            assert all(len(names) <= 8 for names in words.values()), asked.name
            [line] = got.under(label)
            if not ids:
                assert line == none, asked.name
                continue
            read = kinds(line)
            assert read == words and list(read) == list(words), f"{asked.name}: {line}"
        checked += 1
    assert checked > 100


def test_a_node_changed_in_two_ways_is_printed_and_counted_once(many: Any) -> None:
    twice = (p.changed("service:svc-01"), p.changed("service:svc-01", "config"))
    answer = p.remade(many, walk={"changed": twice, "downstream": (p.reached("tool:tool-01"),)})
    got = shown(answer)
    assert got.under("changed") == ["1 service: svc-01"]
    assert got.head[0].startswith("answered  1 changed node; ")


def test_a_changed_node_is_not_listed_again_under_reaches(many: Any) -> None:
    entries = tuple(p.reached(node) for node in ("service:svc-01", "service:svc-02"))
    answer = p.remade(many, walk={"changed": (p.changed("service:svc-01"),), "downstream": entries})
    assert shown(answer).under("reaches") == ["1 service: svc-02"]
    alone = p.remade(
        many, walk={"changed": (p.changed("service:svc-01"),), "downstream": entries[:1]}
    )
    assert shown(alone).under("reaches") == ["nothing else on the map"]


KIND_LINES = {
    "agent": ("1 agent", "2 agents"),
    "service": ("1 service", "2 services"),
    "job": ("1 job", "2 jobs"),
    "channel": ("1 channel", "2 channels"),
    "shared": ("1 shared part", "2 shared parts"),
    "memory": ("1 memory store", "2 memory stores"),
    "index": ("1 index", "2 indexes"),
    "model": ("1 model", "2 models"),
    "prompt": ("1 prompt", "2 prompts"),
    "tool": ("1 tool", "2 tools"),
}


@pytest.mark.parametrize("each", [1, 2])
def test_every_kind_has_its_word_for_one_and_for_several_in_the_order_of_kinds(
    each: int, many: Any
) -> None:
    import dataclasses

    nodes = list(many.map.nodes)
    agent = next(node for node in nodes if node.kind == "agent")
    nodes.append(dataclasses.replace(agent, id="agent:second", name="second"))
    picked = {k: [n for n in nodes if n.kind == k][:each] for k in KIND_LINES}
    line = "; ".join(
        f"{KIND_LINES[kind][each - 1]}: {', '.join(node.name for node in picked[kind])}"
        for kind in KIND_LINES
    )
    ids = [node.id for some in picked.values() for node in some]
    as_changed = p.remade(
        p.with_nodes(many, nodes),
        walk={"changed": tuple(p.changed(i, None) for i in ids), "downstream": ()},
    )
    assert shown(as_changed).under("changed") == [line]
    as_reached = p.remade(
        p.with_nodes(many, nodes),
        walk={
            "changed": (p.changed("service:svc-09"),),
            "downstream": tuple(p.reached(i) for i in ids),
        },
    )
    assert shown(as_reached).under("reaches") == [line]


def test_a_tool_and_a_service_of_one_name_stand_each_under_its_own_kind(tmp_path: Any) -> None:
    cited = {"version_from": "git", "cited": ["app:a.py:1"]}
    setup = b.checkout(tmp_path / "app") / "poisson.toml"
    setup.write_text(
        b.toml(
            {
                "system": "helper",
                "depends": {
                    "helper": {"kind": "agent", "repo": "app", **cited},
                    "checkout": {"kind": "service", "tools": ["checkout"], **cited},
                    "orders": {"kind": "service", "tools": ["list_orders"], **cited},
                },
                "scenarios": ["buy"],
            }
        )
    )
    got = shown(b.ask(b.node("checkout"), setup=setup, home="app"))
    assert kinds(got.under("changed")[0])["service"] == ["checkout"]
    everything = {**kinds(got.under("changed")[0])}
    if got.under("reaches") != ["nothing else on the map"]:
        everything.update(kinds(got.under("reaches")[0]))
    assert everything == {"service": ["checkout"], "tool": ["checkout"]}


# --- the scenarios --------------------------------------------------------------------------------


def test_every_scenario_is_named_under_the_one_group_its_outcome_names(kit: p.Kit) -> None:
    seen: dict[str, int] = dict.fromkeys(GROUPS, 0)
    for asked in kit.asked:
        walk = asked.answer.walk
        if not walk.connected:
            continue
        assert walk.scenarios or asked.answer.counts.scenarios["total"] == 0, asked.name
        got = shown(asked.answer)
        groups = p.grouped(got)
        for outcome, label in GROUPS.items():
            names = [entry.scenario for entry in walk.scenarios if entry.outcome == outcome]
            assert groups[label].count == len(names), f"{asked.name}: under {label!r}"
            assert set(groups[label].names) <= set(names), f"{asked.name}: under {label!r}"
            assert len(set(groups[label].names)) == len(groups[label].names), asked.name
            assert bool(names) == (label in got.labels), f"{asked.name}: {label!r}"
            seen[outcome] += len(names)
        assert sum(group.count for group in groups.values()) == len(walk.scenarios), asked.name
        text = p.plain(asked.answer)
        for entry in walk.scenarios:
            mark = f"{entry.scenario} ("
            if not any(entry.scenario in group.names for group in groups.values()):
                continue
            if entry.outcome == "not_seen":
                assert f"{entry.scenario} (0 of {entry.runs:,} runs)" in text, asked.name
            elif entry.outcome == "reached" and entry.reason != "core":
                runs = f"{entry.scenario} ({entry.reaching:,} of {entry.runs:,} runs)"
                assert runs in text, asked.name
            else:
                assert mark not in text, f"{asked.name}: {entry.scenario} carries runs"
    assert min(seen.values()) >= 20, seen


ONE = [p.scenario("case-01", "reached", runs=42, reaching=31)]
SEVERAL = [*ONE, p.scenario("case-02", "reached", runs=9, reaching=1)]
QUIET = [p.scenario("case-03", "not_seen", runs=40)]
QUIETER = [*QUIET, p.scenario("case-04", "not_seen", runs=31)]
CORE = [p.scenario("case-05", "reached", "core", runs=7, reaching=3)]
CORES = [*CORE, p.scenario("case-06", "reached", "core")]


@pytest.mark.parametrize(
    ("scenarios", "reached", "not_reached"),
    [
        (ONE, ["1 scenario: case-01 (31 of 42 runs)"], []),
        (SEVERAL, ["2 scenarios: case-01 (31 of 42 runs), case-02 (1 of 9 runs)"], []),
        (
            QUIET,
            [],
            [
                "1 scenario: case-03 (0 of 40 runs)",
                "none of its recorded runs called what changed on the map or anything it reaches",
            ],
        ),
        (
            QUIETER,
            [],
            [
                "2 scenarios: case-03 (0 of 40 runs), case-04 (0 of 31 runs)",
                "none of their recorded runs called what changed on the map or anything it reaches",
            ],
        ),
        (
            CORE,
            [
                "1 scenario: case-05",
                "svc-02 is part of every run, so every scenario is reached",
            ],
            [],
        ),
        (
            [*ONE, *CORES, *QUIET],
            [
                "1 scenario: case-01 (31 of 42 runs)",
                "2 scenarios: case-05, case-06",
                "svc-02 is part of every run, so every scenario is reached",
            ],
            [
                "1 scenario: case-03 (0 of 40 runs)",
                "none of its recorded runs called what changed on the map or anything it reaches",
            ],
        ),
    ],
    ids=["one by runs", "two by runs", "one not", "two not", "one by core", "all of them"],
)
def test_the_groups_carry_their_runs_and_their_sentence(
    scenarios: list[Any], reached: list[str], not_reached: list[str], many: Any
) -> None:
    answer = p.remade(
        many, walk={"scenarios": tuple(scenarios), "core": (p.core("service:svc-02"),)}
    )
    got = shown(answer)
    assert got.under("reached") == reached
    assert got.under("not reached") == not_reached
    assert got.under("not known") == []


@pytest.mark.parametrize(
    ("core", "line"),
    [
        (
            [("model:model-02", "changed"), ("model:model-02", "downstream")],
            "model-02 is part of every run, so every scenario is reached",
        ),
        (
            [
                ("agent:helper", "uses"),
                ("model:model-02", "changed"),
                ("model:model-02", "downstream"),
                ("service:svc-03", "changed"),
                ("service:svc-01", "downstream"),
                ("memory:store-04", "changed"),
            ],
            "helper, svc-01, svc-03, store-04, model-02 are part of every run, so every scenario is reached",
        ),
    ],
    ids=["one node twice", "several kinds"],
)
def test_the_core_nodes_are_named_once_each_in_the_order_of_kinds(
    core: list[tuple[str, str]], line: str, many: Any
) -> None:
    answer = p.remade(
        many, walk={"scenarios": tuple(CORES), "core": tuple(p.core(*one) for one in core)}
    )
    assert shown(answer).under("reached") == ["2 scenarios: case-05, case-06", line]


NOT_LOOKED_AT = "no changed node reaches the agent on this map today"


@pytest.mark.parametrize(
    ("name", "line"),
    [
        (
            "solo, the working tree, nothing changed",
            f"none of the 2 was looked at: {NOT_LOOKED_AT}",
        ),
        ("lab/poisson.toml node island", f"none of the 8 was looked at: {NOT_LOOKED_AT}"),
        ("platform/poisson.toml node auth-lib", f"none of the 3 was looked at: {NOT_LOOKED_AT}"),
    ],
    ids=["nothing changed", "no path to the agent", "a path that waits on a release"],
)
def test_where_no_scenario_was_looked_at_one_line_says_so_and_no_group_is_printed(
    name: str, line: str, kit: p.Kit
) -> None:
    answer = kit.answer(name)
    assert not answer.walk.connected
    got = shown(answer)
    total = answer.counts.scenarios["total"]
    assert got.under("scenarios") == [re.sub(r"the \d+ was", f"the {total} was", line)]
    assert not {"reached", "not reached", "not known"} & set(got.labels)


def test_the_three_ways_there_are_the_three_the_kit_gives(kit: p.Kit) -> None:
    def statuses(name: str) -> set[str]:
        return {entry.status for entry in kit.answer(name).walk.changed}

    assert statuses("solo, the working tree, nothing changed") == set()
    assert statuses("lab/poisson.toml node island") == {"no_path"}
    assert statuses("platform/poisson.toml node auth-lib") == {"pending_only"}


@pytest.mark.parametrize(
    ("total", "lines"),
    [
        (0, []),
        (1, [f"the 1 scenario was not looked at: {NOT_LOOKED_AT}"]),
        (2, [f"none of the 2 was looked at: {NOT_LOOKED_AT}"]),
        (1_204, [f"none of the 1,204 was looked at: {NOT_LOOKED_AT}"]),
    ],
)
@pytest.mark.parametrize("status", [None, "no_path", "pending_only"])
def test_the_line_goes_by_how_many_scenarios_the_map_has_and_not_by_why(
    status: str | None, total: int, lines: list[str], many: Any
) -> None:
    first = () if status is None else (p.changed("service:svc-01", status=status),)
    answer = p.remade(
        many,
        walk={"connected": False, "changed": first, "downstream": (), "scenarios": ()},
        total=total,
    )
    got = shown(answer)
    assert got.under("scenarios") == lines
    assert not {"reached", "not reached", "not known"} & set(got.labels)
    assert ("changed" in got.labels) and ("reaches" in got.labels) == (status is not None)


# --- not known --------------------------------------------------------------------------------------

NOT_KNOWN = {
    "no_runs": (
        "no run of it is recorded yet, so whether the change reaches it is not known",
        "no run of them is recorded yet, so whether the change reaches them is not known",
    ),
    "too_few_runs": (
        "fewer than 30 runs of it are recorded: too few to say the change does not reach it",
        "fewer than 30 runs of them are recorded: too few to say the change does not reach them",
    ),
    "stale": (
        "its recorded runs go back to before the last change to the agent or a core part",
        "their recorded runs go back to before the last change to the agent or a core part",
    ),
    "not_observed": ("the change reaches the agent by a way that recorded runs do not show",) * 2,
    "undeclared_tool": (
        "its runs called a tool that nothing on the map serves, so what is behind that tool is not known",
        "their runs called a tool that nothing on the map serves, so what is behind that tool is not known",
    ),
    "stale_map": (
        "a link on the path was last seen or confirmed before something at one of its ends changed",
    )
    * 2,
    "dead_end": (
        "the change is handed on to a part that the map shows nothing after, so where it ends is not known",
    )
    * 2,
    "unmatched_path": (
        "a file that changed is on no node of the map, so what it touches is not known",
    )
    * 2,
}


def test_there_is_a_sentence_for_every_reason_the_walk_can_give() -> None:
    assert tuple(NOT_KNOWN) == tuple(p.objects().UNKNOWN_REASONS)


@pytest.mark.parametrize("reason", list(NOT_KNOWN))
def test_each_reason_has_its_own_sentence_for_one_scenario_and_for_several(
    reason: str, many: Any
) -> None:
    runs = 0 if reason == "no_runs" else 12
    entries = [p.scenario(f"case-0{n}", "unknown", reason, runs=runs) for n in (1, 2, 3)]
    one = shown(p.remade(many, walk={"scenarios": (entries[0],)}))
    assert one.under("not known") == ["1 scenario: case-01", NOT_KNOWN[reason][0]]
    three = shown(p.remade(many, walk={"scenarios": tuple(entries)}))
    assert three.under("not known") == [
        "3 scenarios: case-01, case-02, case-03",
        NOT_KNOWN[reason][1],
    ]
    for got in (one, three):
        assert not {"reached", "not reached"} & set(got.labels)


@pytest.mark.parametrize("reason", list(NOT_KNOWN))
def test_each_reason_is_reached_by_an_ask_of_the_kit_and_says_the_same_there(
    reason: str, kit: p.Kit
) -> None:
    checked = 0
    for asked in kit.asked:
        names = [e.scenario for e in asked.answer.walk.scenarios if e.reason == reason]
        if not names:
            continue
        lines = shown(asked.answer).under("not known")
        sentence = NOT_KNOWN[reason][0 if len(names) == 1 else 1]
        sentence = sentence.replace("than 30 runs", f"than {asked.answer.asked.min_runs} runs")
        assert sentence in lines, asked.name
        above = lines[lines.index(sentence) - 1]
        count = f"{len(names)} scenario{'' if len(names) == 1 else 's'}: "
        assert above.startswith(count) and p.named(above[len(count) :]) == names[:8]
        checked += 1
    assert checked, f"no ask of the kit gives {reason}"


def test_several_reasons_stand_in_the_walk_s_order_with_the_label_on_the_first_only(
    many: Any,
) -> None:
    entries = [
        p.scenario(f"case-{n:02d}", "unknown", reason, runs=5)
        for n, reason in enumerate(reversed(NOT_KNOWN), start=1)
    ]
    answer = p.remade(many, walk={"scenarios": tuple(entries)}, asked={"min_runs": 1_000})
    names = {entry.reason: entry.scenario for entry in entries}
    lines = [
        line.replace("than 30 runs", "than 1,000 runs")
        for reason, (one, _) in NOT_KNOWN.items()
        for line in (f"1 scenario: {names[reason]}", one)
    ]
    text = p.plain(answer)
    assert p.page(text).under("not known") == lines
    assert text.count("  not known    ") == 1


def test_the_fixed_words_hold_no_name_of_a_key_a_status_or_a_reason(kit: p.Kit) -> None:
    kinds_of_change = p.objects().CHANGE_KINDS
    for asked in kit.asked:
        answer = asked.answer
        text = p.plain(answer)
        head, _, rest = text.partition("\n\n")
        values = {
            *[node.name for node in answer.map.nodes],
            *[want.escaped(path) for path in answer.walk.input.unmatched_paths],
            *[entry["repo"] for entry in answer.asked.repos],
            *kinds_of_change,
            answer.asked.name or "",
        } - {""}
        for held in sorted(values, key=len, reverse=True):
            rest = re.sub(rf"(?<![\w-]){re.escape(held)}(?![\w-])", "", rest)
        assert "_" not in rest and "_" not in head, f"{asked.name}: {rest}"
        found = re.findall(r"\b(?:stale|undeclared|unexpected|partial|checkout|unknown)\b", rest)
        assert found == [], f"{asked.name}: {found}"


# --- a name that matches no node ------------------------------------------------------------------


def test_a_name_that_matches_no_node_prints_the_nearest_names_and_what_is_on_the_map(
    kit: p.Kit, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    checked = 0
    for asked in kit.asked:
        if asked.answer.asked.ask != "node" or not asked.answer.walk.not_on_map:
            continue
        p.calm(monkeypatch, asked.cwd)
        got = p.at_terminal(capsys, monkeypatch, *asked.words)
        assert (got.code, got.err) == (0, ""), asked.name
        shown_ = shown(asked.answer)
        assert shown_.head == ["no match  the name matches no node on the map"]
        assert shown_.labels == ["asked", "nearest", "on the map", "json"], asked.name
        others = [node for node in asked.answer.map.nodes if node.kind != "scenario"]
        words = words_for(asked.answer, [node.id for node in others])
        if all(len(names) <= 8 for names in words.values()):
            assert kinds(shown_.under("on the map")[0]) == words, asked.name
        checked += 1
    assert checked >= 11


@pytest.mark.parametrize(
    ("nearest", "line"),
    [
        ((), "no name on the map is close to it"),
        (("pricing",), "pricing"),
        (("zeta", "alpha", "mid"), "zeta, alpha, mid"),
    ],
)
def test_the_nearest_names_stand_in_the_answer_s_order(
    nearest: tuple[str, ...], line: str, kit: p.Kit
) -> None:
    answer = p.remade(kit.answer("demo/poisson.toml no such node"), nearest=nearest)
    assert shown(answer).under("nearest") == [line]


def test_a_scenario_s_name_is_no_node_and_no_scenario_is_offered(kit: p.Kit) -> None:
    answer = b.ask(
        b.node("refund_request"), setup=b.FIX / "demo" / "poisson.toml", home="cs-agents"
    )
    got = shown(answer)
    assert got.labels == ["asked", "nearest", "on the map", "json"]
    [offered] = got.under("on the map")
    for one in answer.map.nodes:
        assert (one.name in offered) == (one.kind != "scenario"), one.id
    assert "scenario" not in offered


def test_a_map_with_nothing_to_ask_about_says_nothing(kit: p.Kit) -> None:
    answer = kit.answer("demo/poisson.toml no such node")
    only = [node for node in answer.map.nodes if node.kind == "scenario"]
    assert shown(p.with_nodes(answer, only)).under("on the map") == ["nothing"]


# --- counts and long lists ------------------------------------------------------------------------


def test_every_count_carries_thousands_separators_and_no_id_or_time_does(many: Any) -> None:
    entries = tuple(
        p.scenario(f"case-{n:04d}", "reached", runs=1_500, reaching=1_200) for n in range(1_204)
    )
    answer = p.remade(many, walk={"scenarios": entries}, asked={"as_of": p.AT})
    text = p.plain(answer)
    got = p.page(text)
    assert got.head == ["answered  1 changed node; 1,204 of 1,204 scenarios reached, 0 unknown"]
    names = ", ".join(f"case-{n:04d} (1,200 of 1,500 runs)" for n in range(8))
    assert got.under("reached") == [f"1,204 scenarios: {names}, and 1,196 more"]
    assert "2026-12-01T00:00:00Z" in text
    few = p.remade(
        many,
        walk={
            "scenarios": tuple(p.scenario(e.scenario, "unknown", "too_few_runs") for e in entries)
        },
        asked={"min_runs": 1_000},
    )
    lines = shown(few).under("not known")
    assert lines[0].startswith("1,204 scenarios: case-0000, ") and lines[0].endswith(
        ", and 1,196 more"
    )
    assert lines[1].startswith("fewer than 1,000 runs of them are recorded: ")
    quiet = p.remade(many, walk={"scenarios": (p.scenario("case-01", "not_seen", runs=1_000_000),)})
    assert shown(quiet).under("not reached")[0] == "1 scenario: case-01 (0 of 1,000,000 runs)"
    files = p.remade(many, asked=p.given(1_002))
    assert shown(files).under("asked") == ["1,002 files; environment local"]


def long_list(place: str, size: int, many: Any) -> tuple[str, str, str]:
    """An answer whose list in one place holds this many entries: the line it stands on, what
    stands before the list, and what stands after it."""
    names = [f"case-{n:02d}" for n in range(1, size + 1)]
    services = tuple(f"service:svc-{n:02d}" for n in range(1, size + 1))
    unread = {"looked_at": False, "reason": "not_known"}
    repos = [f"repo-{n:02d}" for n in range(1, size + 1)]
    end = ""
    if place == "changed":
        answer = p.remade(many, walk={"changed": tuple(p.changed(s) for s in services)})
        lines = shown(answer).under("changed")
        return lines[0], f"{size} services: ", end
    if place == "reaches":
        first = (p.changed("job:job-01"),)
        answer = p.remade(
            many, walk={"changed": first, "downstream": tuple(p.reached(s) for s in services)}
        )
        return shown(answer).under("reaches")[0], f"{size} services: ", end
    if place in ("reached", "not reached", "not known", "core scenarios"):
        outcome, reason, label = {
            "reached": ("reached", None, "reached"),
            "core scenarios": ("reached", "core", "reached"),
            "not reached": ("not_seen", None, "not reached"),
            "not known": ("unknown", "no_runs", "not known"),
        }[place]
        entries = tuple(p.scenario(name, outcome, reason, runs=4) for name in names)
        core = (p.core("service:svc-01"),)
        answer = p.remade(many, walk={"scenarios": entries, "core": core})
        return shown(answer).under(label)[0], f"{size} scenarios: ", end
    if place == "core nodes":
        answer = p.remade(
            many,
            walk={"scenarios": tuple(CORES), "core": tuple(p.core(s) for s in services)},
        )
        line = shown(answer).under("reached")[1]
        return line, "", " are part of every run, so every scenario is reached"
    if place == "paths":
        answer = p.remade(many, paths=[f"app:docs/{name}.md" for name in names])
        return shown(answer).under("incomplete")[0], f"{size} files on no node of the map: ", end
    if place == "repos read":
        asked = {"ask": "working_tree", "repos": tuple(p.repo(name) for name in repos)}
        line = shown(p.remade(many, asked=asked)).under("asked")[0]
        return line, "the uncommitted changes in ", "; environment local"
    if place == "repos not read":
        asked = {
            "ask": "working_tree",
            "home": repos[0],
            "repos": tuple(p.repo(name, **unread) for name in repos),
        }
        line = shown(p.remade(many, asked=asked)).under("incomplete")[0]
        return line, f"{size} repos not read (--repo NAME=PATH): ", end
    if place == "the map's repos":
        asked = {
            **p.given(1, 1),
            "repos": tuple(p.repo(name, **unread) for name in repos),
        }
        line = shown(p.remade(many, asked=asked)).under("incomplete")[0]
        start = "1 file in no repo this command was told of (--here NAME, --repo NAME=PATH); the map's repos: "
        return line, start, end
    raise AssertionError(place)


@pytest.mark.parametrize("size", [8, 9, 10])
@pytest.mark.parametrize(
    ("place", "entry"),
    [
        ("changed", "svc-{:02d}"),
        ("reaches", "svc-{:02d}"),
        ("reached", "case-{:02d} (0 of 4 runs)"),
        ("core scenarios", "case-{:02d}"),
        ("core nodes", "svc-{:02d}"),
        ("not reached", "case-{:02d} (0 of 4 runs)"),
        ("not known", "case-{:02d}"),
        ("paths", "app:docs/case-{:02d}.md"),
        ("repos read", "repo-{:02d}"),
        ("repos not read", "repo-{:02d}"),
        ("the map's repos", "repo-{:02d}"),
    ],
)
def test_a_list_shows_its_first_eight_entries_and_says_how_many_more(
    place: str, entry: str, size: int, many: Any
) -> None:
    line, start, end = long_list(place, size, many)
    entries = ", ".join(entry.format(n) for n in range(1, 9))
    more = f", and {size - 8} more" if size > 8 else ""
    assert line == f"{start}{entries}{more}{end}"


@pytest.mark.parametrize("size", [8, 9])
def test_the_nearest_names_and_the_names_on_the_map_are_cut_the_same_way(
    size: int, kit: p.Kit, many: Any, tmp_path: Any
) -> None:
    names = [f"near-{n}" for n in range(1, size + 1)]
    answer = p.remade(kit.answer("demo/poisson.toml no such node"), nearest=names)
    more = ", and 1 more" if size == 9 else ""
    assert shown(answer).under("nearest") == [", ".join(names[:8]) + more]
    setup = b.checkout(tmp_path / "app") / "poisson.toml"
    setup.write_text(p.many_of_each(size))
    offered = shown(b.ask(b.node("nothing-like-it"), setup=setup, home="app")).under("on the map")
    jobs = ", ".join(f"job-{n:02d}" for n in range(1, 9))
    assert f"; {size} jobs: {jobs}{more}; " in offered[0]


LONG = """\
answered  1 changed node; 0 of 14 scenarios reached, 14 unknown

  asked        the node pricing; environment local
  changed      1 service: pricing
  reaches      12 tools: quote_bulk, quote_bundle, quote_discount, quote_gift,
               quote_partner, quote_refund, quote_renewal, quote_shipping,
               and 4 more
  not known    14 scenarios: bulk_order, bundle_offer, cancel_plan, gift_order,
               late_fee, order_status, partner_deal, refund_request, and 6 more
               no run of them is recorded yet, so whether the change reaches
               them is not known
  json         add --json, or pipe the output, to get the whole answer
"""


def test_twelve_tools_and_fourteen_scenarios_are_cut_with_the_count_of_the_rest(
    tmp_path: Any,
) -> None:
    [text] = p.toml_blocks(p.readme("## A first run"))
    tools = "bulk bundle discount gift partner refund renewal shipping split tax upgrade voucher"
    held = ", ".join(f'"quote_{word}"' for word in tools.split())
    text = text.replace('tools = ["quote_refund"]', f"tools = [{held}]")
    more = "bulk_order bundle_offer cancel_plan gift_order late_fee partner_deal renew ship split tax_query upgrade voucher"
    text += "".join(f'\n[[scenarios]]\nid = "{name}"\n' for name in more.split())
    setup = b.checkout(tmp_path / "support-agent") / "poisson.toml"
    setup.write_text(text)
    answer = b.ask(b.node("pricing"), setup=setup, as_of=p.NO_DATE)
    assert p.plain(answer, 80) == LONG
