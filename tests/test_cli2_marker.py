"""No command document's `sentence` or `next` holds a path, a URL, a ref, a secret, a value read
from a file or anything git printed.

The markers are the ones the downstream marker test and the sources' marker test plant: a
checkout in a marked folder, on a marked branch, with marked commit messages, file names, a
marked setup file and run layer; a marked secret, token and spool. Every document `--json`
prints for them is searched: its sentence, its `next`, and, where it holds no answer or record,
the whole of it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests import cli2_helpers as c
from tests import own_helpers as oh
from tests import test_cs2_marker as sources
from tests import test_dwn1_marker as downstream
from tests.own_helpers import SECRET_ENV, at, iso

planted = downstream.planted
PROMPT, PAYLOAD, PATH, KEY, BRANCH = (
    downstream.PROMPT,
    downstream.PAYLOAD,
    downstream.PATH,
    downstream.KEY,
    downstream.BRANCH,
)


def test_no_downstream_document_s_sentence_or_next_holds_a_marker_a_path_a_ref_or_git_s_words(
    planted: dict[str, Any], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    home, layer, tmp = planted["home"], planted["layer"], planted["tmp"]
    bad = tmp / "MARKED-PATH-77aa" / "bad"
    bad.mkdir()
    (bad / "not-toml.toml").write_text(f"{PROMPT} = = {KEY}\n")
    (bad / "damaged.json").write_text(layer.read_text()[:-30])
    monkeypatch.chdir(home.root)
    runs: list[tuple[list[Any], str]] = [
        (["pricing", "--here", "cs-agents", "--layer", layer], "answered"),
        ([PROMPT, "--here", "cs-agents"], "no match"),
        (["--working-tree", "--here", "cs-agents"], "answered"),
        (["--pr", "--base", BRANCH, "--here", "cs-agents"], "answered"),
        (["--file", PATH, "--file", "docs/MARKED-PATH-77aa.md", "--here", "cs-agents"], "answered"),
        (["pricing", "--setup", bad / "not-toml.toml"], "refused"),
        (["pricing", "--setup", tmp / "MARKED-PATH-77aa" / "none.toml"], "refused"),
        (["pricing", "--here", "cs-agents", "--layer", bad / "damaged.json"], "refused"),
        (["pricing", "--here", "cs-agents", "--layer", tmp / f"{KEY}.json"], "refused"),
        (
            ["--working-tree", "--since", "MARKED-PATH-77aa-no-such", "--here", "cs-agents"],
            "refused",
        ),
        (["--pr", "--head", "MARKEDKEY5c3a9f", "--here", "cs-agents"], "refused"),
        (["--working-tree"], "refused"),
    ]
    seen = set()
    for args, verdict in runs:
        got = c.main(capsys, "downstream", "--json", *args)
        document = c.check_document("downstream", got)
        assert document["verdict"] == verdict, (args, got.err)
        told = document["sentence"] + "\n" + "\n".join(document["next"])
        downstream.clean(told, f"the sentence of {args[:2]}")
        downstream.no_git_words(told, f"the sentence of {args[:2]}")
        assert str(tmp) not in told and BRANCH not in told and "/" not in told
        if "answer" not in document:
            downstream.clean(got.out, f"the document of {args[:2]}")
            assert str(tmp) not in got.out
        seen.add((verdict, document.get("class"), document.get("reason")))
    assert len(seen) >= 6
    for args in (
        ["pricing", "--here", PROMPT],
        ["pricing", f"--{KEY}"],
        ["--path", f"{KEY}:../x.py"],
        [PROMPT, PAYLOAD],
    ):
        got = c.main(capsys, "downstream", "--json", *args)
        assert (got.code, got.out) == (2, "")
        downstream.clean(got.err, f"standard error of {args[:2]}")


def test_no_downstream_failure_or_stop_document_holds_a_marker(
    planted: dict[str, Any], tmp_path: Path
) -> None:
    home = planted["home"]
    for words in (
        ["downstream", "--json", PROMPT, "--here", "cs-agents"],
        ["downstream", "--json", "--file", PATH, "--here", "cs-agents"],
    ):
        failed = c.process(words, home.root, env=c.sabotage(tmp_path, "broken-toml", {}))
        assert failed.code == 3 and c.check_document("downstream", failed)["verdict"] == "failed"
        downstream.clean(failed.out + failed.err, "a failure's document and line")
        stopped = c.interrupt(
            words,
            home.root,
            c.sabotage(tmp_path, "slow-import", {}),
            tmp_path / f"ready-{len(words)}",
        )
        assert (
            stopped.code == 130 and c.check_document("downstream", stopped)["verdict"] == "stopped"
        )
        downstream.clean(stopped.out + stopped.err, "a stop's document and line")
        assert str(planted["tmp"]) not in failed.out + failed.err + stopped.out + stopped.err


def test_no_deploy_document_s_sentence_or_next_holds_a_marker_a_url_or_the_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    case, markers = sources.planted(monkeypatch, tmp_path)
    repo = sources.command_checkout(case)
    base = ("--json", "--service", "agent", "--environment", "production", "--at", iso(at(5)))
    env = {SECRET_ENV: sources.SECRET, "GITHUB_TOKEN": sources.TOKEN}
    a_directory = tmp_path / f"out-{sources.SPOOL}"
    a_directory.mkdir()
    out = tmp_path / f"deploys-{sources.SPOOL}.jsonl"
    closed = f"{oh.closed_port_url()}?token={sources.TOKEN}"
    with oh.Listener(500) as failing, oh.Listener() as taking:
        runs = {
            "reported": oh.deploy(
                *base,
                "--out",
                str(out),
                "--to",
                f"{taking.url}?token={sources.TOKEN}",
                "--secret-env",
                SECRET_ENV,
                cwd=repo.path,
                env=env,
            ),
            "nothing changed": oh.deploy(
                *base, "--commit", "HEAD", "--before", "HEAD", cwd=repo.path, env=env
            ),
            "refused": oh.deploy(
                *base, "--commit", f"no-such-{sources.BODY}", cwd=repo.path, env=env
            ),
            "refused, no secret": oh.deploy(
                *base,
                "--to",
                closed,
                "--secret-env",
                "POISSON_TEST_UNSET_SECRET",
                cwd=repo.path,
                env=env,
            ),
            "not delivered": oh.deploy(
                *base, "--to", closed, "--secret-env", SECRET_ENV, cwd=repo.path, env=env
            ),
            "not delivered, answered 500": oh.deploy(
                *base,
                "--to",
                f"{failing.url}?token={sources.TOKEN}",
                "--secret-env",
                SECRET_ENV,
                cwd=repo.path,
                env=env,
            ),
            "not delivered, the file": oh.deploy(
                *base, "--out", str(a_directory), cwd=repo.path, env=env
            ),
            "not delivered, both": oh.deploy(
                *base,
                "--out",
                str(a_directory),
                "--to",
                closed,
                "--secret-env",
                SECRET_ENV,
                cwd=repo.path,
                env=env,
            ),
        }
    for label, done in runs.items():
        ran = c.Ran(done.returncode, done.stdout.decode(), done.stderr.decode())
        document = c.check_document("deploy", ran)
        assert document["verdict"] == label.split(",")[0], (label, ran.err)
        told = document["sentence"] + "\n" + "\n".join(document["next"])
        oh.assert_no_marker(
            markers, told, ran.err, json.dumps({k: v for k, v in document.items() if k != "record"})
        )
        assert (
            str(tmp_path) not in told
            and "127.0.0.1" not in told
            and "http" not in told
            and "/" not in told
        )
        oh.assert_no_marker(markers, ran.out)
