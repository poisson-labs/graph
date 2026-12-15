"""Hand-written histories for the branch source and the setup source, each a real
repository built where the test says, with what the source must report written out by hand.

Each case is held twice: by the adapter's tests (`test_cs2_branch.py`, `test_cs2_setup.py`), and
by the slow reference (`test_cs2_reference.py`), which needs no adapter. Every expected value is
written here by hand, with `hashlib` and `hmac` directly, and never taken from the reference.

Times: the ref of every case is created twenty minutes before the suite's zero and moves at whole
minutes after it; every case is polled over `own_helpers.SINCE` to `UNTIL`, which holds them all,
the creation included. Because each log begins with the entry that created its ref, the log is
whole and a poll may start at any time. The two real clones of
`shallow_pair` keep no such entry and are polled from their first fetch (`own_helpers.FETCHED_SINCE`).
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_git import Spec
from tests.own_helpers import at, decl, entry, mid, svc
from tests.own_reference import row

CREATED = at(-20)
KEY = "a-key-that-stays-with-the-customer"


@dataclass
class Case:
    registry: list[dict[str, Any]]  # the `repos` setting
    repos: list[og.Repo]  # the clones, in the registry's order
    ids: dict[str, str]  # the commits by the names the case uses
    branch: list[ref.Row] | None = (
        None  # what BranchSource must report, or None when the case is not about it
    )
    setup: list[ref.Row] | None = None  # what SetupSource must report
    key: str | None = None  # the value of the hash key's variable, when the case uses one
    notes: dict[str, Any] = field(default_factory=dict)

    def models(self) -> list[ref.Model]:
        return [
            oh.model_of(repo, registered) for repo, registered in zip(self.repos, self.registry)
        ]


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def keyed(data: bytes, key: str = KEY) -> str:
    return "hmac-sha256:" + hmac.new(key.encode(), data, hashlib.sha256).hexdigest()


def code(**versions: int) -> dict[str, bytes]:
    """A small monorepo's files, each area at the version given (0 when not named)."""
    v = {
        name: versions.get(name, 0)
        for name in ("pricing", "pricing_v2", "search", "billing", "common", "docs")
    }
    return {
        "services/pricing/app.py": f"PRICING = {v['pricing']}\n".encode(),
        "services/pricing-v2/app.py": f"PRICING_V2 = {v['pricing_v2']}\n".encode(),
        "services/search/app.py": f"SEARCH = {v['search']}\n".encode(),
        "services/billing/app.py": f"BILLING = {v['billing']}\n".encode(),
        "libs/common/util.py": f"COMMON = {v['common']}\n".encode(),
        "docs/readme.md": f"docs {v['docs']}\n".encode(),
    }


# --- the branch source ----------------------------------------------------------------------------


def plain(root: Path) -> Case:
    """One repo, one service that is the whole repo, two pushes."""
    r = og.Repo(root / "pricing-service")
    c0, c1, c2 = r.commits(
        [
            Spec({"app.py": "v0\n"}),
            Spec({"app.py": "v1\n"}, parent=0),
            Spec({"app.py": "v2\n"}, parent=1),
        ]
    )
    r.move(c0, CREATED)
    r.move(c1, at(1))
    r.move(c2, at(2))
    n = "pricing-service"
    return Case(
        registry=[entry(r, n)],
        repos=[r],
        ids={"c0": c0, "c1": c1, "c2": c2},
        branch=[
            row("pricing", c0, c1, at(1), mid(n, c0, c1, at(1))),
            row("pricing", c1, c2, at(2), mid(n, c1, c2, at(2))),
        ],
    )


def force(root: Path) -> Case:
    """A to B, forced back to A, pushed to B again. B shares no history with A."""
    r = og.Repo(root / "pricing-service")
    a, b = r.commits([Spec({"app.py": "a\n"}), Spec({"app.py": "b\n", "other.py": "x\n"})])
    r.move(a, CREATED)
    r.move(b, at(1))
    r.move(a, at(2), message="fetch origin: forced-update")
    r.move(b, at(3))
    n = "pricing-service"
    return Case(
        registry=[entry(r, n)],
        repos=[r],
        ids={"a": a, "b": b},
        branch=[
            row("pricing", a, b, at(1), mid(n, a, b, at(1))),
            row("pricing", b, a, at(2), mid(n, b, a, at(2))),
            row("pricing", a, b, at(3), mid(n, a, b, at(3))),
        ],
    )


