"""The pipeline source, `poisson_upstream_git:PipelineSource` (CS2 §6), and `sign`.

A deploy job reports a deploy as one **report line**: CS1's own change record, written as
`poisson_upstream.to_json` writes it, on one line, with exactly one sighting whose source is
`pipeline`, whose precision is `exact` and whose evidence is null. `poisson-upstream deploy`
writes one. A job in any language can write one by hand. A worked line (one line on disk; the
key is the first 16 hexadecimal characters of the SHA-256 of environment, service, kind and
after, each followed by one zero byte, CS1 §4.4):

    {"schema": "poisson.change/1", "key": "<16 hex>", "service": "pricing",
     "kind": "code_deploy", "environment": "production", "before": null,
     "after": "<the deployed commit's full id>", "scope": {"fraction": 1.0, "random": null},
     "pinnable": [], "sightings": [{"source": "pipeline", "id": "gha-run-8812",
     "effective_at": "2026-11-12T14:05:00Z", "precision": "exact", "evidence": null}]}

The same line from Node, with no Python:

    const crypto = require("crypto");
    const [environment, service, kind] = ["production", "pricing", "code_deploy"];
    const after = process.env.GITHUB_SHA;  // the deployed commit's full id
    const key = crypto.createHash("sha256")
      .update([environment, service, kind, after].map((part) => part + "\\0").join(""))
      .digest("hex").slice(0, 16);
    console.log(JSON.stringify({
      schema: "poisson.change/1", key, service, kind, environment, before: null, after,
      scope: { fraction: 1, random: null }, pinnable: [],
      sightings: [{ source: "pipeline", id: "gha-" + process.env.GITHUB_RUN_ID,
                    effective_at: new Date().toISOString(), precision: "exact", evidence: null }],
    }));

The source reads a line and builds its own change from it (§6.1, §6.3): it takes the service,
environment, before, after, scope, and the sighting's id and time; it works out `pinnable` from
the clone of the repo that registers the service and ignores the line's. A short commit id made
of hexadecimal characters is resolved to the one commit it names in that clone (ruling 5 of
2026-11-13). A line that is not a report line fails the whole call, and is never skipped.

A report reaches the source two ways (§6.2): appended to a `.jsonl` file of a spool directory,
which the source polls; or as the body of a POST signed with HMAC-SHA256 under a secret, the
header `Poisson-Signature: v1=<hex>`, which the product hands to `receive`.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from poisson_upstream import Change, Pin, Rejected, Sighting, SourceInfo, from_json

from ._branch import commit_pin
from ._git import SHORTEST, Clone, Failed, guarded, is_full_id
from ._registry import Repo, read_registry, repo_of_service

SIGNATURE_HEADER = "Poisson-Signature"
MAX_BODY = 1024 * 1024
_SIGNATURE = re.compile(r"v1=[0-9a-f]{64}\Z")
_SHORT = re.compile(r"[0-9a-f]+\Z")
REJECTED = "the request failed verification"


def sign(body: bytes, *, secret: bytes) -> str:
    """The value of the `Poisson-Signature` header for a body: `v1=` and the lowercase
    hexadecimal HMAC-SHA256 of the exact bytes under the secret."""
    return "v1=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def _bad_line() -> Failed:
    return Failed(
        "a report line is not a change record with one exact pipeline sighting and a commit id"
    )


def _commit_of(value: str | None) -> str | None:
    """A line's commit as written: a full id, a short id of hexadecimal characters, or None.
    Anything else (a tag, a branch's name, `HEAD`, something that begins with a dash) is not a
    commit id, and the line is bad (ruling 5)."""
    if value is None or is_full_id(value) or _SHORT.match(value):
        return value
    raise _bad_line()


class _Reader:
    """Rebuilds the changes of one call's report lines, resolving short ids once per call."""

    def __init__(self, repos: Sequence[Repo]) -> None:
        self.repos = repos
        self.clones: dict[str, Clone] = {}
        self.resolved: dict[tuple[str, str], str] = {}

    def clone(self, repo: Repo) -> Clone:
        if repo.name not in self.clones:
            self.clones[repo.name] = Clone(repo)
        return self.clones[repo.name]

    def full(self, value: str | None, repo: Repo | None) -> str | None:
        if value is None or is_full_id(value):
            return value
        if repo is None:
            raise Failed(
                "a report line names a commit by a short id, and no registered clone holds"
                " its service"
            )
        key = (repo.name, value)
        if key not in self.resolved:
            found = self.clone(repo).resolve_short(value) if len(value) >= SHORTEST else None
            if found is None:
                raise Failed(
                    "a report line names a commit by a short id that is not exactly one commit"
                    " of its clone"
                )
            self.resolved[key] = found
        return self.resolved[key]

    def read(self, lines: Sequence[str]) -> list[Change]:
        parsed: list[tuple[Change, Repo | None, str | None, str]] = []
        for text in lines:
            parsed.append(self._parse(text))
        # Every line is read and checked before any commit is asked about.
        rebuilt: list[tuple[Change, Repo | None, str | None, str | None]] = []
        for change, repo, before, after in parsed:
            rebuilt.append((change, repo, self.full(before, repo), self.full(after, repo)))
        held: dict[str, set[str]] = {}
        for repo in {r.name: r for _, r, _, _ in rebuilt if r is not None}.values():
            wanted = {
                tip
                for _, r, b, a in rebuilt
                if r is not None and r.name == repo.name
                for tip in (b, a)
                if tip
            }
            try:
                held[repo.name] = self.clone(repo).readable(wanted)
            except Failed:
                held[repo.name] = set()  # a clone that cannot be read offers nothing to pin
        found: list[Change] = []
        for change, owner, was, now in rebuilt:
            assert now is not None
            if was == now:
                raise Failed(
                    "a report line names the same commit as what was deployed and what was before"
                )
            readable = held.get(owner.name, set()) if owner is not None else set()
            pinnable = frozenset(
                side for side, tip in (("before", was), ("after", now)) if tip in readable
            )
            (sighting,) = change.sightings
            found.append(
                Change(
                    service=change.service,
                    kind="code_deploy",
                    environment=change.environment,
                    before=was,
                    after=now,
                    scope=change.scope,
                    pinnable=pinnable,
                    sightings=(
                        Sighting(
                            source="pipeline",
                            id=sighting.id,
                            effective_at=sighting.effective_at,
                            precision="exact",
                            evidence=None,
                        ),
                    ),
                )
            )
        return found

    def _parse(self, text: str) -> tuple[Change, Repo | None, str | None, str]:
        change: Change | None = None
        try:
            change = from_json(text)
        except Exception:  # noqa: BLE001 - CS1's refusal keeps the line's text; it is not chained
            change = None
        if change is None:
            raise _bad_line()
        if change.kind != "code_deploy" or len(change.sightings) != 1:
            raise _bad_line()
        (sighting,) = change.sightings
        if (
            sighting.source != "pipeline"
            or sighting.precision != "exact"
            or sighting.evidence is not None
        ):
            raise _bad_line()
        after = _commit_of(change.after)
        assert after is not None
        return change, repo_of_service(self.repos, change.service), _commit_of(change.before), after


def _lines(text: str) -> list[str]:
    """The lines of a body or a file: split at each newline, the newline after the last one
    ending it rather than starting an empty line."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


class PipelineSource:
    """Deploys reported by a pipeline: from a spool directory (poll), as signed pushes, or both."""

    def __init__(
        self,
        *,
        repos: Any,
        secret_env: str | None = None,
        spool: str | os.PathLike[str] | None = None,
    ) -> None:
        self._repos = read_registry(repos)
        if secret_env is None and spool is None:
            raise ValueError("the pipeline source needs secret_env, spool or both")
        if secret_env is not None and (not isinstance(secret_env, str) or secret_env == ""):
            raise ValueError("secret_env is not the name of an environment variable")
        if spool is not None and (
            not isinstance(spool, (str, os.PathLike)) or os.fspath(spool) == ""
        ):
            raise ValueError("spool is not a directory's path")
        self._secret_env = secret_env
        self._spool = None if spool is None else os.fspath(spool)
        modes = ({"push"} if secret_env is not None else set()) | (
            {"poll"} if spool is not None else set()
        )
        self._info = SourceInfo(
            name="pipeline",
            kinds=frozenset({"code_deploy"}),
            modes=frozenset(modes),
            precision="exact",
            pins=True,
            judges=False,
        )

    def describe(self) -> SourceInfo:
        return self._info

    # --- poll: the spool ---------------------------------------------------------------------

    def poll(self, *, since: datetime, until: datetime) -> list[Change]:
        return guarded(lambda: self._poll(since, until))

    def _poll(self, since: datetime, until: datetime) -> list[Change]:
        if self._spool is None:
            raise Failed("this pipeline source was given no spool")
        lines: list[str] = []
        unreadable = False
        try:
            names = sorted(name for name in os.listdir(self._spool) if name.endswith(".jsonl"))
            for name in names:
                lines += _lines((Path(self._spool) / name).read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError):
            unreadable = True
        if unreadable:
            raise Failed("the spool directory, or a file in it, could not be read")
        changes = _Reader(self._repos).read(lines)
        return [c for c in changes if since <= c.effective_at < until]

    # --- push --------------------------------------------------------------------------------

    def receive(self, *, headers: Mapping[str, str], body: bytes) -> list[Change]:
        return guarded(lambda: self._receive(headers, body))

    def _receive(self, headers: Mapping[str, str], body: bytes) -> list[Change]:
        if self._secret_env is None:
            raise Failed("this pipeline source was given no secret")
        value = os.environ.get(self._secret_env, "")
        if value == "":
            raise Failed("the variable that holds the push secret is unset or empty")
        secret = value.encode("utf-8")
        given = [
            v
            for k, v in headers.items()
            if isinstance(k, str) and k.lower() == SIGNATURE_HEADER.lower()
        ]
        if len(given) != 1 or not isinstance(given[0], str) or not _SIGNATURE.match(given[0]):
            raise Rejected(REJECTED)
        if not isinstance(body, bytes) or not hmac.compare_digest(
            given[0], sign(body, secret=secret)
        ):
            raise Rejected(REJECTED)
        if len(body) > MAX_BODY:
            raise Failed("the body of a push is over 1 MiB")
        text = ""
        bad = False
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            bad = True
        if bad:
            raise Failed("the body of a push is not UTF-8")
        lines = _lines(text)
        if not lines:
            raise Failed("the body of a push holds no report line")
        return _Reader(self._repos).read(lines)

    # --- pin ---------------------------------------------------------------------------------

    def pin(self, *, change: Change, side: str) -> Pin | None:
        return guarded(lambda: commit_pin(self._repos, change, side))
