"""The three helps of the `poisson-graph` command, the version line, and what the command loads.

- Each `--help` and `-h` prints on standard output, writes nothing to standard error and exits 0,
  with git absent from `PATH`, no socket opened and no setup file.
- Each help holds a description, at least one example command that the parser accepts, and every
  option of the verb, each followed by its default or the words "no default". The options are read
  from the verbs' own tables; an option in a table and not in the help fails, and so does a word
  beginning `--` in the help that is in no table.
- A help prints the same with `--json` or `--debug` among the words, and no document.
- An abbreviated option is wrong arguments. `--debug` before the verb and after it are the same.
- `poisson-graph --version` prints the distribution's name and version.
- `import poisson_graph` loads no command module; `deploy` never loads the downstream package; the
  command loads nothing outside the standard library and this package.

How an entry is read from a help: an option's entry begins on the line whose first word is the
option (after `-h, ` for `--help`), runs to the next line that begins with another option, with a
word in the first column or with nothing, and ends with its default in parentheses.
"""

from __future__ import annotations

import importlib.metadata
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

OFF = "default: off"
NONE = "no default"
DEFAULTS: dict[str, dict[str, str]] = {
    "deploy": {
        "--service": "required, no default",
        "--environment": "required, no default",
        "--commit": "default: HEAD",
        "--at": "default: the moment the command runs",
        "--id": "default: made from the environment, the service, the commit and the time",
        "--fraction": "default: 1",
        "--random": "default: unknown",
        "--before": NONE,
        "--out": NONE,
        "--to": NONE,
        "--secret-env": NONE,
        "--json": OFF,
        "--debug": OFF,
    },
    "downstream": {
        "--environment": "default: local",
        "--as-of": "default: 1970-01-01T00:00:00Z",
        "--min-runs": "default: 30",
        "--setup": "default: poisson.toml here or above, up to the checkout's root",
        "--layer": "default: .poisson/graph/layer.json beside the setup file, when it exists, "
        "else .poisson/upstream/layer.json there, when it exists",
        "--working-tree": OFF,
        "--pr": OFF,
        "--no-layer": OFF,
        "--json": OFF,
        "--debug": OFF,
        "--kind": NONE,
        "--file": NONE,
        "--path": NONE,
        "--since": "default: HEAD",
        "--base": "default: refs/remotes/origin/HEAD",
        "--head": "default: HEAD",
        "--in": "default: the repo the setup file is in",
        "--map": NONE,
        "--repo": NONE,
        "--here": NONE,
        "--core-changed-at": NONE,
    },
    "": {"--debug": OFF},
}
EXAMPLES = {
    "": "poisson-graph downstream pricing",
    "deploy": "poisson-graph deploy --service pricing --environment production --out deploys.jsonl",
    "downstream": "poisson-graph downstream --working-tree --here cs-agents",
}
VERBS = ["", "deploy", "downstream"]


def help_of(verb: str, capsys: pytest.CaptureFixture[str], flag: str = "--help") -> str:
    got = c.main(capsys, *([verb] if verb else []), flag)
    assert got.code == 0 and got.err == "" and got.out.endswith("\n")
    return got.out


def tables(verb: str) -> tuple[set[str], set[str]]:
    """The verb's options as its own tables hold them: those that take a value, and the flags."""
    if verb == "deploy":
        import poisson_graph.git._command as deploy

        actions = [
            a
            for a in deploy._parser()._actions
            if a.option_strings and "--help" not in a.option_strings
        ]
        return {a.option_strings[-1] for a in actions if a.nargs != 0}, {
            a.option_strings[-1] for a in actions if a.nargs == 0
        }
    import poisson_graph.downstream._command as downstream

    return set(downstream._VALUED), set(downstream._FLAGS)


def body(text: str) -> list[str]:
    """The help's lines after its usage paragraph."""
    lines = text.splitlines()
    assert lines[0].startswith("usage: poisson-graph")
    return lines[lines.index("") + 1 :] if "" in lines else []


