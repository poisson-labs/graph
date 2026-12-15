"""`poisson-graph --version`: the distribution's name and its installed version on the first line.

The command is run the way a program that checks installed tools runs it: the console script
from this environment's script folder, as an argument list with no shell, standard input closed,
only a few environment variables passed, and ten seconds to answer.
"""

from __future__ import annotations

import os
import subprocess
import sys
import sysconfig
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "poisson-graph"
#: The version this tree declares; the installed package's metadata carries the same.
PROJECT_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def script() -> Path:
    found = Path(sysconfig.get_path("scripts")) / NAME
    assert found.is_file(), f"there is no {NAME} script in {found.parent}"
    return found


def environment() -> dict[str, str]:
    passed = {
        k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL") if k in os.environ
    }
    return {**passed, "NO_COLOR": "1"}


def run_version() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(script()), "--version"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=environment(),
        timeout=10,
        check=False,
    )


def test_cli_version_prints_the_distribution_name_and_its_version_on_the_first_line() -> None:
    done = run_version()
    lines = done.stdout.splitlines()
    assert lines, f"nothing on standard output; standard error: {done.stderr!r}"
    assert lines[0] == f"{NAME} {PROJECT_VERSION}"


def test_cli_version_exits_0() -> None:
    done = run_version()
    assert done.returncode == 0, done.stderr


PROBE = """
import sys
sys.path.insert(0, {folder!r})
from poisson_graph.cli import main
sys.exit(main(["--version"]))
"""


def test_cli_version_reads_the_version_from_the_installed_package_s_metadata(
    tmp_path: Path,
) -> None:
    # The metadata of a distribution of the same name, placed first on the search path, records a
    # version no file of the package holds: the line must carry that version.
    info = tmp_path / "poisson_graph-9.8.7.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: poisson-graph\nVersion: 9.8.7\n")
    done = subprocess.run(
        [sys.executable, "-I", "-c", PROBE.format(folder=str(tmp_path))],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.stdout.splitlines()[:1] == [f"{NAME} 9.8.7"], done.stderr
