"""`poisson-graph downstream`, the command. DWN1.3, 4, 5, 30, 35 and 48 (the command's half).

The command is run two ways: `run(argv)` in this process, and the console script's dispatcher in
a fresh interpreter. Both must print the same one line.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

EXITS = b.SURFACE["command"]["exits"]
EPOCH = b.at("1970-01-01T00:00:00Z")


def run(capsys: pytest.CaptureFixture[str], *args: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    code = D().run([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def line(out: str) -> dict[str, Any]:
    assert out.endswith("\n") and out.count("\n") == 1, (
        f"standard output is not exactly one line: {out[:120]!r}"
    )
    return json.loads(out[:-1])


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict[str, Path]]:
    setup, repos = b.demo_checkouts(tmp_path)
    monkeypatch.chdir(repos["cs-agents"])
    return setup, repos


# --- DWN1.30, DWN1.4 -------------------------------------------------------------------------------


def test_dwn1_30_standard_output_is_to_json_of_what_the_function_returns_and_one_line(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, repos = demo
    flags = [x for name, path in repos.items() for x in ("--repo", f"{name}={path}")]
    cases: list[tuple[list[Any], Any, dict[str, Any]]] = [
        (["pricing"], b.node("pricing"), {}),
        (["pricing", "--kind", "config"], b.node("pricing", "config"), {}),
        (["gpt-4.1-mini"], b.node("gpt-4.1-mini"), {}),
        (
            [
                "--file",
                repos["pricing-service"] / "app/pricing.py",
                "--file",
                repos["booking-service"] / "README.md",
            ],
            b.files(
                repos["pricing-service"] / "app/pricing.py", repos["booking-service"] / "README.md"
            ),
            {},
        ),
        (
            [
                "--path",
                "pricing-service:app/a.py",
                "--path",
                "nobody:x:y.py",
                "--file",
                repos["cs-agents"] / "t.py",
            ],
            b.files(
                repos["cs-agents"] / "t.py",
                pairs=[("pricing-service", "app/a.py"), ("nobody", "x:y.py")],
            ),
            {},
        ),
        (
            [
                "booking",
                "--layer",
                b.FIX / "demo" / "layer.json",
                "--min-runs",
                "5",
                "--core-changed-at",
                "2026-11-13T00:00:00Z",
            ],
            b.node("booking"),
            {
                "layer": b.FIX / "demo" / "layer.json",
                "min_runs": 5,
                "core_changed_at": b.at("2026-11-13T00:00:00Z"),
            },
        ),
        (
            ["booking", "--environment", "staging", "--as-of", "2026-11-12T10:00:00Z"],
            b.node("booking"),
            {"environment": "staging", "as_of": b.AS_OF},
        ),
    ]
    for args, what, kw in cases:
        code, out, _ = run(capsys, *args, "--setup", setup, *flags)
        want = D().to_json(b.ask(what, setup=setup, repos=repos, **{"as_of": EPOCH, **kw}))
        assert code == 0 and out == want + "\n", args
        assert line(out)["schema"] == "poisson.downstream/1"


def test_dwn1_04_standard_output_holds_the_envelope_and_nothing_else_and_no_sentence_about_the_result(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    for args in (
        ["pricing"],
        ["pricng"],
        ["--path", "pricing-service:x.py"],
        ["--file", "/nowhere/at/all.py"],
        ["pricing"],
    ):
        code, out, err = run(capsys, *args, "--setup", setup, "--here", "cs-agents")
        got = line(out)
        assert (
            list(got) == ref.KEYS
            and out.startswith('{"schema": "poisson.downstream/1", "id": "')
            and ref.id_of(out[:-1])
        )
        assert code == 0
        for word in (
            "reaches",
            "Reaches",
            "scenarios need",
            "downstream of",
            "not seen in",
            "unknown because",
        ):
            assert word not in err, "the command worded the result"


def test_dwn1_30_the_console_script_s_dispatcher_prints_the_same_line_as_run(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    setup, repos = demo
    for args in (
        ["pricing"],
        ["pricng"],
        [
            "--file",
            repos["pricing-service"] / "app/pricing.py",
            "--repo",
            f"pricing-service={repos['pricing-service']}",
        ],
    ):
        code, out, _ = run(capsys, *args, "--setup", setup, "--here", "cs-agents")
        done = b.command(*args, "--setup", setup, "--here", "cs-agents", cwd=tmp_path)
        assert done.returncode == code and done.stdout.decode() == out
        assert b.the_line(done)["asked"]["as_of"] == "1970-01-01T00:00:00Z"


def test_dwn1_30_the_command_s_defaults_are_local_the_first_second_of_1970_and_thirty_runs(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    code, out, _ = run(capsys, "pricing", "--here", "cs-agents")
    asked = line(out)["asked"]
    assert code == 0 and (asked["environment"], asked["as_of"], asked["min_runs"]) == (
        "local",
        "1970-01-01T00:00:00Z",
        30,
    )
    assert (
        out
        == D().to_json(b.ask(b.node("pricing"), setup=setup, home="cs-agents", as_of=EPOCH)) + "\n"
    )
    assert line(out)["layer"]["state"] == "none" and asked["home_from"] == "home"
    assert b.SURFACE["command"]["defaults"] == {
        "environment": "local",
        "as_of": "1970-01-01T00:00:00Z",
        "min_runs": 30,
        "setup": "poisson.toml",
        "layer": ".poisson/upstream/layer.json",
    }


def test_dwn1_30_a_time_is_taken_with_z_or_an_offset_and_given_to_the_function_in_utc(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    _, with_z, _ = run(
        capsys,
        "pricing",
        "--here",
        "cs-agents",
        "--as-of",
        "2026-11-12T10:00:00Z",
        "--core-changed-at",
        "2026-11-12T12:30:00Z",
    )
    _, offset, _ = run(
        capsys,
        "pricing",
        "--here",
        "cs-agents",
        "--as-of",
        "2026-11-12T12:00:00+02:00",
        "--core-changed-at",
        "2026-11-12T07:30:00-05:00",
    )
    assert (
        with_z == offset
        and line(with_z)["asked"]["as_of"] == "2026-11-12T10:00:00Z"
        and line(with_z)["layer"]["core_changed_at"] == "2026-11-12T12:30:00Z"
    )
    for bad in ("2026-11-12T10:00:00", "yesterday", "2026-13-45T00:00:00Z", ""):
        code, out, _ = run(capsys, "pricing", "--here", "cs-agents", "--as-of", bad)
        assert (code, out) == (2, "")


def test_dwn1_30_with_no_setup_given_the_command_finds_poisson_toml_here_or_the_nearest_above_up_to_the_checkout_s_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    top = b.checkout(tmp_path / "outer" / "platform")
    setup = b.place_setup(top / "deploy", "platform")
    (top / "deploy" / "agent" / "deep").mkdir(parents=True)
    b.place_setup(tmp_path / "outer", "demo")
    want = D().to_json(b.ask(b.node("rates"), setup=setup, home="platform", as_of=EPOCH)) + "\n"
    for folder in (top / "deploy", top / "deploy" / "agent", top / "deploy" / "agent" / "deep"):
        monkeypatch.chdir(folder)
        assert run(capsys, "rates", "--here", "platform")[:2] == (0, want)
    (top / "services").mkdir()
    for folder in (top, top / "services"):
        monkeypatch.chdir(folder)
        code, out, _ = run(capsys, "rates", "--here", "platform")
        assert (code, out) == (EXITS["setup"], ""), (
            "a setup file above the checkout's root is never taken"
        )


def test_dwn1_30_the_command_reads_the_run_layer_beside_the_setup_file_when_it_is_there_and_no_layer_reads_none(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    beside = setup.parent / ".poisson" / "upstream" / "layer.json"
    assert line(run(capsys, "booking", "--here", "cs-agents")[1])["layer"]["state"] == "none"
    beside.parent.mkdir(parents=True)
    beside.write_text(b.text("demo/layer.json"))
    code, out, _ = run(capsys, "booking", "--here", "cs-agents")
    assert (
        code == 0
        and out
        == D().to_json(
            b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=beside, as_of=EPOCH)
        )
        + "\n"
    )
    assert line(out)["layer"]["state"] == "read" and line(out)["layer"]["runs"] == 48
    assert (
        line(run(capsys, "booking", "--here", "cs-agents", "--no-layer")[1])["layer"]["state"]
        == "none"
    )
    other = b.FIX / "layers" / "no-runs.json"
    assert (
        line(run(capsys, "booking", "--here", "cs-agents", "--layer", other)[1])["layer"]["id"]
        == b.read("layers/no-runs.json")["id"]
    )
    assert run(capsys, "booking", "--here", "cs-agents", "--layer", other, "--no-layer")[:2] == (
        2,
        "",
    )
    beside.write_text(b.text("layers/cut-short.json"))
    assert run(capsys, "booking", "--here", "cs-agents")[:2] == (EXITS["layer"], ""), (
        "a damaged layer at the default place is refused, never skipped"
    )


def test_dwn1_30_a_map_file_is_given_with_map_and_takes_no_environment_and_no_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stored = tmp_path / "stored.json"
    stored.write_text(b.stored_map())
    monkeypatch.chdir(tmp_path)
    code, out, _ = run(capsys, "rates", "--map", "stored.json")
    assert code == 0 and out == D().to_json(b.ask(b.node("rates"), map_file=stored)) + "\n"
    code, out, _ = run(
        capsys,
        "--path",
        "platform:services/rates/x.py",
        "--map",
        stored,
        "--core-changed-at",
        "2026-11-13T00:00:00Z",
    )
    assert (
        code == 0
        and line(out)["asked"]["declaration_from"] == "map_file"
        and line(out)["layer"]["core_changed_at_from"] == "given"
    )
    b.place_setup(tmp_path, "platform")
    for extra in (
        ["--environment", "production"],
        ["--as-of", "2026-11-12T10:00:00Z"],
        ["--here", "platform"],
        ["--layer", b.FIX / "platform" / "layer.json"],
        ["--setup", "poisson.toml"],
    ):
        assert run(capsys, "rates", "--map", stored, *extra)[:2] == (2, ""), extra
    assert run(capsys, "--pr", "--map", stored)[:2] == (2, "") and run(
        capsys, "--working-tree", "--since", "HEAD", "--map", stored
    )[:2] == (2, "")


# --- DWN1.3, DWN1.5 and the exit codes --------------------------------------------------------------


def test_dwn1_03_a_node_name_that_matches_nothing_exits_0_with_the_envelope_still_printed(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    code, out, _ = run(capsys, "pricng", "--here", "cs-agents")
    got = line(out)
    assert (
        code == 0 == EXITS["not_on_map"]
        and got["walk"]["not_on_map"][0]["nearest"] == ["pricing"]
        and got["walk"]["changed"] == []
    )
    assert (
        out
        == D().to_json(b.ask(b.node("pricng"), setup=setup, home="cs-agents", as_of=EPOCH)) + "\n"
    )
    assert run(capsys, "refund_request", "--here", "cs-agents")[0] == 0, (
        "a scenario's name is not on the map"
    )
    assert run(capsys, "pricing", "--here", "cs-agents")[0] == 0


def test_dwn1_30_exit_0_covers_no_path_unmatched_paths_unplaced_files_and_nothing_changed(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    for args in (
        ["--path", "nobody:x.py"],
        ["--file", tmp_path / "stray.py"],
        ["--path", "cs-agents:poisson.toml"],
        ["--file", tmp_path / "a.py", "--file", tmp_path / "b.py"],
    ):
        code, out, _ = run(capsys, *args, "--here", "cs-agents")
        assert code == 0 and line(out)["asked"]["ask"] == "files", args
    plat = b.checkout(tmp_path / "platform", "platform")
    code, out, _ = run(
        capsys, "--file", plat / "Makefile", "--setup", plat / "poisson.toml", "--here", "platform"
    )
    assert code == 0 and line(out)["counts"]["unmatched_paths"] == 1


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["pricing", "--working-tree"],
        ["pricing", "--pr"],
        ["pricing", "--file", "x.py"],
        ["pricing", "--path", "a:b.py"],
        ["--working-tree", "--pr"],
        ["--file", "x.py", "--working-tree"],
        ["--path", "a:b.py", "--pr"],
        ["pricing", "booking"],
        ["--file", "x.py", "--pr", "--working-tree", "pricing"],
    ],
)
def test_dwn1_05_none_and_more_than_one_ask_are_refused_with_exit_2(
    args: list[str], demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = run(capsys, *args, "--here", "cs-agents")
    assert (code, out) == (2, "") and err.strip(), (
        "a second ask given with the first is never silently ignored"
    )


@pytest.mark.parametrize(
    "args",
    [
        ["pricing", "--no-such-flag"],
        ["pricing", "--min-runs", "0"],
        ["pricing", "--min-runs", "many"],
        ["pricing", "--min-runs", "-3"],
        ["pricing", "--kind", "banana"],
        ["--path", "no-colon"],
        ["--path", "Bad:x.py"],
        ["--path", "ok:../x.py"],
        ["--path", "ok:"],
        ["--path", ":x.py"],
        ["pricing", "--repo", "no-equals"],
        ["pricing", "--repo", "Bad=/tmp/x"],
        ["pricing", "--here", "Bad Name"],
        ["pricing", "--since", "HEAD"],
        ["pricing", "--base", "main"],
        ["--working-tree", "--base", "main"],
        ["--file"],
        ["pricing", "--setup"],
        ["--working-tree", "--since", "-x"],
        ["--pr", "--base", ""],
        ["--pr", "--head", "--force"],
        ["--pr", "--in", "Bad"],
        ["pricing", "--environ", "local"],
        ["pricing", "--core-changed-at", "noon"],
        ["--working-tree", "--kind", "config"],
    ],
)
def test_dwn1_30_wrong_arguments_exit_2_with_nothing_on_standard_output(
    args: list[str], demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = (
        run(capsys, *args, "--here", "cs-agents") if "--here" not in args else run(capsys, *args)
    )
    assert (code, out) == (EXITS["arguments"], "") and err.strip()


def test_dwn1_30_a_refused_setup_file_or_declaration_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(capsys, "pricing")[:2] == (1, ""), "no setup file here"
    assert run(capsys, "pricing", "--setup", tmp_path / "missing.toml")[:2] == (1, "")
    for file in (
        "bad/not-toml.toml",
        "bad/no-system-name.toml",
        "bad/refused-kind-unknown.toml",
        "bad/refused-cited-absolute-path.toml",
        "bad/refused-key-unknown-key.toml",
    ):
        code, out, err = run(capsys, "pricing", "--setup", b.FIX / file)
        assert (code, out) == (EXITS["setup"], "") and err.strip(), file
    (tmp_path / "public.json").write_text(b.stored_map(public=True))
    assert run(capsys, "rates", "--map", tmp_path / "public.json")[:2] == (1, "")
    (tmp_path / "junk.json").write_text("{not a map")
    assert run(capsys, "rates", "--map", tmp_path / "junk.json")[:2] == (1, "")


def test_dwn1_30_git_that_cannot_answer_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    app = world.build("app", [["setup", "more/trio.toml"], ["commit", "base"], ["settle"]])
    fake = b.checkout(tmp_path / "fake", "more/trio.toml")
    monkeypatch.chdir(app.root)
    for args in (
        ["--working-tree"],
        ["--pr"],
        ["--pr", "--here", "app"],
        ["--working-tree", "--since", "nope", "--here", "app"],
        ["--pr", "--base", "nope", "--here", "app"],
        ["--pr", "--in", "pricing-service", "--here", "app"],
        ["--working-tree", "--setup", fake / "poisson.toml", "--here", "app"],
    ):
        code, out, err = run(capsys, *args)
        assert (code, out) == (EXITS["git"], "") and err.strip(), args
    code, out, _ = run(capsys, "--working-tree", "--here", "app")
    assert code == 0 and line(out)["asked"]["repos"][0]["compared_from"] == app.id("base")
    assert (
        out
        == D().to_json(b.ask(b.tree(), setup=app.root / "poisson.toml", home="app", as_of=EPOCH))
        + "\n"
    )
    code, out, _ = run(capsys, "--pr", "--base", "HEAD", "--head", "HEAD", "--here", "app")
    assert (
        code == 0
        and out
        == D().to_json(
            b.ask(
                b.pull(base="HEAD", head="HEAD"),
                setup=app.root / "poisson.toml",
                home="app",
                as_of=EPOCH,
            )
        )
        + "\n"
    )
    code, out, _ = run(capsys, "--pr", "--base", "HEAD", "--in", "app", "--repo", f"app={app.root}")
    assert code == 0 and line(out)["asked"]["home_from"] == "repos"


def test_dwn1_30_a_refused_run_layer_exits_1(
    demo: Any, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    for name in (
        "cut-short",
        "hand-edited",
        "other-system",
        "other-environment",
        "observes-service",
        "too-many",
        "newer",
        "not-json",
    ):
        code, out, err = run(
            capsys, "pricing", "--here", "cs-agents", "--layer", b.FIX / "layers" / f"{name}.json"
        )
        assert (code, out) == (EXITS["layer"], "") and err.strip(), name
    assert run(
        capsys, "pricing", "--here", "cs-agents", "--layer", tmp_path / "no-such-layer.json"
    )[:2] == (1, "")
    assert EXITS == {
        "answered": 0,
        "not_on_map": 0,
        "arguments": 2,
        "setup": 1,
        "git": 1,
        "layer": 1,
    }


# --- DWN1.48, the command's half --------------------------------------------------------------------


def test_dwn1_48_the_command_makes_its_path_arguments_absolute_against_its_own_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, repos = b.demo_checkouts(tmp_path)
    (tmp_path / "layers").mkdir()
    (tmp_path / "layers" / "layer.json").write_text(b.text("demo/layer.json"))
    monkeypatch.chdir(tmp_path)
    code, out, _ = run(
        capsys,
        "--file",
        "pricing-service/app/pricing.py",
        "--file",
        "./booking-service/../booking-service/README.md",
        "--path",
        "cs-agents:rel/stays/as/written.py",
        "--setup",
        "cs-agents/poisson.toml",
        "--repo",
        "pricing-service=pricing-service",
        "--repo",
        "booking-service=./booking-service",
        "--repo",
        "cs-agents=cs-agents",
        "--layer",
        "layers/layer.json",
    )
    want = D().to_json(
        b.ask(
            b.files(
                repos["pricing-service"] / "app/pricing.py",
                repos["booking-service"] / "README.md",
                pairs=[("cs-agents", "rel/stays/as/written.py")],
            ),
            setup=setup,
            repos=repos,
            layer=tmp_path / "layers" / "layer.json",
            as_of=EPOCH,
        )
    )
    assert code == 0 and out == want + "\n"
    monkeypatch.chdir(repos["pricing-service"])
    code, again, _ = run(
        capsys,
        "--file",
        "app/pricing.py",
        "--file",
        "../booking-service/README.md",
        "--path",
        "cs-agents:rel/stays/as/written.py",
        "--setup",
        "../cs-agents/poisson.toml",
        "--repo",
        "pricing-service=.",
        "--repo",
        "booking-service=../booking-service",
        "--repo",
        "cs-agents=../cs-agents",
        "--layer",
        "../layers/layer.json",
    )
    assert code == 0 and again == out
    done = b.command(
        "--file",
        "app/pricing.py",
        "--setup",
        "../cs-agents/poisson.toml",
        "--repo",
        "pricing-service=.",
        "--here",
        "cs-agents",
        cwd=repos["pricing-service"],
    )
    assert done.returncode == 0 and b.the_line(done)["counts"]["files"] == {
        "given": 1,
        "placed": 1,
        "repo_unknown": 0,
    }


# --- DWN1.35 ---------------------------------------------------------------------------------------

DEPLOY = (
    "import sys\n"
    "from poisson_graph.cli import main\n"
    "code = main()\n"
    "loaded = sorted(m for m in sys.modules if m.startswith('poisson_graph.downstream'))\n"
    "sys.stderr.write('LOADED=' + repr(loaded) + '\\n')\n"
    "sys.exit(code)\n"
)


def dispatch(*args: str, cwd: Path) -> Any:
    return subprocess.run(
        [sys.executable, "-c", DEPLOY, *args], cwd=cwd, capture_output=True, timeout=120
    )


WRONG = "the arguments are not right; see --help"
DEPLOY_REFUSALS = [
    (["deploy"], WRONG),
    (["deploy", "--service", "pricing"], WRONG),
    (["deploy", "--environment", "production"], WRONG),
    (["deploy", "--no-such-flag"], WRONG),
    (["deploy", "downstream"], WRONG),
    (
        ["deploy", "--service", "pricing", "--environment", "production", "--random", "maybe"],
        "--random is yes, no or unknown",
    ),
    (
        ["deploy", "--service", "pricing", "--environment", "production", "--fraction", "2"],
        "--fraction is not in (0, 1]",
    ),
]


@pytest.mark.parametrize(
    "args,words", DEPLOY_REFUSALS, ids=[" ".join(a[0][1:]) or "nothing" for a in DEPLOY_REFUSALS]
)
def test_dwn1_35_deploy_keeps_its_exit_code_and_its_words_for_a_wrong_argument_and_never_loads_this_package(
    args: list[str], words: str, tmp_path: Path
) -> None:
    """The words are the deploy command's own."""
    done = dispatch(*args, cwd=tmp_path)
    assert done.returncode == 2 and done.stdout == b""
    err = done.stderr.decode()
    assert "LOADED=[]" in err, "`deploy` loaded the downstream package"
    assert (
        err.replace("LOADED=[]\n", "").strip()
        == f"error: {words}\n  next: poisson-graph deploy --help"
    )


