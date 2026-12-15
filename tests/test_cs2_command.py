"""The pipeline call (`poisson-graph deploy`): what it prints, what it sends, and its
exit codes. CS2.37 and CS2.38, with the command's parts of CS2.18 and CS2.19.

The command is run in a fresh interpreter as its console script runs it: the package's `main`,
called with no argument, its answer the exit code (`own_helpers.deploy`). Every run passes `--at`
but the one that tests what happens without it. Delivery is tested against a listener on this
machine only (127.0.0.1); no test opens a connection to another machine.
"""

from __future__ import annotations

import re
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_git import Spec
from tests.own_helpers import SECRET, SECRET_ENV, at, deploy, entry, iso, signature, the_line


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


class Checkout:
    """A checkout whose `HEAD` is `b`, the child of `a`; `side` is on another branch; `x` is a
    full id the checkout does not hold."""

    def __init__(self, tmp_path: Path) -> None:
        self.repo = og.Repo(tmp_path / "pricing-service")
        self.a, self.b, self.side = self.repo.commits(
            [
                Spec({"app.py": "a\n"}),
                Spec({"app.py": "b\n"}, parent=0),
                Spec({"app.py": "side\n"}, parent=0),
            ]
        )
        self.repo.branch(self.b)
        self.repo.branch(self.side, name="hotfix")
        self.repo.move(self.a, cases.CREATED)
        self.repo.move(self.b, at(1))
        self.x = "f" * 40
        self.cwd = self.repo.path
        self.registry = [entry(self.repo)]

    def run(self, *args: str, **more: Any) -> Any:
        return deploy(*args, cwd=self.cwd, **more)

    def ok(self, *args: str, **more: Any) -> Any:
        """Run with the service, the environment and the time given, and expect exit 0 and one line."""
        done = self.run(
            "--service", "pricing", "--environment", "production", "--at", iso(at(5)), *args, **more
        )
        assert done.returncode == 0, oh.said(done)
        return the_line(done)


@pytest.fixture
def co(tmp_path: Path) -> Checkout:
    return Checkout(tmp_path)


BASE = ("--service", "pricing", "--environment", "production", "--at", iso(at(5)))
DEFAULT_ID = re.compile(r"^dp-[0-9a-f]{16}$")


# --- CS2.37: what it prints ----------------------------------------------------------------------------


def test_cs2_37_standard_output_is_exactly_one_report_line_and_a_newline(co: Checkout) -> None:
    done = co.run(*BASE)
    assert done.returncode == 0, oh.said(done)
    out = done.stdout.decode("ascii")
    assert out.endswith("\n") and out.count("\n") == 1 and out == out.strip() + "\n"
    change = pu.from_json(out[:-1])
    assert pu.to_json(change) == out[:-1], "the line is the record as to_json writes it"


def test_cs2_37_the_line_is_a_valid_change_with_one_exact_pipeline_sighting_and_a_full_id(
    co: Checkout,
) -> None:
    change = co.ok()
    assert (change.service, change.kind, change.environment) == (
        "pricing",
        "code_deploy",
        "production",
    )
    assert change.after == co.b, "HEAD, when no commit is named"
    assert change.before is None, "not stated"
    assert change.scope == pu.Scope(fraction=1.0, random=None), "all traffic, randomness not known"
    (sighting,) = change.sightings
    assert (sighting.source, sighting.precision, sighting.evidence) == ("pipeline", "exact", None)
    assert sighting.effective_at == at(5)
    assert DEFAULT_ID.match(sighting.id) and sighting.id != change.after


@pytest.mark.parametrize(
    "named,which",
    [
        ("HEAD", "b"),
        ("main", "b"),
        ("HEAD~1", "a"),
        ("hotfix", "side"),
        ("refs/heads/hotfix", "side"),
    ],
)
def test_cs2_37_commit_is_any_name_git_can_resolve_and_the_line_carries_its_full_id(
    named: str, which: str, co: Checkout
) -> None:
    assert co.ok("--commit", named).after == getattr(co, which)


def test_cs2_37_before_is_what_the_pipeline_says_was_deployed_before(co: Checkout) -> None:
    change = co.ok("--before", "HEAD~1")
    assert (change.before, change.after) == (co.a, co.b)


