"""Every way the `poisson-graph` command can end, one row each, run as a process.

Each row is the words of one command line, the folder it runs in, and what must come of it: the
exit code, what plain standard output holds, the lines on standard error, and under `--json` the
verdict of the one document. The rows cover the dispatcher (`--help`, `--version`, a first word
that is no subcommand, a word that is not UTF-8 text, a package that fails to load), `deploy` (a
report made and delivered, nothing changed, wrong arguments, an unset secret, a commit that does
not resolve, a delivery that failed, a failure nothing names) and `downstream` (answered, a name
that matches no node, wrong arguments, each kind of refusal, a failure nothing names).

Every row is run four times: by `python -m poisson_graph` and by the `poisson-graph` script, each
without and with `--json`. The tests then hold, over all rows:

- the script and `python -m` write the same standard output and standard error and end with the
  same exit code;
- the exit code is the row's, it is one of 0, 1, 2, 3 and 130, and `--json` does not change it;
- plain standard output is the report line or the envelope where the row says so, and empty
  otherwise; a refusal and wrong arguments leave it empty;
- every line on standard error is an `error:`, a `  next:`, a `note:` or the `stopped` line, the
  lines are exactly the row's, and standard error is the same with and without `--json`;
- under `--json`, exits 0, 1 and 3 print exactly one document of the verb's schema whose verdict is
  the row's, and exit 2 prints nothing; help and the version print as they do without `--json`.

The rows that need a real interrupt are in `test_cli2_interrupt.py`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r

FIX = b.FIX
ERR_DEPLOY = "  next: poisson-graph deploy --help"
ERR_DOWNSTREAM = "  next: poisson-graph downstream --help"
WRONG = "error: the arguments are not right; see --help"
NONE_FOUND = "error: no setup file (poisson.toml) was found in the current folder or above it in the checkout"
NAME_NOTE = "note: the name matches no node on the map; the nearest names are in the answer, under walk.not_on_map"
FILES_NOTE = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced"


@dataclass
class Row:
    args: list[Any]
    cwd: str
    code: int
    #: `line` (the report line or the envelope), `help`, `version` or `empty`.
    plain: str = "empty"
    #: The exact lines of standard error; `None` for one `error:` line whose words are the library's.
    err: list[str] | None = field(default_factory=list)
    verdict: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    sabotage: str | None = None
    #: What the document's `class` and `reason` must be, for a `downstream` refusal.
    refusal: tuple[str, str | None] | None = None
    #: `line` when plain standard output holds the report line although the run failed.
    json_too: bool = True

    @property
    def verb(self) -> str | None:
        first = self.args[0] if self.args else None
        return first if first in c.VERBS else None


def _rows() -> dict[str, Row]:
    """The rows, with places written as names the world fills in (`{url204}`, `{fix}`)."""
    dep = list(c.DEPLOY)
    full = [*dep, "--commit", c.A]
    secret = ["--secret-env", c.SECRET_ENV]
    rows: dict[str, Row] = {
        # --- the dispatcher ---
        "help": Row(["--help"], "empty", 0, "help"),
        "help -h": Row(["-h"], "empty", 0, "help"),
        "help after --debug": Row(["--debug", "--help"], "empty", 0, "help"),
        "version": Row(["--version"], "empty", 0, "version"),
        "version with --json after it": Row(["--version", "--json"], "empty", 0, "version"),
        "no word": Row([], "empty", 2, err=c.SUBCOMMANDS),
        "a first word that is no subcommand": Row(["nonsense"], "empty", 2, err=c.SUBCOMMANDS),
        "--debug alone": Row(["--debug"], "empty", 2, err=c.SUBCOMMANDS),
        "--json before a verb": Row(
            ["--json", "downstream", "pricing"], "demo", 2, err=c.SUBCOMMANDS
        ),
        "--json before --help": Row(["--json", "--help"], "empty", 2, err=c.SUBCOMMANDS),
        "a word that is not UTF-8 text": Row([b"\xff"], "empty", 2, err=c.NOT_UTF8),
        "deploy: a word that is not UTF-8 text": Row(
            [*full, "--id", b"run-\xff"], "empty", 2, err=c.NOT_UTF8
        ),
        "downstream: a name that is not UTF-8 text": Row(
            ["downstream", b"caf\xe9", "--here", "cs-agents"], "demo", 2, err=c.NOT_UTF8
        ),
        "downstream: a path that is not UTF-8 text": Row(
            ["downstream", "--file", b"docs/\xff.md", "--here", "cs-agents"],
            "demo",
            2,
            err=c.NOT_UTF8,
        ),
        "deploy: its package fails to load": Row(
            full,
            "empty",
            3,
            err=[c.UNEXPECTED.format("RuntimeError")],
            verdict="failed",
            sabotage="broken-import",
        ),
        "downstream: its package fails to load": Row(
            ["downstream", "pricing", "--here", "cs-agents"],
            "demo",
            3,
            err=[c.UNEXPECTED.format("RuntimeError")],
            verdict="failed",
            sabotage="broken-import",
        ),
        # --- deploy ---
        "deploy: reported": Row(full, "empty", 0, "line", verdict="reported"),
        "deploy: reported, with the commit before": Row(
            [*full, "--before", c.B], "empty", 0, "line", verdict="reported"
        ),
        "deploy: reported from a checkout's HEAD": Row(
            dep, "checkout", 0, "line", verdict="reported"
        ),
        "deploy: reported with git absent": Row(
            full, "empty", 0, "line", verdict="reported", env={"PATH": "{no_git}"}
        ),
        "deploy: reported and appended": Row(
            [*full, "--out", "{out}"], "empty", 0, "line", verdict="reported"
        ),
        "deploy: reported and sent": Row(
            [*full, "--to", "{url204}", *secret],
            "empty",
            0,
            "line",
            verdict="reported",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: nothing changed": Row(
            [*full, "--before", c.A], "empty", 0, err=[c.NOTHING_CHANGED], verdict="nothing changed"
        ),
        "deploy: no service": Row(
            ["deploy", "--environment", "production"], "empty", 2, err=[WRONG, ERR_DEPLOY]
        ),
        "deploy: no words": Row(["deploy"], "empty", 2, err=[WRONG, ERR_DEPLOY]),
        "deploy: an option that is not its own": Row(
            [*full, "--no-such-flag"], "empty", 2, err=[WRONG, ERR_DEPLOY]
        ),
        "deploy: an abbreviated option": Row(
            ["deploy", "--serv", "pricing", "--environment", "production"],
            "empty",
            2,
            err=[WRONG, ERR_DEPLOY],
        ),
        "deploy: a fraction above one": Row(
            [*full, "--fraction", "2"],
            "empty",
            2,
            err=["error: --fraction is not in (0, 1]", ERR_DEPLOY],
        ),
        "deploy: random is another word": Row(
            [*full, "--random", "maybe"],
            "empty",
            2,
            err=["error: --random is yes, no or unknown", ERR_DEPLOY],
        ),
        "deploy: --to without --secret-env": Row(
            [*full, "--to", "{url204}"],
            "empty",
            2,
            err=["error: --to needs --secret-env", ERR_DEPLOY],
        ),
        "deploy: --at with no zone": Row(
            [
                "deploy",
                "--service",
                "pricing",
                "--environment",
                "production",
                "--at",
                "2026-11-12T14:05:00",
            ],
            "empty",
            2,
            err=["error: --at has no zone: give it a Z or an offset", ERR_DEPLOY],
        ),
        "deploy: the secret is unset": Row(
            [*full, "--to", "{url204}", *secret],
            "empty",
            1,
            err=[f"error: {c.NO_SECRET}"],
            verdict="refused",
            refusal=("", "no_secret"),
        ),
        "deploy: the secret is empty": Row(
            [*full, "--to", "{url204}", *secret],
            "empty",
            1,
            err=[f"error: {c.NO_SECRET}"],
            verdict="refused",
            refusal=("", "no_secret"),
            env={c.SECRET_ENV: ""},
        ),
        "deploy: the secret is unset and the commit does not resolve": Row(
            [*dep, "--commit", "no-such-branch", "--to", "{url204}", *secret],
            "checkout",
            1,
            err=[f"error: {c.NO_SECRET}"],
            verdict="refused",
            refusal=("", "no_secret"),
        ),
        "deploy: a name outside a checkout": Row(
            dep,
            "empty",
            1,
            err=["error: --commit must be a full commit id outside a git checkout"],
            verdict="refused",
            refusal=("", "unresolved"),
        ),
        "deploy: a name with git absent": Row(
            [*dep, "--commit", "main"],
            "checkout",
            1,
            err=["error: --commit must be a full commit id outside a git checkout"],
            verdict="refused",
            refusal=("", "unresolved"),
            env={"PATH": "{no_git}"},
        ),
        "deploy: a short before outside a checkout": Row(
            [*full, "--before", c.B[:12]],
            "empty",
            1,
            err=["error: --before must be a full commit id outside a git checkout"],
            verdict="refused",
            refusal=("", "unresolved"),
        ),
        "deploy: a name the checkout does not hold": Row(
            [*dep, "--commit", "no-such-branch"],
            "checkout",
            1,
            err=["error: --commit could not be resolved to one full commit id here"],
            verdict="refused",
            refusal=("", "unresolved"),
        ),
        "deploy: a short before the checkout does not hold": Row(
            [*dep, "--before", "0ddba11"],
            "checkout",
            1,
            err=["error: --before could not be resolved to one full commit id here"],
            verdict="refused",
            refusal=("", "unresolved"),
        ),
        "deploy: the file cannot be written": Row(
            [*full, "--out", "{a_directory}"],
            "empty",
            3,
            "line",
            err=[c.OUT_FAILED],
            verdict="not delivered",
        ),
        "deploy: the POST fails": Row(
            [*full, "--to", "{closed}", *secret],
            "empty",
            3,
            "line",
            err=[c.TO_FAILED],
            verdict="not delivered",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: the POST is answered 301": Row(
            [*full, "--to", "{url301}", *secret],
            "empty",
            3,
            "line",
            err=[c.TO_FAILED],
            verdict="not delivered",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: the POST is answered 404": Row(
            [*full, "--to", "{url404}", *secret],
            "empty",
            3,
            "line",
            err=[c.TO_FAILED],
            verdict="not delivered",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: the POST is answered 500": Row(
            [*full, "--to", "{url500}", *secret],
            "empty",
            3,
            "line",
            err=[c.TO_FAILED],
            verdict="not delivered",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: the file and the POST both fail": Row(
            [*full, "--out", "{a_directory}", "--to", "{closed}", *secret],
            "empty",
            3,
            "line",
            err=[c.OUT_FAILED, c.TO_FAILED],
            verdict="not delivered",
            env={c.SECRET_ENV: c.SECRET},
        ),
        "deploy: help": Row(["deploy", "--help"], "empty", 0, "help"),
        "deploy: help among other words": Row(
            ["deploy", "--service", "pricing", "-h"], "empty", 0, "help"
        ),
        "deploy: git fails in a way nothing names": Row(
            dep,
            "checkout",
            3,
            err=[c.UNEXPECTED.format("RuntimeError")],
            verdict="failed",
            sabotage="broken-git",
        ),
        "deploy: signing fails in a way nothing names": Row(
            [*full, "--to", "{url204}", *secret],
            "empty",
            3,
            "line",
            err=[c.UNEXPECTED.format("RuntimeError")],
            verdict="failed",
            env={c.SECRET_ENV: c.SECRET},
            sabotage="broken-hmac",
        ),
        # --- downstream ---
        "downstream: a node": Row(
            ["downstream", "pricing", "--here", "cs-agents"], "demo", 0, "line", verdict="answered"
        ),
        "downstream: a node and a kind": Row(
            ["downstream", "pricing", "--kind", "config", "--here", "cs-agents"],
            "demo",
            0,
            "line",
            verdict="answered",
        ),
        "downstream: a node with recorded runs": Row(
            [
                "downstream",
                "booking",
                "--here",
                "cs-agents",
                "--layer",
                "{fix}/demo/layer.json",
                "--min-runs",
                "5",
            ],
            "demo",
            0,
            "line",
            verdict="answered",
        ),
        "downstream: files by repo and path": Row(
            [
                "downstream",
                "--path",
                "pricing-service:app/a.py",
                "--path",
                "nobody:x.py",
                "--here",
                "cs-agents",
            ],
            "demo",
            0,
            "line",
            err=[FILES_NOTE],
            verdict="answered",
        ),
        "downstream: a file nobody holds": Row(
            ["downstream", "--file", "{tmp}/stray.py", "--here", "cs-agents"],
            "demo",
            0,
            "line",
            err=[FILES_NOTE],
            verdict="answered",
        ),
        "downstream: a stored map": Row(
            ["downstream", "rates", "--map", "{stored}"], "empty", 0, "line", verdict="answered"
        ),
        "downstream: the working tree, one repo": Row(
            ["downstream", "--working-tree"], "solo", 0, "line", verdict="answered"
        ),
        "downstream: a pull request": Row(
            ["downstream", "--pr", "--base", "HEAD", "--head", "HEAD", "--here", "app"],
            "trio",
            0,
            "line",
            verdict="answered",
        ),
        "downstream: a name that matches no node": Row(
            ["downstream", "pricng", "--here", "cs-agents"],
            "demo",
            0,
            "line",
            err=[NAME_NOTE],
            verdict="no match",
        ),
        "downstream: a scenario's name is no node": Row(
            ["downstream", "refund_request", "--here", "cs-agents"],
            "demo",
            0,
            "line",
            err=[NAME_NOTE],
            verdict="no match",
        ),
        "downstream: no ask": Row(
            ["downstream", "--here", "cs-agents"],
            "demo",
            2,
            err=[
                "error: exactly one ask is given: a node's name, files (--file and --path), --working-tree, or --pr",
                ERR_DOWNSTREAM,
            ],
        ),
        "downstream: two asks": Row(
            ["downstream", "pricing", "--working-tree", "--here", "cs-agents"],
            "demo",
            2,
            err=[
                "error: exactly one ask is given: a node's name, files (--file and --path), --working-tree, or --pr",
                ERR_DOWNSTREAM,
            ],
        ),
        "downstream: an option that is not its own": Row(
            ["downstream", "pricing", "--no-such-flag"],
            "demo",
            2,
            err=["error: an option given is not one of downstream's", ERR_DOWNSTREAM],
        ),
        "downstream: an abbreviated option": Row(
            ["downstream", "--work", "--here", "cs-agents"],
            "demo",
            2,
            err=[
                "error: an option given is not one of downstream's; options are written in full: --working-tree",
                ERR_DOWNSTREAM,
            ],
        ),
        "downstream: an option with no value": Row(
            ["downstream", "pricing", "--setup"],
            "demo",
            2,
            err=["error: --setup is given no value", ERR_DOWNSTREAM],
        ),
        "downstream: runs that are no whole number": Row(
            ["downstream", "pricing", "--min-runs", "many", "--here", "cs-agents"],
            "demo",
            2,
            err=["error: --min-runs is not a whole number from 1", ERR_DOWNSTREAM],
        ),
        "downstream: no runs": Row(
            ["downstream", "pricing", "--min-runs", "0", "--here", "cs-agents"], "demo", 2, err=None
        ),
        "downstream: a kind that is none": Row(
            ["downstream", "pricing", "--kind", "banana", "--here", "cs-agents"],
            "demo",
            2,
            err=None,
        ),
        "downstream: an environment that is no identifier": Row(
            ["downstream", "pricing", "--environment", "not an identifier", "--here", "cs-agents"],
            "demo",
            2,
            err=None,
        ),
        "downstream: the agent's own repo mapped to another root": Row(
            ["downstream", "svc", "--repo", "solo={other}"], "solo", 2, err=None
        ),
        "downstream: no setup file here": Row(
            ["downstream", "pricing"],
            "empty",
            1,
            err=[NONE_FOUND, ERR_DOWNSTREAM],
            verdict="refused",
            refusal=("SetupError", "not_found"),
        ),
        "downstream: no setup file at the path given": Row(
            ["downstream", "pricing", "--setup", "{tmp}/missing.toml"],
            "empty",
            1,
            err=["error: there is no setup file at the path given"],
            verdict="refused",
            refusal=("SetupError", "not_found"),
        ),
        "downstream: a setup file that is not TOML": Row(
            ["downstream", "pricing", "--setup", "{fix}/bad/not-toml.toml"],
            "empty",
            1,
            err=None,
            verdict="refused",
            refusal=("SetupError", "not_toml"),
        ),
        "downstream: a setup file that names no system": Row(
            ["downstream", "pricing", "--setup", "{fix}/bad/no-system-name.toml"],
            "empty",
            1,
            err=None,
            verdict="refused",
            refusal=("SetupError", "no_system_name"),
        ),
        "downstream: a declaration that is refused": Row(
            ["downstream", "pricing", "--setup", "{fix}/bad/refused-kind-unknown.toml"],
            "empty",
            1,
            err=None,
            verdict="refused",
            refusal=("InvalidMap", None),
        ),
        "downstream: a map file in the public form": Row(
            ["downstream", "rates", "--map", "{public}"],
            "empty",
            1,
            err=None,
            verdict="refused",
            refusal=("InvalidMap", None),
        ),
        "downstream: a map file that is not there": Row(
            ["downstream", "rates", "--map", "{tmp}/no-map.json"],
            "empty",
            1,
            err=None,
            verdict="refused",
            refusal=("SetupError", "not_found"),
        ),
        "downstream: the working tree with no home name": Row(
            ["downstream", "--working-tree"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "repo_unknown"),
        ),
        "downstream: a pull request with no home name": Row(
            ["downstream", "--pr"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "repo_unknown"),
        ),
        "downstream: a folder that is no checkout": Row(
            ["downstream", "--working-tree", "--here", "cs-agents"],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "not_a_checkout"),
        ),
        "downstream: a commit git does not know": Row(
            ["downstream", "--working-tree", "--since", "nope", "--here", "app"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "rev_unknown"),
        ),
        "downstream: a base git does not know": Row(
            ["downstream", "--pr", "--base", "nope", "--here", "app"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "rev_unknown"),
        ),
        "downstream: no base named and no default recorded": Row(
            ["downstream", "--pr", "--here", "app"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "base_unknown"),
        ),
        "downstream: a base and a head with no merge base": Row(
            ["downstream", "--pr", "--base", "main", "--head", "island", "--here", "app"],
            "history",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "no_merge_base"),
        ),
        "downstream: a head that does not hold the setup file": Row(
            ["downstream", "--pr", "--base", "main", "--head", "nosetup", "--here", "app"],
            "history",
            1,
            err=None,
            verdict="refused",
            refusal=("SetupError", "not_at_head"),
        ),
        "downstream: git gives no answer": Row(
            ["downstream", "--working-tree"],
            "equals",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "git_failed"),
        ),
        "downstream: a partial clone under an older git": Row(
            ["downstream", "--working-tree"],
            "partial",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "partial_clone"),
            env={"PATH": "{older_git}"},
        ),
        "downstream: git absent": Row(
            ["downstream", "--working-tree", "--here", "app"],
            "trio",
            1,
            err=None,
            verdict="refused",
            refusal=("RepoError", "no_git"),
            env={"PATH": "{no_git}"},
        ),
        "downstream: a run layer that is not there": Row(
            ["downstream", "pricing", "--here", "cs-agents", "--layer", "{tmp}/no-layer.json"],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("LayerError", "not_found"),
        ),
        "downstream: a run layer cut short": Row(
            [
                "downstream",
                "pricing",
                "--here",
                "cs-agents",
                "--layer",
                "{fix}/layers/cut-short.json",
            ],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("LayerError", "damaged"),
        ),
        "downstream: another system's run layer": Row(
            [
                "downstream",
                "pricing",
                "--here",
                "cs-agents",
                "--layer",
                "{fix}/layers/other-system.json",
            ],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("LayerError", "other_system"),
        ),
        "downstream: another environment's run layer": Row(
            [
                "downstream",
                "pricing",
                "--here",
                "cs-agents",
                "--layer",
                "{fix}/layers/other-environment.json",
            ],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("LayerError", "other_environment"),
        ),
        "downstream: a run layer with too many runs": Row(
            [
                "downstream",
                "pricing",
                "--here",
                "cs-agents",
                "--layer",
                "{fix}/layers/too-many.json",
            ],
            "demo",
            1,
            err=None,
            verdict="refused",
            refusal=("LayerError", "too_many_runs"),
        ),
        "downstream: a run layer in a newer format": Row(
            ["downstream", "pricing", "--here", "cs-agents", "--layer", "{fix}/layers/newer.json"],
            "demo",
            1,
            err=["error: a file is written in a newer format than this version reads"],
            verdict="refused",
            refusal=("NewerFormat", None),
        ),
        "downstream: help": Row(["downstream", "--help"], "empty", 0, "help"),
        "downstream: help among other words": Row(
            ["downstream", "--working-tree", "--since", "HEAD~1", "-h"], "empty", 0, "help"
        ),
        "downstream: reading the setup file fails in a way nothing names": Row(
            ["downstream", "pricing", "--here", "cs-agents"],
            "demo",
            3,
            err=[c.UNEXPECTED.format("RuntimeError")],
            verdict="failed",
            sabotage="broken-toml",
        ),
    }
    return rows


ROWS = _rows()
NAMES = list(ROWS)


class Places:
    """The folders, files and listeners the rows name, built once for the module."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.cwd: dict[str, Path] = {}
        self.cwd["empty"] = tmp / "empty"
        self.cwd["empty"].mkdir()
        _, repos = b.demo_checkouts(tmp / "demo")
        self.cwd["demo"] = repos["cs-agents"]
        repo = og.Repo(tmp / "pricing-service")
        first, second = repo.commits([Spec({"app.py": "a\n"}), Spec({"app.py": "b\n"}, parent=0)])
        repo.branch(second)
        self.cwd["checkout"] = repo.path
        world = r.World(tmp / "world")
        self.cwd["solo"] = world.build(
            "solo",
            [
                ["setup", "more/solo.toml"],
                ["write", "agent/main.py", "1\n"],
                ["commit", "base"],
                ["settle"],
            ],
        ).root
        self.cwd["trio"] = world.build(
            "app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]]
        ).root
        self.cwd["history"] = r.World(tmp / "history").recipe("history")["app"].root
        equals = r.World(tmp / "equals")
        odd = equals.build(
            "solo",
            [
                ["write", ".gitattributes", "*.py filter=a=b\n"],
                ["setup", "more/solo.toml"],
                ["write", "agent/main.py", "main = 1\n"],
                ["commit", "base"],
            ],
            racy=True,
        )
        odd.config("filter.a=b.clean", equals.marker("equals", True))
        odd.config("filter.a=b.required", "true")
        (odd.root / "agent/main.py").write_text("main = 2\n")
        odd.unsettle()
        self.cwd["equals"] = odd.root
        partial = r.World(tmp / "partial")
        clone = partial.build(
            "solo",
            [
                ["setup", "more/solo.toml"],
                ["write", "agent/main.py", "1\n"],
                ["commit", "base"],
                ["settle"],
            ],
        )
        partial.mark_partial(clone)
        self.cwd["partial"] = clone.root
        older = tmp / "older-git"
        older.mkdir()
        (older / "git").write_text(
            f'#!/bin/sh\nfor word in "$@"; do last=$word; done\nif [ "$last" = version ]; then echo "git version 2.43.0"; exit 0; fi\nexec "{partial.real}" "$@"\n'
        )
        (older / "git").chmod(0o755)
        b.checkout(tmp / "other")
        (tmp / "a-directory").mkdir()
        (tmp / "stored.json").write_text(b.stored_map())
        (tmp / "public.json").write_text(b.stored_map(public=True))
        self.listeners = {status: oh.Listener(status) for status in (204, 301, 404, 500)}
        for listener in self.listeners.values():
            listener.__enter__()
        self.outs = 0
        self.words = {
            "tmp": str(tmp),
            "fix": str(FIX),
            "other": str(tmp / "other"),
            "a_directory": str(tmp / "a-directory"),
            "stored": str(tmp / "stored.json"),
            "public": str(tmp / "public.json"),
            "closed": oh.closed_port_url(),
            "no_git": c.no_git_path(tmp),
            "older_git": f"{older}{os.pathsep}{os.environ.get('PATH', '')}",
            **{f"url{status}": listener.url for status, listener in self.listeners.items()},
        }

    def close(self) -> None:
        for listener in self.listeners.values():
            listener.__exit__(None, None, None)

    def fill(self, word: Any) -> Any:
        if not isinstance(word, str):
            return word
        if "{out}" in word:
            self.outs += 1
            word = word.replace("{out}", str(self.tmp / f"out-{self.outs}.jsonl"))
        return word.format(**self.words) if "{" in word else word

    def run(
        self,
        row: Row,
        *,
        as_json: bool,
        launcher: str,
        more: tuple[str, ...] = (),
        watched: Path | None = None,
    ) -> c.Ran:
        args = [self.fill(a) for a in row.args]
        if as_json:
            args = c.with_json(args) if row.verb else [*args, "--json"]
        args = [*args[:1], *more, *args[1:]]
        env = {k: self.fill(v) for k, v in row.env.items()}
        if row.sabotage is not None:
            c.sabotage(self.tmp, row.sabotage, env)
        if watched is not None:
            c.watch(self.tmp, watched, env)
        return c.process(args, self.cwd[row.cwd], env=env, launcher=launcher)


