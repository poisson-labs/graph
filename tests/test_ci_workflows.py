"""The shape of the CI and release workflows where a mistake would leave a job green.

The old-git job must run its tests on the git it built, over exactly the listed files; the PyPI
upload must wait for the examples check; a job a dispatch runs behind one it skips must have a whole
condition of its own. A run that goes wrong in these ways can still pass, so the workflow text
itself is checked here. No YAML library is a dependency: the files are read as text, jobs by their
two-space indent and steps by their six-space dash.

The release's own scripts are also run here: the check that the signed tag names the commit built,
the check that the CHANGELOG has a dated entry for the version, the choice of the newest push run of
the tag, and the comparison of the built files with the files TestPyPI serves, with its wait for
TestPyPI's index; and each step that runs pip against an index, which tries again until pip gets the
version or its budget runs out. The sdist carries both workflow files.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import tomllib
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


def test_the_tarball_is_fetched_from_kernel_org_and_checked_before_it_is_unpacked() -> None:
    build = OLD_GIT.split("OLD_GIT_BUILD: |", 1)[1].split("    steps:", 1)[0]
    fetch = build.index("https://www.kernel.org/pub/software/scm/git/git-$OLD_GIT.tar.xz")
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


# --- the release: the tag's commit, the newest TestPyPI run and the files TestPyPI serves --------------
#
# These run the workflow's own scripts, with `gh` and `git` stood in for by programs written here and
# TestPyPI's simple index by a server on this machine.


def step_running(job: str, text: str) -> str:
    """The one step of a release job whose script holds the text."""
    found = [s for s in steps(jobs(RELEASE)[job]) if text in run_of(s)]
    assert len(found) == 1, f"{len(found)} steps of {job} run {text!r}"
    return found[0]


def env_of(step: str) -> dict[str, str]:
    """A step's own `env:`, one quoted or bare value per line."""
    match = re.search(r"(?m)^        env:\n((?:          .*\n)*)", step)
    assert match, "the step has no env"
    pairs = re.findall(r"(?m)^          ([A-Z_]+): (.*)$", match.group(1))
    return {key: value.strip().strip('"') for key, value in pairs}


def stand_ins(tmp_path: Path, answers: dict[str, object], head: str) -> dict[str, str]:
    """A `gh` that answers `gh api <path>` from the answers, keyed by the path without its query, and
    reads `--jq` with jq as gh does; and a `git` whose `rev-parse HEAD` is the head given."""
    if shutil.which("jq") is None:
        pytest.skip("jq is not installed; the stand-in for gh reads --jq with it")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (tmp_path / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
    gh = bin_ / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import json, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        "assert args[0] == 'api', args\n"
        f"answers = json.load(open({str(tmp_path / 'answers.json')!r}))\n"
        "answer = answers[args[1].split('?')[0]]\n"
        "if '--jq' in args:\n"
        "    jq = args[args.index('--jq') + 1]\n"
        "    done = subprocess.run(['jq', '-r', jq], input=json.dumps(answer), text=True,"
        " capture_output=True, check=True)\n"
        "    sys.stdout.write(done.stdout)\n"
        "else:\n"
        "    print(json.dumps(answer))\n",
        encoding="utf-8",
    )
    git = bin_ / "git"
    git.write_text(
        f"#!/bin/sh\n[ \"$*\" = 'rev-parse HEAD' ] && echo {head} && exit 0\nexit 2\n",
        encoding="utf-8",
    )
    for program in (gh, git):
        program.chmod(0o755)
    return {
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "acme/graph",
        "GITHUB_REF_TYPE": "tag",
        "GITHUB_REF_NAME": "v1.2.3",
        "GITHUB_SHA": "c" * 40,
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        "GH_TOKEN": "not-a-token",
    }