def test_cs2_37_at_is_iso_8601_with_a_z_or_an_offset_and_the_line_s_time_is_utc(
    co: Checkout,
) -> None:
    for text in ("2026-11-12T14:05:00Z", "2026-11-12T16:05:00+02:00", "2026-11-12T09:05:00-05:00"):
        done = co.run("--service", "pricing", "--environment", "production", "--at", text)
        assert done.returncode == 0, oh.said(done)
        (sighting,) = the_line(done).sightings
        assert sighting.effective_at == at(5) and sighting.effective_at.utcoffset() == timedelta(0)


def test_cs2_37_without_at_the_time_is_the_moment_the_command_runs(co: Checkout) -> None:
    started = datetime.now(UTC)
    done = co.run("--service", "pricing", "--environment", "production")
    finished = datetime.now(UTC)
    assert done.returncode == 0, oh.said(done)
    assert (
        started - timedelta(seconds=1)
        <= the_line(done).effective_at
        <= finished + timedelta(seconds=1)
    )


def test_cs2_37_an_id_of_the_pipeline_s_own_is_the_event_s_id(co: Checkout) -> None:
    assert co.ok("--id", "gha-run-8812").sightings[0].id == "gha-run-8812"


def test_cs2_37_the_default_id_names_the_event_the_same_deploy_twice_has_one_id_and_any_other_another(
    co: Checkout,
) -> None:
    def event(*args: str) -> str:
        done = co.run(*args)
        assert done.returncode == 0, oh.said(done)
        return str(the_line(done).sightings[0].id)

    same = event(*BASE)
    assert (
        event(*BASE) == same
        and event(*BASE, "--commit", co.b) == same
        and event(*BASE, "--before", co.a) == same
    )
    others = [
        event("--service", "billing", "--environment", "production", "--at", iso(at(5))),
        event("--service", "pricing", "--environment", "staging", "--at", iso(at(5))),
        event(*BASE, "--commit", co.a),
        event("--service", "pricing", "--environment", "production", "--at", iso(at(5, 1))),
        event(
            "--service",
            "pricing",
            "--environment",
            "production",
            "--at",
            "2026-11-12T14:05:00.000001Z",
        ),
    ]
    assert len({same, *others}) == 6 and all(DEFAULT_ID.match(e) for e in others)


@pytest.mark.parametrize(
    "args,scope",
    [
        ((), (1.0, None)),
        (("--fraction", "0.25"), (0.25, None)),
        (("--fraction", "0.25", "--random", "yes"), (0.25, True)),
        (("--fraction", "0.5", "--random", "no"), (0.5, False)),
        (("--fraction", "0.5", "--random", "unknown"), (0.5, None)),
        (("--fraction", "1", "--random", "no"), (1.0, False)),
        (("--random", "no"), (1.0, False)),
    ],
)
def test_cs2_37_fraction_and_random_say_who_got_it(
    args: tuple[str, ...], scope: tuple[float, bool | None], co: Checkout
) -> None:
    change = co.ok(*args)
    assert (change.scope.fraction, change.scope.random) == scope


def as_the_source_rebuilds_it(change: Any, pinnable: frozenset[str]) -> tuple[Any, ...]:
    (s,) = change.sightings
    return (
        change.service,
        change.kind,
        change.environment,
        change.before,
        change.after,
        change.scope,
        pinnable,
        s.source,
        s.id,
        s.effective_at,
        s.precision,
        s.evidence,
    )


def test_cs2_37_the_line_appended_to_a_spool_gives_that_change_from_the_pipeline_source(
    co: Checkout, tmp_path: Path
) -> None:
    spool = tmp_path / "spool"
    spool.mkdir()
    out = spool / "deploys.jsonl"
    first = co.run(*BASE, "--before", co.a[:12], "--out", str(out))
    second = co.run(
        "--service",
        "pricing",
        "--environment",
        "production",
        "--at",
        iso(at(6)),
        "--commit",
        co.a,
        "--out",
        str(out),
    )
    assert first.returncode == 0 and second.returncode == 0, oh.said(first) + oh.said(second)
    assert out.read_bytes() == first.stdout + second.stdout, "each run appended its one line"
    got = oh.polled(oh.pipeline(co.registry, spool=str(spool)))
    assert [as_the_source_rebuilds_it(c, c.pinnable) for c in got] == [
        as_the_source_rebuilds_it(the_line(first), oh.BOTH),
        as_the_source_rebuilds_it(the_line(second), frozenset({"after"})),
    ]


