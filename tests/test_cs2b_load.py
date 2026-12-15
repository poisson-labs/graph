"""Loading, settings and the public surface of the GitHub and trace sources: CS2.8, CS2.9, CS2.11,
CS2.44 and CS2.45 for the GitHub source and the trace source and its detector.

The registry is checked whole by the GitHub source too: every defect of the registry is refused by it, as
by the branch, pipeline and setup sources.

The GitHub source is shown its
deployments at dates counted from the day the suite runs, through `own2c_moved`, and what it
returns is moved back before it is compared.
"""

from __future__ import annotations

import inspect
import os
import types
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests import own2_cases as cases2
from tests import own2_github as gh
from tests import own2_helpers as o2
from tests import own2c_moved as mv
from tests import own_helpers as oh
from tests.own_helpers import svc
from tests.test_cs2_load import PATH_MARK, REGISTRY_DEFECTS, UNLISTED_KEYS, _NoEnvironment, good


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)
    monkeypatch.delenv(gh.TOKEN_ENV, raising=False)


def info(name: str, kinds: set[str], precision: str) -> Any:
    return pu.SourceInfo(
        name=name,
        kinds=frozenset(kinds),
        modes=frozenset({"poll"}),
        precision=precision,
        pins=True,
        judges=False,
    )


def with_github(tmp_path: Path) -> list[dict[str, Any]]:
    """The good registry of `test_cs2_load`, with `github` keys and GitHub environments added."""
    repos = good(tmp_path)
    repos[0]["github"] = "acme/alpha"
    repos[0]["services"][0]["github_environments"] = {
        "production": "production",
        "prod-eu": "production",
    }
    repos[0]["services"][1]["github_environments"] = {"staging": "staging"}
    return repos


def build_github(repos: list[dict[str, Any]], **more: Any) -> Any:
    settings = {"token_env": gh.TOKEN_ENV, "lookback_s": 3600, **more}
    return o2_class(o2.GITHUB)(repos=repos, **settings)


TRACE_SETTINGS: dict[str, Any] = {
    "observations": [],
    "settle": 2,
    "environment_when_missing": None,
    "only": "all",
}


def build_trace(**more: Any) -> Any:
    return o2_class(o2.TRACE)(**{**TRACE_SETTINGS, **more})


def o2_class(spec: str) -> Any:
    return oh.source_class(spec)


# --- CS2.8 ------------------------------------------------------------------------------------------------


def test_cs2_08_the_github_source_is_loaded_by_its_import_path_and_says_what_is_documented(
    tmp_path: Path,
) -> None:
    for settings in (
        {},
        {"api": "https://github.example.invalid/api/v3"},
        {"lookback_s": 0},
        {"lookback_s": 900.5},
    ):
        loaded = pu.load_source(
            "poisson_graph.git:GitHubSource",
            settings={
                "repos": with_github(tmp_path),
                "token_env": gh.TOKEN_ENV,
                "lookback_s": 3600,
                **settings,
            },
        )
        assert loaded.info == info("github", {"code_deploy"}, "exact")
        assert loaded.source.describe() == loaded.info
        assert type(loaded.source) is oh.G().GitHubSource


def test_cs2_08_the_trace_source_is_loaded_by_its_import_path_and_says_what_is_documented() -> None:
    for settings in (
        {},
        {"names": {"pricing-svc": "pricing"}},
        {"only": ["pricing", "gpt-4o"]},
        {"settle": 1, "environment_when_missing": "production"},
    ):
        loaded = pu.load_source(
            "poisson_graph.otel:TraceSource", settings={**TRACE_SETTINGS, **settings}
        )
        assert loaded.info == info("otel", {"code_deploy", "model"}, "approximate")
        assert loaded.source.describe() == loaded.info
        assert type(loaded.source) is o2.OT().TraceSource


def test_cs2_08_the_github_and_trace_infos_are_the_ones_held_in_the_fixture(tmp_path: Path) -> None:
    for loaded in (o2.github(with_github(tmp_path)), o2.trace_source()):
        held = oh.SURFACE["infos"][loaded.info.name]
        assert (
            sorted(loaded.info.kinds) == held["kinds"]
            and sorted(loaded.info.modes) == held["modes"]
        )
        assert loaded.info.precision == held["precision"] and (
            loaded.info.pins,
            loaded.info.judges,
        ) == (held["pins"], held["judges"])


