"""Help is the same in every form: `poisson-graph --help`, `poisson-graph downstream --help` and
`poisson-graph deploy --help`, each with `-h` too.

Each writes the command's usage to standard output and nothing to standard error, and
`poisson_graph.cli.main` returns 0: no `SystemExit` leaves `main`. A `-h` or `--help` anywhere
among downstream's words asks for its help. The top-level usage names the two subcommands and
`--version`. Help loads no package it would not load otherwise: neither the top-level help nor
deploy's loads the downstream package.

These tests say nothing of what any other exit code means and nothing of how a refusal is worded.
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

TOP = ["--help"], ["-h"]
DOWNSTREAM = (
    ["downstream", "--help"],
    ["downstream", "-h"],
    ["downstream", "pricing", "--help"],
    ["downstream", "--file", "app.py", "-h"],
    ["downstream", "--working-tree", "--since", "HEAD~1", "--help"],
)
DEPLOY = ["deploy", "--help"], ["deploy", "-h"]
FORMS = (
    [(args, "poisson-graph") for args in TOP]
    + [(args, "poisson-graph downstream") for args in DOWNSTREAM]
    + [(args, "poisson-graph deploy") for args in DEPLOY]
)


def ids(form: tuple[list[str], str]) -> str:
    return " ".join(form[0])


@pytest.mark.parametrize("form", FORMS, ids=ids)
def test_help_writes_the_command_s_usage_on_standard_output_nothing_on_standard_error_and_returns_0(
    form: tuple[list[str], str], capsys: pytest.CaptureFixture[str]
) -> None:
    args, command = form
    cli = importlib.import_module("poisson_graph.cli")
    capsys.readouterr()
    code = cli.main(list(args))
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert captured.out.endswith("\n")
    first = captured.out.splitlines()[0]
    assert re.match(rf"usage: {re.escape(command)}(\s|$)", first), first
    if command == "poisson-graph":
        assert not first.startswith(
            ("usage: poisson-graph deploy", "usage: poisson-graph downstream")
        )


def words(text: str) -> set[str]:
    return set(re.findall(r"(?<![\w-])(?:--)?[a-z][a-z-]*", text))


@pytest.mark.parametrize("args", TOP, ids=" ".join)
def test_the_top_level_usage_names_both_subcommands_and_version(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    cli = importlib.import_module("poisson_graph.cli")
    capsys.readouterr()
    assert cli.main(list(args)) == 0
    named = words(capsys.readouterr().out)
    assert {"deploy", "downstream", "--version"} <= named


PROBE = (
    "import contextlib, io, json, sys\n"
    "from poisson_graph.cli import main\n"
    "out, err = io.StringIO(), io.StringIO()\n"
    "escaped = False\n"
    "try:\n"
    "    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):\n"
    "        code = main(sys.argv[1:])\n"
    "except SystemExit as stop:\n"
    "    code, escaped = stop.code, True\n"
    "loaded = sorted(m for m in sys.modules if m.startswith('poisson_graph.downstream'))\n"
    "sys.__stdout__.write(json.dumps({'code': code, 'escaped': escaped, 'out': out.getvalue(), 'err': err.getvalue(), 'loaded': loaded}))\n"
)


def probe(args: list[str], cwd: Path) -> dict[str, object]:
    done = subprocess.run(
        [sys.executable, "-c", PROBE, *args], cwd=cwd, capture_output=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr.decode()[-300:]
    result: dict[str, object] = json.loads(done.stdout.decode())
    return result


@pytest.mark.parametrize("args", [*TOP, *DEPLOY], ids=" ".join)
def test_top_level_and_deploy_help_answer_in_a_fresh_interpreter_without_loading_the_downstream_package(
    args: list[str], tmp_path: Path
) -> None:
    result = probe(list(args), tmp_path)
    assert result["escaped"] is False, "SystemExit left poisson_graph.cli.main"
    assert (
        result["code"] == 0
        and result["err"] == ""
        and str(result["out"]).startswith("usage: poisson-graph")
    )
    assert result["loaded"] == [], "help loaded the downstream package"
