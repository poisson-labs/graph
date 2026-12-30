"""Shared by `tests/test_cli2_*.py`, the tests of the `poisson-graph` command's exit codes, its
lines on standard error, its help and the two documents `--json` prints.

How a test runs the command:

- `main(capsys, ...)` calls `poisson_graph.cli.main` in this process.
- `process(...)` starts a fresh interpreter, by `python -m poisson_graph` or by the
  `poisson-graph` script of this environment, with a clean environment of its own.
- `interrupt(...)` starts one, waits until it is inside a wait a stand-in makes, and sends it a
  real SIGINT.

The stand-ins never change Graph: a `git` first on `PATH` that sleeps, a listener on this machine
that takes a request and never answers, and a `sitecustomize` module on `PYTHONPATH` that pauses
or breaks one thing by name (`SABOTAGE`).

`check_document` holds every command document to its shape: one strict JSON line, its first four
keys, the verdict from the verb's closed list, the keys that go with the verdict, the sentence's
template, and the words standard error holds for the same run.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import sysconfig
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import pytest

ROOT = Path(__file__).resolve().parent.parent
NAME = "poisson-graph"
VERBS = ("deploy", "downstream")
SCHEMAS = {"deploy": "poisson-graph.deploy/1", "downstream": "poisson-graph.downstream/1"}
VERDICTS = {
    "deploy": ("reported", "nothing changed", "not delivered", "refused", "stopped", "failed"),
    "downstream": ("answered", "no match", "refused", "stopped", "failed"),
}
#: The exit code each verdict goes with.
EXIT_OF = {
    "reported": 0,
    "nothing changed": 0,
    "answered": 0,
    "no match": 0,
    "refused": 1,
    "not delivered": 3,
    "failed": 3,
    "stopped": 130,
}
CODES = {0, 1, 2, 3, 130}
HELP_COMMANDS = (
    "poisson-graph --help",
    "poisson-graph deploy --help",
    "poisson-graph downstream --help",
)
SUBCOMMANDS = ["error: the subcommands are deploy and downstream", "  next: poisson-graph --help"]
NOT_UTF8 = ["error: an argument is not UTF-8 text", "  next: poisson-graph --help"]
OUT_FAILED = "error: the report could not be written to the file --out names"
TO_FAILED = "error: the report could not be delivered to the URL --to names"
NO_SECRET = "the variable --secret-env names is unset or empty"
NOTHING_CHANGED = (
    "note: --before and --commit are the same commit: nothing changed, so nothing is reported"
)
STDOUT_GONE = "error: standard output could not be written"
STOPPED_NOTHING_REPORTED = "interrupted: nothing was reported"
STOPPED_NOTHING_WRITTEN = "interrupted: nothing was written"
STOPPED_AFTER_RECORD = "interrupted: the report was made; delivery did not finish"
UNEXPECTED = "error: an unexpected failure inside poisson-graph ({}); run it again with --debug to print the traceback"
FAILED_SENTENCE = "an unexpected failure inside poisson-graph ({})"
NOT_DELIVERED = {
    (False, None): "the report was made and could not be delivered to the file",
    (False, True): "the report was made and could not be delivered to the file",
    (None, False): "the report was made and could not be delivered to the URL",
    (True, False): "the report was made and could not be delivered to the URL",
    (False, False): "the report was made and could not be delivered to the file and the URL",
}
#: A word in an exception's message, which no line and no document may repeat.
MARK = "MARKED-FAILURE-91c7"
A, B = "a" * 40, "b" * 40
AT = "2026-11-12T14:05:00Z"
DEPLOY = ("deploy", "--service", "pricing", "--environment", "production", "--at", AT)
SECRET_ENV = "POISSON_TEST_PUSH_SECRET"
SECRET = "push-secret-for-the-tests"
LONE = "\udcff"


def cli() -> Any:
    return importlib.import_module("poisson_graph.cli")


def documents() -> Any:
    """The private module that holds the command documents' names."""
    return importlib.import_module("poisson_graph._cli_document")


# --- running the command --------------------------------------------------------------------------


class Ran(NamedTuple):
    code: int
    out: str
    err: str


def main(capsys: pytest.CaptureFixture[str], *args: Any) -> Ran:
    """`poisson_graph.cli.main` with the words, in this process."""
    capsys.readouterr()
    code = cli().main([a if isinstance(a, str) else str(a) for a in args])
    captured = capsys.readouterr()
    return Ran(code, captured.out, captured.err)


def script() -> Path:
    found = Path(sysconfig.get_path("scripts")) / NAME
    assert found.is_file(), f"there is no {NAME} script in {found.parent}"
    return found


