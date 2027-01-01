"""What the `poisson-graph` command prints beside a record or an envelope: the two documents
`--json` prints, their sentences, and the lines on standard error.

The documents are `poisson-graph.deploy/1` and `poisson-graph.downstream/1`. Each is one line of
strict JSON, ASCII, with `", "` and `": "` as its separators, whose first four keys are `schema`,
`verdict`, `sentence` and `next`. A report line or an envelope goes inside one as its own text,
unescaped and as the last key, so a reader finds the exact bytes between `"record": ` (or
`"answer": `) and the final `}`. A command document has no `id`: nothing hashes it, and no reader
of a `poisson.<name>/1` document takes it for one.

`flags` is the one walk that says whether `--json` and `--debug` were given. It gives the same
answer as each subcommand's own parse for every command line that parse accepts, and it is what
the command uses when it is interrupted, or fails, before the parse has run. `moment` is the one
rule for a time given as an option, and for one GitHub answers with; each caller refuses with words
of its own.

Standard error holds four kinds of line and nothing else: `error: ...`, `  next: ...`,
`note: ...` and `stopped  interrupted: ...`; with `--debug`, a traceback follows the line of an
unexpected failure.

`import poisson_graph` does not import this module. It uses the standard library only, and its
names are private: no reader outside this package's own command, its GitHub source and its tests
uses them.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

DEPLOY_SCHEMA = "poisson-graph.deploy/1"
DOWNSTREAM_SCHEMA = "poisson-graph.downstream/1"
DEPLOY_VERDICTS = ("reported", "nothing changed", "not delivered", "refused", "stopped", "failed")
DOWNSTREAM_VERDICTS = ("answered", "no match", "refused", "stopped", "failed")
DEPLOY_REASONS = ("unresolved", "no_secret")

VERBS = ("deploy", "downstream")
SCHEMAS = {"deploy": DEPLOY_SCHEMA, "downstream": DOWNSTREAM_SCHEMA}

#: The exit codes. No other is returned, and 4 never is.
DONE, REFUSED, WRONG, FAILED, INTERRUPTED = 0, 1, 2, 3, 130

HELP_COMMAND = "poisson-graph --help"
DEPLOY_HELP = "poisson-graph deploy --help"
DOWNSTREAM_HELP = "poisson-graph downstream --help"

SUBCOMMANDS = "the subcommands are deploy and downstream"
NOT_TEXT = "an argument is not UTF-8 text"
OUTPUT_LOST = "standard output could not be written"
NOTHING_REPORTED = "interrupted: nothing was reported"
NOTHING_WRITTEN = "interrupted: nothing was written"
DELIVERY_UNFINISHED = "interrupted: the report was made; delivery did not finish"
#: What an interrupt says before a subcommand has made anything; `None` is no subcommand.
NOTHING_YET = {"deploy": NOTHING_REPORTED, "downstream": NOTHING_WRITTEN, None: NOTHING_WRITTEN}
NO_MATCH = "the name matches no node on the map"
NOTHING_CHANGED = "--before and --commit are the same commit, so nothing is reported"

#: Each subcommand's options that take a value: the walk skips the word after one. They are the
#: same options as `git/_command._parser()` and `downstream/_command._VALUED` hold, written here
#: too because the walk must run when a subcommand's package could not be loaded.
VALUED = {
    "deploy": frozenset(
        {
            "--service",
            "--environment",
            "--commit",
            "--before",
            "--at",
            "--id",
            "--fraction",
            "--random",
            "--out",
            "--to",
            "--secret-env",
        }
    ),
    "downstream": frozenset(
        {
            "--kind",
            "--file",
            "--path",
            "--since",
            "--base",
            "--head",
            "--in",
            "--setup",
            "--map",
            "--environment",
            "--as-of",
            "--repo",
            "--here",
            "--layer",
            "--core-changed-at",
            "--min-runs",
        }
    ),
}

#: The end of a time written with an offset: the offset's minutes, and its seconds where it has any.
_OFFSET = re.compile(r"[+-][0-9]{2}:?([0-9]{2})(?::?([0-9]{2})(?:[.,][0-9]+)?)?\Z")


# --- the words of the command line ----------------------------------------------------------------


def all_text(words: Sequence[object]) -> bool:
    """Whether every word is UTF-8 text. A word the operating system handed over as bytes that
    are not UTF-8 is held as lone surrogates, which no strict JSON document can carry."""
    for word in words:
        if isinstance(word, str):
            try:
                word.encode("utf-8")
            except UnicodeEncodeError:
                return False
    return True


def flags(verb: str, words: Sequence[object]) -> tuple[bool, bool]:
    """Whether `--json` and `--debug` are given among a subcommand's words, read left to right:
    a word `--` ends the walk, the word after an option that takes a value is that option's
    value, and `--json` or `--debug` anywhere else is the flag."""
    valued = VALUED[verb]
    as_json = debug = skip = False
    for word in words:
        if skip:
            skip = False
        elif word == "--":
            break
        elif isinstance(word, str) and word in valued:
            skip = True
        elif word == "--json":
            as_json = True
        elif word == "--debug":
            debug = True
    return as_json, debug


def moment(text: str) -> datetime | None:
    """A time as it was written, as a time in UTC; `None` for one that names no zone. Raises
    `ValueError` for a text that is no time. Python takes an offset such as `+01:90` for `+02:30`,
    so its minutes and seconds are looked at here. A time at either end of the calendar may have no
    equal in UTC."""
    read = datetime.fromisoformat(text)
    if read.utcoffset() is None:
        return None
    offset = _OFFSET.search(text)
    if offset is not None and any(part >= "60" for part in offset.groups() if part is not None):
        raise ValueError("the offset's minutes or seconds pass 59")
    try:
        return read.astimezone(UTC)
    except OverflowError:
        raise ValueError("the time has no equal in UTC") from None


def lead(args: Sequence[str]) -> tuple[list[str], bool]:
    """A `--debug` given before the subcommand, read as if it had been given after it: the
    words with it moved there (or dropped, when no subcommand follows it), and whether it was
    given. This is the one place that reads it, for `poisson_graph.cli.main` and
    `poisson_graph.git.main` alike."""
    if args[:1] != ["--debug"]:
        return list(args), False
    if args[1:2] and args[1] in VERBS:
        return [args[1], "--debug", *args[2:]], True
    return list(args[1:]), True


# --- who ends a run -------------------------------------------------------------------------------


class _Ending:
    """Whether a subcommand's own code has ended the run, or is ending it: it printed its
    `stopped` or failure line, or it returned. Until it has, an interrupt or a failure is the
    command's to end, in that subcommand's words."""

    ended = False


def begin() -> None:
    """A run of the command starts: nothing has ended it yet."""
    _Ending.ended = False


def end() -> None:
    """A subcommand's own code has ended the run."""
    _Ending.ended = True


