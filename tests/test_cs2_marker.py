"""The marker test of the branch, setup and pipeline sources and the command: CS2.2 and CS2.39.

A marker is planted in a prompt file, a tool schema file, a config value, an index file, every
commit's message, author and email, a declared file's path, a service's path, the clone's path, a
branch's name, a remote's URL, the push secret, the hash key, a GitHub token, a push body, a spool
directory's name, and what a scripted `git` writes to its error stream. No marker may appear in
`to_json` of any change, in any `Pin`, in `to_json(public(c))`, in any log record at any level, in
the text of any exception (with everything chained beneath it), or in anything the sources or the
command print.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_helpers import (
    HASH_KEY_ENV,
    SECRET_ENV,
    at,
    body_of,
    deploy,
    iso,
    line,
    signed,
    spool_of,
)


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


SECRET = "MARK7PUSHSECRET7Q"
HASH_KEY = "MARK7HASHKEY7Q"
TOKEN = "MARK7GITHUBTOKEN7Q"
BODY = "MARK7PUSHBODY7Q"
SPOOL = "MARK7SPOOL7Q"
STDERR = "MARK7GITSTDERR7Q"
EXTRA = [SECRET, HASH_KEY, TOKEN, BODY, SPOOL, STDERR]


def planted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[cases.Case, list[str]]:
    case = cases.marked(tmp_path)
    monkeypatch.setenv(SECRET_ENV, SECRET)
    monkeypatch.setenv(HASH_KEY_ENV, HASH_KEY)
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "POISSON_GITHUB_TOKEN"):
        monkeypatch.setenv(name, TOKEN)
    return case, [*case.notes["markers"], *EXTRA]


def marked_lines(case: cases.Case) -> list[str]:
    c0, c1, c2 = (case.ids[f"c{n}"] for n in range(3))
    with_note = json.loads(line(c2, 2, service="agent", before=c1, id="run-2"))
    with_note["note"] = BODY  # a key the reader ignores, as a sender that adds its own might write
    with_note["sightings"][0]["log_url"] = f"https://ci.example.invalid/{BODY}"
    return [
        line(c1, 1, service="agent", before=c0, id="run-1"),
        json.dumps(with_note),
        line("e" * 40, 3, service="unmapped", id="run-3"),
    ]


def everything(loaded: Any, changes: tuple[Any, ...]) -> str:
    """Every text a source's changes can leave by: each as JSON, in its public form, and its pins."""
    pins = [pu.run_pin(loaded, change=c, side=side) for c in changes for side in sorted(c.pinnable)]
    assert all(pin is not None for pin in pins)
    return oh.emitted_by(changes, pins, [repr(pin) for pin in pins])


def failure_text(got: Any) -> str:
    """Everything an instrument error shows: the intake, the error, and what the source raised beneath it."""
    assert got.error is not None and got.changes == ()
    return "\n".join([h.everything_in(got), repr(got), oh.raised_text(got.error)])


# --- CS2.2: what the sources emit ------------------------------------------------------------------------


def test_cs2_02_no_marker_is_in_anything_the_branch_source_emits_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    with oh.all_logs(monkeypatch) as logs:
        loaded = oh.branch(case.registry)
        changes = oh.polled(loaded)
        text = everything(loaded, changes) + h.everything_in(oh.intake(loaded))
    assert len(changes) == 3 and all(c.pinnable == oh.BOTH for c in changes)
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr(), repr(loaded.info))


@pytest.mark.parametrize("keyed", [False, True], ids=["plain", "keyed"])
def test_cs2_02_no_marker_is_in_anything_the_setup_source_emits_or_logs(
    keyed: bool,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    with oh.all_logs(monkeypatch) as logs:
        loaded = oh.setup(case.registry, **({"hash_key_env": HASH_KEY_ENV} if keyed else {}))
        changes = oh.polled(loaded)
        text = everything(loaded, changes) + h.everything_in(oh.intake(loaded))
    assert len(changes) == 12 and {c.kind for c in changes} == {
        "prompt",
        "tool_schema",
        "config",
        "index",
    }
    assert all(
        c.after.startswith("hmac-sha256:" if keyed else "sha256:")
        for c in changes
        if c.kind != "index"
    )
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr(), repr(loaded.info))


