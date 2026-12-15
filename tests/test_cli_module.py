"""`python -m poisson_graph` is the `poisson-graph` command.

Given the same words in the same folder, `python -m poisson_graph` and the `poisson-graph` script
from this environment write the same standard output and standard error and end with the same
exit code: help, the version, a first word that is no subcommand, no words at all, and real
`downstream` and `deploy` calls. Running the package loads only what the script loads: its help
and `deploy`'s never load the downstream package. `import poisson_graph` still loads neither
subcommand package, the command module nor the package's `__main__`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from tests.support.dwn1_kit import build as b

NAME = "poisson-graph"


def script() -> Path:
    found = Path(sysconfig.get_path("scripts")) / NAME
    assert found.is_file(), f"there is no {NAME} script in {found.parent}"
    return found


def environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["NO_COLOR"] = "1"
    return env


def both(
    args: list[str], cwd: Path
) -> tuple[subprocess.CompletedProcess[bytes], subprocess.CompletedProcess[bytes]]:
    """The same words run by the script and by `python -m poisson_graph`, in the same folder."""
    runs = []
    for launcher in ([str(script())], [sys.executable, "-m", "poisson_graph"]):
        runs.append(
            subprocess.run(
                [*launcher, *args],
                cwd=cwd,
                env=environment(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=120,
                check=False,
            )
        )
    return runs[0], runs[1]


def same(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    by_script, by_module = both(args, cwd)
    assert by_module.returncode == by_script.returncode, (
        f"exit {by_module.returncode} from python -m, {by_script.returncode} from the script; "
        f"python -m said {by_module.stderr.decode()[-300:]!r}"
    )
    assert by_module.stderr == by_script.stderr, (
        f"standard error differs: {by_module.stderr.decode()[-300:]!r}"
    )
    assert by_module.stdout == by_script.stdout, "standard output differs"
    return by_script


@pytest.mark.parametrize(
    "args, code",
    [
        (["--version"], 0),
        (["--help"], 0),
        (["-h"], 0),
        (["no-such-subcommand"], 2),
        ([], 2),
        (["deploy", "--help"], 0),
        (["deploy", "--service", "pricing"], 2),
        (["downstream", "--help"], 0),
    ],
    ids=lambda v: " ".join(v) if isinstance(v, list) else str(v),
)
def test_python_m_poisson_graph_prints_and_exits_as_the_script_does(
    args: list[str], code: int, tmp_path: Path
) -> None:
    done = same(args, tmp_path)
    assert done.returncode == code


@pytest.mark.parametrize(
    "args, code",
    [
        (["pricing"], 0),
        (["no_such_node"], 0),
        (["pricing", "--setup", "missing.toml"], 1),
        (["pricing", "--setup"], 2),
    ],
    ids=lambda v: " ".join(v) if isinstance(v, list) else str(v),
)
def test_python_m_poisson_graph_answers_a_downstream_ask_as_the_script_does(
    args: list[str], code: int, tmp_path: Path
) -> None:
    _, repos = b.demo_checkouts(tmp_path)
    done = same(["downstream", *args], repos["cs-agents"])
    assert done.returncode == code
    if code == 0:
        document = json.loads(done.stdout.decode())
        assert document["schema"] == "poisson.downstream/1"


PROBE = (
    "import contextlib, io, json, runpy, sys\n"
    "sys.argv = ['poisson_graph', *sys.argv[1:]]\n"
    "out, err = io.StringIO(), io.StringIO()\n"
    "code = None\n"
    "try:\n"
    "    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):\n"
    "        runpy.run_module('poisson_graph', run_name='__main__', alter_sys=True)\n"
    "except SystemExit as stop:\n"
    "    code = stop.code\n"
    "loaded = sorted(m for m in sys.modules if m.startswith('poisson_graph.downstream'))\n"
    "sys.__stdout__.write(json.dumps({'code': code, 'out': out.getvalue(), 'loaded': loaded}))\n"
)


@pytest.mark.parametrize("args", [["--help"], ["--version"], ["deploy", "--help"]], ids=" ".join)
def test_running_the_package_loads_no_downstream_package_for_help_version_or_deploy(
    args: list[str], tmp_path: Path
) -> None:
    done = subprocess.run(
        [sys.executable, "-c", PROBE, *args],
        cwd=tmp_path,
        env=environment(),
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()[-400:]
    result = json.loads(done.stdout.decode())
    assert result["code"] in (0, None) and NAME in result["out"], result
    assert result["loaded"] == [], f"running the package loaded {result['loaded']}"


def test_import_poisson_graph_loads_no_subcommand_package_no_command_module_and_no_main(
    tmp_path: Path,
) -> None:
    probe = "import json, sys, poisson_graph; print(json.dumps(sorted(sys.modules)))"
    done = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=environment(),
        capture_output=True,
        timeout=120,
        check=True,
    )
    loaded = json.loads(done.stdout.decode())
    unwanted = (
        "poisson_graph.git",
        "poisson_graph.downstream",
        "poisson_graph.cli",
        "poisson_graph.__main__",
    )
    assert [m for m in loaded if m.startswith(unwanted)] == []
