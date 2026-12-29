"""What `poisson-graph downstream` says to an option it does not have, to `--kind` with a word
that is no kind, and where there is no setup file.

Each line helps with the names the command itself has. None repeats the word that was typed, or
says where on the line it stood: a key pasted where an option goes must not land in a log.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import cli2_helpers as c
from tests import plain_helpers as p
from tests import test_downstream_no_setup as none
from tests.support.dwn1_kit import build as b

HELP = "  next: poisson-graph downstream --help\n"
NOT_ONE = "an option given is not one of downstream's"
FULL = f"{NOT_ONE}; options are written in full: "
NEAREST = f"{NOT_ONE}; the nearest: "


def no_value(flag: str) -> str:
    return f"an option given takes no value: {flag}"


def by_name(kind: str) -> str:
    return f"{NOT_ONE}; a node is asked about by its name alone, with no --{kind} before it"


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = b.checkout(tmp_path / "app")
    (root / "poisson.toml").write_text(p.many_of_each(2))
    p.calm(monkeypatch, root)
    return root


def refused(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, *words: str
) -> str:
    """The line after `error: `, the same in a pipe and at a terminal, with `--json` and
    `--debug` anywhere and without."""
    first = p.piped(capsys, *words)
    assert (first.code, first.out) == (2, ""), first
    assert first.err.startswith("error: ") and first.err.endswith("\n" + HELP), first.err
    assert first.err.count("\n") == 2
    assert p.at_terminal(capsys, monkeypatch, *words) == first
    for flag in ("--json", "--debug"):
        if flag in words:
            continue
        for typed in ([flag, *words], [*words, flag]):
            if "--" in words and typed[-1] == flag:
                continue
            assert p.piped(capsys, *typed) == first, typed
    return first.err[len("error: ") : -len(HELP) - 1]


# --- an option the command does not have ------------------------------------------------------------

LINES = [
    # a flag that is given a value
    ("--json=1", no_value("--json")),
    ("--working-tree=1", no_value("--working-tree")),
    ("--working-tree=true", no_value("--working-tree")),
    ("--help=1", no_value("--help")),
    ("--debug=", no_value("--debug")),
    ("--pr=5", no_value("--pr")),
    ("--no-layer=x=y", no_value("--no-layer")),
    # the kind of a node typed as an option
    ("--service", by_name("service")),
    ("--Tool=x", by_name("tool")),
    ("-service", by_name("service")),
    ("---JOB", by_name("job")),
    *[
        (f"--{kind}", by_name(kind))
        for kind in (
            "agent",
            "channel",
            "shared",
            "memory",
            "index",
            "model",
            "prompt",
            "node",
            "name",
        )
    ],
    # the start of an option
    ("--work", f"{FULL}--working-tree"),
    ("--jso", f"{FULL}--json"),
    ("--he", f"{FULL}--head, --help, --here"),
    ("--jso=1", f"{FULL}--json"),
    ("--working-tre", f"{FULL}--working-tree"),
    # near one
    ("--enviroment", f"{NEAREST}--environment"),
    ("--enviroment=local", f"{NEAREST}--environment"),
    ("--working_tree", f"{NEAREST}--working-tree"),
    ("--herp", f"{NEAREST}--help, --here"),
    # anything else
    ("--banana", NOT_ONE),
    ("--banana=x", NOT_ONE),
    ("-x", NOT_ONE),
    ("-5", NOT_ONE),
    ("--no-such-flag", NOT_ONE),
    ("--=x", NOT_ONE),
    ("--services", NOT_ONE),
    ("--JSON", NOT_ONE),
]


@pytest.mark.parametrize(("word", "line"), LINES, ids=[word for word, _ in LINES])
def test_a_wrong_option_gets_the_line_that_fits_it(
    word: str,
    line: str,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert refused(capsys, monkeypatch, "svc-01", word) == line
    assert refused(capsys, monkeypatch, word, "svc-01") == line


@pytest.mark.parametrize(
    ("words", "line"),
    [
        (["--banana", "--service"], NOT_ONE),
        (["--service", "--banana"], by_name("service")),
        (["--json=1", "--service"], no_value("--json")),
        (["--service", "--json=1"], by_name("service")),
        (["--work", "--enviroment"], f"{FULL}--working-tree"),
        (["--here", "--banana", "--work"], f"{FULL}--working-tree"),
    ],
    ids=" ".join,
)
def test_the_first_wrong_word_is_the_one_answered(
    words: list[str],
    line: str,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert refused(capsys, monkeypatch, *words) == line


@pytest.mark.parametrize(
    "words",
    [
        ["--file", "-x.py", "--here", "app"],
        ["--here", "app", "--", "--banana"],
        ["svc-01", "--kind=config"],
        ["svc-01", "--kind", "config"],
        ["--here=app", "svc-01"],
    ],
    ids=" ".join,
)
def test_a_value_a_name_after_two_dashes_and_an_option_with_its_value_are_taken(
    words: list[str],
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got = p.at_terminal(capsys, monkeypatch, *words)
    assert (got.code, got.err) == (0, "")


@pytest.mark.parametrize(
    "word",
    [
        "--sk-live-MARKEDKEY5c3a9f",
        "--MARKEDKEY5c3a9f=x",
        "--Service=MARKEDKEY5c3a9f",
        "--json=MARKEDKEY5c3a9f",
        "--work=MARKEDKEY5c3a9f",
        "--enviroment=MARKEDKEY5c3a9f",
        "-MARKEDKEY5c3a9f",
    ],
)
def test_the_line_holds_nothing_of_what_was_typed_and_no_number(
    word: str,
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = refused(capsys, monkeypatch, "svc-01", word)
    assert "markedkey" not in line.lower() and "sk-live" not in line and "5c3a9f" not in line
    assert not any(ch.isdigit() for ch in line)


# --- a kind that is none ----------------------------------------------------------------------------


def kinds() -> str:
    return ", ".join(p.objects().CHANGE_KINDS)


@pytest.mark.parametrize("typed", [["--kind", "banana"], ["--kind=banana"], ["--kind", "Config"]])
def test_a_word_that_is_no_kind_is_answered_with_the_kinds(
    typed: list[str],
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = refused(capsys, monkeypatch, "svc-01", *typed)
    assert line == f"--kind is not a kind of change; the kinds are: {kinds()}"
    assert "banana" not in line and "Config" not in line


def test_every_kind_the_line_offers_is_taken(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    line = refused(capsys, monkeypatch, "svc-01", "--kind", "banana")
    offered = line.partition("the kinds are: ")[2].split(", ")
    assert offered == sorted(offered) and len(offered) == 8
    for kind in offered:
        got = p.at_terminal(capsys, monkeypatch, "svc-01", "--kind", kind)
        assert (got.code, got.err) == (0, ""), kind
        assert f"the node svc-01, change kind {kind};" in p.flat(got.out)


@pytest.mark.parametrize("ask", [["--working-tree"], ["--pr"], ["--file", "a.py"]], ids=str)
@pytest.mark.parametrize("kind", ["config", "banana"])
def test_a_kind_with_an_ask_that_takes_none_is_refused_for_that_first(
    kind: str,
    ask: list[str],
    app: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = refused(capsys, monkeypatch, *ask, "--kind", kind, "--here", "app")
    assert line == "--kind does not go with this ask"


def test_the_function_s_own_words_for_a_wrong_kind_are_as_they_were(app: Path) -> None:
    with pytest.raises(ValueError) as raised:
        b.ask(b.node("svc-01", "banana"), setup=app / "poisson.toml")
    assert str(raised.value) == "the change kind is not one of the change record's kinds"


# --- no setup file ----------------------------------------------------------------------------------

NO_SETUP = (
    "no setup file (poisson.toml) was found in the current folder or above it in the checkout"
)
made = none.made


@pytest.mark.parametrize("ask", none.ASKS, ids=lambda words: words[0])
@pytest.mark.parametrize(
    "where", ["outside-a-checkout", "checkout-root", "deep-in-a-checkout", "setup-above-the-root"]
)
def test_with_no_setup_file_found_the_line_names_the_file_and_the_next_one_the_help(
    where: str,
    ask: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    made: list[tuple[str, str, str]],
) -> None:
    monkeypatch.chdir(none.places(tmp_path)[where])
    for got in (p.piped(capsys, *ask), p.at_terminal(capsys, monkeypatch, *ask)):
        assert (got.code, got.out) == (1, "")
        assert got.err == f"error: {NO_SETUP}\n{HELP}"
    assert ("SetupError", "not_found", NO_SETUP) in made
    for got in (
        p.piped(capsys, *ask, "--json"),
        p.at_terminal(capsys, monkeypatch, *ask, "--json"),
    ):
        assert (got.code, got.err) == (1, f"error: {NO_SETUP}\n{HELP}")
        document, _ = c.one_document(got.out)
        assert document["next"] == ["poisson-graph downstream --help"]
        refusal = {**document, **(document.get("refusal") or {})}
        assert refusal["sentence"] == NO_SETUP
        assert (refusal["class"], refusal["reason"]) == ("SetupError", "not_found")


def test_a_setup_file_given_that_is_not_there_is_said_in_one_line_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(b.checkout(tmp_path / "agent"))
    words = ["svc-01", "--setup", str(tmp_path / "missing.toml")]
    line = "error: there is no setup file at the path given\n"
    for got in (p.piped(capsys, *words), p.at_terminal(capsys, monkeypatch, *words)):
        assert (got.code, got.out, got.err) == (1, "", line)
    got = p.piped(capsys, *words, "--json")
    assert got.err == line and c.one_document(got.out)[0]["next"] == []
