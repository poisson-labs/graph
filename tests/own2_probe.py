"""Run in a fresh interpreter by the tests of the GitHub and trace sources (CS2.7,
CS2.40, CS2.43), started with `-I`: import one module of the adapter, load a source by its import
path, poll it, run `detect`, and print one line of JSON saying what was seen.

It imports nothing but the standard library until it imports the adapter, so the modules it
reports are the adapter's doing. It records every log record at every level and watches for an
import of a partner's module.

    python -I tests/own2_probe.py job.json

The job: `module` (imported first), `spec` and `settings` (a source to load; `observations` in the
settings, as plain values, are made into `Observation`s), `polls` (each `[since, until]`), `pins`
(ask for a pin of every side a returned change offers), and `detect` (`observations` and the
detector's settings).
"""

from __future__ import annotations

import importlib
import json
import logging
import sys
import traceback
from datetime import datetime
from typing import Any

PARTNERS = (
    "datadog",
    "ddtrace",
    "sentry_sdk",
    "ldclient",
    "launchdarkly",
    "launchdarkly_server_sdk",
)


def chain_text(error: BaseException | None) -> str:
    if error is None:
        return ""
    parts = ["".join(traceback.format_exception(error))]
    seen: list[BaseException] = []
    todo: list[BaseException | None] = [error]
    while todo:
        current = todo.pop()
        if current is None or any(current is s for s in seen):
            continue
        seen.append(current)
        parts += [repr(current), str(current), repr(getattr(current, "__dict__", {}))]
        todo.append(current.__cause__)
        if not current.__suppress_context__:
            todo.append(current.__context__)
    return "\n".join(parts)


def main() -> None:
    job = json.loads(open(sys.argv[1]).read())
    logs: list[str] = []
    looked_for: list[str] = []
    call_handlers = logging.Logger.callHandlers

    def record_then_call(self: logging.Logger, record: logging.LogRecord) -> None:
        try:
            logs.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass
        logs.append(repr(record.__dict__))
        if record.exc_info and record.exc_info[1] is not None:
            logs.append(chain_text(record.exc_info[1]))
        call_handlers(self, record)

    logging.Logger.callHandlers = record_then_call  # type: ignore[method-assign]
    logging.Logger.isEnabledFor = lambda self, level: True  # type: ignore[method-assign]

    class Watch:
        def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
            if name.split(".")[0] in PARTNERS:
                looked_for.append(name)
            return None

    sys.meta_path.insert(0, Watch())  # type: ignore[arg-type]

    out: dict[str, Any] = {
        "stdlib": sorted(sys.stdlib_module_names),
        "results": [],
        "pins": [],
        "detected": None,
    }
    before = set(sys.modules)
    import poisson_graph as pu

    try:
        importlib.import_module(job["module"])
        out["import_error"] = None
    except Exception as failed:  # noqa: BLE001
        out["import_error"] = chain_text(failed)
    out["after_import"] = sorted(set(sys.modules) - before)

    def made(items: list[dict[str, Any]]) -> list[Any]:
        otel = importlib.import_module("poisson_graph.otel")
        return [
            otel.Observation(**{**item, "at": datetime.fromisoformat(item["at"])}) for item in items
        ]

    loaded = None
    out["load_error"] = None
    if job.get("spec"):
        settings = dict(job.get("settings", {}))
        try:
            if "observations" in settings:
                settings["observations"] = made(settings["observations"])
            loaded = pu.load_source(job["spec"], settings=settings)
        except Exception as failed:  # noqa: BLE001
            out["load_error"] = chain_text(failed)

    for since_text, until_text in job.get("polls", []) if loaded is not None else []:
        intake = pu.run_poll(
            loaded,
            since=datetime.fromisoformat(since_text),
            until=datetime.fromisoformat(until_text),
        )
        out["results"].append(
            {
                "changes": [pu.to_json(c) for c in intake.changes],
                "error": None if intake.error is None else str(intake.error),
                "error_text": chain_text(intake.error),
                "covered": intake.covered is not None,
            }
        )
        if job.get("pins"):
            for change in intake.changes:
                for side in sorted(change.pinnable):
                    try:
                        pin = pu.run_pin(loaded, change=change, side=side)
                    except Exception as failed:  # noqa: BLE001
                        out["pins"].append({"error": chain_text(failed)})
                    else:
                        out["pins"].append(None if pin is None else [pin.side, pin.kind, pin.ref])

    if job.get("detect"):
        settings = dict(job["detect"])
        otel = importlib.import_module("poisson_graph.otel")
        result = otel.detect(made(settings.pop("observations")), **settings)
        out["detected"] = [pu.to_json(c) for c in result.changes]

    out["after_calls"] = sorted(set(sys.modules) - before)
    out["logs"] = logs
    out["looked_for"] = looked_for
    print(json.dumps(out))


if __name__ == "__main__":
    main()
