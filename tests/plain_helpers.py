"""Shared by the tests of what `poisson-graph downstream` prints at a terminal.

Two ways a test stands at a terminal:

- `at_terminal(...)` runs the command in this process with `sys.stdout` replaced by a text stream
  that says it is a terminal and has no descriptor, so its width cannot be read and is 80. It
  works on every platform.
- `on_pty(...)` starts the command as a child whose standard output is a real pseudo-terminal of a
  given width. macOS and Linux only: a file that uses it sets `__test__` so that nothing in it is
  collected elsewhere.

Two kinds of answer: a *walked* one is what `downstream()` returns for files on disk; a *made* one
is a walked answer with parts replaced (`remade`), for a shape no fixture reaches. Both are given
straight to `plain`, which reads the answer and nothing else.

`page(text)` reads printed lines back: the verdict line, and each label with what stands under it.
With no width nothing is wrapped, so there each line is one sentence.
"""

from __future__ import annotations

import dataclasses
import importlib
import io
import os
import re
import struct
import subprocess
import sys
import threading
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from tests import cli2_helpers as c
from tests.support import plain_reference as want
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

ROOT = Path(__file__).resolve().parent.parent
HELP_LINE = "  next: poisson-graph downstream --help"
NAME_NOTE = "note: the name matches no node on the map; the nearest names are in the answer, under walk.not_on_map"
FILES_NOTE = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced"
#: Wider than any answer: nothing is wrapped, so each sentence is one line.
UNWRAPPED = 1_000_000
AT = datetime(2026, 12, 1, tzinfo=UTC)


def plain(answer: Any, width: int = UNWRAPPED) -> str:
    """The package's own lines for an answer. Reached when a test runs, so a missing module fails
    the test that needs it and nothing fails at collection."""
    text: str = importlib.import_module("poisson_graph.downstream._plain").plain(answer, width)
    return text


# --- standing at a terminal -----------------------------------------------------------------------


class StandIn(io.TextIOWrapper):
    """A text stream that says it is a terminal and has no `fileno`."""

    def __init__(self, encoding: str = "utf-8") -> None:
        self.held = io.BytesIO()
        super().__init__(self.held, encoding=encoding, newline="\n", write_through=True)

    def isatty(self) -> bool:
        return True

    @property
    def fileno(self) -> Any:  # type: ignore[override]
        raise AttributeError("fileno")

    def text(self) -> str:
        self.flush()
        return self.held.getvalue().decode(self.encoding)


def calm(monkeypatch: pytest.MonkeyPatch, cwd: Path) -> None:
    """Run from this folder, with none of this machine's git settings."""
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(Path(cwd).parent))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def typed_word(word: Any) -> str:
    """A word as the command finds it in `sys.argv`: bytes come as the system decodes them."""
    return os.fsdecode(word) if isinstance(word, bytes) else str(word)


def at_terminal(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    *words: Any,
    stream: Any = None,
) -> c.Ran:
    """`poisson-graph downstream` with these words, in this process, at a stand-in terminal."""
    stood = StandIn() if stream is None else stream
    capsys.readouterr()
    with monkeypatch.context() as patched:
        patched.setattr(sys, "stdout", stood)
        code = c.cli().main(["downstream", *map(typed_word, words)])
    captured = capsys.readouterr()
    assert captured.out == "", "something was written past the stand-in"
    return c.Ran(code, stood.text(), captured.err)


def piped(capsys: pytest.CaptureFixture[str], *words: Any) -> c.Ran:
    """The same words with standard output not a terminal, in this process."""
    return c.main(capsys, "downstream", *map(typed_word, words))


END = b"\x00the end of what the child wrote\x00"