# --- CS2.9: the GitHub source -------------------------------------------------------------------------------


def refused_text(repos: list[dict[str, Any]], tmp_path: Path, **more: Any) -> str:
    with pytest.raises(ValueError) as refused:
        build_github(repos, **more)
    text = str(refused.value)
    assert h.one_line(text)
    assert PATH_MARK not in text and str(tmp_path) not in text, (
        "a refusal names a repo by name and holds no path"
    )
    with pytest.raises(pu.InstrumentError) as failed:
        pu.load_source(
            o2.GITHUB,
            settings={"repos": repos, "token_env": gh.TOKEN_ENV, "lookback_s": 3600, **more},
        )
    assert failed.value.during == "describe" and PATH_MARK not in oh.raised_text(failed.value)
    return text


def test_cs2_09_the_good_registry_builds_the_github_source(tmp_path: Path) -> None:
    assert build_github(with_github(tmp_path)).describe().pins is True
    assert build_github(good(tmp_path)).describe().pins is True, (
        "a registry with no `github` key at all builds too"
    )


@pytest.mark.parametrize("defect", sorted(REGISTRY_DEFECTS))
def test_cs2_09_every_refusal_of_the_registry_is_raised_when_the_github_source_is_built(
    defect: str, tmp_path: Path
) -> None:
    repos = with_github(tmp_path)
    apply, named = REGISTRY_DEFECTS[defect]
    apply(repos)
    text = refused_text(repos, tmp_path)
    if named is not None:
        assert named in text


@pytest.mark.parametrize("where", sorted(UNLISTED_KEYS))
def test_cs2_09_an_unlisted_key_is_refused_by_the_github_source_naming_the_key(
    where: str, tmp_path: Path
) -> None:
    repos = with_github(tmp_path)
    apply, key = UNLISTED_KEYS[where]
    apply(repos)
    assert key in refused_text(repos, tmp_path)


GITHUB_DEFECTS = {
    "a-slug-with-no-owner": ("github", "alpha"),
    "a-slug-with-three-parts": ("github", "acme/alpha/beta"),
    "a-slug-that-begins-with-a-slash": ("github", "/alpha"),
    "a-slug-that-ends-with-a-slash": ("github", "acme/"),
    "an-empty-slug": ("github", ""),
    "a-slug-with-a-space": ("github", "acme corp/alpha"),
    "a-slug-with-a-dot-dot-part": ("github", "acme/.."),
    "a-slug-that-is-not-text": ("github", 7),
    "github-environments-that-are-not-a-mapping": ("environments", ["production"]),
    "a-github-environment-mapped-to-a-name-that-is-not-an-identifier": (
        "environments",
        {"production": "pro duction"},
    ),
    "a-github-environment-mapped-to-nothing": ("environments", {"production": None}),
    "an-empty-github-environment": ("environments", {"": "production"}),
}


@pytest.mark.parametrize("defect", sorted(GITHUB_DEFECTS))
def test_cs2_09_a_github_key_that_cannot_be_read_is_refused_when_the_github_source_is_built(
    defect: str, tmp_path: Path
) -> None:
    repos = with_github(tmp_path)
    where, value = GITHUB_DEFECTS[defect]
    if where == "github":
        repos[0]["github"] = value
    else:
        repos[0]["services"][0]["github_environments"] = value
    assert "alpha" in refused_text(repos, tmp_path)


@pytest.mark.parametrize("lookback", [-1, -0.5, True, "3600", None, float("nan"), float("inf")])
def test_cs2_09_a_lookback_that_is_not_a_number_of_seconds_is_refused(
    lookback: Any, tmp_path: Path
) -> None:
    with pytest.raises((ValueError, TypeError)):
        build_github(with_github(tmp_path), lookback_s=lookback)


@pytest.mark.parametrize("missing", ["repos", "token_env", "lookback_s"])
def test_cs2_09_the_github_source_s_settings_with_no_default_are_refused_when_left_out(
    missing: str, tmp_path: Path
) -> None:
    settings = {"repos": with_github(tmp_path), "token_env": gh.TOKEN_ENV, "lookback_s": 3600}
    del settings[missing]
    with pytest.raises((TypeError, ValueError)):
        o2_class(o2.GITHUB)(**settings)
    with pytest.raises(TypeError):
        o2_class(o2.GITHUB)(settings.pop("repos", []), **settings)