def test_cs2_02_no_marker_is_in_anything_the_pipeline_source_emits_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    lines = marked_lines(case)
    spool = spool_of(tmp_path / f"spool-{SPOOL}", deploys=lines)
    body = body_of(*lines)
    assert BODY.encode() in body
    with oh.all_logs(monkeypatch) as logs:
        loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV, spool=str(spool))
        by_poll = oh.polled(loaded)
        by_push = oh.received(loaded, body, signed(body, SECRET))
        turned_away = pu.run_receive(
            loaded,
            headers={"Poisson-Signature": f"v1={BODY}", "Authorization": f"Bearer {TOKEN}"},
            body=body,
        )
        text = (
            everything(loaded, by_poll)
            + everything(loaded, by_push)
            + h.everything_in(turned_away)
            + repr(turned_away)
        )
    assert len(by_poll) == len(by_push) == 3
    oh.assert_rejected(turned_away)
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr(), repr(loaded.info))


# --- CS2.2, CS2.39: what a failure says ---------------------------------------------------------------


def break_the_ref(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    case.repos[0].git("update-ref", "-d", og.WATCHED)
    return case.registry


def break_the_log(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    case.repos[0].log_path().unlink()
    return case.registry


def break_the_clone(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    shutil.rmtree(case.repos[0].dot_git)
    return case.registry


def remove_the_clone(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    shutil.rmtree(case.repos[0].path)
    return case.registry


def fetch_a_remote_that_is_not_there(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    gone = tmp_path / f"remote-{cases.MARKERS['url']}" / "repo.git"
    case.repos[0].git("remote", "set-url", "origin", str(gone))
    return [{**case.registry[0], "fetch": "origin"}]


def fetch_a_remote_nobody_named(case: cases.Case, tmp_path: Path) -> list[dict[str, Any]]:
    return [{**case.registry[0], "fetch": f"upstream-{cases.MARKERS['url']}"}]


BREAKS = {
    "no-ref": break_the_ref,
    "no-log": break_the_log,
    "not-a-repo": break_the_clone,
    "no-clone": remove_the_clone,
    "a-remote-that-is-not-there": fetch_a_remote_that_is_not_there,
    "a-remote-nobody-named": fetch_a_remote_nobody_named,
}


@pytest.mark.parametrize("which", ["branch", "setup"])
@pytest.mark.parametrize("broken", sorted(BREAKS))
def test_cs2_39_no_exception_and_no_log_record_of_a_failed_poll_holds_a_path_a_url_or_any_content(
    broken: str,
    which: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    registry = BREAKS[broken](case, tmp_path)
    with oh.all_logs(monkeypatch) as logs:
        loaded = (
            oh.branch(registry)
            if which == "branch"
            else oh.setup(registry, hash_key_env=HASH_KEY_ENV)
        )
        text = failure_text(oh.intake(loaded))
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr())


def test_cs2_39_a_declared_file_that_does_not_parse_fails_without_showing_what_it_holds(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    r = case.repos[0]
    broken = dict(r.trees[case.ids["c3"]])
    broken["index/build.json"] = ('{"index": {"build": "' + cases.MARKERS["index"]).encode()
    r.move(r.commit(broken, parent=case.ids["c3"]), at(4))
    with oh.all_logs(monkeypatch) as logs:
        text = failure_text(oh.intake(oh.setup(case.registry)))
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr())


def test_cs2_39_a_hash_key_that_is_empty_fails_without_showing_a_file_or_a_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    monkeypatch.setenv(HASH_KEY_ENV, "")
    with oh.all_logs(monkeypatch) as logs:
        text = failure_text(oh.intake(oh.setup(case.registry, hash_key_env=HASH_KEY_ENV)))
    oh.assert_no_marker(markers, text, logs.text(), *capfd.readouterr())


BAD = f"this is not a report line {BODY}"


@pytest.mark.parametrize("bad", ["not-a-line", "a-marked-id", "a-short-id-nobody-holds"])
def test_cs2_39_a_bad_report_line_fails_without_showing_the_line(
    bad: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    text = {
        "not-a-line": BAD,
        "a-marked-id": line(BODY, 1, service="agent"),  # where a commit's id should be
        "a-short-id-nobody-holds": json.dumps(
            {**json.loads(line("0ddba11", 1, service="agent")), "note": BODY}
        ),
    }[bad]
    lines = [line(case.ids["c1"], 1, service="agent"), text]
    spool = spool_of(tmp_path / f"spool-{SPOOL}", deploys=lines)
    body = body_of(*lines)
    with oh.all_logs(monkeypatch) as logs:
        loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV, spool=str(spool))
        shown = failure_text(oh.intake(loaded)) + failure_text(
            pu.run_receive(loaded, headers=signed(body, SECRET), body=body)
        )
    oh.assert_no_marker(markers, shown, logs.text(), *capfd.readouterr())


@pytest.mark.parametrize(
    "broken", ["no-spool", "a-file-that-cannot-be-read", "no-secret", "too-long", "not-utf-8"]
)
def test_cs2_39_the_pipeline_source_s_other_failures_show_no_path_no_secret_and_no_body(
    broken: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    good = line(case.ids["c1"], 1, service="agent")
    spool = spool_of(tmp_path / f"spool-{SPOOL}", **{f"deploys-{SPOOL}": [good]})
    loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV, spool=str(spool))
    body = body_of(good, json.dumps({**json.loads(good), "note": BODY}))
    locked = spool / f"deploys-{SPOOL}.jsonl"
    with oh.all_logs(monkeypatch) as logs:
        try:
            if broken == "no-spool":
                shutil.rmtree(spool)
                shown = failure_text(oh.intake(loaded))
            elif broken == "a-file-that-cannot-be-read":
                locked.chmod(0o000)
                shown = failure_text(oh.intake(loaded))
            elif broken == "no-secret":
                monkeypatch.setenv(SECRET_ENV, "")
                shown = failure_text(
                    pu.run_receive(loaded, headers=signed(body, SECRET), body=body)
                )
            elif broken == "too-long":
                long = body + (BODY.encode() + b" ") * 70000
                shown = failure_text(
                    pu.run_receive(loaded, headers=signed(long, SECRET), body=long)
                )
            else:
                raw = body + BODY.encode() + b"\xff\n"
                shown = failure_text(pu.run_receive(loaded, headers=signed(raw, SECRET), body=raw))
        finally:
            if locked.exists():
                locked.chmod(0o644)
    oh.assert_no_marker(markers, shown, logs.text(), *capfd.readouterr())


@pytest.mark.parametrize("mode", ["fail", "noisy"])
@pytest.mark.parametrize("which", ["branch", "setup", "pipeline"])
def test_cs2_39_nothing_git_writes_to_its_error_stream_is_copied_anywhere(
    which: str, mode: str, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path / "w")
    markers = [*case.notes["markers"], *EXTRA]
    log = tmp_path / "git.log"
    path = f"{og.scripted_git(tmp_path / 'bin', log=log, mode=mode, marker=STDERR)}:{os.environ['PATH']}"
    env = {"PATH": path, SECRET_ENV: SECRET, HASH_KEY_ENV: HASH_KEY, "GITHUB_TOKEN": TOKEN}
    if which == "pipeline":
        # a short id, so the source must ask git
        lines = [line(case.ids["c1"][:12], 1, service="agent", before=case.ids["c0"][:12])]
        settings: dict[str, Any] = {
            "repos": case.registry,
            "spool": str(spool_of(tmp_path / "spool", deploys=lines)),
        }
    else:
        settings = {"repos": case.registry}
    spec = {"branch": oh.BRANCH, "setup": oh.SETUP_SOURCE, "pipeline": oh.PIPELINE}[which]
    seen = oh.probe(tmp_path, spec, settings, [oh.poll_call()], env=env, pins=True)
    assert seen["load_error"] is None, seen["load_error"]
    (result,) = seen["results"]
    assert og.calls(log), "the source ran the scripted git"
    if mode == "fail":
        assert (
            result["error"] is not None and result["changes"] == [] and result["covered"] is False
        )
    shown = (
        json.dumps(result) + "\n".join(seen["logs"]) + seen["printed"] + json.dumps(seen["pins"])
    )
    oh.assert_no_marker(markers, shown)


# --- CS2.2: what the command prints ---------------------------------------------------------------------


def command_checkout(case: cases.Case) -> og.Repo:
    r = case.repos[0]
    r.branch(case.ids["c3"])
    return r


def test_cs2_02_no_marker_is_in_anything_the_command_prints_when_it_works(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    r = command_checkout(case)
    base = ("--service", "agent", "--environment", "production", "--at", iso(at(5)))
    out = tmp_path / f"spool-{SPOOL}" / "deploys.jsonl"
    out.parent.mkdir()
    env = {SECRET_ENV: SECRET, "GITHUB_TOKEN": TOKEN, HASH_KEY_ENV: HASH_KEY}
    with oh.Listener() as listener:
        url = f"{listener.url}?token={TOKEN}"
        runs = [
            deploy(*base, cwd=r.path, env=env),
            deploy(*base, "--before", "HEAD~1", "--out", str(out), cwd=r.path, env=env),
            deploy(
                *base,
                "--commit",
                f"origin/{cases.MARKERS['branch']}",
                "--to",
                url,
                "--secret-env",
                SECRET_ENV,
                cwd=r.path,
                env=env,
            ),
            deploy(*base, "--before", "HEAD", cwd=r.path, env=env),
        ]
    assert [done.returncode for done in runs] == [0, 0, 0, 0], [oh.said(done) for done in runs]
    assert oh.the_line(runs[2]).after == case.ids["c0"], (
        "the branch with a marker in its name was resolved"
    )
    assert len(listener.requests) == 1
    oh.assert_no_marker(markers, *[oh.said(done) for done in runs])
    oh.assert_no_marker(
        markers,
        listener.requests[0]["body"].decode(),
        json.dumps(listener.requests[0]["headers"]),
        out.read_text(),
    )


def test_cs2_02_no_marker_is_in_anything_the_command_prints_when_it_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case, markers = planted(monkeypatch, tmp_path)
    r = command_checkout(case)
    base = ("--service", "agent", "--environment", "production", "--at", iso(at(5)))
    env = {SECRET_ENV: SECRET, "GITHUB_TOKEN": TOKEN}
    a_directory = tmp_path / f"out-{SPOOL}"
    a_directory.mkdir()
    closed = f"{oh.closed_port_url()}?token={TOKEN}"
    with oh.Listener(500) as listener:
        runs = {
            3: deploy(*base, "--commit", f"no-such-{BODY}", cwd=r.path, env=env),
            4: deploy(*base, "--to", closed, "--secret-env", SECRET_ENV, cwd=r.path, env=env),
            44: deploy(
                *base,
                "--to",
                f"{listener.url}?token={TOKEN}",
                "--secret-env",
                SECRET_ENV,
                cwd=r.path,
                env=env,
            ),
            444: deploy(*base, "--out", str(a_directory), cwd=r.path, env=env),
            5: deploy(
                *base,
                "--to",
                closed,
                "--secret-env",
                "POISSON_TEST_UNSET_SECRET",
                cwd=r.path,
                env=env,
            ),
        }
    assert {code: done.returncode for code, done in runs.items()} == {
        3: 1,
        4: 3,
        44: 3,
        444: 3,
        5: 1,
    }
    oh.assert_no_marker(markers, *[oh.said(done) for done in runs.values()])
