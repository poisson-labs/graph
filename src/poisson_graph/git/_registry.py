"""The registry of repos every source of our own adapter is given.

The product writes one list, `repos`, and gives it to each source. Every source checks the whole
list when it is built, whether or not it reads a key; the checks of a
declared entry that only the setup source needs are in `poisson_graph.setup`.

A refusal is a `ValueError` with one line that names the repo by its registered name and never
by its path. It never shows a path, a ref's name or a value that is not an identifier: any of
them could hold something that must not leave.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

IDENTIFIER_MAX = 200

REPO_KEYS = frozenset({"name", "path", "fetch", "github", "watch", "services", "declared"})
WATCH_KEYS = frozenset({"ref", "environment"})
SERVICE_KEYS = frozenset({"service", "paths", "deploys", "github_environments"})
DECLARED_KEYS = frozenset({"service", "kind", "files", "read", "key"})
DEPLOYS = ("branch", "recorded")

#: Characters git never allows in a ref's name (`git check-ref-format`).
_REF_FORBIDDEN = frozenset(" ~^:?*[\\\x7f")


def is_identifier(value: object) -> bool:
    """An identifier: 1 to 200 characters of printable ASCII, no space, no line break."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= IDENTIFIER_MAX
        and all("\x21" <= ch <= "\x7e" for ch in value)
    )


def is_full_ref(value: object) -> bool:
    """A full ref name that begins `refs/`, by the rules of `git check-ref-format`."""
    if not isinstance(value, str) or not value.startswith("refs/"):
        return False
    if value.endswith(("/", ".")) or ".." in value or "@{" in value or value == "@":
        return False
    if any(ch in _REF_FORBIDDEN or ch < " " for ch in value):
        return False
    parts = value.split("/")
    return len(parts) >= 2 and all(
        part and not part.startswith(".") and not part.endswith(".lock") for part in parts
    )


def is_repo_path(value: object) -> bool:
    """A repo-relative path: not empty, not absolute, with no `..` part."""
    return (
        isinstance(value, str)
        and value != ""
        and not value.startswith("/")
        and ".." not in value.split("/")
    )


def one_form(path: str) -> str:
    """A repo-relative path as git lists it: no `.` part, no doubled slash and no trailing slash,
    so `./conf/id.txt` and `conf//id.txt` are `conf/id.txt`. A path that names nothing once its
    `.` parts are gone (`.`, `./`) is given back as written."""
    return "/".join(part for part in path.split("/") if part not in ("", ".")) or path


def under(path: str, paths: Sequence[str]) -> bool:
    """Whether a file of the repo lies under one of the paths: the path itself, or a file in
    the directory it names. A path is a name, never a pattern. A trailing slash on a watched
    path is ignored, as the map's own rule ignores it."""
    return any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/") for p in paths)


@dataclass(frozen=True)
class Watch:
    ref: str
    environment: str


@dataclass(frozen=True)
class Service:
    service: str
    paths: tuple[str, ...]  # each without a trailing slash; empty means the whole repo
    deploys: str
    #: As given, and not checked here: only the GitHub source reads it, and checks it.
    github_environments: Any = None


@dataclass(frozen=True)
class Repo:
    """One registered repo, checked. `path` is never emitted, logged or put in an exception."""

    name: str
    path: str
    fetch: str | None
    watch: tuple[Watch, ...]
    services: tuple[Service, ...]
    declared: tuple[
        Mapping[str, Any], ...
    ]  # checked for the registry's defects only; the setup source checks the rest
    #: As given, and not checked here: only the GitHub source reads it, and checks it.
    github: Any = None


class Refusal(ValueError):
    """A registry that cannot be taken, refused when the source is built."""


def _label(name: object, position: int) -> str:
    return f"repo {name}" if is_identifier(name) else f"repo number {position + 1}"


def _list(value: object) -> list[Any] | None:
    """The value as a list when it is a list or a tuple, else None. A string is not a list."""
    return list(value) if isinstance(value, (list, tuple)) else None


def _unlisted(where: str, given: Mapping[Any, Any], listed: frozenset[str]) -> str | None:
    for key in given:
        if key not in listed:
            named = f" {key}" if is_identifier(key) else ""
            return f"{where} holds the key{named}, which is not one the registry lists"
    return None


def read_registry(repos: object) -> tuple[Repo, ...]:
    """Check the whole list and return it as frozen values. Nothing given is changed."""
    given = _list(repos)
    if given is None:
        raise Refusal("repos must be a list of registered repos")
    taken: list[Repo] = []
    names: set[str] = set()
    owner_of: dict[str, str] = {}
    for position, raw in enumerate(given):
        repo = _read_repo(raw, position)
        if repo.name in names:
            raise Refusal(f"two repos are named {repo.name}")
        names.add(repo.name)
        for service in repo.services:
            if service.service in owner_of:
                raise Refusal(
                    f"repo {repo.name}: the service {service.service} is also named in "
                    f"repo {owner_of[service.service]}"
                )
            owner_of[service.service] = repo.name
        taken.append(repo)
    return tuple(taken)