class _Pty:
    """One pseudo-terminal. A thread reads the near end while the child runs. The far end stays
    open here until the child has ended, because macOS drops what is unread when the last holder
    closes it; then a marker is written through it, and everything before the marker is the
    child's. The terminal changes no byte: a newline stays one byte."""

    def __init__(self, columns: int) -> None:
        import fcntl
        import pty
        import termios

        self.near, self.far = pty.openpty()
        settings = termios.tcgetattr(self.far)
        settings[1] &= ~termios.OPOST
        termios.tcsetattr(self.far, termios.TCSANOW, settings)
        fcntl.ioctl(self.far, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, 0, 0))
        self.got = b""
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        while not self.got.endswith(END):
            try:
                piece = os.read(self.near, 65536)
            except OSError:
                return
            if not piece:
                return
            self.got += piece

    def finish(self) -> bytes:
        os.write(self.far, END)
        self.reader.join(60)
        os.close(self.far)
        os.close(self.near)
        assert self.got.endswith(END), f"the terminal was not read to its end: {self.got[-200:]!r}"
        return self.got[: -len(END)]


def on_pty(
    words: Sequence[Any],
    cwd: Path,
    *,
    columns: int | Mapping[str, int] = 80,
    terminals: Iterable[str] = ("out",),
    env: Mapping[str, str] | None = None,
    command: Sequence[str] | None = None,
) -> c.Ran:
    """The command as a child, with each stream named in `terminals` (`in`, `out`, `err`) a
    pseudo-terminal of its own of this many columns (one number, or one for each stream), and
    every other one a pipe or nothing. The
    environment is a clean one that sets no `NO_COLOR` and no `COLUMNS`. `command` stands in for
    `python -m poisson_graph downstream`."""
    full = c.clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent))
    del full["NO_COLOR"]
    full.update(env or {})
    started = [*(command or [sys.executable, "-m", "poisson_graph", "downstream"])]
    ptys = {
        name: _Pty(columns if isinstance(columns, int) else columns[name]) for name in terminals
    }
    child = subprocess.Popen(
        [*started, *[word if isinstance(word, bytes) else str(word) for word in words]],
        cwd=cwd,
        env=full,
        stdin=ptys["in"].far if "in" in ptys else subprocess.DEVNULL,
        stdout=ptys["out"].far if "out" in ptys else subprocess.PIPE,
        stderr=ptys["err"].far if "err" in ptys else subprocess.PIPE,
    )
    try:
        out, err = child.communicate(timeout=120)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        ended = {name: one.finish() for name, one in ptys.items()}
    whole = {"out": ended.get("out", out), "err": ended.get("err", err)}
    return c.Ran(
        child.returncode,
        whole["out"].decode("utf-8", "surrogateescape"),
        whole["err"].decode("utf-8", "surrogateescape"),
    )


# --- reading the lines back -----------------------------------------------------------------------


class Page(NamedTuple):
    head: list[str]
    details: list[tuple[str, list[str]]]

    @property
    def labels(self) -> list[str]:
        return [label for label, _ in self.details]

    def under(self, label: str) -> list[str]:
        """What stands under a label, line by line; empty where the label is not printed."""
        found = [lines for name, lines in self.details if name == label]
        assert len(found) <= 1, f"{label!r} is printed {len(found)} times"
        return found[0] if found else []


def page(text: str) -> Page:
    """The verdict line's lines, and each label with the lines under it. The shape is held here,
    so every test that reads a page holds it."""
    assert text.endswith("\n") and not text.endswith("\n\n"), "not one newline at the end"
    lines = text[:-1].split("\n")
    assert "" in lines, "no empty line after the verdict line"
    at = lines.index("")
    head, rest = lines[:at], lines[at + 1 :]
    assert head and not head[0].startswith(" "), head
    assert all(line.startswith("  ") and line[2] != " " for line in head[1:]), head
    details: list[tuple[str, list[str]]] = []
    for line in rest:
        if line.startswith(" " * 15):
            assert details and line[15:16].strip(), f"a line with no label above it: {line!r}"
            details[-1][1].append(line[15:])
            continue
        label = line[2:13].rstrip()
        assert (
            line.startswith("  ")
            and label in want.LABELS
            and line[:15] == f"  {label:<11}  "
            and line[15:16].strip()
        ), f"neither a label of the list with its value nor a continued line: {line!r}"
        details.append((label, [line[15:]]))
    return Page(head, details)