def entry(text: str, option: str) -> str:
    lines = body(text)
    starts = [
        i
        for i, line in enumerate(lines)
        if re.match(rf"^\s+(-h, )?{re.escape(option)}(\s|$)", line)
    ]
    assert len(starts) == 1, f"{option} begins {len(starts)} lines of the help"
    found = [lines[starts[0]]]
    for line in lines[starts[0] + 1 :]:
        if not line.strip() or not line.startswith(" ") or line.lstrip().startswith("-"):
            break
        found.append(line)
    return " ".join(" ".join(found).split())


def default_of(text: str, option: str) -> str:
    written = entry(text, option)
    found = re.search(r"\(([^()]*)\)$", written)
    assert found, f"the entry of {option} does not end with its default in parentheses: {written!r}"
    assert len(re.findall(r"default", written)) == 1, (
        f"the entry of {option} speaks of a default twice: {written!r}"
    )
    return found.group(1)


# --- the shape ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("flag", ["--help", "-h"])
@pytest.mark.parametrize("verb", VERBS, ids=["top", "deploy", "downstream"])
def test_each_help_prints_on_standard_output_with_git_absent_no_socket_and_no_setup_file(
    verb: str, flag: str, tmp_path: Path
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    log = tmp_path / "watched.log"
    log.write_text("")
    env = c.watch(tmp_path, log, {"PATH": c.no_git_path(tmp_path)})
    for launcher in ("python -m", "script"):
        got = c.process([*([verb] if verb else []), flag], empty, env=env, launcher=launcher)
        assert got.code == 0 and got.err == ""
        first = got.out.splitlines()[0]
        assert first.startswith(
            f"usage: poisson-graph{' ' + verb if verb else ''}"
        ) and got.out.endswith("\n")
        assert got.out.isascii() and "\x1b" not in got.out, (
            "the help is plain text with no escape sequence"
        )
    assert log.read_text() == "", "the help opened a socket or wrote a file"


@pytest.mark.parametrize("verb", VERBS, ids=["top", "deploy", "downstream"])
def test_each_help_holds_a_description_and_an_example_command_the_parser_accepts(
    verb: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    text = help_of(verb, capsys)
    lines = body(text)
    described = [
        line
        for line in lines
        if line and not line.startswith(" ") and not line.endswith(":") and len(line.split()) >= 4
    ]
    assert described, "the help has no sentence of description"
    if verb == "deploy":
        assert "Report one code deploy as one report line." in text
    if verb == "downstream":
        flat = " ".join(text.split())
        assert "runs nothing" in flat and "writes nothing" in flat
    examples = [
        line.strip()
        for line in lines
        if line.startswith(" ") and line.strip().startswith("poisson-graph ")
    ]
    assert EXAMPLES[verb] in examples, f"the help's examples are {examples}"
    empty = tmp_path / "empty"
    empty.mkdir()
    for example in examples:
        ran = c.process(example.split()[1:], empty)
        assert ran.code != 2, f"the example {example!r} is refused as wrong arguments: {ran.err}"
        assert ran.code in (0, 1)
    assert not (empty / "deploys.jsonl").exists() or verb == "deploy"


@pytest.mark.parametrize("verb", ["deploy", "downstream"])
def test_each_help_lists_every_option_of_the_verb_s_tables_with_its_default_and_no_option_the_tables_lack(
    verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    text = help_of(verb, capsys)
    valued, flags = tables(verb)
    assert not valued & flags
    assert valued | flags == set(DEFAULTS[verb]), (
        "the verb's tables hold another set of options than the help's defaults are written for"
    )
    for option in sorted(valued | flags):
        want = DEFAULTS[verb][option]
        assert default_of(text, option) == want, option
        assert (want == OFF) == (option in flags), (
            f"{option}: an option that takes no value is 'default: off', and no other is"
        )
    in_help = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text))
    assert in_help - {"--help"} == valued | flags, (
        f"in the help and in no table: {sorted(in_help - valued - flags - {'--help'})}; in a table and not in the help: {sorted((valued | flags) - in_help)}"
    )
    assert re.search(r"^\s+-h, --help(\s|$)", text, re.M)


def test_the_top_level_help_lists_the_two_verbs_help_the_version_and_debug(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = help_of("", capsys)
    for word in ("deploy", "downstream"):
        assert re.search(rf"^\s+{word}\s+\S", text, re.M), f"{word} has no entry"
    assert re.search(r"^\s+-h, --help(\s|$)", text, re.M) and re.search(
        r"^\s+--version(\s|$)", text, re.M
    )
    assert default_of(text, "--debug") == OFF
    in_help = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text))
    assert in_help == {"--help", "--version", "--debug"}, sorted(in_help)
    assert (
        text.splitlines()[0].startswith("usage: poisson-graph ")
        and "--debug" in text.splitlines()[0]
    )