def test_dwn1_35_deploy_still_reports_a_deploy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    repo = world.build(
        "pricing",
        [
            ["write", "app.py", "1\n"],
            ["commit", "one"],
            ["write", "app.py", "2\n"],
            ["commit", "two"],
        ],
    )
    done = dispatch(
        "deploy",
        "--service",
        "pricing",
        "--environment",
        "production",
        "--commit",
        "HEAD",
        "--before",
        "HEAD~1",
        "--at",
        "2026-11-12T10:00:00Z",
        cwd=repo.root,
    )
    assert done.returncode == 0, done.stderr.decode()[-300:]
    out = done.stdout.decode()
    assert (
        out.endswith("\n")
        and out.count("\n") == 1
        and repo.id("two") in out
        and repo.id("one") in out
        and "LOADED=[]" in done.stderr.decode()
    )
    import poisson_graph as pu

    change = pu.from_json(out[:-1])
    assert change.kind == "code_deploy"


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["nonsense"],
        ["Downstream"],
        ["downstreams", "pricing"],
        ["help"],
        ["-H"],
        ["--helps"],
        ["deployment"],
    ],
)
def test_dwn1_35_a_first_word_that_is_no_subcommand_still_exits_2_with_nothing_on_standard_output(
    args: list[str], tmp_path: Path
) -> None:
    done = dispatch(*args, cwd=tmp_path)
    assert done.returncode == 2 and done.stdout == b"" and "LOADED=[]" in done.stderr.decode()
    assert done.stderr.decode().replace("LOADED=[]\n", "").strip(), (
        "the dispatcher says something to a person"
    )