def same_second(root: Path) -> Case:
    """A to B, back to A and to B again, all three inside one second: the third is the second
    entry of the log with those two tips and that time, so its ordinal is 1."""
    r = og.Repo(root / "pricing-service")
    a, b = r.commits([Spec({"app.py": "a\n"}), Spec({"app.py": "b\n"}, parent=0)])
    r.move(a, CREATED)
    r.move(b, at(1))
    r.move(a, at(1))
    r.move(b, at(1))
    n = "pricing-service"
    return Case(
        registry=[entry(r, n)],
        repos=[r],
        ids={"a": a, "b": b},
        branch=[
            row("pricing", a, b, at(1), mid(n, a, b, at(1), 0)),
            row("pricing", b, a, at(1), mid(n, b, a, at(1), 0)),
            row("pricing", a, b, at(1), mid(n, a, b, at(1), 1)),
        ],
    )


def equal_tips(root: Path) -> Case:
    """The ref is created, then its log records an entry whose two tips are equal, then one push."""
    r = og.Repo(root / "pricing-service")
    c0, c1 = r.commits([Spec({"app.py": "v0\n"}), Spec({"app.py": "v1\n"}, parent=0)])
    r.move(c0, CREATED)
    r.raw_entry(c0, c0, at(1))
    r.move(c1, at(2))
    n = "pricing-service"
    return Case(
        registry=[entry(r, n)],
        repos=[r],
        ids={"c0": c0, "c1": c1},
        branch=[row("pricing", c0, c1, at(2), mid(n, c0, c1, at(2)))],
    )


MONO_SERVICES = [
    svc("pricing", ["services/pricing"]),
    svc("pricing-next", ["services/pricing-v2"]),
    svc("search", ["services/search"]),
    svc("libs", ["libs"]),
    svc("common", ["libs/common", "docs"]),
    svc("web", []),
    svc("billing", ["services/billing"], deploys="recorded"),
]


def monorepo(root: Path) -> Case:
    """Seven services in one repo: five with their own paths (two of them overlapping, one a
    directory whose name begins with another's), one that is the whole repo, one recorded."""
    r = og.Repo(root / "mono")
    c0, c1, c2, c3, c4, c5, c6, c7 = r.commits(
        [
            Spec(code()),
            Spec(code(pricing=1), parent=0),  # pricing only
            Spec({**code(pricing=1), "NOTICE": "a file under no service's paths\n"}, parent=1),
            Spec(
                {
                    **code(pricing=1, common=1, billing=1),
                    "NOTICE": "a file under no service's paths\n",
                },
                parent=2,
            ),
            Spec(code(pricing=1, common=1, billing=1, search=1, pricing_v2=1), parent=3),
            Spec(
                code(pricing=2, common=1, billing=1, search=1, pricing_v2=1), parent=4
            ),  # pricing again
            Spec(
                code(pricing=2, common=1, billing=1, search=2, pricing_v2=1), parent=5
            ),  # never deployed
            Spec(
                code(pricing=2, common=1, billing=2, search=1, pricing_v2=1), parent=6
            ),  # search put back
        ]
    )
    r.move(c0, CREATED)
    for minute, tip in enumerate((c1, c2, c3, c4, c5, c7), start=1):
        r.move(tip, at(minute))
    n = "mono"
    m = [
        mid(n, old, new, at(minute))
        for minute, (old, new) in enumerate(
            ((c0, c1), (c1, c2), (c2, c3), (c3, c4), (c4, c5), (c5, c7)), start=1
        )
    ]
    return Case(
        registry=[entry(r, n, services=MONO_SERVICES)],
        repos=[r],
        ids=dict(
            zip(("c0", "c1", "c2", "c3", "c4", "c5", "c6", "c7"), (c0, c1, c2, c3, c4, c5, c6, c7))
        ),
        branch=[
            # 1: pricing's own file changed.
            row("pricing", c0, c1, at(1), m[0]),
            row("web", c0, c1, at(1), m[0]),
            # 2: a file under no declared path: only the service that is the whole repo.
            row("web", c1, c2, at(2), m[1]),
            # 3: a shared file changed: both services over it; billing changed too and is recorded.
            row("libs", c2, c3, at(3), m[2]),
            row("common", c2, c3, at(3), m[2]),
            row("web", c2, c3, at(3), m[2]),
            # 4: search, and the directory whose name begins with pricing's.
            row("search", c3, c4, at(4), m[3]),
            row("pricing-next", c3, c4, at(4), m[3]),
            row("web", c3, c4, at(4), m[3]),
            # 5: pricing again: its `before` is its own last version, three movements back.
            row("pricing", c1, c5, at(5), m[4]),
            row("web", c4, c5, at(5), m[4]),
            # 6: two commits at once; search changed in the first and was put back in the second,
            #    so tip to tip it did not change. Billing did, and is recorded.
            row("web", c5, c7, at(6), m[5]),
        ],
    )


