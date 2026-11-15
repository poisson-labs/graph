"""Our own adapter's setup source (CS2 §9): the versions the setup declares.

`SetupSource` (`poisson_upstream_setup:SetupSource`) reads the files each registered repo declares
as holding a prompt, a tool schema, a config, an index id or a memory id, as committed at the two
tips of each movement of a watched ref, hashes them on this machine, and reports a change for each
node whose version differs, at an approximate time. Only a hash leaves, or a declared id that is
an identifier where the declaration says the file holds an id (`read = "id"`).

It is loaded by `poisson_upstream.load_source` from its import path. Nothing here is imported by
`import poisson_upstream`.
"""

from __future__ import annotations

from ._setup import SetupSource

__all__ = ["SetupSource"]
