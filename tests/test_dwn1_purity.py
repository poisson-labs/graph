"""When a check is made (DWN1.32, DWN1.46), and the order of the refusals.

The checks are split in two. The arguments alone are checked before any file or folder is read
or any program started. The folders named are checked after the roots are resolved and before the
setup file's contents are read, the run layer is read or git is run.
"""

from __future__ import annotations

import builtins
import io
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from tests.support.dwn1_kit import build as b
from tests.support.dwn1_kit import repos as r
from tests.support.dwn1_kit.build import D

NOWHERE = "/no/such/folder/MARKED-PATH-77aa/poisson.toml"
NAIVE = datetime(2026, 11, 12, 10, 0, 0)
OFFSET = datetime(2026, 11, 12, 10, 0, 0, tzinfo=timezone(timedelta(hours=3)))


class Touched(Exception):
    """The disk was read, or a program was started, before a check that needs neither."""


def sealed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every function that opens a file, lists or resolves a folder, or starts a program
    raise. Pure work on a path's text (`os.path.isabs`, `normpath`) is left alone."""

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise Touched("the disk was touched")

    for module, names in (
        (builtins, ["open"]),
        (io, ["open"]),
        (
            os,
            [
                "open",
                "stat",
                "lstat",
                "listdir",
                "scandir",
                "readlink",
                "access",
                "walk",
                "getcwd",
                "chdir",
                "mkdir",
                "makedirs",
                "rename",
                "replace",
                "unlink",
                "system",
                "popen",
            ],
        ),
        (
            os.path,
            [
                "realpath",
                "exists",
                "lexists",
                "isfile",
                "isdir",
                "islink",
                "getmtime",
                "getsize",
                "samefile",
                "abspath",
            ],
        ),
        (subprocess, ["Popen", "run", "call", "check_output", "check_call"]),
    ):
        for name in names:
            monkeypatch.setattr(module, name, refuse)
    for name in (
        "resolve",
        "exists",
        "is_file",
        "is_dir",
        "stat",
        "lstat",
        "open",
        "read_text",
        "read_bytes",
        "iterdir",
        "cwd",
        "absolute",
    ):
        monkeypatch.setattr(Path, name, refuse)


def base() -> dict[str, Any]:
    return {
        "setup": NOWHERE,
        "map_file": None,
        "ask": None,
        "environment": "local",
        "repos": {},
        "home": "cs-agents",
        "layer": None,
        "core_changed_at": None,
        "min_runs": 30,
        "as_of": b.AS_OF,
    }


class Ask:
    """An ask to be made when the test runs, not when it is collected: making one needs the
    package, and a missing package must fail the test and nothing at collection."""

    def __init__(self, kind: str, *args: Any, **kw: Any) -> None:
        self.kind, self.args, self.kw = kind, args, kw

    def make(self) -> Any:
        return getattr(b, self.kind)(*self.args, **self.kw)


def made(args: dict[str, Any]) -> dict[str, Any]:
    return {k: v.make() if isinstance(v, Ask) else v for k, v in args.items()}