LAUNCHERS = {
    "python -m": lambda: [sys.executable, "-m", "poisson_graph"],
    "script": lambda: [str(script())],
}


def clean_environment(**extra: str) -> dict[str, str]:
    """What a command started by these tests runs under: the search path, a home that is not this
    user's, no git configuration of this machine's, no Python setting, and what the test adds."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.devnull,
        "LC_ALL": "C",
        "NO_COLOR": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    env.update(extra)
    return env


def process(
    args: Sequence[Any],
    cwd: Path,
    *,
    env: Mapping[str, str] | None = None,
    launcher: str = "python -m",
    timeout: float = 120,
) -> Ran:
    """The command in a fresh interpreter. A word given as bytes reaches it as those bytes."""
    words = [a if isinstance(a, (str, bytes)) else str(a) for a in args]
    full = clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **dict(env or {}))
    done = subprocess.run(
        [*LAUNCHERS[launcher](), *words],
        cwd=cwd,
        env=full,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    return Ran(
        done.returncode,
        done.stdout.decode("utf-8", "surrogateescape"),
        done.stderr.decode("utf-8", "surrogateescape"),
    )


def both(args: Sequence[Any], cwd: Path, *, env: Mapping[str, str] | None = None) -> Ran:
    """The same words by `python -m poisson_graph` and by the script: one answer, or the test fails."""
    by_module = process(args, cwd, env=env, launcher="python -m")
    by_script = process(args, cwd, env=env, launcher="script")
    assert by_module.code == by_script.code, (
        f"exit {by_module.code} from python -m, {by_script.code} from the script; python -m said {by_module.err[-300:]!r}"
    )
    assert by_module.err == by_script.err, (
        f"standard error differs: {by_module.err[-300:]!r} and {by_script.err[-300:]!r}"
    )
    assert by_module.out == by_script.out, "standard output differs"
    return by_module


def with_json(args: Sequence[Any]) -> list[Any]:
    """The words with `--json` added right after the verb."""
    words = list(args)
    assert words and words[0] in VERBS, words
    return [words[0], "--json", *words[1:]]


# --- standard error --------------------------------------------------------------------------------


SHAPES = (
    re.compile(r"^error: \S.*$"),
    re.compile(r"^  next: \S.*$"),
    re.compile(r"^note: \S.*$"),
    re.compile(r"^stopped  interrupted: \S.*$"),
)


def lines(err: str) -> list[str]:
    assert err == "" or err.endswith("\n"), (
        f"standard error does not end with a newline: {err[-120:]!r}"
    )
    return err.splitlines()


def check_lines(err: str) -> list[str]:
    """Every line is an `error:`, a `  next:`, a `note:` or the `stopped` line, and none begins
    `poisson-graph`; a `next:` line is one of the three help commands."""
    got = lines(err)
    for line in got:
        assert any(shape.match(line) for shape in SHAPES), (
            f"a line on standard error is none of the four shapes: {line!r}"
        )
        assert not line.startswith("poisson-graph"), line
        assert "Traceback" not in line
        if line.startswith("  next: "):
            assert line[len("  next: ") :] in HELP_COMMANDS, (
                f"a next: line that is no help command: {line!r}"
            )
    return got


def nexts(err: str) -> list[str]:
    return [line[len("  next: ") :] for line in err.splitlines() if line.startswith("  next: ")]


def said(err: str, prefix: str) -> list[str]:
    return [line[len(prefix) :] for line in err.splitlines() if line.startswith(prefix)]


# --- the command documents --------------------------------------------------------------------------


def _no_constant(name: str) -> Any:
    raise AssertionError(f"the document holds {name}, which strict JSON does not have")


def strict(text: str) -> dict[str, Any]:
    """The text as one strict JSON object: ASCII, no `NaN` or `Infinity`, no lone-surrogate escape,
    `", "` and `": "` as its separators (so writing it again that way gives the same text)."""
    assert text.isascii(), "the document is not ASCII"
    assert not re.search(r"\\u[dD][89a-fA-F][0-9a-fA-F]{2}", text), (
        "the document holds a surrogate escape"
    )
    value = json.loads(text, parse_constant=_no_constant)
    assert isinstance(value, dict)
    again = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(", ", ": "))
    assert again == text, "the document is not written with ', ' and ': ' as its separators"
    return value


def one_document(out: str) -> tuple[dict[str, Any], str]:
    """Standard output as exactly one line that is one document: the object, and its text."""
    assert out.endswith("\n") and out.count("\n") == 1, (
        f"standard output is not exactly one line: {out[:200]!r}"
    )
    return strict(out[:-1]), out[:-1]


def inner(text: str, key: str) -> str:
    """The record's or the envelope's own text: what stands between `"<key>": ` and the final `}`."""
    opening = f', "{key}": '
    assert opening in text and text.endswith("}"), f"the document has no {key!r} member"
    return text[text.index(opening) + len(opening) : -1]


def keys_for(verb: str, verdict: str, made: bool) -> list[str]:
    head = ["schema", "verdict", "sentence", "next"]
    if verb == "deploy":
        if verdict == "refused":
            return [*head, "reason"]
        if verdict in ("reported", "not delivered") or (verdict in ("stopped", "failed") and made):
            return [*head, "delivered", "record"]
        return head
    if verdict == "refused":
        return [*head, "class", "reason"]
    if verdict in ("answered", "no match"):
        return [*head, "answer"]
    return head


def check_document(verb: str, ran: Ran) -> dict[str, Any]:
    """One run under `--json` that printed a document: its shape, and that it agrees with the exit
    code and with standard error. Gives the document."""
    got, text = one_document(ran.out)
    assert list(got)[:4] == ["schema", "verdict", "sentence", "next"], list(got)
    assert got["schema"] == SCHEMAS[verb]
    verdict = got["verdict"]
    assert verdict in VERDICTS[verb], f"{verdict!r} is not in {verb}'s list"
    assert EXIT_OF[verdict] == ran.code, f"verdict {verdict!r} with exit {ran.code}"
    assert list(got) == keys_for(verb, verdict, "record" in got), (
        f"the keys of a {verdict!r} document: {list(got)}"
    )
    assert "id" not in got
    sentence = got["sentence"]
    assert isinstance(sentence, str) and sentence and "\n" not in sentence
    assert got["next"] == nexts(ran.err), "next is not the commands of standard error's next: lines"
    assert all(command in HELP_COMMANDS for command in got["next"])
    if verdict == "refused":
        assert said(ran.err, "error: ") == [sentence], (
            "a refusal's sentence is the error line's words"
        )
    elif verdict == "stopped":
        assert said(ran.err, "stopped  ") == [sentence], (
            "a stop's sentence is the stopped line's words"
        )
    elif verdict == "failed":
        found = re.fullmatch(
            r"an unexpected failure inside poisson-graph \(([A-Za-z_][A-Za-z0-9_]*)\)", sentence
        )
        assert found, sentence
        assert ran.err.splitlines()[0] == UNEXPECTED.format(found.group(1))
    if verb == "deploy":
        _check_deploy(got, text)
    else:
        _check_downstream(got, text)
    return got


def _check_deploy(got: dict[str, Any], text: str) -> None:
    verdict, sentence = got["verdict"], got["sentence"]
    if "record" in got:
        record = got["record"]
        assert (
            record == json.loads(inner(text, "record")) and record["schema"] == "poisson.change/1"
        )
        delivered = got["delivered"]
        assert list(delivered) == ["out", "to"] and all(
            v in (True, False, None) for v in delivered.values()
        )
        if verdict == "reported":
            assert (
                sentence
                == f"one code deploy of {record['service']} to {record['environment']} at {record['after'][:12]}"
            )
            assert False not in delivered.values()
        elif verdict == "not delivered":
            assert sentence == NOT_DELIVERED[(delivered["out"], delivered["to"])]
        elif verdict == "stopped":
            assert sentence == STOPPED_AFTER_RECORD
    elif verdict == "stopped":
        assert sentence == STOPPED_NOTHING_REPORTED
    if verdict == "nothing changed":
        assert sentence == "--before and --commit are the same commit, so nothing is reported"
    if verdict == "refused":
        assert got["reason"] in ("unresolved", "no_secret")


def _check_downstream(got: dict[str, Any], text: str) -> None:
    verdict, sentence = got["verdict"], got["sentence"]
    if "answer" in got:
        answer = got["answer"]
        assert (
            answer == json.loads(inner(text, "answer"))
            and answer["schema"] == "poisson.downstream/1"
        )
        if verdict == "answered":
            scenarios = answer["counts"]["scenarios"]
            if answer["walk"]["connected"] or not scenarios["total"]:
                assert sentence == documents().downstream_sentence(
                    answer["counts"]["changed"],
                    scenarios["reached"],
                    scenarios["total"],
                    scenarios["unknown"],
                )
            else:
                noun = "node" if answer["counts"]["changed"] == 1 else "nodes"
                changed = f"{answer['counts']['changed']:,} changed {noun}"
                assert sentence == f"{changed}; no scenario was looked at"
        else:
            assert sentence == "the name matches no node on the map"
    if verdict == "stopped":
        assert sentence == STOPPED_NOTHING_WRITTEN
    if verdict == "refused":
        assert got["class"] in (
            "SetupError",
            "RepoError",
            "LayerError",
            "InvalidMap",
            "NewerFormat",
        )
        assert got["reason"] is None or isinstance(got["reason"], str)


def walk_keys(value: Any) -> set[str]:
    """Every key at any depth of a JSON value."""
    if isinstance(value, dict):
        return set(value).union(*(walk_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(walk_keys(v) for v in value))
    return set()


# --- stand-ins --------------------------------------------------------------------------------------

READY = "GRAPH_TEST_READY"
SABOTAGE = "GRAPH_TEST_SABOTAGE"
WATCH = "GRAPH_TEST_WATCH"

SLOW_GIT = f"""#!/bin/sh
echo $$ > "${READY}.tmp" && mv "${READY}.tmp" "${READY}"
exec sleep 60
"""

NO_GIT = """#!/bin/sh
exit 127
"""

SITECUSTOMIZE = f"""import os, sys, time

