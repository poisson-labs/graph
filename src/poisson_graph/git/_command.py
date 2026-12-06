"""`poisson-graph deploy`, the pipeline call.

    poisson-graph deploy --service NAME --environment NAME
                            [--commit REV] [--before REV] [--at TIME] [--id ID]
                            [--fraction F] [--random yes|no|unknown]
                            [--out FILE] [--to URL --secret-env NAME]

It prints exactly one report line on standard output, and nothing else there; with `--out` it
appends the same line to a file in one write; with `--to` it POSTs the same bytes, signed. What
it says to a person goes to standard error, in plain words, and holds no path, URL, branch name,
remote, secret or content: only what the reader needs to act.

Exit codes: 0 the report was made and delivered wherever it was asked to go, or nothing changed;
2 the arguments are wrong; 3 a commit could not be resolved to one full id; 4 the report was made
and could not be delivered (the line is still on standard output); 5 the variable `--secret-env`
names is unset or empty.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import ipaddress
import math
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import NoReturn
from urllib.parse import urlsplit

from poisson_graph import Change, Scope, Sighting, to_json

from ._git import Failed, environment, is_full_id, run
from ._pipeline import SIGNATURE_HEADER, sign
from ._registry import is_identifier

OK, WRONG, UNRESOLVED, UNDELIVERED, NO_SECRET = 0, 2, 3, 4, 5
TIMEOUT_S = 30
_RANDOM = {"yes": True, "no": False, "unknown": None}


class _Stop(Exception):
    """The command stops with this exit code, after saying why on standard error."""

    def __init__(self, code: int, line: str) -> None:
        super().__init__(line)
        self.code = code


class _Helped(Exception):
    """`--help` printed the usage; the command ends with 0 and says nothing more."""


class _Parser(argparse.ArgumentParser):
    """argparse, made to say nothing of what it was given (its own messages repeat values) and
    never to end the process: `--help` returns through `main` like every other outcome."""

    def error(self, message: str) -> NoReturn:
        raise _Stop(WRONG, "the arguments are not right; see --help")

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        # argparse calls this only after printing the help, since `error` is overridden.
        raise _Helped


def _parser() -> _Parser:
    parser = _Parser(
        prog="poisson-graph deploy",
        allow_abbrev=False,
        add_help=True,
        description="Report one code deploy as one report line.",
    )
    parser.add_argument(
        "--service", required=True, help="the service that was deployed, by the name the setup uses"
    )
    parser.add_argument(
        "--environment", required=True, help="where it was deployed; there is no default"
    )
    parser.add_argument(
        "--commit", default="HEAD", help="what was deployed: any name git can resolve here (HEAD)"
    )
    parser.add_argument(
        "--before", default=None, help="what was deployed before, when the pipeline knows"
    )
    parser.add_argument(
        "--at", default=None, help="when it took effect: ISO 8601 with Z or an offset (now)"
    )
    parser.add_argument(
        "--id", default=None, help="the event's id, when the pipeline has one of its own"
    )
    parser.add_argument(
        "--fraction", default=None, help="the fraction of traffic that got it, in (0, 1] (1)"
    )
    parser.add_argument(
        "--random",
        default=None,
        help="whether that fraction was chosen at random: yes, no or unknown",
    )
    parser.add_argument("--out", default=None, help="append the line to this file")
    parser.add_argument("--to", default=None, help="POST the line to this URL, signed")
    parser.add_argument(
        "--secret-env", default=None, help="the environment variable that holds the signing secret"
    )
    return parser


def _say(line: str) -> None:
    try:
        sys.stderr.write(f"poisson-graph deploy: {line}\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def _is_local(host: str) -> bool:
    """Whether a host, as it is written, is this machine: no name is looked up."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _check_to(url: str) -> None:
    """`--to` must be `https`, or plain `http` to this machine only."""
    try:
        parts = urlsplit(url)
        scheme, host = parts.scheme.lower(), (parts.hostname or "")
        _ = parts.port  # a port that is not a number is refused here
    except ValueError:
        raise _Stop(WRONG, "--to is not a URL") from None
    if not host or not (scheme == "https" or (scheme == "http" and _is_local(host))):
        raise _Stop(WRONG, "--to must be https, or plain http to this machine")


def _when(text: str | None) -> datetime:
    if text is None:
        return datetime.now(UTC)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise _Stop(WRONG, "--at is not an ISO 8601 time") from None
    if moment.utcoffset() is None:
        raise _Stop(WRONG, "--at has no zone: give it a Z or an offset")
    return moment.astimezone(UTC)


def _scope(fraction_text: str | None, random_text: str | None) -> Scope:
    fraction = 1.0
    if fraction_text is not None:
        try:
            fraction = float(fraction_text)
        except ValueError:
            raise _Stop(WRONG, "--fraction is not a number") from None
        if not math.isfinite(fraction) or not 0 < fraction <= 1:
            raise _Stop(WRONG, "--fraction is not in (0, 1]")
    if random_text is not None and random_text not in _RANDOM:
        raise _Stop(WRONG, "--random is yes, no or unknown")
    random = None if random_text is None else _RANDOM[random_text]
    if fraction == 1 and random is True:
        raise _Stop(
            WRONG, "all traffic is not a random split: --random yes needs a --fraction below 1"
        )
    return Scope(fraction=fraction, random=random)


