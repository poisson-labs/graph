"""Bytes and plain checks shared by the run layer and the envelope.

A document's text follows the system map's byte rules: one line, ASCII with escapes, times in
UTC with a `Z`. Its id is made as the map's is: the first 16 hexadecimal characters of the
SHA-256 of the text with the id's 16 characters removed.

The checks here touch nothing but the values they are given: no file, no folder, no program
(DWN1.32). No refusal's words repeat the value refused.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Any

_ID_AT = '"id": "'
_BEGINS = re.compile(r'\{"schema": "([^"\\]*)", "id": "([0-9a-f]{16})", ')
#: The name rule for a repo. No name holds a colon.
_REPO = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_ZERO = timedelta(0)


# --- text and ids -------------------------------------------------------------------------------


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def text_id(blank: str) -> str:
    """The id of a text whose id is not yet written in."""
    return hashlib.sha256(blank.encode("utf-8")).hexdigest()[:16]


def seal(blank: str) -> str:
    """A text whose id is empty, with its id written in."""
    start = blank.index(_ID_AT) + len(_ID_AT)
    return blank[:start] + text_id(blank) + blank[start:]


def sealed_id(text: str, schema: str) -> str | None:
    """The id a text carries when it begins with this schema and the id is the text's own;
    `None` otherwise."""
    begins = _BEGINS.match(text)
    if begins is None or begins.group(1) != schema:
        return None
    start = begins.start(2)
    if text_id(text[:start] + text[start + 16 :]) != begins.group(2):
        return None
    return begins.group(2)


def whole_characters(text: str) -> str:
    """A path as the answer writes it: each half of a surrogate pair in it is written as U+FFFD.
    Python holds each byte of a file's name that is not UTF-8 as such a half, and strict JSON has
    no way to write one. Two paths can be written alike, so none is looked up by this text."""
    return "".join("\N{REPLACEMENT CHARACTER}" if "\ud800" <= ch <= "\udfff" else ch for ch in text)


def when(moment: datetime | None) -> str | None:
    """A time as the system map writes it: ISO 8601 in UTC with a `Z`, and a fraction only when
    it is not zero."""
    if moment is None:
        return None
    return moment.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


def moment(value: object) -> datetime:
    """A time read from a document: text in UTC written with a `Z`. Raises `ValueError`."""
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("not a time in UTC written with a Z")
    read = datetime.fromisoformat(value[:-1])
    if read.tzinfo is not None:
        raise ValueError("not a time in UTC written with a Z")
    return read.replace(tzinfo=UTC)


# --- checks on arguments alone ------------------------------------------------------------------


def is_utc(value: object) -> bool:
    return isinstance(value, datetime) and value.utcoffset() == _ZERO


def need_utc(value: object, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} is not a datetime")
    if not is_utc(value):
        raise ValueError(f"{name} is not a timezone-aware datetime in UTC")
    return value


def need_absolute(value: object, name: str) -> str:
    """A path argument as text. It must be absolute: no function here reads the
    process's current folder."""
    if isinstance(value, (bytes, bytearray)) or not isinstance(value, (str, os.PathLike)):
        raise TypeError(f"{name} is not a path")
    path = os.fspath(value)
    if not isinstance(path, str):
        raise TypeError(f"{name} is not a path written as text")
    if "\x00" in path:
        raise ValueError(f"{name} is not a path")
    if not os.path.isabs(path):
        raise ValueError(f"{name} is not an absolute path")
    return path


def need_repo_name(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} is not a text")
    if _REPO.fullmatch(value) is None:
        raise ValueError(
            f"{name} is not a repo's name: lowercase letters, digits, '.', '_' and '-', "
            "at most 64, beginning with a letter or a digit"
        )
    return value


def need_commit_name(value: object, name: str) -> str:
    """A commit's name is checked before git sees it."""
    if not isinstance(value, str):
        raise TypeError(f"{name} is not a text")
    if not value or value.startswith("-") or any(ch in value for ch in "\x00\n\r"):
        raise ValueError(
            f"{name} is not a commit's name: it is empty, begins with a dash, or holds a NUL "
            "or a line break"
        )
    return value


def need_pair_path(value: object, name: str) -> str:
    """A pair's path: relative to its repo's root, `/` between parts, and no empty part,
    no `.` part and no `..` part."""
    if not isinstance(value, str):
        raise TypeError(f"{name} is not a text")
    parts = value.split("/")
    if not value or value.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise ValueError(
            f"{name} is not a path under a repo's root: it is empty, begins with a slash, or "
            "has an empty part, a '.' part or a '..' part"
        )
    return value