def flat(text: str) -> str:
    """The words with every line break and its indent as one space."""
    return re.sub(r"\n +", " ", text)


SCENARIOS = re.compile(r"^([\d,]+) scenarios?: (.*)$")


def named(line: str) -> list[str]:
    """The entries of one list as they are printed, without what the list says it left out."""
    return [entry for entry in line.split(", ") if not re.fullmatch(r"and [\d,]+ more", entry)]


class Group(NamedTuple):
    count: int
    names: list[str]


def grouped(shown: Page) -> dict[str, Group]:
    """For each of the three groups: the counts in front of its lists added up, and every
    scenario named in them. A list names as many as its count says, or its first eight."""
    out: dict[str, Group] = {}
    for label in ("reached", "not reached", "not known"):
        total, names = 0, []
        for line in shown.under(label):
            found = SCENARIOS.match(line)
            if found is None:
                continue
            count = int(found[1].replace(",", ""))
            entries = [entry.split(" (")[0] for entry in named(found[2])]
            assert len(entries) == min(count, want.SHOWN), line
            total += count
            names += entries
        out[label] = Group(total, names)
    return out


# --- answers --------------------------------------------------------------------------------------


def objects() -> Any:
    return importlib.import_module("poisson_graph._map_objects")


def scenario(
    name: str, outcome: str, reason: str | None = None, *, runs: int = 0, reaching: int = 0
) -> Any:
    """One scenario's entry in a walk."""
    return objects().Outcome(
        scenario=name,
        outcome=outcome,
        reason=reason,
        runs=runs,
        reaching=reaching,
        last_at=None,
        stale=False,
        per_change=(),
    )


def changed(node: str, kind: str | None = "code_deploy", status: str = "connected") -> Any:
    return objects().ChangedNode(
        node=node,
        change_kind=kind,
        keys=(),
        kind_status="declared",
        status=status,
        async_only=False,
        folded_into=(),
    )


def reached(node: str) -> Any:
    return objects().Downstream(
        node=node, reached_from=(), through_async=False, via=(), through_stale=False
    )


def core(node: str, how: str = "changed") -> Any:
    return objects().CoreReach(node=node, harness=False, how=how)


def repo(name: str, **more: Any) -> dict[str, Any]:
    """One entry of `asked.repos`."""
    entry = {
        "repo": name,
        "declared": True,
        "known": True,
        "holds_node": True,
        "looked_at": True,
        "reason": None,
        "compared_from": "a" * 40,
    }
    return {**entry, **more}


def remade(
    answer: Any,
    *,
    asked: Mapping[str, Any] | None = None,
    walk: Mapping[str, Any] | None = None,
    paths: Sequence[str] | None = None,
    nearest: Sequence[str] | None = None,
    total: int | None = None,
) -> Any:
    """The answer with parts of it replaced, and every count that stands beside a replaced list
    counted again. `paths` are the files on no node; `total` is how many scenarios the map has,
    where that is not how many the walk names."""
    walked = answer.walk
    if walk:
        walked = dataclasses.replace(walked, **walk)
    if paths is not None:
        entry = dataclasses.replace(
            walked.input, unmatched_paths=tuple(paths), unmatched_count=len(set(paths))
        )
        walked = dataclasses.replace(walked, input=entry)
    if nearest is not None:
        entry = dataclasses.replace(walked.not_on_map[0], nearest=tuple(nearest))
        walked = dataclasses.replace(walked, not_on_map=(entry,))
    outcomes = [entry.outcome for entry in walked.scenarios]
    of = dict(answer.counts.scenarios)
    if total is None:
        total = len(outcomes) or of["total"]
    of.update(
        total=total,
        classified=bool(outcomes),
        reached=outcomes.count("reached"),
        not_seen=outcomes.count("not_seen"),
        unknown=outcomes.count("unknown"),
        unknown_by_reason={
            reason: sum(entry.reason == reason for entry in walked.scenarios)
            for reason in of["unknown_by_reason"]
        },
    )
    question = dataclasses.replace(answer.asked, **(asked or {}))
    files = question.files or {"given": 0, "placed": 0}
    held = {entry.node for entry in walked.changed}
    counts = dataclasses.replace(
        answer.counts,
        connected=walked.connected,
        core=bool(walked.core),
        changed=len(held),
        scenarios=of,
        unmatched_paths=walked.input.unmatched_count,
        files={
            "given": files["given"],
            "placed": files["placed"],
            "repo_unknown": len(question.unplaced),
        },
        repos={key: sum(bool(e[key]) for e in question.repos) for key in answer.counts.repos},
    )
    return dataclasses.replace(answer, asked=question, walk=walked, counts=counts)


