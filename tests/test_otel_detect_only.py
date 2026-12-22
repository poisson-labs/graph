"""The trace detector's `only`: a node is named by the name its change carries, after `names`, and
an entry that is not an identifier is hashed as that name is."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from poisson_graph._map_objects import hashed
from poisson_graph.otel._detect import Observation, _ident, detect
from tests.public_form_helpers import T1, sha

LONE = "bill\ud800ing"


def _observations(service: str | None = "api", request: str | None = None) -> list[Observation]:
    out = []
    for step, version in enumerate(["v1", "v1", "v2", "v2", "v2"]):
        out.append(
            Observation(
                at=T1 + timedelta(minutes=step),
                environment="production",
                service_name=service,
                service_version=version if request is None else None,
                request_model=request,
                response_model=None if request is None else f"{request}-{version}",
            )
        )
    return out


def _changes(
    service: str, only: Any, request: str | None = None, names: dict[str, str] | None = None
) -> int:
    found = detect(
        _observations(service, request),
        settle=2,
        environment_when_missing=None,
        only=only,
        names=names,
    )
    return len(found.changes)


def test_only_keeps_a_plain_service_name() -> None:
    assert _changes("api", "all") == 1 and _changes("api", ["api"]) == 1  # the control


@pytest.mark.parametrize("name", ["billing service", "x" * 201, "café"])
def test_only_keeps_a_service_whose_name_is_not_an_identifier(name: str) -> None:
    assert _changes(name, "all") == 1
    assert _changes(name, [name]) == 1, "the service is listed in only and its change is dropped"


def test_only_keeps_a_request_model_whose_name_is_not_an_identifier() -> None:
    assert _changes("api", "all", request="gpt 4 turbo") == 1
    assert _changes("api", ["gpt 4 turbo"], request="gpt 4 turbo") == 1


def test_only_takes_the_hash_the_change_carries() -> None:
    assert _changes("billing service", [sha("billing service")]) == 1


def test_only_takes_a_name_and_its_hash_together_as_one_entry() -> None:
    both = ["billing service", sha("billing service")]
    assert _changes("billing service", both) == 1


def test_only_still_leaves_out_a_service_it_does_not_name() -> None:
    assert _changes("billing service", ["api"]) == 0
    assert _changes("api", ["billing service"]) == 0


def test_only_is_read_after_names() -> None:
    names = {"billing service": "billing"}
    # the change carries the name names gives it, and only names it by that name
    assert _changes("billing service", ["billing"], names=names) == 1
    # the name as the traces write it is not the name the change carries
    assert _changes("billing service", ["billing service"], names=names) == 0
    assert _changes("billing service", [sha("billing service")], names=names) == 0


def test_the_two_hashes_of_a_name_agree_on_a_lone_surrogate() -> None:
    try:
        theirs = _ident(LONE)
    except UnicodeEncodeError:
        theirs = "the detector raises UnicodeEncodeError"
    assert hashed(LONE) == theirs


def test_a_service_name_with_a_lone_surrogate_is_detected_and_kept_by_only() -> None:
    assert _changes(LONE, "all") == 1
    assert _changes(LONE, [LONE]) == 1
    assert _changes(LONE, [hashed(LONE)]) == 1
