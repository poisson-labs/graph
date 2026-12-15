"""The marker test (DWN1.31), in the shape of CS2.2's and GR1.44's.

A marked prompt, payload, absolute path and key are planted in the setup file's
values, in file names, in a checkout's location, in a branch's name, in a commit's message and in
a run layer's tool names. No marker may appear in any error's text, in anything on standard
error, or in the receipt. In the envelope a marker may appear only where it was given as a name,
a repo-relative path or a citation.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

M = b.read("markers.json")
PROMPT, PAYLOAD, PATH, KEY = M["prompt"], M["payload"], M["path"], M["key"]
SEARCHED = M["searched"]
BRANCH = "MARKED-PROMPT-4b2f-branch"
GIT_WORDS = (
    "fatal:",
    "error:",
    "unknown revision",
    "not a git repository",
    "ambiguous argument",
    "bad revision",
    "Needed a single revision",
    "usage: git",
)


def clean(text: str, where: str) -> None:
    for marker in [*SEARCHED, "MARKED"]:
        assert marker not in text, f"{where} holds {marker!r}: {text[:160]!r}"


def no_git_words(text: str, where: str) -> None:
    for word in GIT_WORDS:
        assert word not in text, f"{where} repeats git's own words: {text[:160]!r}"


def test_the_markers_are_cs1_s() -> None:
    assert SEARCHED == [
        "MARKED PROMPT 4b2f",
        "MARKED PAYLOAD 9d1e",
        "MARKED-PATH-77aa",
        "MARKEDKEY5c3a9f",
    ]
    assert M == json.loads((b.FIX.parent / "map" / "markers.json").read_text())


def marked_setup() -> str:
    """The demo's setup file with markers in values DWN1 does not read, and one in a citation."""
    text = b.text("demo/poisson.toml")
    text = text.replace(
        'cited = ["cs-agents:poisson.toml:30"]',
        'cited = ["cs-agents:prompts/MARKED-PATH-77aa.md:30"]',
    )
    return (
        f"note = {json.dumps(PROMPT)}\n"
        + text
        + f"\n[providers.openai]\napi_key = {json.dumps(KEY)}\nsystem_prompt = {json.dumps(PROMPT)}\n\n[fixtures]\nbody = {json.dumps(PAYLOAD)}\nhome = {json.dumps(PATH)}\n"
    )


