"""`poisson-graph downstream`, the command.

A thin wrapper: it reads its arguments, makes each path absolute against its own current folder,
calls `downstream`, and prints the answer. Standard output is empty on every exit but 0.

Where the answer goes decides its form. When standard output is a terminal it is the plain lines
of `_plain.plain_as`, for a person. Sent to a pipe or a file it is `to_json` of the answer as one
line, the envelope and nothing else. With `--json` it is one `poisson-graph.downstream/1`
document wherever it goes, with the envelope inside it as `answer`, and a refusal, an interrupt
and a failure each print their own document. Only standard output is asked whether it is a
terminal, and nothing in the environment changes the choice.

Standard error holds plain words for a person: the command's own, which never repeat an
argument, a path, a value read from a file or anything git printed. Beside an answer it is empty,
but for one `note:` line where a name or a file given matched nothing and the plain lines, which
say so themselves, were not printed.

Exit codes: 0 answered, a node ask whose name matches no node included; 1 refused: the setup
file, the declaration, a map file, git or the run layer; 2 the arguments are wrong; 3 standard
output could not be written, or something failed that no case names; 130 interrupted.

    poisson-graph downstream NODE [--kind KIND]
    poisson-graph downstream [--file PATH ...] [--path REPO:PATH ...]
    poisson-graph downstream --working-tree [--since REV]
    poisson-graph downstream --pr [--base REV] [--head REV] [--in REPO]

    common:  [--setup FILE | --map FILE] [--environment NAME] [--as-of TIME]
             [--repo NAME=PATH ...] [--here NAME] [--layer FILE | --no-layer]
             [--core-changed-at TIME] [--min-runs N] [--json] [--debug]
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from poisson_graph import NewerFormat
from poisson_graph import _cli_document as _lines
from poisson_graph._map_objects import CHANGE_KINDS, NODE_KINDS
from poisson_graph.map import InvalidMap

from ._answer import downstream
from ._envelope import to_json
from ._objects import (
    Answer,
    AskFiles,
    AskNode,
    AskPullRequest,
    AskWorkingTree,
    DownstreamError,
    LayerError,
    RepoError,
    SetupError,
)
from ._plain import plain_as, verdict

ANSWERED, REFUSED, WRONG, FAILED = _lines.DONE, _lines.REFUSED, _lines.WRONG, _lines.FAILED

SETUP_NAME = "poisson.toml"
LAYER_PLACE = (".poisson", "graph", "layer.json")
#: Where the run layer was kept before `LAYER_PLACE`. It is read when `LAYER_PLACE` holds no file,
#: so a checkout whose layer was written there keeps its runs; `LAYER_PLACE` wins when both do.
OLD_LAYER_PLACE = (".poisson", "upstream", "layer.json")
DEFAULT_ENVIRONMENT = "local"
DEFAULT_AS_OF = datetime(1970, 1, 1, tzinfo=UTC)
DEFAULT_MIN_RUNS = 30
#: The width the plain lines are written at when the terminal's own cannot be read.
DEFAULT_WIDTH = 80
_NONE_FOUND = (
    f"no setup file ({SETUP_NAME}) was found in the current folder or above it in the checkout"
)
#: The two notes. Each says where in the answer to look, by the envelope's own keys, and names
#: nothing that was given.
_NAME_NOTE = f"{_lines.NO_MATCH}; the nearest names are in the answer, under walk.not_on_map"
_FILES_NOTE = (
    "a file given is on no node of the map; the answer says which, "
    "under walk.input.unmatched_paths and asked.unplaced"
)

#: Options that take one value, and whether each may be given more than once.
_VALUED = {
    "--kind": False,
    "--file": True,
    "--path": True,
    "--since": False,
    "--base": False,
    "--head": False,
    "--in": False,
    "--setup": False,
    "--map": False,
    "--environment": False,
    "--as-of": False,
    "--repo": True,
    "--here": False,
    "--layer": False,
    "--core-changed-at": False,
    "--min-runs": False,
}
_FLAGS = ("--working-tree", "--pr", "--no-layer", "--json", "--debug")
#: Every option, in sorted order. A word that is none of them is answered from this list.
_OPTIONS = tuple(sorted([*_VALUED, *_FLAGS, "--help"]))
#: Words a person may type as an option in front of a node's name: the kinds of node, and two
#: more. A node is asked about by its name alone.
_NAME_WORDS = (frozenset(NODE_KINDS) - {"scenario"}) | {"node", "name"}
#: The end of a time written with an offset: the offset's minutes, and its seconds where it has any.
_OFFSET = re.compile(r"[+-][0-9]{2}:?([0-9]{2})(?::?([0-9]{2})(?:[.,][0-9]+)?)?\Z")
#: How alike a word and an option must be, by `difflib`'s ratio, for the option to be offered.
_NEAR = 0.8
_NOT_AN_OPTION = "an option given is not one of downstream's"
HELP = """\
usage: poisson-graph downstream NODE [--kind KIND]
       poisson-graph downstream [--file PATH ...] [--path REPO:PATH ...]
       poisson-graph downstream --working-tree [--since REV]
       poisson-graph downstream --pr [--base REV] [--head REV] [--in REPO]

       common: [--setup FILE | --map FILE] [--environment NAME] [--as-of TIME]
               [--repo NAME=PATH ...] [--here NAME] [--layer FILE | --no-layer]
               [--core-changed-at TIME] [--min-runs N] [--json] [--debug] [-h]

