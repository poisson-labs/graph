"""`poisson-graph downstream`: its exit code by the class the function raised, its wrong-arguments
checks made before anything is read, and the document `--json` prints.

- A node ask whose name matches no node exits 0 and prints the envelope with the nearest names.
- The exit code is a function of the class `downstream()` raised and of nothing else: the
  package's own refusals, `InvalidMap` and `NewerFormat` give 1, `ValueError` and `TypeError`
  give 2, anything else gives 3. No reason word changes it.
- Every exit 2 from the command's own parse and from the function's checks of its arguments and
  folders comes with the setup file's contents unread, the run layer unread and git not run.
- The working tree and a pull request with no home name are refused with exit 1, and answered
  where the declaration needs no name.
- Under `--json` the document's `answer` is the envelope's exact text, the last key; a refusal's
  `class` and `reason` are the error's; the `answered` sentence is made from four counts.
- `--json` and `--debug` are flags only where the command reads them as flags.
- The private `_call(words)` keeps its name, its one argument and what it returns.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

EPOCH = b.at("1970-01-01T00:00:00Z")
HELP = "  next: poisson-graph downstream --help"
#: The one line on standard error beside an answer that places nothing for a name, or not every file.
NAME_NOTE = "note: the name matches no node on the map; the nearest names are in the answer, under walk.not_on_map\n"
FILES_NOTE = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced\n"
PAIRS = [
    ("SetupError", "not_found"),
    ("SetupError", "not_toml"),
    ("SetupError", "no_system_name"),
    ("SetupError", "not_at_head"),
    ("RepoError", "repo_unknown"),
    ("RepoError", "not_a_checkout"),
    ("RepoError", "no_git"),
    ("RepoError", "git_failed"),
    ("RepoError", "rev_unknown"),
    ("RepoError", "base_unknown"),
    ("RepoError", "no_merge_base"),
    ("RepoError", "partial_clone"),
    ("LayerError", "not_found"),
    ("LayerError", "damaged"),
    ("LayerError", "other_system"),
    ("LayerError", "other_environment"),
    ("LayerError", "too_many_runs"),
    ("LayerError", "folder_not_own"),
]
LINE = "a line the function wrote"


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict[str, Path]]:
    setup, repos = b.demo_checkouts(tmp_path)
    monkeypatch.chdir(repos["cs-agents"])
    return setup, repos


def run(capsys: pytest.CaptureFixture[str], *args: Any) -> c.Ran:
    return c.main(capsys, "downstream", *args)


# --- a name that matches no node ------------------------------------------------------------------------


def test_a_name_that_matches_no_node_exits_0_and_prints_the_envelope_with_the_nearest_names(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    plain = run(capsys, "pricng", "--here", "cs-agents")
    assert plain.code == 0 and plain.err == NAME_NOTE
    assert (
        plain.out
        == D().to_json(b.ask(b.node("pricng"), setup=setup, home="cs-agents", as_of=EPOCH)) + "\n"
    )
    envelope = json.loads(plain.out)
    assert envelope["counts"]["not_on_map"] == 1
    assert (
        envelope["walk"]["not_on_map"][0]["nearest"] == ["pricing"]
        and envelope["walk"]["changed"] == []
    )
    under = run(capsys, "pricng", "--here", "cs-agents", "--json")
    document = c.check_document("downstream", under)
    assert (
        under.code == 0
        and document["verdict"] == "no match"
        and document["sentence"] == "the name matches no node on the map"
    )
    assert c.inner(under.out[:-1], "answer") + "\n" == plain.out
    assert "pricng" not in document["sentence"] and "pricing" not in document["sentence"]


# --- the exit code is by class ---------------------------------------------------------------------------


def raising(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> list[dict[str, Any]]:
    """Make `downstream()` raise, wherever the command finds it. Gives the list of its calls."""
    calls: list[dict[str, Any]] = []

    def stand_in(**kwargs: Any) -> Any:
        calls.append(kwargs)
        raise error

    import poisson_graph.downstream as package
    import poisson_graph.downstream._answer as answer
    import poisson_graph.downstream._command as command

    for module in (package, answer, command):
        monkeypatch.setattr(module, "downstream", stand_in, raising=False)
    return calls


def made(kind: str, reason: str | None) -> BaseException:
    if kind == "InvalidMap":
        return pu.map.InvalidMap(LINE)
    if kind == "NewerFormat":
        return pu.NewerFormat(LINE)
    return getattr(D(), kind)(reason, LINE)  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    "kind,reason", [*PAIRS, ("InvalidMap", None), ("NewerFormat", None)], ids=lambda v: str(v)
)
def test_every_class_and_reason_the_function_can_raise_is_exit_1_with_a_refusal_document(
    kind: str,
    reason: str | None,
    demo: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = raising(monkeypatch, made(kind, reason))
    words = {
        "InvalidMap": f"the declaration was refused: {LINE}",
        "NewerFormat": "a file is written in a newer format than this version reads",
    }.get(kind, LINE)
    want = [f"error: {words}"] + ([HELP] if reason == "repo_unknown" else [])
    plain = run(capsys, "pricing", "--here", "cs-agents")
    assert (plain.code, plain.out) == (1, "") and c.check_lines(plain.err) == want
    under = run(capsys, "pricing", "--here", "cs-agents", "--json")
    assert under.code == 1 and under.err == plain.err and len(calls) == 2, (
        "the stand-in was not what the command called"
    )
    document = c.check_document("downstream", under)
    assert list(document) == ["schema", "verdict", "sentence", "next", "class", "reason"]
    assert (document["verdict"], document["class"], document["reason"], document["sentence"]) == (
        "refused",
        kind,
        reason,
        words,
    )
    assert document["next"] == (
        ["poisson-graph downstream --help"] if reason == "repo_unknown" else []
    )


def test_the_eighteen_pairs_are_every_reason_the_three_classes_list() -> None:
    assert len(PAIRS) == len(set(PAIRS)) == 18
    listed = b.SURFACE["reasons"] if "reasons" in b.SURFACE else None
    if listed is not None:
        assert {(kind, reason) for kind, reasons in listed.items() for reason in reasons} == set(
            PAIRS
        )


@pytest.mark.parametrize(
    "error",
    [ValueError("a wrong value"), TypeError("a wrong type")],
    ids=["ValueError", "TypeError"],
)
def test_a_value_error_and_a_type_error_from_the_function_are_exit_2_with_no_document(
    error: BaseException,
    demo: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = raising(monkeypatch, error)
    for more in ((), ("--json",)):
        got = run(capsys, "pricing", "--here", "cs-agents", *more)
        assert (got.code, got.out) == (2, "")
        assert c.check_lines(got.err) == [f"error: the arguments are not right: {error}", HELP]
    assert len(calls) == 2


class Odd(Exception):
    """An exception of no class the command names."""


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError(c.MARK),
        OSError(5, c.MARK),
        KeyError(c.MARK),
        ZeroDivisionError(c.MARK),
        Odd(c.MARK),
        AssertionError(c.MARK),
        LookupError(c.MARK),
    ],
    ids=lambda e: type(e).__name__,
)
def test_any_other_exception_from_the_function_is_exit_3_with_one_line_and_a_failure_document(
    error: BaseException,
    demo: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = raising(monkeypatch, error)
    name = type(error).__name__
    plain = run(capsys, "pricing", "--here", "cs-agents")
    assert (plain.code, plain.out) == (3, "") and plain.err == c.UNEXPECTED.format(name) + "\n"
    under = run(capsys, "pricing", "--here", "cs-agents", "--json")
    assert under.code == 3 and under.err == plain.err and len(calls) == 2
    document = c.check_document("downstream", under)
    assert (
        under.out
        == json.dumps(
            {
                "schema": "poisson-graph.downstream/1",
                "verdict": "failed",
                "sentence": c.FAILED_SENTENCE.format(name),
                "next": [],
            },
            separators=(", ", ": "),
        )
        + "\n"
    )
    assert document["verdict"] == "failed" and c.MARK not in under.out + under.err
    for words in (
        ("pricing", "--here", "cs-agents", "--debug"),
        ("pricing", "--debug", "--json", "--here", "cs-agents"),
    ):
        loud = run(capsys, *words)
        assert (
            loud.code == 3
            and loud.err.startswith(
                c.UNEXPECTED.format(name) + "\nTraceback (most recent call last):\n"
            )
            and c.MARK in loud.err
        )
        assert loud.out == (under.out if "--json" in words else "")


def test_no_reason_word_changes_the_code(
    demo: Any, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for kind in ("SetupError", "RepoError", "LayerError"):
        for reason in ("repo_unknown", "git_failed", "no_git", "a_word_no_list_holds", ""):
            raising(monkeypatch, made(kind, reason))
            assert run(capsys, "pricing", "--here", "cs-agents").code == 1, (kind, reason)
            monkeypatch.undo()
            monkeypatch.chdir(demo[1]["cs-agents"])


# --- exit 2 comes before anything is read -----------------------------------------------------------------


class Touched(Exception):
    """A file's content was read or a program was started."""


def seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the readers of the setup file's contents and of the run layer, every start of a
    program and every socket raise."""

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise Touched(c.MARK)

    import poisson_graph.downstream._answer as answer

    for module, name in (
        (tomllib, "loads"),
        (tomllib, "load"),
        (subprocess.Popen, "__init__"),
        (socket, "socket"),
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
    ):
        monkeypatch.setattr(module, name, refuse)
    for name in ("_read_setup", "_parse_setup", "read_layer", "_read_layer"):
        if hasattr(answer, name):
            monkeypatch.setattr(answer, name, refuse)


PARSE = [
    ["pricing", "--no-such-flag"],
    ["pricing", "--min-runs", "many"],
    ["pricing", "--min-runs", "-3"],
    ["--path", "no-colon"],
    ["pricing", "--repo", "no-equals"],
    ["pricing", "--since", "HEAD"],
    ["pricing", "--base", "main"],
    ["--working-tree", "--base", "main"],
    ["--file"],
    ["pricing", "--setup"],
    ["pricing", "--environ", "local"],
    ["pricing", "--core-changed-at", "noon"],
    ["--working-tree", "--kind", "config"],
    [],
    ["pricing", "booking"],
    ["pricing", "--working-tree"],
    ["--pr", "--working-tree"],
    ["pricing", "--as-of", "yesterday"],
    ["pricing", "--setup", "a.toml", "--map", "b.json"],
    ["pricing", "--layer", "a.json", "--no-layer"],
    ["pricing", "--repo", "a=/x", "--repo", "a=/y"],
    ["pricing", "--work"],
    ["pricing", "--jso"],
    ["pricing", "--debu"],
]
LIBRARY = [
    ["pricing", "--min-runs", "0"],
    ["pricing", "--kind", "banana"],
    ["--path", "Bad:x.py"],
    ["--path", "ok:../x.py"],
    ["--path", "ok:"],
    ["--path", ":x.py"],
    ["pricing", "--repo", "Bad=/tmp/x"],
    ["pricing", "--here", "Bad Name"],
    ["--working-tree", "--since", "-x"],
    ["--pr", "--base", ""],
    ["--pr", "--head", "--force"],
    ["--pr", "--in", "Bad"],
    ["rates", "--map", "stored.json", "--environment", "production"],
    ["--pr", "--map", "stored.json"],
]


@pytest.mark.parametrize("words", PARSE + LIBRARY, ids=lambda w: " ".join(w) or "no words")
@pytest.mark.parametrize("more", [(), ("--json",), ("--debug",)], ids=["plain", "json", "debug"])
def test_wrong_arguments_exit_2_with_the_setup_file_s_contents_unread_the_run_layer_unread_and_git_not_run(
    words: list[str],
    more: tuple[str, ...],
    demo: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = (
        [*words, *more]
        if "--here" in words or "--map" in words
        else [*words, "--here", "cs-agents", *more]
    )
    open_ = run(capsys, *full)
    seal(monkeypatch)
    sealed = run(capsys, *full)
    monkeypatch.undo()
    assert (sealed.code, sealed.out) == (2, ""), sealed.err
    found = c.check_lines(sealed.err)
    assert len(found) == 2 and found[1] == HELP and c.MARK not in sealed.err
    assert (open_.code, open_.out, open_.err) == (sealed.code, sealed.out, sealed.err), (
        "the same words say something else once files may be read"
    )


@pytest.mark.parametrize(
    "fault", ["two names for the home checkout", "two repos one root", "a root inside another"]
)
def test_a_wrong_folder_exits_2_before_the_setup_file_s_contents_are_read(
    fault: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    monkeypatch.chdir(repos["cs-agents"])
    setup.write_text(b.text("bad/not-toml.toml"))
    pricing = repos["pricing-service"]
    words = {
        "two names for the home checkout": [
            "--here",
            "another-name",
            "--repo",
            f"cs-agents={repos['cs-agents']}",
        ],
        "two repos one root": [
            "--here",
            "cs-agents",
            "--repo",
            f"pricing-service={pricing}",
            "--repo",
            f"booking-service={pricing}",
        ],
        "a root inside another": [
            "--here",
            "cs-agents",
            "--repo",
            f"pricing-service={pricing}",
            "--repo",
            f"booking-service={b.checkout(pricing / 'vendor' / 'booking')}",
        ],
    }[fault]
    seal(monkeypatch)
    for more in ((), ("--json",)):
        got = run(capsys, "pricing", *words, "--layer", b.FIX / "layers" / "cut-short.json", *more)
        assert (got.code, got.out) == (2, ""), got.err
        assert c.check_lines(got.err)[1:] == [HELP] and str(tmp_path) not in got.err


def test_the_seal_does_stop_a_command_whose_words_are_right(
    demo: Any, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: with the words right, the same seal is met, and the command says so with exit 3."""
    seal(monkeypatch)
    got = run(capsys, "pricing", "--here", "cs-agents")
    assert (got.code, got.out) == (3, "") and got.err == c.UNEXPECTED.format("Touched") + "\n"
    with_tree = run(capsys, "--working-tree", "--here", "cs-agents")
    assert with_tree.code == 3


