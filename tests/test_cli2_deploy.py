"""`poisson-graph deploy`: what it refuses before anything is made, what it does when a delivery
fails, the order of its checks, the secret's bytes, and the document `--json` prints.

- A refusal (an unset secret, a commit that does not resolve) writes no file and sends no request.
- With `--out` and `--to` both given and one failing, the other is still done, the exit code is 3
  and the report line is on plain standard output.
- The secret is checked before git is run.
- A secret that is not UTF-8 text signs with the variable's own bytes.
- Under `--json` the document's `record` is the report line's exact text, the last key; `--out`
  and `--to` get the same bytes with and without `--json`; `delivered` says what was done.
- The report line is still read by the pipeline source, and a command document is never read as a
  report line or as a change.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import cli2_helpers as c
from tests import helpers as h
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec

FULL = [*c.DEPLOY, "--commit", c.A, "--before", c.B, "--id", "run-7"]
SECRET = ["--secret-env", c.SECRET_ENV]
WITH_SECRET = {c.SECRET_ENV: c.SECRET}
GIT_RAN = """#!/bin/sh
echo ran >> "$GRAPH_TEST_GIT_RAN"
exit 1
"""


@pytest.fixture
def empty(tmp_path: Path) -> Path:
    folder = tmp_path / "empty"
    folder.mkdir()
    return folder


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    repo = og.Repo(tmp_path / "pricing-service")
    _first, second = repo.commits([Spec({"app.py": "a\n"}), Spec({"app.py": "b\n"}, parent=0)])
    repo.branch(second)
    return repo.path


def record_of(ran: c.Ran) -> str:
    """The report line's text inside a document."""
    return c.inner(ran.out[:-1], "record")


# --- a refusal makes nothing --------------------------------------------------------------------------


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "the secret is unset",
        "the secret is empty",
        "a name outside a checkout",
        "a short id outside a checkout",
    ],
)
def test_a_refusal_exits_1_with_no_line_no_file_written_and_no_request_sent(
    case: str, as_json: bool, empty: Path, tmp_path: Path
) -> None:
    out = tmp_path / "deploys.jsonl"
    with oh.Listener() as listener:
        words = [*c.DEPLOY, "--out", out, "--to", listener.url, *SECRET]
        env = dict(WITH_SECRET)
        if case == "the secret is unset":
            words, env = [*words, "--commit", c.A], {}
        elif case == "the secret is empty":
            words, env = [*words, "--commit", c.A], {c.SECRET_ENV: ""}
        elif case == "a name outside a checkout":
            words = [*words, "--commit", "main"]
        else:
            words = [*words, "--commit", c.A, "--before", c.B[:10]]
        ran = c.process(c.with_json(words) if as_json else words, empty, env=env)
        assert ran.code == 1, ran.err
        assert listener.requests == [], "a request was sent"
    assert not out.exists(), "a file was written"
    if as_json:
        document = c.check_document("deploy", ran)
        assert document["verdict"] == "refused" and document["reason"] == (
            "no_secret" if "secret" in case else "unresolved"
        )
    else:
        assert ran.out == ""


# --- the order of the checks -------------------------------------------------------------------------


@pytest.mark.parametrize("as_json", [False, True])
def test_the_secret_is_checked_before_the_commits_and_git_is_not_run(
    as_json: bool, checkout: Path, tmp_path: Path
) -> None:
    ran_file = tmp_path / "git-ran"
    env = c.stand_in_git(tmp_path, {"GRAPH_TEST_GIT_RAN": str(ran_file)}, GIT_RAN)
    words = [*c.DEPLOY, "--commit", "no-such-branch", "--to", oh.closed_port_url(), *SECRET]
    ran = c.process(c.with_json(words) if as_json else words, checkout, env=env)
    assert ran.code == 1 and c.check_lines(ran.err) == [f"error: {c.NO_SECRET}"]
    assert not ran_file.exists(), "git was run before the secret was read"
    if as_json:
        assert c.check_document("deploy", ran)["reason"] == "no_secret"
    control = c.process([*c.DEPLOY, "--commit", "no-such-branch"], checkout, env=env)
    assert control.code == 1 and ran_file.exists(), (
        "the control: with no secret asked for, the stand-in git is the one run"
    )


def test_wrong_arguments_are_found_before_the_secret(empty: Path) -> None:
    ran = c.process(
        [*c.DEPLOY, "--commit", c.A, "--fraction", "2", "--to", oh.closed_port_url(), *SECRET],
        empty,
    )
    assert (
        ran.code == 2
        and ran.out == ""
        and c.check_lines(ran.err)[0] == "error: --fraction is not in (0, 1]"
    )


