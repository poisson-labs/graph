"""The help, the README, the notes on the look and the CHANGELOG say what the command does."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from tests import plain_helpers as p

ROOT = Path(__file__).resolve().parents[1]

# --- the help ---------------------------------------------------------------------------------------

#: The four places that differ from the help of 0.2.5: the new words, and the old ones.
PLACES = [
    (
        "and git. At a terminal it prints the answer as a few plain lines. Sent to a pipe or a file,\n"
        "it prints the whole answer as one line of JSON, the envelope.\n",
        "and git, and prints one envelope on standard output.\n",
    ),
    (
        "  --kind KIND             with NODE: the kind of change made to it, one of code_deploy,\n"
        "                      config, flag, index, memory, model, prompt, tool_schema (no default)\n",
        "  --kind KIND             with NODE: the kind of change made to it (no default)\n",
    ),
    (
        "\nsetup file:\n"
        "  poisson.toml declares the agent, what it depends on and its scenarios. The README's\n"
        '  "A first run" has a whole one to start from, and "The setup file\'s tables" lists the\n'
        "  keys each table takes.\n",
        "",
    ),
    (
        "  --here NAME             the name of the repo the setup file is in (no default)\n",
        "  --here NAME             the name of the repo the current folder is in (no default)\n",
    ),
]
HELP_OF_0_2_5 = "7d2efd125018f18a3802de912fc668766d487a26858f8bf6bd1370d4eaf2ecce"


def test_the_help_differs_from_the_last_version_s_in_four_places(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = p.piped(capsys, "--help").out
    assert text.endswith(PLACES[2][0]), "the setup file's section is the last"
    for new, old in PLACES:
        assert text.count(new) == 1, new
        text = text.replace(new, old)
    assert hashlib.sha256(text.encode()).hexdigest() == HELP_OF_0_2_5


def test_the_help_is_the_same_at_a_terminal_and_in_a_pipe(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    there = p.piped(capsys, "--help")
    assert there == p.at_terminal(capsys, monkeypatch, "--help")
    assert (there.code, there.err) == (0, "")


def test_the_help_lists_the_kinds_the_code_has(capsys: pytest.CaptureFixture[str]) -> None:
    text = " ".join(p.piped(capsys, "--help").out.split())
    listed = re.search(r"the kind of change made to it, one of ([a-z_, ]+) \(no default\)", text)
    assert listed and listed[1].split(", ") == list(p.objects().CHANGE_KINDS)


# --- the README -------------------------------------------------------------------------------------


def sentences(heading: str) -> list[str]:
    text = re.sub(r"(?ms)^```.*?^```$", " ", p.readme(heading))
    return re.split(r"(?<=[.:]) ", " ".join(text.split()))


def one_that_holds(heading: str, *words: str) -> str:
    """The section's text around the first sentence that holds every one of these words."""
    held = sentences(heading)
    for at, sentence in enumerate(held):
        if all(word.lower() in sentence.lower() for word in words):
            return " ".join(held[max(0, at - 1) : at + 3])
    raise AssertionError(f"no sentence under {heading!r} holds {words}")


COMMAND = "## The downstream command"
MEANING = "## What is downstream of a change"


def test_the_readme_says_where_each_form_is_printed() -> None:
    one_that_holds(COMMAND, "terminal", "plain lines")
    one_that_holds(COMMAND, "pipe", "file", "one line of JSON", "poisson.downstream/1")
    one_that_holds(COMMAND, "--json", "poisson-graph.downstream/1")


def test_the_readme_says_the_plain_lines_are_not_for_programs_and_may_change() -> None:
    said = one_that_holds(COMMAND, "plain lines", "any release")
    assert "not for programs" in said


def test_the_readme_says_what_an_incomplete_line_means() -> None:
    said = one_that_holds(COMMAND, "`incomplete`")
    assert "comes right under the verdict line" in said and "not the whole answer" in said


def test_the_readme_says_when_a_note_is_written() -> None:
    assert "matches nothing" in one_that_holds(COMMAND, "`note:`", "standard error")
    said = one_that_holds("### Documents and refusals", "`note:`", "standard error")
    assert "answer" in said


def test_the_readme_says_what_connected_means() -> None:
    text = " ".join(p.readme(MEANING).split())
    at = text.index("walk.connected")
    said = text[max(0, at - 200) : at + 700]
    for words in (
        "scenario was looked at",
        "path to the agent",
        "on no node",
        "`unknown`",
        "false",
    ):
        assert words in said, words


def test_the_readme_says_why_the_date_reads_1970() -> None:
    said = one_that_holds(MEANING, "1970-01-01T00:00:00Z", "as_of")
    text = " ".join(p.readme(MEANING).split())
    assert "--as-of" in said and "does not read the clock" in text


def test_the_readme_no_longer_says_a_file_saved_again_may_be_listed() -> None:
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "A tracked file saved again with the same contents may be listed as changed" not in text


def test_the_readme_says_which_unchanged_files_are_still_listed() -> None:
    text = " ".join(p.readme(MEANING).split())
    at = text.index("A tracked file whose bytes are the commit's is not listed")
    said = text[at : at + 600]
    for words in ("copied checkout", "saved again", "Git LFS", "never run", "deleted from disk"):
        assert words in said, words