DEPLOY_WRONG = [
    ["deploy"],
    ["deploy", "--environment", "production"],
    [*c.DEPLOY, "--no-such-flag"],
    ["deploy", "--serv", "pricing", "--environment", "production"],
    [*c.DEPLOY, "--fraction", "2"],
    [*c.DEPLOY, "--fraction", "0"],
    [*c.DEPLOY, "--random", "maybe"],
    [*c.DEPLOY, "--to", "http://127.0.0.1:9/deploys"],
    [
        "deploy",
        "--service",
        "pricing",
        "--environment",
        "production",
        "--at",
        "2026-11-12T14:05:00",
    ],
    ["deploy", "--service", "has space", "--environment", "production"],
    [*c.DEPLOY, "--id", ""],
    [*c.DEPLOY, "--to", "ftp://example.invalid/x", "--secret-env", c.SECRET_ENV],
    [*c.DEPLOY, "--jso"],
    [*c.DEPLOY, "--debu"],
    [],
    ["nonsense"],
    ["--json", "deploy"],
    ["--debug"],
    ["--json", "--help"],
    ["Deploy"],
]


@pytest.mark.parametrize("words", DEPLOY_WRONG, ids=lambda w: " ".join(w) or "no words")
@pytest.mark.parametrize("more", [(), ("--json",), ("--debug",)], ids=["plain", "json", "debug"])
def test_wrong_arguments_of_deploy_and_of_the_dispatcher_exit_2_with_git_and_the_network_made_to_raise(
    words: list[str],
    more: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(c.SECRET_ENV, c.SECRET)
    full = [*words, *more] if words and words[0] == "deploy" else list(words)
    seal(monkeypatch)
    got = c.main(capsys, *full)
    monkeypatch.undo()
    assert (got.code, got.out) == (2, ""), got.err
    found = c.check_lines(got.err)
    assert len(found) == 2 and found[1] == (
        "  next: poisson-graph deploy --help"
        if words and words[0] == "deploy"
        else "  next: poisson-graph --help"
    )


def test_the_seal_does_stop_a_deploy_whose_words_are_right(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    seal(monkeypatch)
    got = c.main(capsys, *c.DEPLOY)
    assert got.code == 3 and got.err == c.UNEXPECTED.format("Touched") + "\n"


@pytest.mark.parametrize("more", [(), ("--json",)], ids=["plain", "json"])
def test_the_two_checks_made_after_the_setup_file_is_read_are_exit_2_with_standard_output_empty(
    more: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup, repos = b.demo_checkouts(tmp_path / "demo")
    monkeypatch.chdir(repos["cs-agents"])
    late = run(
        capsys, "pricing", "--environment", "not an identifier", "--here", "cs-agents", *more
    )
    assert (late.code, late.out) == (2, "") and c.check_lines(late.err)[1:] == [HELP]
    setup.write_text(b.text("bad/not-toml.toml"))
    first = run(
        capsys, "pricing", "--environment", "not an identifier", "--here", "cs-agents", *more
    )
    assert first.code == 1, "the control: this check is made only once the setup file was read"
    world = r.World(tmp_path / "world")
    solo = world.build(
        "solo",
        [
            ["setup", "more/solo.toml"],
            ["write", "agent/main.py", "1\n"],
            ["commit", "base"],
            ["settle"],
        ],
    )
    other = b.checkout(tmp_path / "other")
    monkeypatch.chdir(solo.root)
    mapped = run(capsys, "svc", "--repo", f"solo={other}", *more)
    assert (mapped.code, mapped.out) == (2, "") and c.check_lines(mapped.err)[1:] == [HELP]
    assert str(other) not in mapped.err
    assert run(capsys, "svc", *more).code == 0, (
        "the control: with no such mapping the same ask is answered"
    )


# --- the home name -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ask",
    [
        ["--working-tree"],
        ["--pr"],
        ["--pr", "--base", "HEAD"],
        ["--working-tree", "--since", "HEAD"],
    ],
    ids=lambda w: " ".join(w),
)
def test_with_no_home_name_where_one_is_needed_the_ask_is_refused_with_exit_1_and_the_help_command(
    ask: list[str], tmp_path: Path
) -> None:
    world = r.World(tmp_path / "world")
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]])
    what = (
        b.tree("HEAD" if "--since" in ask else None)
        if ask[0] == "--working-tree"
        else b.pull(base="HEAD" if "--base" in ask else None)
    )
    with pytest.raises(D().RepoError) as raised:
        b.ask(what, setup=app.root / "poisson.toml")
    assert raised.value.reason == "repo_unknown"
    plain = c.both(["downstream", *ask], app.root)
    assert (plain.code, plain.out) == (1, "") and c.check_lines(plain.err) == [
        f"error: {raised.value}",
        HELP,
    ]
    under = c.both(["downstream", *ask, "--json"], app.root)
    document = c.check_document("downstream", under)
    assert under.code == 1 and under.err == plain.err
    assert (document["class"], document["reason"], document["next"]) == (
        "RepoError",
        "repo_unknown",
        ["poisson-graph downstream --help"],
    )
    assert c.both(["downstream", "--working-tree", "--here", "app"], app.root).code == 0
    assert c.both(["downstream", "--working-tree", "--repo", f"app={app.root}"], app.root).code == 0


