"""The refusals of a `[depends]` table say what would be accepted, and the README's table of keys
is the reader's.

Three refusals of the setup file gain what to do after the words they had: a table that nothing
is joined to, a key its kind may not carry, and a key its kind must carry. What they offer is
tried here by loading setup files: every key of every kind, with the key and without it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests import plain_helpers as p
from tests.support.dwn1_kit import build as b

KINDS = ("agent", "service", "job", "channel", "shared", "memory", "index", "model", "prompt")
#: The name of the table of each kind in `whole()`.
NAME = {
    "agent": "a",
    "service": "svc",
    "job": "job",
    "channel": "chan",
    "shared": "lib",
    "memory": "mem",
    "index": "idx",
    "model": "mdl",
    "prompt": "pmt",
}
Tables = dict[str, dict[str, Any]]


def reader() -> Any:
    import poisson_graph._map_setup as made

    return made


def whole() -> Tables:
    """A declaration that loads, with one table of every kind, each joined to something."""

    def table(kind: str, name: str, version_from: str | None = "git", **more: Any) -> Any:
        first = {"kind": kind, "cited": [f"r:{name}/a.py:1"]}
        return {**first, **({"version_from": version_from} if version_from else {}), **more}

    return {
        "a": table(
            "agent",
            "agent",
            repo="r",
            paths=["agent"],
            calls=["svc", "svc2"],
            reads=["mem", "idx"],
            consumes=["chan"],
            uses=["lib", "lib2"],
        ),
        "svc": table("service", "svc", repo="r", paths=["svc"], tools=["t_svc"]),
        "svc2": table("service", "svc2", repo="r", paths=["svc2"], tools=["t_svc2"]),
        "job": table("job", "job", repo="r", paths=["job"], publishes=["chan"], calls=["svc"]),
        "chan": table("channel", "chan", None),
        "lib": table("shared", "lib", repo="r", form="library", paths=["lib"]),
        "lib2": table("shared", "lib2", repo="r", form="library", paths=["lib2"]),
        "mem": table("memory", "mem", "digest", tools=["t_mem"]),
        "idx": table("index", "idx", "digest", tools=["t_idx"]),
        "mdl": table("model", "mdl", "model_id"),
        "pmt": table("prompt", "pmt", "digest"),
    }


def written(value: Any) -> str:
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {written(v)}" for k, v in value.items()) + " }"
    return json.dumps(value)


def toml(tables: Tables) -> str:
    out = ['[system]\nname = "a"\nid = "a"\n']
    for name, table in tables.items():
        lines = "".join(f"{key} = {written(value)}\n" for key, value in table.items())
        out.append(f"[depends.{name}]\n{lines}")
    return "\n".join([*out, '[[scenarios]]\nid = "one"\n'])


def said(tables: Tables | str) -> list[str]:
    """Every problem the reader finds; empty when the file loads."""
    from poisson_graph.map import check_setup

    text = tables if isinstance(tables, str) else toml(tables)
    return [problem.sentence for problem in check_setup(text)]


SETUP = {"version_from": "setup", "files": ["conf/v.json"], "read": "id"}
CITED = {
    "agent": "svc",
    "service": "t_svc",
    "job": "svc",
    "shared": "lib2",
    "memory": "t_mem",
    "index": "t_idx",
}
#: For each key, what is written into a kind's table so that it holds the key and still loads.
WITH: dict[str, Callable[[str], dict[str, Any]]] = {
    "kind": lambda kind: {},
    "cited": lambda kind: {},
    "repo": lambda kind: {"repo": "r"},
    "version_from": lambda kind: {"version_from": "git"},
    "tools": lambda kind: {"tools": [] if kind in ("model", "prompt") else [f"t_{kind}"]},
    "paths": lambda kind: {"paths": [f"p_{kind}"]},
    "deploys": lambda kind: {"deploys": "branch"},
    "files": lambda kind: SETUP,
    "read": lambda kind: SETUP,
    "key": lambda kind: {**SETUP, "key": "a.b"},
    "versions": lambda kind: {"versions": {"config": {"from": "git"}}},
    "names": lambda kind: {"names": [f"alias_{kind}"]},
    "calls": lambda kind: {"calls": ["svc2"]},
    "reads": lambda kind: {"reads": ["mem"]},
    "consumes": lambda kind: {"consumes": ["chan"]},
    "publishes": lambda kind: {"publishes": ["chan"]},
    "writes": lambda kind: {"writes": ["mem"]},
    "serves": lambda kind: {"serves": ["mem"]},
    "uses": lambda kind: {"uses": ["lib2"]},
    "uses_release": lambda kind: {"uses_release": ["lib2"]},
    "cites": lambda kind: {
        **({"uses": ["lib2"]} if kind == "shared" else {}),
        "cites": {CITED.get(kind, "x"): {"dependent": ["r:x.py:1"]}},
    },
    "core": lambda kind: {"core": True},
    "role": lambda kind: {"role": "harness"},
    "form": lambda kind: {"form": "library"},
    "run": lambda kind: {"run": "outside"},
    "unit": lambda kind: {"unit": "u"},
}
#: The three keys that are taken together, each alone, for a kind that takes none of them.
ALONE = {"files": {"files": ["conf/v.json"]}, "read": {"read": "id"}, "key": {"key": "a.b"}}


def with_key(kind: str, key: str, taken: bool) -> Tables:
    tables = whole()
    more = WITH[key](kind) if taken else ALONE.get(key, WITH[key](kind))
    tables[NAME[kind]] = {**tables[NAME[kind]], **more}
    assert key in tables[NAME[kind]]
    return tables


def without_key(kind: str, key: str) -> Tables:
    tables = whole()
    table = {name: value for name, value in tables[NAME[kind]].items() if name != key}
    if (kind, key) == ("shared", "version_from"):
        table["form"] = "submodule"  # a library must say where its version is read from
    tables[NAME[kind]] = table
    return tables


# --- the two lines on keys --------------------------------------------------------------------------


def may_not(kind: str) -> str:
    made = reader()
    keys = ", ".join(sorted(key for key, kinds in made._MAY.items() if kind in kinds))
    beside = "" if kind == "channel" else '; files, read and key only beside version_from = "setup"'
    empty = "; tools only as an empty list" if kind in ("model", "prompt") else ""
    return f"a table of kind {kind} may not carry this key; it may carry: {keys}{beside}{empty}"


def must(kind: str) -> str:
    library = ", and version_from when form is library" if kind == "shared" else ""
    keys = ", ".join(reader()._REQUIRED[kind])
    return f"a table of kind {kind} must carry this key; it must carry: {keys}{library}"


def cell_holds(kind: str, key: str, cell: str) -> None:
    """The cell is what the reader does with setup files, and the refusal is its whole line."""
    where = f"[depends.{NAME[kind]}], {key}: "
    held = said(with_key(kind, key, cell != "–"))
    if cell == "–":
        assert held == [where + may_not(kind)], f"{kind}, {key}"
        return
    assert held == [], f"a {kind} table with {key} does not load"
    lacking = said(without_key(kind, key))
    if cell == "may":
        assert lacking == [], f"a {kind} table without {key} does not load"
    elif key == "kind":
        assert lacking and all("[depends." in line for line in lacking)
    else:
        assert lacking == [where + must(kind)], f"{kind}, {key}"


def test_the_declaration_the_cells_start_from_loads() -> None:
    assert said(whole()) == []
    assert set(WITH) == set(reader()._MAY) and set(KINDS) == set(reader()._REQUIRED)


@pytest.mark.parametrize("kind", KINDS)
def test_for_each_key_the_reader_does_what_its_tables_say_and_the_line_names_them(
    kind: str,
) -> None:
    made = reader()
    for key, kinds in made._MAY.items():
        required = key == "kind" or key in made._REQUIRED[kind]
        cell_holds(kind, key, "must" if required else "may" if kind in kinds else "–")


@pytest.mark.parametrize(
    ("table", "key", "value", "line"),
    [
        (
            "svc",
            "depends_on",
            ["x"],
            '[depends.svc], depends_on: a table of kind service may not carry this key; it may carry: calls, cited, cites, consumes, core, deploys, files, key, kind, names, paths, publishes, read, reads, repo, role, run, serves, tools, unit, uses, uses_release, version_from, versions, writes; files, read and key only beside version_from = "setup"',
        ),
        (
            "mdl",
            "calls",
            ["svc"],
            '[depends.mdl], calls: a table of kind model may not carry this key; it may carry: cited, core, files, key, kind, names, read, repo, role, run, tools, unit, version_from; files, read and key only beside version_from = "setup"; tools only as an empty list',
        ),
        (
            "chan",
            "tools",
            ["x"],
            "[depends.chan], tools: a table of kind channel may not carry this key; it may carry: cited, kind, names, run, versions",
        ),
        (
            "svc",
            "cited",
            None,
            "[depends.svc], cited: a table of kind service must carry this key; it must carry: cited, version_from",
        ),
        (
            "lib",
            "repo",
            None,
            "[depends.lib], repo: a table of kind shared must carry this key; it must carry: cited, form, repo, and version_from when form is library",
        ),
    ],
    ids=["a service", "a model", "a channel", "a service lacks", "a shared table lacks"],
)
def test_the_lines_on_keys_are(table: str, key: str, value: Any, line: str) -> None:
    tables = whole()
    if value is None:
        del tables[table][key]
    else:
        tables[table][key] = value
    assert said(tables) == [line]


# --- a table that nothing is joined to --------------------------------------------------------------

JOINED = "must serve a tool or be an end of at least one edge"
CURES = {
    "service": f"a service {JOINED}; give it tools, or list it under calls in the table that calls it",
    "job": f"a job {JOINED}; give it calls, reads, consumes, publishes, writes or uses",
    "memory": f"a memory {JOINED}; give it tools, or list it under reads or writes in the table that uses it",
    "index": f"a index {JOINED}; give it tools, or list it under reads or writes in the table that uses it",
}


def alone(kind: str) -> Tables:
    version_from = "git" if kind in ("service", "job") else "digest"
    table = {"kind": kind, "version_from": version_from, "cited": ["r:audit/a.py:1"]}
    return {**whole(), "audit": table}


@pytest.mark.parametrize("kind", list(CURES))
def test_a_table_joined_to_nothing_is_refused_with_what_to_add(
    kind: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert said(alone(kind)) == [f"[depends.audit]: {CURES[kind]}"]
    root = b.checkout(tmp_path / "r")
    (root / "poisson.toml").write_text(toml(alone(kind)))
    p.calm(monkeypatch, root)
    line = f"the declaration was refused: [depends.audit]: {CURES[kind]}"
    for got in (p.piped(capsys, "svc"), p.at_terminal(capsys, monkeypatch, "svc")):
        assert (got.code, got.out, got.err) == (1, "", f"error: {line}\n")
    document = json.loads(p.piped(capsys, "svc", "--json").out)
    assert line in (document["sentence"], (document.get("refusal") or {}).get("sentence"))


@pytest.mark.parametrize(
    ("kind", "table", "key", "value"),
    [
        ("service", "audit", "tools", ["t_audit"]),
        ("service", "a", "calls", ["svc", "svc2", "audit"]),
        ("job", "audit", "calls", ["svc"]),
        ("job", "audit", "reads", ["mem"]),
        ("job", "audit", "consumes", ["chan"]),
        ("job", "audit", "publishes", ["chan"]),
        ("job", "audit", "writes", ["mem"]),
        ("job", "audit", "uses", ["lib"]),
        *[
            (kind, table, key, value)
            for kind in ("memory", "index")
            for table, key, value in (
                ("audit", "tools", ["t_audit"]),
                ("a", "reads", ["mem", "idx", "audit"]),
                ("a", "writes", ["audit"]),
            )
        ],
    ],
)
def test_each_thing_the_line_says_to_add_makes_the_file_load(
    kind: str, table: str, key: str, value: Any
) -> None:
    tables = alone(kind)
    tables[table][key] = value
    assert said(tables) == []


def test_a_job_that_is_given_tools_is_refused_so_its_line_offers_none() -> None:
    tables = alone("job")
    tables["audit"]["tools"] = ["t_audit"]
    assert any("a table of kind job may not carry this key" in line for line in said(tables))
    assert "tools" not in CURES["job"]


# --- the README -------------------------------------------------------------------------------------

SECTION = "## The setup file's tables"


def table_of_keys() -> dict[str, dict[str, str]]:
    """The README's table: for each key, the cell of each kind."""
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in p.readme(SECTION).splitlines()
        if line.startswith("|")
    ]
    assert rows[0] == ["key", *KINDS] and set("".join(rows[1])) == {"-"}
    keys = [row[0].strip("`") for row in rows[2:]]
    assert len(set(keys)) == len(keys) and all(len(row) == 10 for row in rows)
    return {row[0].strip("`"): dict(zip(KINDS, row[1:], strict=True)) for row in rows[2:]}