def test_with_git_absent_a_full_id_is_reported_and_any_other_name_is_unresolved_never_no_git(
    checkout: Path, tmp_path: Path
) -> None:
    env = {"PATH": c.no_git_path(tmp_path)}
    reported = c.process(c.with_json([*c.DEPLOY, "--commit", c.A]), checkout, env=env)
    assert reported.code == 0 and c.check_document("deploy", reported)["record"]["after"] == c.A
    for name in ("main", "HEAD", c.A[:12]):
        refused = c.process(c.with_json([*c.DEPLOY, "--commit", name]), checkout, env=env)
        document = c.check_document("deploy", refused)
        assert refused.code == 1 and document["reason"] == "unresolved"
        assert document["sentence"] == "--commit must be a full commit id outside a git checkout"
        assert "no_git" not in refused.out + refused.err


# --- a delivery that fails ---------------------------------------------------------------------------


@pytest.mark.parametrize("as_json", [False, True])
def test_with_out_failing_the_post_is_still_sent_and_the_exit_code_is_3(
    as_json: bool, empty: Path, tmp_path: Path
) -> None:
    plain = c.process(FULL, empty)
    assert plain.code == 0
    with oh.Listener() as listener:
        words = [*FULL, "--out", tmp_path, "--to", listener.url, *SECRET]
        ran = c.process(c.with_json(words) if as_json else words, empty, env=WITH_SECRET)
        assert [request["body"] for request in listener.requests] == [plain.out.encode()], (
            "the POST was not sent, or not with the report line"
        )
    assert ran.code == 3 and c.check_lines(ran.err) == [c.OUT_FAILED]
    if as_json:
        document = c.check_document("deploy", ran)
        assert document["verdict"] == "not delivered" and document["delivered"] == {
            "out": False,
            "to": True,
        }
        assert record_of(ran) + "\n" == plain.out
    else:
        assert ran.out == plain.out, "the report line is kept on standard output"


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("status", [None, 302, 400, 503])
def test_with_the_post_failing_the_file_is_still_appended_and_the_exit_code_is_3(
    status: int | None, as_json: bool, empty: Path, tmp_path: Path
) -> None:
    plain = c.process(FULL, empty)
    out = tmp_path / "deploys.jsonl"
    out.write_text("an earlier line\n")
    listener = oh.Listener(status) if status is not None else None
    if listener is not None:
        listener.__enter__()
    try:
        url = listener.url if listener is not None else oh.closed_port_url()
        words = [*FULL, "--out", out, "--to", url, *SECRET]
        ran = c.process(c.with_json(words) if as_json else words, empty, env=WITH_SECRET)
    finally:
        if listener is not None:
            listener.__exit__(None, None, None)
    assert out.read_text() == "an earlier line\n" + plain.out, (
        "the file was not appended to with the report line"
    )
    assert ran.code == 3 and c.check_lines(ran.err) == [c.TO_FAILED]
    if as_json:
        document = c.check_document("deploy", ran)
        assert document["verdict"] == "not delivered" and document["delivered"] == {
            "out": True,
            "to": False,
        }
    else:
        assert ran.out == plain.out


def test_with_both_failing_the_file_s_line_comes_before_the_url_s(
    empty: Path, tmp_path: Path
) -> None:
    words = [*FULL, "--to", oh.closed_port_url(), *SECRET, "--out", tmp_path]
    for ran in (
        c.process(words, empty, env=WITH_SECRET),
        c.process(c.with_json(words), empty, env=WITH_SECRET),
    ):
        assert ran.code == 3 and c.check_lines(ran.err) == [c.OUT_FAILED, c.TO_FAILED]


# --- delivered, over the nine combinations ------------------------------------------------------------

STATES = (None, True, False)


@pytest.mark.parametrize("to", STATES, ids=lambda s: f"to-{s}")
@pytest.mark.parametrize("out", STATES, ids=lambda s: f"out-{s}")
def test_delivered_is_null_for_a_delivery_not_asked_for_true_for_one_done_and_false_for_one_that_failed(
    out: bool | None, to: bool | None, empty: Path, tmp_path: Path
) -> None:
    words: list[Any] = list(FULL)
    if out is not None:
        words += ["--out", tmp_path / "deploys.jsonl" if out else tmp_path]
    with oh.Listener() as listener:
        if to is not None:
            words += ["--to", listener.url if to else oh.closed_port_url(), *SECRET]
        ran = c.process(c.with_json(words), empty, env=WITH_SECRET)
    document = c.check_document("deploy", ran)
    assert document["delivered"] == {"out": out, "to": to}
    failed = False in (out, to)
    assert ran.code == (3 if failed else 0) and document["verdict"] == (
        "not delivered" if failed else "reported"
    )
    assert document["sentence"] == (
        c.NOT_DELIVERED[(out, to)]
        if failed
        else f"one code deploy of pricing to production at {c.A[:12]}"
    )
    assert c.inner(ran.out[:-1], "delivered").startswith(
        json.dumps({"out": out, "to": to}, separators=(", ", ": ")) + ', "record": '
    )