def given(number: int, unplaced: int = 0) -> dict[str, Any]:
    """The part of `asked` a files ask holds: how many were given, and those in no known repo."""
    return {
        "ask": "files",
        "files": {"given": number, "placed": number - unplaced, "unplaced": unplaced},
        "unplaced": tuple(
            {"position": n, "reason": "repo_unknown"} for n in range(1, unplaced + 1)
        ),
    }


def with_nodes(answer: Any, nodes: Sequence[Any]) -> Any:
    """The answer on a map that holds these nodes and is not asked whether it may: a map refuses
    a second agent, and the words for two of a kind are held for every kind."""
    held = object.__new__(type(answer.map))
    for part in dataclasses.fields(answer.map):
        object.__setattr__(held, part.name, getattr(answer.map, part.name))
    object.__setattr__(held, "nodes", tuple(nodes))
    return dataclasses.replace(answer, map=held)


def many_of_each(count: int = 10, scenarios: int = 14) -> str:
    """A setup file with one agent and this many nodes of every other kind."""
    numbers = [f"{n:02d}" for n in range(1, count + 1)]
    cited = {"cited": ["app:agent/main.py:1"]}
    git = {"version_from": "git", **cited}
    depends: dict[str, Any] = {
        "helper": {"kind": "agent", "repo": "app", "paths": ["agent"], **git},
    }
    for n in numbers:
        depends[f"svc-{n}"] = {"kind": "service", "tools": [f"tool-{n}"], **git}
        depends[f"job-{n}"] = {"kind": "job", "calls": ["svc-01"], **git}
        depends[f"queue-{n}"] = {"kind": "channel", **cited}
        depends[f"lib-{n}"] = {"kind": "shared", "form": "library", "repo": f"lib-{n}", **git}
        depends[f"store-{n}"] = {"kind": "memory", "tools": [f"recall-{n}"], **git}
        depends[f"search-{n}"] = {"kind": "index", "tools": [f"find-{n}"], **git}
        depends[f"model-{n}"] = {"kind": "model", "version_from": "measurement", **cited}
        depends[f"words-{n}"] = {"kind": "prompt", "version_from": "measurement", **cited}
    return b.toml(
        {
            "system": "helper",
            "depends": depends,
            "scenarios": [f"case-{n:02d}" for n in range(1, scenarios + 1)],
        }
    )


# --- folders --------------------------------------------------------------------------------------


def shell(folder: Path, lines: Iterable[str]) -> None:
    """Shell commands as a person types them one after another, with a name for git to commit by
    and none of this machine's git settings."""
    env = c.clean_environment(
        GIT_AUTHOR_NAME="a",
        GIT_AUTHOR_EMAIL="a@example.invalid",
        GIT_COMMITTER_NAME="a",
        GIT_COMMITTER_EMAIL="a@example.invalid",
    )
    done = subprocess.run(
        ["sh", "-e", "-c", "\n".join(lines)], cwd=folder, env=env, capture_output=True, check=False
    )
    assert done.returncode == 0, done.stderr.decode()[-400:]


