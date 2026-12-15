"""The public surface of the built-in sources, what it never carries, and the agent's language:
CS2.43, CS2.44 and CS2.45.

The names are held as a fixture (`tests/fixtures/own_surface.json`), which lists the
`poisson_graph.otel` module's names under a key of their own.
"""

from __future__ import annotations

import inspect
import json
import types
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests.own_cases import CREATED, P0, P1
from tests.own_git import Spec
from tests.own_helpers import SECRET, SECRET_ENV, at, body_of, decl, entry, signed, spool_of


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


def public_names(module: Any) -> list[str]:
    return sorted(
        name
        for name in dir(module)
        if not name.startswith("_")
        and name != "annotations"
        and not isinstance(getattr(module, name), types.ModuleType)
    )


# --- CS2.45 --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("module", sorted(oh.SURFACE["names"]))
def test_cs2_45_the_public_names_of_each_module_are_exactly_the_documented_ones(
    module: str,
) -> None:
    loaded = {"poisson_graph.git": oh.G, "poisson_graph.setup": oh.SU}[module]()
    assert sorted(loaded.__all__) == oh.SURFACE["names"][module]
    assert public_names(loaded) == oh.SURFACE["names"][module]


def test_cs2_45_nothing_is_added_to_the_core_s_own_names() -> None:
    oh.G()
    oh.SU()
    assert sorted(pu.__all__) == sorted(h.SURFACE["names"])
    assert not any(name in dir(pu) for names in oh.SURFACE["names"].values() for name in names)


def test_cs2_45_sign_takes_the_body_and_the_secret_by_keyword_and_gives_text() -> None:
    sign = oh.G().sign
    assert isinstance(sign(b"body", secret=b"k"), str)
    with pytest.raises(TypeError):
        sign(b"body", b"k")
    assert list(inspect.signature(sign).parameters) == ["body", "secret"]
    assert oh.G().SIGNATURE_HEADER == oh.SURFACE["signature_header"]
    assert callable(oh.G().main)


def test_cs2_45_each_source_takes_its_settings_by_keyword_only() -> None:
    expected = {
        oh.BRANCH: ["repos"],
        oh.PIPELINE: ["repos", "secret_env", "spool"],
        oh.SETUP_SOURCE: ["repos", "hash_key_env"],
    }
    for spec, names in expected.items():
        parameters = inspect.signature(oh.source_class(spec)).parameters
        assert list(parameters) == names
        assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
        assert parameters["repos"].default is inspect.Parameter.empty
        assert all(parameters[name].default is None for name in names[1:])


# --- CS2.44 --------------------------------------------------------------------------------------------


def test_cs2_44_no_source_judges_and_no_change_carries_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.marked(tmp_path)
    monkeypatch.setenv(SECRET_ENV, SECRET)
    lines = [oh.line(case.ids["c1"], 1, service="agent", before=case.ids["c0"])]
    sources = [
        oh.branch(case.registry),
        oh.setup(case.registry),
        oh.pipeline(
            case.registry,
            secret_env=SECRET_ENV,
            spool=str(spool_of(tmp_path / "spool", deploys=lines)),
        ),
    ]
    seen = 0
    for loaded in sources:
        assert loaded.info.judges is False and loaded.source.describe().judges is False
        changes = list(oh.polled(loaded))
        if "push" in loaded.info.modes:
            changes += oh.received(loaded, body_of(*lines))
        for change in changes:
            seen += 1
            assert all(s.evidence is None for s in change.sightings)
            assert pu.run_evidence(loaded, change=change) is None
            assert pu.public(change) == change, "there is no finding for the public form to drop"
    assert seen == 3 + 12 + 2


# --- CS2.43: the agent's language ------------------------------------------------------------------------

SCHEMA0 = b'{"name": "refund", "parameters": {"amount": "number"}}\n'
SCHEMA1 = b'{"name": "refund", "parameters": {"amount_cents": "integer"}}\n'
DECLARED = [
    decl("support-prompt", "prompt", ["prompts/system.md"]),
    decl("support-tools", "tool_schema", ["tools/refund.json"]),
]


