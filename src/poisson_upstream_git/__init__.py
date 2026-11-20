"""Our own adapter's git family (CS2 §5 to §7): change sources that need no partner.

- `BranchSource` (`poisson_upstream_git:BranchSource`): movements of each registered repo's
  watched refs, read from the clone's own log, as code deploys at approximate times.
- `GitHubSource` (`poisson_upstream_git:GitHubSource`): deployments GitHub records as having
  succeeded, read from its REST API, at exact times.
- `PipelineSource` (`poisson_upstream_git:PipelineSource`): deploys a pipeline reported, as report
  lines in a spool directory or as signed pushes, at exact times.
- `sign` and `SIGNATURE_HEADER`: how a push is signed.
- `main`: the `poisson-upstream` command. Its subcommands are `deploy` and `downstream`; the
  second is `poisson_upstream_downstream`'s, imported only when it is asked for.

Each source is loaded by `poisson_upstream.load_source` from its import path with its settings as
keywords. Nothing here is imported by `import poisson_upstream`. The modules depend on the
standard library, Poisson Upstream's core and the `git` program (2.24 or later), and on nothing
else; no network library is imported until the command is asked to POST a report or the GitHub
source asks GitHub something.
"""

from __future__ import annotations

from ._branch import BranchSource
from ._command import main
from ._github import GitHubSource
from ._pipeline import SIGNATURE_HEADER, PipelineSource, sign

__all__ = ["SIGNATURE_HEADER", "BranchSource", "GitHubSource", "PipelineSource", "main", "sign"]
