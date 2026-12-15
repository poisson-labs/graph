"""Loading and describing a source (CS1.15 to CS1.18 and CS1.20).

CS1.19, which needs a fresh interpreter, is in tests/test_cs1_imports.py.
"""

from __future__ import annotations

import os
import types
from typing import Any

import pytest

import poisson_graph as pu
from tests import helpers as h
from tests.outside import sources as outside

GOOD = {
    "name": "acme",
    "kinds": frozenset({"code_deploy", "flag"}),
    "modes": frozenset({"poll", "push"}),
    "precision": "minute",
    "pins": True,
    "judges": True,
}


def info(**changed: Any) -> Any:
    return pu.SourceInfo(**{**GOOD, **changed})


# --- CS1.15 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param("tests.outside.sources.Fake", id="no-colon"),
        pytest.param("", id="empty"),
        pytest.param(":Fake", id="no-module"),
        pytest.param("tests.outside.sources:", id="no-name"),
        pytest.param("tests.outside.sources:Fake:extra", id="two-colons"),
        pytest.param("git", id="a-short-name-the-core-does-not-keep"),
        pytest.param("no_such_module_for_cs1:Source", id="module-not-installed"),
        pytest.param("tests.outside.no_such_file:Source", id="module-not-there"),
        pytest.param("tests.outside.broken:Source", id="module-that-fails-to-import"),
        pytest.param("tests.outside.sources:NoSuchName", id="name-not-in-module"),
        pytest.param("tests.outside.sources:Shelf.Missing", id="dotted-name-not-there"),
        pytest.param("tests.outside.sources:NOT_A_SOURCE", id="a-number"),
        pytest.param("tests.outside.sources:NoDescribe", id="a-class-with-no-describe"),
    ],
)
def test_cs1_15_what_cannot_be_found_is_refused_naming_the_import_path(spec: str) -> None:
    with pytest.raises(pu.UnknownSource) as refused:
        pu.load_source(spec)
    assert isinstance(refused.value, pu.ChangeError)
    assert h.one_line(str(refused.value))
    if spec:
        assert spec in str(refused.value)


@pytest.mark.parametrize("spec", [None, 7, b"tests.outside.sources:Fake"])
def test_cs1_15_an_import_path_that_is_not_text_is_refused(spec: Any) -> None:
    with pytest.raises(pu.UnknownSource):
        pu.load_source(spec)


def test_cs1_15_a_class_is_built_and_its_describe_answer_is_held() -> None:
    loaded = h.load("Fake", **GOOD)
    assert isinstance(loaded, pu.LoadedSource)
    assert isinstance(loaded.source, outside.Fake)
    assert loaded.info == info()


def test_cs1_15_a_dotted_name_is_followed() -> None:
    loaded = pu.load_source("tests.outside.sources:Shelf.Inner")
    assert isinstance(loaded.source, outside.Shelf.Inner)


def test_cs1_15_an_object_with_a_describe_is_used_as_it_is() -> None:
    loaded = pu.load_source("tests.outside.sources:READY")
    assert loaded.source is outside.READY
    assert loaded.info.name == "lean"


def test_cs1_15_no_poll_or_receive_happens_at_load_or_at_a_refusal() -> None:
    calls: list[Any] = []
    h.load("Fake", calls=calls)
    assert [name for name, _ in calls] == ["describe"]

    refused_calls: list[Any] = []
    with pytest.raises(pu.InstrumentError):
        h.load("Fake", calls=refused_calls, info=lambda: {"name": "acme"})
    assert h.called(refused_calls, "poll") == 0
    assert h.called(refused_calls, "receive") == 0
    assert h.called(refused_calls, "pin") == 0
    assert h.called(refused_calls, "evidence") == 0


# --- CS1.16 -------------------------------------------------------------------------------


def test_cs1_16_describe_is_called_exactly_once_per_load() -> None:
    first: list[Any] = []
    second: list[Any] = []
    h.load("Fake", calls=first)
    h.load("Fake", calls=second)
    assert h.called(first, "describe") == 1
    assert h.called(second, "describe") == 1