def cases() -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []

    def add(label: str, **change: Any) -> None:
        args = base()
        args["ask"] = Ask("node", "pricing")
        args.update(change)
        out.append((label, args))

    add("both setup and map_file", map_file="/no/such/map.json")
    add("neither setup nor map_file", setup=None)
    for key, value in (
        ("environment", "production"),
        ("as_of", b.AS_OF),
        ("layer", "/no/such/layer.json"),
        ("home", "cs-agents"),
    ):
        with_map = {
            "setup": None,
            "map_file": "/no/such/map.json",
            "environment": None,
            "as_of": None,
            "home": None,
        }
        with_map[key] = value
        add(f"{key} given with a map file", **with_map)
    add("environment missing with a setup file", environment=None)
    add("as_of missing with a setup file", as_of=None)
    add("a relative setup", setup="poisson.toml")
    add(
        "a relative map_file",
        setup=None,
        map_file="stored/map.json",
        environment=None,
        as_of=None,
        home=None,
    )
    add("a relative layer", layer="layer.json")
    add("a relative root", repos={"pricing-service": "../pricing-service"})
    add("a relative file", ask=Ask("files", "docs/a.md"))
    add("a relative file among absolute ones", ask=Ask("files", "/abs/a.md", "b.md"))
    for bad in (0, -1, True, 1.5, "30", None):
        add(f"min_runs {bad!r}", min_runs=bad)
    add("as_of with no zone", as_of=NAIVE)
    add("as_of not in UTC", as_of=OFFSET)
    add("core_changed_at with no zone", core_changed_at=NAIVE)
    add("core_changed_at not in UTC", core_changed_at=OFFSET)
    add("a files ask with no entry", ask=Ask("files"))
    for name in ("Pricing", "a:b", "", "x" * 65, "-lead"):
        add(f"a key of repos {name!r}", repos={name: "/abs/root"})
        add(f"home {name!r}", home=name)
        add(f"a pair's repo {name!r}", ask=Ask("files", pairs=[(name, "a.py")]))
        add(f"a pull request's repo {name!r}", ask=Ask("pull", repo=name, base="main"))
    for path in ("", "/abs.py", "a//b.py", "./a.py", "a/../b.py", "..", "a/"):
        add(f"a pair's path {path!r}", ask=Ask("files", pairs=[("pricing-service", path)]))
    for kind in ("banana", "", "deploy", "Code_Deploy"):
        add(f"a change kind {kind!r}", ask=Ask("node", "pricing", kind))
    for name in ("", "-x", "a\x00b", "a\nb"):
        add(f"since {name!r}", ask=Ask("tree", name))
        add(f"base {name!r}", ask=Ask("pull", base=name))
        add(f"head {name!r}", ask=Ask("pull", base="main", head=name))
    add(
        "a pull request with a map file",
        setup=None,
        map_file="/no/such/map.json",
        environment=None,
        as_of=None,
        home=None,
        ask=Ask("pull", base="main"),
    )
    add(
        "since with a map file",
        setup=None,
        map_file="/no/such/map.json",
        environment=None,
        as_of=None,
        home=None,
        ask=Ask("tree", "HEAD"),
    )
    add("an ask that is not one of the four", ask="pricing")
    add("repos that is no mapping", repos=[("pricing-service", "/abs")])
    return out


CASES = cases()