@pytest.fixture(scope="module")
def places(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Places]:
    made = Places(tmp_path_factory.mktemp("rows"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def cache() -> dict[tuple[str, bool, str], c.Ran]:
    return {}


@pytest.fixture
def ran(places: Places, cache: dict[tuple[str, bool, str], c.Ran]) -> Any:
    """One row's run, made once for the module however many tests read it."""

    def get(name: str, *, as_json: bool = False, launcher: str = "python -m") -> c.Ran:
        key = (name, as_json, launcher)
        if key not in cache:
            cache[key] = places.run(ROWS[name], as_json=as_json, launcher=launcher)
        return cache[key]

    return get


def json_applies(row: Row) -> bool:
    """Whether `--json` can be added to the row's words as a verb's flag."""
    return row.verb is not None


# --- the script and `python -m` ---------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_the_script_and_python_m_write_the_same_output_and_end_with_the_same_exit_code(
    name: str, ran: Any
) -> None:
    for as_json in (False, True) if json_applies(ROWS[name]) else (False,):
        by_module, by_script = (
            ran(name, as_json=as_json),
            ran(name, as_json=as_json, launcher="script"),
        )
        assert by_script.code == by_module.code, (
            f"exit {by_module.code} from python -m, {by_script.code} from the script"
        )
        assert by_script.err == by_module.err, (
            f"standard error differs: {by_module.err[-300:]!r} and {by_script.err[-300:]!r}"
        )
        assert by_script.out == by_module.out, "standard output differs"


# --- the exit codes ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_the_exit_code_is_the_row_s_and_one_of_the_five(name: str, ran: Any) -> None:
    got = ran(name)
    assert got.code == ROWS[name].code, f"exit {got.code}; standard error: {got.err[-300:]!r}"
    assert got.code in c.CODES


def test_the_rows_reach_every_code_but_the_interrupt_s_and_no_other() -> None:
    assert {row.code for row in ROWS.values()} == c.CODES - {130}


@pytest.mark.parametrize("name", [n for n in NAMES if json_applies(ROWS[n])])
def test_json_does_not_change_the_exit_code(name: str, ran: Any) -> None:
    assert ran(name, as_json=True).code == ran(name).code == ROWS[name].code


# --- plain standard output --------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_plain_standard_output_is_the_line_where_there_is_one_and_empty_otherwise(
    name: str, ran: Any
) -> None:
    row, got = ROWS[name], ran(name)
    if row.plain == "empty":
        assert got.out == "", f"standard output got {got.out[:200]!r}"
    elif row.plain == "help":
        assert got.out.startswith("usage: poisson-graph") and got.out.endswith("\n")
    elif row.plain == "version":
        assert got.out.startswith("poisson-graph ") and got.out.count("\n") == 1
    else:
        assert got.out.endswith("\n") and got.out.count("\n") == 1, (
            f"not exactly one line: {got.out[:200]!r}"
        )
        want = "poisson.change/1" if row.verb == "deploy" else "poisson.downstream/1"
        assert json.loads(got.out)["schema"] == want
    if row.code in (1, 2):
        assert got.out == "", "a refusal and wrong arguments print nothing on standard output"


