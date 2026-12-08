"""Reading a pull request's text: its "Repairs #N" lines, and the fix words in a title.

Both functions take text a person wrote and never raise on what it holds. Neither keeps any of
it: `parse_repairs` returns numbers, repo slugs and a count, `fix_signal` a bool.
"""

from __future__ import annotations

import re

from ._records import FIX_WORDS, Parsed, RepairRef, is_slug

_PART = r"[A-Za-z0-9._-]+"
#: A counted line, once its whitespace and one list marker are off: `Repairs #N` or
#: `Repairs owner/name#N`, one space after the word, one optional full stop at the end.
_COUNTED = re.compile(rf"Repairs ({_PART}/{_PART})?#([1-9][0-9]*)\.?")
#: One list marker: `-` or `*` followed by one or more spaces or tabs.
_MARKER = re.compile(r"[-*][ \t]+")
_FENCE = re.compile(r"`{3,}|~{3,}")
#: The word, in any case, with no ASCII letter, digit or underscore directly before or after.
_WORD = re.compile(r"(?<![A-Za-z0-9_])repairs(?![A-Za-z0-9_])", re.IGNORECASE | re.ASCII)
_HASH_AND_DIGIT = re.compile(r"#[0-9]")
_LETTERS = re.compile(r"[A-Za-z]+")
_FIX = frozenset(FIX_WORDS)
#: Digits read at a time, so a number of any length is read without the interpreter's limit on
#: turning long text into a whole number.
_CHUNK = 1000


def _whole(digits: str) -> int:
    value = 0
    for start in range(0, len(digits), _CHUNK):
        chunk = digits[start : start + _CHUNK]
        value = value * 10 ** len(chunk) + int(chunk)
    return value


def _after_marker(stripped: str) -> str:
    """The text with one leading list marker, and the whitespace after it, taken off."""
    marker = _MARKER.match(stripped)
    return stripped if marker is None else stripped[marker.end() :].lstrip()


def parse_repairs(body: str | None, *, repo: str) -> Parsed:
    """The Repairs lines of a pull request body, and how many lines came close to being one.

    A counted line is exactly `Repairs #N` or `Repairs owner/name#N`, with or without one list
    marker before it and one full stop after it. A ref that names `repo` itself, in any case,
    comes back with `repo=None`; the same ref twice comes back once, in its first spelling.

    A near miss is any other read line that holds the word "repairs", in any case, followed
    later on the line by `#` and a digit: a Repairs line someone meant and wrote wrongly.

    Lines inside a fenced block (three or more backticks or tildes) or a quote (`>`) are not
    read at all. Indentation alone hides nothing.
    """
    if not is_slug(repo):
        raise ValueError("repo is not an owner/name slug")
    if body is None:
        return Parsed(refs=(), near_misses=0)
    if not isinstance(body, str):
        raise ValueError("body is not text or None")

    own = repo.lower()
    refs: list[RepairRef] = []
    seen: set[tuple[str | None, int]] = set()
    near_misses = 0
    fence = ""  # the opening run of an open fenced block, or empty outside one

    for raw in body.split("\n"):
        line = raw[:-1] if raw.endswith("\r") else raw
        stripped = line.strip()

        if fence:
            if len(stripped) >= len(fence) and stripped == fence[0] * len(stripped):
                fence = ""
            continue
        opening = _FENCE.match(stripped)
        if opening is not None:
            fence = opening.group()
            continue

        text = _after_marker(stripped)
        if stripped.startswith(">") or text.startswith(">"):
            continue

        counted = _COUNTED.fullmatch(text)
        if counted is None:
            word = _WORD.search(line)
            if word is not None and _HASH_AND_DIGIT.search(line, word.end()) is not None:
                near_misses += 1
            continue

        named, number = counted.group(1), _whole(counted.group(2))
        other = None if named is None or named.lower() == own else named
        same = (None if other is None else other.lower(), number)
        if same not in seen:
            seen.add(same)
            refs.append(RepairRef(repo=other, number=number))

    return Parsed(refs=tuple(refs), near_misses=near_misses)


def fix_signal(title: str | None) -> bool:
    """Whether a title holds a fix word.

    The title is cut into words, each a longest run of ASCII letters; it is a fix when any
    word, in lower case, is one of `FIX_WORDS`. So "bug-fix", "fix_1" and "Hotfix:" are, and
    "prefix" and "fixture" are not. None is not.
    """
    if title is None:
        return False
    if not isinstance(title, str):
        raise ValueError("title is not text or None")
    return any(word.lower() in _FIX for word in _LETTERS.findall(title))