def readme(heading: str) -> str:
    """One section of the README, to the next heading of its level or above."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"\n{heading}\n" in text, f"the README has no section {heading!r}"
    start = text.index(f"\n{heading}\n") + 1
    level = len(heading.split(" ")[0])
    body = re.sub(
        r"(?ms)^```.*?^```$", lambda block: "~" * len(block[0]), text
    )  # a `# comment` inside a block is no heading
    ends = re.search(rf"(?m)^#{{1,{level}}} ", body[start + len(heading) :])
    return text[start : start + len(heading) + ends.start()] if ends else text[start:]


def toml_blocks(text: str) -> list[str]:
    return re.findall(r"(?ms)^```toml\n(.*?)^```$", text)


def typed(text: str) -> list[str]:
    """The lines the README shows indented, as the commands a person types."""
    return [line[4:] for line in text.splitlines() if line.startswith("    ")]


def first_run(base: Path) -> Path:
    """The folder of the README's first run, made with the README's own commands and its own
    `poisson.toml`."""
    section = readme("## A first run")
    before, _, after = section.partition("```toml\n")
    base.mkdir(parents=True, exist_ok=True)
    shell(base, typed(before))
    folder = base / "graph-first-run"
    (folder / "poisson.toml").write_text(toml_blocks(section)[0], encoding="utf-8")
    commit = [line for line in typed(after) if line.startswith("git add ")]
    assert len(commit) == 1, commit
    shell(folder, commit)
    return folder


def record_runs(root: Path, system: str) -> None:
    """82 recorded runs beside the setup file: 42 of `refund_request`, 31 of them calling
    `quote_refund`, and 40 of `order_status`, none calling it."""
    run = D().LayerRun
    D().write_layer(
        str(root / ".poisson" / "graph" / "layer.json"),
        system=system,
        environment="local",
        core_changed_at=None,
        runs=[
            run(scenario="refund_request", at=AT, tools=("quote_refund",), count=31),
            run(scenario="refund_request", at=AT, tools=(), count=11),
            run(scenario="order_status", at=AT, tools=(), count=40),
        ],
    )


TWO = """\
[system]
name = "support"
id = "support"

[depends.pricing]
kind = "service"
repo = "pricing-service"
paths = ["app"]
tools = ["quote_refund"]
version_from = "git"
deploys = "branch"
cited = ["pricing-service:app/pricing.py:1"]

[[scenarios]]
id = "refund_request"

[[scenarios]]
id = "order_status"
"""


class TwoRepos:
    """`agents` holds the setup file and the agent's own code, which no table covers;
    `pricing-service` holds the service that serves `quote_refund`. 82 runs are recorded, and one
    file is edited in each repo."""

    def __init__(self, base: Path, *, edited: bool = True) -> None:
        self.world = r.World(base)
        self.agents = self.world.new("agents")
        self.agents.write("agent/tools.py", "print('tools')\n")
        self.agents.write("agent/main.py", "print('agent')\n")
        self.agents.write("poisson.toml", TWO)
        self.first = self.agents.commit("first commit")
        self.pricing = self.world.new("pricing-service")
        self.pricing.write("app/pricing.py", "print('pricing')\n")
        self.pricing.commit("first commit")
        self.agents.settle()
        self.pricing.settle()
        record_runs(self.agents.root, "support")
        if edited:
            self.agents.write("agent/tools.py", "print('tools')\n# a change\n")
            self.pricing.write("app/pricing.py", "print('pricing')\n# a change\n")
        self.home = ["--here", "agents"]
        self.both = [*self.home, "--repo", f"pricing-service={self.pricing.root}"]


def trio(world: r.World) -> dict[str, Path]:
    """The three checkouts of the kit's `trio` declaration, each with one commit and no edit."""
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]])
    built = {"app": app.root}
    for name in ("pricing-service", "booking-service"):
        built[name] = world.build(
            name, [["write", "svc/app.py", "1\n"], ["commit", "base"], ["settle"]]
        ).root
    return built