@pytest.mark.parametrize("label,args", CASES, ids=[c[0] for c in CASES])
def test_dwn1_32_a_check_on_the_arguments_alone_is_made_before_anything_is_read_or_started(
    label: str, args: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    args = made(args)
    with pytest.raises((ValueError, TypeError)) as plain:
        D().downstream(**args)
    assert not isinstance(plain.value, (D().DownstreamError,)), (
        "a wrong argument is not one of the package's own refusals"
    )
    sealed(monkeypatch)
    try:
        with pytest.raises((ValueError, TypeError)) as caught:
            D().downstream(**args)
    finally:
        monkeypatch.undo()
    assert type(caught.value) is type(plain.value)
    assert "MARKED-PATH-77aa" not in str(caught.value)


def test_dwn1_32_the_seal_does_stop_a_call_whose_arguments_are_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = base()
    args["ask"] = b.node("pricing")
    with pytest.raises(D().SetupError) as missing:
        D().downstream(**args)
    assert missing.value.reason == "not_found"
    sealed(monkeypatch)
    try:
        with pytest.raises(Touched):
            D().downstream(**args)
    finally:
        monkeypatch.undo()


def test_dwn1_32_the_layer_s_functions_check_their_arguments_before_they_touch_the_disk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = D().LayerRun(scenario="s", at=b.AS_OF, tools=("t",), count=1)
    bad = D().LayerRun(scenario="s", at=NAIVE, tools=("t",), count=1)
    sealed(monkeypatch)
    try:
        for call in (
            lambda: D().read_layer("relative/layer.json"),
            lambda: D().write_layer(
                "relative/layer.json",
                system="s",
                environment="local",
                core_changed_at=None,
                runs=[good],
            ),
            lambda: D().write_layer(
                "/abs/own/layer.json",
                system="s",
                environment="local",
                core_changed_at=None,
                runs=[good, bad],
            ),
            lambda: D().write_layer(
                "/abs/own/layer.json",
                system=None,
                environment="local",
                core_changed_at=None,
                runs=[good],
            ),
            lambda: D().write_layer(
                "/abs/own/layer.json",
                system="s",
                environment="local",
                core_changed_at=OFFSET,
                runs=[good],
            ),
        ):
            with pytest.raises((ValueError, TypeError)):
                call()
    finally:
        monkeypatch.undo()


# --- DWN1.46 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fault",
    [
        "two names by home",
        "two names by repos",
        "two repos one root",
        "two repos one root through a link",
        "a root inside another",
        "a root inside the home checkout",
    ],
)
@pytest.mark.parametrize("what", ["node", "files", "working_tree", "pull_request"])
def test_dwn1_46_a_check_on_the_folders_named_is_made_before_the_setup_file_s_contents_the_run_layer_or_git(
    what: str, fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = r.World(tmp_path / "world")
    world.record(monkeypatch)
    home = world.build(
        "home", [["setup", "more/trio.toml"], ["write", "agent/main.py", "1\n"], ["commit", "base"]]
    )
    (home.root / "poisson.toml").write_text(b.text("bad/not-toml.toml"))
    pricing, booking = b.checkout(tmp_path / "pricing"), b.checkout(tmp_path / "booking")
    (tmp_path / "alias").symlink_to(pricing, target_is_directory=True)
    kw: dict[str, Any] = {
        "home": "app",
        "repos": {"pricing-service": pricing, "booking-service": booking},
    }
    if fault == "two names by home":
        kw = {"home": "another-name", "repos": {"app": home.root}}
    elif fault == "two names by repos":
        kw = {"home": None, "repos": {"app": home.root, "also-app": home.root}}
    elif fault == "two repos one root":
        kw["repos"]["booking-service"] = pricing
    elif fault == "two repos one root through a link":
        kw["repos"]["booking-service"] = tmp_path / "alias"
    elif fault == "a root inside another":
        kw["repos"]["booking-service"] = b.checkout(pricing / "vendor" / "booking")
    else:
        kw["repos"]["booking-service"] = b.checkout(home.root / "vendor" / "booking")
    ask = {
        "node": b.node("pricing"),
        "files": b.files(pricing / "a.py"),
        "working_tree": b.tree(),
        "pull_request": b.pull(base="HEAD"),
    }[what]
    world.clear_calls()
    with pytest.raises(ValueError) as caught:
        b.ask(
            ask, setup=home.root / "poisson.toml", layer=b.FIX / "layers" / "cut-short.json", **kw
        )
    assert not isinstance(caught.value, D().DownstreamError), (
        f"{type(caught.value).__name__}: the setup file or the layer was read first"
    )
    assert world.calls() == [], "git was run before the folders named were checked"
    assert str(tmp_path) not in str(caught.value)


def test_dwn1_46_with_the_folders_right_the_same_call_is_refused_for_its_setup_file(
    tmp_path: Path,
) -> None:
    home = b.checkout(tmp_path / "home", "bad/not-toml.toml")
    with pytest.raises(D().SetupError) as caught:
        b.ask(
            b.node("pricing"),
            setup=home / "poisson.toml",
            home="app",
            repos={"pricing-service": b.checkout(tmp_path / "pricing")},
            layer=b.FIX / "layers" / "cut-short.json",
        )
    assert caught.value.reason == "not_toml"


@pytest.mark.parametrize(
    "file,reason",
    [("bad/not-toml.toml", "not_toml"), ("bad/no-system-name.toml", "no_system_name")],
)
def test_a_setup_file_that_is_not_toml_or_names_no_system_is_refused_with_its_reason(
    file: str, reason: str, tmp_path: Path
) -> None:
    home = b.checkout(tmp_path / "home", file)
    for ask in (b.node("x"), b.files(pairs=[("a", "b.py")]), b.files(home / "x.py")):
        with pytest.raises(D().SetupError) as caught:
            b.ask(ask, setup=home / "poisson.toml", home="app")
        assert caught.value.reason == reason
    with pytest.raises(D().SetupError) as caught:
        b.ask(b.node("x"), setup=tmp_path / "home" / "no-such-file.toml", home="app")
    assert caught.value.reason == "not_found"
    (home / "a-folder.toml").mkdir()
    with pytest.raises(D().SetupError):
        b.ask(b.node("x"), setup=home / "a-folder.toml", home="app")
