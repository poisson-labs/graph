"""Our own adapter's trace module: versions seen on the spans Trace imports.

- `TraceSource` (`poisson_graph.otel:TraceSource`): the passive path. It does not read Trace's
  store yet, so every poll is an instrument error.
- `detect`: the rules, a pure function of a list of `Observation`s, giving a `Detected`: the
  changes, and counts of what was dropped.

Nothing here is imported by `import poisson_graph`. The module depends on the standard
library and Poisson Graph's core only: no network library, no other module of the adapter, no
outside program.
"""

from __future__ import annotations

from ._detect import Detected, Observation, detect
from ._trace import TraceSource

__all__ = ["Detected", "Observation", "TraceSource", "detect"]