# --- every ask of the kit --------------------------------------------------------------------------


class Asked(NamedTuple):
    name: str
    words: list[str]
    cwd: Path
    answer: Any


class Kit:
    """Every `downstream` ask whose output into a pipe is held elsewhere by its digest, and the
    asks that leave something out: a file on no node with and without recorded runs, a file in no
    known repo, a repo that was not read, a folder that is no checkout. Each with its words, the
    folder it is asked in, and the answer."""

    def __init__(self, base: Path) -> None:
        from tests import test_cli2_sealed as sealed

        self.made = sealed.Made(base)
        self.world = r.World(base / "three")
        self.trio = trio(self.world)
        self.edited = trio(r.World(base / "edited"))
        (self.edited["app"] / "agent").mkdir()
        (self.edited["app"] / "agent" / "main.py").write_text("2\n")
        (self.edited["app"] / "notes.md").write_text("2\n")
        (self.edited["pricing-service"] / "svc" / "app.py").write_text("2\n")
        self.two = TwoRepos(base / "two")
        self.no_checkout = base / "no-checkout"
        self.no_checkout.mkdir()
        self.stored = base / "stored.json"
        self.stray = base / "stray.py"
        self.asked = list(self._ask())

    def _more(self) -> Iterable[tuple[str, list[str], Path]]:
        fix, app, edited = str(b.FIX), self.trio["app"], self.edited["app"]
        home = ["--here", "app"]

        def beside(repos: Mapping[str, Path]) -> list[str]:
            named = [name for name in repos if name != "app"]
            return [*home, *[word for n in named for word in ("--repo", f"{n}={repos[n]}")]]

        runs = ["--setup", f"{fix}/platform/poisson.toml", "--layer", f"{fix}/platform/layer.json"]
        yield "a file on no node, with runs", ["--path", "platform:notes.md", *runs], app
        yield (
            "a file on a node and one on none, with runs",
            ["--path", "platform:services/rates/x.py", "--path", "platform:notes.md", *runs],
            app,
        )
        yield "one repo read of three", ["--working-tree", *home], app
        yield "three repos read, nothing changed", ["--working-tree", *beside(self.trio)], app
        yield "three repos read, files changed", ["--working-tree", *beside(self.edited)], edited
        yield "one repo read, files changed", ["--working-tree", *home], edited
        extra = ["--repo", f"extra={self.no_checkout}"]
        yield (
            "a folder that is no checkout",
            ["--working-tree", *beside(self.trio), *extra],
            app,
        )
        yield "a file in no known repo", ["--file", str(self.stray), *home], app
        yield (
            "a pair, then a file in no known repo",
            ["--path", "pricing-service:svc/app.py", "--file", str(self.stray), *home],
            app,
        )
        yield (
            "a working tree on a stored map, nothing read",
            [
                "--working-tree",
                "--map",
                str(self.stored),
                "--repo",
                f"platform={self.no_checkout}",
            ],
            app,
        )
        yield (
            "a working tree on a stored map, one repo read",
            ["--working-tree", "--map", str(self.stored), "--repo", f"platform={app}"],
            app,
        )
        yield (
            "a pull request beside two repos",
            ["--pr", "--base", "HEAD", "--head", "HEAD", *beside(self.trio)],
            app,
        )
        yield "one file on a node, one on none", ["--working-tree", *self.two.both], self._agents
        yield "one repo of two", ["--working-tree", *self.two.home], self._agents
        yield (
            "since a commit, two repos",
            ["--working-tree", "--since", "HEAD", *self.two.both],
            self._agents,
        )

    @property
    def _agents(self) -> Path:
        return self.two.agents.root

    def _ask(self) -> Iterable[Asked]:
        command = importlib.import_module("poisson_graph.downstream._command")
        every = [
            (name, words, cwd) for name, verb, words, cwd in self.made.all() if verb == "downstream"
        ]
        with pytest.MonkeyPatch.context() as patched:
            for name, words, cwd in [*every, *self._more()]:
                calm(patched, cwd)
                call, _ = command._call(words)
                yield Asked(name, words, cwd, D().downstream(**call))

    def answer(self, name: str) -> Any:
        found = [one.answer for one in self.asked if one.name.removeprefix("downstream: ") == name]
        assert len(found) == 1, f"{len(found)} asks are named {name!r}"
        return found[0]