def test_downstream_s_help_names_the_four_asks(capsys: pytest.CaptureFixture[str]) -> None:
    text = help_of("downstream", capsys)
    assert re.search(r"^\s+NODE(\s|$)", text, re.M), "the node ask has no entry"
    for option in ("--file", "--path", "--working-tree", "--pr"):
        assert entry(text, option)


def test_a_wrong_default_or_a_missing_entry_is_seen_by_the_reader_of_the_help() -> None:
    """The control for the reader above, on a help written here."""
    text = "usage: poisson-graph x [--a A]\n\nWhat it does, in a few words.\n\noptions:\n  -h, --help  print this help and exit\n  --a A       the first\n              (default: 30)\n  --b         the second (no default)\n"
    assert default_of(text, "--a") == "default: 30" and default_of(text, "--b") == "no default"
    with pytest.raises(AssertionError):
        entry(text, "--min-runs")
    with pytest.raises(AssertionError):
        default_of(text, "--help")


# --- help beside --json and --debug -------------------------------------------------------------------------

HELPS: list[tuple[str, list[str]]] = [
    ("", ["--help"]),
    ("", ["-h"]),
    ("deploy", ["deploy", "--help"]),
    ("deploy", ["deploy", "-h"]),
    ("deploy", ["deploy", "--service", "pricing", "--help"]),
    ("deploy", ["deploy", "--help", "--no-such-flag"]),
    (
        "deploy",
        ["deploy", "--service", "pricing", "--environment", "production", "--commit", c.A, "-h"],
    ),
    ("downstream", ["downstream", "--help"]),
    ("downstream", ["downstream", "-h"]),
    ("downstream", ["downstream", "pricing", "--help"]),
    ("downstream", ["downstream", "--file", "app.py", "-h"]),
    ("downstream", ["downstream", "--working-tree", "--since", "HEAD~1", "--help"]),
    ("downstream", ["downstream", "--no-such-flag", "--help"]),
    ("downstream", ["downstream", "--help", "--"]),
    ("downstream", ["downstream", "--setup", "--help"]),
]


def placed(words: list[str], flag: str, verb: str) -> list[list[str]]:
    """The words with the flag added at each place it is read as a flag: anywhere after the verb
    for `downstream`, whose help is asked for by `--help` before a lone `--`; anywhere after the verb but
    between an option and its value for `deploy`; after the first word where there is no verb."""
    out = []
    valued = tables("deploy")[0] if verb == "deploy" else set()
    for at in range(1, len(words) + 1):
        if words[at - 1] in valued:
            continue
        out.append([*words[:at], flag, *words[at:]])
    return out