# --- standard error ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_standard_error_is_the_row_s_lines_each_in_one_of_the_four_shapes(
    name: str, ran: Any
) -> None:
    row, got = ROWS[name], ran(name)
    found = c.check_lines(got.err)
    if row.err is not None:
        assert found == row.err
        return
    assert found and found[0].startswith("error: ") and len(found[0]) > len("error: ")
    following = found[1:]
    if row.code == 2:
        assert following == [ERR_DOWNSTREAM], (
            "wrong arguments are followed by the verb's help command"
        )
    elif row.refusal is not None and row.refusal[1] == "repo_unknown":
        assert following == [ERR_DOWNSTREAM], (
            "the refusal for a missing home name is followed by the help command"
        )
    else:
        assert following == [], f"more than the one error line: {found}"


@pytest.mark.parametrize("name", [n for n in NAMES if json_applies(ROWS[n])])
def test_standard_error_is_the_same_with_json(name: str, ran: Any) -> None:
    assert ran(name, as_json=True).err == ran(name).err


@pytest.mark.parametrize("name", [n for n in NAMES if ROWS[n].sabotage])
def test_a_failure_nothing_names_prints_one_line_with_the_exception_s_class_and_none_of_its_words(
    name: str, ran: Any
) -> None:
    for as_json in (False, True):
        got = ran(name, as_json=as_json)
        assert got.code == 3
        assert "Traceback" not in got.err and c.MARK not in got.err and c.MARK not in got.out
        assert got.err == c.UNEXPECTED.format("RuntimeError") + "\n"