@pytest.fixture(scope="module")
def kit(tmp_path_factory: pytest.TempPathFactory) -> Kit:
    return Kit(tmp_path_factory.mktemp("kit"))


@pytest.fixture(scope="module")
def many(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The answer about one service on a map with ten nodes of every kind but the agent, and
    fourteen scenarios: what most made answers start from."""
    setup = b.checkout(tmp_path_factory.mktemp("many")) / "poisson.toml"
    setup.write_text(many_of_each())
    return b.ask(b.node("svc-01"), setup=setup, home="app", as_of=NO_DATE)


NO_DATE = datetime(1970, 1, 1, tzinfo=UTC)


# --- generated asks -------------------------------------------------------------------------------


def generated(world: Mapping[str, Any], data: Any, base: Path) -> list[Any]:
    """Answers about one generated declaration, with or without a generated run layer: up to
    three names asked about, on the map or not, and one files ask with pairs of a repo and a
    path, files of the home checkout that are on no node, and at times a file in no known
    repo. Node and files asks only: neither starts git."""
    from hypothesis import strategies as st

    from tests import map_strategies as gen
    from tests.support.dwn1_kit import reference as ref

    args = world["args"]
    text = b.toml(
        {"system": args["system"], "depends": args["depends"], "scenarios": args["scenarios"]}
    )
    home_root = b.checkout(base / "home")
    setup = home_root / "poisson.toml"
    setup.write_text(text)
    depends = ref.setup_parts(text)[1]
    home = data.draw(st.sampled_from([None, "home-repo", *ref.declared_repos(depends)]))
    at_home, _ = ref.home_of(depends, repos_name=None, home=home)
    layer = None
    if world["runs"] and data.draw(st.booleans()):
        layer = base / "layer" / "layer.json"
        layer.parent.mkdir()
        layer.write_text(
            ref.layer_text(
                system=args["system"],
                environment=args["environment"],
                core_changed_at=data.draw(st.sampled_from([None, world["core_changed_at"]])),
                runs=[{**run, "count": 1} for run in world["runs"]],
            )
        )
    kw: dict[str, Any] = {
        "setup": setup,
        "home": home,
        "environment": args["environment"],
        "as_of": args["as_of"],
        "min_runs": world["min_runs"],
        "layer": layer,
        "core_changed_at": data.draw(st.sampled_from([None, world["core_changed_at"]])),
    }
    names = sorted(
        {
            *depends,
            *(name for table in depends.values() for name in table.get("names", [])),
            *gen.raw_tools(args),
            *args["scenarios"],
            "no-such-node",
        }
    )
    out = []
    for name in data.draw(st.lists(st.sampled_from(names), min_size=1, max_size=3, unique=True)):
        kind = data.draw(st.sampled_from([None, None, "code_deploy", "model", "config"]))
        out.append(b.ask(b.node(name, kind), **kw))
    pairs = sorted(
        {
            (touch["repo"], path)
            for touch in world["touches"]
            for path in [*touch["paths"], *touch["renamed_from"]]
            if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", touch["repo"])
            and path
            and not {"", ".", ".."} & set(path.split("/"))
        }
    )
    placed = [f"docs/{n}.md" for n in range(data.draw(st.integers(0, 2)))] if at_home else []
    stray = [base / "stray" / "x.py"] if data.draw(st.booleans()) else []
    if pairs or placed or stray:
        out.append(
            b.ask(b.files(*[home_root / path for path in placed], *stray, pairs=pairs), **kw)
        )
    return out


# --- what a run touches ---------------------------------------------------------------------------

WATCHED = """\
import json, os, sys
result, stands, instead, *words = sys.argv[1:]
touched, programs = [], []
_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_CHANGES = ("os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.symlink", "os.link", "os.truncate",
            "os.chmod", "os.utime", "shutil.", "tempfile.", "socket.")
_STARTS = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "pty.spawn")

