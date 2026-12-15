"""Loading and settings of the branch, pipeline and setup sources: CS2.8 to CS2.11.

Every refusal is tested when the source is built, by building the class itself; and once more
through `load_source`, where the core turns it into an instrument error during `describe`.

The registry is checked whole by each source that is given it: every defect of the registry is
refused by all three sources, whether or not that source reads the key. The defects of a declared
entry are the setup source's.
"""

from __future__ import annotations

import copy
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own_cases as cases
from tests import own_helpers as oh
from tests.own_helpers import (
    HASH_KEY_ENV,
    SECRET,
    SECRET_ENV,
    at,
    body_of,
    decl,
    entry,
    line,
    signed,
    svc,
)


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


PATH_MARK = "PATHMARK"
SOURCES = {
    "branch": (oh.BRANCH, {}),
    "pipeline": (oh.PIPELINE, {"secret_env": SECRET_ENV}),
    "setup": (oh.SETUP_SOURCE, {}),
}


def good(tmp_path: Path) -> list[dict[str, Any]]:
    """A registry with nothing wrong in it. The clones need not exist: nothing is read when a source is built."""
    return [
        entry(
            tmp_path / f"{PATH_MARK}-clones" / "alpha",
            "alpha",
            watch=[
                ("refs/remotes/origin/main", "production"),
                ("refs/remotes/origin/staging", "staging"),
            ],
            services=[
                svc("alpha-api", ["services/api"]),
                svc("alpha-worker", ["services/worker"], deploys="recorded"),
            ],
            declared=[
                decl("alpha-prompt", "prompt", ["prompts/system.md"]),
                decl("alpha-index", "index", ["index/build.json"], read="id", key="index.build"),
            ],
        ),
        entry(
            tmp_path / f"{PATH_MARK}-clones" / "beta",
            "beta",
            services=[svc("beta-api")],
            declared=[decl("beta-config", "config", ["config/app.toml"])],
        ),
    ]


def build(which: str, repos: list[dict[str, Any]], **more: Any) -> Any:
    spec, settings = SOURCES[which]
    return oh.source_class(spec)(repos=repos, **{**settings, **more})


def info(name: str, kinds: set[str], modes: set[str], precision: str) -> Any:
    return pu.SourceInfo(
        name=name,
        kinds=frozenset(kinds),
        modes=frozenset(modes),
        precision=precision,
        pins=True,
        judges=False,
    )


# --- CS2.8: loading and describing -----------------------------------------------------------------


def test_cs2_08_the_branch_source_is_loaded_by_its_import_path_and_says_what_is_documented(
    tmp_path: Path,
) -> None:
    loaded = pu.load_source("poisson_graph.git:BranchSource", settings={"repos": good(tmp_path)})
    assert loaded.info == info("git", {"code_deploy"}, {"poll"}, "approximate")
    assert loaded.source.describe() == loaded.info and type(loaded.source) is oh.G().BranchSource


def test_cs2_08_the_setup_source_is_loaded_by_its_import_path_and_says_what_is_documented(
    tmp_path: Path,
) -> None:
    kinds = {"prompt", "tool_schema", "config", "index", "memory"}
    for settings in (
        {"repos": good(tmp_path)},
        {"repos": good(tmp_path), "hash_key_env": HASH_KEY_ENV},
        {"repos": good(tmp_path), "hash_key_env": None},
    ):
        loaded = pu.load_source("poisson_graph.setup:SetupSource", settings=settings)
        assert loaded.info == info("setup", kinds, {"poll"}, "approximate")
        assert (
            loaded.source.describe() == loaded.info and type(loaded.source) is oh.SU().SetupSource
        )


