"""`python -m poisson_graph` runs the `poisson-graph` command: the same words, the same output and
the same exit code as the script."""

from __future__ import annotations

import sys

from poisson_graph.cli import main

sys.exit(main())