# --- the document and the bytes delivered --------------------------------------------------------------

SHAPES = [
    [*c.DEPLOY, "--commit", c.A],
    FULL,
    [*c.DEPLOY, "--commit", c.A, "--fraction", "0.25", "--random", "yes", "--id", "canary-1.b"],
    [
        "deploy",
        "--service",
        "billing.api",
        "--environment",
        "staging",
        "--at",
        "2026-11-12T14:05:00.250+01:00",
        "--commit",
        c.B,
        "--random",
        "no",
    ],
]


@pytest.mark.parametrize(
    "words", SHAPES, ids=["plainest", "with before and id", "a canary", "another zone"]
)
def test_the_document_s_record_is_the_report_line_s_exact_text_and_out_and_to_get_the_same_bytes_as_plain(
    words: list[str], empty: Path, tmp_path: Path
) -> None:
    got: dict[bool, tuple[c.Ran, bytes, list[dict[str, Any]]]] = {}
    for as_json in (False, True):
        out = tmp_path / f"deploys-{as_json}.jsonl"
        with oh.Listener() as listener:
            full = [*words, "--out", out, "--to", listener.url, *SECRET]
            ran = c.process(c.with_json(full) if as_json else full, empty, env=WITH_SECRET)
            assert ran.code == 0 and ran.err == "", ran.err
            got[as_json] = (ran, out.read_bytes(), list(listener.requests))
    plain, plain_file, plain_requests = got[False]
    under, json_file, json_requests = got[True]
    line = plain.out
    assert (
        line.endswith("\n")
        and line.count("\n") == 1
        and pu.to_json(pu.from_json(line[:-1])) == line[:-1]
    )
    document, text = c.one_document(under.out)
    assert list(document) == ["schema", "verdict", "sentence", "next", "delivered", "record"]
    assert text.startswith(
        '{"schema": "poisson-graph.deploy/1", "verdict": "reported", "sentence": '
    )
    assert text.endswith(
        ', "next": [], "delivered": {"out": true, "to": true}, "record": ' + line[:-1] + "}"
    )
    assert document["record"] == json.loads(line) and record_of(under) == line[:-1]
    assert under.out.count(line[:-1]) == 1, (
        "the report line is not also printed on a line of its own"
    )
    assert plain_file == json_file == line.encode()
    assert (
        [r["body"] for r in plain_requests] == [r["body"] for r in json_requests] == [line.encode()]
    )
    for request in (*plain_requests, *json_requests):
        assert request["headers"]["poisson-signature"] == oh.signature(line.encode())
    c.check_document("deploy", under)


def test_nothing_changed_has_no_record_and_no_delivered_and_delivers_nothing(
    empty: Path, tmp_path: Path
) -> None:
    out = tmp_path / "deploys.jsonl"
    with oh.Listener() as listener:
        words = [
            *c.DEPLOY,
            "--commit",
            c.A,
            "--before",
            c.A,
            "--out",
            out,
            "--to",
            listener.url,
            *SECRET,
        ]
        plain = c.process(words, empty, env=WITH_SECRET)
        under = c.process(c.with_json(words), empty, env=WITH_SECRET)
        assert listener.requests == []
    assert not out.exists()
    assert (
        plain.code == under.code == 0
        and plain.out == ""
        and plain.err == under.err == c.NOTHING_CHANGED + "\n"
    )
    document = c.check_document("deploy", under)
    assert (
        list(document) == ["schema", "verdict", "sentence", "next"]
        and document["verdict"] == "nothing changed"
    )
    assert (
        under.out
        == '{"schema": "poisson-graph.deploy/1", "verdict": "nothing changed", "sentence": "--before and --commit are the same commit, so nothing is reported", "next": []}\n'
    )


# --- the secret's bytes --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret",
    [b"\xff\xfe-not-text", b"caf\xe9", "clé-é".encode(), c.SECRET.encode()],
    ids=["two bytes no text holds", "latin-1", "utf-8 beyond ascii", "ascii"],
)
@pytest.mark.parametrize("as_json", [False, True])
def test_the_body_is_signed_with_the_variable_s_own_bytes(
    secret: bytes, as_json: bool, empty: Path
) -> None:
    with oh.Listener() as listener:
        words = [*FULL, "--to", listener.url, *SECRET]
        ran = c.process(c.with_json(words) if as_json else words, empty, env={c.SECRET_ENV: secret})  # type: ignore[dict-item]
        assert ran.code == 0 and ran.err == "", ran.err
        (request,) = listener.requests
    assert (
        request["headers"]["poisson-signature"]
        == oh.G().sign(request["body"], secret=secret)
        == oh.signature(request["body"], secret)
    )
    assert os.fsdecode(secret) not in ran.out + ran.err


