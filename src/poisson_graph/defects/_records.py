"""The engine's constants, its one error, and the records it reads and returns.

Every record is frozen, built with keywords only, compared by value and hashable. Each checks
its own fields when it is built and refuses a wrong one with `InvalidLanding`, so a record that
exists is valid. Every sequence field is a tuple, and a whole-number field refuses a bool.

A refusal names the field that was wrong and never shows the value: a value a careless caller
hands in could be a title, a path or a key.

Three forms of text recur. An id is 40 lower-case hex characters. A slug is `owner/name`, each
part one or more of ASCII letters, digits, `-`, `_` and `.`. A name (a branch, a tag, a node id)
is 1 to 255 printable characters, none of them a space, so no name can hold a sentence.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from .. import ChangeError

DEFECTS_FORMAT: str = "poisson-graph.landings/1"
BASES: tuple[str, ...] = ("labeled", "revert", "inferred", "confirmed")
CLASSES: tuple[str, ...] = ("product", "tests_ci", "docs")
FAMILIES: tuple[str, ...] = ("labeled", "revert", "inferred", "confirmed", "code")
UNRESOLVED_REASONS: tuple[str, ...] = (
    "self",
    "issue",
    "not_merged",
    "not_on_branch",
    "later",
    "unknown",
    "other_repo",
)
FIX_WORDS: tuple[str, ...] = (
    "bug",
    "correct",
    "corrects",
    "crash",
    "fix",
    "fixed",
    "fixes",
    "hotfix",
    "regression",
    "repair",
    "repairs",
    "restate",
)

#: What a number a Repairs line names can be, when no landing carries it.
STATUSES: tuple[str, ...] = ("pull_merged", "pull_unmerged", "issue")
#: The group of a landing that belongs to no group. No node and no group name may be it.
NO_GROUP = "(none)"
#: The bases an unresolved line can have: an inferred link is never unresolved.
_UNRESOLVED_BASES = ("labeled", "revert", "confirmed")

_NAME_MAX = 255
_PART = r"[A-Za-z0-9._-]+"
_ID = re.compile(r"[0-9a-f]{40}")
_SLUG = re.compile(rf"{_PART}/{_PART}")
_NAMED_NUMBER = re.compile(rf"(?:{_PART}/{_PART})?#[1-9][0-9]*")


class InvalidLanding(ChangeError, ValueError):
    """A record or a landings document was refused."""


# --- the forms of text, and the checks the records share ------------------------------------------


def is_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def is_slug(value: object) -> bool:
    return isinstance(value, str) and _SLUG.fullmatch(value) is not None


def is_name(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= _NAME_MAX
        and value.isprintable()
        and " " not in value
    )


def is_whole(value: object, *, least: int) -> bool:
    """A whole number, at least `least`. A bool is not a whole number."""
    return type(value) is int and value >= least


def _id(value: object, field: str) -> None:
    if not is_id(value):
        raise InvalidLanding(f"{field} is not an id: 40 lower-case hex characters")


def _name(value: object, field: str) -> None:
    if not is_name(value):
        raise InvalidLanding(
            f"{field} is not a name: 1 to {_NAME_MAX} printable characters with no space"
        )


def _whole(value: object, field: str, *, least: int) -> None:
    if not is_whole(value, least=least):
        raise InvalidLanding(f"{field} is not a whole number of {least} or more")


def _tuple(value: object, field: str) -> tuple[object, ...]:
    if not isinstance(value, tuple):
        raise InvalidLanding(f"{field} is not a tuple")
    return value


def _one_of(value: object, allowed: tuple[str, ...], field: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        raise InvalidLanding(f"{field} is not one of: {', '.join(allowed)}")


def _utc(value: object, field: str) -> datetime:
    """The same instant in UTC. A naive datetime is refused, never read as UTC."""
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise InvalidLanding(f"{field} is not a datetime with a time zone")
    try:
        return value.astimezone(UTC)
    except (OverflowError, ValueError) as failed:
        raise InvalidLanding(f"{field} cannot be written in UTC") from failed


def _days(value: object, field: str) -> None:
    if type(value) is not float or not math.isfinite(value) or value < 0.0:
        raise InvalidLanding(f"{field} is not a number of days, 0.0 or more")


# --- what a landing is made of -----------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Paths:
    """Files a landing changed, per class. A class with no file is 0, never absent."""

    product: int
    tests_ci: int
    docs: int

    def __post_init__(self) -> None:
        _whole(self.product, "paths.product", least=0)
        _whole(self.tests_ci, "paths.tests_ci", least=0)
        _whole(self.docs, "paths.docs", least=0)


@dataclass(frozen=True, kw_only=True)
class RepairRef:
    """What one Repairs line names: a number of the same repo (`repo` is None) or of another."""

    repo: str | None
    number: int

    def __post_init__(self) -> None:
        if self.repo is not None and not is_slug(self.repo):
            raise InvalidLanding("a repair ref's repo is not None or an owner/name slug")
        _whole(self.number, "a repair ref's number", least=1)


@dataclass(frozen=True, kw_only=True)
class Rewrite:
    """Lines of an earlier landing that a landing deleted or rewrote, in files of one class."""

    target: str
    cls: str
    lines: int

    def __post_init__(self) -> None:
        _id(self.target, "a rewrite's target")
        _one_of(self.cls, CLASSES, "a rewrite's cls")
        _whole(self.lines, "a rewrite's lines", least=1)


@dataclass(frozen=True, kw_only=True)
class Release:
    """A tag, its time, and the id of the newest landing it holds."""

    tag: str
    at: datetime
    landing: str

    def __post_init__(self) -> None:
        _name(self.tag, "a release's tag")
        object.__setattr__(self, "at", _utc(self.at, "a release's at"))
        _id(self.landing, "a release's landing")


def _same_ref(ref: RepairRef) -> tuple[str | None, int]:
    """What makes two refs the same: the number, and the repo without regard to case."""
    return (None if ref.repo is None else ref.repo.lower(), ref.number)


def _no_ref_twice(refs: tuple[object, ...], field: str) -> None:
    seen: set[tuple[str | None, int]] = set()
    for ref in refs:
        if not isinstance(ref, RepairRef):
            raise InvalidLanding(f"{field} holds something that is not a RepairRef")
        seen.add(_same_ref(ref))
    if len(seen) != len(refs):
        raise InvalidLanding(f"{field} holds the same ref twice")


@dataclass(frozen=True, kw_only=True)
class Landing:
    """One entry on the branch's first-parent line, and what it brought.

    Its title, body and author are not fields: the engine never sees them.
    """

    id: str
    at: datetime
    pr: int | None
    commits: tuple[str, ...]
    fix_signal: bool
    repairs: tuple[RepairRef, ...]
    reverts: tuple[str, ...]
    paths: Paths
    rewrites: tuple[Rewrite, ...]
    nodes: tuple[str, ...]

    def __post_init__(self) -> None:
        _id(self.id, "a landing's id")
        object.__setattr__(self, "at", _utc(self.at, "a landing's at"))
        if self.pr is not None:
            _whole(self.pr, "a landing's pr", least=1)

        commits = _tuple(self.commits, "a landing's commits")
        for commit in commits:
            _id(commit, "a commit of a landing")
        if len(set(commits)) != len(commits):
            raise InvalidLanding("a landing's commits hold the same id twice")
        if self.id not in commits:
            raise InvalidLanding("a landing's commits do not hold its own id")

        if type(self.fix_signal) is not bool:
            raise InvalidLanding("a landing's fix_signal is not a bool")
        _no_ref_twice(_tuple(self.repairs, "a landing's repairs"), "a landing's repairs")

        reverts = _tuple(self.reverts, "a landing's reverts")
        for reverted in reverts:
            _id(reverted, "a reverted commit of a landing")
        if len(set(reverts)) != len(reverts):
            raise InvalidLanding("a landing's reverts hold the same id twice")

        if not isinstance(self.paths, Paths):
            raise InvalidLanding("a landing's paths is not a Paths")

        rewritten: set[tuple[str, str]] = set()
        rewrites = _tuple(self.rewrites, "a landing's rewrites")
        for rewrite in rewrites:
            if not isinstance(rewrite, Rewrite):
                raise InvalidLanding("a landing's rewrites hold something that is not a Rewrite")
            if rewrite.target == self.id:
                raise InvalidLanding("a landing's rewrite names the landing itself")
            rewritten.add((rewrite.target, rewrite.cls))
        if len(rewritten) != len(rewrites):
            raise InvalidLanding("two of a landing's rewrites share a target and a class")

        nodes = _tuple(self.nodes, "a landing's nodes")
        for node in nodes:
            _name(node, "a node of a landing")
            if node == NO_GROUP:
                raise InvalidLanding(f"a node of a landing is {NO_GROUP}")
        if len(set(nodes)) != len(nodes):
            raise InvalidLanding("a landing's nodes hold the same node twice")


def class_of(landing: Landing) -> str:
    """A landing's class: `product` if it changed a product file, else `tests_ci` if it changed
    one of those, else `docs`. A landing that changed no file is `docs`."""
    if landing.paths.product > 0:
        return "product"
    if landing.paths.tests_ci > 0:
        return "tests_ci"
    return "docs"


@dataclass(frozen=True, kw_only=True)
class Document:
    """What a landings file carries: one branch of one repo, oldest landing first."""

    repo: str
    branch: str
    head: str | None
    known: tuple[tuple[int, str], ...]
    skipped_files: int
    releases: tuple[Release, ...]
    landings: tuple[Landing, ...]

    def __post_init__(self) -> None:
        if not is_slug(self.repo):
            raise InvalidLanding("a document's repo is not an owner/name slug")
        _name(self.branch, "a document's branch")
        if self.head is not None:
            _id(self.head, "a document's head")

        previous = 0
        for pair in _tuple(self.known, "a document's known"):
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise InvalidLanding("a document's known holds something that is not a pair")
            number, status = pair
            _whole(number, "a number in a document's known", least=1)
            _one_of(status, STATUSES, "a status in a document's known")
            if number <= previous:
                raise InvalidLanding("a document's known is not sorted by number, each once")
            previous = number

        _whole(self.skipped_files, "a document's skipped_files", least=0)
        for release in _tuple(self.releases, "a document's releases"):
            if not isinstance(release, Release):
                raise InvalidLanding("a document's releases hold something that is not a Release")
        landings = _tuple(self.landings, "a document's landings")
        for landing in landings:
            if not isinstance(landing, Landing):
                raise InvalidLanding("a document's landings hold something that is not a Landing")
        last = self.landings[-1].id if self.landings else None
        if self.head != last:
            raise InvalidLanding("a document's head is not its last landing's id")


# --- what the functions return ------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Parsed:
    """What `parse_repairs` read: the refs in the body's order, and how many lines came close."""

    refs: tuple[RepairRef, ...]
    near_misses: int

    def __post_init__(self) -> None:
        _no_ref_twice(_tuple(self.refs, "refs"), "refs")
        _whole(self.near_misses, "near_misses", least=0)