def ended() -> bool:
    """Whether a subcommand's own code has ended the run."""
    return _Ending.ended


# --- the sentences --------------------------------------------------------------------------------


def downstream_sentence(changed: int, reached: int, total: int, unknown: int) -> str:
    """The sentence of an answered `downstream`, from four counts of its envelope."""
    noun = "node" if changed == 1 else "nodes"
    return (
        f"{changed:,} changed {noun}; {reached:,} of {total:,} scenarios reached, "
        f"{unknown:,} unknown"
    )


def reported_sentence(service: str, environment: str, after: str) -> str:
    return f"one code deploy of {service} to {environment} at {after[:12]}"


def not_delivered_sentence(out: bool | None, to: bool | None) -> str:
    """Which deliveries failed. `False` is one asked for and not done."""
    if out is False and to is False:
        where = "the file and the URL"
    else:
        where = "the file" if out is False else "the URL"
    return f"the report was made and could not be delivered to {where}"


def failed_sentence(raised: BaseException) -> str:
    """An unexpected failure, by its class's name and none of its own words."""
    return f"an unexpected failure inside poisson-graph ({type(raised).__name__})"


# --- the documents --------------------------------------------------------------------------------


def text(value: str | None) -> str:
    """A text, or `null`, as strict ASCII JSON."""
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def member(key: str, value: str) -> str:
    """One more key of a document, after `next`: `value` is already JSON text."""
    return f", {text(key)}: {value}"


def delivered(out: bool | None, to: bool | None) -> str:
    """`deploy`'s `delivered` value: for each delivery `null` when it was not asked for, `true`
    when it was done, `false` when it was asked for and not done."""
    return json.dumps({"out": out, "to": to}, separators=(", ", ": "))


