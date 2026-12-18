"""What the package ships beside the command: the copied page on how the command looks, the notes
beside it, the README's and the CHANGELOG's account of the command, and the public names.

- `docs/cli-look.md` has the SHA-256 held here, its exit-code table is the six shared codes, and
  the command's codes are among them. `docs/cli-look-notes.md` holds exactly six dated lines, one
  for each rule this command differs on or has not taken up. Both are in the source distribution.
- The README's two command sections state the command's exit codes and no other; "Documents and
  refusals" lists the two documents `--json` prints, with every key, verdict and reason word, read
  from the code.
- The CHANGELOG's entry lists the ten breaking changes, each with the old and the new behaviour.
- No public name is added, the refusal table is the same, and the public-surface fixture of
  `poisson_graph.downstream` moves only in its entry of the command's exit codes and in the
  command's default run layer place, which is now `.poisson/graph/layer.json`.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import pkgutil
import re
import tomllib

import pytest

from tests import cli2_helpers as c

ROOT = c.ROOT
LOOK = ROOT / "docs" / "cli-look.md"
NOTES = ROOT / "docs" / "cli-look-notes.md"
LOOK_SHA256 = "fed12546b9c36d5dafaa7c75f33f81b025594a6aebd24a1a4d85e6533ecd358e"
STORE = json.loads((ROOT / "tests" / "fixtures" / "cli2" / "from_0_1_1.json").read_text())
REFUSAL_TABLE = """| refusal | reasons |
|---|---|
| `SetupError` | the setup file: `not_found`, `not_toml`, `no_system_name`, `not_at_head` |
| `RepoError` | git could not answer: `repo_unknown`, `not_a_checkout`, `no_git`, `git_failed`, `rev_unknown`, `base_unknown`, `no_merge_base`, `partial_clone` |
| `LayerError` | the run layer: `not_found`, `damaged`, `other_system`, `other_environment`, `too_many_runs`, `folder_not_own` |
"""


# --- the copied page ----------------------------------------------------------------------------------


def test_the_copied_page_has_the_sha_256_held_here() -> None:
    data = LOOK.read_bytes()
    assert hashlib.sha256(data).hexdigest() == LOOK_SHA256, (
        "docs/cli-look.md is not the shared page byte for byte"
    )
    assert (len(data), data.count(b"\n")) == (18883, 337)
    assert data.startswith(b"# The command-line look\n")


def test_the_copied_page_s_exit_code_table_is_the_six_shared_codes_and_holds_every_code_of_the_command() -> (
    None
):
    text = LOOK.read_text()
    section = text[text.index("## Exit codes") :]
    section = section[: section.index("\n## ", 1)]
    rows = re.findall(r"^\| (\d+) \| (.+?) \|$", section, re.M)
    assert [int(code) for code, _ in rows] == [0, 1, 2, 3, 4, 130]
    assert c.CODES <= {int(code) for code, _ in rows}
    meanings = dict(rows)
    assert (
        meanings["1"].startswith("refused")
        and meanings["2"].startswith("the command line is wrong")
        and meanings["130"] == "interrupted"
    )


def test_the_notes_hold_exactly_six_dated_lines_one_for_each_rule_differed_on_and_one_for_rule_14() -> (
    None
):
    dated = [
        line
        for line in NOTES.read_text().splitlines()
        if re.match(r"^(?:[-*] )?\d{4}-\d{2}-\d{2}\b", line)
    ]
    assert len(dated) == 6, f"{len(dated)} dated lines"
    named = []
    for line in dated:
        found = re.search(r"\b[Rr]ule (\d+)\b", line)
        assert found, f"a dated line names no rule: {line[:80]!r}"
        named.append(int(found.group(1)))
    assert sorted(named) == [3, 4, 6, 12, 14, 16], named


def test_both_files_are_in_the_source_distribution_and_not_in_the_wheel() -> None:
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"][
        "targets"
    ]
    assert "/docs" in build["sdist"]["include"]
    assert build["wheel"].get("packages") == ["src/poisson_graph"] and "docs" not in json.dumps(
        build["wheel"]
    )


# --- the README ------------------------------------------------------------------------------------------


def section(heading: str) -> str:
    text = (ROOT / "README.md").read_text()
    start = text.index(f"\n{heading}\n")
    level = heading.split(" ")[0]
    ends = [found.start() for found in re.finditer(rf"\n#{{1,{len(level)}}} ", text[start + 1 :])]
    return text[start : start + 1 + ends[0]] if ends else text[start:]


def codes_stated(text: str) -> set[int]:
    """Every whole number in a sentence of the text that speaks of an exit code."""
    flat = " ".join(re.sub(r"```.*?```", " ", text, flags=re.S).split())
    found: set[int] = set()
    for sentence in re.split(r"(?<=\.) ", flat):
        if re.search(r"\bexits?\b|\bexit codes?\b", sentence, re.I):
            found |= {int(n) for n in re.findall(r"(?<![\w./`-])\d+(?![\w./-])", sentence)}
    return found


@pytest.mark.parametrize(
    "heading",
    ["### `poisson-graph deploy`", "## What is downstream of a change"],
    ids=["deploy", "downstream"],
)
def test_the_readme_s_command_sections_state_the_command_s_exit_codes_and_no_other(
    heading: str,
) -> None:
    text = section(heading)
    stated = codes_stated(text)
    assert stated == c.CODES, f"the section states the codes {sorted(stated)}"
    assert "Exit codes" in text


def test_the_reader_of_stated_codes_sees_an_old_code() -> None:
    """The control, on a text written here."""
    assert codes_stated(
        "It prints one line. Exit codes: 0 reported, 2 wrong arguments, 3 unresolved, 4 made and not delivered, 5 no secret."
    ) == {0, 2, 3, 4, 5}
    assert codes_stated("It needs git 2.24 or later. It exits 130 when interrupted.") == {130}


def test_the_readme_no_longer_says_json_changes_nothing_and_says_what_it_prints() -> None:
    text = " ".join((ROOT / "README.md").read_text().split())
    assert (
        "changes nothing: the output is always this one line of JSON" not in text
        and "`--json` is accepted and changes nothing" not in text
    )
    downstream = " ".join(section("## What is downstream of a change").split())
    assert (
        "`--json`" in downstream
        and "`poisson-graph.downstream/1`" in downstream
        and "`answer`" in downstream
    )
    deploy = " ".join(section("### `poisson-graph deploy`").split())
    assert "`--json`" in deploy and "`poisson-graph.deploy/1`" in deploy and "`record`" in deploy
    assert "--debug" in (ROOT / "README.md").read_text()


def test_documents_and_refusals_lists_the_two_command_documents_with_every_key_verdict_and_reason_word() -> (
    None
):
    documents = c.documents()
    assert (documents.DEPLOY_SCHEMA, documents.DOWNSTREAM_SCHEMA) == (
        "poisson-graph.deploy/1",
        "poisson-graph.downstream/1",
    )
    assert documents.DEPLOY_VERDICTS == (
        "reported",
        "nothing changed",
        "not delivered",
        "refused",
        "stopped",
        "failed",
    )
    assert documents.DOWNSTREAM_VERDICTS == ("answered", "no match", "refused", "stopped", "failed")
    assert documents.DEPLOY_REASONS == ("unresolved", "no_secret")
    assert all(
        isinstance(value, tuple)
        for value in (
            documents.DEPLOY_VERDICTS,
            documents.DOWNSTREAM_VERDICTS,
            documents.DEPLOY_REASONS,
        )
    )
    text = section("### Documents and refusals")
    quoted = set(re.findall(r"`([^`\n]+)`", text))
    for word in (
        documents.DEPLOY_SCHEMA,
        documents.DOWNSTREAM_SCHEMA,
        *documents.DEPLOY_VERDICTS,
        *documents.DOWNSTREAM_VERDICTS,
        *documents.DEPLOY_REASONS,
    ):
        assert word in quoted, f"'Documents and refusals' does not list `{word}`"
    for key in (
        "schema",
        "verdict",
        "sentence",
        "next",
        "reason",
        "delivered",
        "record",
        "class",
        "answer",
        "out",
        "to",
    ):
        assert key in quoted, f"'Documents and refusals' does not list the key `{key}`"
    for name in ("SetupError", "RepoError", "LayerError", "InvalidMap", "NewerFormat"):
        assert name in quoted, f"'Documents and refusals' does not name the class `{name}`"


def test_the_readme_s_refusal_table_is_the_same() -> None:
    assert REFUSAL_TABLE in (ROOT / "README.md").read_text()


# --- the CHANGELOG ----------------------------------------------------------------------------------------

BREAKING = [
    ("deploy: an unresolved commit", [r"`?deploy`?", r"resolved", r"exits 1", r"was 3"]),
    ("deploy: the secret", [r"`?deploy`?", r"secret", r"unset or empty", r"exits 1", r"was 5"]),
    ("deploy: not delivered", [r"`?deploy`?", r"not delivered", r"exits 3", r"was 4"]),
    ("downstream: no match", [r"`?downstream`?", r"matches no node", r"exits 0", r"was 1"]),
    (
        "downstream: the setup file",
        [r"`?downstream`?", r"setup file", r"declaration", r"map file", r"exits 1", r"was 3"],
    ),
    ("downstream: git", [r"`?downstream`?", r"git", r"could not answer", r"exits 1", r"was 4"]),
    (
        "downstream: the run layer",
        [r"`?downstream`?", r"run layer", r"newer format", r"exits 1", r"was 5"],
    ),
    (
        "downstream --json",
        [
            r"`downstream --json`",
            r"`poisson-graph\.downstream/1`",
            r"`answer`",
            r"0\.1\.x",
            r"refusal document",
            r"exit 1",
        ],
    ),
    (
        "the error prefix",
        [
            r"`error: `",
            r"`poisson-graph: `",
            r"`poisson-graph deploy: `",
            r"`poisson-graph downstream: `",
            r"`stopped  interrupted: ",
        ],
    ),
    (
        "an unexpected failure",
        [
            r"unexpected failure",
            r"`error:`",
            r"exits 3",
            r"traceback",
            r"exit 1",
            r"not UTF-8",
            r"exits 2",
            r"standard output",
            r"cannot be written",
        ],
    ),
]


def entry() -> str:
    """The CHANGELOG's entry for this version: the section headed 0.2.0, or the unreleased one."""
    text = (ROOT / "CHANGELOG.md").read_text()
    sections = re.split(r"(?m)^## ", text)[1:]
    for wanted in (r"\[?0\.2\.0\b", r"\[?Unreleased\b"):
        for one in sections:
            if re.match(wanted, one):
                return one
    raise AssertionError("the CHANGELOG has no entry for 0.2.0 and no unreleased entry")