@dataclass(frozen=True, kw_only=True)
class Link:
    """One landing repairs an earlier one. `days` is the time between them, never below 0.0;
    `cls` is the repairing landing's class."""

    repairing: str
    repaired: str
    basis: str
    days: float
    cls: str

    def __post_init__(self) -> None:
        _id(self.repairing, "a link's repairing")
        _id(self.repaired, "a link's repaired")
        if self.repairing == self.repaired:
            raise InvalidLanding("a link's two landings are the same")
        _one_of(self.basis, BASES, "a link's basis")
        _days(self.days, "a link's days")
        _one_of(self.cls, CLASSES, "a link's cls")


@dataclass(frozen=True, kw_only=True)
class Unresolved:
    """A Repairs line, a revert or a confirmed pair that named something and gave no link.

    `target` is what was named: `#N` or `owner/name#N` for a Repairs line, a commit id for a
    revert, the pair's second id for a confirmed pair.
    """

    repairing: str
    target: str
    basis: str
    reason: str

    def __post_init__(self) -> None:
        _id(self.repairing, "an unresolved line's repairing")
        _one_of(self.basis, _UNRESOLVED_BASES, "an unresolved line's basis")
        _one_of(self.reason, UNRESOLVED_REASONS, "an unresolved line's reason")
        if self.basis == "labeled":
            if not isinstance(self.target, str) or _NAMED_NUMBER.fullmatch(self.target) is None:
                raise InvalidLanding("a labeled unresolved line's target is not #N or owner/name#N")
        else:
            _id(self.target, "an unresolved line's target")