_WHAT = os.environ.get("{SABOTAGE}", "")
_WATCH = os.environ.get("{WATCH}", "")
_MARK = "{MARK}"


def _ready():
    ready = os.environ["{READY}"]
    with open(ready + ".tmp", "w") as handle:
        handle.write(str(os.getpid()))
    os.replace(ready + ".tmp", ready)


class _Packages:
    # The first import of one of Graph's command packages is paused or made to raise.
    def find_spec(self, name, path=None, target=None):
        if name in ("poisson_graph.git", "poisson_graph.downstream"):
            if _WHAT == "slow-import":
                _ready()
                time.sleep(60)
            if _WHAT == "broken-import":
                raise RuntimeError(_MARK)
        return None


def _raise(*args, **kwargs):
    raise RuntimeError(_MARK)


if _WHAT in ("slow-import", "broken-import"):
    sys.meta_path.insert(0, _Packages())
if _WHAT == "broken-git":
    import subprocess
    subprocess.Popen.__init__ = _raise
if _WHAT == "broken-hmac":
    import hmac
    hmac.new = _raise
    hmac.digest = _raise
    hmac.HMAC.__init__ = _raise
if _WHAT == "broken-toml":
    import tomllib
    tomllib.loads = _raise
    tomllib.load = _raise
if _WHAT == "ready-on-open":
    # The moment the process opens the file named, the test is told: an open that then waits
    # (a pipe with no reader) is a wait the test can interrupt.
    def _opened(event, args):
        if event == "open" and args and args[0] == os.environ["{READY}_ON"]:
            _ready()

    sys.addaudithook(_opened)