@pytest.fixture
def planted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A checkout in a marked location, on a marked branch, with marked commit messages, marked
    file names, a marked setup file, and a run layer whose tool names are marked."""
    world = r.World(tmp_path / "MARKED-PATH-77aa" / "world")
    world.record(monkeypatch)
    home = world.new("cs-agents")
    (home.root / "poisson.toml").write_text(marked_setup())
    home.write("python-backend/airline/tools.py", "1\n")
    home.commit(f"{PROMPT} {KEY}")
    home.branch(BRANCH)
    home.write("docs/MARKED-PATH-77aa.md", "named with a marker\n")
    home.commit(f"second: {PAYLOAD}")
    home.origin_head(f"second: {PAYLOAD}")
    world.git(
        home.root, "remote", "add", "origin", f"https://{KEY}@example.invalid/acme/cs-agents.git"
    )
    home.settle()
    home.write("notes/MARKEDKEY5c3a9f.txt", "an untracked file named with a marker\n")
    home.write("python-backend/airline/tools.py", "2\n")
    layer = tmp_path / "MARKED-PATH-77aa" / "layer" / "layer.json"
    D().write_layer(
        str(layer),
        system="cs-agents",
        environment="local",
        core_changed_at=None,
        runs=[
            D().LayerRun(
                scenario="refund_request",
                at=datetime(2026, 11, 12, 11, tzinfo=UTC),
                tools=(PROMPT, "quote_refund"),
                count=31,
            ),
            D().LayerRun(
                scenario=PAYLOAD, at=datetime(2026, 11, 12, 11, tzinfo=UTC), tools=(KEY,), count=2
            ),
        ],
    )
    return {
        "world": world,
        "home": home,
        "setup": home.root / "poisson.toml",
        "layer": layer,
        "tmp": tmp_path,
    }


def answers(p: dict[str, Any]) -> list[tuple[str, Any]]:
    home, setup, layer = p["home"], p["setup"], p["layer"]
    kw = {"setup": setup, "home": "cs-agents", "layer": layer}
    return [
        ("node", b.ask(b.node("pricing"), **kw)),
        ("node, marked name", b.ask(b.node(PROMPT), **kw)),
        (
            "files",
            b.ask(
                b.files(
                    home.root / "docs" / "MARKED-PATH-77aa.md",
                    p["tmp"] / "MARKED-PATH-77aa" / "stray.py",
                    PATH,
                    pairs=[("pricing-service", "app/MARKED-PATH-77aa.py")],
                ),
                **kw,
            ),
        ),
        ("working tree", b.ask(b.tree(), **kw)),
        ("working tree since", b.ask(b.tree(BRANCH), **kw)),
        ("pull request", b.ask(b.pull(base=BRANCH, head="main"), **kw)),
        ("pull request, default base", b.ask(b.pull(head=BRANCH), **kw)),
    ]


def test_dwn1_31_no_marker_is_in_the_receipt_and_in_the_envelope_one_is_only_where_it_was_given_as_a_name_a_path_or_a_citation(
    planted: dict[str, Any],
) -> None:
    for label, answer in answers(planted):
        clean(answer.receipt, f"the receipt of {label}")
        got = b.doc(answer)
        text = D().to_json(answer)
        assert str(planted["tmp"]) not in text, (
            f"{label}: the checkout's location is in the envelope"
        )
        assert (
            "card ending 4242" not in text
            and "/Users/someone" not in text
            and BRANCH not in text
            and "example.invalid" not in text
        ), label

        def allowed(value: str, where: str, label: str = label) -> bool:
            # a name asked for, a repo-relative path, a citation, a tool's name from the run layer
            if where.startswith(("asked.name", "walk.input.items", "walk.not_on_map")):
                return True
            if where.startswith(
                (
                    "walk.input.unmatched_paths",
                    "declared.",
                    "map.edges",
                    "map.nodes",
                    "map.scenarios",
                    "walk.scenarios",
                    "walk.changed",
                    "walk.downstream",
                    "walk.path",
                )
            ):
                return not value.startswith("/")
            return False

        def walk(value: Any, where: str, label: str = label) -> None:
            if isinstance(value, str):
                if any(m in value for m in SEARCHED):
                    assert allowed(value, where), f"{label}: a marker at {where}: {value[:80]!r}"
            elif isinstance(value, dict):
                for k, v in value.items():
                    assert not any(m in k for m in SEARCHED) or where.startswith("declared"), (
                        f"{label}: a marker in a key at {where}"
                    )
                    walk(v, f"{where}.{k}" if where else k)
            elif isinstance(value, list):
                for v in value:
                    walk(v, where)

        walk({k: v for k, v in got.items() if k != "receipt"}, "")
        for part in ("asked", "layer", "counts"):
            if part == "asked" and label == "node, marked name":
                continue
            clean(json.dumps(got[part]), f"{part} of {label}")


def test_dwn1_31_a_marker_never_reaches_the_map_from_a_value_the_setup_file_holds_elsewhere(
    planted: dict[str, Any],
) -> None:
    answer = b.ask(b.node("pricing"), setup=planted["setup"], home="cs-agents")
    text = D().to_json(answer)
    for marker in ("MARKED PROMPT 4b2f", "MARKED PAYLOAD 9d1e", "MARKEDKEY5c3a9f"):
        assert marker not in text
    assert text.count("MARKED-PATH-77aa") == 1 and b.doc(answer)["declared"][
        "model:customer-model"
    ] == ["cs-agents:prompts/MARKED-PATH-77aa.md:30"]


def failures(p: dict[str, Any]) -> list[tuple[str, Any]]:
    """Every refusal that could carry a marker, each as a call to make."""
    home, setup, layer, tmp = p["home"], p["setup"], p["layer"], p["tmp"]
    marked = tmp / "MARKED-PATH-77aa"
    bad = marked / "bad"
    bad.mkdir(exist_ok=True)
    (bad / "not-toml.toml").write_text(f"{PROMPT} = = {KEY}\n[broken\n")
    (bad / "nameless.toml").write_text(
        f"[system]\nid = {json.dumps(PROMPT)}\nnote = {json.dumps(KEY)}\n"
    )
    (bad / "refused.toml").write_text(
        b.text("demo/poisson.toml").replace(
            'kind = "service"\nrepo = "pricing-service"',
            f'kind = {json.dumps(PROMPT)}\nrepo = "pricing-service"',
            1,
        )
    )
    (bad / "refused-key.toml").write_text(
        b.text("demo/poisson.toml").replace(
            'repo = "booking-service"', f'repo = "booking-service"\nsecret = {json.dumps(KEY)}', 1
        )
    )
    (bad / "damaged.json").write_text(layer.read_text()[:-40])
    (bad / "edited.json").write_text(layer.read_text().replace("quote_refund", KEY, 1))
    (bad / "other.json").write_text(
        ref.layer_text(
            system=PROMPT,
            runs=[{"scenario": PAYLOAD, "at": "2026-11-12T11:00:00Z", "tools": [KEY], "count": 1}],
        )
    )
    (bad / "map.json").write_text(
        '{"schema": "poisson.system_map/1", "id": "0000000000000000", "name": '
        + json.dumps(PROMPT)
        + "}"
    )
    fake = b.checkout(marked / "not-a-repo", "more/solo.toml")
    kw = {"setup": setup, "home": "cs-agents"}
    own = marked / "holds-other-files"
    own.mkdir(exist_ok=True)
    (own / f"{KEY}.txt").write_text(PAYLOAD)
    good = D().LayerRun(
        scenario="s", at=datetime(2026, 11, 12, 11, tzinfo=UTC), tools=("t",), count=1
    )
    return [
        (
            "setup not found",
            lambda: b.ask(b.node("x"), setup=marked / "missing" / f"{KEY}.toml", home="cs-agents"),
        ),
        (
            "setup not toml",
            lambda: b.ask(b.node("x"), setup=bad / "not-toml.toml", home="cs-agents"),
        ),
        (
            "setup no system name",
            lambda: b.ask(b.node("x"), setup=bad / "nameless.toml", home="cs-agents"),
        ),
        (
            "declaration refused, a marked kind",
            lambda: b.ask(b.node("x"), setup=bad / "refused.toml", home="cs-agents"),
        ),
        (
            "declaration refused, a marked value",
            lambda: b.ask(b.node("x"), setup=bad / "refused-key.toml", home="cs-agents"),
        ),
        ("map file refused", lambda: b.ask(b.node("x"), map_file=bad / "map.json")),
        ("map file not found", lambda: b.ask(b.node("x"), map_file=marked / f"{KEY}.json")),
        ("layer not found", lambda: b.ask(b.node("x"), layer=marked / f"{KEY}.json", **kw)),
        ("layer damaged", lambda: b.ask(b.node("x"), layer=bad / "damaged.json", **kw)),
        ("layer hand-edited", lambda: b.ask(b.node("x"), layer=bad / "edited.json", **kw)),
        ("layer of another system", lambda: b.ask(b.node("x"), layer=bad / "other.json", **kw)),
        (
            "layer of another environment",
            lambda: b.ask(b.node("x"), layer=layer, environment=KEY, **kw),
        ),
        ("read_layer damaged", lambda: D().read_layer(str(bad / "damaged.json"))),
        (
            "from_json of a marked text",
            lambda: D().from_json(json.dumps({"schema": PROMPT, "id": KEY})),
        ),
        (
            "write_layer, a folder not its own",
            lambda: D().write_layer(
                str(own / "layer.json"),
                system="s",
                environment="local",
                core_changed_at=None,
                runs=[good],
            ),
        ),
        (
            "write_layer, a marked bad value",
            lambda: D().write_layer(
                str(marked / "new" / "layer.json"),
                system="s",
                environment="local",
                core_changed_at=None,
                runs=[
                    D().LayerRun(scenario=PROMPT, at=datetime(2026, 1, 1), tools=(KEY,), count=1)
                ],
            ),
        ),
        (
            "write_layer, a relative marked path",
            lambda: D().write_layer(
                "MARKED-PATH-77aa/layer.json",
                system="s",
                environment="local",
                core_changed_at=None,
                runs=[good],
            ),
        ),
        ("rev unknown, since", lambda: b.ask(b.tree("MARKED-PATH-77aa-no-such"), **kw)),
        ("rev unknown, head", lambda: b.ask(b.pull(base=BRANCH, head="MARKEDKEY5c3a9f"), **kw)),
        ("rev unknown, base", lambda: b.ask(b.pull(base="MARKED-PATH-77aa~3"), **kw)),
        ("a bad commit name", lambda: b.ask(b.tree("--" + KEY), **kw)),
        ("a commit name with a line break", lambda: b.ask(b.pull(base=f"{BRANCH}\n{KEY}"), **kw)),
        ("repo unknown, working tree", lambda: b.ask(b.tree(), setup=setup)),
        (
            "repo unknown, pull request",
            lambda: b.ask(b.pull(repo="pricing-service", base=BRANCH), **kw),
        ),
        ("not a checkout", lambda: b.ask(b.tree(), setup=fake / "poisson.toml")),
        ("not at head", lambda: b.ask(b.pull(base="main", head="empty-side"), **kw)),
        ("no merge base", lambda: b.ask(b.pull(base="main", head="island"), **kw)),
        ("a relative marked path", lambda: b.ask(b.files("MARKED-PATH-77aa/x.py"), **kw)),
        ("a marked repo name", lambda: b.ask(b.files(pairs=[("MARKEDKEY5c3a9f", "x.py")]), **kw)),
        (
            "a marked pair path",
            lambda: b.ask(b.files(pairs=[("pricing-service", "../MARKED-PATH-77aa/x.py")]), **kw),
        ),
        ("a marked change kind", lambda: b.ask(b.node("pricing", "MARKEDKEY5c3a9f"), **kw)),
        (
            "a marked home name",
            lambda: b.ask(b.node("pricing"), setup=setup, home="MARKED PROMPT 4b2f"),
        ),
        (
            "nested roots in marked folders",
            lambda: b.ask(
                b.node("pricing"),
                repos={"inner": b.checkout(home.root / "MARKED-PATH-77aa-inner")},
                **kw,
            ),
        ),
        (
            "two repos at one marked root",
            lambda: b.ask(b.node("pricing"), repos={"a": fake, "b": fake}, **kw),
        ),
        ("a marked min_runs", lambda: b.ask(b.node("pricing"), min_runs=KEY, **kw)),
    ]


def test_dwn1_31_no_error_s_text_holds_a_path_a_value_read_from_a_file_a_ref_s_name_or_anything_git_printed(
    planted: dict[str, Any],
) -> None:
    home, world = planted["home"], planted["world"]
    world.git(home.root, "checkout", "-q", "--orphan", "island")
    world.git(home.root, "rm", "-rqf", ".")
    (home.root / "island.md").write_text("i\n")
    world.git(home.root, "add", "island.md")
    world.git(home.root, "commit", "-qm", f"island {KEY}")
    world.git(home.root, "checkout", "-q", "-f", "main")
    world.git(home.root, "checkout", "-q", "-b", "empty-side")
    world.git(home.root, "rm", "-q", "poisson.toml")
    world.git(home.root, "commit", "-qm", "no setup")
    world.git(home.root, "checkout", "-q", "-f", "main")
    for label, call in failures(planted):
        with pytest.raises((pu.ChangeError, ValueError, TypeError)) as caught:
            call()
        error = caught.value
        for text in (str(error), repr(error), " ".join(str(a) for a in error.args)):
            clean(text, label)
            no_git_words(text, label)
            assert (
                str(planted["tmp"]) not in text and "/private/" not in text and BRANCH not in text
            ), f"{label}: {text[:160]!r}"
        chain = (
            [error.__cause__, error.__context__]
            if not getattr(error, "__suppress_context__", False)
            else [error.__cause__]
        )
        for inner in [c for c in chain if c is not None]:
            clean(str(inner), f"{label}, chained beneath")
        if isinstance(error, D().DownstreamError):
            assert isinstance(error.reason, str) and error.reason in sum(
                (v["reasons"] for v in b.SURFACE["exceptions"].values()), []
            )
            assert "\n" not in str(error) and str(error).strip(), f"{label}: one plain line"


def test_dwn1_31_an_error_names_a_repo_only_by_its_registered_name(
    planted: dict[str, Any], tmp_path: Path
) -> None:
    home = planted["home"]
    folder = tmp_path / "MARKED-PATH-77aa" / "pricing-on-disk"
    (folder / "sub").mkdir(parents=True)
    with pytest.raises(D().RepoError) as caught:
        b.ask(
            b.pull(repo="pricing-service", base="main"),
            setup=planted["setup"],
            home="cs-agents",
            repos={"pricing-service": folder},
        )
    assert caught.value.reason == "not_a_checkout" and "pricing-on-disk" not in str(caught.value)
    with pytest.raises(ValueError) as nested:
        b.ask(
            b.node("x"),
            setup=planted["setup"],
            home="cs-agents",
            repos={"pricing-service": folder, "booking-service": folder / "sub"},
        )
    assert "pricing-on-disk" not in str(nested.value) and str(home.root) not in str(nested.value)
    assert "pricing-service" in str(nested.value) and "booking-service" in str(nested.value), (
        "the refusal names the repos"
    )


def test_dwn1_31_nothing_the_command_says_on_standard_error_holds_a_marker_and_on_a_failure_standard_output_is_empty(
    planted: dict[str, Any], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    home, layer, tmp = planted["home"], planted["layer"], planted["tmp"]
    bad = tmp / "MARKED-PATH-77aa" / "bad"
    bad.mkdir()
    (bad / "not-toml.toml").write_text(f"{PROMPT} = = {KEY}\n")
    (bad / "damaged.json").write_text(layer.read_text()[:-30])
    monkeypatch.chdir(home.root)
    runs = [
        (["pricing", "--here", "cs-agents", "--layer", layer], 0),
        ([PROMPT, "--here", "cs-agents"], 0),
        (["--working-tree", "--here", "cs-agents"], 0),
        (["--pr", "--base", BRANCH, "--here", "cs-agents"], 0),
        (["--file", PATH, "--file", "docs/MARKED-PATH-77aa.md", "--here", "cs-agents"], 0),
        (["pricing", "--setup", bad / "not-toml.toml"], 1),
        (["pricing", "--setup", tmp / "MARKED-PATH-77aa" / "none.toml"], 1),
        (["pricing", "--here", "cs-agents", "--layer", bad / "damaged.json"], 1),
        (["pricing", "--here", "cs-agents", "--layer", tmp / f"{KEY}.json"], 1),
        (["--working-tree", "--since", "MARKED-PATH-77aa-no-such", "--here", "cs-agents"], 1),
        (["--pr", "--head", "MARKEDKEY5c3a9f", "--here", "cs-agents"], 1),
        (["--working-tree"], 1),
        (["pricing", "--here", PROMPT], 2),
        (["pricing", f"--{KEY}"], 2),
        (["--path", f"{KEY}:../x.py"], 2),
        (["pricing", "--kind", KEY], 2),
        (["pricing", "--repo", f"x={PATH}", "--repo", f"y={PATH}"], 2),
        ([PROMPT, PAYLOAD], 2),
        (["--file", PATH, "--working-tree"], 2),
        (["pricing", "--as-of", KEY], 2),
        (["pricing", "--min-runs", KEY], 2),
    ]
    for args, code in runs:
        capsys.readouterr()
        got = D().run([str(a) for a in args])
        out = capsys.readouterr()
        assert got == code, f"{args}: exit {got}, {out.err[:160]!r}"
        clean(out.err, f"standard error of {args[:2]}")
        no_git_words(out.err.removeprefix("error: "), f"standard error of {args[:2]}")
        assert str(tmp) not in out.err and BRANCH not in out.err
        if code >= 1:
            assert out.out == "" and out.err.strip()
        else:
            assert out.out.count("\n") == 1 and str(tmp) not in out.out
    done = b.command(
        "--working-tree",
        "--since",
        "MARKED-PATH-77aa-no-such",
        "--here",
        "cs-agents",
        cwd=home.root,
    )
    assert done.returncode == 1 and done.stdout == b""
    clean(done.stderr.decode(), "the console script's standard error")
    assert "Traceback" not in done.stderr.decode()