@pytest.mark.parametrize("token_env", ["", 7, None])
def test_cs2_09_a_token_variable_that_is_not_a_name_is_refused(
    token_env: Any, tmp_path: Path
) -> None:
    with pytest.raises((ValueError, TypeError)):
        build_github(with_github(tmp_path), token_env=token_env)


@pytest.mark.parametrize("api", ["ftp://github.example.invalid", "github.example.invalid", "", 7])
def test_cs2_09_an_api_that_is_not_an_http_url_is_refused(api: Any, tmp_path: Path) -> None:
    with pytest.raises((ValueError, TypeError)):
        build_github(with_github(tmp_path), api=api)


@pytest.mark.parametrize("key", ["colour", "secret_env", "spool", "hash_key_env", "settle", "path"])
def test_cs2_09_a_setting_the_github_source_does_not_take_is_refused_naming_it(
    key: str, tmp_path: Path
) -> None:
    with pytest.raises((TypeError, ValueError)) as refused:
        build_github(with_github(tmp_path), **{key: "x"})
    assert key in str(refused.value) and PATH_MARK not in str(refused.value)


def test_cs2_09_two_services_of_one_repo_may_list_one_github_environment(tmp_path: Path) -> None:
    repos = with_github(tmp_path)
    repos[0]["services"][1]["github_environments"] = {"production": "production"}
    assert build_github(repos).describe().pins is True


# --- CS2.9: the trace source and the detector ----------------------------------------------------------------

TRACE_DEFECTS: dict[str, dict[str, Any]] = {
    "settle-zero": {"settle": 0},
    "settle-negative": {"settle": -1},
    "settle-a-fraction": {"settle": 1.5},
    "settle-true": {"settle": True},
    "settle-text": {"settle": "2"},
    "settle-none": {"settle": None},
    "environment-not-an-identifier": {"environment_when_missing": "pro duction"},
    "environment-empty": {"environment_when_missing": ""},
    "environment-a-number": {"environment_when_missing": 5},
    "only-a-name-that-is-not-all": {"only": "pricing"},
    "only-none": {"only": None},
    "only-a-list-of-numbers": {"only": [1]},
    "only-everything-else": {"only": "ALL"},
    "names-a-list": {"names": ["pricing"]},
    "names-to-a-name-that-is-not-an-identifier": {"names": {"pricing-svc": "pricing svc"}},
    "names-to-nothing": {"names": {"pricing-svc": None}},
}


@pytest.mark.parametrize("defect", sorted(TRACE_DEFECTS))
def test_cs2_09_every_refusal_of_the_trace_settings_is_raised_when_the_trace_source_is_built_and_by_detect(
    defect: str,
) -> None:
    wrong = TRACE_DEFECTS[defect]
    with pytest.raises((ValueError, TypeError)) as refused:
        build_trace(**wrong)
    assert h.one_line(str(refused.value))
    with pytest.raises(pu.InstrumentError):
        pu.load_source(o2.TRACE, settings={**TRACE_SETTINGS, **wrong})
    settings = {k: v for k, v in {**TRACE_SETTINGS, **wrong}.items() if k != "observations"}
    with pytest.raises((ValueError, TypeError)):
        o2.OT().detect([], **settings)


@pytest.mark.parametrize("missing", ["observations", "settle", "environment_when_missing", "only"])
def test_cs2_09_the_trace_settings_with_no_default_are_refused_when_left_out(missing: str) -> None:
    settings = dict(TRACE_SETTINGS)
    del settings[missing]
    with pytest.raises((TypeError, ValueError)):
        o2_class(o2.TRACE)(**settings)
    if missing != "observations":
        del settings["observations"]
        with pytest.raises((TypeError, ValueError)):
            o2.OT().detect([], **settings)


@pytest.mark.parametrize("key", ["colour", "repos", "token_env", "lookback_s", "spool"])
def test_cs2_09_a_setting_the_trace_source_does_not_take_is_refused_naming_it(key: str) -> None:
    with pytest.raises((TypeError, ValueError)) as refused:
        build_trace(**{key: "x"})
    assert key in str(refused.value)


