"""Our own adapter's trace module (CS2 §10): versions seen on the spans Trace imports.

- `TraceSource` (`poisson_upstream_otel:TraceSource`): the passive path. Until Trace keeps the
  facts it reads, every poll is an instrument error (§10.2).
- `detect`: the rules, a pure function of a list of `Observation`s, giving a `Detected`: the
  changes, and counts of what was dropped.

Nothing here is imported by `import poisson_upstream`. The module depends on the standard
library and Poisson Upstream's core only: no network library, no other module of the adapter, no
outside program.
"""

from __future__ import annotations

from ._detect import Detected, Observation, detect
from ._trace import TraceSource

__all__ = ["Detected", "Observation", "TraceSource", "detect"]
