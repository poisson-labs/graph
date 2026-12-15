"""Shared builders for the LF1 tests: the public names Graph adds for a setup file's check, its
core paths, the hash of declared files and the identifier rule.

Every name under test is reached when a test runs (`MAP()`, `TOP()`, `SETUP()`), never when a
module is imported, so a missing name fails the test that needs it and nothing fails at
collection.

Two oracles stand beside the functions under test, both Graph's own public behaviour as it was
before these names were added:

- **the reader**: `poisson_graph.downstream.downstream`, given the setup file as the lab's setup
  check gives it (asked about the system's own name, no repos, `home` the system's name when that
  name meets the name rule, the environment `local`). Its verdict and its words are what
  `check_setup` and `core_paths` must give.
- **the walk**: `from_setup`, then `changed_from_paths` for one path of one repo, then `walk`. A
  path is core when that walk's `core` list is not empty.

The generated declarations use paths and citations that share no text with any table's name, so
a sentence that shows a path or a citation is seen.
"""

from __future__ import annotations

import copy
import importlib
import os
import random
import re
import tempfile
import tomllib
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"
BAD = FIXTURES / "map" / "bad"

PLAIN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
AS_OF = datetime(2026, 11, 25, 12, 0, 0, tzinfo=UTC)


def TOP() -> Any:
    return importlib.import_module("poisson_graph")


def MAP() -> Any:
    return importlib.import_module("poisson_graph.map")


def SETUP() -> Any:
    return importlib.import_module("poisson_graph.setup")


def DOWN() -> Any:
    return importlib.import_module("poisson_graph.downstream")


def is_plain(value: object) -> bool:
    return isinstance(value, str) and PLAIN.fullmatch(value) is not None


# --- a small TOML writer --------------------------------------------------------------------------