def test_the_readme_s_table_of_keys_is_the_reader_s() -> None:
    made, table = reader(), table_of_keys()
    assert set(table) == set(made._MAY)
    for key, cells in table.items():
        for kind, cell in cells.items():
            required = key == "kind" or key in made._REQUIRED[kind]
            due = "must" if required else "may" if kind in made._MAY[key] else "–"
            assert cell == due, f"{key}, {kind}"


def test_every_cell_of_the_readme_s_table_is_true_of_the_reader() -> None:
    table = table_of_keys()
    assert sum(len(cells) for cells in table.values()) == 234
    for key, cells in table.items():
        for kind, cell in cells.items():
            assert cell in ("must", "may", "–")
            cell_holds(kind, key, cell)


def test_the_four_lines_under_the_readme_s_table_are_true() -> None:
    """Each line names its keys, and the reader does what it says."""
    text = p.readme(SECTION)
    under = " ".join(text[text.rindex("\n|") :].split())
    for words in (
        '`files`, `read` and `key` are taken only beside `version_from = "setup"`',
        '`key` is taken only with `read = "id"`',
        "`.json` or `.toml`",
        "form `library`",
        "form `submodule`",
        "only as an empty list",
    ):
        assert words in under, words

    def service(**more: Any) -> list[str]:
        tables = whole()
        tables["svc"] = {**tables["svc"], **more}
        return said(tables)

    assert service(files=["svc/a.py"]) and service(read="id") and service(key="a.b")
    assert service(version_from="setup", files=["conf/v.json"])
    assert service(version_from="setup", read="id")
    assert not service(**SETUP) and not service(**SETUP, key="a.b")
    assert not service(**{**SETUP, "files": ["conf/v.toml"]}, key="a.b")
    assert service(**{**SETUP, "read": "hash"}, key="a.b")
    assert service(**{**SETUP, "files": ["conf/v.json", "conf/w.json"]}, key="a.b")
    assert service(**{**SETUP, "files": ["conf/v.txt"]}, key="a.b")
    for form, loads in (("library", False), ("submodule", True)):
        tables = whole()
        tables["lib"]["form"] = form
        del tables["lib"]["version_from"]
        assert (said(tables) == []) == loads, form
    for name in ("mdl", "pmt"):
        for tools, loads in (([], True), (["t_new"], False)):
            tables = whole()
            tables[name]["tools"] = tools
            assert (said(tables) == []) == loads, name