@pytest.mark.parametrize("args", [["--help"], ["-h"]])
def test_dwn1_35_help_as_the_first_word_prints_the_usage_exits_0_and_never_loads_this_package(
    args: list[str], tmp_path: Path
) -> None:
    done = dispatch(*args, cwd=tmp_path)
    assert done.returncode == 0 and done.stdout.decode().startswith("usage: poisson-graph")
    assert done.stderr.decode() == "LOADED=[]\n", (
        "help wrote to standard error or loaded the downstream package"
    )


def test_dwn1_35_the_dispatcher_imports_this_package_only_when_the_first_word_is_downstream(
    tmp_path: Path,
) -> None:
    b.place_setup(b.checkout(tmp_path), "demo")
    done = dispatch("downstream", "pricing", "--here", "cs-agents", cwd=tmp_path)
    assert (
        done.returncode == 0
        and "LOADED=[]" not in done.stderr.decode()
        and "poisson_graph.downstream" in done.stderr.decode()
    )
    assert json.loads(done.stdout.decode())["asked"]["name"] == "pricing"


# --- the run layer's default place, and the place it was kept before ------------------------------


def _write_runs(path: Path, scenario: str) -> None:
    D().write_layer(
        str(path),
        system="cs-agents",
        environment="local",
        core_changed_at=None,
        runs=[
            D().LayerRun(
                scenario=scenario,
                at=b.at("2026-11-12T11:00:00Z"),
                tools=("faq_lookup_tool",),
                count=40,
            )
        ],
    )