@dataclass(frozen=True, kw_only=True)
class Linked:
    """What `link` found: the links, and the lines that named something and gave none."""

    links: tuple[Link, ...]
    unresolved: tuple[Unresolved, ...]

    def __post_init__(self) -> None:
        for link in _tuple(self.links, "links"):
            if not isinstance(link, Link):
                raise InvalidLanding("links hold something that is not a Link")
        for line in _tuple(self.unresolved, "unresolved"):
            if not isinstance(line, Unresolved):
                raise InvalidLanding("unresolved holds something that is not an Unresolved")


@dataclass(frozen=True, kw_only=True)
class Tally:
    """The counts of one family of links in one group of landings. Counts only: no rate."""

    family: str
    group: str
    landings: int
    matured: int
    repairing: int
    issue_repairs: int
    repaired: int
    repaired_in_window: int
    days: tuple[float, ...]
    observed: tuple[bool, ...]

    def __post_init__(self) -> None:
        _one_of(self.family, FAMILIES, "a tally's family")
        _name(self.group, "a tally's group")
        _whole(self.landings, "a tally's landings", least=0)
        _whole(self.matured, "a tally's matured", least=0)
        _whole(self.repairing, "a tally's repairing", least=0)
        _whole(self.issue_repairs, "a tally's issue_repairs", least=0)
        _whole(self.repaired, "a tally's repaired", least=0)
        _whole(self.repaired_in_window, "a tally's repaired_in_window", least=0)
        days = _tuple(self.days, "a tally's days")
        for entry in days:
            _days(entry, "an entry of a tally's days")
        observed = _tuple(self.observed, "a tally's observed")
        for seen in observed:
            if type(seen) is not bool:
                raise InvalidLanding("an entry of a tally's observed is not a bool")
        if not len(days) == len(observed) == self.landings:
            raise InvalidLanding("a tally's days and observed do not have one entry per landing")