def test_the_readme_names_the_four_keys_no_table_may_carry() -> None:
    text = " ".join(p.readme(SECTION).split())
    never = reader()._NEVER
    assert set(never) == {"version", "commit", "sha", "ref"}
    [sentence] = [s for s in re.split(r"(?<=\.) ", text) if all(f"`{key}`" in s for key in never)]
    assert re.search(r"\bno table\b", sentence, re.I)
    for key in never:
        tables = whole()
        tables["svc"][key] = "1"
        assert said(tables), key


def test_the_readme_says_what_each_kind_is() -> None:
    text = p.readme(SECTION)
    before = text[: text.index("\n|")]
    for kind in KINDS:
        assert f"`{kind}`" in before, kind


def test_the_readme_s_service_nothing_calls_yet_is_refused_and_then_loads() -> None:
    """The first run's `poisson.toml` with the example's new table is refused with the line for a
    service, and with the example's `calls` line in the agent's table it loads."""
    [first] = p.toml_blocks(p.readme("## A first run"))
    [example] = p.toml_blocks(p.readme(SECTION))
    assert said(first) == []
    agent, _, added = example.partition("[depends.audit]")
    [calls] = [line for line in agent.splitlines() if line.startswith("calls = ")]
    appended = f"{first}\n[depends.audit]{added}"
    assert said(appended) == [f"[depends.audit]: {CURES['service']}"]
    head = "[depends.support-agent]\n"
    assert head in agent and appended.count(head) == 1
    assert said(appended.replace(head, f"{head}{calls}\n")) == []
