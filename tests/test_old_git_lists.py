"""The lists the old-git and suite CI jobs read.

tests/old_git_files.txt names the test files that start the real git program; the job passes them
to pytest with `$(cat …)`, so the file holds paths only. tests/old_git_skips/<version>.txt names
the tests allowed to skip on that old git, and tests/suite_skips.txt those allowed to skip in the
suite, one pytest id per line. CI checks what each list says against a run; these tests hold only
their form.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "tests" / "old_git_files.txt"
OLD_GIT_SKIPS = sorted((ROOT / "tests" / "old_git_skips").glob("*.txt"))
SUITE_SKIPS = ROOT / "tests" / "suite_skips.txt"


def lines_of(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    assert "\r" not in text, f"{path.name} has a carriage return"
    assert text == "" or text.endswith("\n"), f"{path.name} does not end with a newline"
    return text.splitlines()


@pytest.mark.parametrize("path", [FILES, *OLD_GIT_SKIPS, SUITE_SKIPS], ids=lambda p: p.name)
def test_a_list_is_sorted_with_no_comment_blank_line_or_duplicate(path: Path) -> None:
    lines = lines_of(path)
    assert lines == sorted(lines), f"{path.name} is not sorted"
    assert len(set(lines)) == len(lines), f"{path.name} names a line twice"
    for line in lines:
        assert line.strip(), f"{path.name} has a blank line"
        assert line == line.strip(), f"{path.name}: {line!r} has spaces around it"
        assert not line.startswith("#"), f"{path.name}: {line!r} is a comment"


def test_the_file_list_names_existing_test_files_by_their_path_from_the_root() -> None:
    lines = lines_of(FILES)
    assert lines, "old_git_files.txt names no file"
    for line in lines:
        assert " " not in line and "::" not in line, f"{line!r} is not a bare path"
        path = Path(line)
        assert not path.is_absolute() and ".." not in path.parts, (
            f"{line!r} is not a path from the root"
        )
        assert (
            path.parts[0] == "tests" and path.name.startswith("test_") and path.suffix == ".py"
        ), f"{line!r} is not a test file"
        assert (ROOT / path).is_file(), f"{line!r} does not exist"


def test_there_is_a_skip_list_for_each_old_git() -> None:
    assert [p.name for p in OLD_GIT_SKIPS] == ["2.24.0.txt", "2.43.0.txt", "2.48.1.txt"]


@pytest.mark.parametrize("skips", OLD_GIT_SKIPS, ids=lambda p: p.name)
def test_the_skip_list_names_tests_in_files_the_job_runs(skips: Path) -> None:
    files = set(lines_of(FILES))
    for line in lines_of(skips):
        file, sep, name = line.partition("::")
        assert sep and name, f"{line!r} is not a pytest id"
        assert file in files, (
            f"{line!r} is in no file of old_git_files.txt, so it can never run in the job"
        )