def items(text: str, heading: str) -> list[str]:
    assert f"\n### {heading}\n" in text, f"the entry has no '{heading}' list"
    body = text.split(f"\n### {heading}\n", 1)[1]
    body = re.split(r"(?m)^### ", body)[0]
    found: list[str] = []
    for line in body.splitlines():
        if line.startswith("- "):
            found.append(line[2:])
        elif line.startswith("  ") and line.strip() and found:
            found[-1] += " " + line.strip()
    return found


def test_the_changelog_lists_the_ten_breaking_changes_each_with_its_old_and_new_behaviour() -> None:
    listed = items(entry(), "Changed (breaking)")
    assert len(listed) == 10, f"the list holds {len(listed)} lines"
    for (label, words), line in zip(BREAKING, listed, strict=True):
        for word in words:
            assert re.search(word, line), f"the line for {label!r} does not hold {word!r}: {line!r}"
    for line in listed[:7]:
        assert (
            len(re.findall(r"exits \d", line)) == 1 and len(re.findall(r"\(was \d\)", line)) == 1
        ), line


def test_the_changelog_says_the_documents_and_the_library_are_unchanged_and_puts_what_breaks_nothing_elsewhere() -> (
    None
):
    text = entry()
    flat = " ".join(text.split())
    assert re.search(r"[^.]*`/1` documents[^.]*library[^.]*unchanged[^.]*\.", flat) or re.search(
        r"[^.]*library[^.]*`/1` documents[^.]*unchanged[^.]*\.", flat
    ), "no sentence says the /1 documents and the library are unchanged"
    elsewhere = " ".join(" ".join(items(text, "Added")).split())
    for word in ("`deploy --json`", "`--debug`", "`poisson-graph.deploy/1`"):
        assert word in elsewhere, f"'Added' does not hold {word}"