# --- the documents ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", [n for n in NAMES if json_applies(ROWS[n])])
def test_under_json_standard_output_is_one_document_of_the_verb_s_schema_or_nothing_on_exit_2(
    name: str, ran: Any
) -> None:
    row, got = ROWS[name], ran(name, as_json=True)
    if row.plain == "help":
        assert got.out == ran(name).out and got.out.startswith("usage: poisson-graph"), (
            "help prints the same with --json, and no document"
        )
        return
    if row.code == 2:
        assert got.out == "", "exit 2 prints no document"
        return
    document = c.check_document(str(row.verb), got)
    assert document["verdict"] == row.verdict
    plain = ran(name)
    if row.plain == "line":
        key = "record" if row.verb == "deploy" else "answer"
        assert c.inner(got.out[:-1], key) + "\n" == plain.out, (
            f"{key} is not the text plain mode prints"
        )
    else:
        assert "record" not in document and "answer" not in document
    if row.refusal is not None:
        kind, reason = row.refusal
        assert document["reason"] == reason
        if row.verb == "downstream":
            assert document["class"] == kind


@pytest.mark.parametrize(
    "name",
    [
        "version with --json after it",
        "--json before a verb",
        "--json before --help",
        "no word",
        "a word that is not UTF-8 text",
    ],
)
def test_with_no_verb_no_document_is_printed(name: str, ran: Any) -> None:
    got = ran(name)
    assert "poisson-graph.deploy/1" not in got.out and "poisson-graph.downstream/1" not in got.out
    if ROWS[name].code == 2:
        assert got.out == ""