def run_bash(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """As a step's `run:` runs on GitHub's Linux and macOS runners."""
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


TAG = "t" * 40
CHECK_TAG = "git/ref/tags/$GITHUB_REF_NAME"


@pytest.mark.parametrize(
    ("names", "head", "refused"),
    [
        (("commit", "c" * 40), "c" * 40, None),
        (("commit", "d" * 40), "c" * 40, f"names commit {'d' * 40}; this run builds commit"),
        (("tag", "e" * 40), "c" * 40, f"names tag {'e' * 40}; this run builds commit"),
        (("commit", "c" * 40), "d" * 40, f"the checkout is at {'d' * 40}"),
    ],
    ids=["the-commit-built", "another-commit", "another-tag", "another-checkout"],
)
def test_the_check_refuses_a_signed_tag_that_does_not_name_the_commit_built(
    names: tuple[str, str], head: str, refused: str | None, tmp_path: Path
) -> None:
    step = step_running("check", CHECK_TAG)
    assert not re.search(r"(?m)^        if:", step), (
        "the step must run on the push and the dispatch"
    )
    answers = {
        "repos/acme/graph/git/ref/tags/v1.2.3": {"object": {"type": "tag", "sha": TAG}},
        f"repos/acme/graph/git/tags/{TAG}": {
            "verification": {"verified": True, "reason": "valid"},
            "object": {"type": names[0], "sha": names[1]},
        },
    }
    done = run_bash(run_of(step), stand_ins(tmp_path, answers, head))
    if refused is None:
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"names commit {'c' * 40}, the commit checked out" in done.stdout
    else:
        assert done.returncode == 1, done.stdout + done.stderr
        assert refused in done.stdout


def test_the_changelog_has_a_dated_entry_for_the_version_as_the_release_will_ask() -> None:
    """The tag's own check, run here on the files a pull request changes: a version with no dated
    entry stops the release once its tag is signed and pushed."""
    script = run_of(step_running("check", "CHANGELOG.md"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    python = f'python() {{ {shlex.quote(sys.executable)} "$@"; }}\n'
    done = run_bash(
        f"cd {shlex.quote(str(ROOT))}\n{python}{script}",
        {**os.environ, "GITHUB_REF_NAME": f"v{version}"},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"pyproject.toml {version}, CHANGELOG entry dated" in done.stdout


def runs(*listed: tuple[int, int, str]) -> dict[str, object]:
    """Release runs as GitHub lists them, newest first: (id, run number, tag)."""
    return {
        "workflow_runs": [
            {"id": id_, "run_number": number, "head_branch": tag} for id_, number, tag in listed
        ]
    }


def jobs_of(testpypi_check: str) -> dict[str, object]:
    return {
        "jobs": [
            {"name": "build", "conclusion": "success"},
            {"name": "testpypi-check", "conclusion": testpypi_check},
        ]
    }


RUNS = "repos/acme/graph/actions/workflows/release.yml/runs"


@pytest.mark.parametrize(
    ("answers", "taken"),
    [
        (
            {
                RUNS: runs((30, 3, "v1.2.3"), (20, 2, "v1.2.3")),
                "repos/acme/graph/actions/runs/30/jobs": jobs_of("success"),
                "repos/acme/graph/actions/runs/20/jobs": jobs_of("failure"),
            },
            30,
        ),
        (
            {
                RUNS: runs((30, 3, "v1.2.3"), (20, 2, "v1.2.3")),
                "repos/acme/graph/actions/runs/30/jobs": jobs_of("failure"),
                "repos/acme/graph/actions/runs/20/jobs": jobs_of("success"),
            },
            None,
        ),
        (
            {
                RUNS: runs((20, 2, "v1.2.3"), (30, 3, "v1.2.3")),
                "repos/acme/graph/actions/runs/30/jobs": jobs_of("skipped"),
                "repos/acme/graph/actions/runs/20/jobs": jobs_of("success"),
            },
            None,
        ),
        (
            {
                RUNS: runs((40, 4, "v1.2.4"), (30, 3, "v1.2.3")),
                "repos/acme/graph/actions/runs/40/jobs": jobs_of("failure"),
                "repos/acme/graph/actions/runs/30/jobs": jobs_of("success"),
            },
            30,
        ),
        ({RUNS: runs()}, None),
    ],
    ids=[
        "newest-passed",
        "newest-failed-older-passed",
        "newest-listed-second-skipped",
        "another-tag-on-the-commit",
        "no-run",
    ],
)
def test_pypi_ready_takes_only_the_newest_push_run_of_the_tag_and_needs_its_testpypi_check(
    answers: dict[str, object], taken: int | None, tmp_path: Path
) -> None:
    step = step_running("pypi-ready", "actions/workflows/release.yml/runs")
    done = run_bash(run_of(step), stand_ins(tmp_path, answers, "c" * 40))
    output = tmp_path / "output"
    if taken is None:
        assert done.returncode == 1, done.stdout + done.stderr
        assert "PyPI waits for one" in done.stdout
        assert not output.exists() or "id=" not in output.read_text(encoding="utf-8")
    else:
        assert done.returncode == 0, done.stdout + done.stderr
        assert output.read_text(encoding="utf-8") == f"id={taken}\n"


def workflow_script(name: str) -> str | None:
    """A script release.yml sets in its top-level `env:` as a block, without its indent: the lines
    after `  <name>: |` up to the first that is indented less than four spaces."""
    lines = RELEASE.read_text(encoding="utf-8").split("\n")
    if f"  {name}: |" not in lines:
        return None
    script = []
    for line in lines[lines.index(f"  {name}: |") + 1 :]:
        if line.strip() and not line.startswith(" " * 4):
            break
        script.append(line[4:])
    return "\n".join(script).rstrip("\n") + "\n"


def the_testpypi_files_script() -> str:
    """The workflow's TESTPYPI_FILES script, without its indent."""
    script = workflow_script("TESTPYPI_FILES")
    assert script, "release.yml sets no TESTPYPI_FILES"
    return script


class Index:
    """TestPyPI's simple index for poisson-graph, as JSON, listing its files from the given ask on."""

    def __init__(self, files: dict[str, bytes], recorded: dict[str, str], from_ask: int) -> None:
        self.files, self.recorded, self.from_ask, self.asks = files, recorded, from_ask, 0
        index = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/simple/poisson-graph/":
                    index.asks += 1
                    listed = index.files if index.asks >= index.from_ask else {}
                    files = [
                        {
                            "filename": name,
                            "url": f"../../files/{name}",
                            "hashes": {"sha256": index.recorded.get(name, sha256_of(data))},
                        }
                        for name, data in listed.items()
                    ]
                    body = json.dumps({"name": "poisson-graph", "files": files}).encode()
                elif self.path.startswith("/files/"):
                    body = index.files[self.path.removeprefix("/files/")]
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/simple/"


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


WHEEL, SDIST = "poisson_graph-1.2.3-py3-none-any.whl", "poisson_graph-1.2.3.tar.gz"
BUILT = {WHEEL: b"the wheel", SDIST: b"the sdist"}


@pytest.mark.parametrize(
    ("served", "recorded", "from_ask", "wait_minutes", "refused"),
    [
        (BUILT, {}, 1, "0", None),
        (BUILT, {}, 3, "0.05", None),
        (
            {**BUILT, "poisson_graph-1.2.30.tar.gz": b"x", "poisson_graph-1.2.2.tar.gz": b"y"},
            {},
            1,
            "0",
            None,
        ),
        (
            {**BUILT, SDIST: b"another sdist"},
            {},
            1,
            "0",
            f"{SDIST}: built {sha256_of(b'the sdist')}",
        ),
        (BUILT, {WHEEL: "0" * 64}, 1, "0", f"its index records {'0' * 64}"),
        ({WHEEL: b"the wheel"}, {}, 1, "0", f"does not list ['{SDIST}']"),
        (
            {**BUILT, "poisson_graph-1.2.3-py3-none-manylinux_2_17_x86_64.whl": b"z"},
            {},
            1,
            "0",
            "which the build did not make",
        ),
        (BUILT, {}, 1_000_000, "0.004", "within a budget of 0.004 minutes"),
    ],
    ids=[
        "equal",
        "listed-on-the-third-ask",
        "other-versions-left-alone",
        "a-served-file-differs",
        "the-index-records-another-hash",
        "a-file-not-listed-asked-once",
        "a-file-the-build-did-not-make",
        "never-listed-within-the-budget",
    ],
)
def test_the_files_testpypi_serves_are_held_to_the_built_ones_by_sha_256(
    served: dict[str, bytes],
    recorded: dict[str, str],
    from_ask: int,
    wait_minutes: str,
    refused: str | None,
    tmp_path: Path,
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    for name, data in BUILT.items():
        (dist / name).write_bytes(data)
    index = Index(served, recorded, from_ask)
    try:
        done = subprocess.run(
            [sys.executable, "-c", the_testpypi_files_script()],
            env={
                **os.environ,
                "VERSION": "1.2.3",
                "DIST": str(dist),
                "INDEX": index.url,
                "WAIT_MINUTES": wait_minutes,
                "PAUSE_SECONDS": "0.05",
            },
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        index.server.shutdown()
    if refused is None:
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"ask {from_ask}," in done.stdout
        for name, data in BUILT.items():
            assert (
                f"sha256 {sha256_of(data)}  {name}: TestPyPI serves the built file" in done.stdout
            )
    else:
        assert done.returncode == 1, done.stdout + done.stderr
        assert refused in done.stdout + done.stderr


def test_testpypi_check_waits_20_minutes_asking_every_30_s_within_its_job_timeout() -> None:
    job = jobs(RELEASE)["testpypi-check"]
    step = step_running("testpypi-check", '"$TESTPYPI_FILES"')
    assert env_of(step) == {
        "INDEX": "https://test.pypi.org/simple/",
        "WAIT_MINUTES": "20",
        "PAUSE_SECONDS": "30",
    }
    timeout = re.search(r"(?m)^    timeout-minutes: (\d+)$", job)
    assert timeout and int(timeout.group(1)) >= 20 + 10
    script = run_of(step)
    assert 'DIST="$RUNNER_TEMP/dist"' in script and "set -o pipefail" in script
    install = steps(job).index(step_running("testpypi-check", "pip install"))
    assert steps(job).index(step) < install


def test_pypi_holds_the_files_it_uploads_to_testpypi_s_before_the_upload() -> None:
    job = jobs(RELEASE)["pypi"]
    all_steps = steps(job)
    download = next(i for i, s in enumerate(all_steps) if "actions/download-artifact@" in s)
    assert "run-id: ${{ needs.pypi-ready.outputs.run-id }}" in all_steps[download]
    assert re.search(r"(?m)^          path: dist/$", all_steps[download])
    step = step_running("pypi", '"$TESTPYPI_FILES"')
    assert env_of(step) == {
        "INDEX": "https://test.pypi.org/simple/",
        "WAIT_MINUTES": "0",
        "PAUSE_SECONDS": "30",
    }
    assert "DIST=dist" in run_of(step) and "set -o pipefail" in run_of(step)
    publish = next(i for i, s in enumerate(all_steps) if "pypa/gh-action-pypi-publish@" in s)
    assert download < all_steps.index(step) < publish
    assert not re.search(r"(?m)^        if:", step)


# --- pip's own ask, tried again until it gets the version --------------------------------------------------

# Each step that runs pip: what it runs, the index that answers it (its name and address, none for
# PyPI, pip's default), and the python that runs pip, under the test's folder.
PIP_STEPS = {
    "testpypi-check": (
        "pip install",
        "TestPyPI",
        "https://test.pypi.org/simple/",
        "runner/clean/bin/python",
    ),
    "examples-check": ("pip download", "TestPyPI", "https://test.pypi.org/simple/", "bin/python"),
    "pypi-check": ("pip install", "PyPI", None, "runner/clean/bin/python"),
}

# Stands in for `python` on the runner's PATH and, copied by `python -m venv`, for the fresh
# environment's python and its `poisson-graph`. Its pip fails each try before STAND_IN_FOUND_ON (0:
# every try), as pip does when the page it is answered with does not list the version.
STAND_IN_PYTHON = """\
import json, os, shutil, sys
from pathlib import Path

args = sys.argv[1:]
if Path(sys.argv[0]).name == "poisson-graph":
    if args == ["--version"]:
        print("poisson-graph " + os.environ["STAND_IN_VERSION"])
    sys.exit(0)
if args[:1] == ["-c"]:
    os.execv(os.environ["STAND_IN_REAL_PYTHON"], [os.environ["STAND_IN_REAL_PYTHON"], *args])
if args[:2] == ["-m", "venv"]:
    bin_ = Path(args[2]) / "bin"
    bin_.mkdir(parents=True)
    for program in ("python", "poisson-graph"):
        shutil.copy(sys.argv[0], bin_ / program)
    sys.exit(0)
if args == ["-m", "pip", "check"]:
    print("No broken requirements found.")
    sys.exit(0)
if args[:2] == ["-m", "pip"] and args[2] in ("install", "download"):
    log = Path(os.environ["STAND_IN_LOG"])
    with log.open("a", encoding="utf-8") as calls:
        calls.write(json.dumps([sys.argv[0], *args]) + "\\n")
    tries = len(log.read_text(encoding="utf-8").splitlines())
    found_on = int(os.environ["STAND_IN_FOUND_ON"])
    if found_on == 0 or tries < found_on:
        print("ERROR: No matching distribution found for " + args[-1])
        sys.exit(1)
    if args[2] == "download":
        dest = Path(args[args.index("--dest") + 1])
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "poisson_graph-1.2.3-py3-none-any.whl").write_bytes(b"the wheel")
    sys.exit(0)
sys.exit(f"the stand-in for python was not asked for {args}")
"""


def wait_minutes_of(step: str) -> float:
    """The minutes a step's `env:` gives its wait, or 0 for a step with no wait."""
    if not re.search(r"(?m)^        env:\n", step):
        return 0.0
    return float(env_of(step).get("WAIT_MINUTES", "0"))


def run_pip_step(
    job: str, tmp_path: Path, found_on: int, wait_minutes: str
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Runs the step of the job that runs pip, as the runner would, with pip stood in for; returns
    the run and each pip call it made, the python that ran it first."""
    step = step_running(job, PIP_STEPS[job][0])
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    python = bin_ / "python"
    python.write_text(f"#!{sys.executable}\n" + STAND_IN_PYTHON, encoding="utf-8")
    # the old loops paused with `sleep 30`; this one returns at once, so a loop the step still has
    # runs to its end here in no time
    sleep = bin_ / "sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    for program in (python, sleep):
        program.chmod(0o755)
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    step_env = env_of(step) if re.search(r"(?m)^        env:\n", step) else {}
    until_served = workflow_script("UNTIL_SERVED")
    env = {
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_REF_NAME": "v1.2.3",
        "GITHUB_ENV": str(tmp_path / "github_env"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        **step_env,
        "WAIT_MINUTES": wait_minutes,
        "PAUSE_SECONDS": "0.05",
        **({"UNTIL_SERVED": until_served} if until_served else {}),
        "STAND_IN_REAL_PYTHON": sys.executable,
        "STAND_IN_LOG": str(tmp_path / "pip_calls"),
        "STAND_IN_FOUND_ON": str(found_on),
        "STAND_IN_VERSION": "1.2.3",
    }
    done = run_bash(run_of(step), env)
    log = tmp_path / "pip_calls"
    calls = (
        [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        if log.exists()
        else []
    )
    return done, calls


@pytest.mark.parametrize("job", sorted(PIP_STEPS))
@pytest.mark.parametrize("found_on", [1, 3], ids=["first-try", "third-try"])
def test_each_pip_step_tries_again_until_pip_gets_the_version_without_pip_s_cache(
    job: str, found_on: int, tmp_path: Path
) -> None:
    _, index_name, index_url, runs_pip = PIP_STEPS[job]
    done, calls = run_pip_step(job, tmp_path, found_on, wait_minutes="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert len(calls) == found_on
    for call in calls:
        assert call[0] == str(tmp_path / runs_pip)
        assert "--no-cache-dir" in call
        assert call[-1] == "poisson-graph==1.2.3"
        if index_url is None:
            assert not any(
                arg.startswith("--index-url") or arg.startswith("--extra-index-url") for arg in call
            )
        else:
            assert call[call.index("--index-url") + 1] == index_url
    assert f"pip got poisson-graph 1.2.3 from {index_name}: try {found_on}," in done.stdout
    if job == "examples-check":
        assert (tmp_path / "runner" / "candidate" / "poisson_graph-1.2.3-py3-none-any.whl").exists()
        assert (tmp_path / "github_env").read_text(encoding="utf-8") == "CANDIDATE=1.2.3\n"
    else:
        assert "poisson-graph 1.2.3" in (tmp_path / "summary").read_text(encoding="utf-8")


@pytest.mark.parametrize("job", sorted(PIP_STEPS))
def test_each_pip_step_fails_with_a_clear_line_when_its_budget_runs_out(
    job: str, tmp_path: Path
) -> None:
    # Each try starts a Python. With a budget of three seconds a second try follows on a machine
    # that is slow to start a program.
    index_name = PIP_STEPS[job][1]
    done, calls = run_pip_step(job, tmp_path, found_on=0, wait_minutes="0.05")
    assert done.returncode == 1, done.stdout + done.stderr
    assert len(calls) >= 2
    line = f"::error::pip did not get poisson-graph 1.2.3 from {index_name}: tried {len(calls)} times over"
    assert line in done.stdout + done.stderr
    assert "every 0.05 s, within a budget of 0.05 minutes" in done.stdout + done.stderr
    assert not (tmp_path / "summary").exists()


@pytest.mark.parametrize(
    ("job", "minutes"),
    [("testpypi-check", "12"), ("examples-check", "20"), ("pypi-check", "20")],
)
def test_each_pip_step_waits_its_minutes_every_30_s_within_its_job_timeout(
    job: str, minutes: str
) -> None:
    text, index_name, _, _ = PIP_STEPS[job]
    step = step_running(job, text)
    assert env_of(step) == {
        "INDEX_NAME": index_name,
        "WAIT_MINUTES": minutes,
        "PAUSE_SECONDS": "30",
    }
    assert re.search(r'(?m)^python -c "\$UNTIL_SERVED" ', run_of(step))
    assert 'export VERSION="$version"' in run_of(step)
    all_steps = steps(jobs(RELEASE)[job])
    timeout = re.search(r"(?m)^    timeout-minutes: (\d+)$", jobs(RELEASE)[job])
    # every wait in the job back to back, and three minutes for the rest: each job's other steps
    # took under a minute at 0.2.2
    assert timeout and int(timeout.group(1)) >= sum(wait_minutes_of(s) for s in all_steps) + 3


# --- the sdist carries the files these tests read --------------------------------------------------------


def test_the_sdist_carries_the_workflow_files_these_tests_read() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    include = project["tool"]["hatch"]["build"]["targets"]["sdist"]["include"]
    for path in (CI, RELEASE):
        assert "/" + path.relative_to(ROOT).as_posix() in include, path.name