@pytest.mark.parametrize(
    "settings,modes",
    [
        ({"secret_env": SECRET_ENV}, {"push"}),
        ({"spool": "a-spool"}, {"poll"}),
        ({"secret_env": SECRET_ENV, "spool": "a-spool"}, {"push", "poll"}),
        ({"secret_env": SECRET_ENV, "spool": None}, {"push"}),
        ({"secret_env": None, "spool": "a-spool"}, {"poll"}),
    ],
)
def test_cs2_08_cs2_10_the_pipeline_source_s_modes_are_exactly_what_its_settings_give(
    settings: dict[str, Any],
    modes: set[str],
    tmp_path: Path,
) -> None:
    if settings.get("spool"):
        settings = {**settings, "spool": str(tmp_path / settings["spool"])}
    loaded = pu.load_source(
        "poisson_graph.git:PipelineSource", settings={"repos": good(tmp_path), **settings}
    )
    assert loaded.info == info("pipeline", {"code_deploy"}, modes, "exact")
    assert loaded.source.describe() == loaded.info and type(loaded.source) is oh.G().PipelineSource


def test_cs2_08_each_info_is_the_one_held_in_the_fixture(tmp_path: Path) -> None:
    for which, (spec, settings) in SOURCES.items():
        loaded = pu.load_source(spec, settings={"repos": good(tmp_path), **settings})
        held = oh.SURFACE["infos"][loaded.info.name]
        assert (
            sorted(loaded.info.kinds) == held["kinds"]
            and loaded.info.precision == held["precision"]
        )
        assert (
            (loaded.info.pins, loaded.info.judges)
            == (held["pins"], held["judges"])
            == (True, False)
        ), which


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_08_the_keys_only_the_github_source_reads_are_listed_keys_and_are_ignored(
    which: str, tmp_path: Path
) -> None:
    repos = good(tmp_path)
    repos[0]["github"] = "acme/alpha"
    repos[0]["services"][0]["github_environments"] = {
        "production": "production",
        "prod-eu": "production",
    }
    assert build(which, repos).describe().judges is False


# --- CS2.10 --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "settings", [{}, {"secret_env": None}, {"spool": None}, {"secret_env": None, "spool": None}]
)
def test_cs2_10_a_pipeline_source_with_neither_a_secret_nor_a_spool_is_refused_when_built(
    settings: dict[str, Any], tmp_path: Path
) -> None:
    with pytest.raises((ValueError, TypeError)) as refused:
        oh.G().PipelineSource(repos=good(tmp_path), **settings)
    assert h.one_line(str(refused.value)) and PATH_MARK not in str(refused.value)
    with pytest.raises(pu.InstrumentError) as failed:
        pu.load_source(oh.PIPELINE, settings={"repos": good(tmp_path), **settings})
    assert failed.value.during == "describe"


# --- CS2.9: the refusals of the registry, by every source ------------------------------------------------------

Defect = Callable[[list[dict[str, Any]]], None]


def _set(path: list[Any], value: Any) -> Defect:
    def apply(repos: list[dict[str, Any]]) -> None:
        target: Any = repos
        for step in path[:-1]:
            target = target[step]
        target[path[-1]] = value

    return apply


def _drop(path: list[Any]) -> Defect:
    def apply(repos: list[dict[str, Any]]) -> None:
        target: Any = repos
        for step in path[:-1]:
            target = target[step]
        del target[path[-1]]

    return apply


def _add(path: list[Any], value: Any) -> Defect:
    def apply(repos: list[dict[str, Any]]) -> None:
        target: Any = repos
        for step in path:
            target = target[step]
        target.append(value)

    return apply