def test_cs2_09_the_trace_settings_that_are_taken() -> None:
    for more in (
        {"settle": 1},
        {"settle": 40},
        {"environment_when_missing": "production"},
        {"only": []},
        {"only": ("pricing", "gpt-4o")},
        {"names": {}},
        {"names": {"a": "b"}},
        {"names": None},
    ):
        assert build_trace(**more).describe().name == "otel"
        settings = {k: v for k, v in {**TRACE_SETTINGS, **more}.items() if k != "observations"}
        assert o2.OT().detect([], **settings).changes == ()


# --- CS2.11 --------------------------------------------------------------------------------------------------


def test_cs2_11_building_and_describing_the_github_and_trace_sources_reads_no_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repos = with_github(tmp_path)
    oh.G()
    o2.OT()

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the source read the environment")

    built = []
    with monkeypatch.context() as patched:
        patched.setattr(os, "environ", _NoEnvironment())
        patched.setattr(os, "environb", _NoEnvironment(), raising=False)
        patched.setattr(os, "getenv", refuse)
        patched.setattr(os, "getenvb", refuse, raising=False)
        for loaded in (
            pu.load_source(
                o2.GITHUB, settings={"repos": repos, "token_env": gh.TOKEN_ENV, "lookback_s": 60}
            ),
            pu.load_source(o2.TRACE, settings=TRACE_SETTINGS),
        ):
            assert loaded.source.describe() == loaded.info
            built.append(loaded.info.name)
        o2.OT().detect([], settle=1, environment_when_missing=None, only="all")
    assert built == ["github", "otel"]


def test_cs2_11_the_github_token_is_read_at_the_moment_of_use_and_never_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos, token="the-rotated-token") as fake:
        loaded = o2.github(case.registry, fake)  # built with the variable unset
        monkeypatch.setenv(gh.TOKEN_ENV, "the-old-token")
        oh.assert_failed(mv.intake(loaded))
        monkeypatch.setenv(gh.TOKEN_ENV, "the-rotated-token")
        assert len(mv.polled(loaded)) == 3
        monkeypatch.delenv(gh.TOKEN_ENV)
        oh.assert_failed(mv.intake(loaded))


def test_cs2_11_no_variable_the_settings_do_not_name_is_read_for_the_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases2.basic(tmp_path)
    for decoy in (
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_PAT",
        "POISSON_GITHUB_TOKEN",
        "token_env",
    ):
        monkeypatch.setenv(decoy, gh.TOKEN)
    with mv.Fake(case.repos) as fake:
        oh.assert_failed(mv.intake(o2.github(case.registry, fake)))
        assert not any(gh.TOKEN in r.authorization for r in fake.asked())


# --- CS2.44 --------------------------------------------------------------------------------------------------


def test_cs2_44_neither_source_judges_and_no_change_carries_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(gh.TOKEN_ENV, gh.TOKEN)
    case = cases2.basic(tmp_path)
    with mv.Fake(case.repos) as fake:
        by_github = o2.github(case.registry, fake)
        changes = list(mv.polled(by_github))
    trace = cases2.unversioned()
    by_trace = o2.trace_source(trace.observations, **trace.settings)
    detected = list(o2.detect(trace.observations, **trace.settings).changes)
    for loaded, made in ((by_github, changes), (by_trace, detected)):
        assert loaded.info.judges is False and loaded.source.describe().judges is False
        for change in made:
            assert all(s.evidence is None for s in change.sightings)
            assert pu.run_evidence(loaded, change=change) is None
            assert pu.public(change) == change
    assert len(changes) == 3 and len(detected) == 2


# --- CS2.45 --------------------------------------------------------------------------------------------------

DOCUMENTED_NAMES = {
    "poisson_graph.git": [
        "BranchSource",
        "GitHubSource",
        "PipelineSource",
        "SIGNATURE_HEADER",
        "main",
        "sign",
    ],
    "poisson_graph.setup": ["SetupSource", "hash_files"],
    "poisson_graph.otel": ["Detected", "Observation", "TraceSource", "detect"],
}


def public_names(module: Any) -> list[str]:
    return sorted(
        name
        for name in dir(module)
        if not name.startswith("_")
        and name != "annotations"
        and not isinstance(getattr(module, name), types.ModuleType)
    )