def test_the_command_reads_the_run_layer_at_poisson_graph_beside_the_setup_file(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    beside = setup.parent / ".poisson" / "graph" / "layer.json"
    beside.parent.mkdir(parents=True)
    beside.write_text(b.text("demo/layer.json"))
    code, out, _ = run(capsys, "booking", "--here", "cs-agents")
    assert (
        code == 0
        and out
        == D().to_json(
            b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=beside, as_of=EPOCH)
        )
        + "\n"
    )
    assert line(out)["layer"]["state"] == "read" and line(out)["layer"]["runs"] == 48
    beside.write_text(b.text("layers/cut-short.json"))
    assert run(capsys, "booking", "--here", "cs-agents")[:2] == (EXITS["layer"], ""), (
        "a damaged layer at the default place is refused, never skipped"
    )


def test_the_command_still_reads_the_run_layer_at_poisson_upstream_when_poisson_graph_has_none(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    old = setup.parent / ".poisson" / "upstream" / "layer.json"
    old.parent.mkdir(parents=True)
    old.write_text(b.text("demo/layer.json"))
    (setup.parent / ".poisson" / "graph").mkdir()
    code, out, _ = run(capsys, "booking", "--here", "cs-agents")
    assert (
        code == 0
        and out
        == D().to_json(
            b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=old, as_of=EPOCH)
        )
        + "\n"
    )
    assert line(out)["layer"]["state"] == "read" and line(out)["layer"]["runs"] == 48