if _WATCH:
    _log = os.open(_WATCH, os.O_WRONLY | os.O_APPEND)
    _WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    _CHANGES = ("os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.symlink", "os.link", "os.truncate", "os.chmod", "os.utime", "shutil.", "tempfile.")

    def _seen(event, args):
        if event == "open":
            path, mode, flags = (list(args) + [None, None, None])[:3]
            writes = (isinstance(mode, str) and any(letter in mode for letter in "wax+")) or (isinstance(flags, int) and flags & _WRITES)
            if not writes or path == os.devnull:
                return
        elif not (event.startswith("socket.") or event.startswith(_CHANGES)):
            return
        elif event in ("socket.__new__", "socket.gethostname"):
            return
        os.write(_log, (event + " " + repr(args)[:300] + "\\n").encode("utf-8", "backslashreplace"))

    sys.addaudithook(_seen)
"""


def sabotage(tmp_path: Path, what: str, env: dict[str, str]) -> dict[str, str]:
    """Add to an environment the `sitecustomize` module that pauses or breaks one thing: the first
    import of a command package (`slow-import`, `broken-import`), every start of a program
    (`broken-git`), every HMAC (`broken-hmac`) or every read of TOML (`broken-toml`)."""
    folder = tmp_path / "sabotage"
    folder.mkdir(exist_ok=True)
    (folder / "sitecustomize.py").write_text(SITECUSTOMIZE)
    env.update({"PYTHONPATH": str(folder), SABOTAGE: what})
    return env


def watch(tmp_path: Path, log: Path, env: dict[str, str]) -> dict[str, str]:
    """Add to an environment the `sitecustomize` module with an audit hook that writes to `log`
    every file the process opens for writing, every folder or file it makes, renames or removes,
    and every socket call it makes."""
    folder = tmp_path / "sabotage"
    folder.mkdir(exist_ok=True)
    (folder / "sitecustomize.py").write_text(SITECUSTOMIZE)
    env.update({"PYTHONPATH": str(folder), WATCH: str(log), "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def stand_in_git(tmp_path: Path, env: dict[str, str], text: str = SLOW_GIT) -> dict[str, str]:
    """Put a stand-in `git` first on the environment's `PATH`."""
    folder = tmp_path / "stand-in-bin"
    folder.mkdir(exist_ok=True)
    git = folder / "git"
    git.write_text(text)
    git.chmod(0o755)
    env["PATH"] = f"{folder}{os.pathsep}{env.get('PATH', os.environ.get('PATH', ''))}"
    return env


