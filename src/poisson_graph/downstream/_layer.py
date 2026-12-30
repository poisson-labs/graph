"""The run layer, `poisson.run_layer/1`: its bytes, its reader and its writer.

One file of recorded runs, each reduced to three values: the scenario, the time and the names
of the tools the run called. It holds no content. Its `observes` is always `["tool"]`:
the writer writes nothing else and the reader takes nothing else.

The writer checks every value before it touches the disk, merges entries equal in scenario, time
and tools, keeps its folder out of git with an ignore file holding `*`, takes only a
folder that is the layer's own, and writes through a temporary file and one rename. Two writers
may work at once: each has a temporary file of its own.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from poisson_graph import NewerFormat

from ._objects import (
    LAYER_FORMAT,
    LAYER_OBSERVES,
    MAX_LAYER_RUNS,
    LayerError,
    LayerRun,
    RunLayer,
    carry_id,
)
from ._text import dumps, moment, need_absolute, need_utc, seal, sealed_id, when

_SCHEMA = re.compile(r"poisson\.run_layer/(0|[1-9][0-9]{0,8})")
_MAJOR = 1
_KEYS = ("schema", "id", "system", "environment", "observes", "core_changed_at", "runs")
_RUN_KEYS = ("scenario", "at", "tools", "count")
IGNORE_NAME = ".gitignore"
_IGNORE_TEXT = "*\n"
_TEMPORARY = re.compile(r"\.poisson-[0-9a-f]{16}\.tmp")

Entry = tuple[str, datetime, tuple[str, ...]]


# --- values to bytes ----------------------------------------------------------------------------


def _checked(
    system: object, environment: object, core_changed_at: object, runs: object
) -> tuple[str, str, datetime | None, list[tuple[Entry, int]]]:
    """Every value of a layer, checked, with equal entries merged and all of them in order.
    Nothing is read or written. A value that fails is `ValueError` or `TypeError`."""
    if not isinstance(system, str):
        raise TypeError("system is not a text")
    if not isinstance(environment, str):
        raise TypeError("environment is not a text")
    if core_changed_at is not None:
        need_utc(core_changed_at, "core_changed_at")
    if isinstance(runs, (str, bytes)) or not isinstance(runs, Iterable):
        raise TypeError("runs is not an iterable of LayerRun")
    merged: dict[Entry, int] = {}
    total = 0
    for run in runs:
        if not isinstance(run, LayerRun):
            raise TypeError("runs holds something that is not a LayerRun")
        if not isinstance(run.scenario, str):
            raise TypeError("a run's scenario is not a text")
        at = need_utc(run.at, "a run's time")
        if isinstance(run.tools, (str, bytes)) or not isinstance(run.tools, Iterable):
            raise TypeError("a run's tools is not a list of texts")
        tools = tuple(run.tools)
        if not all(isinstance(tool, str) for tool in tools):
            raise TypeError("a run's tools holds something that is not a text")
        if isinstance(run.count, bool) or not isinstance(run.count, int):
            raise TypeError("a run's count is not a whole number")
        if run.count < 1:
            raise ValueError("a run's count is below 1")
        total += run.count
        if total > MAX_LAYER_RUNS:
            raise ValueError(f"the runs count more than {MAX_LAYER_RUNS} in all")
        key = (run.scenario, at, tuple(sorted(set(tools))))
        merged[key] = merged.get(key, 0) + run.count
    entries = sorted(merged.items(), key=lambda item: item[0])
    held = core_changed_at if isinstance(core_changed_at, datetime) else None
    return system, environment, held, entries


def _text(
    system: str,
    environment: str,
    core_changed_at: datetime | None,
    entries: list[tuple[Entry, int]],
) -> str:
    return seal(
        dumps(
            {
                "schema": LAYER_FORMAT,
                "id": "",
                "system": system,
                "environment": environment,
                "observes": list(LAYER_OBSERVES),
                "core_changed_at": when(core_changed_at),
                "runs": [
                    {"scenario": scenario, "at": when(at), "tools": list(tools), "count": count}
                    for (scenario, at, tools), count in entries
                ],
            }
        )
    )


def layer_text(layer: RunLayer) -> str:
    """The layer's bytes: the same for the same runs handed over in any order and split any
    way."""
    if not isinstance(layer, RunLayer):
        raise TypeError("the document is not a RunLayer")
    return _text(*_checked(layer.system, layer.environment, layer.core_changed_at, layer.runs))


def layer_id(layer: RunLayer) -> str:
    text = layer_text(layer)
    found = sealed_id(text, LAYER_FORMAT)
    assert found is not None
    return found


# --- bytes to values ----------------------------------------------------------------------------


def _damaged() -> LayerError:
    return LayerError("damaged", "the run layer is damaged, or is not written in this format")


def is_layer_text(document: object) -> bool:
    """Whether a parsed document says it is a run layer, of any major version."""
    if not isinstance(document, dict):
        return False
    schema = document.get("schema")
    return isinstance(schema, str) and _SCHEMA.fullmatch(schema) is not None


def parse_layer(text: str, document: Any = None) -> RunLayer:
    """A run layer from its text. Raises `LayerError` (`damaged`, `too_many_runs`) and the core's
    `NewerFormat`. The id is checked on the text as it was read, so an unknown key is ignored
    and every key of the format must be there."""
    if document is None:
        try:
            document = json.loads(text)
        except (ValueError, RecursionError):
            raise _damaged() from None
    if not isinstance(document, dict):
        raise _damaged()
    schema = document.get("schema")
    matched = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if matched is None:
        raise _damaged()
    if int(matched.group(1)) > _MAJOR:
        raise NewerFormat(
            f"the run layer is written in a newer format than {LAYER_FORMAT}, "
            "which is the one this reader knows"
        )
    if schema != LAYER_FORMAT:
        raise _damaged()
    read_id = sealed_id(text, LAYER_FORMAT)
    if read_id is None or any(key not in document for key in _KEYS):
        raise _damaged()
    system, environment = document["system"], document["environment"]
    if not isinstance(system, str) or not isinstance(environment, str):
        raise _damaged()
    if document["observes"] != list(LAYER_OBSERVES):
        raise _damaged()
    listed = document["runs"]
    if not isinstance(listed, list):
        raise _damaged()
    try:
        changed = document["core_changed_at"]
        core_changed_at = None if changed is None else moment(changed)
        runs: list[LayerRun] = []
        last: Entry | None = None
        total = 0
        for entry in listed:
            if not isinstance(entry, dict) or any(key not in entry for key in _RUN_KEYS):
                raise _damaged()
            scenario, tools, count = entry["scenario"], entry["tools"], entry["count"]
            if not isinstance(scenario, str) or not isinstance(tools, list):
                raise _damaged()
            if not all(isinstance(tool, str) for tool in tools):
                raise _damaged()
            if tools != sorted(set(tools)):
                raise _damaged()
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                raise _damaged()
            key = (scenario, moment(entry["at"]), tuple(tools))
            if last is not None and not last < key:
                raise _damaged()
            last = key
            total += count
            runs.append(LayerRun(scenario=scenario, at=key[1], tools=key[2], count=count))
    except ValueError:
        raise _damaged() from None
    if total > MAX_LAYER_RUNS:
        raise LayerError("too_many_runs", f"the run layer counts more than {MAX_LAYER_RUNS} runs")
    layer = RunLayer(
        system=system, environment=environment, core_changed_at=core_changed_at, runs=tuple(runs)
    )
    carry_id(layer, read_id)
    return layer


def read_file(path: str) -> RunLayer:
    """The layer at an absolute path already checked."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except (FileNotFoundError, NotADirectoryError):
        raise LayerError("not_found", "there is no run layer at the path given") from None
    except OSError:
        raise LayerError("damaged", "the run layer could not be read") from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise _damaged() from None
    return parse_layer(text)