@dataclass(frozen=True, kw_only=True)
class Escape:
    """A repair of something a release had already shipped without it. `release` is the tag."""

    link: Link
    release: str

    def __post_init__(self) -> None:
        if not isinstance(self.link, Link):
            raise InvalidLanding("an escape's link is not a Link")
        _name(self.release, "an escape's release")


@dataclass(frozen=True, kw_only=True)
class Escapes:
    """What `escapes` found: the escapes, and per release the repairs it shipped of what an
    earlier release held."""

    escapes: tuple[Escape, ...]
    shipped: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for escape in _tuple(self.escapes, "escapes"):
            if not isinstance(escape, Escape):
                raise InvalidLanding("escapes hold something that is not an Escape")
        for pair in _tuple(self.shipped, "shipped"):
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise InvalidLanding("shipped holds something that is not a pair")
            tag, count = pair
            _name(tag, "a tag in shipped")
            _whole(count, "a count in shipped", least=0)


# --- checks the functions share ----------------------------------------------------------------


def places_of(landings: object) -> dict[str, int]:
    """Each landing's place: its position in `landings`, by its id. Earlier and later mean this
    order everywhere in the engine, never the landings' times."""
    if not isinstance(landings, tuple | list):
        raise InvalidLanding("landings is not a tuple or a list of Landing")
    places: dict[str, int] = {}
    for place, landing in enumerate(landings):
        if not isinstance(landing, Landing):
            raise InvalidLanding("landings hold something that is not a Landing")
        if landing.id in places:
            raise InvalidLanding("two landings have one id")
        places[landing.id] = place
    return places


def positive(value: object, argument: str) -> int:
    """An argument that must be a positive whole number. Refused with a plain `ValueError`."""
    if type(value) is not int or value < 1:
        raise ValueError(f"{argument} is not a positive whole number")
    return value
