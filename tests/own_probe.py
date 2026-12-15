"""Run in a fresh interpreter by the tests of our own adapter, started with `-I`:
load one source by its import path, call it, and print one line of JSON saying what was seen.

It imports nothing but the standard library until it imports the adapter, so the modules it
reports are the adapter's doing. Before the adapter is imported it puts a counter around
`hmac.compare_digest`, records every log record at every level, and watches for an import of a
partner's module.

    python -I tests/own_probe.py job.json

The job: `spec` (an import path), `settings`, `calls` (each `{"poll": [since, until]}` or
`{"receive": {"headers": ..., "body": <base64>}}`), and `pins` (ask for a pin of every side a
returned change offers).
"""

from __future__ import annotations

import base64
import hmac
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
    compared: list[int] = []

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

    real_compare = hmac.compare_digest

    def counted_compare(a: Any, b: Any) -> bool:
        compared.append(1)
        return real_compare(a, b)

    hmac.compare_digest = counted_compare  # type: ignore[assignment]

    class Watch:
        def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
            if name.split(".")[0] in PARTNERS:
                looked_for.append(name)
            return None

    sys.meta_path.insert(0, Watch())  # type: ignore[arg-type]

    out: dict[str, Any] = {"stdlib": sorted(sys.stdlib_module_names), "results": [], "pins": []}
    before = set(sys.modules)
    import poisson_graph as pu

    module = job["spec"].split(":")[0]
    try:
        importlib.import_module(module)
        out["import_error"] = None
    except Exception as failed:  # noqa: BLE001
        out["import_error"] = chain_text(failed)
    out["after_import"] = sorted(set(sys.modules) - before)

    loaded = None
    try:
        loaded = pu.load_source(job["spec"], settings=job["settings"])
        out["load_error"] = None
        out["info"] = {
            "name": loaded.info.name,
            "kinds": sorted(loaded.info.kinds),
            "modes": sorted(loaded.info.modes),
            "precision": loaded.info.precision,
            "pins": loaded.info.pins,
            "judges": loaded.info.judges,
        }
    except Exception as failed:  # noqa: BLE001
        out["load_error"] = chain_text(failed)

    for call in job["calls"] if loaded is not None else []:
        if "poll" in call:
            since, until = (datetime.fromisoformat(t) for t in call["poll"])
            intake = pu.run_poll(loaded, since=since, until=until)
        else:
            body = base64.b64decode(call["receive"]["body"])
            intake = pu.run_receive(loaded, headers=call["receive"]["headers"], body=body)
        out["results"].append(
            {
                "changes": [pu.to_json(c) for c in intake.changes],
                "public": [pu.to_json(pu.public(c)) for c in intake.changes],
                "error": None if intake.error is None else str(intake.error),
                "error_text": chain_text(intake.error),
                "refused": [[r.reason, r.invariant] for r in intake.refused],
                "covered": intake.covered is not None,
                "repr": repr(intake),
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

    out["after_calls"] = sorted(set(sys.modules) - before)
    out["logs"] = logs
    out["looked_for"] = looked_for
    out["compared"] = len(compared)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