@pytest.mark.parametrize(
    "ask", [["--working-tree"], ["--pr", "--base", "HEAD"]], ids=lambda w: " ".join(w)
)
def test_the_same_words_are_answered_where_the_declaration_names_one_repo_in_every_table(
    ask: list[str], tmp_path: Path
) -> None:
    world = r.World(tmp_path / "world")
    solo = world.build(
        "solo",
        [
            ["setup", "more/solo.toml"],
            ["write", "agent/main.py", "1\n"],
            ["commit", "base"],
            ["settle"],
        ],
    )
    plain = c.both(["downstream", *ask], solo.root)
    assert plain.code == 0 and plain.err == "" and json.loads(plain.out)["asked"]["home"] == "solo"
    assert (
        c.check_document("downstream", c.both(["downstream", *ask, "--json"], solo.root))["verdict"]
        == "answered"
    )


# --- a refusal's class and reason, with real inputs ---------------------------------------------------------


def test_a_refusal_document_s_class_and_reason_are_those_of_the_error_the_function_raises_for_the_same_arguments(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    setup, _ = demo
    cases: list[tuple[list[Any], dict[str, Any]]] = [
        (["--setup", tmp_path / "missing.toml"], {"setup": tmp_path / "missing.toml"}),
        (["--setup", b.FIX / "bad/not-toml.toml"], {"setup": b.FIX / "bad/not-toml.toml"}),
        (
            ["--setup", b.FIX / "bad/no-system-name.toml"],
            {"setup": b.FIX / "bad/no-system-name.toml"},
        ),
        (
            ["--setup", b.FIX / "bad/refused-kind-unknown.toml"],
            {"setup": b.FIX / "bad/refused-kind-unknown.toml"},
        ),
        (
            ["--setup", b.FIX / "bad/refused-cited-absolute-path.toml"],
            {"setup": b.FIX / "bad/refused-cited-absolute-path.toml"},
        ),
        *[
            (
                ["--layer", b.FIX / "layers" / f"{name}.json"],
                {"setup": setup, "layer": b.FIX / "layers" / f"{name}.json"},
            )
            for name in (
                "cut-short",
                "hand-edited",
                "other-system",
                "other-environment",
                "observes-service",
                "too-many",
                "newer",
                "not-json",
            )
        ],
        (
            ["--layer", tmp_path / "no-layer.json"],
            {"setup": setup, "layer": tmp_path / "no-layer.json"},
        ),
    ]
    seen = set()
    for words, kw in cases:
        with pytest.raises(Exception) as raised:  # noqa: PT011 - the class is what the test reads
            b.ask(b.node("pricing"), home="cs-agents", as_of=EPOCH, **kw)
        error = raised.value
        got = run(capsys, "pricing", "--here", "cs-agents", *words, "--json")
        document = c.check_document("downstream", got)
        assert got.code == 1 and document["class"] == type(error).__name__, words
        assert document["reason"] == getattr(error, "reason", None)
        if isinstance(error, D().DownstreamError):
            assert document["sentence"] == str(error)
        elif isinstance(error, pu.map.InvalidMap):
            assert (
                document["sentence"] == f"the declaration was refused: {error}"
                and document["reason"] is None
            )
        else:
            assert isinstance(error, pu.NewerFormat) and document["reason"] is None
        seen.add(document["class"])
    assert seen == {"SetupError", "LayerError", "InvalidMap", "NewerFormat"}


# --- the document ---------------------------------------------------------------------------------------------


def asks(setup: Path, repos: dict[str, Path]) -> list[list[Any]]:
    return [
        ["pricing"],
        ["pricing", "--kind", "config"],
        ["gpt-4.1-mini"],
        ["pricng"],
        ["refund_request"],
        [
            "--file",
            repos["pricing-service"] / "app/pricing.py",
            "--file",
            repos["booking-service"] / "README.md",
            "--repo",
            f"pricing-service={repos['pricing-service']}",
            "--repo",
            f"booking-service={repos['booking-service']}",
        ],
        [
            "--path",
            "pricing-service:app/a.py",
            "--path",
            "nobody:x:y.py",
            "--file",
            repos["cs-agents"] / "t.py",
        ],
        ["--file", "/nowhere/at/all.py"],
        [
            "booking",
            "--layer",
            b.FIX / "demo" / "layer.json",
            "--min-runs",
            "5",
            "--core-changed-at",
            "2026-11-13T00:00:00Z",
        ],
        ["booking", "--environment", "staging", "--as-of", "2026-11-12T10:00:00Z"],
        ["pricing", "--no-layer"],
    ]


#: The asks of the list that write a note, by their first two words: two names on no node, and
#: two asks that give a file on no node.
NOTED = {
    ("pricng",): NAME_NOTE,
    ("refund_request",): NAME_NOTE,
    ("--path", "pricing-service:app/a.py"): FILES_NOTE,
    ("--file", "/nowhere/at/all.py"): FILES_NOTE,
}


def test_the_document_s_answer_is_the_envelope_s_exact_text_and_from_json_of_it_gives_the_answer(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, repos = demo
    assert set(NOTED) <= {tuple(words[:2]) for words in asks(setup, repos)}
    for words in asks(setup, repos):
        note = NOTED.get(tuple(words[:2]), "")
        plain = run(capsys, *words, "--here", "cs-agents")
        assert plain.code == 0 and plain.err == note, (words, plain.err)
        for placed in (
            [*words, "--here", "cs-agents", "--json"],
            ["--json", *words, "--here", "cs-agents"],
            [*words, "--json", "--here", "cs-agents"],
        ):
            under = run(capsys, *placed)
            assert under.code == 0 and under.err == note, placed
            document, text = c.one_document(under.out)
            assert list(document) == ["schema", "verdict", "sentence", "next", "answer"]
            assert text.startswith(
                '{"schema": "poisson-graph.downstream/1", "verdict": "'
            ) and text.endswith(', "next": [], "answer": ' + plain.out[:-1] + "}")
            assert (
                document["answer"] == json.loads(plain.out)
                and c.inner(text, "answer") == plain.out[:-1]
            )
            answer = D().from_json(c.inner(text, "answer"))
            assert D().to_json(answer) == plain.out[:-1], (
                "the ids no longer check, or the text moved"
            )
            c.check_document("downstream", under)


def test_the_answered_sentence_is_made_from_the_envelope_s_four_counts_for_every_ask_of_the_kit(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    setup, repos = demo
    stored = tmp_path / "stored.json"
    stored.write_text(b.stored_map())
    seen = set()
    for words in [
        *[[*w, "--here", "cs-agents"] for w in asks(setup, repos)],
        ["rates", "--map", stored],
        ["--path", "platform:services/rates/x.py", "--map", stored],
    ]:
        under = run(capsys, *words, "--json")
        document = c.check_document("downstream", under)
        if document["verdict"] != "answered":
            continue
        counts = document["answer"]["counts"]
        scenarios = counts["scenarios"]
        four = (counts["changed"], scenarios["reached"], scenarios["total"], scenarios["unknown"])
        if not document["answer"]["walk"]["connected"] and four[2]:
            noun = "node" if four[0] == 1 else "nodes"
            assert document["sentence"] == f"{four[0]} changed {noun}; no scenario was looked at"
            seen.add(four)
            continue
        assert document["sentence"] == c.documents().downstream_sentence(*four)
        assert (
            document["sentence"]
            == f"{four[0]} changed {'node' if four[0] == 1 else 'nodes'}; {four[1]} of {four[2]} scenarios reached, {four[3]} unknown"
        )
        seen.add(four)
    assert len(seen) >= 3, (
        "the kit's asks give too few different counts to tell the sentence from a fixed one"
    )


@pytest.mark.parametrize(
    "four,want",
    [
        ((0, 0, 0, 0), "0 changed nodes; 0 of 0 scenarios reached, 0 unknown"),
        ((1, 2, 14, 0), "1 changed node; 2 of 14 scenarios reached, 0 unknown"),
        ((2, 1, 1, 1), "2 changed nodes; 1 of 1 scenarios reached, 1 unknown"),
        ((1200, 999, 1000, 1), "1,200 changed nodes; 999 of 1,000 scenarios reached, 1 unknown"),
        (
            (1, 1000000, 1234567, 12345),
            "1 changed node; 1,000,000 of 1,234,567 scenarios reached, 12,345 unknown",
        ),
        ((1001, 0, 0, 0), "1,001 changed nodes; 0 of 0 scenarios reached, 0 unknown"),
        ((11, 21, 101, 1), "11 changed nodes; 21 of 101 scenarios reached, 1 unknown"),
    ],
)
def test_the_sentence_s_function_writes_thousands_separators_and_node_for_exactly_one(
    four: tuple[int, int, int, int], want: str
) -> None:
    assert c.documents().downstream_sentence(*four) == want


def test_no_document_s_sentence_or_next_holds_the_name_asked_a_path_or_a_value_from_a_file(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    setup, repos = demo
    for words in ([*w, "--here", "cs-agents"] for w in asks(setup, repos)):
        document = c.check_document("downstream", run(capsys, *words, "--json"))
        told = document["sentence"] + " ".join(document["next"])
        for word in words:
            text = str(word)
            if len(text) > 3 and not text.startswith("--"):
                assert text not in told, f"{text!r} is in the sentence"
        assert str(tmp_path) not in told and "/" not in told


def test_the_command_documents_have_no_id_and_the_envelope_s_reader_refuses_them(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    for words in (["pricing"], ["pricng"], ["pricing", "--setup", tmp_path / "missing.toml"]):
        under = run(capsys, *words, "--here", "cs-agents", "--json")
        document, text = c.one_document(under.out)
        assert "id" not in document
        for given in (text, under.out):
            with pytest.raises(b.refusals()):
                D().from_json(given)
    with pytest.raises(b.refusals()):
        D().from_json("not an envelope at all")


# --- where --json and --debug are flags ------------------------------------------------------------------------


def test_json_after_two_dashes_is_a_node_s_name_and_json_after_file_is_a_file_s_name(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    named = run(capsys, "--here", "cs-agents", "--", "--json")
    assert named.code == 0 and named.err == NAME_NOTE
    assert (
        named.out
        == D().to_json(b.ask(b.node("--json"), setup=setup, home="cs-agents", as_of=EPOCH)) + "\n"
    )
    assert (
        json.loads(named.out)["schema"] == "poisson.downstream/1"
        and json.loads(named.out)["counts"]["not_on_map"] == 1
    )
    filed = run(capsys, "--here", "cs-agents", "--file", "--json")
    want = (
        D().to_json(
            b.ask(
                b.files(os.path.join(os.getcwd(), "--json")),
                setup=setup,
                home="cs-agents",
                as_of=EPOCH,
            )
        )
        + "\n"
    )
    assert (filed.code, filed.out, filed.err) == (0, want, "")
    debug = run(capsys, "--here", "cs-agents", "--", "--debug")
    assert (
        debug.out
        == D().to_json(b.ask(b.node("--debug"), setup=setup, home="cs-agents", as_of=EPOCH)) + "\n"
    )
    kind = run(capsys, "pricing", "--here", "cs-agents", "--kind", "--json")
    assert (kind.code, kind.out) == (2, ""), (
        "--json after an option that takes a value is that option's value"
    )
    for words in (["--", "--json"], ["--file", "--json"], ["--setup", "--json", "pricing"]):
        got = run(capsys, *words)
        assert "poisson-graph.downstream/1" not in got.out, words
    refused = run(capsys, "--setup", "--json", "pricing")
    assert (refused.code, refused.out) == (1, "") and c.check_lines(refused.err) == [
        "error: there is no setup file at the path given"
    ]
    both = run(capsys, "--here", "cs-agents", "--json", "--", "--json")
    assert c.check_document("downstream", both)["verdict"] == "no match", (
        "--json before the two dashes is the flag"
    )


def test_the_walk_that_reads_json_and_debug_before_the_parse_skips_each_valued_option_s_value(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every option of `downstream` that takes a value, given `--json` as its value: no command
    document is printed, whatever else comes of the words."""
    monkeypatch.chdir(tmp_path)
    import poisson_graph.downstream._command as command

    for option in command._VALUED:
        got = run(capsys, "pricing", option, "--json")
        assert "poisson-graph.downstream/1" not in got.out and got.code in (1, 2), option
        loud = run(capsys, "pricing", option, "--debug")
        assert "Traceback" not in loud.err, option
    import poisson_graph.git._command as deploy

    valued = [
        a.option_strings[0] for a in deploy._parser()._actions if a.option_strings and a.nargs != 0
    ]
    assert "--service" in valued and "--json" not in valued and "--debug" not in valued
    for option in valued:
        got = c.main(capsys, "deploy", "--commit", c.A, option, "--json")
        assert "poisson-graph.deploy/1" not in got.out, option


# --- the private call builder ------------------------------------------------------------------------------------

KEYS = {
    "ask",
    "repos",
    "home",
    "min_runs",
    "core_changed_at",
    "layer",
    "setup",
    "map_file",
    "environment",
    "as_of",
}


def test_call_takes_the_words_after_downstream_and_returns_the_call_and_whether_no_setup_file_was_found(
    demo: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import poisson_graph.downstream._command as command

    setup, repos = demo
    here = os.getcwd()
    base = {
        "repos": {},
        "home": None,
        "min_runs": 30,
        "core_changed_at": None,
        "layer": None,
        "setup": str(setup),
        "map_file": None,
        "environment": "local",
        "as_of": EPOCH,
    }
    moment = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)
    cases: list[tuple[list[str], dict[str, Any]]] = [
        (["pricing"], {"ask": b.node("pricing")}),
        (
            ["pricing", "--kind", "config", "--here", "cs-agents"],
            {"ask": b.node("pricing", "config"), "home": "cs-agents"},
        ),
        (
            [
                "--file",
                "a.py",
                "--file",
                "/abs/b.py",
                "--path",
                "pricing-service:app/a.py",
                "--path",
                "nobody:x:y.py",
            ],
            {
                "ask": b.files(
                    os.path.join(here, "a.py"),
                    "/abs/b.py",
                    pairs=[("pricing-service", "app/a.py"), ("nobody", "x:y.py")],
                )
            },
        ),
        (["--working-tree"], {"ask": b.tree()}),
        (
            ["--working-tree", "--since", "HEAD~1", "--repo", "pricing-service=../pricing"],
            {
                "ask": b.tree("HEAD~1"),
                "repos": {"pricing-service": os.path.normpath(os.path.join(here, "../pricing"))},
            },
        ),
        (["--pr"], {"ask": b.pull()}),
        (
            ["--pr", "--in", "pricing-service", "--base", "main", "--head", "feature"],
            {"ask": b.pull("pricing-service", "main", "feature")},
        ),
        (
            [
                "booking",
                "--layer",
                "layer.json",
                "--min-runs",
                "5",
                "--core-changed-at",
                "2026-11-12T12:00:00+02:00",
                "--environment",
                "staging",
                "--as-of",
                "2026-11-12T10:00:00Z",
            ],
            {
                "ask": b.node("booking"),
                "layer": os.path.join(here, "layer.json"),
                "min_runs": 5,
                "core_changed_at": moment,
                "environment": "staging",
                "as_of": moment,
            },
        ),
        (["pricing", "--json"], {"ask": b.node("pricing")}),
    ]
    for words, changed in cases:
        call, none_found = command._call(words)
        assert set(call) == KEYS and none_found is False, words
        assert call == {**base, **changed}, words
        assert type(call["ask"]) is type(changed["ask"])
    call, none_found = command._call(
        ["rates", "--map", "stored.json", "--core-changed-at", "2026-11-12T10:00:00Z"]
    )
    assert none_found is False
    assert call == {
        **base,
        "ask": b.node("rates"),
        "setup": None,
        "map_file": os.path.join(here, "stored.json"),
        "environment": None,
        "as_of": None,
        "core_changed_at": moment,
    }
    beside = setup.parent / ".poisson" / "upstream" / "layer.json"
    beside.parent.mkdir(parents=True)
    beside.write_text(b.text("demo/layer.json"))
    assert (
        command._call(["pricing"])[0]["layer"] == str(beside)
        and command._call(["pricing", "--no-layer"])[0]["layer"] is None
    )
    empty = tmp_path / "an-empty-folder"
    empty.mkdir()
    monkeypatch.chdir(empty)
    call, none_found = command._call(["pricing"])
    assert none_found is True and call["setup"] == os.path.join(os.getcwd(), "poisson.toml")
    call, none_found = command._call(["pricing", "--setup", "elsewhere.toml"])
    assert none_found is False and call["setup"] == os.path.join(os.getcwd(), "elsewhere.toml")
    assert D().to_json(
        D().downstream(
            **command._call(
                ["pricing", "--setup", str(setup), "--here", "cs-agents", "--no-layer"]
            )[0]
        )
    ) == D().to_json(b.ask(b.node("pricing"), setup=setup, home="cs-agents", as_of=EPOCH))