def test_cs2_45_the_fixture_holds_exactly_the_documented_names() -> None:
    assert {**oh.SURFACE["names"], **oh.SURFACE["otel_names"]} == DOCUMENTED_NAMES


@pytest.mark.parametrize("module", sorted(DOCUMENTED_NAMES))
def test_cs2_45_the_public_names_of_each_of_the_three_modules_are_exactly_the_documented_ones(
    module: str,
) -> None:
    loaded = {"poisson_graph.git": oh.G, "poisson_graph.setup": oh.SU, "poisson_graph.otel": o2.OT}[
        module
    ]()
    assert sorted(loaded.__all__) == DOCUMENTED_NAMES[module]
    assert public_names(loaded) == DOCUMENTED_NAMES[module]


def test_cs2_45_nothing_of_the_trace_module_is_added_to_the_core_s_own_names() -> None:
    o2.OT()
    assert sorted(pu.__all__) == sorted(h.SURFACE["names"])
    assert not any(
        name in dir(pu) for name in DOCUMENTED_NAMES["poisson_graph.otel"] + ["GitHubSource"]
    )


def test_cs2_45_the_github_source_takes_its_settings_by_keyword_only() -> None:
    parameters = inspect.signature(oh.source_class(o2.GITHUB)).parameters
    assert list(parameters) == ["repos", "token_env", "lookback_s", "api"]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
    assert all(
        parameters[name].default is inspect.Parameter.empty
        for name in ("repos", "token_env", "lookback_s")
    )
    assert parameters["api"].default == "https://api.github.com"


def test_cs2_45_the_trace_source_takes_its_settings_by_keyword_only() -> None:
    parameters = inspect.signature(oh.source_class(o2.TRACE)).parameters
    assert list(parameters) == [
        "observations",
        "settle",
        "environment_when_missing",
        "only",
        "names",
    ]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
    assert all(
        parameters[n].default is inspect.Parameter.empty
        for n in ("observations", "settle", "environment_when_missing", "only")
    )
    assert parameters["names"].default is None


def test_cs2_45_detect_takes_the_observations_and_then_its_settings_by_keyword_only() -> None:
    parameters = inspect.signature(o2.OT().detect).parameters
    assert list(parameters) == [
        "observations",
        "settle",
        "environment_when_missing",
        "only",
        "names",
    ]
    assert parameters["observations"].kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    assert all(parameters[n].kind is inspect.Parameter.KEYWORD_ONLY for n in list(parameters)[1:])
    assert parameters["names"].default is None


def test_cs2_45_observation_and_detected_have_exactly_the_documented_fields() -> None:
    otel = o2.OT()
    observation = otel.Observation(
        at=oh.at(0),
        environment=None,
        service_name=None,
        service_version=None,
        request_model=None,
        response_model=None,
    )
    for name in (
        "at",
        "environment",
        "service_name",
        "service_version",
        "request_model",
        "response_model",
    ):
        assert hasattr(observation, name)
    assert [p for p in inspect.signature(otel.Observation).parameters] == [
        "at",
        "environment",
        "service_name",
        "service_version",
        "request_model",
        "response_model",
    ]
    assert all(
        p.kind is inspect.Parameter.KEYWORD_ONLY
        for p in inspect.signature(otel.Observation).parameters.values()
    )
    result = otel.detect([], settle=1, environment_when_missing=None, only="all")
    assert (result.changes, result.unnamed, result.unversioned, result.no_environment) == (
        (),
        0,
        0,
        0,
    )
    assert {
        n for n in dir(result) if not n.startswith("_") and not callable(getattr(result, n))
    } == {"changes", "unnamed", "unversioned", "no_environment"}


def test_cs2_09_the_keys_the_github_source_reads_are_still_taken_and_ignored_by_the_other_sources(
    tmp_path: Path,
) -> None:
    repos = with_github(tmp_path)
    repos.append(
        {**good(tmp_path)[1], "name": "gamma", "services": [svc("gamma-api")], "declared": []}
    )
    for spec, settings in (
        (oh.BRANCH, {}),
        (oh.PIPELINE, {"secret_env": oh.SECRET_ENV}),
        (oh.SETUP_SOURCE, {}),
    ):
        assert pu.load_source(spec, settings={"repos": repos, **settings}).info.judges is False
