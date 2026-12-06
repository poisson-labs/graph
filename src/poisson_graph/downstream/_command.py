"""`poisson-graph downstream`, the command.

A thin wrapper: it reads its arguments, makes each path absolute against its own current folder,
calls `downstream`, and prints `to_json` of the answer as one line. Standard output holds the
envelope and nothing else, and is empty on exit 2 to 5. Standard error holds plain words for a
person: the command's own, which never repeat an argument, a path, a value read from a file or
anything git printed. The command words nothing about the result.

    poisson-graph downstream NODE [--kind KIND]
    poisson-graph downstream [--file PATH ...] [--path REPO:PATH ...]
    poisson-graph downstream --working-tree [--since REV]
    poisson-graph downstream --pr [--base REV] [--head REV] [--in REPO]

    common:  [--setup FILE | --map FILE] [--environment NAME] [--as-of TIME]
             [--repo NAME=PATH ...] [--here NAME] [--layer FILE | --no-layer]
             [--core-changed-at TIME] [--min-runs N] [--json]
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from poisson_graph import NewerFormat
from poisson_graph.map import InvalidMap

from ._answer import downstream
from ._envelope import to_json
from ._objects import (
    AskFiles,
    AskNode,
    AskPullRequest,
    AskWorkingTree,
    LayerError,
    RepoError,
    SetupError,
)

ANSWERED, NOT_ON_MAP, WRONG, SETUP, GIT, LAYER = 0, 1, 2, 3, 4, 5

SETUP_NAME = "poisson.toml"
LAYER_PLACE = (".poisson", "upstream", "layer.json")
DEFAULT_ENVIRONMENT = "local"
DEFAULT_AS_OF = datetime(1970, 1, 1, tzinfo=UTC)
DEFAULT_MIN_RUNS = 30
_NONE_FOUND = "no setup file was found in the current folder or above it in the checkout"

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
_FLAGS = ("--working-tree", "--pr", "--no-layer", "--json")
USAGE = (
    "usage: poisson-graph downstream (NODE [--kind KIND] | [--file PATH ...] "
    "[--path REPO:PATH ...] | --working-tree [--since REV] | --pr [--base REV] [--head REV] "
    "[--in REPO]) [--setup FILE | --map FILE] [--environment NAME] [--as-of TIME] "
    "[--repo NAME=PATH ...] [--here NAME] [--layer FILE | --no-layer] "
    "[--core-changed-at TIME] [--min-runs N] [--json]"
)


class _Wrong(Exception):
    """The arguments are wrong. The line is the command's own and repeats no argument."""


def _say(line: str) -> None:
    try:
        sys.stderr.write(f"poisson-graph downstream: {line}\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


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
            raise _Wrong("an option is not one of this command's; see the usage")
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


def _moment(text: str, option: str) -> datetime:
    """A time written with a `Z` or an offset, as a time in UTC."""
    try:
        read = datetime.fromisoformat(text)
    except ValueError:
        raise _Wrong(f"{option} is not a time written with a Z or an offset") from None
    if read.tzinfo is None or read.utcoffset() is None:
        raise _Wrong(f"{option} is not a time written with a Z or an offset")
    return read.astimezone(UTC)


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
        ask = AskNode(name=words[0], change_kind=one("--kind"))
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
        beside = os.path.join(os.path.dirname(setup), *LAYER_PLACE)
        if os.path.isfile(beside):
            call["layer"] = beside
    environment = one("--environment")
    call.update(
        setup=setup,
        map_file=None,
        environment=DEFAULT_ENVIRONMENT if environment is None else environment,
        as_of=DEFAULT_AS_OF if as_of is None else _moment(as_of, "--as-of"),
    )
    return call, found is None


def run(argv: Sequence[str]) -> int:
    """The `downstream` subcommand: the words after `downstream`. Prints the envelope as one
    line and returns the exit code: 0 answered; 1 a node ask whose name matches no node, with
    the envelope still printed; 2 the arguments are wrong; 3 the setup file or the declaration
    was refused; 4 git could not answer; 5 the run layer was refused. A `-h` or `--help`
    anywhere among the words prints the usage on standard output and returns 0."""
    if any(word in ("-h", "--help") for word in argv):
        sys.stdout.write(USAGE + "\n")
        sys.stdout.flush()
        return ANSWERED
    none_found = False
    try:
        call, none_found = _call(argv)
        answer = downstream(**call)
    except _Wrong as wrong:
        _say(str(wrong))
        return WRONG
    except SetupError as refused:
        if none_found and refused.reason == "not_found":
            # Nobody gave a path: the command looked for the file and found none.
            refused = SetupError("not_found", _NONE_FOUND)
        _say(str(refused))
        return SETUP
    except InvalidMap as refused:
        _say(f"the declaration was refused: {refused}")
        return SETUP
    except RepoError as refused:
        _say(str(refused))
        return GIT
    except LayerError as refused:
        _say(str(refused))
        return LAYER
    except NewerFormat:
        _say("a file is written in a newer format than this version reads")
        return LAYER
    except (ValueError, TypeError) as wrong:
        _say(f"the arguments are not right: {wrong}")
        return WRONG
    line = to_json(answer)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
    if isinstance(call["ask"], AskNode) and answer.walk.not_on_map:
        return NOT_ON_MAP
    return ANSWERED
