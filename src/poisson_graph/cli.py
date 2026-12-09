"""The `poisson-graph` command.

`poisson-graph --help` (or `-h`) prints the command's help on standard output and exits 0.
`poisson-graph --version` prints the distribution's name and the version its installed metadata
records, `poisson-graph 0.1.2`, and exits 0; words after it are not read. Every other first word
is handed to `poisson_graph.git.main`, whose subcommands are `deploy` and `downstream`; it loads
the downstream package only when the first word is `downstream`.

`--debug` is the command's one option of its own. It may stand before the subcommand or among
its words, and it changes one thing: after a failure no case names, the traceback follows the
`error:` line on standard error.

Exit codes: 0 done; 1 refused, with nothing written or sent; 2 the command line is wrong; 3
stopped or failed after work started; 130 interrupted. A word that is not UTF-8 text is exit 2,
wherever it stands. Ctrl-C ends the command with exit 130 and one line on standard error,
`stopped  interrupted: ...`, which says what was kept. A failure no case names is exit 3 with one
`error:` line and no traceback. Under a subcommand's `--json`, an interrupt and such a failure
also print that subcommand's document. `python -m poisson_graph` runs the same `main`.

`import poisson_graph` does not import this module, and this module imports the standard library
only: the subcommands' packages, and the module that writes the lines and documents, are loaded
by name when the command runs.
"""

from __future__ import annotations

import importlib as _importlib
import sys as _sys
from collections.abc import Sequence as _Sequence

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


class _Progress:
    """How far one run of the command got: whether a subcommand's own code was reached."""

    def __init__(self) -> None:
        self.handed_on = False


def main(argv: _Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Returns the exit code: 0, 1, 2, 3 or 130."""
    args = list(_sys.argv[1:] if argv is None else argv)
    progress = _Progress()
    try:
        return _run(args, progress)
    except KeyboardInterrupt:
        return _ended(args, progress, None)
    except Exception as raised:  # noqa: BLE001 - whatever it was, it ends in one plain line
        return _ended(args, progress, raised)


def _run(args: list[str], progress: _Progress) -> int:
    lines = _importlib.import_module("poisson_graph._cli_document")
    if not lines.all_text(args):
        code: int = lines.not_text()
        return code
    if args[:1] == ["--debug"]:
        # Before the subcommand it is read as if it had been given after it.
        args = [args[1], "--debug", *args[2:]] if args[1:2] and args[1] in _VERBS else args[1:]
    if args[:1] in (["--help"], ["-h"]):
        lines.put(_USAGE)
        return 0
    if args[:1] == ["--version"]:
        # Loaded here only: importlib.metadata brings in more of the standard library than the
        # subcommands need.
        from importlib import metadata

        lines.put(f"{_DISTRIBUTION} {metadata.version(_DISTRIBUTION)}\n")
        return 0
    dispatcher = _importlib.import_module("poisson_graph.git")
    progress.handed_on = True
    code = dispatcher.main(args)
    return code


def _ended(args: list[str], progress: _Progress, raised: Exception | None) -> int:
    """The command was interrupted (`raised` is `None`) or failed, outside a subcommand's own
    code: while a package loaded, or in this module. Says so in the subcommand's own words when
    the first word names one, and under its `--json` prints its stop or failure document."""
    code = 130 if raised is None else 3
    if progress.handed_on:
        # A subcommand ends its own runs; this was a second interrupt while it did.
        return code
    try:
        lines = _importlib.import_module("poisson_graph._cli_document")
        debug = args[:1] == ["--debug"]
        rest = args[1:] if debug else args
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
