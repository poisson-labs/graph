"""The system map: what an agent depends on, and what a change reaches.

The map holds the nodes an agent depends on (services, jobs, queues, shared code, tools, models,
prompts, memory stores, indexes), the edges between them and where each came from, and, for each
scenario, which nodes its recorded runs reached. The walk is a pure function: given the map and a
set of changed things, it gives the downstream set, each scenario's outcome, and what could not
be placed. The export writes the map and each walk as stable JSON, and a receipt of ids and
counts, which is all that leaves the customer's side by default.

Nothing here reads a clock, a file, a socket or an environment variable: every time is an
argument. The map holds no version, only where each version is read from.

These names are public here and are not re-exported from `poisson_graph`. Import the module
as `import poisson_graph.map as sysmap`.
"""

from __future__ import annotations

from ._map_evidence import edges_from_spans, layer, mark_stale, merge, run_reach
from ._map_file import SETUP_REASONS, CorePaths, SetupProblem, check_setup, core_paths
from ._map_json import from_json, to_json
from ._map_lists import missing, pin_nodes, versioned, watched_paths
from ._map_objects import (
    CLASS_OF,
    CORE_HOW,
    DOORS,
    ENDS,
    FORMS,
    HOW,
    KIND_STATUSES,
    MAP_FORMAT,
    NODE_KINDS,
    NOT_ON_MAP,
    ORIGINS,
    OUTCOMES,
    RECEIPT_FORMAT,
    RELATIONS,
    SHARED_FORMS,
    STATUSES,
    UNKNOWN_REASONS,
    WALK_FORMAT,
    Changed,
    ChangedNode,
    Citation,
    CoreReach,
    Counts,
    Downstream,
    Edge,
    InvalidMap,
    MapError,
    Node,
    NotOnMap,
    Origin,
    Outcome,
    PathEdge,
    PathTouch,
    Pending,
    PerChange,
    PinNode,
    Reach,
    Row,
    RunReach,
    SpanFacts,
    SystemMap,
    Version,
    Versioned,
    Walk,
    WalkInput,
    Watched,
)
from ._map_public import check_pair, public_map, public_walk, receipt
from ._map_setup import from_setup
from ._map_walk import changed_from_changes, changed_from_node, changed_from_paths, nearest, walk

__all__ = [
    "CLASS_OF",
    "CORE_HOW",
    "DOORS",
    "ENDS",
    "FORMS",
    "HOW",
    "KIND_STATUSES",
    "MAP_FORMAT",
    "NODE_KINDS",
    "NOT_ON_MAP",
    "ORIGINS",
    "OUTCOMES",
    "RECEIPT_FORMAT",
    "RELATIONS",
    "SETUP_REASONS",
    "SHARED_FORMS",
    "STATUSES",
    "UNKNOWN_REASONS",
    "WALK_FORMAT",
    "Changed",
    "ChangedNode",
    "Citation",
    "CorePaths",
    "CoreReach",
    "Counts",
    "Downstream",
    "Edge",
    "InvalidMap",
    "MapError",
    "Node",
    "NotOnMap",
    "Origin",
    "Outcome",
    "PathEdge",
    "PathTouch",
    "Pending",
    "PerChange",
    "PinNode",
    "Reach",
    "Row",
    "RunReach",
    "SetupProblem",
    "SpanFacts",
    "SystemMap",
    "Version",
    "Versioned",
    "Walk",
    "WalkInput",
    "Watched",
    "changed_from_changes",
    "changed_from_node",
    "changed_from_paths",
    "check_pair",
    "check_setup",
    "core_paths",
    "edges_from_spans",
    "from_json",
    "from_setup",
    "layer",
    "mark_stale",
    "merge",
    "missing",
    "nearest",
    "pin_nodes",
    "public_map",
    "public_walk",
    "receipt",
    "run_reach",
    "to_json",
    "versioned",
    "walk",
    "watched_paths",
]
