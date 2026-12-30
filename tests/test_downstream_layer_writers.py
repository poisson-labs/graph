"""Two writers of one run layer at the same time, and a writer that is stopped.

Each call of `write_layer` writes a temporary file no other call can open, so the file it puts in
place is the one whose id it returns, whatever another writer does meanwhile. The first tests hold
one writer at a chosen step while another works. The last ones let many writers go at once, in two
processes, on a folder that is not there yet.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from poisson_graph.downstream import _layer
from tests.support.dwn1_kit import reference as ref
from tests.support.dwn1_kit.build import D

AT = datetime(2026, 11, 12, 11, tzinfo=UTC)
WAIT = 20.0
TEMPORARY = re.compile(r"\.poisson-[0-9a-f]{16}\.tmp")


def write(path: Path, count: int) -> str:
    run = D().LayerRun(scenario="refund_request", at=AT, tools=("quote_refund",), count=count)
    written: str = D().write_layer(
        str(path), system="cs-agents", environment="local", core_changed_at=None, runs=[run]
    )
    return written


def text_of(count: int) -> str:
    run = {"scenario": "refund_request", "at": AT, "tools": ["quote_refund"], "count": count}
    text: str = ref.layer_text(system="cs-agents", runs=[run])
    return text


def id_of(count: int) -> str:
    made: str = ref.id_of(text_of(count))
    return made


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


class Held:
    """A writer in a thread of its own, held at the step it reaches until it is let go."""

    def __init__(self, path: Path, count: int) -> None:
        self.at_step, self.go = threading.Event(), threading.Event()
        self.result: Any = None
        self.thread = threading.Thread(target=self._run, args=(path, count), daemon=True)

    def _run(self, path: Path, count: int) -> None:
        try:
            self.result = write(path, count)
        except BaseException as error:
            self.result = error

    def hold(self) -> None:
        """Called in the writer's thread at the step it is to be held at; the first time only."""
        if threading.current_thread() is self.thread and not self.at_step.is_set():
            self.at_step.set()
            assert self.go.wait(WAIT)

    def start(self) -> None:
        self.thread.start()
        assert self.at_step.wait(WAIT), f"the writer never reached the step: {self.result!r}"

    def finish(self) -> Any:
        self.go.set()
        self.thread.join(WAIT)
        assert not self.thread.is_alive()
        return self.result


def before(name: str) -> Callable[[pytest.MonkeyPatch, Held], None]:
    """Hold the writer as it is about to call this function of `os`."""

    def patch(monkeypatch: pytest.MonkeyPatch, held: Held) -> None:
        real = getattr(os, name)

        def inner(*args: Any, **kwargs: Any) -> Any:
            held.hold()
            return real(*args, **kwargs)

        monkeypatch.setattr(os, name, inner)

    return patch