def document(
    verb: str, verdict: str, sentence: str, *, next: Sequence[str] = (), members: str = ""
) -> str:
    """One command document as one line and a newline. `members` is the text of the keys after
    `next`, each made by `member`, in the document's order."""
    commands = ", ".join(text(command) for command in next)
    return (
        f'{{"schema": {text(SCHEMAS[verb])}, "verdict": {text(verdict)}, '
        f'"sentence": {text(sentence)}, "next": [{commands}]{members}}}\n'
    )


# --- standard output and standard error -----------------------------------------------------------


def say(*lines: str) -> None:
    """Write lines to standard error, each whole or not at all. A character the stream cannot
    encode is written as a backslash escape."""
    for line in lines:
        try:
            stream = sys.stderr
            encoding = getattr(stream, "encoding", None) or "utf-8"
            whole = (line + "\n").encode(encoding, "backslashreplace").decode(encoding, "replace")
            stream.write(whole)
            stream.flush()
        except (OSError, ValueError, AttributeError, LookupError):
            pass


def error(words: str, next: str | None = None) -> None:
    """One `error:` line, and the `next:` line that names a help command where there is one."""
    if next is None:
        say(f"error: {words}")
    else:
        say(f"error: {words}", f"  next: {next}")


def put(written: str, *, as_bytes: bool = False) -> bool:
    """Write to standard output once and flush it. Returns whether it was written. When it was
    not (the reader has gone, or the stream is closed or full), nothing more is written there
    and Python is kept from reporting the failure again when it shuts down.

    `as_bytes` writes ASCII text to the stream's byte layer where it has one, so a report line
    ends with one newline byte on every platform."""
    stream = sys.stdout
    try:
        buffer = getattr(stream, "buffer", None) if as_bytes else None
        if buffer is not None:
            buffer.write(written.encode("ascii"))
        else:
            stream.write(written)
        stream.flush()
    except (OSError, ValueError, AttributeError):
        _abandon(stream)
        return False
    return True


def _abandon(stream: object) -> None:
    """Point a standard output that cannot be written at the null device, so that what is still
    buffered for it is dropped quietly when the interpreter flushes it at exit."""
    try:
        import os

        descriptor = stream.fileno()  # type: ignore[attr-defined]
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, descriptor)
        finally:
            os.close(null)
    except Exception:  # noqa: BLE001 - a stream with no descriptor of its own needs nothing
        pass


# --- the ways a run ends that no case of its own names --------------------------------------------


def not_text() -> int:
    """A word of the command line is not UTF-8 text: wrong arguments, whatever the other words."""
    error(NOT_TEXT, HELP_COMMAND)
    return WRONG


def stopped(verb: str | None, as_json: bool, sentence: str | None = None, members: str = "") -> int:
    """The command was interrupted. Writes the `stopped` line and, under `--json` for a
    subcommand, its stop document; returns 130. `sentence` is what was kept, when a subcommand
    had made something; `members` is then the document's `delivered` and `record`."""
    end()
    words = NOTHING_YET[verb] if sentence is None else sentence
    say(f"stopped  {words}")
    if as_json and verb is not None:
        put(document(verb, "stopped", words, members=members))
    return INTERRUPTED


def failed(
    verb: str | None, as_json: bool, debug: bool, raised: BaseException, members: str = ""
) -> int:
    """Something failed that no case names. Writes one line with the exception's class and none
    of its words, the traceback after it with `--debug`, and, under `--json` for a subcommand,
    its failure document; returns 3."""
    end()
    sentence = failed_sentence(raised)
    say(f"error: {sentence}; run it again with --debug to print the traceback")
    if debug:
        _traceback(raised)
    if as_json and verb is not None:
        put(document(verb, "failed", sentence, members=members))
    return FAILED


def _traceback(raised: BaseException) -> None:
    try:
        import traceback

        whole = "".join(traceback.format_exception(type(raised), raised, raised.__traceback__))
        stream = sys.stderr
        encoding = getattr(stream, "encoding", None) or "utf-8"
        stream.write(whole.encode(encoding, "backslashreplace").decode(encoding, "replace"))
        stream.flush()
    except Exception:  # noqa: BLE001 - the line above it has already said what failed
        pass