def test_the_rows_reach_every_verdict_but_stopped() -> None:
    for verb in c.VERBS:
        reached = {row.verdict for row in ROWS.values() if row.verb == verb and row.verdict}
        assert reached == set(c.VERDICTS[verb]) - {"stopped"}, verb


# --- `downstream` opens no connection and writes nothing ----------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        n
        for n in NAMES
        if ROWS[n].verb == "downstream" and all(isinstance(a, str) for a in ROWS[n].args)
    ],
)
def test_downstream_opens_no_connection_and_writes_nothing_on_any_row_with_json_and_debug_too(
    name: str, places: Places, ran: Any
) -> None:
    """Every file opened for writing, every folder or file made, renamed or removed and every
    socket call the command's own process makes is written down by an audit hook."""
    for as_json, more in ((False, ()), (True, ()), (False, ("--debug",)), (True, ("--debug",))):
        log = places.tmp / "watched.log"
        log.write_text("")
        got = places.run(ROWS[name], as_json=as_json, launcher="python -m", more=more, watched=log)
        assert got.code == ROWS[name].code, got.err[-300:]
        assert log.read_text() == "", (
            f"with {'--json ' if as_json else ''}{' '.join(more)}: {log.read_text()[:400]}"
        )
        if not more:
            assert (got.out, got.err) == (
                ran(name, as_json=as_json).out,
                ran(name, as_json=as_json).err,
            ), "watching changed what the command printed"


def test_the_watch_does_see_a_file_written_and_a_connection_opened(places: Places) -> None:
    """The control: `deploy` with `--out` and `--to` leaves both in the log."""
    log = places.tmp / "watched-control.log"
    log.write_text("")
    row = Row(
        [
            *c.DEPLOY,
            "--commit",
            c.A,
            "--out",
            "{out}",
            "--to",
            "{url204}",
            "--secret-env",
            c.SECRET_ENV,
        ],
        "empty",
        0,
        env={c.SECRET_ENV: c.SECRET},
    )
    assert places.run(row, as_json=False, launcher="python -m", watched=log).code == 0
    seen = log.read_text()
    assert "open " in seen and "socket.connect" in seen, seen
