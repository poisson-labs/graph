"""An adapter for a made-up deploy service, "acme", written the way a third party would write
one: outside `poisson_upstream`, importing only its public names, found by its import path
(`tests.outside.acme:AcmeDeploys`). It is the acceptance source of CS1.40.

Its upstream is a list of deploys the test hands in, each a dict:
`{"id", "service", "env", "from", "to", "at"}`. A push is the bytes `deploy:<id>` signed with a
shared secret: the header `X-Acme-Signature` holds the SHA-256 of the secret followed by the body.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from typing import Any

import poisson_upstream as pu


def sign(secret: str, body: bytes) -> str:
    return hashlib.sha256(secret.encode() + body).hexdigest()


class AcmeDeploys:
    def __init__(
        self,
        *,
        deploys: Iterable[Mapping[str, Any]],
        secret: str,
        images: Mapping[str, str] | None = None,
        verdicts: Mapping[str, str] | None = None,
    ) -> None:
        self._deploys = list(deploys)
        self._secret = secret
        self._images = dict(images or {})
        self._verdicts = dict(verdicts or {})

    def describe(self) -> Any:
        return pu.SourceInfo(
            name="acme",
            kinds=frozenset({"code_deploy"}),
            modes=frozenset({"poll", "push"}),
            precision="minute",
            pins=True,
            judges=True,
        )

    def _change(self, deploy: Mapping[str, Any]) -> Any:
        sides = {
            side
            for side, ref in (("before", deploy["from"]), ("after", deploy["to"]))
            if ref in self._images
        }
        return pu.Change(
            service=deploy["service"],
            kind="code_deploy",
            environment=deploy["env"],
            before=deploy["from"],
            after=deploy["to"],
            scope=pu.Scope(fraction=1.0, random=None),
            pinnable=frozenset(sides),
            sightings=(
                pu.Sighting(
                    source="acme",
                    id=deploy["id"],
                    effective_at=deploy["at"],
                    precision="minute",
                    evidence=None,
                ),
            ),
        )

    def poll(self, *, since: Any, until: Any) -> list[Any]:
        return [self._change(d) for d in self._deploys if since <= d["at"] < until]

    def receive(self, *, headers: Mapping[str, str], body: bytes) -> list[Any]:
        if headers.get("x-acme-signature") != sign(self._secret, body):
            raise pu.Rejected("the signature does not match")
        wanted = body.decode().removeprefix("deploy:")
        return [self._change(d) for d in self._deploys if d["id"] == wanted]

    def pin(self, *, change: Any, side: str) -> Any:
        ref = change.before if side == "before" else change.after
        if ref not in self._images:
            return None
        return pu.Pin(side=side, kind="image", ref=self._images[ref])

    def evidence(self, *, change: Any) -> Any:
        word = self._verdicts.get(change.after)
        if word is None:
            return None
        return pu.Evidence(word=word, detail={"checks": 3, "failed": []})
