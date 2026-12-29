"""Nothing sealed moves: what the `poisson-graph` command prints without `--json` is byte for byte
what version 0.1.1 printed, and no sealed document gains a key.

`tests/fixtures/cli2/from_0_1_1.json` holds, computed by running version 0.1.1 on the cases this
module builds: the SHA-256 of plain standard output for every case, and for every row of
`test_cli2_rows.py` that 0.1.1 answered on standard error, the words of its first line after the
prefix.

- Plain standard output on exit 0 and exit 3 has the stored digest. `downstream`'s is
  `to_json(downstream(...))` and a newline; `deploy`'s is `to_json` of the change and a newline.
- The words after `error: ` are the words 0.1.1 wrote after its prefix.
- No document of the seven `poisson.<name>/1` formats holds a key `verdict`, `sentence` or `next`
  at any depth: the fixtures', the library's, and what the command writes to standard output, to
  `--out` and to `--to`.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import cli2_helpers as c
from tests import own_helpers as oh
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

STORE = Path(__file__).resolve().parent / "fixtures" / "cli2" / "from_0_1_1.json"
SEALED = ("change", "change_set", "downstream", "run_layer", "system_map", "walk", "walk_receipt")
NEW_KEYS = {"verdict", "sentence", "next"}
#: The one line on standard error beside an answer that places nothing for a name, or not every file.
NAME_NOTE = "note: the name matches no node on the map; the nearest names are in the answer, under walk.not_on_map\n"
FILES_NOTE = "note: a file given is on no node of the map; the answer says which, under walk.input.unmatched_paths and asked.unplaced\n"
#: The files asks, beside those of a repo no map names, that give a file on no node of the map.
ON_NO_NODE = {
    f"downstream: {setup}.toml a path in {repo}"
    for setup, repo in (
        ("platform/poisson", "platform"),
        ("lab/poisson", "mono"),
        ("today/several", "cs-agents"),
        ("today/local-stack", "support-bot"),
        ("more/solo", "solo"),
        ("more/trio", "app"),
        ("more/trio", "booking-service"),
        ("more/trio", "pricing-service"),
        ("more/trio-head", "app"),
        ("more/trio-head", "booking-service"),
        ("more/trio-head", "pricing-service"),
    )
}
SETUPS = [
    "demo/poisson.toml",
    "platform/poisson.toml",
    "lab/poisson.toml",
    "today/several.toml",
    "today/local-stack.toml",
    "today/one-dependency.toml",
    "today/no-depends.toml",
    "more/solo.toml",
    "more/trio.toml",
    "more/trio-head.toml",
    "more/other-system.toml",
]
LAYERS = {
    "demo/poisson.toml": "demo/layer.json",
    "platform/poisson.toml": "platform/layer.json",
    "lab/poisson.toml": "lab/layer.json",
}


def stored() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(STORE.read_text())
    return found


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the cases -------------------------------------------------------------------------------------------


def downstream_cases() -> dict[str, list[Any]]:
    """Every node of every setup file of the kit, a name on no map, a path in every repo a
    declaration names, and the kit's run layers. Each is the words after `downstream`; `{fix}` is
    the kit's fixture folder and `{tmp}` the folder a stored map is written to."""
    cases: dict[str, list[Any]] = {}
    for setup in SETUPS:
        tables = tomllib.loads((b.FIX / setup).read_text()).get("depends", {})
        base = ["--setup", "{fix}/" + setup, "--no-layer"]
        for node in tables:
            cases[f"{setup} node {node}"] = [node, *base]
        cases[f"{setup} no such node"] = ["no-such-node-on-any-map", *base]
        repos = sorted(
            {
                table["repo"]
                for table in tables.values()
                if isinstance(table, dict) and isinstance(table.get("repo"), str)
            }
        )
        for repo in repos:
            cases[f"{setup} a path in {repo}"] = [
                "--path",
                f"{repo}:app/main.py",
                "--path",
                f"{repo}:README.md",
                *base,
            ]
        cases[f"{setup} a path in no repo"] = ["--path", "nobody-s-repo:x/y.py", *base]
        if setup in LAYERS:
            layer = ["--setup", "{fix}/" + setup, "--layer", "{fix}/" + LAYERS[setup]]
            for node in tables:
                cases[f"{setup} node {node} with runs"] = [node, *layer]
                cases[f"{setup} node {node} with runs, five needed, at a time"] = [
                    node,
                    *layer,
                    "--min-runs",
                    "5",
                    "--as-of",
                    "2026-11-12T10:00:00Z",
                    "--core-changed-at",
                    "2026-11-13T00:00:00Z",
                ]
    for layer_name in (
        "good",
        "no-runs",
        "at-the-bound",
        "old-names",
        "quiet-early",
        "quiet-no-time",
    ):
        cases[f"demo with the layer {layer_name}"] = [
            "booking",
            "--setup",
            "{fix}/demo/poisson.toml",
            "--layer",
            f"{{fix}}/layers/{layer_name}.json",
        ]
    cases["a stored map, a node"] = ["rates", "--map", "{tmp}/stored.json"]
    cases["a stored map, a path"] = [
        "--path",
        "platform:services/rates/x.py",
        "--map",
        "{tmp}/stored.json",
        "--core-changed-at",
        "2026-11-13T00:00:00Z",
    ]
    return cases