def seen(event, args):
    if event == "open":
        path, mode, flags = (list(args) + [None] * 3)[:3]
        writes = (isinstance(mode, str) and any(letter in mode for letter in "wax+")) or (
            isinstance(flags, int) and flags & _WRITES)
        if writes and path != os.devnull:
            touched.append("open " + repr(path))
    elif event.startswith(_CHANGES) and event not in ("socket.__new__", "socket.gethostname"):
        touched.append(event + " " + repr(args)[:200])
    elif event.startswith(_STARTS):
        programs.append(os.path.basename(os.fsdecode(args[1][0] if event == "subprocess.Popen" else str(args[0]))))

before = set(sys.modules)
sys.addaudithook(seen)
from poisson_graph.cli import main
held, code = "", None
if instead:
    try:
        exec(instead)
    except OSError:
        pass
elif stands == "stand-in":
    import io
    class Terminal(io.StringIO):
        def isatty(self): return True
    real, sys.stdout = sys.stdout, Terminal()
    code = main(["downstream", *words])
    held, sys.stdout = sys.stdout.getvalue(), real
else:
    code = main(["downstream", *words])
got = {"code": code, "out": held, "touched": list(touched), "programs": list(programs),
       "modules": sorted(set(sys.modules) - before), "stdlib": sorted(sys.stdlib_module_names)}
with open(result, "w") as handle:
    json.dump(got, handle)
"""


def watched(
    words: Sequence[Any],
    cwd: Path,
    tmp: Path,
    *,
    rich: bool = False,
    instead: str = "",
    pseudo: bool = False,
) -> dict[str, Any]:
    """The command as a child that notes every file it opens to write, every folder it makes,
    every socket call, every program it starts and every module it loads. With `rich`, a package
    of that name can be imported. Standard output is a stand-in, or a real pseudo-terminal."""
    import json

    result = tmp / "watched.json"
    env = {"PYTHONDONTWRITEBYTECODE": "1"}
    if rich:
        package = tmp / "installed" / "rich"
        package.mkdir(parents=True)
        for name in ("__init__", "console", "text", "table", "panel", "markup"):
            (package / f"{name}.py").write_text("class Console: ...\n")
        env["PYTHONPATH"] = str(package.parent)
    command = [sys.executable, "-c", WATCHED, str(result), "pty" if pseudo else "stand-in", instead]
    if pseudo:
        ran = on_pty(words, cwd, env=env, command=command)
        out, err = ran.out, ran.err
    else:
        done = subprocess.run(
            [*command, *[str(word) for word in words]],
            cwd=cwd,
            env=c.clean_environment(GIT_CEILING_DIRECTORIES=str(Path(cwd).parent), **env),
            capture_output=True,
            timeout=120,
            check=False,
        )
        out, err = "", done.stderr.decode()
    assert result.exists(), err[-400:]
    got: dict[str, Any] = json.loads(result.read_text())
    got["out"] = got["out"] or out
    got["err"] = err
    return got


def check_watched(got: Mapping[str, Any]) -> None:
    assert (got["code"], got["err"]) == (0, "")
    assert got["touched"] == [], "a file was written, a folder made or a socket used"
    assert set(got["programs"]) <= {"git"}, got["programs"]
    others = [
        name
        for name in got["modules"]
        if name.split(".")[0] not in {*got["stdlib"], "poisson_graph"}
    ]
    assert others == [], f"a module that is not this package's was loaded: {others}"
