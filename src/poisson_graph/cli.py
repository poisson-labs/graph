"""The `poisson-graph` command.

Its subcommands are `deploy` and `downstream`. Both are answered by `poisson_graph.git.main`,
which loads the downstream package only when the first word is `downstream`.

`import poisson_graph` does not import this module, and this module imports the standard library
only: the subcommands' packages are loaded by name when the command runs.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """The `poisson-graph` command. Returns the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    dispatcher = importlib.import_module("poisson_graph.git")
    code: int = dispatcher.main(args)
    return code