def no_git_path(tmp_path: Path) -> str:
    """A `PATH` that holds no `git` at all."""
    folder = tmp_path / "empty-bin"
    folder.mkdir(exist_ok=True)
    return str(folder)


class Hanging:
    """A listener on this machine only (127.0.0.1) that takes one request whole, writes the file
    the test waits for, and never answers."""

    def __init__(self, ready: Path) -> None:
        self.ready = ready
        self.bodies: list[bytes] = []
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.server.settimeout(60)
        self.url = f"http://127.0.0.1:{self.server.getsockname()[1]}/deploys"
        self.released = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        try:
            connection, _ = self.server.accept()
        except OSError:
            return
        with connection:
            connection.settimeout(30)
            data = b""
            try:
                while b"\r\n\r\n" not in data:
                    data += connection.recv(65536)
                head, _, body = data.partition(b"\r\n\r\n")
                length = int(re.search(rb"(?i)content-length: *(\d+)", head).group(1))  # type: ignore[union-attr]
                while len(body) < length:
                    body += connection.recv(65536)
                self.bodies.append(body)
            except OSError:
                return
            self.ready.with_suffix(".tmp").write_text("0")
            os.replace(self.ready.with_suffix(".tmp"), self.ready)
            self.released.wait(60)

    def __enter__(self) -> Hanging:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.released.set()
        self.server.close()
        self.thread.join(timeout=10)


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
    args: Sequence[Any],
    cwd: Path,
    env: Mapping[str, str],
    ready: Path,
    *,
    launcher: str = "python -m",
) -> Ran:
    """Start the command, wait until it is inside its wait (the file `ready` is there), send it a
    real SIGINT, and collect it."""
    full = clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **{READY: str(ready)})
    full.update(env)
    command = [*LAUNCHERS[launcher](), *[str(a) for a in args]]
    started = subprocess.Popen(
        command,
        cwd=cwd,
        env=full,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 60
        while not ready.exists():
            if started.poll() is not None:
                out, err = started.communicate()
                raise AssertionError(
                    f"the command ended (exit {started.returncode}) before it reached the wait; standard error: {err.decode()[-400:]!r}"
                )
            if time.monotonic() > deadline:
                raise AssertionError("the command never reached the wait")
            time.sleep(0.05)
        os.kill(started.pid, signal.SIGINT)
        out, err = started.communicate(timeout=30)
        return Ran(
            started.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
        )
    finally:
        if started.poll() is None:
            started.kill()
            started.communicate()
        _end_own_sleeper(ready)


def reader_gone(
    args: Sequence[Any],
    cwd: Path,
    *,
    env: Mapping[str, str] | None = None,
    launcher: str = "python -m",
) -> tuple[int, str]:
    """The command with a standard output whose reader has gone away before anything is written:
    the exit code and standard error."""
    full = clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **dict(env or {}))
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        started = subprocess.Popen(
            [*LAUNCHERS[launcher](), *[str(a) for a in args]],
            cwd=cwd,
            env=full,
            stdin=subprocess.DEVNULL,
            stdout=write_end,
            stderr=subprocess.PIPE,
        )
    finally:
        os.close(write_end)
    _, err = started.communicate(timeout=120)
    return started.returncode, err.decode("utf-8", "replace")


def closed_output(
    args: Sequence[Any], cwd: Path, *, env: Mapping[str, str] | None = None
) -> tuple[int, str]:
    """The command started with its standard output closed: the exit code and standard error."""
    full = clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **dict(env or {}))
    command = [
        "/bin/sh",
        "-c",
        'exec "$@" >&-',
        "sh",
        sys.executable,
        "-m",
        "poisson_graph",
        *[str(a) for a in args],
    ]
    done = subprocess.run(
        command,
        cwd=cwd,
        env=full,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=120,
        check=False,
    )
    return done.returncode, done.stderr.decode("utf-8", "replace")
