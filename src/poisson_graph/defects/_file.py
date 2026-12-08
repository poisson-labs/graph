"""The landings document, `poisson-graph.landings/1`: one JSON object on one line.

`to_json` writes every key, sorted, in ASCII, with no newline at the end, so equal documents
give the same bytes. `from_json` is strict: a key the format does not list is refused at every
level, and so are a missing key, a value of the wrong type and whatever the records themselves
refuse. The format has no key for a title, a body or a person's name, and a strict reader keeps
it so: nothing a writer adds can ride along unseen.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from .. import NewerFormat
from ._records import (
    DEFECTS_FORMAT,
    Document,
    InvalidLanding,
    Landing,
    Paths,
    Release,
    RepairRef,
    Rewrite,
)

_FORMAT_NAME, _, _MAJOR = DEFECTS_FORMAT.partition("/")
_FORMAT = re.compile(re.escape(_FORMAT_NAME) + r"/([0-9]+)")
_TIME = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,6}))?Z"
)
_NUMBER = re.compile(r"[1-9][0-9]*")

_DOCUMENT_KEYS = frozenset(
    {"format", "repo", "branch", "head", "known", "skipped_files", "releases", "landings"}
)
_RELEASE_KEYS = frozenset({"tag", "at", "landing"})
_LANDING_KEYS = frozenset(
    {"id", "at", "pr", "commits", "fix_signal", "repairs", "reverts", "paths", "rewrites", "nodes"}
)
_REF_KEYS = frozenset({"repo", "number"})
_PATHS_KEYS = frozenset({"product", "tests_ci", "docs"})
_REWRITE_KEYS = frozenset({"target", "class", "lines"})


# --- writing --------------------------------------------------------------------------------------


def _time_text(moment: datetime) -> str:
    """RFC 3339 in UTC with a Z: whole seconds, or six digits of fraction when there is one."""
    return moment.replace(tzinfo=None).isoformat() + "Z"


def _landing_value(landing: Landing) -> dict[str, Any]:
    return {
        "id": landing.id,
        "at": _time_text(landing.at),
        "pr": landing.pr,
        "commits": list(landing.commits),
        "fix_signal": landing.fix_signal,
        "repairs": [{"repo": ref.repo, "number": ref.number} for ref in landing.repairs],
        "reverts": list(landing.reverts),
        "paths": {
            "product": landing.paths.product,
            "tests_ci": landing.paths.tests_ci,
            "docs": landing.paths.docs,
        },
        "rewrites": [
            {"target": rewrite.target, "class": rewrite.cls, "lines": rewrite.lines}
            for rewrite in landing.rewrites
        ],
        "nodes": list(landing.nodes),
    }


def to_json(document: Document) -> str:
    """The document as one line of JSON, the same text for equal documents."""
    if not isinstance(document, Document):
        raise TypeError("to_json takes a Document")
    value = {
        "format": DEFECTS_FORMAT,
        "repo": document.repo,
        "branch": document.branch,
        "head": document.head,
        "known": {str(number): status for number, status in document.known},
        "skipped_files": document.skipped_files,
        "releases": [
            {"tag": release.tag, "at": _time_text(release.at), "landing": release.landing}
            for release in document.releases
        ],
        "landings": [_landing_value(landing) for landing in document.landings],
    }
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


# --- reading --------------------------------------------------------------------------------------


def _object(value: Any, keys: frozenset[str], what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidLanding(f"{what} is not a JSON object")
    for key in sorted(keys):
        if key not in value:
            raise InvalidLanding(f"{what} has no {key}")
    if len(value) != len(keys):
        raise InvalidLanding(f"{what} holds a key the format does not list")
    return value


def _list(value: Any, what: str) -> list[Any]:
    if not isinstance(value, list):
        raise InvalidLanding(f"{what} is not a list")
    return value


def _time(value: Any, what: str) -> datetime:
    matched = _TIME.fullmatch(value) if isinstance(value, str) else None
    if matched is None:
        raise InvalidLanding(f"{what} is not an RFC 3339 time in UTC with a Z")
    year, month, day, hour, minute, second = (int(part) for part in matched.groups()[:6])
    fraction = (matched.group(7) or "").ljust(6, "0")
    try:
        return datetime(year, month, day, hour, minute, second, int(fraction), tzinfo=UTC)
    except ValueError as failed:
        raise InvalidLanding(f"{what} is not a time") from failed


def _known(value: Any) -> tuple[tuple[int, str], ...]:
    if not isinstance(value, dict):
        raise InvalidLanding("known is not a JSON object")
    pairs: list[tuple[int, str]] = []
    for key, status in value.items():
        if _NUMBER.fullmatch(key) is None:
            raise InvalidLanding("a key of known is not a number in decimal text")
        try:
            pairs.append((int(key), status))
        except ValueError as failed:
            raise InvalidLanding("a key of known is not a number this reader can hold") from failed
    return tuple(sorted(pairs, key=lambda pair: pair[0]))


def _read_release(value: Any) -> Release:
    held = _object(value, _RELEASE_KEYS, "a release")
    return Release(tag=held["tag"], at=_time(held["at"], "a release's at"), landing=held["landing"])


def _read_ref(value: Any) -> RepairRef:
    held = _object(value, _REF_KEYS, "a repair ref")
    return RepairRef(repo=held["repo"], number=held["number"])


def _read_rewrite(value: Any) -> Rewrite:
    held = _object(value, _REWRITE_KEYS, "a rewrite")
    return Rewrite(target=held["target"], cls=held["class"], lines=held["lines"])


def _read_landing(value: Any) -> Landing:
    held = _object(value, _LANDING_KEYS, "a landing")
    paths = _object(held["paths"], _PATHS_KEYS, "a landing's paths")
    return Landing(
        id=held["id"],
        at=_time(held["at"], "a landing's at"),
        pr=held["pr"],
        commits=tuple(_list(held["commits"], "a landing's commits")),
        fix_signal=held["fix_signal"],
        repairs=tuple(_read_ref(ref) for ref in _list(held["repairs"], "a landing's repairs")),
        reverts=tuple(_list(held["reverts"], "a landing's reverts")),
        paths=Paths(product=paths["product"], tests_ci=paths["tests_ci"], docs=paths["docs"]),
        rewrites=tuple(
            _read_rewrite(rewrite) for rewrite in _list(held["rewrites"], "a landing's rewrites")
        ),
        nodes=tuple(_list(held["nodes"], "a landing's nodes")),
    )


def from_json(text: str) -> Document:
    """Read one landings document. A newer major is refused with `NewerFormat` before anything
    else is read; everything else that is not exactly this format is refused with
    `InvalidLanding`, a key the format does not list included, at every level."""
    if not isinstance(text, str):
        raise InvalidLanding("a landings document is read from text")
    twice = False

    def held_once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        nonlocal twice
        held = dict(pairs)
        twice = twice or len(held) != len(pairs)
        return held

    try:
        value = json.loads(text, object_pairs_hook=held_once)
    except (ValueError, RecursionError) as failed:
        raise InvalidLanding("the text is not one JSON object") from failed
    if not isinstance(value, dict):
        raise InvalidLanding("the text is not one JSON object")

    if "format" not in value:
        raise InvalidLanding("the document has no format")
    named = value["format"]
    matched = _FORMAT.fullmatch(named) if isinstance(named, str) else None
    if matched is None:
        raise InvalidLanding(f"format is not {_FORMAT_NAME}/<n>")
    if matched.group(1).lstrip("0") not in ("", _MAJOR):
        raise NewerFormat(
            f"the document is written in a newer format than {DEFECTS_FORMAT}, "
            "the one this reader knows"
        )
    if named != DEFECTS_FORMAT:
        raise InvalidLanding(f"format is not a format this reader knows ({DEFECTS_FORMAT})")
    if twice:
        raise InvalidLanding("the document holds a key twice")

    held = _object(value, _DOCUMENT_KEYS, "the document")
    return Document(
        repo=held["repo"],
        branch=held["branch"],
        head=held["head"],
        known=_known(held["known"]),
        skipped_files=held["skipped_files"],
        releases=tuple(_read_release(r) for r in _list(held["releases"], "releases")),
        landings=tuple(_read_landing(x) for x in _list(held["landings"], "landings")),
    )
