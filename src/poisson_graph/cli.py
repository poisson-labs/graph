"""The `poisson-graph` command.

`poisson-graph --help` (or `-h`) prints the command's usage on standard output and exits 0.
`poisson-graph --version` prints the distribution's name and the version its installed metadata
records, `poisson-graph 0.1.0`, and exits 0. Every other first word is handed to
`poisson_graph.git.main`, whose subcommands are `deploy` and `downstream`; it loads the
downstream package only when the first word is `downstream`.

`import poisson_graph` does not import this module, and this module imports the standard library
only: the subcommands' packages are loaded by name when the command runs.
"""

from __future__ import annotations

import importlib as _importlib
import sys as _sys
from collections.abc import Sequence as _Sequence

__all__ = ["main"]

_DISTRIBUTION = "poisson-graph"
_USAGE = """\
usage: poisson-graph [-h] [--version] {deploy,downstream} ...

One change record from git, GitHub and deploy jobs, and what is downstream of a change.

subcommands:
  deploy      report one code deploy as one report line
  downstream  what one change can reach, as one JSON document

options:
  -h, --help  print this help and exit
  --version   print the installed version and exit

poisson-graph deploy --help and poisson-graph downstream --help print each subcommand's usage.
"""


def main(argv: _Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Returns the exit code."""
    args = list(_sys.argv[1:] if argv is None else argv)
    if args[:1] in (["--help"], ["-h"]):
        _sys.stdout.write(_USAGE)
        return 0
    if args[:1] == ["--version"]:
        # Loaded here only: importlib.metadata brings in more of the standard library than the
        # subcommands need.
        from importlib import metadata

        _sys.stdout.write(f"{_DISTRIBUTION} {metadata.version(_DISTRIBUTION)}\n")
        return 0
    dispatcher = _importlib.import_module("poisson_graph.git")
    code: int = dispatcher.main(args)
    return code
