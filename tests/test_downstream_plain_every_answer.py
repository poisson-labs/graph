"""The plain answer is made from the answer alone, and there is one for every answer.

`plain(answer, width)` is given nothing else, so nothing the answer does not hold can be printed:
no folder, no path given for a file in no known repo, no branch. It gives, for every ask of the
kit, for generated declarations, run layers and asks, and for shapes made by hand, exactly the
lines the reference in `tests/support/plain_reference.py` works out from the JSON.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests import map_strategies as gen
from tests import plain_helpers as p
from tests import test_dwn1_marker as marked
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit.build import D

kit, many = p.kit, p.many
planted = marked.planted
WIDTHS = (200, 80, 60, 40)


def same(answer: Any, label: str) -> None:
    document = b.doc(answer)
    for width in WIDTHS:
        assert p.plain(answer, width) == want.expected(document, width), f"{label}, at {width}"
    assert p.plain(answer) == want.expected(document, None), label


def test_plain_takes_the_answer_and_a_width_and_nothing_else(many: Any) -> None:
    import importlib

    made = importlib.import_module("poisson_graph.downstream._plain").plain
    parameters = list(inspect.signature(made).parameters.values())
    assert len(parameters) == 2
    assert all(one.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD for one in parameters)


def test_every_ask_of_the_kit_prints_the_lines_its_json_gives(kit: p.Kit) -> None:
    assert len(kit.asked) > 190
    for asked in kit.asked:
        same(asked.answer, asked.name)


def test_an_answer_read_back_from_its_json_prints_the_same_lines(kit: p.Kit) -> None:
    for asked in kit.asked:
        again = D().from_json(D().to_json(asked.answer))
        for width in WIDTHS:
            assert p.plain(again, width) == p.plain(asked.answer, width), asked.name


@settings(max_examples=80, deadline=None, suppress_health_check=[*HealthCheck])
@given(world=gen.worlds(max_tables=10, max_runs=120), data=st.data())
def test_generated_declarations_runs_and_asks_print_the_lines_their_json_gives(
    world: dict[str, Any], data: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    for answer in p.generated(world, data, tmp_path_factory.mktemp("generated")):
        same(answer, "a generated ask")
        assert p.plain(D().from_json(D().to_json(answer)), 80) == p.plain(answer, 80)


ENTRIES = st.builds(
    lambda pair, runs, reaching: (*pair, runs, min(runs, reaching) * (pair[0] == "reached")),
    st.sampled_from(
        [
            ("reached", None),
            ("reached", "core"),
            ("not_seen", None),
            *[
                ("unknown", reason)
                for reason in (
                    "no_runs",
                    "too_few_runs",
                    "stale",
                    "not_observed",
                    "undeclared_tool",
                    "stale_map",
                    "dead_end",
                    "unmatched_path",
                )
            ],
        ]
    ),
    st.integers(0, 2_000),
    st.integers(0, 2_000),
)


@settings(max_examples=300, deadline=None, suppress_health_check=[*HealthCheck])
@given(data=st.data())
def test_answers_made_of_any_mix_of_parts_print_the_lines_their_parts_give(
    data: Any, many: Any
) -> None:
    """Mixes no fixture holds: any scenarios beside any core nodes, files, repos and ask."""
    ids = [node.id for node in many.map.nodes if node.kind != "scenario"]
    some = st.lists(st.sampled_from(ids), max_size=12, unique=True)
    entries = data.draw(st.lists(ENTRIES, max_size=14))
    connected = bool(entries) and data.draw(st.sampled_from([True, True, True, False]))
    walk = {
        "connected": connected,
        "changed": tuple(p.changed(node, None) for node in data.draw(some)),
        "downstream": tuple(p.reached(node) for node in data.draw(some)),
        "scenarios": tuple(
            p.scenario(f"case-{n:02d}", outcome, reason, runs=runs, reaching=reaching)
            for n, (outcome, reason, runs, reaching) in enumerate(entries, start=1)
        )
        if connected
        else (),
        "core": tuple(p.core(node) for node in [*data.draw(some), "service:svc-01"]),
    }
    walk["core"] = tuple({entry.node: entry for entry in walk["core"]}.values())
    flags = st.booleans()
    repos = [p.repo("app")] + [
        p.repo(f"repo-{n:02d}", looked_at=looked_at, declared=declared, reason=None)
        for n, (looked_at, declared) in enumerate(
            data.draw(st.lists(st.tuples(flags, flags), max_size=11)), start=1
        )
    ]
    if data.draw(flags):
        repos = [{**entry, "looked_at": False} for entry in repos]
    ask = data.draw(st.sampled_from(["node", "files", "working_tree", "pull_request"]))
    if ask == "pull_request":
        repos = [{**entry, "looked_at": n == 0} for n, entry in enumerate(repos)]
    answer = p.remade(
        many,
        walk=walk,
        paths=[f"app:docs/{n}.md" for n in range(data.draw(st.sampled_from([0, 0, 1, 9])))],
        total=len(entries) if entries else data.draw(st.sampled_from([0, 1, 14])),
        asked={
            **p.given(data.draw(st.integers(9, 1_500)), data.draw(st.sampled_from([0, 0, 1, 9]))),
            "ask": ask,
            "repos": tuple(repos),
            "since": data.draw(st.sampled_from([None, "c" * 40])),
            "merge_bases": ("a" * 40, "b" * 40, "d" * 40)[: data.draw(st.integers(1, 3))]
            if ask == "pull_request"
            else None,
            "head": "e" * 40 if ask == "pull_request" else None,
            "home": "app",
            "min_runs": data.draw(st.sampled_from([1, 30, 1_000])),
            "environment": data.draw(st.sampled_from([None, "local"])),
            "as_of": data.draw(st.sampled_from([None, p.NO_DATE, p.AT])),
        },
    )
    same(answer, "a made answer")


# --- nothing the answer does not hold ---------------------------------------------------------------


def test_nothing_marked_that_the_json_does_not_hold_is_in_the_lines(
    planted: dict[str, Any], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder, the setup file's own path, the branch, the commit messages, the secret and the
    paths given for files in no known repo each hold a marker."""
    absent = {
        marked.BRANCH,
        "MARKED-PROMPT",
        str(planted["tmp"]),
        str(planted["setup"]),
        "MARKED-PATH-77aa/stray.py",
        marked.PATH,
        "example.invalid",
        "poisson.toml",
    }
    for label, answer in marked.answers(planted):
        text, lines = D().to_json(answer), p.plain(answer)
        for marker in [*marked.SEARCHED, "MARKED", *absent]:
            if marker not in text:
                assert marker not in lines, f"{label}: {marker!r} is printed"
        assert marked.BRANCH not in lines, label
    p.calm(monkeypatch, planted["home"].root)
    for words in (
        ["pricing", "--layer", planted["layer"]],
        ["--file", marked.PATH, "--file", planted["tmp"] / "MARKED-PATH-77aa" / "stray.py"],
        ["--pr", "--base", marked.BRANCH, "--head", "main"],
        ["--working-tree", "--since", marked.BRANCH],
    ):
        words = [*words, "--here", "cs-agents"]
        text = p.piped(capsys, *words).out
        got = p.at_terminal(capsys, monkeypatch, *words)
        assert got.code == 0 and got.out.startswith("answered  "), got.err
        for marker in [*marked.SEARCHED, "MARKED", *absent]:
            if marker not in text:
                assert marker not in got.out, f"{words[0]}: {marker!r} is printed"


def test_the_control_a_path_given_for_a_file_in_no_known_repo_is_not_in_the_json(
    planted: dict[str, Any],
) -> None:
    answer = dict(marked.answers(planted))["files"]
    text = D().to_json(answer)
    assert answer.asked.unplaced and "stray.py" not in text and marked.PATH not in text