# --- the public names ---------------------------------------------------------------------------------------


def public() -> dict[str, list[str]]:
    import poisson_graph

    names: dict[str, list[str]] = {}
    for found in pkgutil.walk_packages(poisson_graph.__path__, "poisson_graph."):
        if any(part.startswith("_") for part in found.name.split(".")[1:]):
            continue
        module = importlib.import_module(found.name)
        names[found.name] = sorted(
            getattr(module, "__all__", [name for name in vars(module) if not name.startswith("_")])
        )
    names["poisson_graph"] = sorted(poisson_graph.__all__)
    return names


def test_no_public_name_is_added_to_any_package_and_no_public_module() -> None:
    assert public() == STORE["public"]
    downstream = importlib.import_module("poisson_graph.downstream")
    assert not hasattr(downstream, "UsageError") and not hasattr(
        importlib.import_module("poisson_graph"), "UsageError"
    )
    for name in ("DEPLOY_SCHEMA", "DOWNSTREAM_SCHEMA", "downstream_sentence"):
        assert (
            not hasattr(downstream, name)
            and name not in importlib.import_module("poisson_graph").__all__
        )


def test_the_classes_downstream_raises_are_the_same_three_with_the_same_base() -> None:
    downstream = importlib.import_module("poisson_graph.downstream")
    classes = sorted(
        name
        for name in downstream.__all__
        if isinstance(getattr(downstream, name), type)
        and issubclass(getattr(downstream, name), Exception)
    )
    assert classes == ["DownstreamError", "LayerError", "RepoError", "SetupError"]
    for name in ("SetupError", "RepoError", "LayerError"):
        assert getattr(downstream, name).__bases__ == (downstream.DownstreamError,)


def test_the_surface_fixture_moves_only_in_its_exit_codes_and_its_default_layer_place() -> None:
    surface = json.loads((ROOT / "tests" / "support" / "dwn1_kit" / "surface.json").read_text())
    exits = surface["command"].pop("exits")
    defaults = surface["command"]["defaults"]
    assert defaults["layer"] == ".poisson/graph/layer.json"
    # The stored hash was taken with the default place the command used before.
    defaults["layer"] = ".poisson/upstream/layer.json"
    assert exits == {
        "answered": 0,
        "not_on_map": 0,
        "arguments": 2,
        "setup": 1,
        "git": 1,
        "layer": 1,
    }
    assert (
        hashlib.sha256(json.dumps(surface, sort_keys=True).encode()).hexdigest()
        == STORE["surface_without_exits"]
    )