def _read_repo(raw: object, position: int) -> Repo:
    if not isinstance(raw, Mapping):
        raise Refusal(f"{_label(None, position)} is not a mapping")
    label = _label(raw.get("name"), position)
    fault = _unlisted(label, raw, REPO_KEYS)
    if fault:
        raise Refusal(fault)
    name = raw.get("name")
    if not is_identifier(name):
        raise Refusal(f"{label}: its name is not an identifier")
    assert isinstance(name, str)
    path = raw.get("path")
    if not isinstance(path, (str, os.PathLike)) or os.fspath(path) == "":
        raise Refusal(f"{label}: path is missing or is not a path")
    if "fetch" not in raw:
        raise Refusal(f"{label}: fetch is missing; it is None or a remote's name, with no default")
    fetch = raw["fetch"]
    if fetch is not None and (not isinstance(fetch, str) or fetch == ""):
        raise Refusal(f"{label}: fetch is neither None nor a remote's name")
    if "watch" not in raw:
        raise Refusal(f"{label}: watch is missing")
    watches = _read_watches(raw["watch"], label)
    services = _read_services(raw.get("services", []), label)
    declared = _read_declared(raw.get("declared", []), label)
    return Repo(
        name=name,
        path=os.fspath(path),
        fetch=fetch,
        watch=watches,
        services=services,
        declared=declared,
        github=raw.get("github"),
    )


def _read_watches(raw: object, label: str) -> tuple[Watch, ...]:
    given = _list(raw)
    if given is None:
        raise Refusal(f"{label}: watch is not a list")
    watches: list[Watch] = []
    for item in given:
        if not isinstance(item, Mapping):
            raise Refusal(f"{label}: a watch is not a mapping")
        fault = _unlisted(f"{label}: a watch", item, WATCH_KEYS)
        if fault:
            raise Refusal(fault)
        ref, environment = item.get("ref"), item.get("environment")
        if not is_full_ref(ref):
            raise Refusal(f"{label}: a watched ref is not a full ref name beginning refs/")
        if not is_identifier(environment):
            raise Refusal(f"{label}: a watch's environment is not an identifier")
        assert isinstance(ref, str) and isinstance(environment, str)
        if any(w.environment == environment for w in watches):
            raise Refusal(f"{label}: two watches have the environment {environment}")
        watches.append(Watch(ref=ref, environment=environment))
    return tuple(watches)


def _read_services(raw: object, label: str) -> tuple[Service, ...]:
    given = _list(raw)
    if given is None:
        raise Refusal(f"{label}: services is not a list")
    services: list[Service] = []
    for item in given:
        if not isinstance(item, Mapping):
            raise Refusal(f"{label}: a service is not a mapping")
        fault = _unlisted(f"{label}: a service", item, SERVICE_KEYS)
        if fault:
            raise Refusal(fault)
        name = item.get("service")
        if not is_identifier(name):
            raise Refusal(f"{label}: a service's name is not an identifier")
        assert isinstance(name, str)
        if any(s.service == name for s in services):
            raise Refusal(f"{label}: the service {name} is named twice")
        if "deploys" not in item:
            raise Refusal(
                f"{label}: the service {name} has no deploys; it is branch or recorded,"
                " with no default"
            )
        if item["deploys"] not in DEPLOYS:
            raise Refusal(
                f"{label}: the service {name} has deploys that is neither branch nor recorded"
            )
        paths = _read_paths(item.get("paths", []), f"{label}: the service {name}")
        services.append(
            Service(
                service=name,
                paths=paths,
                deploys=item["deploys"],
                github_environments=item.get("github_environments"),
            )
        )
    return tuple(services)


def _read_paths(raw: object, where: str) -> tuple[str, ...]:
    given = _list(raw)
    if given is None:
        raise Refusal(f"{where}: its paths are not a list")
    for path in given:
        if not is_repo_path(path):
            raise Refusal(f"{where}: a path is empty, absolute or has a .. part")
    return tuple(path.rstrip("/") for path in given)


def _read_declared(raw: object, label: str) -> tuple[Mapping[str, Any], ...]:
    given = _list(raw)
    if given is None:
        raise Refusal(f"{label}: declared is not a list")
    entries: list[Mapping[str, Any]] = []
    for item in given:
        if not isinstance(item, Mapping):
            raise Refusal(f"{label}: a declared entry is not a mapping")
        fault = _unlisted(f"{label}: a declared entry", item, DECLARED_KEYS)
        if fault:
            raise Refusal(fault)
        files = _list(item.get("files", []))
        if files is None:
            raise Refusal(f"{label}: a declared entry's files are not a list")
        for path in files:
            if not is_repo_path(path):
                raise Refusal(f"{label}: a declared file is empty, absolute or has a .. part")
        kept = _declared_files(files)
        entries.append({key: (kept if key == "files" else item[key]) for key in item})
    return tuple(entries)


def _declared_files(files: Sequence[str]) -> tuple[str, ...]:
    """A declared entry's files, each path in one form, and one file written two ways listed once.
    Files that were all in that form are kept as given, a path listed twice included: two files
    are hashed under their paths, so dropping one would change a version already reported."""
    given = tuple(files)
    formed = tuple(one_form(path) for path in given)
    return given if formed == given else tuple(dict.fromkeys(formed))


def repo_of_service(repos: Sequence[Repo], service: str) -> Repo | None:
    """The repo that registers a service, or None when no repo does."""
    for repo in repos:
        if any(s.service == service for s in repo.services):
            return repo
    return None