def deploy_cases() -> dict[str, list[str]]:
    base = ["--service", "pricing", "--environment", "production", "--at", c.AT]
    return {
        "a full id": [*base, "--commit", c.A],
        "with the commit before": [*base, "--commit", c.A, "--before", c.B],
        "with an id of its own": [*base, "--commit", c.A, "--id", "gha-8812"],
        "a canary chosen at random": [
            *base,
            "--commit",
            c.A,
            "--fraction",
            "0.25",
            "--random",
            "yes",
        ],
        "a canary not chosen at random": [
            *base,
            "--commit",
            c.A,
            "--fraction",
            "0.5",
            "--random",
            "no",
            "--before",
            c.B,
            "--id",
            "run-9",
        ],
        "a fraction of one written long": [
            *base,
            "--commit",
            c.A,
            "--fraction",
            "1.0",
            "--random",
            "unknown",
        ],
        "another service and environment": [
            "--service",
            "billing.api",
            "--environment",
            "staging",
            "--at",
            c.AT,
            "--commit",
            c.B,
        ],
        "a time with an offset": [
            "--service",
            "pricing",
            "--environment",
            "production",
            "--at",
            "2026-11-12T16:05:00+02:00",
            "--commit",
            c.A,
        ],
        "a time with a fraction of a second": [
            "--service",
            "pricing",
            "--environment",
            "production",
            "--at",
            "2026-11-12T14:05:00.250Z",
            "--commit",
            c.A,
        ],
    }