def opened(nth: int) -> Callable[[pytest.MonkeyPatch, Held], None]:
    """Hold the writer when it has opened its nth file for writing and has written nothing."""

    def patch(monkeypatch: pytest.MonkeyPatch, held: Held) -> None:
        seen: list[Any] = []

        def inner(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
            handle = open(file, mode, *args, **kwargs)
            if threading.current_thread() is held.thread and mode[0] in "wx":
                seen.append(file)
                if len(seen) == nth:
                    held.hold()
            return handle

        monkeypatch.setattr(_layer, "open", inner, raising=False)

    return patch


@pytest.fixture
def own(tmp_path: Path) -> Path:
    """A layer already written once."""
    target = tmp_path / "own" / "layer.json"
    write(target, 1)
    return target


@pytest.mark.parametrize("step", [opened(1), before("replace")], ids=["opened", "written"])
def test_a_writer_that_works_while_another_is_held_changes_nothing_for_it(
    step: Any, own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = Held(own, 2)
    step(monkeypatch, first)
    first.start()
    assert write(own, 3) == id_of(3)
    assert own.read_text() == text_of(3), "the second writer's layer is not the one in place"
    assert first.finish() == id_of(2)
    assert own.read_text() == text_of(2), "the first writer's layer is not the one in place"
    assert names(own.parent) == [".gitignore", "layer.json"]


def test_the_layer_put_in_place_is_never_a_file_another_writer_still_writes(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each writer is held with its temporary file open and empty, and they end in turn."""
    first, second = Held(own, 2), Held(own, 3)
    opened(1)(monkeypatch, first)
    first.start()
    opened(1)(monkeypatch, second)
    second.start()
    assert first.finish() == id_of(2) and own.read_text() == text_of(2)
    assert second.finish() == id_of(3) and own.read_text() == text_of(3)
    assert names(own.parent) == [".gitignore", "layer.json"]


@pytest.mark.parametrize(
    "step",
    [before("makedirs"), opened(1), before("link"), opened(2)],
    ids=["no folder yet", "ignore file empty", "ignore file written", "layer file empty"],
)
def test_two_first_writers_of_one_folder_both_write(
    step: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new" / "layer.json"
    first = Held(target, 2)
    step(monkeypatch, first)
    first.start()
    assert write(target, 3) == id_of(3) and target.read_text() == text_of(3)
    assert first.finish() == id_of(2) and target.read_text() == text_of(2)
    assert (target.parent / ".gitignore").read_text() == "*\n"
    assert names(target.parent) == [".gitignore", "layer.json"]


@pytest.mark.parametrize("error", [OSError("stopped"), KeyboardInterrupt()], ids=["error", "stop"])
@pytest.mark.parametrize("at", ["write", "replace"])
def test_a_stopped_writer_leaves_the_old_layer_and_no_temporary_file(
    at: str, error: BaseException, own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(*_args: Any, **_kwargs: Any) -> Any:
        raise error

    def stopped_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        handle = open(file, mode, *args, **kwargs)
        if mode[0] in "wx":
            handle.write('{"schema": ')
            handle.close()
            stop()
        return handle

    if at == "write":
        monkeypatch.setattr(_layer, "open", stopped_open, raising=False)
    else:
        monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(type(error)):
        write(own, 9)
    monkeypatch.undo()
    assert own.read_text() == text_of(1)
    assert names(own.parent) == [".gitignore", "layer.json"]


def test_a_temporary_name_that_is_taken_is_neither_opened_nor_removed(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "urandom", lambda size: b"\x07" * size)
    taken = own.parent / f".poisson-{'07' * 8}.tmp"
    taken.write_text("another writer's")
    with pytest.raises(FileExistsError):
        write(own, 2)
    assert taken.read_text() == "another writer's" and own.read_text() == text_of(1)


def test_the_temporary_file_is_in_the_layer_s_folder_under_a_new_name_each_time(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    moved: list[str] = []
    real = os.replace

    def watch(src: Any, dst: Any) -> None:
        moved.append(os.fspath(src))
        real(src, dst)

    monkeypatch.setattr(os, "replace", watch)
    for count in range(2, 6):
        write(own, count)
    assert {os.path.dirname(path) for path in moved} == {str(own.parent)}
    assert len(set(moved)) == 4 and all(TEMPORARY.fullmatch(os.path.basename(p)) for p in moved)


@pytest.fixture
def umask() -> Iterator[int]:
    kept = os.umask(0o027)
    yield 0o027
    os.umask(kept)


def test_the_files_modes_are_those_a_plain_open_gives(umask: int, tmp_path: Path) -> None:
    target = tmp_path / "new" / "layer.json"
    write(target, 1)
    for path in (target, target.parent / ".gitignore"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o666 & ~umask


def test_a_disk_with_no_hard_links_still_gets_its_ignore_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("this disk makes no hard link")

    monkeypatch.setattr(os, "link", refuse)
    target = tmp_path / "new" / "layer.json"
    assert write(target, 1) == id_of(1)
    assert (target.parent / ".gitignore").read_text() == "*\n"
    assert names(target.parent) == [".gitignore", "layer.json"]


@pytest.mark.parametrize(
    ("held", "taken"),
    [
        ({".poisson-0123456789abcdef.tmp": "*\n"}, True),
        ({".poisson-0123456789abcdef.tmp": "*\n", "notes.md": "mine\n"}, False),
        ({".poisson-notes.tmp": "mine\n"}, False),
        ({".gitignore": ""}, False),
        ({".gitignore": "*.log\n"}, False),
    ],
    ids=["a writer's temporary file", "and a file of someone's", "a like name", "empty", "other"],
)
def test_only_a_writer_s_own_temporary_file_may_stand_in_a_folder_with_no_ignore_file(
    held: dict[str, str], taken: bool, tmp_path: Path
) -> None:
    for name, text in held.items():
        (tmp_path / name).write_text(text)
    target = tmp_path / "layer.json"
    if taken:
        assert write(target, 1) == id_of(1)
        return
    with pytest.raises(D().LayerError) as caught:
        write(target, 1)
    assert caught.value.reason == "folder_not_own"
    assert {path.name: path.read_text() for path in tmp_path.iterdir()} == held


#: One process of writers. It says it is ready, waits for the word, and prints every id returned
#: beside its count, and every reading of the layer that failed.
MANY = """\
import json, sys, threading
from tests.test_downstream_layer_writers import D, Path, write
base, first, folders, threads = Path(sys.argv[1]), *map(int, sys.argv[2:])
said, failed = [], []
def work(slot, folder):
    path = folder / "new" / "layer.json"
    for turn in range(5):
        count = first + slot * 10 + turn
        try:
            said.append((folder.name, count, write(path, count)))
            D().read_layer(str(path))
        except BaseException as error:
            failed.append(repr(error))
print("ready", flush=True); sys.stdin.readline()
for number in range(folders):
    group = [threading.Thread(target=work, args=(s, base / str(number))) for s in range(threads)]
    [one.start() for one in group]; [one.join() for one in group]
print(json.dumps({"said": said, "failed": failed}))
"""


def test_many_writers_in_two_processes_each_get_the_id_of_what_they_wrote(tmp_path: Path) -> None:
    folders, threads = 12, 4
    for number in range(folders):
        (tmp_path / str(number)).mkdir()
    started = [
        subprocess.Popen(
            [sys.executable, "-c", MANY, str(tmp_path), str(first), str(folders), str(threads)],
            cwd=Path(__file__).resolve().parent.parent,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for first in (1000, 2000)
    ]
    for child in started:
        assert child.stdout is not None and child.stdout.readline() == "ready\n"
    for child in started:
        assert child.stdin is not None
        child.stdin.write("go\n")
        child.stdin.flush()
    got = [json.loads(child.communicate(timeout=120)[0]) for child in started]
    assert [one["failed"] for one in got] == [[], []]
    said = [tuple(entry) for one in got for entry in one["said"]]
    assert len(said) == 2 * folders * threads * 5
    assert all(made == id_of(count) for _, count, made in said)
    for number in range(folders):
        folder = tmp_path / str(number) / "new"
        assert names(folder) == [".gitignore", "layer.json"]
        assert (folder / ".gitignore").read_text() == "*\n"
        last = D().read_layer(str(folder / "layer.json"))
        assert (str(number), last.runs[0].count, last.id) in said
