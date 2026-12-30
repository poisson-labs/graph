"""After a lone `--` every word is a name, `--help` and `-h` among them.

A node may be named like an option, and `--` is how a name that begins with a dash is asked about.
`poisson-graph downstream -- --help` printed the help and exited 0, so such a node could not be
asked about. Anywhere before a lone `--` the two words still ask for the help. A `--` in the place
of an option's value is that value, and ends nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import cli2_helpers as c
from tests.support.dwn1_kit import build as b

NAMES = ["--help", "-h"]


PAY = """
[depends.pay]
kind = "service"
repo = "app"
paths = ["pay"]
names = ["--help"]
tools = ["-h"]
version_from = "git"
cited = ["app:agent/main.py:1"]
"""


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A setup file where `--help` is another name of a service and `-h` is a tool."""
    root = b.checkout(tmp_path / "app")
    (root / "poisson.toml").write_text(
        '[system]\nname = "bot"\n\n[depends.bot]\nkind = "agent"\nrepo = "app"\n'
        'paths = ["agent"]\nversion_from = "git"\ncited = ["app:agent/main.py:1"]\n' + PAY
    )
    monkeypatch.chdir(root)
    return root / "poisson.toml"


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("before", [[], ["--here", "app"], ["--environment", "production"]])
def test_after_a_lone_dash_dash_the_node_is_asked_about(
    before: list[str], name: str, setup: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    under = c.main(capsys, "downstream", "--json", *before, "--", name)
    assert (under.code, under.err) == (0, "")
    document = c.check_document("downstream", under)
    asked, walk = document["answer"]["asked"], document["answer"]["walk"]
    assert (document["verdict"], asked["name"]) == ("answered", name)
    known = {
        node["id"]: (node["kind"], node["name"]) for node in document["answer"]["map"]["nodes"]
    }
    want = {"--help": ("service", "pay"), "-h": ("tool", "-h")}[name]
    assert [known[node["node"]] for node in walk["changed"]] == [want]


def test_a_name_that_no_node_has_is_no_match_and_not_the_help(
    setup: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.write_text(setup.read_text().replace(PAY, ""))
    for name in NAMES:
        got = c.main(capsys, "downstream", "--json", "--", name)
        assert c.check_document("downstream", got)["verdict"] == "no match"


def test_two_names_after_it_are_a_wrong_argument(
    setup: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    got = c.main(capsys, "downstream", "--", "bot", "--help")
    assert (got.code, got.out) == (2, "")


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    "words",
    [
        ["{}"],
        ["{}", "--", "bot"],
        ["bot", "{}", "--"],
        ["--setup", "{}"],
        ["--setup", "{}", "--", "bot"],
        ["--setup", "--", "{}"],
        ["--no-such-flag", "{}", "--", "{}"],
    ],
    ids=" ".join,
)
def test_anywhere_before_it_the_two_words_still_print_the_help(
    words: list[str], name: str, setup: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    want = c.main(capsys, "downstream", "--help")
    assert want.out.startswith("usage: poisson-graph downstream")
    assert c.main(capsys, "downstream", *[word.format(name) for word in words]) == want