def test_the_first_run_shows_a_script_reading_the_json_from_a_file() -> None:
    text = p.readme("## A first run")
    assert "poisson-graph downstream pricing > ../answer.json" in p.typed(text)
    assert "Standard output is one line of JSON" not in text


def test_the_readme_names_the_python_it_needs_right_above_the_install_lines() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    before, _, _ = text.partition("```\npython3 -m venv .venv")
    assert before.endswith(
        "\n\nGraph needs Python 3.11 or later, and the one that macOS ships is older.\n\n"
    )


def test_the_first_run_leaves_nothing_that_its_last_question_would_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each step after the commit is done as the page writes it, and the last answer is the walk of
    the first with nothing left out."""
    folder = p.first_run(tmp_path / "work")
    p.calm(monkeypatch, folder)
    typed = p.typed(p.readme("## A first run").partition("```toml\n")[2])
    first = p.page(p.at_terminal(capsys, monkeypatch, "pricing").out)
    for line in typed:
        if ">" in line and line.startswith("poisson-graph "):
            words, _, target = line.partition(" > ")
            (folder / target).write_text(p.piped(capsys, *words.split()[2:]).out)
        elif line.startswith("echo "):
            p.shell(folder, [line])
    assert "poisson-graph downstream --working-tree" in typed
    last = p.page(p.at_terminal(capsys, monkeypatch, "--working-tree").out)
    assert "incomplete" not in last.labels
    assert last.head == first.head and last.details[1:] == first.details[1:]


# --- the notes on the look --------------------------------------------------------------------------

RULES = {
    3: "At a terminal `downstream` prints a verdict line and detail lines. Sent to a pipe or a file, standard output is the report line (`deploy`) or the envelope (`downstream`) and no verdict line, because each is made to be stored or parsed; `deploy` prints its report line at a terminal too. The verdict word and its sentence are also in the `--json` document.",
    16: "`downstream`'s answer at a terminal is plain text made with the standard library. There is no second, decorated rendering and no `--plain`. Piped, standard output is JSON and not the plain lines, so the two are not equal byte for byte.",
}
UNCHANGED = {
    4: "2026-12-08",
    6: "2026-12-08",
    12: "2026-12-08",
    14: "2026-12-08",
}


def dated() -> dict[int, tuple[str, str]]:
    text = (ROOT / "docs" / "cli-look-notes.md").read_text(encoding="utf-8")
    found = re.findall(r"(?m)^- (\d{4}-\d{2}-\d{2}): rule (\d+)\. (.+)$", text)
    assert len(found) == 6
    return {int(rule): (date, words) for date, rule, words in found}


@pytest.mark.parametrize("rule", list(RULES))
def test_the_two_notes_that_changed_say_what_is_printed_now(rule: int) -> None:
    date, words = dated()[rule]
    assert words == RULES[rule] and date > "2026-12-08"


def test_the_other_four_notes_keep_their_dates() -> None:
    held = dated()
    assert {rule: held[rule][0] for rule in UNCHANGED} == UNCHANGED


# --- the CHANGELOG ----------------------------------------------------------------------------------


def entry() -> str:
    """The entry of 0.2.6."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(r"(?ms)^## \[?0\.2\.6\b.*?(?=^## |\Z)", text)
    assert found, "the CHANGELOG has no entry for 0.2.6"
    return " ".join(found[0].split())


def test_the_changelog_names_the_plain_answer_and_the_note() -> None:
    text = entry()
    for words in ("At a terminal", "plain lines", "unchanged", "`note:`", "standard error"):
        assert words in text, words


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (
            "an option is not one of this command's; see the usage",
            "an option given is not one of downstream's",
        ),
        (
            "an option is not one of this command's; see the usage",
            "options are written in full: --working-tree",
        ),
        (
            "the change kind is not one of the change record's kinds",
            "--kind is not a kind of change; the kinds are: ",
        ),
        (
            "no setup file was found in the current folder or above it in the checkout",
            "no setup file (poisson.toml) was found in the current folder or above it in the checkout",
        ),
        ("must serve a tool or be an end of at least one edge", "what to add"),
        ("may not carry this key", "may carry"),
        ("must carry this key", "must carry"),
    ],
    ids=[
        "a wrong option",
        "an abbreviated option",
        "--kind",
        "no setup file",
        "a table joined to nothing",
        "a key it may not carry",
        "a key it must carry",
    ],
)
def test_the_changelog_gives_each_reworded_line_old_and_new(old: str, new: str) -> None:
    text = entry()
    assert old in text and new in text.replace(old, " ", 1)


def test_the_changelog_says_what_changes_under_json_and_for_the_library() -> None:
    text = entry()
    for words in ("`--json`", "`sentence`", "`next`", "poisson-graph downstream --help"):
        assert words in text, words
    assert "check_setup" in text


def test_the_changelog_names_the_git_read() -> None:
    text = entry()
    assert "two git commands" in text and "copied checkout" in text


def test_the_changelog_names_the_readme_s_additions() -> None:
    text = entry()
    for words in ("table", "connected", "1970"):
        assert words in text, words
