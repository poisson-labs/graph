"""The pipeline source (`poisson_graph.git:PipelineSource`): report lines read from a
spool directory or taken as a signed push, each rebuilt into the source's own change.

CS2.3, CS2.5 (its half), CS2.18, CS2.20, CS2.21, CS2.25, CS2.26, CS2.27, and the refusals of a secret and of a body.
A report line is the core's own record on one line; the tests write them with the core's
`to_json`, and by hand where the line must be one the command would never write.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec
from tests.own_helpers import (
    SECRET,
    SECRET_ENV,
    at,
    body_of,
    deploy_row,
    entry,
    line,
    signature,
    signed,
    spool_of,
    svc,
)


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


class World:
    """One registered repo: `a`, then `b` on the watched branch; `side`, a commit the watched ref
    never pointed at; and `x`, a full id no clone holds."""

    def __init__(self, tmp_path: Path) -> None:
        self.repo = og.Repo(tmp_path / "pricing-service")
        self.a, self.b, self.side = self.repo.commits(
            [
                Spec({"app.py": "a\n"}),
                Spec({"app.py": "b\n"}, parent=0),
                Spec({"app.py": "side\n"}, parent=0),
            ]
        )
        self.repo.move(self.a, cases.CREATED)
        self.repo.move(self.b, at(1))
        self.x = "f" * 40
        assert not self.repo.readable(self.x)
        self.registry = [
            entry(
                self.repo,
                services=[svc("pricing"), svc("billing", ["billing"], deploys="recorded")],
            )
        ]
        self.spool = tmp_path / "spool"

    def polling(self, **files: list[str]) -> Any:
        return oh.pipeline(self.registry, spool=str(spool_of(self.spool, **files)))

    def pushing(self, monkeypatch: pytest.MonkeyPatch) -> Any:
        monkeypatch.setenv(SECRET_ENV, SECRET)
        return oh.pipeline(self.registry, secret_env=SECRET_ENV)


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(tmp_path)


# --- the spool ----------------------------------------------------------------------------------


def test_cs2_pipeline_reads_every_jsonl_file_of_the_spool_and_returns_the_changes_in_the_interval(
    w: World,
) -> None:
    loaded = w.polling(
        b_second=[
            line(w.a, 6, service="billing", id="run-2"),
            line(w.b, 7, before=w.a, id="run-3", environment="staging"),
        ],
        a_first=[line(w.b, 5, before=w.a, id="run-1")],
    )
    (w.spool / "notes.txt").write_text("not a report line\n")
    (w.spool / "old.jsonl.bak").write_text("{not json\n")
    assert oh.rows(oh.polled(loaded)) == [
        deploy_row(w.b, 5, before=w.a, id="run-1", pinnable=oh.BOTH),
        deploy_row(w.a, 6, service="billing", id="run-2", pinnable={"after"}),
        deploy_row(w.b, 7, before=w.a, id="run-3", environment="staging", pinnable=oh.BOTH),
    ]
    assert oh.rows(oh.polled(loaded, at(6), at(7))) == [
        deploy_row(w.a, 6, service="billing", id="run-2", pinnable={"after"})
    ]
    assert oh.polled(loaded, at(8), at(9)) == ()


def test_cs2_pipeline_an_empty_spool_is_an_empty_poll_that_vouches(w: World) -> None:
    got = oh.intake(w.polling())
    assert got.error is None and got.changes == () and got.covered == (oh.SINCE, oh.UNTIL)


def test_cs2_pipeline_takes_the_scope_the_line_gives(w: World) -> None:
    loaded = w.polling(
        deploys=[line(w.b, 5, scope=pu.Scope(fraction=0.25, random=True)), line(w.a, 6, id="run-2")]
    )
    first, second = oh.polled(loaded)
    assert first.scope == pu.Scope(fraction=0.25, random=True)
    assert second.scope == pu.Scope(fraction=1.0, random=None)


def test_cs2_05_the_pipeline_source_reports_exact_and_only_exact(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [line(w.b, 5, before=w.a), line(w.a, 6, id="run-2"), line(w.x, 7, id="run-3")]
    by_poll = oh.polled(w.polling(deploys=lines))
    by_push = oh.received(w.pushing(monkeypatch), body_of(*lines))
    for change in (*by_poll, *by_push):
        assert change.precision == "exact" and [s.precision for s in change.sightings] == ["exact"]
        assert (
            change.sources == ("pipeline",)
            and change.kind == "code_deploy"
            and change.sightings[0].evidence is None
        )
    assert [c.effective_at for c in by_poll] == [at(5), at(6), at(7)]


def test_refusal_a_spool_directory_that_is_not_there_is_an_instrument_error(w: World) -> None:
    oh.assert_failed(oh.intake(oh.pipeline(w.registry, spool=str(w.spool / "nowhere"))))


def test_refusal_a_spool_file_that_cannot_be_read_is_an_instrument_error(w: World) -> None:
    loaded = w.polling(good=[line(w.b, 5)], locked=[line(w.a, 6, id="run-2")])
    locked = w.spool / "locked.jsonl"
    locked.chmod(0o000)
    try:
        oh.assert_failed(oh.intake(loaded))
    finally:
        locked.chmod(0o644)
    assert len(oh.polled(loaded)) == 2


def test_cs2_pipeline_the_same_line_in_the_spool_twice_joins_to_one_record(w: World) -> None:
    text = line(w.b, 5, before=w.a)
    changes = oh.polled(w.polling(first=[text], second=[text]))
    (joined,) = pu.join(changes).changes
    assert len(joined.sightings) == 1


# --- CS2.27: the source builds its own change ---------------------------------------------------------


def test_cs2_27_a_line_s_pinnable_is_ignored_and_worked_out_from_the_clone(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    unheld, other = "e" * 40, "d" * 40
    claims = line(unheld, 5, before=other, pinnable=("before", "after"))
    modest = line(w.b, 6, before=w.a, pinnable=(), id="run-2")
    assert json.loads(claims)["pinnable"] == ["after", "before"]
    for changes in (
        oh.polled(w.polling(deploys=[claims, modest])),
        oh.received(w.pushing(monkeypatch), body_of(claims, modest)),
    ):
        first, second = changes
        assert (first.after, first.before, first.pinnable) == (unheld, other, frozenset())
        assert (second.after, second.before, second.pinnable) == (w.b, w.a, oh.BOTH)


def test_cs2_27_a_report_for_a_service_no_repo_registers_is_still_reported_with_nothing_to_pin(
    w: World,
) -> None:
    loaded = w.polling(
        deploys=[line(w.b, 5, before=w.a, service="checkout", pinnable=("before", "after"))]
    )
    assert oh.rows(oh.polled(loaded)) == [
        deploy_row(w.b, 5, before=w.a, service="checkout", pinnable=())
    ]


def two_sightings(w: World) -> str:
    sightings = (
        h.sighting(source="pipeline", id="run-1", when=at(5)),
        h.sighting(source="pipeline", id="run-2", when=at(6)),
    )
    return str(pu.to_json(h.change(after=w.b, before=None, sightings=sightings)))


def edited(text: str, **over: Any) -> str:
    """A report line with fields of its JSON replaced, as a sender that is not the command might write it."""
    doc = json.loads(text)
    doc.update(over)
    return json.dumps(doc)


BAD_LINES = {
    "not-json": lambda w: "{this is not json",
    "not-an-object": lambda w: "[1, 2, 3]",
    "no-schema": lambda w: json.dumps(
        {k: v for k, v in json.loads(line(w.b)).items() if k != "schema"}
    ),
    "wrong-key": lambda w: edited(line(w.b), key="0" * 16),
    "another-kind": lambda w: line(w.b, kind="config"),
    "another-source": lambda w: line(w.b, source="git"),
    "another-precision": lambda w: line(w.b, precision="minute"),
    "approximate": lambda w: line(w.b, precision="approximate"),
    "evidence": lambda w: line(w.b, evidence=pu.Evidence(word="Stable", detail={})),
    "two-sightings": two_sightings,
    "no-sighting": lambda w: edited(line(w.b), sightings=[]),
    "after-is-a-tag": lambda w: line("v1.2.3"),
    "after-is-a-branch-name": lambda w: line("main"),
    "after-is-a-ref": lambda w: line(og.WATCHED),
    "before-is-a-name": lambda w: line(w.b, before="HEAD"),
}


@pytest.mark.parametrize("name", sorted(BAD_LINES))
def test_cs2_27_a_bad_line_in_a_spool_fails_the_poll_and_is_never_skipped(
    name: str, w: World
) -> None:
    w.repo.branch(w.b)  # so `main` and `HEAD` are names git could resolve
    good, bad = line(w.a, 5, id="good-1"), BAD_LINES[name](w)
    assert len(oh.polled(w.polling(deploys=[good]))) == 1
    got = oh.intake(w.polling(deploys=[good, bad, line(w.b, 6, id="good-2")]))
    oh.assert_failed(got)
    assert got.refused == ()
    # Even when the interval asked for holds none of the file's lines.
    oh.assert_failed(oh.intake(w.polling(deploys=[good, bad]), at(100), at(200)))


@pytest.mark.parametrize("name", sorted(BAD_LINES))
def test_cs2_27_a_bad_line_in_a_push_fails_the_whole_call_and_nothing_from_it_is_kept(
    name: str,
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w.repo.branch(w.b)
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.a, 5, id="good-1"), BAD_LINES[name](w))
    got = pu.run_receive(loaded, headers=signed(body), body=body)
    assert got.error is not None and got.changes == () and got.refused == ()


# --- CS2.18: a short id --------------------------------------------------------------------------------


def is_full(sha: str | None) -> bool:
    return sha is not None and len(sha) in (40, 64) and set(sha) <= set("0123456789abcdef")


def test_cs2_18_a_short_id_on_a_line_is_resolved_to_the_one_full_id_before_anything_is_emitted(
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short = line(w.b[:12], 5, before=w.a[:12])
    assert w.b not in short and w.a not in short
    for changes in (
        oh.polled(w.polling(deploys=[short])),
        oh.received(w.pushing(monkeypatch), body_of(short)),
    ):
        (change,) = changes
        assert (change.after, change.before, change.pinnable) == (w.b, w.a, oh.BOTH)
        assert change.key == h.expected_key(
            environment="production", service="pricing", kind="code_deploy", after=w.b
        )
        assert is_full(change.after) and is_full(change.before)


def test_cs2_18_a_change_from_a_short_id_joins_the_one_from_the_full_id(w: World) -> None:
    changes = oh.polled(
        w.polling(deploys=[line(w.b[:12], 5, id="run-1"), line(w.b, 6, id="run-2")])
    )
    (joined,) = pu.join(changes).changes
    assert joined.after == w.b and [s.id for s in joined.sightings] == ["run-1", "run-2"]


def unknown_short(repo: og.Repo) -> str:
    for candidate in ("deadbee", "0ddba11", "5ca1ab1e", "badc0de"):
        if repo.git("rev-parse", "--verify", "--quiet", candidate, ok=False) == "":
            return candidate
    raise AssertionError("every candidate resolves")


@pytest.mark.parametrize("which", ["none", "several", "no-clone", "padded"])
def test_cs2_18_a_short_id_that_resolves_to_no_commit_or_to_several_is_an_instrument_error(
    which: str,
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if which == "none":
        bad = line(unknown_short(w.repo), 5)
    elif which == "several":
        bad = line(w.repo.ambiguous_prefix(), 5)
    elif which == "no-clone":
        bad = line(
            w.b[:12], 5, service="checkout"
        )  # a service no repo registers: no clone to resolve it in
    else:
        bad = line(w.b[:12] + "0" * 12, 5)  # a short id made longer is still not a full id
    good = line(w.a, 6, id="good-1")
    oh.assert_failed(oh.intake(w.polling(deploys=[good, bad])))
    loaded = w.pushing(monkeypatch)
    body = body_of(good, bad)
    got = pu.run_receive(loaded, headers=signed(body), body=body)
    assert got.error is not None and got.changes == ()


def test_cs2_18_a_full_id_is_taken_as_given_and_never_matched_to_a_commit_by_its_first_characters(
    w: World,
) -> None:
    near = w.b[:-1] + (
        "0" if w.b[-1] != "0" else "1"
    )  # a full id no clone holds, one character from b
    changes = oh.polled(w.polling(deploys=[line(near, 5), line(w.b, 6, id="run-2")]))
    assert [(c.after, c.pinnable) for c in changes] == [
        (near, frozenset()),
        (w.b, frozenset({"after"})),
    ]
    assert len(pu.join(changes).changes) == 2


# --- CS2.20: a commit off the watched branch -----------------------------------------------------------


def test_cs2_20_a_deploy_of_a_commit_on_no_watched_ref_is_reported_with_that_commit_as_after(
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [line(w.side, 5, before=w.b), line(w.x, 6, id="run-2")]
    for changes in (
        oh.polled(w.polling(deploys=lines)),
        oh.received(w.pushing(monkeypatch), body_of(*lines)),
    ):
        assert oh.rows(changes) == [
            deploy_row(
                w.side, 5, before=w.b, pinnable=oh.BOTH
            ),  # held by the clone, on no watched ref
            deploy_row(w.x, 6, id="run-2", pinnable=()),  # held by no clone
        ]
    assert w.side not in {c.after for c in oh.polled(oh.branch(w.registry))}


# --- CS2.21: the same second ---------------------------------------------------------------------------


def test_cs2_21_two_deploy_reports_at_one_time_in_two_repos_are_two_changes_in_cs1_s_order(
    tmp_path: Path,
) -> None:
    case = cases.two_repos(tmp_path)
    spool = spool_of(
        tmp_path / "spool",
        deploys=[
            line(case.ids["b1"], 5, service="beta-api", id="run-b"),
            line(case.ids["a1"], 5, service="alpha-api", id="run-a"),
        ],
    )
    changes = oh.polled(oh.pipeline(case.registry, spool=str(spool)))
    assert len(changes) == 2 and changes[0].effective_at == changes[1].effective_at == at(5)
    assert len({c.key for c in changes}) == 2 and {c.sightings[0].id for c in changes} == {
        "run-a",
        "run-b",
    }
    assert list(changes) == sorted(changes, key=lambda c: (c.effective_at, c.key))
    assert all(c.pinnable == frozenset({"after"}) for c in changes), (
        "each resolved in its own repo's clone"
    )


# --- CS2.25: a deploy, a rollback and a redeploy -------------------------------------------------------


def three_deploys(w: World) -> list[str]:
    return [
        line(w.b, 5, before=w.a, id="run-1"),
        line(w.a, 6, before=w.b, id="run-2"),
        line(w.b, 7, before=w.a, id="run-3"),
    ]


def test_cs2_25_a_deploy_a_rollback_and_a_redeploy_of_one_version_are_three_sightings(
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = three_deploys(w)
    for changes in (
        oh.polled(w.polling(deploys=lines)),
        oh.received(w.pushing(monkeypatch), body_of(*lines)),
    ):
        assert [(c.after, c.sightings[0].id, c.effective_at) for c in changes] == [
            (w.b, "run-1", at(5)),
            (w.a, "run-2", at(6)),
            (w.b, "run-3", at(7)),
        ]
        joined = pu.join(changes)
        assert joined.conflicts == ()
        by_after = {c.after: c for c in joined.changes}
        assert [(s.id, s.effective_at) for s in by_after[w.b].sightings] == [
            ("run-1", at(5)),
            ("run-3", at(7)),
        ]
        assert [(s.id, s.effective_at) for s in by_after[w.a].sightings] == [("run-2", at(6))]


def test_cs2_25_the_kit_s_tenth_check_passes_on_a_deploy_a_rollback_and_a_redeploy(
    w: World,
) -> None:
    report = h.kit().check_source(w.polling(deploys=three_deploys(w)), window=(oh.SINCE, oh.UNTIL))
    assert report.failed == () and "10" in report.passed


# --- CS2.3: a deploy record and the branch join --------------------------------------------------------


def test_cs2_03_a_deploy_report_and_the_branch_s_commit_join_into_one_change_the_exact_sighting_first(
    w: World,
) -> None:
    by_branch = oh.polled(oh.branch(w.registry))
    by_pipeline = oh.polled(
        w.polling(deploys=[line(w.b, 5, id="run-1")])
    )  # the pipeline did not say what was before
    assert [(c.before, c.after) for c in by_branch] == [(w.a, w.b)]
    assert [(c.before, c.after, c.pinnable) for c in by_pipeline] == [
        (None, w.b, frozenset({"after"}))
    ]
    for reports in ([*by_branch, *by_pipeline], [*by_pipeline, *by_branch]):
        joined = pu.join(reports)
        (change,) = joined.changes
        assert joined.conflicts == ()
        assert [(s.source, s.precision, s.effective_at) for s in change.sightings] == [
            ("pipeline", "exact", at(5)),
            ("git", "approximate", at(1)),
        ]
        assert change.sources == ("pipeline", "git")
        assert (change.precision, change.effective_at) == ("exact", at(5))
        assert change.before == w.a, "the branch source's, since the deploy record gave none"
        assert change.pinnable == oh.BOTH


def test_cs2_03_the_union_of_the_two_reports_sides_is_what_can_be_pinned(w: World) -> None:
    # The pipeline's line names an earlier commit the clone can read; the branch source's earlier
    # tip is the same one. Together: both sides, and no disagreement.
    by_pipeline = oh.polled(w.polling(deploys=[line(w.b, 5, before=w.a)]))
    joined = pu.join([*oh.polled(oh.branch(w.registry)), *by_pipeline])
    (change,) = joined.changes
    assert joined.conflicts == () and change.pinnable == oh.BOTH and len(change.sightings) == 2


def test_cs2_03_a_recorded_service_s_deploy_has_only_the_pipeline_s_sighting(w: World) -> None:
    r = og.Repo(w.repo.path.parent / "billing-service")
    c0, c1 = r.commits([Spec({"billing/app.py": "0\n"}), Spec({"billing/app.py": "1\n"}, parent=0)])
    r.move(c0, cases.CREATED)
    r.move(c1, at(1))
    registry = [
        entry(r, "billing-service", services=[svc("ledger", ["billing"], deploys="recorded")])
    ]
    spool = spool_of(w.spool, deploys=[line(c1, 5, service="ledger")])
    reports = [*oh.polled(oh.branch(registry)), *oh.polled(oh.pipeline(registry, spool=str(spool)))]
    (change,) = pu.join(reports).changes
    assert (
        change.sources == ("pipeline",)
        and change.before is None
        and change.pinnable == frozenset({"after"})
    )


# --- the pin ---------------------------------------------------------------------------------------


def test_cs2_pipeline_pin_names_the_side_s_commit_in_the_clone_of_the_repo_that_registers_the_service(
    w: World,
) -> None:
    loaded = w.polling(deploys=[line(w.side, 5, before=w.a)])
    (change,) = oh.polled(loaded)
    assert pu.run_pin(loaded, change=change, side="after") == pu.Pin(
        side="after", kind="commit", ref=w.side
    )
    assert pu.run_pin(loaded, change=change, side="before") == pu.Pin(
        side="before", kind="commit", ref=w.a
    )
    w.repo.drop(w.side)
    assert pu.run_pin(loaded, change=change, side="after") is None


# --- CS2.26: the signed push ---------------------------------------------------------------------------


def test_cs2_26_sign_gives_the_header_s_value_and_the_header_s_name_is_the_documented_one() -> None:
    body = b'{"any": "bytes"}\n'
    assert oh.G().SIGNATURE_HEADER == "Poisson-Signature"
    assert oh.G().sign(body, secret=SECRET.encode()) == signature(body)
    assert oh.G().sign(b"", secret=b"k") == signature(b"", b"k")


def test_cs2_26_a_push_with_a_valid_signature_returns_the_changes(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5, before=w.a), line(w.a, 6, id="run-2", service="billing"))
    expected = [
        deploy_row(w.b, 5, before=w.a, pinnable=oh.BOTH),
        deploy_row(w.a, 6, id="run-2", service="billing", pinnable={"after"}),
    ]
    assert oh.rows(oh.received(loaded, body)) == expected
    # The header's name in any case; the value from the module's own `sign`.
    for headers in (
        {"poisson-signature": signature(body)},
        {"POISSON-SIGNATURE": signature(body)},
        {oh.G().SIGNATURE_HEADER: oh.G().sign(body, secret=SECRET.encode())},
    ):
        assert (
            oh.rows(oh.received(loaded, body, {**headers, "Content-Type": "application/x-ndjson"}))
            == expected
        )
    got = pu.run_receive(loaded, headers=signed(body), body=body)
    assert got.covered is None, "a push vouches for no interval (CS1.26)"


def test_cs2_26_one_line_with_no_newline_after_it_is_a_body_too(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = line(w.b, 5).encode()
    assert not body.endswith(b"\n")
    assert oh.rows(oh.received(w.pushing(monkeypatch), body)) == [
        deploy_row(w.b, 5, pinnable={"after"})
    ]


def test_cs2_26_any_one_byte_of_the_body_changed_is_rejected(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5, before=w.a))
    headers = signed(body)
    assert len(oh.received(loaded, body, headers)) == 1
    for position in range(len(body)):
        changed = body[:position] + bytes([body[position] ^ 0x01]) + body[position + 1 :]
        oh.assert_rejected(pu.run_receive(loaded, headers=headers, body=changed))
    for changed in (body + b"\n", body[:-1], b" " + body, body + body, b""):
        oh.assert_rejected(pu.run_receive(loaded, headers=headers, body=changed))


def test_cs2_26_any_one_character_of_the_signature_changed_is_rejected(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5, before=w.a))
    good = signature(body)
    for position in range(len("v1="), len(good)):
        other = "0" if good[position] != "0" else "1"
        oh.assert_rejected(
            pu.run_receive(
                loaded,
                headers={"Poisson-Signature": good[:position] + other + good[position + 1 :]},
                body=body,
            )
        )


def test_cs2_26_a_missing_header_or_a_header_of_another_form_is_rejected(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5, before=w.a))
    good = signature(body)
    digest = good[len("v1=") :]
    oh.assert_rejected(pu.run_receive(loaded, headers={}, body=body))
    oh.assert_rejected(
        pu.run_receive(loaded, headers={"X-Hub-Signature-256": good, "Signature": good}, body=body)
    )
    for value in (
        "",
        digest,
        "v1=",
        "v2=" + digest,
        "V1=" + digest,
        "sha256=" + digest,
        "v1=" + digest.upper(),
        "v1=" + digest[:-2],
        "v1=" + digest + "00",
        "v1 = " + digest,
        good + "," + good,
        "v1=" + "0" * 64,
        signature(body, "another-secret"),
    ):
        oh.assert_rejected(pu.run_receive(loaded, headers={"Poisson-Signature": value}, body=body))
    assert len(oh.received(loaded, body)) == 1, "and the same request, signed, is still taken"


def test_cs2_26_the_same_request_twice_is_taken_twice_and_joins_to_one(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(*three_deploys(w))
    first, again = oh.received(loaded, body), oh.received(loaded, body)
    assert first == again and len(first) == 3
    assert pu.join([*first, *again]) == pu.join(first)
    # However long after, and however many times: the signature carries no time.
    for _ in range(5):
        assert oh.received(loaded, body) == first


def test_cs2_26_the_signature_is_over_the_exact_bytes_and_the_body_is_never_re_encoded(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    plain = line(w.b, 5, before=w.a)
    spaced = json.dumps(
        json.loads(plain), separators=(" ,  ", " :  ")
    )  # the same record in other bytes
    assert spaced != plain and pu.from_json(spaced) == pu.from_json(plain)
    plain_body, spaced_body = body_of(plain), body_of(spaced)
    # Signed over its own bytes, the other form is taken as it is.
    assert oh.rows(oh.received(loaded, spaced_body)) == oh.rows(oh.received(loaded, plain_body))
    # Under the signature of the first form, it is rejected: the bytes differ, whatever they say.
    oh.assert_rejected(pu.run_receive(loaded, headers=signed(plain_body), body=spaced_body))
    oh.assert_rejected(pu.run_receive(loaded, headers=signed(spaced_body), body=plain_body))


def test_cs2_26_the_comparison_is_hmac_compare_digest(w: World, tmp_path: Path) -> None:
    body = body_of(line(w.b, 5, before=w.a))
    calls = [
        oh.receive_call(body, signed(body)),
        oh.receive_call(body, {"Poisson-Signature": "v1=" + "0" * 64}),
    ]
    seen = oh.probe(
        tmp_path,
        oh.PIPELINE,
        {"repos": w.registry, "secret_env": SECRET_ENV},
        calls,
        env={SECRET_ENV: SECRET},
    )
    assert seen["load_error"] is None, seen["load_error"]
    taken, turned_away = seen["results"]
    assert len(taken["changes"]) == 1 and taken["error"] is None
    assert turned_away["changes"] == [] and [r[1] for r in turned_away["refused"]] == [
        "not_verified"
    ]
    assert seen["compared"] >= 2, "each signature was compared with hmac.compare_digest"


def test_cs2_26_a_rejected_push_leaves_nothing_of_the_request(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    marker = "MARKER-in-a-rejected-push"
    body = body_of(edited(line(w.b, 5), note=marker))
    with oh.all_logs(monkeypatch) as logs:
        got = pu.run_receive(
            loaded, headers={"Poisson-Signature": "v1=" + marker, "X-Note": marker}, body=body
        )
    oh.assert_rejected(got)
    oh.assert_no_marker([marker], h.everything_in(got), repr(got), logs.text())


# --- the secret, and what a body may be ----------------------------------------------------------


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_refusal_a_secret_variable_that_is_unset_or_empty_is_an_instrument_error_not_a_rejection(
    value: str | None,
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5))
    if value is None:
        monkeypatch.delenv(SECRET_ENV)
    else:
        monkeypatch.setenv(SECRET_ENV, value)
    for headers in (signed(body), signed(body, "")):
        got = pu.run_receive(loaded, headers=headers, body=body)
        assert got.error is not None and got.changes == () and got.refused == ()


def padded_body(text: str, size: int) -> bytes:
    """One report line made exactly `size` bytes long with its newline, by a key the reader ignores."""
    doc = json.loads(text)
    doc["pad"] = ""
    short = len(json.dumps(doc).encode()) + 1
    doc["pad"] = "p" * (size - short)
    body = (json.dumps(doc) + "\n").encode()
    assert len(body) == size
    return body


def test_refusal_a_body_of_exactly_one_mebibyte_is_taken_and_one_byte_more_is_an_instrument_error(
    w: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded = w.pushing(monkeypatch)
    at_the_limit, over = (
        padded_body(line(w.b, 5), 1024 * 1024),
        padded_body(line(w.b, 5), 1024 * 1024 + 1),
    )
    assert oh.rows(oh.received(loaded, at_the_limit)) == [deploy_row(w.b, 5, pinnable={"after"})]
    got = pu.run_receive(loaded, headers=signed(over), body=over)
    assert got.error is not None and got.changes == () and got.refused == ()


def test_refusal_a_body_that_is_not_utf_8_is_an_instrument_error(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded = w.pushing(monkeypatch)
    body = body_of(line(w.b, 5)) + b"\xff\xfe\n"
    got = pu.run_receive(loaded, headers=signed(body), body=body)
    assert got.error is not None and got.changes == () and got.refused == ()
