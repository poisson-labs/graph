"""The shape of the CI and release workflows where a mistake would leave a job green.

The old-git job must run its tests on the git it built, over exactly the listed files; the PyPI
upload must wait for the examples check; a job a dispatch runs behind one it skips must have a whole
condition of its own. A run that goes wrong in these ways can still pass, so the workflow text
itself is checked here. No YAML library is a dependency: the files are read as text, jobs by their
two-space indent and steps by their six-space dash.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"
RELEASE = ROOT / ".github" / "workflows" / "release.yml"


def jobs(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    body = text.split("\njobs:\n", 1)[1]
    out: dict[str, str] = {}
    name = None
    for line in body.splitlines():
        match = re.fullmatch(r"  ([A-Za-z][\w-]*):", line)
        if match:
            name = match.group(1)
            out[name] = ""
        elif name is not None:
            out[name] += line + "\n"
    return out


def steps(job: str) -> list[str]:
    return ["      - " + part for part in re.split(r"(?m)^      - ", job)[1:]]


def run_of(step: str) -> str:
    """A step's script, without its indent."""
    match = re.search(r"(?ms)^        run: \|\n(.*)", step)
    if match:
        script = []
        for line in match.group(1).splitlines():
            if line.strip() and not line.startswith(" " * 10):
                break  # the block ends at the first line indented less than its script
            script.append(line[10:])
        return "\n".join(script)
    match = re.search(r"(?m)^        run: (.*)$", step)
    return match.group(1) if match else ""


OLD_GIT = jobs(CI)["old-git"]


def test_the_old_git_job_builds_2_24_0_2_43_0_and_2_48_1_on_ubuntu_24_04_with_python_3_13() -> None:
    assert re.search(r"(?m)^    runs-on: ubuntu-24\.04$", OLD_GIT)
    versions = re.findall(
        r'(?m)^          - version: "([^"]+)"\n            sha256: ([0-9a-f]{64})$', OLD_GIT
    )
    assert [v for v, _ in versions] == ["2.24.0", "2.43.0", "2.48.1"]
    assert re.search(r'(?m)^          python-version: "3\.13"$', OLD_GIT)


def test_the_tarball_is_fetched_from_the_mirror_and_checked_before_it_is_unpacked() -> None:
    build = OLD_GIT.split("OLD_GIT_BUILD: |", 1)[1].split("    steps:", 1)[0]
    fetch = build.index("https://mirrors.edge.kernel.org/pub/software/scm/git/git-$OLD_GIT.tar.xz")
    check = build.index('echo "$OLD_GIT_SHA256  git.tar.xz" | sha256sum --check --strict')
    unpack = build.index("tar -xJf git.tar.xz")
    assert "curl --fail --location" in build and fetch < check < unpack
    flags = (
        "NO_OPENSSL=1",
        "NO_CURL=1",
        "NO_EXPAT=1",
        "NO_GETTEXT=1",
        "NO_TCLTK=1",
        "NO_PERL=1",
        "NO_PYTHON=1",
    )
    assert all(flag in build for flag in flags)
    assert 'prefix="$HOME/old-git/$OLD_GIT"' in build


def test_the_build_is_cached_under_its_version_keyed_by_the_build_scripts_sha_256() -> None:
    assert "printf '%s' \"$OLD_GIT_BUILD\" | sha256sum" in OLD_GIT
    assert "key=old-git-$OLD_GIT-ubuntu-24.04-" in OLD_GIT
    assert "path: ~/old-git/${{ matrix.version }}" in OLD_GIT
    assert "if: steps.cache.outputs.cache-hit != 'true'" in OLD_GIT


def test_the_built_git_is_put_on_path_and_checked_in_the_shell_that_runs_pytest() -> None:
    all_steps = steps(OLD_GIT)
    on_path = [
        i
        for i, s in enumerate(all_steps)
        if 'echo "$HOME/old-git/$OLD_GIT/bin" >> "$GITHUB_PATH"' in run_of(s)
    ]
    with_pytest = [i for i, s in enumerate(all_steps) if "python -m pytest" in run_of(s)]
    assert len(on_path) == 1 and len(with_pytest) == 1 and on_path[0] < with_pytest[0]
    script = run_of(all_steps[with_pytest[0]]).splitlines()
    check = next(
        i for i, line in enumerate(script) if '"$(git --version)" != "git version $OLD_GIT"' in line
    )
    first_pytest = next(i for i, line in enumerate(script) if "pytest" in line)
    assert check < first_pytest
    assert "exit 1" in "\n".join(script[check:first_pytest])
    assert "if:" not in all_steps[with_pytest[0]].split("run:", 1)[0]