def two_repos(root: Path) -> Case:
    """Two registered repos whose branches move in the same second."""
    a, b = og.Repo(root / "alpha"), og.Repo(root / "beta")
    a0, a1 = a.commits([Spec({"a.py": "0\n"}), Spec({"a.py": "1\n"}, parent=0)])
    b0, b1 = b.commits([Spec({"b.py": "0\n"}), Spec({"b.py": "1\n"}, parent=0)])
    a.move(a0, CREATED)
    b.move(b0, CREATED)
    a.move(a1, at(1))
    b.move(b1, at(1))
    return Case(
        registry=[
            entry(a, "alpha", services=[svc("alpha-api")]),
            entry(b, "beta", services=[svc("beta-api")]),
        ],
        repos=[a, b],
        ids={"a0": a0, "a1": a1, "b0": b0, "b1": b1},
        branch=[
            row("alpha-api", a0, a1, at(1), mid("alpha", a0, a1, at(1))),
            row("beta-api", b0, b1, at(1), mid("beta", b0, b1, at(1))),
        ],
    )


def two_environments(root: Path) -> Case:
    """One repo, two watched refs, each its own environment and its own chain."""
    r = og.Repo(root / "pricing-service")
    c0, c1, c2 = r.commits(
        [
            Spec({"app.py": "v0\n"}),
            Spec({"app.py": "v1\n"}, parent=0),
            Spec({"app.py": "v2\n"}, parent=1),
        ]
    )
    r.move(c0, CREATED)
    r.move(c0, CREATED, ref=og.STAGING)
    r.move(c1, at(1), ref=og.STAGING)
    r.move(c2, at(2), ref=og.STAGING)
    r.move(c1, at(3))
    n = "pricing-service"
    watch = ((og.WATCHED, "production"), (og.STAGING, "staging"))
    return Case(
        registry=[entry(r, n, watch=watch)],
        repos=[r],
        ids={"c0": c0, "c1": c1, "c2": c2},
        branch=[
            row(
                "pricing",
                c0,
                c1,
                at(1),
                mid(n, c0, c1, at(1), ref_=og.STAGING),
                environment="staging",
            ),
            row(
                "pricing",
                c1,
                c2,
                at(2),
                mid(n, c1, c2, at(2), ref_=og.STAGING),
                environment="staging",
            ),
            row("pricing", c0, c1, at(3), mid(n, c0, c1, at(3))),
        ],
    )


GONE_SERVICES = [
    svc("pricing", ["services/pricing"]),
    svc("search", ["services/search"]),
    svc("web", []),
    svc("billing", ["services/billing"], deploys="recorded"),
]


def _gone_history(root: Path) -> tuple[og.Repo, tuple[str, str, str, str]]:
    r = og.Repo(root / "mono")
    c0, c1, c2, c3 = r.commits(
        [
            Spec(code()),
            Spec(code(pricing=1), parent=0),  # pricing only
            Spec(code(pricing=1, docs=1), parent=1),  # no service with paths
            Spec(code(pricing=1, docs=1, search=1), parent=2),  # search only
        ]
    )
    r.move(c0, CREATED)
    r.move(c1, at(1))
    r.move(c2, at(2))
    r.move(c3, at(3))
    return r, (c0, c1, c2, c3)


def earlier_gone(root: Path) -> Case:
    """The commit the ref started at can no longer be read. The first movement only changed
    pricing; with its earlier tip gone it is reported for every service with paths, that side not
    pinnable, and search's next change takes its `before` from it."""
    r, (c0, c1, c2, c3) = _gone_history(root)
    r.drop(c0)
    n = "mono"
    m1, m2, m3 = mid(n, c0, c1, at(1)), mid(n, c1, c2, at(2)), mid(n, c2, c3, at(3))
    return Case(
        registry=[entry(r, n, services=GONE_SERVICES)],
        repos=[r],
        ids={"c0": c0, "c1": c1, "c2": c2, "c3": c3},
        branch=[
            row("pricing", c0, c1, at(1), m1, pinnable={"after"}),
            row("search", c0, c1, at(1), m1, pinnable={"after"}),
            row("web", c0, c1, at(1), m1, pinnable={"after"}),
            row("web", c1, c2, at(2), m2),
            row("search", c1, c3, at(3), m3),
            row("web", c2, c3, at(3), m3),
        ],
    )


def middle_gone(root: Path) -> Case:
    """A commit in the middle of the log can no longer be read: it is the later tip of one movement
    and the earlier tip of the next, and both are reported for every service with paths."""
    r, (c0, c1, c2, c3) = _gone_history(root)
    r.drop(c1)
    n = "mono"
    m1, m2, m3 = mid(n, c0, c1, at(1)), mid(n, c1, c2, at(2)), mid(n, c2, c3, at(3))
    return Case(
        registry=[entry(r, n, services=GONE_SERVICES)],
        repos=[r],
        ids={"c0": c0, "c1": c1, "c2": c2, "c3": c3},
        branch=[
            row("pricing", c0, c1, at(1), m1, pinnable={"before"}),
            row("search", c0, c1, at(1), m1, pinnable={"before"}),
            row("web", c0, c1, at(1), m1, pinnable={"before"}),
            row("pricing", c1, c2, at(2), m2, pinnable={"after"}),
            row("search", c1, c2, at(2), m2, pinnable={"after"}),
            row("web", c1, c2, at(2), m2, pinnable={"after"}),
            row("search", c2, c3, at(3), m3),
            row("web", c2, c3, at(3), m3),
        ],
    )