BAD_PATH = f"/srv/{PATH_MARK}/secret"
#: name -> (the defect, the repo whose name the refusal must hold, or None when no name can be asked for)
REGISTRY_DEFECTS: dict[str, tuple[Defect, str | None]] = {
    "two-repos-with-one-name": (_set([1, "name"], "alpha"), "alpha"),
    "a-service-named-in-two-repos": (_set([1, "services", 0, "service"], "alpha-api"), None),
    "a-service-named-twice-in-one-repo": (
        _add([0, "services"], svc("alpha-api", ["elsewhere"])),
        "alpha",
    ),
    "two-watches-with-one-environment": (
        _set([0, "watch", 1, "environment"], "production"),
        "alpha",
    ),
    "a-ref-that-is-a-branch-name": (_set([0, "watch", 0, "ref"], "main"), "alpha"),
    "a-ref-that-is-a-remote-branch-name": (_set([0, "watch", 0, "ref"], "origin/main"), "alpha"),
    "a-ref-that-does-not-begin-refs": (_set([0, "watch", 0, "ref"], "heads/refs/main"), "alpha"),
    "a-ref-that-begins-with-a-dash": (_set([0, "watch", 0, "ref"], "--upload-pack=touch"), "alpha"),
    "a-service-path-that-is-absolute": (_set([0, "services", 0, "paths"], [BAD_PATH]), "alpha"),
    "a-service-path-with-a-dot-dot-part": (
        _set([0, "services", 0, "paths"], [f"services/../{PATH_MARK}"]),
        "alpha",
    ),
    "a-service-path-that-is-empty": (
        _set([0, "services", 0, "paths"], ["services/api", ""]),
        "alpha",
    ),
    "a-declared-file-that-is-absolute": (_set([0, "declared", 0, "files"], [BAD_PATH]), "alpha"),
    "a-declared-file-with-a-dot-dot-part": (
        _set([0, "declared", 0, "files"], [f"../{PATH_MARK}/system.md"]),
        "alpha",
    ),
    "a-declared-file-that-is-empty": (_set([0, "declared", 0, "files"], [""]), "alpha"),
    "no-fetch": (_drop([1, "fetch"]), "beta"),
    "no-deploys": (_drop([1, "services", 0, "deploys"]), "beta"),
    "a-repo-name-that-is-not-an-identifier": (_set([1, "name"], "beta service"), None),
    "a-service-name-that-is-not-an-identifier": (
        _set([1, "services", 0, "service"], "beta api"),
        "beta",
    ),
    "an-environment-that-is-not-an-identifier": (
        _set([1, "watch", 0, "environment"], "pro duction"),
        "beta",
    ),
}
UNLISTED_KEYS: dict[str, tuple[Defect, str]] = {
    "in-a-repo": (_set([0, "branch"], "main"), "branch"),
    "in-a-watch": (_set([0, "watch", 0, "remote"], "origin"), "remote"),
    "in-a-service": (_set([0, "services", 0, "dockerfile"], "Dockerfile"), "dockerfile"),
    "in-a-declared-entry": (_set([0, "declared", 0, "encoding"], "utf-8"), "encoding"),
}


def refused_text(which: str, repos: list[dict[str, Any]], tmp_path: Path, **more: Any) -> str:
    """The one line a source gives when it refuses to be built, checked for what it must never hold."""
    with pytest.raises(ValueError) as refused:
        build(which, repos, **more)
    text = str(refused.value)
    assert h.one_line(text)
    assert PATH_MARK not in text and str(tmp_path) not in text, (
        "a refusal names a repo by name and holds no path"
    )
    spec, settings = SOURCES[which]
    with pytest.raises(pu.InstrumentError) as failed:
        pu.load_source(spec, settings={"repos": repos, **settings, **more})
    assert failed.value.during == "describe" and PATH_MARK not in oh.raised_text(failed.value)
    return text


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_09_the_good_registry_builds(which: str, tmp_path: Path) -> None:
    # The control for every refusal below: with nothing wrong, each source is built.
    assert build(which, good(tmp_path)).describe().pins is True


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize("defect", sorted(REGISTRY_DEFECTS))
def test_cs2_09_every_refusal_of_the_registry_is_raised_when_the_source_is_built(
    defect: str, which: str, tmp_path: Path
) -> None:
    repos = good(tmp_path)
    apply, named = REGISTRY_DEFECTS[defect]
    apply(repos)
    text = refused_text(which, repos, tmp_path)
    if named is not None:
        assert named in text, "the refusal names the repo by its name"


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize("where", sorted(UNLISTED_KEYS))
def test_cs2_09_an_unlisted_key_is_refused_naming_the_key(
    where: str, which: str, tmp_path: Path
) -> None:
    repos = good(tmp_path)
    apply, key = UNLISTED_KEYS[where]
    apply(repos)
    assert key in refused_text(which, repos, tmp_path)