def test_cs1_16_no_run_function_calls_describe() -> None:
    calls: list[Any] = []
    c = h.change(pinnable=h.BOTH)
    loaded = h.load(
        "Fake",
        calls=calls,
        poll=[c],
        receive=[c],
        pin=lambda *, change, side: pu.Pin(side=side, kind="commit", ref="c1"),
        evidence=pu.Evidence(word="Stable", detail={}),
    )
    assert h.run_poll(loaded).changes == (c,)
    assert h.run_receive(loaded).changes == (c,)
    assert h.run_pin(loaded, change=c, side="after") == pu.Pin(
        side="after", kind="commit", ref="c1"
    )
    assert h.run_evidence(loaded, change=c) == pu.Evidence(word="Stable", detail={})
    pu.join([c])
    assert [name for name, _ in calls] == ["describe", "poll", "receive", "pin", "evidence"]


# --- CS1.17 -------------------------------------------------------------------------------

BAD_ANSWERS = {
    "a-dict": lambda: dict(GOOD),
    "none": lambda: None,
    "a-look-alike-that-is-not-a-source-info": lambda: types.SimpleNamespace(**GOOD),
    "the-class-itself": lambda: pu.SourceInfo,
    "name-with-a-space": lambda: info(name="acme deploys"),
    "name-empty": lambda: info(name=""),
    "name-too-long": lambda: info(name="a" * 201),
    "name-not-text": lambda: info(name=None),
    "kinds-empty": lambda: info(kinds=frozenset()),
    "kinds-with-a-stranger": lambda: info(kinds=frozenset({"code_deploy", "rollout"})),
    "kinds-all-strangers": lambda: info(kinds=frozenset({"deploy"})),
    "modes-empty": lambda: info(modes=frozenset()),
    "modes-with-a-stranger": lambda: info(modes=frozenset({"poll", "stream"})),
    "precision-unknown": lambda: info(precision="second"),
    "precision-none": lambda: info(precision=None),
    "pins-not-a-bool": lambda: info(pins="yes"),
    "pins-a-number": lambda: info(pins=1),
    "pins-none": lambda: info(pins=None),
    "judges-not-a-bool": lambda: info(judges="no"),
    "judges-a-number": lambda: info(judges=0),
}


@pytest.mark.parametrize("answer", sorted(BAD_ANSWERS))
def test_cs1_17_a_wrong_describe_answer_is_an_instrument_error_during_describe(answer: str) -> None:
    # The answer is built inside describe(), so it does not matter whether `SourceInfo` refuses
    # the value when it is built or `load_source` refuses it when it is returned.
    calls: list[Any] = []
    with pytest.raises(pu.InstrumentError) as refused:
        h.load("Fake", calls=calls, info=BAD_ANSWERS[answer])
    assert refused.value.during == "describe"
    assert isinstance(refused.value, pu.ChangeError)
    assert h.one_line(str(refused.value))
    assert [name for name, _ in calls] == ["describe"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "acme deploys"),
        ("kinds", frozenset({"rollout"})),
        ("modes", frozenset()),
        ("precision", "second"),
        ("pins", 1),
        ("judges", None),
    ],
)
def test_cs1_17_a_source_info_made_wrong_after_it_was_built_is_refused_at_load(
    field: str, value: Any
) -> None:
    # A `SourceInfo` is checked when it is built. One changed afterwards, behind its back, is
    # still a `SourceInfo`, so only the check `load_source` makes on what describe() returned
    # can refuse it.
    answer = info()
    object.__setattr__(answer, field, value)
    calls: list[Any] = []
    with pytest.raises(pu.InstrumentError) as refused:
        h.load("Fake", calls=calls, info=lambda: answer)
    assert refused.value.during == "describe"
    assert field in str(refused.value)
    assert h.one_line(str(refused.value))
    h.assert_absent(["acme deploys", "rollout", "second"], refused.value, str(refused.value))
    assert [name for name, _ in calls] == ["describe"]


