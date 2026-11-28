"""The `poisson-graph` command.

`poisson-graph --version` prints the distribution's name and the version its installed metadata
records, `poisson-graph 0.1.0`, and exits 0. Every other first word is handed to
`poisson_graph.git.main`, whose subcommands are `deploy` and `downstream`; it loads the
downstream package only when the first word is `downstream`.

`import poisson_graph` does not import this module, and this module imports the standard library
only: the subcommands' packages are loaded by name when the command runs.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence

DISTRIBUTION = "poisson-graph"


def main(argv: Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Returns the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--version"]:
        # Loaded here only: importlib.metadata brings in more of the standard library than the
        # subcommands need.
        from importlib import metadata

        sys.stdout.write(f"{DISTRIBUTION} {metadata.version(DISTRIBUTION)}\n")
        return 0
    dispatcher = importlib.import_module("poisson_graph.git")
    code: int = dispatcher.main(args)
    return code
