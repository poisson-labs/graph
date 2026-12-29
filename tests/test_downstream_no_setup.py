"""`poisson-graph downstream` with no `--setup`, when no `poisson.toml` is where the command looks.

The command looks in the current folder, then in each folder above it up to the checkout's root
(only the current folder outside a checkout). When none is there, nobody gave a path, so the line
on standard error says that no setup file was found where the command looks, and never "at the
path given". The refusal is unchanged otherwise: a `SetupError` with the reason `not_found`, exit
1, nothing on standard output, one line in the command's own words that names no path. The help
line follows it.

With `--setup` naming a file that does not exist, a path was given, and the line stays as it is.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit.build import D

PREFIX = "error: "
NEXT = "  next: poisson-graph downstream --help"
GIVEN_LINE = "there is no setup file at the path given"


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Every refusal of the downstream package made while a test runs: class, reason, line."""
    errors = __import__("poisson_graph.downstream", fromlist=["DownstreamError"])
    original = errors.DownstreamError.__init__
    seen: list[tuple[str, str, str]] = []

    def record(self: Any, reason: str, line: str) -> None:
        original(self, reason, line)
        seen.append((type(self).__name__, reason, line))

    monkeypatch.setattr(errors.DownstreamError, "__init__", record)
    return seen


def run(capsys: pytest.CaptureFixture[str], *args: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    code = D().run([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def places(tmp_path: Path) -> dict[str, Path]:
    """Folders where the command finds no setup file: one in no checkout; the root of a checkout
    and a folder deep inside it, with none in between; and a checkout with a setup file above its
    root, which is never taken. Every folder's name ends in `xq`, so a line that names one shows."""
    outside = tmp_path / "plainxq" / "folderxq"
    outside.mkdir(parents=True)
    top = b.checkout(tmp_path / "workxq" / "agentxq")
    (top / "servicesxq" / "deepxq").mkdir(parents=True)
    above = b.checkout(tmp_path / "outerxq" / "platformxq")
    b.place_setup(tmp_path / "outerxq", "demo")
    return {
        "outside-a-checkout": outside,
        "checkout-root": top,
        "deep-in-a-checkout": top / "servicesxq" / "deepxq",
        "setup-above-the-root": above,
    }


ASKS = (
    ["pricing"],
    ["--working-tree", "--here", "cs-agents"],
    ["--file", "app.py", "--here", "cs-agents"],
)


@pytest.mark.parametrize("ask", ASKS, ids=lambda a: a[0])
@pytest.mark.parametrize(
    "where", ["outside-a-checkout", "checkout-root", "deep-in-a-checkout", "setup-above-the-root"]
)
def test_with_no_setup_given_and_none_found_the_line_says_none_was_found_where_graph_looks_and_names_no_path(
    where: str,
    ask: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    made: list[tuple[str, str, str]],
) -> None:
    folder = places(tmp_path)[where]
    monkeypatch.chdir(folder)
    code, out, err = run(capsys, *ask)
    assert (code, out) == (1, ""), "still exit 1 with nothing on standard output"
    assert err.endswith("\n") and err.count("\n") == 2, f"not two lines on standard error: {err!r}"
    first, second = err.splitlines()
    assert second == NEXT, f"the second line is not the help line: {second!r}"
    assert first.startswith(PREFIX), err
    line = first[len(PREFIX) :]
    assert "path given" not in line, f"the line names a path nobody gave: {line!r}"
    lowered = line.lower()
    assert "no setup file" in lowered and "found" in lowered, (
        f"the line does not say no setup file was found: {line!r}"
    )
    assert "/" not in line and "\\" not in line, f"the line names a path: {line!r}"
    assert "xq" not in line, f"the line names a folder looked in: {line!r}"
    setup_refusals = [(reason, said) for kind, reason, said in made if kind == "SetupError"]
    assert ("not_found", line) in setup_refusals, (
        f"no SetupError not_found carries the printed line; made: {made!r}"
    )


def test_with_setup_naming_a_missing_file_the_line_stays_at_the_path_given(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    made: list[tuple[str, str, str]],
) -> None:
    monkeypatch.chdir(b.checkout(tmp_path / "agent"))
    code, out, err = run(capsys, "pricing", "--setup", tmp_path / "missing.toml")
    assert (code, out, err) == (1, "", f"{PREFIX}{GIVEN_LINE}\n")
    assert ("SetupError", "not_found", GIVEN_LINE) in made