def middle_missing(root: Path) -> Case:
    """A log with two entries gone from its middle, as entries that expired by themselves. The
    ref went c0, c1, c2, c1, c3, c2, c0; the entries that took it to c2 are gone. Where the rule
    for `before` (the service's own previous version) would give a `before` equal to `after` (the
    movement c2 to c1, after pricing was last seen at c1), `before` is the movement's own earlier
    tip. Where it would not (the movement c2 to c0, after pricing was last seen at c3), the rule
    stands as written."""
    r = og.Repo(root / "mono")
    c0, c1, c2, c3 = r.commits(
        [
            Spec(code()),
            Spec(code(pricing=1), parent=0),
            Spec(code(pricing=2), parent=1),
            Spec(code(pricing=3), parent=1),
        ]
    )
    r.move(c0, CREATED)
    for minute, tip in enumerate((c1, c2, c1, c3, c2, c0), start=1):
        r.move(tip, at(minute))
    r.forget(at(2))
    r.forget(at(5))
    n = "mono"
    m1, m3, m4, m6 = (
        mid(n, c0, c1, at(1)),
        mid(n, c2, c1, at(3)),
        mid(n, c1, c3, at(4)),
        mid(n, c2, c0, at(6)),
    )
    services = [
        svc("pricing", ["services/pricing"]),
        svc("search", ["services/search"]),
        svc("web", []),
    ]
    return Case(
        registry=[entry(r, n, services=services)],
        repos=[r],
        ids={"c0": c0, "c1": c1, "c2": c2, "c3": c3},
        branch=[
            row("pricing", c0, c1, at(1), m1),
            row("web", c0, c1, at(1), m1),
            # the rule would give c1, which is `after`: the movement's own earlier tip instead
            row("pricing", c2, c1, at(3), m3),
            row("web", c2, c1, at(3), m3),
            row("pricing", c1, c3, at(4), m4),
            row("web", c1, c3, at(4), m4),
            # the rule gives c3, the service's last version the log knows of, and it stands
            row("pricing", c3, c0, at(6), m6),
            row("web", c3, c0, at(6), m6),
        ],
    )


# --- the setup source -----------------------------------------------------------------------------

P0, P1 = b"You are a support agent.\nBe brief.\n", b"You are a support agent.\nBe brief!\n"
TOOL_A, TOOL_B0, TOOL_B1 = (
    b'{"name": "refund"}\n',
    b'{"name": "lookup"}\n',
    b'{"name": "lookup", "strict": true}\n',
)
CONFIG0 = b"[refunds]\nlimit = 50\n"
DECLARED = [
    decl("support-prompt", "prompt", ["prompts/system.md"]),
    decl("support-tools", "tool_schema", ["tools/a.json", "tools/b.json"]),
    decl("app-config", "config", ["config/app.toml"]),
    decl("kb-index", "index", ["index/build.json"], read="id", key="index.build"),
    decl("agent-memory", "memory", ["memory/id.txt"], read="id"),
]


def tools(
    a: bytes, b: bytes, digest: Callable[[bytes], bytes] = lambda d: hashlib.sha256(d).digest()
) -> bytes:
    """The bytes hashed for a node of two files: each path, a zero byte and that file's 32-byte digest, in the
    paths' sorted order."""
    return b"tools/a.json\x00" + digest(a) + b"tools/b.json\x00" + digest(b)


def index(build: str) -> bytes:
    return ('{"index": {"build": "' + build + '", "chunks": 512}}\n').encode()


def _declared_files(**over: bytes | None) -> dict[str, bytes]:
    files: dict[str, bytes | None] = {
        "prompts/system.md": P0,
        "tools/a.json": TOOL_A,
        "tools/b.json": TOOL_B0,
        "config/app.toml": CONFIG0,
        "index/build.json": index("idx-480"),
        "memory/id.txt": b"mem-1\n",
        "app.py": b"v0\n",
    }
    files.update(over)
    return {path: content for path, content in files.items() if content is not None}