def test_cs1_17_a_describe_that_raises_is_an_instrument_error_during_describe() -> None:
    with pytest.raises(pu.InstrumentError) as refused:
        pu.load_source("tests.outside.sources:DescribeRaises")
    assert refused.value.during == "describe"


@pytest.mark.parametrize(
    ("name", "settings"),
    [("ConstructorRaises", None), ("NeedsASetting", None), ("NeedsASetting", {"projct": "p-17"})],
)
def test_cs1_17_a_source_that_cannot_be_built_is_an_instrument_error_during_describe(
    name: str, settings: Any
) -> None:
    # The class was found, so this is not an unknown source; it misbehaved
    # at load, before it could describe itself.
    with pytest.raises(pu.InstrumentError) as refused:
        pu.load_source(f"tests.outside.sources:{name}", settings=settings)
    assert refused.value.during == "describe"
    assert not isinstance(refused.value, pu.UnknownSource)
    assert h.one_line(str(refused.value))


def test_cs1_17_the_same_class_given_its_setting_loads() -> None:
    loaded = pu.load_source("tests.outside.sources:NeedsASetting", settings={"project": "p-17"})
    assert loaded.source.project == "p-17"


def test_cs1_17_a_source_info_must_say_its_precision() -> None:
    fields = {k: v for k, v in GOOD.items() if k != "precision"}
    with pytest.raises(h.bad_call()):
        pu.SourceInfo(**fields)


def test_cs1_17_a_source_info_must_say_whether_it_pins() -> None:
    fields = {k: v for k, v in GOOD.items() if k != "pins"}
    with pytest.raises(h.bad_call()):
        pu.SourceInfo(**fields)


def test_cs1_17_a_right_answer_is_held_as_given() -> None:
    held = h.load("Fake", **GOOD).info
    assert isinstance(held, pu.SourceInfo)
    assert (held.name, held.kinds, held.modes) == ("acme", GOOD["kinds"], GOOD["modes"])
    assert (held.precision, held.pins, held.judges) == ("minute", True, True)
    assert isinstance(held.kinds, frozenset)
    assert isinstance(held.modes, frozenset)


@pytest.mark.parametrize("modes", [{"poll"}, {"push"}, {"poll", "push"}])
@pytest.mark.parametrize("precision", ["exact", "minute", "approximate"])
def test_cs1_17_every_documented_mode_and_precision_loads(modes: set[str], precision: str) -> None:
    held = h.load("Fake", modes=modes, precision=precision).info
    assert (held.modes, held.precision) == (frozenset(modes), precision)


# --- CS1.18 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "SaysPollHasNone",
        "SaysPushHasNone",
        "SaysPinsHasNone",
        "SaysJudgesHasNone",
        "PollIsNotCallable",
    ],
)
def test_cs1_18_a_declared_mode_or_capability_with_no_method_is_an_instrument_error_at_load(
    name: str,
) -> None:
    with pytest.raises(pu.InstrumentError) as refused:
        pu.load_source(f"tests.outside.sources:{name}")
    assert h.one_line(str(refused.value))


def _made_wrong() -> Any:
    answer = info()
    object.__setattr__(answer, "name", "acme deploys")
    return answer


@pytest.mark.parametrize(
    ("name", "settings"),
    [
        pytest.param("ConstructorRaises", {}, id="cannot-be-built"),
        pytest.param("DescribeRaises", {}, id="describe-raises"),
        pytest.param(
            "Fake", {"info": lambda: {"name": "acme"}}, id="describe-returns-no-source-info"
        ),
        pytest.param("Fake", {"info": lambda: _made_wrong()}, id="describes-itself-wrongly"),
        pytest.param("SaysPollHasNone", {}, id="declared-method-missing"),
    ],
)
def test_cs1_18_every_instrument_error_at_load_carries_the_import_path_as_its_source(
    name: str, settings: Any
) -> None:
    path = f"tests.outside.sources:{name}"
    with pytest.raises(pu.InstrumentError) as refused:
        pu.load_source(path, settings=settings)
    assert (refused.value.source, refused.value.during) == (path, "describe")