def test_a_secret_that_is_not_utf_8_and_a_post_that_fails_exits_by_the_delivery(
    empty: Path,
) -> None:
    ran = c.process(
        [*FULL, "--to", oh.closed_port_url(), *SECRET], empty, env={c.SECRET_ENV: b"\xff\xfe"}
    )  # type: ignore[dict-item]
    assert ran.code == 3 and c.check_lines(ran.err) == [c.TO_FAILED]


# --- the readers of a report line ------------------------------------------------------------------------


def _registry(tmp_path: Path) -> list[dict[str, Any]]:
    repo = og.Repo(tmp_path / "pricing-service")
    repo.commits([Spec({"app.py": "a\n"})])
    return [oh.entry(repo, services=[oh.svc("pricing", deploys="recorded")])]


def test_the_pipeline_source_reads_the_line_out_appends_and_the_body_to_sends(
    empty: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    spool = tmp_path / "spool"
    spool.mkdir()
    words = [*c.DEPLOY, "--commit", c.A, "--before", c.B, "--id", "run-7"]
    with oh.Listener() as listener:
        ran = c.process(
            c.with_json([*words, "--out", spool / "deploys.jsonl", "--to", listener.url, *SECRET]),
            empty,
            env=WITH_SECRET,
        )
        (request,) = listener.requests
    assert ran.code == 0
    monkeypatch.setenv(c.SECRET_ENV, c.SECRET)
    loaded = oh.pipeline(_registry(tmp_path), spool=str(spool), secret_env=c.SECRET_ENV)
    when = pu.from_json(record_of(ran)).sightings[0].effective_at
    want = [
        oh.ref.row(
            "pricing",
            c.B,
            c.A,
            when,
            "run-7",
            environment="production",
            pinnable=(),
            source="pipeline",
            precision="exact",
        )
    ]
    assert oh.rows(oh.polled(loaded, when.replace(hour=0), when.replace(hour=23))) == want
    assert (
        oh.rows(
            oh.received(
                loaded,
                request["body"],
                {"Poisson-Signature": request["headers"]["poisson-signature"]},
            )
        )
        == want
    )


def test_a_report_line_written_by_hand_as_a_deploy_job_in_node_writes_it_still_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    text = json.dumps(
        {
            "schema": "poisson.change/1",
            "key": h.expected_key(
                environment="production", service="pricing", kind="code_deploy", after=c.A
            ),
            "service": "pricing",
            "kind": "code_deploy",
            "environment": "production",
            "before": None,
            "after": c.A,
            "scope": {"fraction": 1, "random": None},
            "pinnable": [],
            "sightings": [
                {
                    "source": "pipeline",
                    "id": "gha-8812",
                    "effective_at": "2026-11-12T14:05:00.000Z",
                    "precision": "exact",
                    "evidence": None,
                }
            ],
        },
        separators=(",", ":"),
    )
    loaded = oh.pipeline(
        _registry(tmp_path), spool=str(oh.spool_of(tmp_path / "spool", deploys=[text]))
    )
    when = pu.from_json(text).sightings[0].effective_at
    (change,) = oh.polled(loaded, when.replace(hour=0), when.replace(hour=23))
    assert (change.after, change.sightings[0].id) == (c.A, "gha-8812")


@pytest.mark.parametrize("verdict", ["reported", "refused", "nothing changed"])
def test_a_command_document_is_never_read_as_a_change_or_as_a_report_line(
    verdict: str, empty: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    words = {
        "reported": FULL,
        "refused": [*c.DEPLOY, "--commit", "main"],
        "nothing changed": [*c.DEPLOY, "--commit", c.A, "--before", c.A],
    }[verdict]
    ran = c.process(c.with_json(words), empty)
    document = c.check_document("deploy", ran)
    assert document["verdict"] == verdict
    with pytest.raises(pu.InvalidChange):
        pu.from_json(ran.out[:-1])
    with pytest.raises(pu.InvalidChange):
        pu.from_json(ran.out)
    loaded = oh.pipeline(
        _registry(tmp_path), spool=str(oh.spool_of(tmp_path / "spool", deploys=[ran.out[:-1]]))
    )
    oh.assert_failed(oh.intake(loaded))
    if verdict == "reported":
        good = oh.pipeline(
            _registry(tmp_path), spool=str(oh.spool_of(tmp_path / "good", deploys=[record_of(ran)]))
        )
        assert oh.intake(good).error is None, "the control: the record's own text is a report line"
