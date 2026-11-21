"""What is downstream of a change: one question, answered from what is on this machine.

`downstream` takes one ask (a node's name, files, the working tree's uncommitted changes, or a
pull request read from the local clone), builds the system map from `poisson.toml` and a file of
recorded runs where one exists, runs the system map's walk, and returns one answer. `to_json`
writes it as one JSON document, `poisson.downstream/1`, which holds the walk, the map and the
receipt as their own bytes and the counts a sentence needs. It words nothing: every sentence
is the caller's.

- `downstream`, with `AskNode`, `AskFiles`, `AskWorkingTree` and `AskPullRequest`.
- `Answer`, with `Asked`, `LayerUse` and `Tally`; `to_json` and `from_json`.
- The run layer, `poisson.run_layer/1`: `RunLayer`, `LayerRun`, `read_layer`, `write_layer`.
- `run`: the `poisson-upstream downstream` subcommand.
- `DownstreamError`, with `SetupError`, `RepoError` and `LayerError`, each carrying a `reason`.

Nothing here is imported by `import poisson_upstream` or `import poisson_upstream.map`. The
package depends on the standard library, Poisson Upstream's core and its map, and, for the
working-tree and pull-request asks only, the `git` program (2.24 or later; a partial clone needs
2.44 or later). It opens no network connection, and answering a question writes nothing.

Import it as `import poisson_upstream_downstream as downstream_of`, or its names directly.
"""

from __future__ import annotations

from ._answer import downstream
from ._command import run
from ._envelope import from_json, to_json
from ._layer import read_layer, write_layer
from ._objects import (
    ASKS,
    DOWNSTREAM_FORMAT,
    HOME_FROM,
    LAYER_FORMAT,
    LAYER_OBSERVES,
    LAYER_STATES,
    MAX_LAYER_RUNS,
    NOT_LOOKED_AT,
    Answer,
    Asked,
    AskFiles,
    AskNode,
    AskPullRequest,
    AskWorkingTree,
    DownstreamError,
    LayerError,
    LayerRun,
    LayerUse,
    RepoError,
    RunLayer,
    SetupError,
    Tally,
)

__all__ = [
    "ASKS",
    "DOWNSTREAM_FORMAT",
    "HOME_FROM",
    "LAYER_FORMAT",
    "LAYER_OBSERVES",
    "LAYER_STATES",
    "MAX_LAYER_RUNS",
    "NOT_LOOKED_AT",
    "Answer",
    "AskFiles",
    "AskNode",
    "AskPullRequest",
    "AskWorkingTree",
    "Asked",
    "DownstreamError",
    "LayerError",
    "LayerRun",
    "LayerUse",
    "RepoError",
    "RunLayer",
    "SetupError",
    "Tally",
    "downstream",
    "from_json",
    "read_layer",
    "run",
    "to_json",
    "write_layer",
]