def test_cs1_18_a_source_needs_only_the_methods_it_declares() -> None:
    poll_only = pu.load_source("tests.outside.sources:PollOnly")
    assert not hasattr(poll_only.source, "receive")
    assert not hasattr(poll_only.source, "pin")
    assert not hasattr(poll_only.source, "evidence")
    assert h.run_poll(poll_only).error is None

    push_only = pu.load_source("tests.outside.sources:PushOnly")
    assert not hasattr(push_only.source, "poll")
    assert h.run_receive(push_only).error is None


# --- CS1.20 -------------------------------------------------------------------------------


def test_cs1_20_each_setting_is_passed_as_a_keyword_and_nothing_else() -> None:
    settings = {"token_env": "ACME_TOKEN", "project": "p-17", "page_size": 50}
    loaded = pu.load_source("tests.outside.sources:KeepsSettings", settings=settings)
    assert loaded.source.args == ()
    assert loaded.source.kwargs == settings
    assert settings == {"token_env": "ACME_TOKEN", "project": "p-17", "page_size": 50}


@pytest.mark.parametrize("settings", [None, {}])
def test_cs1_20_no_settings_builds_the_class_with_no_argument(settings: Any) -> None:
    loaded = pu.load_source("tests.outside.sources:KeepsSettings", settings=settings)
    assert loaded.source.args == ()
    assert loaded.source.kwargs == {}


def test_cs1_20_no_settings_is_the_default() -> None:
    loaded = pu.load_source("tests.outside.sources:KeepsSettings")
    assert (loaded.source.args, loaded.source.kwargs) == ((), {})


class _NoEnvironment:
    """Stands where `os.environ` was. Any use of it at all fails the test."""

    def _refuse(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the core read the environment")

    __getitem__ = __setitem__ = __delitem__ = __contains__ = __iter__ = __len__ = _refuse
    get = keys = values = items = pop = setdefault = update = copy = _refuse

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the core read the environment ({name})")


def test_cs1_20_every_core_function_works_with_the_environment_out_of_reach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    evidence = pu.Evidence(word="Stable", detail={"checks": 3})
    c = h.change(pinnable=h.BOTH, evidence=evidence)
    other = h.change(source="git", id="p1", before=None)
    body = b"deploy:e1"

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the core read the environment")

    with monkeypatch.context() as patched:
        patched.setattr(os, "environ", _NoEnvironment())
        patched.setattr(os, "environb", _NoEnvironment(), raising=False)
        patched.setattr(os, "getenv", refuse)
        patched.setattr(os, "getenvb", refuse, raising=False)
        patched.setattr(os, "putenv", refuse)
        patched.setattr(os, "unsetenv", refuse)

        loaded = h.load(
            "Fake",
            poll=[c],
            receive=[c],
            pin=lambda *, change, side: pu.Pin(side=side, kind="image", ref="r1"),
            evidence=evidence,
        )
        polled = h.run_poll(loaded)
        pushed = h.run_receive(loaded, headers={"X-Sig": "abc"}, body=body)
        pin = h.run_pin(loaded, change=c, side="before")
        judged = h.run_evidence(loaded, change=c)
        joined = pu.join([*polled.changes, *pushed.changes, other])
        text = pu.to_json(joined.changes[0])
        read = pu.from_json(text)
        shown = pu.to_json(pu.public(read))

    assert polled.changes == (c,)
    assert pushed.changes == (c,)
    assert pin == pu.Pin(side="before", kind="image", ref="r1")
    assert judged == evidence
    assert len(joined.changes) == 1
    assert joined.changes[0].sources == ("acme", "git")
    assert read == joined.changes[0]
    assert "checks" not in shown