def _inside_checkout(env: dict[str, str]) -> bool:
    try:
        run(["rev-parse", "--git-dir"], env=env, failure="not in a checkout")
    except Failed:
        return False
    return True


def _resolve(name: str, inside: bool, env: dict[str, str], which: str) -> str:
    """A full id is taken as given; inside a checkout, any other name is
    resolved by git to one full id; outside one, only a full id will do. Never a short id."""
    if is_full_id(name):
        return name
    if inside:
        try:
            out = run(
                ["rev-list", "--no-walk", "--end-of-options", f"{name}^{{commit}}", "--"],
                env=env,
                failure="unresolved",
            )
        except Failed:
            out = b""
        found = out.decode("ascii", errors="replace").strip()
        if is_full_id(found):
            return found
        raise _Stop(UNRESOLVED, f"{which} could not be resolved to one full commit id here")
    raise _Stop(UNRESOLVED, f"{which} must be a full commit id outside a git checkout")


def _default_id(environment_name: str, service: str, after: str, when: datetime) -> str:
    """The event id when none is given: `dp-` and 16 hexadecimal characters of the SHA-256 of
    the environment, the service, the later full id and the time to the microsecond, each followed
    by a zero byte."""
    digest = hashlib.sha256()
    for part in (environment_name, service, after, when.strftime("%Y-%m-%dT%H:%M:%S.%fZ")):
        digest.update(part.encode("utf-8") + b"\x00")
    return "dp-" + digest.hexdigest()[:16]


def _append(path: str, data: bytes) -> bool:
    """Append the line to the file in one write."""
    try:
        handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    except OSError:
        return False
    try:
        return os.write(handle, data) == len(data)
    except OSError:
        return False
    finally:
        os.close(handle)


def _post(url: str, data: bytes, signature: str) -> bool:
    """One POST, never retried, never redirected; True only for a 2xx answer. The network
    library is imported here, when a URL was given, and never when the module is imported."""
    import urllib.request

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: object, **kwargs: object) -> None:
            return None

    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/x-ndjson", SIGNATURE_HEADER: signature},
    )
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT_S) as answer:
            return 200 <= int(answer.status) < 300
    except Exception:  # noqa: BLE001 - any failure to deliver is exit 4, and its words are not repeated
        return False


def _deploy(argv: Sequence[str]) -> int:
    given = _parser().parse_args(list(argv))
    for flag, value in (("--service", given.service), ("--environment", given.environment)):
        if not is_identifier(value):
            raise _Stop(
                WRONG, f"{flag} is not an identifier: 1 to 200 printable characters, no space"
            )
    if given.id is not None and not is_identifier(given.id):
        raise _Stop(WRONG, "--id is not an identifier: 1 to 200 printable characters, no space")
    for flag, value in (("--commit", given.commit), ("--before", given.before)):
        if value is not None and value.startswith("-"):
            raise _Stop(WRONG, f"{flag} begins with a dash, and is not a commit")
    when = _when(given.at)
    scope = _scope(given.fraction, given.random)
    if given.to is not None:
        if given.secret_env is None:
            raise _Stop(WRONG, "--to needs --secret-env")
        _check_to(given.to)
    secret = b""
    if given.to is not None:
        value = os.environ.get(given.secret_env, "")
        if value == "":
            raise _Stop(NO_SECRET, "the variable --secret-env names is unset or empty")
        secret = value.encode("utf-8")

    env = environment()
    inside = _inside_checkout(env)
    after = _resolve(given.commit, inside, env, "--commit")
    before = None if given.before is None else _resolve(given.before, inside, env, "--before")
    if before == after:
        _say("--before and --commit are the same commit: nothing changed, so nothing is reported")
        return OK

    event = (
        given.id
        if given.id is not None
        else _default_id(given.environment, given.service, after, when)
    )
    change = Change(
        service=given.service,
        kind="code_deploy",
        environment=given.environment,
        before=before,
        after=after,
        scope=scope,
        pinnable=frozenset(),
        sightings=(
            Sighting(
                source="pipeline", id=event, effective_at=when, precision="exact", evidence=None
            ),
        ),
    )
    line = (to_json(change) + "\n").encode("ascii")
    try:
        sys.stdout.buffer.write(line)
        sys.stdout.flush()
    except (OSError, ValueError, AttributeError):
        pass

    delivered = True
    if given.out is not None and not _append(given.out, line):
        _say("the report could not be written to the file --out names")
        delivered = False
    if given.to is not None and not _post(given.to, line, sign(line, secret=secret)):
        _say("the report could not be delivered to the URL --to names")
        delivered = False
    return OK if delivered else UNDELIVERED


def main(argv: Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Its subcommands are `deploy` and `downstream`. Returns
    the exit code.

    `downstream` is another package's. It is loaded by its name, and only when the
    first word is `downstream`: this module's own imports stay the standard library and Poisson
    Graph's core (CS2.07), and `deploy` never loads it."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "downstream":
        downstream = importlib.import_module("poisson_graph.downstream")
        code: int = downstream.run(args[1:])
        return code
    if not args or args[0] != "deploy":
        try:
            sys.stderr.write("poisson-graph: the subcommands are deploy and downstream\n")
            sys.stderr.flush()
        except (OSError, ValueError):
            pass
        return WRONG
    try:
        return _deploy(args[1:])
    except _Helped:
        return OK
    except _Stop as stop:
        _say(str(stop))
        return stop.code