@pytest.mark.parametrize("which", sorted(SOURCES))
@pytest.mark.parametrize("key", ["colour", "token_env", "lookback_s", "settle", "path"])
def test_cs2_09_a_setting_the_source_does_not_take_is_refused_naming_it(
    key: str, which: str, tmp_path: Path
) -> None:
    with pytest.raises((TypeError, ValueError)) as refused:
        build(which, good(tmp_path), **{key: "x"})
    assert key in str(refused.value) and PATH_MARK not in str(refused.value)


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_09_repos_has_no_default(which: str) -> None:
    spec, settings = SOURCES[which]
    with pytest.raises((TypeError, ValueError)):
        oh.source_class(spec)(**settings)
    with pytest.raises(TypeError):
        oh.source_class(spec)([], **settings)  # settings are keywords, never positional


@pytest.mark.parametrize("which", sorted(SOURCES))
def test_cs2_09_two_services_whose_paths_overlap_are_allowed(which: str, tmp_path: Path) -> None:
    repos = good(tmp_path)
    repos[0]["services"] = [
        svc("alpha-api", ["services"]),
        svc("alpha-worker", ["services/worker"]),
        svc("alpha-all", []),
    ]
    assert build(which, repos).describe().pins is True


# --- CS2.9: the refusals of a declared entry, by the setup source --------------------------------------------------

DECLARED_DEFECTS: dict[str, tuple[Defect, str | None]] = {
    "no-read": (_drop([0, "declared", 0, "read"]), "alpha"),
    "a-declared-service-that-is-not-an-identifier": (
        _set([1, "declared", 0, "service"], "beta config"),
        "beta",
    ),
    "a-kind-that-is-a-deploy": (_set([0, "declared", 0, "kind"], "code_deploy"), "alpha"),
    "a-kind-that-is-a-flag": (_set([0, "declared", 0, "kind"], "flag"), "alpha"),
    "a-kind-that-is-a-model": (_set([0, "declared", 0, "kind"], "model"), "alpha"),
    "a-kind-nobody-knows": (_set([0, "declared", 0, "kind"], "embedding"), "alpha"),
    "a-key-with-read-hash": (
        _set(
            [0, "declared", 0],
            decl("alpha-prompt", "config", ["config/app.json"], read="hash", key="a.b"),
        ),
        "alpha",
    ),
    "a-key-with-two-files": (
        _set(
            [0, "declared", 1],
            decl("alpha-index", "index", ["a.json", "b.json"], read="id", key="a.b"),
        ),
        "alpha",
    ),
    "a-key-with-a-file-that-is-neither-json-nor-toml": (
        _set(
            [0, "declared", 1],
            decl("alpha-index", "index", ["index/build.yaml"], read="id", key="a.b"),
        ),
        "alpha",
    ),
    "a-node-declared-twice-in-one-repo": (
        _add([0, "declared"], decl("alpha-prompt", "prompt", ["prompts/other.md"])),
        "alpha",
    ),
    "a-node-declared-in-two-repos": (
        _add([1, "declared"], decl("alpha-prompt", "prompt", ["prompts/system.md"])),
        None,
    ),
}


@pytest.mark.parametrize("defect", sorted(DECLARED_DEFECTS))
def test_cs2_09_every_refusal_of_a_declared_entry_is_raised_when_the_setup_source_is_built(
    defect: str, tmp_path: Path
) -> None:
    repos = good(tmp_path)
    apply, named = DECLARED_DEFECTS[defect]
    apply(repos)
    text = refused_text("setup", repos, tmp_path)
    if named is not None:
        assert named in text


def test_cs2_09_a_refusal_changes_nothing_it_was_given(tmp_path: Path) -> None:
    repos = good(tmp_path)
    REGISTRY_DEFECTS["no-fetch"][0](repos)
    before = copy.deepcopy(repos)
    for which in sorted(SOURCES):
        with pytest.raises(ValueError):
            build(which, repos)
    assert repos == before


# --- CS2.11: the environment -----------------------------------------------------------------------------