def test_cs2_37_the_line_sent_as_a_signed_push_gives_that_change_from_the_pipeline_source(
    co: Checkout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with oh.Listener() as listener:
        done = co.run(
            *BASE,
            "--before",
            co.a,
            "--to",
            listener.url,
            "--secret-env",
            SECRET_ENV,
            env={SECRET_ENV: SECRET},
        )
    assert done.returncode == 0, oh.said(done)
    (request,) = listener.requests
    assert request["body"] == done.stdout, "the same bytes as the line on standard output"
    assert request["headers"]["poisson-signature"] == signature(done.stdout)
    assert request["headers"]["content-type"] == "application/x-ndjson"
    monkeypatch.setenv(SECRET_ENV, SECRET)
    loaded = oh.pipeline(co.registry, secret_env=SECRET_ENV)
    got = pu.run_receive(
        loaded,
        headers={"Poisson-Signature": request["headers"]["poisson-signature"]},
        body=request["body"],
    )
    assert got.error is None and got.refused == ()
    assert [as_the_source_rebuilds_it(c, c.pinnable) for c in got.changes] == [
        as_the_source_rebuilds_it(the_line(done), oh.BOTH)
    ]


# --- CS2.18, CS2.19: how it resolves a commit ----------------------------------------------------------


def test_cs2_18_a_short_id_is_resolved_and_the_command_never_emits_one(co: Checkout) -> None:
    change = co.ok("--commit", co.side[:12], "--before", co.a[:12])
    assert (change.before, change.after) == (co.a, co.side)
    done = co.run(*BASE, "--commit", co.side[:12], "--before", co.a[:12])
    printed = oh.said(done)
    for full in (co.a, co.b, co.side):
        for found in re.findall(full[:7] + "[0-9a-f]*", printed):
            assert found == full, f"{found} is a commit id that is not a full id"


def test_cs2_18_a_before_that_is_a_full_id_is_taken_as_given_when_the_checkout_does_not_hold_it(
    co: Checkout,
) -> None:
    assert co.ok("--before", co.x).before == co.x


def test_cs2_unheld_commit_a_commit_that_is_a_full_id_the_checkout_does_not_hold_is_taken_as_given(
    co: Checkout,
) -> None:
    # Inside a checkout, like `--before`.
    assert not co.repo.readable(co.x)
    change = co.ok("--commit", co.x)
    assert (change.before, change.after) == (None, co.x)
    both = co.ok("--commit", co.x, "--before", co.b)
    assert (both.before, both.after) == (co.b, co.x)
    neither = co.ok("--commit", co.x, "--before", "e" * 40)
    assert (neither.before, neither.after) == ("e" * 40, co.x)


def test_cs2_unheld_commit_the_same_in_a_shallow_checkout_that_does_not_hold_the_commit(
    co: Checkout, tmp_path: Path
) -> None:
    shallow = og.clone(co.repo, tmp_path / "shallow", depth=1)
    assert not shallow.readable(co.a)
    done = deploy(*BASE, "--commit", co.a, cwd=shallow.path)
    assert done.returncode == 0, oh.said(done)
    assert the_line(done).after == co.a


def test_cs2_unheld_commit_a_full_id_that_is_not_held_named_as_both_commits_is_still_nothing_changed(
    co: Checkout,
) -> None:
    done = co.run(*BASE, "--commit", co.x, "--before", co.x)
    assert done.returncode == 0 and done.stdout == b"" and done.stderr.strip() != b""


def test_cs2_unheld_commit_only_a_full_id_is_taken_as_given_a_short_one_the_checkout_does_not_hold_is_exit_1(
    co: Checkout,
) -> None:
    for name in (co.x[:39], co.x[:12], co.x + "f"):
        done = co.run(*BASE, "--commit", name)
        assert done.returncode == 1 and done.stdout == b"", oh.said(done)


CAPITALS = ["F" * 40, "f" * 39 + "F", "A" + "f" * 39, "0123456789ABCDEF0123456789abcdef01234567"]


@pytest.mark.parametrize("named", CAPITALS)
def test_cs2_capital_commit_a_commit_of_40_hexadecimal_characters_with_a_capital_that_the_checkout_does_not_hold_is_exit_1(
    named: str,
    co: Checkout,
) -> None:
    # A full id is lowercase, so this is not one and is not taken as given.
    assert len(named) == 40 and named != named.lower() and not co.repo.readable(named.lower())
    done = co.run(*BASE, "--commit", named)
    assert done.returncode == 1, oh.said(done)
    assert done.stdout == b""


def test_cs2_capital_commit_the_same_commit_in_lowercase_is_a_full_id_and_is_taken_as_given(
    co: Checkout,
) -> None:
    # The control: a full id is taken as given.
    for named in CAPITALS:
        assert co.ok("--commit", named.lower()).after == named.lower()


def test_cs2_capital_commit_outside_a_checkout_too(co: Checkout, tmp_path: Path) -> None:
    outside = tmp_path / "not-a-checkout"
    outside.mkdir()
    for named in CAPITALS:
        refused = deploy(*BASE, "--commit", named, cwd=outside)
        assert refused.returncode == 1 and refused.stdout == b"", oh.said(refused)
    assert deploy(*BASE, "--commit", CAPITALS[0].lower(), cwd=outside).returncode == 0


def test_cs2_unheld_commit_the_line_for_a_commit_no_clone_holds_offers_the_pipeline_source_no_after_side(
    co: Checkout, tmp_path: Path
) -> None:
    spool = tmp_path / "spool"
    spool.mkdir()
    done = co.run(*BASE, "--commit", co.x, "--before", co.a, "--out", str(spool / "deploys.jsonl"))
    assert done.returncode == 0, oh.said(done)
    (change,) = oh.polled(oh.pipeline(co.registry, spool=str(spool)))
    assert (change.before, change.after, change.pinnable) == (co.a, co.x, frozenset({"before"}))


@pytest.mark.parametrize(
    "which", ["no-such-name", "short-none", "short-several", "before-short-none", "before-several"]
)
def test_cs2_38_exit_1_a_commit_that_cannot_be_resolved_to_one_full_id(
    which: str, co: Checkout
) -> None:
    args = {
        "no-such-name": ("--commit", "no-such-branch"),
        "short-none": ("--commit", "0ddba11"),
        "short-several": ("--commit", "?"),
        "before-short-none": ("--before", "0ddba11"),
        "before-several": ("--before", "?"),
    }[which]
    if "?" in args:
        args = (args[0], co.repo.ambiguous_prefix())
    done = co.run(*BASE, *args)
    assert done.returncode == 1, oh.said(done)
    assert done.stdout == b""


def test_cs2_19_the_command_resolves_head_in_a_shallow_checkout(
    co: Checkout, tmp_path: Path
) -> None:
    shallow = og.clone(co.repo, tmp_path / "shallow", depth=1)
    assert (shallow.dot_git / "shallow").exists() and not shallow.readable(co.a)
    done = deploy(*BASE, cwd=shallow.path)
    assert done.returncode == 0, oh.said(done)
    assert the_line(done).after == co.b
    # The earlier commit is not in the shallow checkout; as a full id it is taken as given.
    stated = deploy(*BASE, "--before", co.a, cwd=shallow.path)
    assert stated.returncode == 0 and the_line(stated).before == co.a


def test_cs2_38_outside_a_git_checkout_both_commits_must_be_full_ids(
    co: Checkout, tmp_path: Path
) -> None:
    outside = tmp_path / "not-a-checkout"
    outside.mkdir()
    done = deploy(*BASE, "--commit", co.b, "--before", co.a, cwd=outside)
    assert done.returncode == 0, oh.said(done)
    assert (the_line(done).before, the_line(done).after) == (co.a, co.b)
    for args in (
        (),
        ("--commit", "HEAD"),
        ("--commit", co.b[:12]),
        ("--commit", co.b, "--before", co.a[:12]),
        ("--commit", "main"),
    ):
        refused = deploy(*BASE, *args, cwd=outside)
        assert refused.returncode == 1 and refused.stdout == b"", oh.said(refused)


# --- CS2.38: the exit codes ------------------------------------------------------------------------------


def test_cs2_38_exit_0_when_before_and_commit_are_the_same_commit_nothing_changed(
    co: Checkout,
) -> None:
    for args in (
        ("--before", "HEAD"),
        ("--before", co.b),
        ("--commit", co.a, "--before", co.a[:12]),
        ("--commit", "main", "--before", co.b),
    ):
        done = co.run(*BASE, *args)
        assert done.returncode == 0, oh.said(done)
        assert done.stdout == b"", "nothing changed, so nothing is reported"
        assert done.stderr.strip() != b"", "one line on standard error says so"


BAD_ARGUMENTS: dict[str, tuple[str, ...]] = {
    "no-service": ("--environment", "production", "--at", iso(at(5))),
    "no-environment": ("--service", "pricing", "--at", iso(at(5))),
    "nothing": (),
    "service-not-an-identifier": (
        "--service",
        "pricing service",
        "--environment",
        "production",
        "--at",
        iso(at(5)),
    ),
    "service-empty": ("--service", "", "--environment", "production", "--at", iso(at(5))),
    "environment-not-an-identifier": (
        "--service",
        "pricing",
        "--environment",
        "prod\tuction",
        "--at",
        iso(at(5)),
    ),
    "id-not-an-identifier": (*BASE, "--id", "run 8812"),
    "at-with-no-zone": (
        "--service",
        "pricing",
        "--environment",
        "production",
        "--at",
        "2026-11-12T14:05:00",
    ),
    "at-not-a-time": ("--service", "pricing", "--environment", "production", "--at", "yesterday"),
    "fraction-zero": (*BASE, "--fraction", "0"),
    "fraction-negative": (*BASE, "--fraction=-0.5"),
    "fraction-above-one": (*BASE, "--fraction", "1.5"),
    "fraction-not-a-number": (*BASE, "--fraction", "half"),
    "fraction-nan": (*BASE, "--fraction", "nan"),
    "all-traffic-is-not-a-random-split": (*BASE, "--fraction", "1", "--random", "yes"),
    "all-traffic-by-default-is-not-a-random-split": (*BASE, "--random", "yes"),
    "random-another-word": (*BASE, "--fraction", "0.5", "--random", "maybe"),
    "to-without-secret-env": (*BASE, "--to", "http://127.0.0.1:9/deploys"),
    "to-plain-http-elsewhere": (
        *BASE,
        "--to",
        "http://deploys.example.invalid/hook",
        "--secret-env",
        SECRET_ENV,
    ),
    "to-plain-http-an-address-elsewhere": (
        *BASE,
        "--to",
        "http://192.0.2.10/hook",
        "--secret-env",
        SECRET_ENV,
    ),
    "to-plain-http-a-name-that-begins-like-this-machine": (
        *BASE,
        "--to",
        "http://127.0.0.1.example.invalid/hook",
        "--secret-env",
        SECRET_ENV,
    ),
    "to-plain-http-localhost-as-a-subdomain": (
        *BASE,
        "--to",
        "http://localhost.example.invalid/hook",
        "--secret-env",
        SECRET_ENV,
    ),
}


@pytest.mark.parametrize("name", sorted(BAD_ARGUMENTS))
def test_cs2_38_exit_2_the_arguments_are_wrong_and_nothing_is_printed_or_sent(
    name: str, co: Checkout, tmp_path: Path
) -> None:
    socket_log = tmp_path / "sockets.log"
    done = co.run(*BAD_ARGUMENTS[name], env={SECRET_ENV: SECRET}, socket_log=socket_log)
    assert done.returncode == 2, oh.said(done)
    assert done.stdout == b""
    assert not socket_log.exists(), "nothing was sent, and nothing was looked up"


def test_cs2_38_to_without_secret_env_sends_nothing(co: Checkout) -> None:
    with oh.Listener() as listener:
        done = co.run(*BASE, "--to", listener.url, env={SECRET_ENV: SECRET})
    assert done.returncode == 2 and done.stdout == b"" and listener.requests == []


@pytest.mark.parametrize("status", [200, 201, 204])
def test_cs2_38_exit_0_the_report_was_made_and_sent_once(status: int, co: Checkout) -> None:
    with oh.Listener(status) as listener:
        done = co.run(
            *BASE, "--to", listener.url, "--secret-env", SECRET_ENV, env={SECRET_ENV: SECRET}
        )
    assert done.returncode == 0, oh.said(done)
    assert len(listener.requests) == 1 and listener.requests[0]["body"] == done.stdout
    assert the_line(done).after == co.b


def test_cs2_38_this_machine_by_name_is_allowed_over_plain_http(co: Checkout) -> None:
    with oh.Listener() as listener:
        url = listener.url.replace("127.0.0.1", "localhost")
        done = co.run(*BASE, "--to", url, "--secret-env", SECRET_ENV, env={SECRET_ENV: SECRET})
    # `localhost` may resolve to an address the listener is not on; either way it is not refused as an argument.
    assert done.returncode in (0, 3), oh.said(done)
    assert the_line(done).after == co.b


@pytest.mark.parametrize("status", [301, 400, 401, 404, 500, 503])
def test_cs2_38_exit_3_the_post_was_answered_with_anything_but_a_2xx_and_the_line_is_still_printed(
    status: int, co: Checkout
) -> None:
    with oh.Listener(status) as listener:
        done = co.run(
            *BASE, "--to", listener.url, "--secret-env", SECRET_ENV, env={SECRET_ENV: SECRET}
        )
    assert done.returncode == 3, oh.said(done)
    assert the_line(done).after == co.b, (
        "the line is on standard output, so the pipeline can keep it"
    )
    assert len(listener.requests) == 1, "one POST; the command does not retry"


def test_cs2_38_exit_3_the_post_failed_and_the_line_is_still_printed(co: Checkout) -> None:
    done = co.run(
        *BASE, "--to", oh.closed_port_url(), "--secret-env", SECRET_ENV, env={SECRET_ENV: SECRET}
    )
    assert done.returncode == 3, oh.said(done)
    assert the_line(done).after == co.b


def test_cs2_38_exit_3_the_file_could_not_be_written_and_the_line_is_still_printed(
    co: Checkout, tmp_path: Path
) -> None:
    a_directory, read_only = tmp_path / "a-directory", tmp_path / "read-only.jsonl"
    a_directory.mkdir()
    read_only.write_text("")
    read_only.chmod(0o444)
    for out in (a_directory, read_only):
        done = co.run(*BASE, "--out", str(out))
        assert done.returncode == 3, oh.said(done)
        assert the_line(done).after == co.b
    assert read_only.read_text() == ""


def test_cs2_38_exit_3_when_the_file_was_written_and_the_post_failed(
    co: Checkout, tmp_path: Path
) -> None:
    out = tmp_path / "deploys.jsonl"
    done = co.run(
        *BASE,
        "--out",
        str(out),
        "--to",
        oh.closed_port_url(),
        "--secret-env",
        SECRET_ENV,
        env={SECRET_ENV: SECRET},
    )
    assert done.returncode == 3 and out.read_bytes() == done.stdout


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_cs2_38_exit_1_the_secret_s_variable_is_unset_or_empty_and_nothing_is_printed_or_sent(
    value: str | None, co: Checkout
) -> None:
    env = {} if value is None else {SECRET_ENV: value}
    with oh.Listener() as listener:
        done = co.run(*BASE, "--to", listener.url, "--secret-env", SECRET_ENV, env=env)
    assert done.returncode == 1, oh.said(done)
    assert done.stdout == b"" and listener.requests == []


def test_cs2_38_a_report_that_was_made_and_asked_to_go_nowhere_is_exit_0(
    co: Checkout, tmp_path: Path
) -> None:
    socket_log = tmp_path / "sockets.log"
    for args in (
        (),
        ("--commit", co.a),
        ("--before", co.a, "--id", "run-1"),
        ("--fraction", "0.5", "--random", "yes"),
    ):
        done = co.run(*BASE, *args, socket_log=socket_log)
        assert done.returncode == 0, oh.said(done)
        the_line(done)
    assert not socket_log.exists(), "without --to the command opens no connection"


def test_cs2_38_the_command_reads_no_secret_it_was_not_told_to(co: Checkout) -> None:
    # A secret in the environment under the suite's name, and no --secret-env: it is not used for anything.
    done = co.run(*BASE, env={SECRET_ENV: SECRET, "POISSON_SECRET": SECRET})
    assert done.returncode == 0 and SECRET not in oh.said(done)


def test_cs2_45_the_distribution_declares_one_console_script_poisson_graph() -> None:
    project = tomllib.loads((oh.ROOT / "pyproject.toml").read_text())["project"]
    assert project.get("scripts") == {
        oh.SURFACE["console_script"]["name"]: oh.SURFACE["console_script"]["entry"]
    }