def test_the_job_runs_exactly_the_listed_files_with_nothing_deselected() -> None:
    script = run_of(next(s for s in steps(OLD_GIT) if "python -m pytest" in run_of(s)))
    assert "files=$(cat tests/old_git_files.txt)" in script
    assert [line for line in script.splitlines() if "pytest" in line] == [
        "python -m pytest -q -rs --hypothesis-show-statistics --junitxml=old-git.xml $files"
    ]
    for word in (" -k ", "--deselect", "--ignore", "not partial", "PYTEST_ADDOPTS"):
        assert word not in OLD_GIT, word


def test_the_skip_check_reads_the_junit_report_against_the_skip_list() -> None:
    step = next(
        s for s in steps(OLD_GIT) if "old-git.xml" in run_of(s) and "pytest" not in run_of(s)
    )
    script = run_of(step)
    assert 'Path("tests/old_git_skips") / f"{os.environ[\'OLD_GIT\']}.txt"' in script
    assert "set(skipped) - set(allowed)" in script and "set(allowed) - set(skipped)" in script


@pytest.mark.parametrize("path", [CI, RELEASE], ids=lambda p: p.name)
def test_the_suite_writes_junit_and_its_skips_are_held_to_the_suite_list_both_ways(
    path: Path,
) -> None:
    suite = steps(jobs(path)["suite"])
    tests = next(i for i, s in enumerate(suite) if "python -m pytest" in run_of(s))
    assert run_of(suite[tests]) == "python -m pytest -q -rs --junitxml=suite.xml"
    check = next(i for i, s in enumerate(suite) if 'ET.parse("suite.xml")' in run_of(s))
    assert tests < check
    assert "if: ${{ !cancelled() && hashFiles('suite.xml') != '' }}" in suite[check]
    script = run_of(suite[check])
    assert 'Path("tests/suite_skips.txt")' in script
    assert "set(skipped) - set(allowed)" in script and "set(allowed) - set(skipped)" in script


def test_the_suite_on_linux_3_13_records_git_and_holds_it_to_the_file_list() -> None:
    suite = steps(jobs(CI)["suite"])
    names = [
        re.search(r"name: (.*)", s).group(1) if re.search(r"name: (.*)", s) else "" for s in suite
    ]
    record = names.index("A git that writes down which test started it")
    tests = names.index("Tests")
    check = names.index("The test files that started git are tests/old_git_files.txt")
    assert record < tests < check
    for i in (record, check):
        assert "if: matrix.os == 'ubuntu-24.04' && matrix.python == '3.13'" in suite[i]
    assert "pytest_runtest_logstart" in run_of(
        suite[record]
    ) and "PYTEST_PLUGINS=record_git_starts" in run_of(suite[record])
    script = run_of(suite[check])
    assert "set(started) - set(listed)" in script and "set(listed) - set(started)" in script


def test_the_old_git_job_runs_on_every_pull_request_and_push_to_main() -> None:
    text = CI.read_text(encoding="utf-8")
    assert re.search(r"(?m)^on:\n  pull_request:\n  push:\n    branches: \[main\]\n", text)
    assert not re.search(r"(?m)^    if:", OLD_GIT)


@pytest.mark.parametrize("path", [CI, RELEASE], ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_full_commit_sha(path: Path) -> None:
    uses = re.findall(r"(?m)^\s+(?:- )?uses: (\S+)", path.read_text(encoding="utf-8"))
    assert uses
    for action in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), action


def test_the_pypi_upload_needs_the_examples_check_against_the_testpypi_candidate() -> None:
    release = jobs(RELEASE)
    assert re.search(r"(?m)^    needs: \[pypi-ready, examples-check\]$", release["pypi"])
    check = release["examples-check"]
    assert re.search(r"(?m)^    needs: \[testpypi-check, pypi-ready\]$", check)
    assert "--index-url https://test.pypi.org/simple/" in check
    assert "repository: poisson-labs/examples" in check
    assert "GRAPH_EXAMPLES_WHEELS:" in check
    assert "python graph-examples/regenerate.py --all --check" in check
    assert "set -o pipefail" in check