class Made:
    """The folders the cases run in, built once."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.empty = tmp / "empty"
        self.empty.mkdir()
        (tmp / "stored.json").write_text(b.stored_map())
        world = r.World(tmp / "world")
        self.solo = world.build(
            "solo",
            [
                ["setup", "more/solo.toml"],
                ["write", "agent/main.py", "1\n"],
                ["write", "services/svc/app.py", "1\n"],
                ["commit", "base"],
                ["write", "agent/main.py", "2\n"],
                ["commit", "second"],
                ["settle"],
            ],
        )
        self.history = r.World(tmp / "history").recipe("history")["app"]

    def fill(self, words: list[Any]) -> list[str]:
        return [str(w).replace("{fix}", str(b.FIX)).replace("{tmp}", str(self.tmp)) for w in words]

    def git_cases(self) -> dict[str, tuple[list[str], Path]]:
        return {
            "solo, the working tree, nothing changed": (["--working-tree"], self.solo.root),
            "solo, the working tree since the first commit": (
                ["--working-tree", "--since", "HEAD~1"],
                self.solo.root,
            ),
            "solo, a pull request": (
                ["--pr", "--base", "HEAD~1", "--head", "HEAD"],
                self.solo.root,
            ),
            "history, a pull request from feature": (
                ["--pr", "--base", "main", "--head", "feature", "--here", "app"],
                self.history.root,
            ),
            "history, a pull request from x": (
                ["--pr", "--base", "main", "--head", "x", "--here", "app"],
                self.history.root,
            ),
            "history, the default base": (
                ["--pr", "--head", "feature", "--here", "app"],
                self.history.root,
            ),
        }

    def all(self) -> Iterator[tuple[str, str, list[str], Path]]:
        for name, words in downstream_cases().items():
            yield f"downstream: {name}", "downstream", self.fill(words), self.empty
        for name, (words, cwd) in self.git_cases().items():
            yield f"downstream: {name}", "downstream", words, cwd
        for name, words in deploy_cases().items():
            yield f"deploy: {name}", "deploy", words, self.empty


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Made:
    return Made(tmp_path_factory.mktemp("sealed"))


def plain(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    verb: str,
    words: list[str],
    cwd: Path,
) -> c.Ran:
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(cwd.parent))
    for name, value in (
        ("GIT_CONFIG_GLOBAL", "/dev/null"),
        ("GIT_CONFIG_SYSTEM", "/dev/null"),
        ("GIT_CONFIG_NOSYSTEM", "1"),
    ):
        monkeypatch.setenv(name, value)
    return c.main(capsys, verb, *words)


# --- plain standard output is 0.1.1's ---------------------------------------------------------------------


def test_the_store_holds_every_case_and_no_other(made: Made) -> None:
    names = [name for name, *_ in made.all()]
    assert len(names) == len(set(names)) and len(names) > 150
    assert sorted(stored()["plain"]) == sorted(names)


def test_plain_standard_output_has_the_digest_of_what_0_1_1_printed_for_every_case(
    made: Made, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    want = stored()["plain"]
    differing = []
    noted: list[str] = []
    for name, verb, words, cwd in made.all():
        got = plain(capsys, monkeypatch, verb, words, cwd)
        note = ""
        if name.endswith(" no such node"):
            note = NAME_NOTE
        elif name.endswith(" a path in no repo") or name in ON_NO_NODE:
            note = FILES_NOTE
        noted += [note] if note else []
        assert got.code == 0 and got.err == note, f"{name}: exit {got.code}, {got.err[:200]!r}"
        assert got.out.endswith("\n") and got.out.count("\n") == 1
        if digest(got.out) != want[name]:
            differing.append(name)
    assert differing == [], f"{len(differing)} cases print other bytes than 0.1.1 did"
    assert (noted.count(NAME_NOTE), noted.count(FILES_NOTE)) == (11, 22)


def test_downstream_s_line_is_to_json_of_what_the_function_returns_and_a_newline(
    made: Made, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import poisson_graph.downstream._command as command

    for name, verb, words, cwd in made.all():
        if verb != "downstream":
            continue
        got = plain(capsys, monkeypatch, verb, words, cwd)
        call, _ = command._call(words)
        assert got.out == D().to_json(D().downstream(**call)) + "\n", name
        assert D().to_json(D().from_json(got.out[:-1])) == got.out[:-1], name


def test_deploy_s_line_is_to_json_of_the_change_and_a_newline_on_exit_0_and_on_exit_3(
    made: Made, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    want = stored()["plain"]
    for name, words in deploy_cases().items():
        got = plain(capsys, monkeypatch, "deploy", words, made.empty)
        assert pu.to_json(pu.from_json(got.out[:-1])) + "\n" == got.out, name
        failed = plain(capsys, monkeypatch, "deploy", [*words, "--out", str(made.tmp)], made.empty)
        assert (
            failed.code == 3
            and failed.out == got.out
            and digest(failed.out) == want[f"deploy: {name}"]
        ), name


# --- the words after `error: ` are 0.1.1's ------------------------------------------------------------------


#: The rows whose words are no longer 0.1.1's, with the words they have now.
REWORDED = {
    "downstream: a kind that is none": "--kind is not a kind of change; the kinds are: code_deploy, config, flag, index, memory, model, prompt, tool_schema",
    "downstream: an abbreviated option": "an option given is not one of downstream's; options are written in full: --working-tree",
    "downstream: an option that is not its own": "an option given is not one of downstream's",
    "downstream: no setup file here": "no setup file (poisson.toml) was found in the current folder or above it in the checkout",
}


def test_the_words_after_error_are_the_words_0_1_1_wrote_after_its_prefix(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    from tests import test_cli2_rows as rows

    want = stored()["words"]
    assert set(REWORDED) <= set(want)
    places = rows.Places(tmp_path_factory.mktemp("words"))
    try:
        seen = 0
        for name, row in rows.ROWS.items():
            if name not in want:
                continue
            got = places.run(row, as_json=False, launcher="python -m")
            first = got.err.splitlines()[0]
            assert first.startswith("error: "), f"{name}: {first!r}"
            assert first[len("error: ") :] == REWORDED.get(name, want[name]), name
            seen += 1
        assert seen == len(want) and seen >= 55
    finally:
        places.close()
    refusals = [
        name
        for name, row in rows.ROWS.items()
        if row.code in (1, 2, 3)
        and row.sabotage is None
        and all(isinstance(a, str) for a in row.args)
    ]
    assert sorted(refusals) == sorted(want), (
        "a row that ends in an error line has no stored words, or the store holds a row there is none of"
    )


# --- no sealed document gains a key ---------------------------------------------------------------------------


def sealed_in(value: Any) -> Iterator[dict[str, Any]]:
    """Every object at any depth that is one of the seven sealed formats, and every one written
    as text inside another."""
    if isinstance(value, dict):
        schema = value.get("schema")
        if isinstance(schema, str) and re.fullmatch(rf"poisson\.({'|'.join(SEALED)})/1", schema):
            yield value
        for inner in value.values():
            yield from sealed_in(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from sealed_in(inner)
    elif isinstance(value, str) and value.startswith('{"schema": "poisson.'):
        try:
            yield from sealed_in(json.loads(value))
        except ValueError:
            return


def check_no_new_key(value: Any, where: str) -> int:
    count = 0
    for document in sealed_in(value):
        count += 1
        found = c.walk_keys(document) & NEW_KEYS
        assert not found, f"{where}: a {document['schema']} document holds {sorted(found)}"
    return count


def test_no_fixture_of_a_sealed_format_holds_a_verdict_a_sentence_or_a_next() -> None:
    count = 0
    for path in sorted((Path(__file__).resolve().parent / "fixtures").rglob("*.json*")):
        try:
            texts = [path.read_text()] if path.suffix == ".json" else path.read_text().splitlines()
            values = [json.loads(text) for text in texts if text.strip()]
        except (ValueError, UnicodeDecodeError):
            continue
        for value in values:
            count += check_no_new_key(value, str(path.name))
    assert count >= 30, "too few sealed documents were found among the fixtures to say anything"


def test_nothing_the_command_writes_in_a_sealed_format_holds_a_verdict_a_sentence_or_a_next(
    made: Made, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    formats: set[str] = set()
    for name, verb, words, cwd in made.all():
        got = plain(capsys, monkeypatch, verb, words, cwd)
        document = json.loads(got.out)
        assert check_no_new_key(document, name) >= 1
        formats |= {found["schema"] for found in sealed_in(document)}
        under = plain(capsys, monkeypatch, verb, ["--json", *words], cwd)
        outer = json.loads(under.out)
        key = "record" if verb == "deploy" else "answer"
        assert (
            list(outer)[:4] == ["schema", "verdict", "sentence", "next"] and list(outer)[-1] == key
        )
        assert check_no_new_key(outer[key], f"{name}, under --json") >= 1
        assert c.inner(under.out[:-1], key) + "\n" == got.out, name
    assert formats == {
        "poisson.change/1",
        "poisson.downstream/1",
        "poisson.walk/1",
        "poisson.system_map/1",
        "poisson.walk_receipt/1",
    }
    monkeypatch.setenv(c.SECRET_ENV, c.SECRET)
    for more in ((), ("--json",)):
        out = tmp_path / f"deploys{len(more)}.jsonl"
        with oh.Listener() as listener:
            for words in deploy_cases().values():
                assert (
                    plain(
                        capsys,
                        monkeypatch,
                        "deploy",
                        [
                            *words,
                            *more,
                            "--out",
                            str(out),
                            "--to",
                            listener.url,
                            "--secret-env",
                            c.SECRET_ENV,
                        ],
                        made.empty,
                    ).code
                    == 0
                )
            bodies = [request["body"].decode() for request in listener.requests]
        lines = out.read_text().splitlines()
        assert len(lines) == len(bodies) == len(deploy_cases())
        for text in [*lines, *[body.rstrip("\n") for body in bodies]]:
            document = json.loads(text)
            assert (
                document["schema"] == "poisson.change/1"
                and check_no_new_key(document, "a report line") == 1
            )
            assert not NEW_KEYS & set(document)


def test_nothing_the_library_writes_in_a_sealed_format_holds_a_verdict_a_sentence_or_a_next(
    tmp_path: Path,
) -> None:
    from datetime import UTC, datetime

    answer = b.ask(
        b.node("pricing"),
        setup=b.FIX / "demo" / "poisson.toml",
        home="cs-agents",
        layer=b.FIX / "demo" / "layer.json",
    )
    assert check_no_new_key(json.loads(D().to_json(answer)), "the envelope") == 4
    assert check_no_new_key(json.loads(answer.receipt), "the receipt") == 1
    layer = tmp_path / "own" / "layer.json"
    D().write_layer(
        str(layer),
        system="cs-agents",
        environment="local",
        core_changed_at=None,
        runs=[
            D().LayerRun(
                scenario="refund_request",
                at=datetime(2026, 11, 12, 11, tzinfo=UTC),
                tools=("quote_refund",),
                count=31,
            )
        ],
    )
    assert check_no_new_key(json.loads(layer.read_text()), "a run layer") == 1
    change = pu.from_json(oh.line(c.A))
    for text in (pu.to_json(change), pu.to_json(pu.public(change))):
        assert check_no_new_key(json.loads(text), "a change") == 1
    assert check_no_new_key(json.loads(b.stored_map()), "a stored map") == 1