def _q(text: str) -> str:
    out = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _val(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return _q(v)
    if isinstance(v, list):
        return "[" + ", ".join(_val(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_q(k)} = {_val(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"cannot write {type(v).__name__} as TOML")


def write(
    system: Any, depends: Mapping[str, Any], scenarios: Iterable[Any], *, extra: str = ""
) -> str:
    """A setup file: `[system] name`, each `[depends]` table in the order given, then the
    scenarios. A table that is not a mapping is written as a plain value."""
    out = ['schema = "poisson.setup/2"', "", "[system]", f"name = {_val(system)}", ""]
    plain = {k: v for k, v in depends.items() if not isinstance(v, Mapping)}
    if plain:
        out.append("[depends]")
        out.extend(f"{_q(k)} = {_val(v)}" for k, v in plain.items())
        out.append("")
    for name, table in depends.items():
        if not isinstance(table, Mapping):
            continue
        out.append(f"[depends.{_q(name)}]")
        out.extend(f"{_q(k)} = {_val(v)}" for k, v in table.items())
        out.append("")
    for s in scenarios:
        out += ["[[scenarios]]", f"id = {_val(s)}", ""]
    return "\n".join(out) + extra


# --- generated declarations -----------------------------------------------------------------------

HOME = "cs-agents"
OTHER = "platform"
SYSTEM = "cs-agents"
DIRS = [
    "zq-agent",
    "zq-agent/tools",
    "zq-src",
    "zq-src/llm",
    "zq-libs/money",
    "zq-svc/pricing",
    "zq-svc/gate",
    "zq-jobs/nightly",
    "zq-harness/customer",
    "zq-svc/rates",
    "zq-lib/kernel",
]
FILES = [
    "zq-prompts/system.md",
    "zq-prompts/judge.md",
    "zq-config/agent.toml",
    "zq-config/rates.toml",
    "zq-schemas/tools.json",
    "zq-config/index.json",
    "zq-config/memory.json",
]


def cite(repo: str, path: str, line: int = 1) -> str:
    return f"{repo}:{path}:{line}"


def gen(rng: random.Random) -> tuple[str, dict[str, Any], list[Any]]:
    """One declaration: an agent with or without paths and versions; up to three services in two
    repos with `core`, `role`, tools and calls between them; shared code used plainly or by
    `uses_release`, pinned or not; a model and a prompt joined to the agent or not; a job; a
    channel; a memory and an index; aliases, units, `run` and `deploys`."""
    t: dict[str, dict[str, Any]] = {}
    agent: dict[str, Any] = {
        "kind": "agent",
        "repo": HOME,
        "version_from": "git",
        "cited": [cite(HOME, "zq-agent/app.py")],
    }
    roll = rng.random()
    if roll < 0.75:
        agent["paths"] = rng.sample(["zq-agent", "zq-agent/tools", "zq-src"], rng.randint(1, 2))
    elif roll < 0.85:
        agent["paths"] = []
    if rng.random() < 0.3:
        agent["versions"] = {
            "prompt": {"from": "setup", "files": ["zq-prompts/system.md"], "read": "hash"}
        }
    if rng.random() < 0.15:
        agent["versions"] = {
            **agent.get("versions", {}),
            "config": {
                "from": "setup",
                "files": ["zq-config/agent.toml"],
                "read": "id",
                "key": "agent.version",
            },
        }
    if rng.random() < 0.2:
        agent["deploys"] = rng.choice(["branch", "recorded"])
    if rng.random() < 0.2:
        agent["unit"] = "agent-unit"
    agent["tools"] = ["quote", "refund"]
    t[SYSTEM] = agent
    n_services = rng.randint(0, 3)
    names = [f"svc{i}" for i in range(n_services)]
    for i, name in enumerate(names):
        r = HOME if rng.random() < 0.7 else OTHER
        s: dict[str, Any] = {
            "kind": "service",
            "repo": r,
            "version_from": "git",
            "cited": [cite(r, f"zq-svc/{i}.py")],
        }
        if rng.random() < 0.7:
            s["paths"] = [
                rng.choice(["zq-svc/pricing", "zq-svc/gate", "zq-src/llm", "zq-harness/customer"])
            ]
        roll = rng.random()
        if roll < 0.2:
            s["core"] = True
        elif roll < 0.3:
            s["core"] = False
        elif roll < 0.4:
            s["role"] = "harness"
        if rng.random() < 0.5:
            s["tools"] = [f"tool{i}"]
        if rng.random() < 0.15:
            s["versions"] = {"flag": {"from": "launchdarkly"}}
        if rng.random() < 0.1:
            s["run"] = "outside"
        t[name] = s
    if rng.random() < 0.5:
        lib: dict[str, Any] = {
            "kind": "shared",
            "form": "path",
            "repo": HOME,
            "paths": ["zq-libs/money"],
            "cited": [cite(HOME, "zq-libs/money/__init__.py")],
        }
        t["common"] = lib
        user = rng.choice([SYSTEM, *names])
        released = rng.random() < 0.25
        key = "uses_release" if released else "uses"
        t[user].setdefault(key, []).append("common")
        if released and rng.random() < 0.6:
            own = t[user].get("paths") or ["zq-agent"]
            t[user].setdefault("cites", {})["common"] = {
                "dependent": [cite(t[user]["repo"], own[0] + "/uv.lock", 3)]
            }
        if rng.random() < 0.3:
            t["kernel"] = {
                "kind": "shared",
                "form": "path",
                "repo": rng.choice([HOME, OTHER]),
                "paths": ["zq-lib/kernel"],
                "cited": [cite(HOME, "zq-lib/kernel/__init__.py")],
            }
            lib["uses"] = ["kernel"]
    if rng.random() < 0.6:
        t["gpt"] = {
            "kind": "model",
            "version_from": "measurement",
            "cited": [cite(HOME, "zq-agent/app.py", 2)],
        }
        if rng.random() < 0.3:
            t["gpt"]["names"] = ["gpt-x", "gpt-x-mini"]
        caller = rng.choice([SYSTEM, *names, None])
        if caller is not None:
            t[caller].setdefault("calls", []).append("gpt")
        if rng.random() < 0.2:
            t["gpt"]["core"] = False
        if rng.random() < 0.1:
            t["gpt"]["role"] = "harness"
    if rng.random() < 0.6:
        p: dict[str, Any] = {
            "kind": "prompt",
            "version_from": "setup",
            "files": [rng.choice(FILES[:2])],
            "read": "hash",
            "cited": [cite(HOME, "zq-prompts/system.md")],
        }
        if rng.random() < 0.8:
            p["repo"] = HOME if rng.random() < 0.8 else OTHER
        t["sysprompt"] = p
        reader = rng.choice([SYSTEM, *names, None])
        if reader is not None:
            t[reader].setdefault("reads", []).append("sysprompt")
        if rng.random() < 0.2:
            p["core"] = rng.random() < 0.5
        if names and rng.random() < 0.2:
            t[rng.choice(names)].setdefault("serves", []).append("sysprompt")
    for a in names:
        for b in names:
            if a != b and rng.random() < 0.3:
                t[a].setdefault("calls", []).append(b)
    for a in names:
        if rng.random() < 0.4:
            t[SYSTEM].setdefault("calls", []).append(a)
    if names and rng.random() < 0.3:
        t["nightly"] = {
            "kind": "job",
            "repo": HOME,
            "version_from": "git",
            "paths": ["zq-jobs/nightly"],
            "cited": [cite(HOME, "zq-jobs/nightly/run.py")],
            "writes": [rng.choice(names)],
        }
    if names and rng.random() < 0.25:
        t["events"] = {"kind": "channel", "cited": [cite(HOME, "zq-svc/events.py")]}
        t[names[0]].setdefault("publishes", []).append("events")
        if "nightly" in t:
            t["nightly"].setdefault("consumes", []).append("events")
        else:
            t[SYSTEM].setdefault("consumes", []).append("events")
        if rng.random() < 0.5:
            t[names[0]].setdefault("cites", {})["events"] = {
                "dependency": [cite(t[names[0]]["repo"], "zq-svc/events.py", 4)],
                "unconfirmed": True,
            }
    if rng.random() < 0.2:
        t["rates"] = {
            "kind": "service",
            "repo": HOME,
            "version_from": "git",
            "paths": ["zq-svc/rates"],
            "cited": [cite(HOME, "zq-svc/rates/app.py")],
            "tools": ["rate"],
            "versions": {
                "config": {"from": "setup", "files": ["zq-config/rates.toml"], "read": "hash"}
            },
        }
    if rng.random() < 0.25:
        t["notes"] = {
            "kind": "memory",
            "repo": rng.choice([HOME, OTHER]),
            "tools": ["recall"],
            "version_from": "setup",
            "files": ["zq-config/memory.json"],
            "read": "id",
            "key": "memory.id",
            "cited": [cite(HOME, "zq-agent/memory.py")],
        }
        if rng.random() < 0.5:
            t[SYSTEM].setdefault("reads", []).append("notes")
            if rng.random() < 0.5:
                t["notes"]["core"] = True
    if rng.random() < 0.25:
        t["docs"] = {
            "kind": "index",
            "repo": HOME,
            "tools": ["search_docs"],
            "version_from": "setup",
            "files": ["zq-config/index.json"],
            "read": "hash",
            "cited": [cite(HOME, "zq-agent/search.py")],
        }
        if rng.random() < 0.4:
            t["docs"]["core"] = rng.random() < 0.5
    for table in t.values():
        for k in (
            "calls",
            "reads",
            "uses",
            "uses_release",
            "writes",
            "publishes",
            "consumes",
            "serves",
        ):
            if k in table:
                table[k] = sorted(set(table[k]))
    scenarios: list[Any] = ["refund_request", "rebook", "lost_bag"][: rng.randint(0, 3)]
    return SYSTEM, t, scenarios


def _no(t: dict[str, Any], r: random.Random) -> None:
    return None


#: One-step mutations of a generated declaration, each reaching one refusal of the reader, or
#: none when the mutation happens to keep the file valid.
MUTATIONS: list[Callable[[dict[str, Any], random.Random], None]] = [
    lambda t, r: t[r.choice(list(t))].pop("cited", None),
    lambda t, r: t[r.choice(list(t))].__setitem__("colour", "red"),
    lambda t, r: t[SYSTEM].__setitem__("paths", ["../zq-outside"]),
    lambda t, r: t[SYSTEM].__setitem__("paths", ["/zq-abs/agent"]),
    lambda t, r: t[SYSTEM].__setitem__("paths", ["zq-agent", ""]),
    lambda t, r: t[SYSTEM].__setitem__("paths", "zq-agent"),
    lambda t, r: t[SYSTEM].__setitem__("cited", [cite(HOME, "zq-agent/app.py", 0)]),
    lambda t, r: t[SYSTEM].__setitem__("core", True),
    lambda t, r: t[r.choice(list(t))].__setitem__("kind", "databse"),
    lambda t, r: t[r.choice(list(t))].__setitem__("commit", "0" * 40),
    lambda t, r: t[SYSTEM].setdefault("calls", []).append("nowhere"),
    lambda t, r: t.__setitem__(
        "Bad Name", {"kind": "model", "version_from": "x", "cited": ["a:b:1"]}
    ),
    lambda t, r: t.__setitem__("second", dict(t[SYSTEM])),
    lambda t, r: t[SYSTEM].__setitem__("versions", {"code_deploy": {"from": "git"}}),
    lambda t, r: t[SYSTEM].__setitem__("versions", {"prompt": {"from": "setup", "read": "hash"}}),
    lambda t, r: t[SYSTEM].__setitem__(
        "versions", {"prompt": {"from": "setup", "files": ["zq-prompts/../x.md"], "read": "hash"}}
    ),
    lambda t, r: t[r.choice(list(t))].__setitem__(
        "cited", ["https://zq.example.com/blob/app.py#L1"]
    ),
    lambda t, r: t[r.choice(list(t))].__setitem__("cited", [cite(HOME, "/zq-root/app.py", 4)]),
    lambda t, r: t[SYSTEM].__setitem__("names", ["two words"]),
    lambda t, r: t[r.choice(list(t))].__setitem__("role", "judge"),
    lambda t, r: t.__setitem__(
        "lonely",
        {
            "kind": "service",
            "repo": HOME,
            "version_from": "git",
            "cited": [cite(HOME, "zq-svc/x.py")],
        },
    ),
    lambda t, r: t[SYSTEM].__setitem__(
        "cites", {"nowhere": {"dependent": [cite(HOME, "zq-agent/a.py", 2)]}}
    ),
    lambda t, r: t[SYSTEM].__setitem__("calls", [SYSTEM]),
    lambda t, r: t.__setitem__(
        "gpt-alias",
        {
            "kind": "prompt",
            "version_from": "git",
            "names": ["quote"],
            "cited": [cite(HOME, "zq-x.py")],
        },
    ),
    _no,
]


def mutated(seed: int) -> list[tuple[str, dict[str, Any], list[Any]]]:
    """The declaration of a seed, each of its one-step mutations, a scenario id listed twice and a
    scenario id that is a number."""
    rng = random.Random(seed)
    system, depends, scenarios = gen(rng)
    out = [(system, depends, scenarios)]
    for m in MUTATIONS:
        d = copy.deepcopy(depends)
        m(d, rng)
        out.append((system, d, scenarios))
    out.append((system, depends, [*scenarios, "refund_request", "refund_request"]))
    out.append((system, depends, [*scenarios, 7]))
    return out


def corpus_texts(seeds: Iterable[int]) -> list[str]:
    return [write(s, d, sc) for seed in seeds for s, d, sc in mutated(seed)]


#: The fixed cases of the parse and of the scenarios, and the files GR1 keeps one per refusal.
def fixed_texts() -> list[str]:
    good = (BAD / "_good.toml").read_text()
    out = [p.read_text() for p in sorted(BAD.glob("*.toml"))]
    for folder in ("demo", "platform", "lab"):
        out.append((FIXTURES / "map" / folder / "declaration.toml").read_text())
    out += [p.read_text() for p in sorted((FIXTURES / "map" / "earlier-form").glob("*.toml"))]
    out += [
        "this is [ not toml",
        good.replace('name = "shop"', 'name = ""'),
        good.replace('name = "shop"', "name = 7"),
        good.replace('[system]\nname = "shop"', '[systems]\nname = "shop"'),
        'system = "shop"\n' + good.replace('[system]\nname = "shop"\nid = "shop"\n', ""),
        good + '\n[[scenarios]]\nid = "a"\n[[scenarios]]\nid = "a"\n',
        good + '\n[[scenarios]]\nid = ""\n',
        good + "\n[[scenarios]]\nid = 7\n",
        good + "\n[[scenarios]]\nname = 'no id'\n",
        'scenarios = "all"\n' + good,
        "scenarios = [1, 2]\n" + good,
        'depends = "everything"\n[system]\nname = "shop"\n',
        good
        + '\n[[scenarios]]\nid = "two words"\n[[scenarios]]\nid = "sha256:'
        + _sha("two words")
        + '"\n',
        good.replace("[depends.events]", '[depends.events]\nunit = "Q Unit"'),
        good.replace('tools = ["search_docs"]', 'tools = [""]'),
        good.replace(
            '[depends.llm]\nkind = "model"', '[depends.llm]\nkind = "model"\ntools = ["think"]'
        ),
        good.replace(
            '[depends.lib]\nkind = "shared"\nform = "path"',
            '[depends.lib]\nkind = "shared"\nform = "library"',
        ),
        good.replace(
            '[depends.lib]\nkind = "shared"\nform = "path"',
            '[depends.lib]\nkind = "shared"\nform = "zip"',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ndeploys = "nightly"',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversion_from = "Git Hub"',
        ).replace('version_from = "git"\ncited = ["api:app.py:10"]', 'cited = ["api:app.py:10"]'),
        good.replace(
            '[depends.docs]\nkind = "index"',
            '[depends.docs]\nkind = "index"\nfiles = ["zq-x.json"]',
        ),
        good.replace(
            '[depends.docs]\nkind = "index"',
            '[depends.docs]\nkind = "index"\nfiles = []\nread = "hash"',
        ).replace(
            'repo = "shop"\ntools = ["search_docs"]\nversion_from = "git"',
            'repo = "shop"\ntools = ["search_docs"]\nversion_from = "setup"',
        ),
        good.replace(
            '[depends.docs]\nkind = "index"',
            '[depends.docs]\nkind = "index"\nfiles = ["zq-x.json"]\nread = "both"',
        ).replace(
            'tools = ["search_docs"]\nversion_from = "git"',
            'tools = ["search_docs"]\nversion_from = "setup"',
        ),
        good.replace(
            '[depends.docs]\nkind = "index"',
            '[depends.docs]\nkind = "index"\nfiles = ["zq-x.json"]\nread = "id"\nkey = ""',
        ).replace(
            'tools = ["search_docs"]\nversion_from = "git"',
            'tools = ["search_docs"]\nversion_from = "setup"',
        ),
        good.replace(
            '[depends.docs]\nkind = "index"',
            '[depends.docs]\nkind = "index"\nfiles = ["zq-x.json"]',
        ).replace(
            'tools = ["search_docs"]\nversion_from = "git"',
            'tools = ["search_docs"]\nversion_from = "setup"',
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\nrun = "magic"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\nversions = "all"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { weights = { from = "x" } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { code_deploy = { from = "git" } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { config = "x" }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { config = { from = "setup", files = ["c.toml"], read = "hash", colour = 1 } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { config = { files = ["c.toml"] } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\nversions = { config = { from = "setup", files = ["c.toml"], read = "hash", run = "magic" } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\ncites = "all"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncites = { lib = "x" }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncites = { lib = { colour = 1 } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncites = { lib = { dependent = [] } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncites = { lib = { dependent = ["api:a.py:2"], unconfirmed = "yes" } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncites = { lib = { dependent = "api:a.py:2" } }',
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\ncore = "yes"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"',
            '[depends.api]\nkind = "service"\ncited = "api:app.py:10"',
        ).replace('version_from = "git"\ncited = ["api:app.py:10"]', 'version_from = "git"'),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\npaths = "zq-api"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\ncalls = "llm"'
        ),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\nrepo = "API"'
        ).replace('repo = "api"\ntools = ["lookup"]', 'tools = ["lookup"]'),
        good.replace(
            '[depends.api]\nkind = "service"', '[depends.api]\nkind = "service"\nunit = "API UNIT"'
        ),
        good.replace(
            '[depends.events]\nkind = "channel"',
            '[depends.events]\nkind = "channel"\ncalls = ["api"]',
        ),
        good.replace(
            '[depends.shop]\nkind = "agent"', '[depends.shop]\nkind = "agent"\nserves = ["llm"]'
        ),
        good
        + '\n[depends.x]\nkind = "model"\nversion_from = "measurement"\ncited = ["shop:x.py:1"]\nnames = ["llm"]\n',
        good
        + '\n[depends.Upper]\nkind = "model"\nversion_from = "measurement"\ncited = ["shop:x.py:1"]\n',
        good
        + '\n[depends.sk-proj-abcdefghijklmnop]\nkind = "model"\nversion_from = "measurement"\ncited = ["shop:x.py:1"]\nKey = 1\n',
        good
        + '\n[depends.raw]\n"Weird Key" = 1\nkind = "model"\nversion_from = "measurement"\ncited = ["shop:x.py:1"]\n',
        good + "\n[depends]\nplain = 5\n",
    ]
    return out


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the reader, as the lab's setup check runs it -----------------------------------------------


def system_of(text: str | bytes) -> Any:
    """`[system] name` as written, when the file is TOML; else None."""
    try:
        data = text if isinstance(text, str) else text.decode("utf-8")
        parsed = tomllib.loads(data)
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    system = parsed.get("system")
    return system.get("name") if isinstance(system, dict) else None


def reader(text: str | bytes, folder: str | None = None) -> BaseException | None:
    """The error Graph's reader raises on a setup file, or None when it loads it."""
    down = DOWN()
    system = system_of(text)
    ask = system if isinstance(system, str) and system else "x"
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = os.path.join(tmp, "poisson.toml")
        with open(path, "wb") as handle:
            handle.write(data)
        try:
            down.downstream(
                setup=path,
                map_file=None,
                ask=down.AskNode(name=ask, change_kind=None),
                environment="local",
                repos={},
                home=system if is_plain(system) else None,
                layer=None,
                core_changed_at=None,
                min_runs=30,
                as_of=AS_OF,
            )
        except Exception as error:  # noqa: BLE001 - every refusal is compared
            return error
    return None


TABLE_KEY = re.compile(
    r"^(?:\[depends\.(?P<table>[a-z0-9][a-z0-9._-]{0,63})\]|a \[depends\] table whose name does not meet the name rule)"
    r"(?:, (?:(?P<key>[a-z0-9][a-z0-9._-]{0,63})|a key that does not meet the name rule))?: "
)
SCENARIO_SENTENCES = (
    "[[scenarios]] is not a list of tables",
    "a scenario id is not a non-empty text",
    "a scenario id is listed twice",
)
ONE_NODE = "two scenario ids, or two tool names, give one node"


def name_of(text: str) -> str:
    """The map's name for a text: itself when it is an identifier, its hash otherwise."""
    if 1 <= len(text) <= 200 and all("\x21" <= ch <= "\x7e" for ch in text):
        return text
    return "sha256:" + _sha(text)


def scenario_ids(text: str | bytes) -> list[Any]:
    data = text if isinstance(text, str) else text.decode("utf-8")
    listed = tomllib.loads(data).get("scenarios", [])
    return [entry.get("id") for entry in listed] if isinstance(listed, list) else []


def expected_problem(text: str | bytes, error: BaseException) -> tuple[str, str | None, str | None]:
    """The reason, table and key the spec's table gives for a refusal of the reader. The table and
    key are read from the reader's own sentence, which shows each exactly when it meets the name
    rule."""
    sentence = str(error)
    reason = getattr(error, "reason", None)
    if type(error).__name__ == "SetupError":
        return str(reason), None, None
    if sentence in SCENARIO_SENTENCES:
        return "scenarios", None, None
    if sentence == ONE_NODE:
        ids = [s for s in scenario_ids(text) if isinstance(s, str)]
        if len({name_of(s) for s in ids}) != len(ids):
            return "scenarios", None, None
        return "depends", None, None
    found = TABLE_KEY.match(sentence)
    if found is None:
        return "depends", None, None
    return "depends", found.group("table"), found.group("key")


def declared_paths_and_citations(text: str) -> set[str]:
    """Every path and citation a setup file declares, as written."""
    out: set[str] = set()

    def walk(value: Any, key: str | None) -> None:
        if isinstance(value, Mapping):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, str) and key in (
            "paths",
            "files",
            "cited",
            "dependent",
            "dependency",
        ):
            out.add(value)

    try:
        walk(tomllib.loads(text).get("depends", {}), None)
    except tomllib.TOMLDecodeError:
        pass
    return {v for v in out if len(v) >= 4}


# --- the walk -------------------------------------------------------------------------------------


def built_map(text: str) -> Any:
    """The map Graph's reader builds from a file that loads."""
    parsed = tomllib.loads(text)
    m = MAP()
    return m.from_setup(
        system=parsed["system"]["name"],
        environment="local",
        depends=parsed.get("depends", {}),
        scenarios=[s.get("id") for s in parsed.get("scenarios", [])],
        granted=[],
        as_of=AS_OF,
    )


def walk_says_core(m: Any, repo: str, path: str) -> bool:
    """Whether a change to one path of one repo, placed by Graph's path door, makes the walk's
    `core` list non-empty."""
    mod = MAP()
    touch = mod.PathTouch(repo=repo, paths=(path,), renamed_from=(), whole=False)
    items, unmatched = mod.changed_from_paths(m, touches=[touch], services=[])
    w = mod.walk(
        m,
        door="paths",
        changed=items,
        min_runs=30,
        core_changed_at=None,
        change_set=None,
        unmatched_paths=unmatched,
        declaration_changed=False,
    )
    return len(w.core) > 0


def covers(declared: str, path: str) -> bool:
    declared = declared.rstrip("/")
    return path == declared or path.startswith(declared + "/")


def covered(result: Any, path: str) -> bool:
    return bool(result.whole) or any(covers(p, path) for p in result.paths)


def candidates(text: str) -> tuple[list[str], list[str]]:
    """The paths to try, in two lists. First: each declared path, a file under it, each declared
    file, a near miss beside each, and paths no table names; for these `core_paths` covers a path
    exactly when the walk calls it core. Second: a file under a declared file, which `core_paths`
    counts as a directory and the walk matches exactly; for these it is never narrower."""
    paths, files = _declared(text)
    exact = {"README.md", "zz-unnamed/x.py", "zq-unnamed.py"}
    for value in paths:
        exact |= {
            value,
            value + "/x.py",
            value + "/deep/y.py",
            value + "ly.py",
            value + "-near/x.py",
        }
        exact.add(value.rsplit("/", 1)[0] + "/zq-beside.py")
    for value in files:
        exact |= {value, value + "ly.py", value + ".bak"}
        exact.add(value.rsplit("/", 1)[0] + "/zq-beside.py")
    under = {f + "/x.py" for f in files} - exact
    keep = sorted(p for p in exact if p and not p.startswith(("/", "../")))
    return keep, sorted(under)


def _declared(text: str) -> tuple[set[str], set[str]]:
    """Every `paths` entry and every `files` entry a setup file declares."""
    paths: set[str] = set()
    files: set[str] = set()
    depends = tomllib.loads(text).get("depends", {})
    for table in depends.values():
        if isinstance(table, Mapping):
            paths |= {v for v in table.get("paths", []) if isinstance(v, str)}
            files |= {v for v in table.get("files", []) if isinstance(v, str)}
            for entry in (table.get("versions") or {}).values():
                if isinstance(entry, Mapping):
                    files |= {v for v in entry.get("files", []) if isinstance(v, str)}
    return paths, files


def repos_named(text: str) -> list[str]:
    depends = tomllib.loads(text).get("depends", {})
    return sorted(
        {
            t["repo"]
            for t in depends.values()
            if isinstance(t, Mapping) and isinstance(t.get("repo"), str)
        }
    )


def has_agent_table(text: str) -> bool:
    depends = tomllib.loads(text).get("depends", {})
    return any(isinstance(t, Mapping) and t.get("kind") == "agent" for t in depends.values())


def reorder(text: str, seed: int) -> str:
    """The same declaration with its tables, keys and list entries written in another order."""
    parsed = tomllib.loads(text)
    rng = random.Random(seed)

    def shuffle(value: Any) -> Any:
        if isinstance(value, dict):
            items = list(value.items())
            rng.shuffle(items)
            return {k: shuffle(v) for k, v in items}
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            copied = list(value)
            rng.shuffle(copied)
            return copied
        return value

    depends = shuffle(parsed.get("depends", {}))
    return write(
        parsed["system"]["name"], depends, [s.get("id") for s in parsed.get("scenarios", [])]
    )