# --- a dispatched run skips no job because of one that runs on a push only ----------------------------
#
# A job whose `if:` names no status function carries an implied `success()`, which reads every job
# before it in the chain. Behind a job that a dispatch always skips, it is skipped too, though each
# job it needs succeeded, and the run ends green. `success()` written out reads the same chain.


def condition_of(job: str) -> str:
    """A job's own `if:`, without its `${{ }}`; empty when it has none."""
    match = re.search(r"(?m)^    if: (.*)$", job)
    if match is None:
        assert not re.search(r"(?m)^    if:", job), "an `if:` this reader cannot read"
        return ""
    written = match.group(1).strip()
    assert written[0] not in "|>", "an `if:` over several lines is not read here"
    whole = re.fullmatch(r"\$\{\{(.*)\}\}", written)
    return (whole.group(1) if whole else written).strip()


def needs_of(job: str) -> list[str]:
    """The jobs a job needs, written as one name, as `[a, b]` or as a list of lines."""
    match = re.search(r"(?m)^    needs:(.*)\n((?:      - .*\n)*)", job)
    if match is None:
        return []
    return re.findall(r"[A-Za-z][\w-]*", match.group(1) or match.group(2))


def on_a_push_only(job: str) -> bool:
    """Whether the job's `if:` keeps it from ever running on a dispatch."""
    condition = condition_of(job)
    while (outer := re.sub(r"\([^()]*\)", "", condition)) != condition:
        condition = outer
    return (
        "||" not in condition
        and re.search(
            r"github\.event_name == 'push'|github\.event_name != 'workflow_dispatch'", condition
        )
        is not None
    )


def behind_a_skipped_job(all_jobs: dict[str, str]) -> dict[str, list[str]]:
    """Each job that runs on a dispatch with a job before it, at any distance, that never does: what
    its own `if:` leaves out. An empty list is a job whose condition is whole."""
    found: dict[str, list[str]] = {}
    for name, job in all_jobs.items():
        before: set[str] = set()
        ahead = needs_of(job)
        while ahead:
            one = ahead.pop()
            if one not in before:
                before.add(one)
                ahead += needs_of(all_jobs[one])
        if on_a_push_only(job) or not any(on_a_push_only(all_jobs[one]) for one in before):
            continue
        condition = condition_of(job)
        found[name] = (
            []
            if re.search(r"!cancelled\(\)|\balways\(\)", condition)
            else ["!cancelled() or always()"]
        )
        found[name] += [
            f"needs.{need}.result"
            for need in needs_of(job)
            if f"needs.{need}.result" not in condition
        ]
    return found


def test_a_job_a_dispatch_runs_behind_a_push_only_job_has_a_whole_condition_of_its_own() -> None:
    assert behind_a_skipped_job(jobs(RELEASE)) == {
        "examples-check": [],
        "pypi": [],
        "pypi-check": [],
    }


@pytest.mark.parametrize(
    ("condition", "left_out"),
    [
        (
            "github.event_name == 'workflow_dispatch'",
            ["!cancelled() or always()", "needs.middle.result"],
        ),
        ("needs.middle.result == 'success'", ["!cancelled() or always()"]),
        ("${{ success() && needs.middle.result == 'success' }}", ["!cancelled() or always()"]),
        ("${{ !cancelled() }}", ["needs.middle.result"]),
        ("${{ !cancelled() && needs.middle.result == 'success' }}", []),
    ],
)
def test_the_reader_of_conditions_sees_what_a_job_behind_a_skipped_one_leaves_out(
    condition: str, left_out: list[str], tmp_path: Path
) -> None:
    """The control, on a workflow written here: `last` needs `middle`, which needs `first`."""
    path = tmp_path / "workflow.yml"
    path.write_text(
        "on:\n  push:\n  workflow_dispatch:\n\njobs:\n"
        "  first:\n    if: github.event_name == 'push'\n"
        "  middle:\n    needs: [first]\n    if: ${{ !cancelled() && needs.first.result != 'failure' }}\n"
        f"  last:\n    needs:\n      - middle\n    if: {condition}\n",
        encoding="utf-8",
    )
    assert behind_a_skipped_job(jobs(path)) == {"middle": [], "last": left_out}