class _NoEnvironment:
    """Stands where `os.environ` was. Any use of it at all fails the test."""

    def _refuse(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the source read the environment")

    __getitem__ = __setitem__ = __delitem__ = __contains__ = __iter__ = __len__ = _refuse
    get = keys = values = items = pop = setdefault = update = copy = _refuse

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the source read the environment ({name})")


def test_cs2_11_building_and_describing_every_source_reads_no_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repos = good(tmp_path)
    oh.G()  # imported before the environment is put out of reach: this is about the sources
    oh.SU()

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the source read the environment")

    built = []
    with monkeypatch.context() as patched:
        patched.setattr(os, "environ", _NoEnvironment())
        patched.setattr(os, "environb", _NoEnvironment(), raising=False)
        patched.setattr(os, "getenv", refuse)
        patched.setattr(os, "getenvb", refuse, raising=False)
        for spec, settings in (
            (oh.BRANCH, {}),
            (oh.PIPELINE, {"secret_env": SECRET_ENV, "spool": str(tmp_path / "spool")}),
            (oh.SETUP_SOURCE, {"hash_key_env": HASH_KEY_ENV}),
        ):
            loaded = pu.load_source(spec, settings={"repos": repos, **settings})
            assert loaded.source.describe() == loaded.info
            built.append(loaded.info.name)
    assert built == ["git", "pipeline", "setup"]


def test_cs2_11_the_push_secret_is_read_at_the_moment_of_use_and_never_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.plain(tmp_path)
    monkeypatch.delenv(SECRET_ENV, raising=False)
    loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV)  # built with the variable unset
    body = body_of(line(case.ids["c1"], 5))
    monkeypatch.setenv(SECRET_ENV, SECRET)
    assert len(oh.received(loaded, body)) == 1
    monkeypatch.setenv(SECRET_ENV, "rotated-secret")
    oh.assert_rejected(pu.run_receive(loaded, headers=signed(body), body=body))
    assert len(oh.received(loaded, body, signed(body, "rotated-secret"))) == 1
    monkeypatch.delenv(SECRET_ENV)
    got = pu.run_receive(loaded, headers=signed(body, "rotated-secret"), body=body)
    assert got.error is not None and got.changes == ()


def test_cs2_11_no_variable_the_settings_do_not_name_is_read_for_the_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.plain(tmp_path)
    loaded = oh.pipeline(case.registry, secret_env=SECRET_ENV)
    body = body_of(line(case.ids["c1"], 5))
    for decoy in (
        "POISSON_SECRET",
        "POISSON_GRAPH_SECRET",
        "POISSON_SIGNING_SECRET",
        "SECRET",
        "WEBHOOK_SECRET",
        "secret_env",
    ):
        monkeypatch.setenv(decoy, SECRET)
    got = pu.run_receive(loaded, headers=signed(body), body=body)
    assert got.error is not None and got.changes == (), (
        "the named variable is unset; no other was read in its place"
    )


def test_cs2_11_the_hash_key_is_read_at_the_moment_of_use_and_only_from_the_variable_named(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    keyed = oh.setup(case.registry, hash_key_env=HASH_KEY_ENV)  # built with the variable unset
    plain = oh.setup(case.registry)
    for decoy in ("POISSON_HASH_KEY", "POISSON_GRAPH_HASH_KEY", "HASH_KEY", "hash_key_env"):
        monkeypatch.setenv(decoy, "a-decoy")
    oh.assert_failed(oh.intake(keyed))
    unkeyed = oh.rows(oh.polled(plain))
    assert case.setup is not None and unkeyed == oh.ref.ordered(case.setup)
    monkeypatch.setenv(HASH_KEY_ENV, "first")
    first = [c.after for c in oh.polled(keyed, at(1), at(2))]
    monkeypatch.setenv(HASH_KEY_ENV, "second")
    second = [c.after for c in oh.polled(keyed, at(1), at(2))]
    assert len(first) == len(second) == 1 and first != second
    assert oh.rows(oh.polled(plain)) == unkeyed, (
        "a source with no key named is untouched by the variable"
    )
