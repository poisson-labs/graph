"""A drive letter behind a dot is refused where the setup file is read.

`C:/agent` is not a relative path, and `./C:/agent` is the same path: the reader keeps every path in
one form, without its `.` parts and doubled slashes. A path is therefore relative when it is so both
as written and in the form it is kept in. Each key that holds a path is tried, with the sentence
`C:/agent` itself gets there.
"""

from __future__ import annotations

import itertools
import tomllib
from collections.abc import Callable
from typing import Any

import pytest

import poisson_graph.map as sysmap
from tests import lf1_helpers as h
from tests.public_form_helpers import T1

PLAIN = "C:/zq-agent"
#: The same path behind a dot, in each way of writing it.
BEHIND_A_DOT = [
    "./C:/zq-agent",
    "././C:/zq-agent",
    ".//C:/zq-agent",
    ".//./C://zq-agent/",
    "./c:/./zq-agent",
]
#: Paths with a colon that are no drive letter: a drive letter comes first, and is one letter.
NO_DRIVE = {
    "zq-a/C:/x": "zq-a/C:/x",
    "./zq-a/C:/x": "zq-a/C:/x",
    "./CC:/x": "CC:/x",
    "./1:/x": "1:/x",
    "./C:x": "C:x",
    "C:": "C:",
}


def _declared() -> dict[str, Any]:
    text = (h.BAD / "_good.toml").read_text(encoding="utf-8")
    depends: dict[str, Any] = tomllib.loads(text)["depends"]
    return depends


def _set(table: str, **keys: Any) -> Callable[[dict[str, Any]], None]:
    return lambda depends: depends[table].update(keys)


_VERSION = {"version_from": "setup", "read": "hash"}
#: Each key that holds a path, written into a file that loads: how, the table and key the refusal
#: names, and the refusal's words after the entry's place.
KEYS: dict[str, tuple[Callable[[str], Callable[[dict[str, Any]], None]], str, str]] = {
    "an agent's paths": (lambda p: _set("shop", paths=[p]), "shop", "paths"),
    "a service's paths": (lambda p: _set("api", paths=["zq-api", p]), "api", "paths"),
    "a job's paths": (lambda p: _set("worker", paths=[p]), "worker", "paths"),
    "a shared node's paths": (lambda p: _set("lib", paths=[p]), "lib", "paths"),
    "an agent's files": (lambda p: _set("shop", files=[p], **_VERSION), "shop", "files"),
    "a prompt's files": (lambda p: _set("greeting", files=[p], **_VERSION), "greeting", "files"),
    "a further version's files": (
        lambda p: _set("api", versions={"config": {"from": "setup", "files": [p], "read": "hash"}}),
        "api",
        "versions",
    ),
    "a table's citation": (lambda p: _set("api", cited=[f"api:{p}:1"]), "api", "cited"),
    "an edge's own citation, the table's end": (
        lambda p: _set("api", cites={"lib": {"dependent": [f"api:{p}:1"]}}),
        "api",
        "cites",
    ),
    "an edge's own citation, the other end": (
        lambda p: _set("api", cites={"lib": {"dependency": [f"api:{p}:1"]}}),
        "api",
        "cites",
    ),
}


def _file(key: str, path: str) -> str:
    depends = _declared()
    KEYS[key][0](path)(depends)
    return h.write("shop", depends, ["a"])


def _core_paths_of_every_repo(text: str) -> list[Any]:
    return [sysmap.core_paths(text, repo=repo) for repo in (None, *h.repos_named(text))]


def _built(text: str) -> Any:
    return sysmap.from_setup(
        system="shop",
        environment="production",
        depends=tomllib.loads(text)["depends"],
        scenarios=["a"],
        granted=[],
        as_of=T1,
    )


@pytest.mark.parametrize("path", BEHIND_A_DOT)
@pytest.mark.parametrize("key", KEYS)
def test_a_drive_letter_behind_a_dot_gets_the_refusal_of_the_drive_letter_alone(
    key: str, path: str
) -> None:
    (alone,) = sysmap.check_setup(_file(key, PLAIN))
    _, table, named = KEYS[key]
    assert (alone.reason, alone.table, alone.key) == ("depends", table, named)
    text = _file(key, path)
    assert sysmap.check_setup(text) == (alone,)
    assert "zq-agent" not in alone.sentence and "C:" not in alone.sentence
    with pytest.raises(sysmap.InvalidMap) as raised:
        sysmap.core_paths(text, repo=None)
    assert str(raised.value) == alone.sentence
    with pytest.raises(sysmap.InvalidMap) as raised:
        _built(text)
    assert str(raised.value) == alone.sentence


@pytest.mark.parametrize("path", NO_DRIVE)
@pytest.mark.parametrize("key", KEYS)
def test_a_colon_that_makes_no_drive_letter_is_taken(key: str, path: str) -> None:
    text = _file(key, path)
    assert sysmap.check_setup(text) == ()
    _core_paths_of_every_repo(text)
    sysmap.watched_paths(_built(text))
    if key == "an agent's paths":
        assert sysmap.core_paths(text, repo=None).paths == (NO_DRIVE[path],)


def test_no_short_path_the_reader_takes_makes_core_paths_or_watched_paths_raise() -> None:
    """Every path of up to six of these characters, as an agent's path and as its version's file."""
    taken = 0
    for length in range(1, 7):
        for characters in itertools.product("./C:", repeat=length):
            path = "".join(characters)
            text = h.write(
                "shop",
                {
                    "shop": {
                        "kind": "agent",
                        "repo": "shop",
                        "cited": ["shop:main.py:1"],
                        "paths": [path],
                        "files": [path],
                        "version_from": "setup",
                        "read": "hash",
                    }
                },
                [],
            )
            if sysmap.check_setup(text):
                continue
            taken += 1
            core = sysmap.core_paths(text, repo=None)
            assert len(core.paths) == 1, path
            assert sysmap.watched_paths(_built(text))[0].paths == core.paths, path
    assert taken > 1500


@pytest.mark.parametrize("path", [".", "./", "zq-a\\b", ".\\C:/zq-agent", "./C:\\zq-agent"])
def test_a_backslash_and_a_path_that_names_nothing_keep_their_own_sentence(path: str) -> None:
    (problem,) = sysmap.check_setup(_file("a service's paths", path))
    assert problem.sentence == (
        "[depends.api], paths: the second entry of paths has a backslash, or names nothing under "
        "the repo's root"
    )
