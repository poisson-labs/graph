"""The `poisson-graph` command.

`poisson-graph --help` (or `-h`) prints the command's help on standard output and exits 0.
`poisson-graph --version` prints the distribution's name and the version its installed metadata
records, `poisson-graph 0.2.3`, and exits 0; words after it are not read. Either exits 3, with
one `error:` line, when standard output cannot be written. Every other first word is handed to
`poisson_graph.git.main`, whose subcommands are `deploy` and `downstream`; it loads the
downstream package only when the first word is `downstream`.

`--debug` is the command's one option of its own. It may stand before the subcommand or among
its words, and it changes one thing: after a failure no case names, the traceback follows the
`error:` line on standard error.

Exit codes: 0 done; 1 refused, with nothing written or sent; 2 the command line is wrong; 3
stopped or failed after work started, or standard output could not be written; 130 interrupted.
A word that is not UTF-8 text is exit 2, wherever it stands. Ctrl-C ends the command with exit
130 and one line on standard error, `stopped  interrupted: ...`, which says what was kept. A
failure no case names is exit 3 with one `error:` line and no traceback. Under a subcommand's
`--json`, an interrupt and such a failure also print that subcommand's document.
`python -m poisson_graph` runs the same `main`.

`import poisson_graph` does not import this module, and this module imports the standard library
only: the subcommands' packages, and the module that writes the lines and documents, are loaded
by name when the command runs.
"""

from __future__ import annotations

import importlib as _importlib
import sys as _sys
from collections.abc import Sequence as _Sequence
from typing import Any as _Any

__all__ = ["main"]

_DISTRIBUTION = "poisson-graph"
_VERBS = ("deploy", "downstream")
_USAGE = """\
usage: poisson-graph [-h] [--version] [--debug] {deploy,downstream} ...

One change record from git, GitHub and deploy jobs, and what is downstream of a change.

subcommands:
  deploy      report one code deploy as one report line
  downstream  what one change can reach, as one JSON document

options:
  -h, --help  print this help and exit
  --version   print the installed version and exit
  --debug     after an unexpected failure, print the traceback on standard error; it may
              stand before or after the subcommand (default: off)

example:
  poisson-graph downstream pricing

poisson-graph deploy --help and poisson-graph downstream --help print each subcommand's usage.
"""


def main(argv: _Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Returns the exit code: 0, 1, 2, 3 or 130."""
    args = list(_sys.argv[1:] if argv is None else argv)
    try:
        return _run(args)
    except KeyboardInterrupt:
        return _ended(args, None)
    except Exception as raised:  # noqa: BLE001 - whatever it was, it ends in one plain line
        return _ended(args, raised)


def _run(args: list[str]) -> int:
    lines = _importlib.import_module("poisson_graph._cli_document")
    lines.begin()
    if not lines.all_text(args):
        code: int = lines.not_text()
        return code
    words, _debug = lines.lead(args)
    if words[:1] in (["--help"], ["-h"]):
        return _printed(lines, _USAGE)
    if words[:1] == ["--version"]:
        # Loaded here only: importlib.metadata brings in more of the standard library than the
        # subcommands need.
        from importlib import metadata

        return _printed(lines, f"{_DISTRIBUTION} {metadata.version(_DISTRIBUTION)}\n")
    dispatcher = _importlib.import_module("poisson_graph.git")
    exit_code: int = dispatcher.main(args)
    return exit_code


def _printed(lines: _Any, text: str) -> int:
    """The help or the version on standard output: 0, or 3 with its `error:` line when standard
    output could not be written."""
    if lines.put(text):
        return int(lines.DONE)
    lines.error(lines.OUTPUT_LOST)
    return int(lines.FAILED)


def _ended(args: list[str], raised: Exception | None) -> int:
    """The command was interrupted (`raised` is `None`) or failed before a subcommand's own code
    could end the run: while a package loaded, in this module, or in a subcommand's first lines.
    Says so in the subcommand's own words when the words name one, and under its `--json`
    prints its stop or failure document."""
    code = 130 if raised is None else 3
    try:
        lines = _importlib.import_module("poisson_graph._cli_document")
        if lines.ended():
            # A subcommand ended the run; this was a second interrupt while it did.
            return code
        rest, debug = lines.lead(args)
        verb = rest[0] if rest[:1] and rest[0] in _VERBS else None
        as_json = False
        if verb is not None:
            as_json, among = lines.flags(verb, rest[1:])
            debug = debug or among
        if raised is None:
            lines.stopped(verb, as_json)
        else:
            lines.failed(verb, as_json, debug, raised)
    except KeyboardInterrupt:
        pass
    return code