Say what is downstream of a change. It runs nothing and writes nothing: it reads the map
and git. At a terminal it prints the answer as a few plain lines. Sent to a pipe or a file,
it prints the whole answer as one line of JSON, the envelope.

Exactly one ask is given: a node's name, files, the working tree, or a pull request.

arguments:
  NODE                    the name of a node on the map

options:
  -h, --help              print this help and exit
  --kind KIND             with NODE: the kind of change made to it, one of code_deploy,
                      config, flag, index, memory, model, prompt, tool_schema (no default)
  --file PATH             a changed file, by its path; may be given more than once
                      (no default)
  --path REPO:PATH        a changed file, by a repo's name and a path under its root; may
                      be given more than once (no default)
  --working-tree          ask about what the working tree changes (default: off)
  --since REV             with the working tree: the commit to compare against
                      (default: HEAD)
  --pr                    ask about what a pull request changes (default: off)
  --base REV              with a pull request: the commit it starts from
                      (default: refs/remotes/origin/HEAD)
  --head REV              with a pull request: the commit it ends at (default: HEAD)
  --in REPO               with a pull request: the repo it is in, by name
                      (default: the repo the setup file is in)
  --setup FILE            the setup file
                      (default: poisson.toml here or above, up to the checkout's root)
  --map FILE              a stored map file to read in place of a setup file (no default)
  --environment NAME      the environment to answer for (default: local)
  --as-of TIME            the time to answer as of: ISO 8601 with a Z or an offset
                      (default: 1970-01-01T00:00:00Z)
  --repo NAME=PATH        where a repo's checkout is; may be given more than once
                      (no default)
  --here NAME             the name of the repo the setup file is in (no default)
  --layer FILE            the run layer to read
                      (default: .poisson/graph/layer.json beside the setup file, when it exists,
                      else .poisson/upstream/layer.json there, when it exists)
  --no-layer              read no run layer (default: off)
  --core-changed-at TIME  when the core last changed: ISO 8601 with a Z or an offset
                      (no default)
  --min-runs N            the fewest runs a scenario needs to count as known (default: 30)
  --json                  print one poisson-graph.downstream/1 document on standard output,
                      with the envelope inside it (default: off)
  --debug                 after an unexpected failure, print the traceback on standard error
                      (default: off)

example:
  poisson-graph downstream --working-tree --here cs-agents

setup file:
  poisson.toml declares the agent, what it depends on and its scenarios. The README's
  "A first run" has a whole one to start from, and "The setup file's tables" lists the
  keys each table takes.
"""


class _Wrong(Exception):
    """The arguments are wrong. The line is the command's own and repeats no argument."""


def _split(argv: Sequence[str]) -> tuple[list[str], dict[str, list[str]], set[str]]:
    """The words of the command line: the ones that are no option, each valued option's values,
    and the flags given."""
    words: list[str] = []
    values: dict[str, list[str]] = {}
    flags: set[str] = set()
    rest = list(argv)
    at = 0
    while at < len(rest):
        word = rest[at]
        at += 1
        if not isinstance(word, str):
            raise _Wrong("an argument is not a text")
        if word == "--":
            words.extend(rest[at:])
            break
        if not word.startswith("-") or word == "-":
            words.append(word)
            continue
        name, equals, joined = word.partition("=")
        if name in _FLAGS and not equals:
            flags.add(name)
            continue
        if name not in _VALUED:
            raise _Wrong(_not_an_option(name, bool(equals)))
        if equals:
            value = joined
        elif at < len(rest):
            value = rest[at]
            at += 1
        else:
            raise _Wrong(f"{name} is given no value")
        held = values.setdefault(name, [])
        if held and not _VALUED[name]:
            raise _Wrong(f"{name} is given more than once")
        held.append(value)
    return words, values, flags


def _not_an_option(word: str, valued: bool) -> str:
    """The line for a word in an option's place that is no option: `word` is the word up to its
    first `=`, and `valued` is whether an `=` followed it.

    The word itself is never printed, and neither is what followed its `=`: a key pasted where
    an option goes must not reach a log. What is printed is this command's own: an option's full
    name, or one of a fixed list of words."""
    if valued and word in (*_FLAGS, "--help"):
        return f"an option given takes no value: {word}"
    bare = word.lstrip("-").lower()
    if bare in _NAME_WORDS:
        return (
            f"{_NOT_AN_OPTION}; a node is asked about by its name alone, with no --{bare} before it"
        )
    begun = [option for option in _OPTIONS if len(word) > 2 and option.startswith(word)]
    if begun:
        return f"{_NOT_AN_OPTION}; options are written in full: {', '.join(begun)}"
    # Loaded here: a command line that is right never needs it.
    from difflib import SequenceMatcher

    alike = {option: SequenceMatcher(None, word, option).ratio() for option in _OPTIONS}
    best = max(alike.values())
    if best >= _NEAR:
        nearest = [option for option in _OPTIONS if alike[option] == best]
        return f"{_NOT_AN_OPTION}; the nearest: {', '.join(nearest)}"
    return _NOT_AN_OPTION


def _moment(text: str, option: str) -> datetime:
    """A time written with a `Z` or an offset, as a time in UTC. Python takes an offset such as
    `+01:90` for `+02:30`, so its minutes and seconds are looked at here. A time at either end of
    the calendar may have no equal in UTC."""
    wrong = _Wrong(f"{option} is not a time written with a Z or an offset")
    try:
        read = datetime.fromisoformat(text)
        if read.utcoffset() is None:
            raise wrong
        moment = read.astimezone(UTC)
    except (ValueError, OverflowError):
        raise wrong from None
    offset = _OFFSET.search(text)
    if offset is not None and any(part >= "60" for part in offset.groups() if part is not None):
        raise wrong
    return moment


def _absolute(path: str, option: str) -> str:
    if not path or "\x00" in path:
        raise _Wrong(f"{option} is given no path")
    return os.path.abspath(path)


def _find_setup() -> str | None:
    """`poisson.toml` in the current folder, or the nearest one above it up to the checkout's
    root, or `None` when there is none. A setup file above the checkout's root is never taken;
    in no checkout, only the current folder is looked in."""
    here = os.getcwd()
    folders = [here]
    at = here
    while not os.path.lexists(os.path.join(at, ".git")):
        above = os.path.dirname(at)
        if above == at:
            folders = [here]
            break
        at = above
        folders.append(at)
    for folder in folders:
        candidate = os.path.join(folder, SETUP_NAME)
        if os.path.isfile(candidate):
            return candidate
    return None


def _call(argv: Sequence[str]) -> tuple[dict[str, Any], bool]:
    """The command line as `downstream`'s arguments, and whether no `--setup` was given and none
    was found where the command looks. The command supplies the defaults; the function has
    none."""
    words, values, flags = _split(argv)

    def one(name: str) -> str | None:
        return values[name][0] if name in values else None

    asks = [
        bool(words),
        "--file" in values or "--path" in values,
        "--working-tree" in flags,
        "--pr" in flags,
    ]
    if sum(asks) != 1 or len(words) > 1:
        raise _Wrong(
            "exactly one ask is given: a node's name, files (--file and --path), "
            "--working-tree, or --pr"
        )
    for name, index in (("--kind", 0), ("--since", 2), ("--base", 3), ("--head", 3), ("--in", 3)):
        if name in values and not asks[index]:
            raise _Wrong(f"{name} does not go with this ask")
    ask: AskNode | AskFiles | AskWorkingTree | AskPullRequest
    if asks[0]:
        kind = one("--kind")
        if kind is not None and kind not in CHANGE_KINDS:
            # The value given is not printed; the kinds are the change record's own.
            raise _Wrong(
                f"--kind is not a kind of change; the kinds are: {', '.join(CHANGE_KINDS)}"
            )
        ask = AskNode(name=words[0], change_kind=kind)
    elif asks[1]:
        pairs = []
        for pair in values.get("--path", []):
            repo, colon, path = pair.partition(":")
            if not colon:
                raise _Wrong("--path is not a repo's name, a colon and a path under its root")
            pairs.append((repo, path))
        ask = AskFiles(
            paths=tuple(_absolute(path, "--file") for path in values.get("--file", [])),
            repo_paths=tuple(pairs),
        )
    elif asks[2]:
        ask = AskWorkingTree(since=one("--since"))
    else:
        ask = AskPullRequest(repo=one("--in"), base=one("--base"), head=one("--head"))

    if "--setup" in values and "--map" in values:
        raise _Wrong("--setup and --map are not given together")
    if "--layer" in values and "--no-layer" in flags:
        raise _Wrong("--layer and --no-layer are not given together")
    repos: dict[str, str] = {}
    for entry in values.get("--repo", []):
        name, equals, root = entry.partition("=")
        if not equals:
            raise _Wrong("--repo is not a repo's name, an equals sign and its folder")
        if name in repos:
            raise _Wrong("--repo names one repo twice")
        repos[name] = _absolute(root, "--repo")
    min_runs = DEFAULT_MIN_RUNS
    given_runs = one("--min-runs")
    if given_runs is not None:
        if not (given_runs.isascii() and given_runs.isdigit()):
            raise _Wrong("--min-runs is not a whole number from 1")
        min_runs = int(given_runs)
    as_of = one("--as-of")
    changed_at = one("--core-changed-at")
    layer = one("--layer")
    call: dict[str, Any] = {
        "ask": ask,
        "repos": repos,
        "home": one("--here"),
        "min_runs": min_runs,
        "core_changed_at": None if changed_at is None else _moment(changed_at, "--core-changed-at"),
        "layer": None if layer is None else _absolute(layer, "--layer"),
    }
    stored = one("--map")
    if stored is not None:
        call.update(
            setup=None,
            map_file=_absolute(stored, "--map"),
            environment=one("--environment"),
            as_of=None if as_of is None else _moment(as_of, "--as-of"),
        )
        return call, False
    given_setup = one("--setup")
    found = _find_setup() if given_setup is None else _absolute(given_setup, "--setup")
    # With none found, the path where it would be is still handed on, so that the arguments and
    # the folders are refused first, in the function's order.
    setup = os.path.join(os.getcwd(), SETUP_NAME) if found is None else found
    if layer is None and "--no-layer" not in flags:
        for place in (LAYER_PLACE, OLD_LAYER_PLACE):
            beside = os.path.join(os.path.dirname(setup), *place)
            if os.path.isfile(beside):
                call["layer"] = beside
                break
    environment = one("--environment")
    call.update(
        setup=setup,
        map_file=None,
        environment=DEFAULT_ENVIRONMENT if environment is None else environment,
        as_of=DEFAULT_AS_OF if as_of is None else _moment(as_of, "--as-of"),
    )
    return call, found is None


def _at_terminal() -> bool:
    """Whether standard output is a terminal. Standard error and standard input are not asked;
    a stream that cannot say, a closed one among them, is not a terminal."""
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _width() -> int:
    """How many characters wide standard output's terminal is, read now and never kept. The
    environment is not read."""
    try:
        return os.get_terminal_size(sys.stdout.fileno()).columns
    except (AttributeError, ValueError, OSError):
        return DEFAULT_WIDTH


def _writable(text: str) -> str:
    """The text as standard output can write it: a character its encoding does not have is
    written as a backslash escape, as on standard error."""
    try:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        return text.encode(encoding, "backslashreplace").decode(encoding, "replace")
    except LookupError:
        return text


def _written(answer: Answer, as_json: bool, at_terminal: bool) -> str:
    """What standard output holds for an answer: the command document under `--json`, the plain
    lines at a terminal, the envelope and a newline anywhere else."""
    if as_json:
        word, sentence = verdict(answer)
        return _lines.document(
            "downstream", word, sentence, members=_lines.member("answer", to_json(answer))
        )
    if at_terminal:
        return plain_as(answer, _width(), _writable)
    return to_json(answer) + "\n"


def _note(answer: Answer) -> None:
    """One `note:` line on standard error where a name asked about matches no node, or a file
    given is on no node or in no repo the command was told of. A working-tree or pull-request
    ask prints none: files outside every declared path are ordinary there."""
    asked = answer.asked
    if asked.ask == "node" and answer.walk.not_on_map:
        _lines.say(f"note: {_NAME_NOTE}")
    elif asked.ask == "files" and (answer.counts.unmatched_paths or asked.unplaced):
        _lines.say(f"note: {_FILES_NOTE}")


def _class(refused: DownstreamError) -> str:
    """The refusal's class by its public name: the nearest one this package names."""
    for known in (SetupError, RepoError, LayerError):
        if isinstance(refused, known):
            return known.__name__
    return DownstreamError.__name__


def _refused(as_json: bool, kind: str, reason: str | None, words: str, hint: bool = False) -> int:
    """A refusal: its line, and under `--json` its document. Returns 1."""
    _lines.error(words, _lines.DOWNSTREAM_HELP if hint else None)
    if as_json:
        members = _lines.member("class", _lines.text(kind)) + _lines.member(
            "reason", _lines.text(reason)
        )
        following = (_lines.DOWNSTREAM_HELP,) if hint else ()
        _lines.put(_lines.document("downstream", "refused", words, next=following, members=members))
    return REFUSED


def run(argv: Sequence[str]) -> int:
    """The `downstream` subcommand: the words after `downstream`. Prints the answer (plain
    lines at a terminal, the envelope as one line anywhere else, the command document under
    `--json`) and returns the exit code: 0 answered, a node ask whose name matches no node included;
    1 the setup file, the declaration, a map file, git or the run layer was refused; 2 the
    arguments are wrong; 3 standard output could not be written, or something failed that no
    case names; 130 interrupted. A `-h` or `--help` anywhere before a lone `--` prints the help on
    standard output and returns 0; after one, it is a name."""
    if not _lines.all_text(argv):
        return _lines.not_text()
    as_json, debug = _lines.flags("downstream", argv)
    try:
        return _answer(argv, as_json)
    except KeyboardInterrupt:
        return _lines.stopped("downstream", as_json)
    except Exception as raised:  # noqa: BLE001 - whatever it was, it ends in one plain line
        return _lines.failed("downstream", as_json, debug, raised)
    finally:
        # From here an interrupt is not this subcommand's to end: it has ended the run.
        _lines.end()


def _asks_for_help(argv: Sequence[str]) -> bool:
    """Whether `-h` or `--help` is among the words, an option's value included, before a lone `--`:
    after one, every word is a name. A `--` that is an option's value is not one."""
    valued = False
    for word in argv:
        if word in ("-h", "--help"):
            return True
        if word == "--" and not valued:
            return False
        valued = not valued and isinstance(word, str) and word in _VALUED
    return False


def _answer(argv: Sequence[str], as_json: bool) -> int:
    if _asks_for_help(argv):
        if not _lines.put(HELP):
            _lines.error(_lines.OUTPUT_LOST)
            return FAILED
        return ANSWERED
    none_found = False
    try:
        call, none_found = _call(argv)
        answer = downstream(**call)
    except _Wrong as wrong:
        _lines.error(str(wrong), _lines.DOWNSTREAM_HELP)
        return WRONG
    except SetupError as refused:
        if none_found and refused.reason == "not_found":
            # Nobody gave a path: the command looked for the file and found none. The refusal
            # is the same class and reason with the command's own line, and the help says
            # where to start.
            refused = SetupError("not_found", _NONE_FOUND)
            return _refused(as_json, "SetupError", refused.reason, str(refused), hint=True)
        return _refused(as_json, "SetupError", refused.reason, str(refused))
    except InvalidMap as refused:
        return _refused(as_json, "InvalidMap", None, f"the declaration was refused: {refused}")
    except RepoError as refused:
        hint = refused.reason == "repo_unknown"
        return _refused(as_json, "RepoError", refused.reason, str(refused), hint)
    except LayerError as refused:
        return _refused(as_json, "LayerError", refused.reason, str(refused))
    except NewerFormat:
        return _refused(
            as_json,
            "NewerFormat",
            None,
            "a file is written in a newer format than this version reads",
        )
    except DownstreamError as refused:
        return _refused(as_json, _class(refused), refused.reason, str(refused))
    except (ValueError, TypeError) as wrong:
        _lines.error(f"the arguments are not right: {wrong}", _lines.DOWNSTREAM_HELP)
        return WRONG
    at_terminal = not as_json and _at_terminal()
    if not _lines.put(_written(answer, as_json, at_terminal)):
        _lines.error(_lines.OUTPUT_LOST)
        return FAILED
    if not at_terminal:
        # The plain lines say it themselves. The note comes after the answer was written, and
        # not at all when it could not be.
        _note(answer)
    return ANSWERED