def _declared_history(root: Path) -> tuple[og.Repo, tuple[str, ...]]:
    r = og.Repo(root / "support-agent")
    f0 = _declared_files()
    f1 = _declared_files(**{"prompts/system.md": P1})
    f2 = {**f1, "index/build.json": index("idx-481"), "memory/id.txt": b"  mem-2 \n\n"}
    f3 = {k: v for k, v in {**f2, "tools/b.json": TOOL_B1}.items() if k != "config/app.toml"}
    f4 = {**f3, "app.py": b"v1\n"}
    f5 = {**f4, "index/build.json": index("idx 482"), "prompts/system.md": P0}
    ids = r.commits([Spec(f0)] + [Spec(f, parent=i) for i, f in enumerate((f1, f2, f3, f4, f5))])
    r.move(ids[0], CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    return r, tuple(ids)


def declared(root: Path) -> Case:
    """Five declared nodes, one of each kind, over five movements: a prompt edited and put back,
    an index id and a memory id moved, one file of two changed, a config file removed, a movement
    that touched no declared file, and an index id that is not an identifier."""
    r, (c0, c1, c2, c3, c4, c5) = _declared_history(root)
    n = "support-agent"
    m = [
        mid(n, old, new, at(minute))
        for minute, (old, new) in enumerate(
            ((c0, c1), (c1, c2), (c2, c3), (c3, c4), (c4, c5)), start=1
        )
    ]
    return Case(
        registry=[entry(r, n, services=[svc("support-agent")], declared=DECLARED)],
        repos=[r],
        ids=dict(zip(("c0", "c1", "c2", "c3", "c4", "c5"), (c0, c1, c2, c3, c4, c5))),
        setup=[
            row("support-prompt", sha(P0), sha(P1), at(1), m[0], kind="prompt", source="setup"),
            row(
                "kb-index",
                "idx-480",
                "idx-481",
                at(2),
                m[1],
                kind="index",
                source="setup",
                pinnable=(),
            ),
            row(
                "agent-memory",
                "mem-1",
                "mem-2",
                at(2),
                m[1],
                kind="memory",
                source="setup",
                pinnable=(),
            ),
            row(
                "support-tools",
                sha(tools(TOOL_A, TOOL_B0)),
                sha(tools(TOOL_A, TOOL_B1)),
                at(3),
                m[2],
                kind="tool_schema",
                source="setup",
            ),
            row("app-config", sha(CONFIG0), "absent", at(3), m[2], kind="config", source="setup"),
            # the fourth movement changed no declared file
            row("support-prompt", sha(P1), sha(P0), at(5), m[4], kind="prompt", source="setup"),
            row(
                "kb-index",
                "idx-481",
                sha(b"idx 482"),
                at(5),
                m[4],
                kind="index",
                source="setup",
                pinnable=(),
            ),
        ],
    )


def declared_keyed(root: Path) -> Case:
    """The same history under a hash key: every hash is an HMAC-SHA256 under it; a declared id
    that is an identifier is still emitted as it stands."""
    r, (c0, c1, c2, c3, c4, c5) = _declared_history(root)
    n = "support-agent"
    m = [
        mid(n, old, new, at(minute))
        for minute, (old, new) in enumerate(
            ((c0, c1), (c1, c2), (c2, c3), (c3, c4), (c4, c5)), start=1
        )
    ]

    def mac(data: bytes) -> bytes:
        return hmac.new(KEY.encode(), data, hashlib.sha256).digest()

    return Case(
        registry=[entry(r, n, services=[svc("support-agent")], declared=DECLARED)],
        repos=[r],
        key=KEY,
        ids=dict(zip(("c0", "c1", "c2", "c3", "c4", "c5"), (c0, c1, c2, c3, c4, c5))),
        setup=[
            row("support-prompt", keyed(P0), keyed(P1), at(1), m[0], kind="prompt", source="setup"),
            row(
                "kb-index",
                "idx-480",
                "idx-481",
                at(2),
                m[1],
                kind="index",
                source="setup",
                pinnable=(),
            ),
            row(
                "agent-memory",
                "mem-1",
                "mem-2",
                at(2),
                m[1],
                kind="memory",
                source="setup",
                pinnable=(),
            ),
            row(
                "support-tools",
                keyed(tools(TOOL_A, TOOL_B0, mac)),
                keyed(tools(TOOL_A, TOOL_B1, mac)),
                at(3),
                m[2],
                kind="tool_schema",
                source="setup",
            ),
            row("app-config", keyed(CONFIG0), "absent", at(3), m[2], kind="config", source="setup"),
            row("support-prompt", keyed(P1), keyed(P0), at(5), m[4], kind="prompt", source="setup"),
            row(
                "kb-index",
                "idx-481",
                keyed(b"idx 482"),
                at(5),
                m[4],
                kind="index",
                source="setup",
                pinnable=(),
            ),
        ],
    )


def declared_earlier_gone(root: Path) -> Case:
    """The commit the ref started at can no longer be read: the first movement reports every
    declared node, moved or not, with no `before` and only its later side to pin."""
    r, (c0, c1, c2, c3, c4, c5) = _declared_history(root)
    r.drop(c0)
    n = "support-agent"
    m1 = mid(n, c0, c1, at(1))
    rest = declared_rows_after_first(n, (c0, c1, c2, c3, c4, c5))
    return Case(
        registry=[entry(r, n, services=[svc("support-agent")], declared=DECLARED)],
        repos=[r],
        ids=dict(zip(("c0", "c1", "c2", "c3", "c4", "c5"), (c0, c1, c2, c3, c4, c5))),
        setup=[
            row(
                "support-prompt",
                None,
                sha(P1),
                at(1),
                m1,
                kind="prompt",
                source="setup",
                pinnable={"after"},
            ),
            row(
                "support-tools",
                None,
                sha(tools(TOOL_A, TOOL_B0)),
                at(1),
                m1,
                kind="tool_schema",
                source="setup",
                pinnable={"after"},
            ),
            row(
                "app-config",
                None,
                sha(CONFIG0),
                at(1),
                m1,
                kind="config",
                source="setup",
                pinnable={"after"},
            ),
            row("kb-index", None, "idx-480", at(1), m1, kind="index", source="setup", pinnable=()),
            row(
                "agent-memory", None, "mem-1", at(1), m1, kind="memory", source="setup", pinnable=()
            ),
            *rest,
        ],
    )


def declared_later_gone(root: Path) -> Case:
    """The later tip of the first movement can no longer be read:
    nothing is reported at that movement, and the next one, whose earlier tip is that same commit,
    reports every declared node, moved or not, with no `before` and only its later side to pin."""
    r, (c0, c1, c2, c3, c4, c5) = _declared_history(root)
    r.drop(c1)
    n = "support-agent"
    m2 = mid(n, c1, c2, at(2))
    rest = [
        r_ for r_ in declared_rows_after_first(n, (c0, c1, c2, c3, c4, c5)) if r_["at"] != at(2)
    ]
    return Case(
        registry=[entry(r, n, services=[svc("support-agent")], declared=DECLARED)],
        repos=[r],
        ids=dict(zip(("c0", "c1", "c2", "c3", "c4", "c5"), (c0, c1, c2, c3, c4, c5))),
        setup=[
            # nothing at the first movement: its later tip cannot be read
            row(
                "support-prompt",
                None,
                sha(P1),
                at(2),
                m2,
                kind="prompt",
                source="setup",
                pinnable={"after"},
            ),
            row(
                "support-tools",
                None,
                sha(tools(TOOL_A, TOOL_B0)),
                at(2),
                m2,
                kind="tool_schema",
                source="setup",
                pinnable={"after"},
            ),
            row(
                "app-config",
                None,
                sha(CONFIG0),
                at(2),
                m2,
                kind="config",
                source="setup",
                pinnable={"after"},
            ),
            row("kb-index", None, "idx-481", at(2), m2, kind="index", source="setup", pinnable=()),
            row(
                "agent-memory", None, "mem-2", at(2), m2, kind="memory", source="setup", pinnable=()
            ),
            *rest,
        ],
    )


def declared_last_gone(root: Path) -> Case:
    """The tip the ref is at now can no longer be read: nothing is reported at the
    last movement, and no later movement has come to report it."""
    r, (c0, c1, c2, c3, c4, c5) = _declared_history(root)
    r.drop(c5)
    n = "support-agent"
    m1 = mid(n, c0, c1, at(1))
    rest = [
        r_ for r_ in declared_rows_after_first(n, (c0, c1, c2, c3, c4, c5)) if r_["at"] != at(5)
    ]
    return Case(
        registry=[entry(r, n, services=[svc("support-agent")], declared=DECLARED)],
        repos=[r],
        ids=dict(zip(("c0", "c1", "c2", "c3", "c4", "c5"), (c0, c1, c2, c3, c4, c5))),
        setup=[
            row("support-prompt", sha(P0), sha(P1), at(1), m1, kind="prompt", source="setup"),
            *rest,
        ],
    )


def declared_rows_after_first(n: str, ids: tuple[str, ...]) -> list[ref.Row]:
    c0, c1, c2, c3, c4, c5 = ids
    m = [
        mid(n, old, new, at(minute))
        for minute, (old, new) in enumerate(
            ((c0, c1), (c1, c2), (c2, c3), (c3, c4), (c4, c5)), start=1
        )
    ]
    return [
        row(
            "kb-index", "idx-480", "idx-481", at(2), m[1], kind="index", source="setup", pinnable=()
        ),
        row(
            "agent-memory",
            "mem-1",
            "mem-2",
            at(2),
            m[1],
            kind="memory",
            source="setup",
            pinnable=(),
        ),
        row(
            "support-tools",
            sha(tools(TOOL_A, TOOL_B0)),
            sha(tools(TOOL_A, TOOL_B1)),
            at(3),
            m[2],
            kind="tool_schema",
            source="setup",
        ),
        row("app-config", sha(CONFIG0), "absent", at(3), m[2], kind="config", source="setup"),
        row("support-prompt", sha(P1), sha(P0), at(5), m[4], kind="prompt", source="setup"),
        row(
            "kb-index",
            "idx-481",
            sha(b"idx 482"),
            at(5),
            m[4],
            kind="index",
            source="setup",
            pinnable=(),
        ),
    ]


def shallow_pair(root: Path) -> tuple[og.Repo, og.Repo, dict[str, str]]:
    """Two real clones of one real repository over `file://`, one whole and one made with a depth
    of one, each fetched after every push: two pushes, a force-push to a commit with no shared
    history, and a force-push back. The clones are made when the branch is at `c1`, so the shallow
    one never held `c0`."""
    origin = og.Repo(root / "origin")
    declared_at = {"prompts/system.md": P0}
    c0, c1, c2, c3, x = origin.commits(
        [
            Spec({**code(), **declared_at}),
            Spec({**code(pricing=1), **declared_at}, parent=0),
            Spec({**code(pricing=1, search=1), "prompts/system.md": P1}, parent=1),
            Spec({**code(pricing=1, search=1, docs=1), "prompts/system.md": P1}, parent=2),
            Spec({**code(pricing=5), "prompts/system.md": P0}),
        ]
    )
    origin.branch(c1)
    full, shallow = og.clone(origin, root / "full"), og.clone(origin, root / "shallow", depth=1)
    for minute, tip in enumerate((c2, c3, x, c2), start=1):
        origin.branch(tip)
        full.fetch(at(minute))
        shallow.fetch(at(minute))
    return full, shallow, {"c0": c0, "c1": c1, "c2": c2, "c3": c3, "x": x}


SHALLOW_SERVICES = [
    svc("pricing", ["services/pricing"]),
    svc("search", ["services/search"]),
    svc("web", []),
]
SHALLOW_DECLARED = [decl("support-prompt", "prompt", ["prompts/system.md"])]


def shallow_rows(
    ids: dict[str, str], n: str = "pricing-service"
) -> tuple[list[ref.Row], list[ref.Row]]:
    """What both clones of `shallow_pair` must give: the branch source's rows, and the setup source's."""
    c1, c2, c3, x = ids["c1"], ids["c2"], ids["c3"], ids["x"]
    m = [
        mid(n, old, new, at(minute))
        for minute, (old, new) in enumerate(((c1, c2), (c2, c3), (c3, x), (x, c2)), start=1)
    ]
    branch = [
        row("search", c1, c2, at(1), m[0]),
        row("web", c1, c2, at(1), m[0]),
        row("web", c2, c3, at(2), m[1]),
        # pricing's first change in this log: its `before` is this movement's own earlier tip
        row("pricing", c3, x, at(3), m[2]),
        row("search", c2, x, at(3), m[2]),
        row("web", c3, x, at(3), m[2]),
        row("pricing", x, c2, at(4), m[3]),
        row("search", x, c2, at(4), m[3]),
        row("web", x, c2, at(4), m[3]),
    ]
    setup = [
        row("support-prompt", sha(P0), sha(P1), at(1), m[0], kind="prompt", source="setup"),
        row("support-prompt", sha(P1), sha(P0), at(3), m[2], kind="prompt", source="setup"),
        row("support-prompt", sha(P0), sha(P1), at(4), m[3], kind="prompt", source="setup"),
    ]
    return branch, setup


# --- a history with a marker in everything that must never leave -----------------------------------

MARKERS = {
    name: f"MARK7{name.upper()}7Q"
    for name in (
        "clone",
        "dir",
        "prompt",
        "schema",
        "config",
        "message",
        "author",
        "email",
        "url",
        "branch",
        "index",
    )
}


def marked(root: Path) -> Case:
    """A repo with a marker in its clone's path, a declared file's path, a service's path, a prompt
    file, a tool schema file, a config value, an index file beside its id, every commit's message,
    author and email, a branch's name and a remote's URL. Three movements; every declared node and
    the service change at each."""
    m = MARKERS
    r = og.Repo(root / f"clones-{m['clone']}" / "marked-agent")
    prompt, schema = f"prompts/{m['dir']}/system.md", "tools/schema.json"

    def tree(n: int) -> dict[str, bytes]:
        return {
            prompt: f"You are an agent. Version {n}. {m['prompt']}\n".encode(),
            schema: (
                '{"name": "refund", "description": "' + m["schema"] + '", "v": ' + str(n) + "}\n"
            ).encode(),
            "config/app.toml": f'api_base = "https://{m["config"]}.example.invalid"\nlimit = {n}\n'.encode(),
            "index/build.json": (
                '{"index": {"build": "idx-48' + str(n) + '", "note": "' + m["index"] + '"}}\n'
            ).encode(),
            f"services/{m['dir']}/app.py": f"VERSION = {n}  # {m['prompt']}\n".encode(),
        }

    said = {
        "message": f"deploy {m['message']}",
        "author": f"Dev {m['author']}",
        "email": f"{m['email']}@example.invalid",
    }
    ids = r.commits(
        [Spec(tree(0), **said)] + [Spec(tree(n), parent=n - 1, **said) for n in (1, 2, 3)]
    )
    r.git(
        "remote",
        "add",
        "origin",
        f"https://user:{m['url']}@git.example.invalid/acme/{m['url']}.git",
    )
    r.git("update-ref", f"refs/remotes/origin/{m['branch']}", ids[0])
    r.move(ids[0], CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    registered = entry(
        r,
        "marked-agent",
        services=[
            svc("agent", [f"services/{m['dir']}"]),
            svc("billing", ["billing"], deploys="recorded"),
        ],
        declared=[
            decl("agent-prompt", "prompt", [prompt]),
            decl("agent-tools", "tool_schema", [schema]),
            decl("agent-config", "config", ["config/app.toml"]),
            decl("agent-index", "index", ["index/build.json"], read="id", key="index.build"),
        ],
    )
    return Case(
        registry=[registered],
        repos=[r],
        ids={f"c{n}": sha for n, sha in enumerate(ids)},
        notes={"markers": sorted(MARKERS.values())},
    )


# --- names that look like options, patterns and revisions (CS2.40) --------------------------------

ODD_REF = "refs/remotes/origin/--upload-pack=x"
ODD_SERVICES = [
    svc("colon", [":odd"]),
    svc("dash", ["-dash"]),
    svc("star", ["a*"]),
    svc("magic", [":(glob)**"]),
]
ODD_DECLARED = [
    decl("colon-prompt", "prompt", [":odd/prompt.md"]),
    decl("dash-prompt", "prompt", ["-dash/--prompt.md"]),
    decl("star-config", "config", ["a*/*.toml"]),
    decl("at-index", "index", ["@{u}/build.json"], read="id", key="build"),
]


def odd(root: Path) -> tuple[og.Repo, list[dict[str, Any]], list[str]]:
    """A repo whose watched branch is named like an option, with paths that begin with a colon
    and a dash and paths that hold a pattern's characters."""
    r = og.Repo(root / "odd-names")

    def tree(n: int, **over: str) -> dict[str, str]:
        files = {
            ":odd/prompt.md": "prompt 0\n",
            "-dash/--prompt.md": "dash 0\n",
            "a*/*.toml": "limit = 0\n",
            "ab/app.toml": "limit = 0\n",
            "@{u}/build.json": '{"build": "idx-0"}\n',
            ":(glob)**/x": "0\n",
            "other/x": f"{n}\n",
        }
        files.update(over)
        return files

    ids = r.commits(
        [
            Spec(tree(0)),
            Spec(tree(1, **{":odd/prompt.md": "prompt 1\n"}), parent=0),
            Spec(
                tree(2, **{":odd/prompt.md": "prompt 1\n", "ab/app.toml": "limit = 1\n"}), parent=1
            ),  # under no service's paths
            Spec(
                tree(
                    3,
                    **{
                        ":odd/prompt.md": "prompt 1\n",
                        "ab/app.toml": "limit = 1\n",
                        "a*/*.toml": "limit = 1\n",
                        "-dash/--prompt.md": "dash 1\n",
                        "@{u}/build.json": '{"build": "idx-1"}\n',
                    },
                ),
                parent=2,
            ),
        ]
    )
    r.move(ids[0], CREATED, ref=ODD_REF)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute), ref=ODD_REF)
    registry = [
        entry(
            r,
            "odd-names",
            watch=[(ODD_REF, "production")],
            services=ODD_SERVICES,
            declared=ODD_DECLARED,
        )
    ]
    return r, registry, ids


CASES: dict[str, Callable[[Path], Case]] = {
    "plain": plain,
    "force": force,
    "same_second": same_second,
    "equal_tips": equal_tips,
    "monorepo": monorepo,
    "two_repos": two_repos,
    "two_environments": two_environments,
    "earlier_gone": earlier_gone,
    "middle_gone": middle_gone,
    "middle_missing": middle_missing,
    "declared": declared,
    "declared_keyed": declared_keyed,
    "declared_earlier_gone": declared_earlier_gone,
    "declared_later_gone": declared_later_gone,
    "declared_last_gone": declared_last_gone,
}