def test_the_run_layer_at_poisson_graph_wins_when_both_places_hold_one(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    new = setup.parent / ".poisson" / "graph" / "layer.json"
    old = setup.parent / ".poisson" / "upstream" / "layer.json"
    _write_runs(new, "refund_request")
    _write_runs(old, "flight_cancellation")
    assert new.read_text() != old.read_text()
    code, out, _ = run(capsys, "booking", "--here", "cs-agents")
    assert code == 0 and line(out)["layer"]["id"] == json.loads(new.read_text())["id"]
    assert (
        out
        == D().to_json(
            b.ask(b.node("booking"), setup=setup, home="cs-agents", layer=new, as_of=EPOCH)
        )
        + "\n"
    )
    old.write_text(b.text("layers/cut-short.json"))
    assert line(run(capsys, "booking", "--here", "cs-agents")[1])["layer"]["state"] == "read", (
        "the place the layer was kept before is not read when the default place holds one"
    )


def test_layer_and_no_layer_take_the_place_of_both_default_places(
    demo: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    setup, _ = demo
    for folder in ("graph", "upstream"):
        _write_runs(setup.parent / ".poisson" / folder / "layer.json", "refund_request")
    other = b.FIX / "layers" / "no-runs.json"
    assert (
        line(run(capsys, "booking", "--here", "cs-agents", "--layer", other)[1])["layer"]["id"]
        == b.read("layers/no-runs.json")["id"]
    )
    assert (
        line(run(capsys, "booking", "--here", "cs-agents", "--no-layer")[1])["layer"]["state"]
        == "none"
    )
    assert run(capsys, "booking", "--here", "cs-agents", "--layer", other, "--no-layer")[:2] == (
        2,
        "",
    )
