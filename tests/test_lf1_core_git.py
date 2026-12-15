"""`core_paths` against `downstream()` in a real checkout (LF1.13, lane G).

For three declarations (GR1's platform map, the lab map and one made of several of LF1.14's
parts), a git checkout of the agent's repo is laid out with a file at each declared path and
file, under each, beside each and away from all of them, and the setup file at its top. Each file
but the setup file is then changed alone, and `downstream()` is asked about the working tree: its
`counts.core` is true exactly when `core_paths(text, repo=None)` covers that file.

Git runs with no user or system configuration and a fixed identity.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests import lf1_helpers as h
from tests import test_lf1_core_paths as rows


def mixed() -> str:
    d = rows.base()
    for name in (
        "core-a-shared-node-that-shared-node-uses",
        "core-a-service-a-core-service-calls",
        "core-the-file-of-a-prompt-the-agent-reads",
        "core-a-harness-service",
        "core-the-file-of-a-prompt-nothing-joins-to-the-agent",
        "not-a-service-marked-not-core",
        "not-a-service-the-agent-only-calls",
        "not-a-shared-node-taken-by-a-pinned-release",
        "not-a-core-service-in-another-repo",
        "core-a-version-file-the-agent-declares",
    ):
        rows.ROWS[name][0](d)
    d["app"]["uses"] = ["money"]
    return h.write("app", d, ["s1", "s2"])


EXAMPLES = {
    "platform": lambda: (h.FIXTURES / "map" / "platform" / "declaration.toml").read_text(),
    "lab": lambda: (h.FIXTURES / "map" / "lab" / "declaration.toml").read_text(),
    "mixed": mixed,
}


def layout(text: str) -> list[str]:
    """The files of the checkout: one at, under, beside and away from each declared path."""
    paths, files = h._declared(text)
    wanted = {"README.md", "zz-unnamed/x.py", "zq-unnamed.py"}
    for value in paths:
        base = value.rstrip("/")
        last = base.rsplit("/", 1)[-1]
        wanted |= {
            base + "ly.py",
            base + "-near/x.py",
            base.rsplit("/", 1)[0] + "/zq-beside.py" if "/" in base else "zq-beside.py",
        }
        wanted |= {base} if "." in last else {base + "/x.py", base + "/deep/y.py"}
    for value in files:
        wanted |= {value, value + "ly.py", value + ".bak"}
    clean = {p for p in wanted if p and not p.startswith(("/", "../")) and p != "poisson.toml"}
    return sorted(p for p in clean if not any(q.startswith(p + "/") for q in clean))


def git(top: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(top.parent),
        "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "a",
        "GIT_AUTHOR_EMAIL": "a@example.invalid",
        "GIT_COMMITTER_NAME": "a",
        "GIT_COMMITTER_EMAIL": "a@example.invalid",
    }
    done = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args],
        cwd=top,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def core_of_working_tree(top: Path, home: str) -> bool:
    down = h.DOWN()
    answer: Any = down.downstream(
        setup=str(top / "poisson.toml"),
        map_file=None,
        ask=down.AskWorkingTree(since=None),
        environment="local",
        repos={},
        home=home,
        layer=None,
        core_changed_at=None,
        min_runs=30,
        as_of=h.AS_OF,
    )
    return bool(answer.counts.core)


@pytest.mark.parametrize("example", sorted(EXAMPLES))
def test_lf1_13_in_a_real_checkout_a_change_to_one_file_is_core_exactly_when_core_paths_covers_it(
    example: str, tmp_path: Path
) -> None:
    text = EXAMPLES[example]()
    assert h.reader(text) is None
    got = h.MAP().core_paths(text, repo=None)
    assert got.repo is not None and not got.whole
    top = tmp_path / "checkout"
    top.mkdir()
    files = layout(text)
    for name in files:
        (top / name).parent.mkdir(parents=True, exist_ok=True)
        (top / name).write_text(f"{name}\n", encoding="utf-8")
    (top / "poisson.toml").write_text(text, encoding="utf-8")
    git(top, "init", "-q")
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "laid out")
    assert core_of_working_tree(top, got.repo) is False
    seen = {True: 0, False: 0}
    for name in files:
        with (top / name).open("a", encoding="utf-8") as handle:
            handle.write("changed\n")
        assert git(top, "status", "--porcelain") == f" M {name}\n"
        core = core_of_working_tree(top, got.repo)
        assert core is h.covered(got, name), (example, name, got)
        seen[core] += 1
        git(top, "checkout", "-q", "--", name)
    assert seen[True] >= 3 and seen[False] >= 5, seen