def read_layer(path: str | os.PathLike[str]) -> RunLayer:
    """Read a run layer from an absolute path. Raises `LayerError` with `not_found`, `damaged`
    or `too_many_runs`, and the core's `NewerFormat` for a newer major. Whether the layer is this
    system's and this environment's is `downstream`'s to check: this reader is given no setup."""
    return read_file(need_absolute(path, "path"))


# --- the writer ---------------------------------------------------------------------------------


def _not_own() -> LayerError:
    return LayerError(
        "folder_not_own",
        "the run layer's folder holds other things: the writer takes only a folder of the "
        "layer's own, because it keeps that whole folder out of git",
    )


def _is_ignore_file(path: str) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read() in (b"*", b"*\n")
    except OSError:
        return False


def _put(folder: str, text: str, place: Callable[[str], None]) -> None:
    """Write a temporary file of this call's own in the folder, and have `place` put it where it
    belongs. No other writer can open the file: its name is new, and it is opened only where no
    file has that name. It is gone when this ends, however it ends."""
    temporary = os.path.join(folder, f".poisson-{os.urandom(8).hex()}.tmp")
    try:
        with open(temporary, "x", encoding="utf-8", newline="") as handle:
            handle.write(text)
        place(temporary)
    except FileExistsError:
        raise  # the file with that name is another writer's
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _put_ignore_file(folder: str) -> None:
    """The ignore file, whole from the moment it is there, so that another writer who looks finds
    it whole. One that another writer has put there meanwhile is left as it is."""
    ignore = os.path.join(folder, IGNORE_NAME)

    def place(temporary: str) -> None:
        try:
            os.link(temporary, ignore)
        except FileExistsError:
            pass
        except OSError:  # a disk that makes no hard link
            with open(ignore, "w", encoding="utf-8", newline="") as handle:
                handle.write(_IGNORE_TEXT)
        os.unlink(temporary)

    _put(folder, _IGNORE_TEXT, place)


def write_layer(
    path: str | os.PathLike[str],
    *,
    system: str,
    environment: str,
    core_changed_at: datetime | None,
    runs: Iterable[LayerRun],
) -> str:
    """Write a run layer whole, and return its id.

    Every value is checked before anything is written. The layer's folder is made when it is
    not there, and must otherwise be the layer's own: empty, holding only a file of the layer's
    name, or already holding an ignore file whose whole content is `*` (`LayerError`,
    `folder_not_own`, otherwise, with nothing written). The ignore file is written before the
    layer, and the layer through a temporary file and one rename in the same folder. The temporary
    file is this call's alone, so the id returned is that of the bytes this call put in place."""
    target = os.path.normpath(need_absolute(path, "path"))
    text = _text(*_checked(system, environment, core_changed_at, runs))
    read_id = sealed_id(text, LAYER_FORMAT)
    assert read_id is not None
    folder, name = os.path.split(target)
    if not name or name == IGNORE_NAME:
        raise ValueError("path does not name a file for the run layer")
    try:
        held = set(os.listdir(folder))
    except FileNotFoundError:
        os.makedirs(folder, exist_ok=True)
        held = set(os.listdir(folder))
    except OSError:
        raise _not_own() from None
    if name in held and os.path.isdir(target):
        raise _not_own()
    if IGNORE_NAME in held:
        if not _is_ignore_file(os.path.join(folder, IGNORE_NAME)):
            raise _not_own()
    elif any(entry != name and _TEMPORARY.fullmatch(entry) is None for entry in held):
        raise _not_own()
    else:
        _put_ignore_file(folder)
    _put(folder, text, lambda temporary: os.replace(temporary, target))
    return read_id
