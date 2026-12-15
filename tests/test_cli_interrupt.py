"""Ctrl-C ends the `poisson-graph` command with exit 130, one plain line and no traceback.

The command runs in its own process, by the script from this environment and by
`python -m poisson_graph`, and is sent a real SIGINT while it waits: in the dispatcher (while it
loads a subcommand's package), in `deploy` (while git answers) and in `downstream` (while git
answers). The test waits until the process is inside that wait before it sends the signal. The
process then exits with status 130 (not killed by the signal), writes nothing more to standard
output, and writes exactly one line to standard error in the command's own style
(`stopped  interrupted: ...`), with no
traceback.

The waits are made by two stand-ins, never by changing Graph: a `git` first on `PATH` that writes
its process id to a file and sleeps, and, for the dispatcher, a `sitecustomize` module on
`PYTHONPATH` that pauses the import of `poisson_graph.git` after writing the same file.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import pytest

from tests.support.dwn1_kit import build as b

NAME = "poisson-graph"
STYLE = re.compile(r"^stopped  interrupted: \S[^\n]*\n$")
READY = "GRAPH_TEST_READY"

SLOW_GIT = f"""#!/bin/sh
echo $$ > "${READY}.tmp" && mv "${READY}.tmp" "${READY}"
exec sleep 60
"""

SLOW_IMPORT = f"""import os, sys, time


class _SlowGraphGit:
    def find_spec(self, name, path=None, target=None):
        if name == "poisson_graph.git":
            ready = os.environ["{READY}"]
            with open(ready + ".tmp", "w") as handle:
                handle.write(str(os.getpid()))
            os.replace(ready + ".tmp", ready)
            time.sleep(60)
        return None


sys.meta_path.insert(0, _SlowGraphGit())
"""


def script() -> Path:
    found = Path(sysconfig.get_path("scripts")) / NAME
    assert found.is_file(), f"there is no {NAME} script in {found.parent}"
    return found


LAUNCHERS = {
    "script": lambda: [str(script())],
    "python -m": lambda: [sys.executable, "-m", "poisson_graph"],
}


def base_environment(ready: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update({"NO_COLOR": "1", READY: str(ready)})
    return env


def slow_git(tmp_path: Path, env: dict[str, str]) -> None:
    folder = tmp_path / "slow-bin"
    folder.mkdir()
    git = folder / "git"
    git.write_text(SLOW_GIT)
    git.chmod(0o755)
    env["PATH"] = f"{folder}{os.pathsep}{env.get('PATH', '')}"


def slow_import(tmp_path: Path, env: dict[str, str]) -> None:
    folder = tmp_path / "slow-import"
    folder.mkdir()
    (folder / "sitecustomize.py").write_text(SLOW_IMPORT)
    env["PYTHONPATH"] = str(folder)


def _end_own_sleeper(ready: Path) -> None:
    """The stand-in git, if it outlived the command: ended by its own process id, only if that
    process is still the `sleep` it became."""
    try:
        pid = int(ready.read_text().strip())
    except (OSError, ValueError):
        return
    if pid == 0:
        return
    seen = subprocess.run(
        ["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, check=False
    )
    if seen.stdout.strip().endswith("sleep"):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def interrupt(
    command: list[str], cwd: Path, env: dict[str, str], ready: Path
) -> tuple[int, bytes, bytes]:
    """Start the command, wait until it is inside its wait, send it SIGINT, and collect it."""
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 60
        while not ready.exists():
            if process.poll() is not None:
                out, err = process.communicate()
                raise AssertionError(
                    f"the command ended (exit {process.returncode}) before it reached the wait; "
                    f"standard error: {err.decode()[-400:]!r}"
                )
            if time.monotonic() > deadline:
                raise AssertionError("the command never reached the wait")
            time.sleep(0.05)
        os.kill(process.pid, signal.SIGINT)
        out, err = process.communicate(timeout=30)
        return process.returncode, out, err
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
        _end_own_sleeper(ready)


def check_stopped(code: int, out: bytes, err: bytes) -> None:
    text = err.decode("utf-8", "replace")
    assert "Traceback" not in text and "KeyboardInterrupt" not in text, (
        f"a traceback on standard error: {text[-600:]!r}"
    )
    assert code == 130, (
        f"exit {code}, not 130 (a negative status is death by the signal); standard error: {text[-300:]!r}"
    )
    assert out == b"", f"standard output got {out[:200]!r}"
    assert STYLE.match(text), f"not one plain line in the command's style: {text!r}"


@pytest.mark.parametrize("launcher", list(LAUNCHERS))
def test_ctrl_c_in_the_dispatcher_exits_130_with_one_plain_line_and_no_traceback(
    launcher: str, tmp_path: Path
) -> None:
    ready = tmp_path / "ready"
    env = base_environment(ready)
    slow_import(tmp_path, env)
    check_stopped(*interrupt([*LAUNCHERS[launcher](), "no-such-subcommand"], tmp_path, env, ready))


@pytest.mark.parametrize("launcher", list(LAUNCHERS))
def test_ctrl_c_in_deploy_exits_130_with_one_plain_line_and_no_traceback(
    launcher: str, tmp_path: Path
) -> None:
    ready = tmp_path / "ready"
    env = base_environment(ready)
    slow_git(tmp_path, env)
    work = tmp_path / "work"
    work.mkdir()
    command = [
        *LAUNCHERS[launcher](),
        "deploy",
        "--service",
        "pricing",
        "--environment",
        "production",
    ]
    check_stopped(*interrupt(command, work, env, ready))


@pytest.mark.parametrize("launcher", list(LAUNCHERS))
def test_ctrl_c_in_downstream_exits_130_with_one_plain_line_and_no_traceback(
    launcher: str, tmp_path: Path
) -> None:
    ready = tmp_path / "ready"
    env = base_environment(ready)
    slow_git(tmp_path, env)
    _, repos = b.demo_checkouts(tmp_path / "demo")
    command = [*LAUNCHERS[launcher](), "downstream", "--working-tree", "--here", "cs-agents"]
    check_stopped(*interrupt(command, repos["cs-agents"], env, ready))