def typescript(n: int, sentinel: Path) -> dict[str, bytes]:
    hook = f"node -e \"require('fs').writeFileSync('{sentinel}', 'ran')\""
    return {
        "package.json": json.dumps(
            {
                "name": "agent",
                "version": f"0.0.{n}",
                "scripts": {"prepare": hook, "postinstall": hook, "test": hook},
            }
        ).encode(),
        "tsconfig.json": b"{ this is not JSON, and nothing should care",
        "src/agent.ts": f"export const VERSION: number = {n};\nthrow new Error('never run');\n".encode(),
        "src/index.ts": b"import { VERSION } from './agent';\n",
    }


def python(n: int, sentinel: Path) -> dict[str, bytes]:
    hook = f"open({str(sentinel)!r}, 'w').write('ran')\n"
    return {
        "pyproject.toml": f'[project]\nname = "agent"\nversion = "0.0.{n}"\n'.encode(),
        "setup.py": hook.encode(),
        "conftest.py": hook.encode(),
        "sitecustomize.py": hook.encode(),
        "agent/__init__.py": f"VERSION = {n}\n{hook}".encode(),
        "poisson_graph/git.py": hook.encode(),
        "poisson_graph/setup.py": hook.encode(),
        "git.py": hook.encode(),
    }


def agent_repo(root: Path, language: Any, sentinel: Path) -> tuple[og.Repo, list[str]]:
    """Four commits: code only; the prompt; code only; the tool schema. The declared files and
    the history are the same whatever the language the agent is written in."""
    declared = [
        {"prompts/system.md": P0, "tools/refund.json": SCHEMA0},
        {"prompts/system.md": P1, "tools/refund.json": SCHEMA0},
        {"prompts/system.md": P1, "tools/refund.json": SCHEMA0},
        {"prompts/system.md": P1, "tools/refund.json": SCHEMA1},
        {"prompts/system.md": P1, "tools/refund.json": SCHEMA1},
    ]
    code = [0, 0, 1, 1, 2]
    r = og.Repo(root / "support-agent")
    ids = r.commits(
        [Spec({**language(code[0], sentinel), **declared[0]})]
        + [Spec({**language(code[i], sentinel), **declared[i]}, parent=i - 1) for i in range(1, 5)]
    )
    r.move(ids[0], CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    # The working tree holds the files too, as a developer's checkout would.
    for path, content in r.trees[ids[-1]].items():
        target = r.path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return r, ids


def shape(change: Any, ids: list[str]) -> tuple[Any, ...]:
    """A change with each commit id replaced by its place in the history."""

    def place(version: str | None) -> Any:
        return ids.index(version) if version in ids else version

    return (
        change.service,
        change.kind,
        change.environment,
        place(change.before),
        place(change.after),
        change.pinnable,
        change.effective_at,
        change.precision,
        change.sources,
    )


def test_cs2_43_a_typescript_agent_s_repo_gives_the_same_changes_as_a_python_one(
    tmp_path: Path,
) -> None:
    sentinel = tmp_path / "a-file-of-the-repo-was-run"
    answers = {}
    for name, language in (("typescript", typescript), ("python", python)):
        r, ids = agent_repo(tmp_path / name, language, sentinel)
        registry = [
            entry(r, "support-agent", services=[oh.svc("support-agent")], declared=DECLARED)
        ]
        by_branch, by_setup = oh.branch(registry), oh.setup(registry)
        answers[name] = (
            [shape(c, ids) for c in oh.polled(by_branch)],
            [shape(c, ids) for c in oh.polled(by_setup)],
            [
                (pin.side, pin.kind, ids.index(pin.ref))
                for c in oh.polled(by_setup)
                for side in sorted(c.pinnable)
                for pin in [pu.run_pin(by_setup, change=c, side=side)]
            ],
        )
    assert answers["typescript"] == answers["python"]
    branch, setup, pins = answers["typescript"]
    assert [(c[3], c[4], c[6]) for c in branch] == [
        (0, 1, at(1)),
        (1, 2, at(2)),
        (2, 3, at(3)),
        (3, 4, at(4)),
    ]
    assert [(c[0], c[1], c[3], c[4], c[6]) for c in setup] == [
        ("support-prompt", "prompt", cases.sha(P0), cases.sha(P1), at(1)),
        ("support-tools", "tool_schema", cases.sha(SCHEMA0), cases.sha(SCHEMA1), at(3)),
    ]
    assert pins == [
        ("after", "commit", 1),
        ("before", "commit", 0),
        ("after", "commit", 3),
        ("before", "commit", 2),
    ]
    assert not sentinel.exists(), "no file of a watched repo was imported or run"


@pytest.mark.parametrize("language", [typescript, python], ids=["typescript", "python"])
def test_cs2_43_no_module_imports_parses_or_runs_a_file_of_a_watched_repo(
    language: Any, tmp_path: Path
) -> None:
    sentinel = tmp_path / "a-file-of-the-repo-was-run"
    r, ids = agent_repo(tmp_path, language, sentinel)
    registry = [entry(r, "support-agent", services=[oh.svc("support-agent")], declared=DECLARED)]
    # Both the source and the command are run from inside the agent's own checkout.
    seen = oh.probe(r.path, oh.SETUP_SOURCE, {"repos": registry}, [oh.poll_call()], pins=True)
    assert (
        seen["load_error"] is None
        and seen["results"][0]["error"] is None
        and len(seen["results"][0]["changes"]) == 2
    )
    assert not any(
        name.split(".")[0] in ("agent", "setup", "conftest", "sitecustomize", "git")
        for name in seen["after_calls"]
    )
    done = oh.deploy(
        "--service",
        "support-agent",
        "--environment",
        "production",
        "--at",
        oh.iso(at(5)),
        "--commit",
        ids[-1],
        "--before",
        ids[-2],
        cwd=r.path,
    )
    assert done.returncode == 0 and oh.the_line(done).after == ids[-1], oh.said(done)
    assert not sentinel.exists()


def by_hand(
    after: str,
    *,
    service: str = "support-agent",
    when: str = "2026-11-12T14:05:00.000Z",
    run: str = "gha-8812",
) -> str:
    """A report line as a deploy job with no Python writes it: the documentation's Node example,
    which is `JSON.stringify` of an object with these keys, the key computed with `crypto`."""
    return json.dumps(
        {
            "schema": "poisson.change/1",
            "key": h.expected_key(
                environment="production", service=service, kind="code_deploy", after=after
            ),
            "service": service,
            "kind": "code_deploy",
            "environment": "production",
            "before": None,
            "after": after,
            "scope": {"fraction": 1, "random": None},
            "pinnable": [],
            "sightings": [
                {
                    "source": "pipeline",
                    "id": run,
                    "effective_at": when,
                    "precision": "exact",
                    "evidence": None,
                }
            ],
        },
        separators=(",", ":"),
    )


def test_cs2_43_a_report_line_written_by_hand_and_not_by_the_command_is_taken(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    r, ids = agent_repo(tmp_path, typescript, tmp_path / "sentinel")
    registry = [entry(r, "support-agent", services=[oh.svc("support-agent", deploys="recorded")])]
    text = by_hand(ids[2])
    assert '"fraction":1,' in text and ".000Z" in text and " " not in text, (
        "as JSON.stringify writes it"
    )
    monkeypatch.setenv(SECRET_ENV, SECRET)
    loaded = oh.pipeline(
        registry, secret_env=SECRET_ENV, spool=str(spool_of(tmp_path / "spool", deploys=[text]))
    )
    expected = [
        oh.deploy_row(ids[2], 5, service="support-agent", id="gha-8812", pinnable={"after"})
    ]
    assert oh.rows(oh.polled(loaded)) == expected
    for body in (
        text.encode(),
        (text + "\n").encode(),
        (
            text + "\n" + by_hand(ids[3], run="gha-8813", when="2026-11-12T14:06:00Z") + "\n"
        ).encode(),
    ):
        got = oh.rows(oh.received(loaded, body, signed(body)))
        assert got[0] == expected[0] and len(got) == body.count(b"\n") + (
            0 if body.endswith(b"\n") else 1
        )