@pytest.mark.parametrize(
    "verb,words", HELPS, ids=lambda v: " ".join(v) if isinstance(v, list) else None
)
def test_a_help_prints_the_same_with_json_or_debug_among_the_words_and_no_document(
    verb: str,
    words: list[str],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    want = help_of(verb, capsys)
    plain = c.main(capsys, *words)
    assert (plain.code, plain.out, plain.err) == (0, want, "")
    variants = [
        *placed(words, "--json", verb),
        *placed(words, "--debug", verb),
        *[w for one in placed(words, "--json", verb) for w in placed(one, "--debug", verb)][:6],
    ]
    if not verb:
        variants.append(["--debug", *words])
    for variant in variants:
        got = c.main(capsys, *variant)
        assert (got.code, got.err) == (0, ""), f"{' '.join(variant)}: exit {got.code}, {got.err!r}"
        assert got.out == want, " ".join(variant)
        assert "poisson-graph.deploy/1" not in got.out.replace(
            "poisson-graph.deploy/1 document", ""
        ) and not got.out.startswith("{")
        for line in got.out.splitlines():
            assert not line.startswith("{"), "a JSON document is on standard output"


def test_the_version_line_is_the_same_with_json_after_it_and_json_before_a_verb_or_before_help_is_exit_2(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    version = importlib.metadata.version("poisson-graph")
    for words in (
        ["--version"],
        ["--version", "--json"],
        ["--version", "--debug"],
        ["--version", "no-such-word"],
        ["--debug", "--version"],
    ):
        got = c.main(capsys, *words)
        assert (got.code, got.out, got.err) == (0, f"poisson-graph {version}\n", ""), words
    for words in (
        ["--json", "downstream", "pricing"],
        ["--json", "--help"],
        ["--json", "deploy", "--help"],
        ["--json"],
        ["--json", "--version"],
    ):
        got = c.main(capsys, *words)
        assert (got.code, got.out) == (2, "") and c.check_lines(got.err) == c.SUBCOMMANDS, words


def test_the_version_s_first_two_words_are_the_distribution_and_the_version(tmp_path: Path) -> None:
    got = c.both(["--version"], tmp_path)
    assert got.code == 0 and got.err == "" and got.out.endswith("\n") and got.out.count("\n") == 1
    assert got.out.split()[:2] == ["poisson-graph", importlib.metadata.version("poisson-graph")]


# --- abbreviations, and --debug before and after the verb -------------------------------------------------------


@pytest.mark.parametrize(
    "words,next_",
    [
        (
            ["deploy", "--serv", "pricing", "--environment", "production"],
            "poisson-graph deploy --help",
        ),
        (["deploy", "--service", "pricing", "--env", "production"], "poisson-graph deploy --help"),
        ([*c.DEPLOY, "--commit", c.A, "--js"], "poisson-graph deploy --help"),
        ([*c.DEPLOY, "--commit", c.A, "--deb"], "poisson-graph deploy --help"),
        (["downstream", "--work", "--here", "cs-agents"], "poisson-graph downstream --help"),
        (["downstream", "pricing", "--environ", "local"], "poisson-graph downstream --help"),
        (["downstream", "pricing", "--js"], "poisson-graph downstream --help"),
        (["downstream", "pricing", "--deb"], "poisson-graph downstream --help"),
        (["--deb", "downstream", "pricing"], "poisson-graph --help"),
        (["--vers"], "poisson-graph --help"),
        (["--hel"], "poisson-graph --help"),
    ],
    ids=lambda v: " ".join(v) if isinstance(v, list) else None,
)
def test_an_abbreviated_option_is_wrong_arguments(
    words: list[str],
    next_: str,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, repos = b.demo_checkouts(tmp_path)
    monkeypatch.chdir(repos["cs-agents"])
    got = c.main(capsys, *words)
    found = c.check_lines(got.err)
    assert (got.code, got.out) == (2, "") and len(found) == 2 and found[1] == f"  next: {next_}"


def test_debug_before_the_verb_and_after_it_are_the_same(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, repos = b.demo_checkouts(tmp_path)
    monkeypatch.chdir(repos["cs-agents"])
    cases: list[list[Any]] = [
        ["downstream", "pricing", "--here", "cs-agents"],
        ["downstream", "pricng", "--here", "cs-agents", "--json"],
        ["downstream", "pricing"],
        ["downstream", "pricing", "--no-such-flag"],
        ["downstream", "pricing", "--setup", tmp_path / "missing.toml", "--json"],
        ["downstream", "--help"],
        [*c.DEPLOY, "--commit", c.A],
        [*c.DEPLOY, "--commit", c.A, "--json"],
        [*c.DEPLOY, "--commit", "main"],
        [*c.DEPLOY, "--commit", c.A, "--before", c.A],
        ["deploy"],
        ["deploy", "--help"],
    ]
    for words in cases:
        plain = c.main(capsys, *words)
        before = c.main(capsys, "--debug", *words)
        after = c.main(capsys, words[0], "--debug", *words[1:])
        last = c.main(capsys, *words, "--debug")
        assert plain == before == after == last, (
            f"{words}: --debug changes what a run with no unexpected failure prints"
        )
    assert (
        c.main(capsys, "--debug").code == 2
        and c.main(capsys, "--debug", "--debug", "downstream", "pricing").code == 2
    )


# --- what is loaded ------------------------------------------------------------------------------------------------

LOADED = (
    "import json, sys\n"
    "before = set(sys.modules)\n"
    "import poisson_graph\n"
    "imported = sorted(set(sys.modules) - before)\n"
    "code = None\n"
    "if len(sys.argv) > 1:\n"
    "    import contextlib, io\n"
    "    from poisson_graph.cli import main\n"
    "    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):\n"
    "        code = main(sys.argv[1:])\n"
    "after = sorted(set(sys.modules) - before)\n"
    "sys.__stdout__.write(json.dumps({'imported': imported, 'after': after, 'code': code, 'stdlib': sorted(sys.stdlib_module_names)}))\n"
)


def loaded(words: list[Any], cwd: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-c", LOADED, *[str(w) for w in words]],
        cwd=cwd,
        env=c.clean_environment(**(env or {})),
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()[-400:]
    result: dict[str, Any] = json.loads(done.stdout.decode())
    return result


def test_import_poisson_graph_loads_no_command_module_and_not_the_documents_module(
    tmp_path: Path,
) -> None:
    got = loaded([], tmp_path)
    for name in got["imported"]:
        assert not name.startswith(
            (
                "poisson_graph.cli",
                "poisson_graph.git",
                "poisson_graph.downstream",
                "poisson_graph._cli_document",
                "poisson_graph.__main__",
            )
        ), name
    assert "poisson_graph" in got["imported"]
    assert c.documents().DEPLOY_SCHEMA == "poisson-graph.deploy/1", (
        "the control: the module is there to be loaded"
    )


@pytest.mark.parametrize(
    "words",
    [
        [*c.DEPLOY, "--commit", c.A],
        [*c.DEPLOY, "--commit", c.A, "--json"],
        [*c.DEPLOY, "--commit", "main", "--json"],
        [*c.DEPLOY, "--commit", c.A, "--before", c.A, "--json", "--debug"],
        ["deploy", "--help"],
        ["deploy"],
        ["deploy", "--json", "--no-such-flag"],
        ["--help"],
        ["--version"],
        ["nonsense"],
        ["--debug"],
    ],
    ids=lambda w: " ".join(w[-3:]),
)
def test_deploy_and_the_dispatcher_never_load_the_downstream_package(
    words: list[str], tmp_path: Path
) -> None:
    got = loaded(words, tmp_path)
    assert got["code"] in (0, 1, 2)
    assert [name for name in got["after"] if name.startswith("poisson_graph.downstream")] == []


def test_every_module_the_command_loads_is_the_standard_library_s_or_this_package_s(
    tmp_path: Path,
) -> None:
    _, repos = b.demo_checkouts(tmp_path / "demo")
    out = tmp_path / "deploys.jsonl"
    runs: list[tuple[list[Any], Path]] = [
        (
            [
                *c.DEPLOY,
                "--commit",
                c.A,
                "--json",
                "--out",
                out,
                "--to",
                "http://127.0.0.1:9/deploys",
                "--secret-env",
                c.SECRET_ENV,
                "--debug",
            ],
            tmp_path,
        ),
        (["downstream", "pricing", "--here", "cs-agents", "--json", "--debug"], repos["cs-agents"]),
        (["downstream", "--working-tree", "--here", "cs-agents", "--json"], repos["cs-agents"]),
        (
            [
                "downstream",
                "pricing",
                "--layer",
                b.FIX / "demo" / "layer.json",
                "--here",
                "cs-agents",
            ],
            repos["cs-agents"],
        ),
        (["--help"], tmp_path),
        (["downstream", "--help"], tmp_path),
        (["nonsense"], tmp_path),
    ]
    for words, cwd in runs:
        got = loaded(words, cwd, {c.SECRET_ENV: c.SECRET})
        stdlib = set(got["stdlib"])
        for name in got["after"]:
            top = name.split(".")[0]
            assert top in stdlib or top == "poisson_graph", (
                f"{' '.join(str(w) for w in words[:3])} loaded {name}"
            )
