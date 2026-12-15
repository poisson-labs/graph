"""The engine's records (C8.59): frozen, built with keywords only, equal by value, hashable, and
each one refusing a wrong field when it is built, with `InvalidLanding`.

Three forms of text recur. An id is 40 lower-case hex characters. A slug is `owner/name`, each
part one or more of ASCII letters, digits, `-`, `_` and `.`. A name (a branch, a tag, a node id)
is 1 to 255 printable characters, none of them a space.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from tests import c8_helpers as h

BAD_IDS = ["A" * 40, "a" * 39, "a" * 41, "g" * 40, "", None, 7, " " + "a" * 39]
BAD_SLUGS = ["acme", "acme/", "/shop", "a/b/c", "a b/shop", "acme/sh op", "acme/shop!", "", None]
BAD_NAMES = ["", "a b", "x" * 256, "tab\there", "new\nline", None, 3]


def valid() -> dict[str, Any]:
    """One valid example of each record and returned object, built through the engine."""
    d = h.D()
    one = h.landing(1, pr=1, extra=1, nodes=("api",))
    two = h.landing(
        2,
        pr=2,
        fix=True,
        repairs=(h.ref(1), h.ref(7, "other/repo")),
        rewrites=(h.rw(1, 3),),
        nodes=("api", "web"),
    )
    three = h.landing(3, reverts=(h.cid(1, 1),))
    landings = (one, two, three)
    linked = h.run_link(landings, known={}, confirmed=[(h.ident(3), h.ident(2))])
    tallies = h.run_tally(landings, linked=linked, as_of=h.at(days=40))
    releases = (h.release("v1.0.0", 1), h.release("v1.1.0", 3))
    shipped = d.escapes(linked.links, landings=landings, releases=releases)
    return {
        "Landing": two,
        "Paths": two.paths,
        "RepairRef": two.repairs[1],
        "Rewrite": two.rewrites[0],
        "Release": releases[0],
        "Document": h.document(
            known=((7, "issue"), (9, "pull_merged")), releases=releases, landings=landings
        ),
        "Link": linked.links[0],
        "Unresolved": linked.unresolved[0],
        "Parsed": d.parse_repairs("Repairs #4\nrepairs #5", repo="acme/shop"),
        "Linked": linked,
        "Tally": h.one(tallies, "labeled"),
        "Escape": shipped.escapes[0],
        "Escapes": shipped,
    }


KINDS = [
    "Landing",
    "Paths",
    "RepairRef",
    "Rewrite",
    "Release",
    "Document",
    "Link",
    "Unresolved",
    "Parsed",
    "Linked",
    "Tally",
    "Escape",
    "Escapes",
]


def refused(kind: str, **change: Any) -> None:
    """Building `kind` with these fields changed from the valid example raises `InvalidLanding`."""
    with pytest.raises(h.D().InvalidLanding):
        dataclasses.replace(valid()[kind], **change)


# --- what every object is ------------------------------------------------------------------------


def test_c8_59_the_examples_are_what_the_engine_returns() -> None:
    examples = valid()
    assert sorted(examples) == sorted(KINDS)
    for kind, example in examples.items():
        assert type(example) is getattr(h.D(), kind), kind


@pytest.mark.parametrize("kind", KINDS)
def test_c8_59_every_object_is_frozen(kind: str) -> None:
    example = valid()[kind]
    first = dataclasses.fields(example)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(example, first, getattr(example, first))


@pytest.mark.parametrize("kind", KINDS)
def test_c8_59_every_object_is_built_with_keywords_only(kind: str) -> None:
    example = valid()[kind]
    values = [getattr(example, f.name) for f in dataclasses.fields(example)]
    with pytest.raises(TypeError):
        type(example)(*values)


@pytest.mark.parametrize("kind", KINDS)
def test_c8_59_every_object_is_equal_by_value_and_hashable(kind: str) -> None:
    example = valid()[kind]
    again = type(example)(**{f.name: getattr(example, f.name) for f in dataclasses.fields(example)})
    assert again == example and again is not example
    assert hash(again) == hash(example)
    assert len({example, again}) == 1


def test_c8_59_a_landing_with_its_paths_is_hashable_and_two_landings_differing_in_one_path_count_differ() -> (
    None
):
    one = h.landing(1, product=2, tests_ci=1)
    assert isinstance(hash(one), int)
    assert isinstance(one.paths, h.D().Paths)
    assert one != h.landing(1, product=2, tests_ci=2)
    assert one == h.landing(1, product=2, tests_ci=1)


def test_c8_59_invalid_landing_is_a_change_error_and_a_value_error() -> None:
    d = h.D()
    assert issubclass(d.InvalidLanding, h.core().ChangeError)
    assert issubclass(d.InvalidLanding, ValueError)


# --- a list where a tuple is asked, a bool where a whole number is asked -------------------------

TUPLE_FIELDS = [
    ("Landing", "commits"),
    ("Landing", "repairs"),
    ("Landing", "reverts"),
    ("Landing", "rewrites"),
    ("Landing", "nodes"),
    ("Document", "known"),
    ("Document", "releases"),
    ("Document", "landings"),
    ("Parsed", "refs"),
    ("Linked", "links"),
    ("Linked", "unresolved"),
    ("Tally", "days"),
    ("Tally", "observed"),
    ("Escapes", "escapes"),
    ("Escapes", "shipped"),
]


@pytest.mark.parametrize("where", TUPLE_FIELDS, ids=lambda w: f"{w[0]}.{w[1]}")
def test_c8_59_a_list_where_a_tuple_is_asked_is_refused(where: tuple[str, str]) -> None:
    kind, field = where
    refused(kind, **{field: list(getattr(valid()[kind], field))})


WHOLE_NUMBER_FIELDS = [
    ("Landing", "pr"),
    ("Paths", "product"),
    ("Paths", "tests_ci"),
    ("Paths", "docs"),
    ("RepairRef", "number"),
    ("Rewrite", "lines"),
    ("Document", "skipped_files"),
    ("Parsed", "near_misses"),
    ("Tally", "landings"),
    ("Tally", "matured"),
    ("Tally", "repairing"),
    ("Tally", "issue_repairs"),
    ("Tally", "repaired"),
    ("Tally", "repaired_in_window"),
]


@pytest.mark.parametrize("where", WHOLE_NUMBER_FIELDS, ids=lambda w: f"{w[0]}.{w[1]}")
def test_c8_59_a_bool_where_a_whole_number_is_asked_is_refused(where: tuple[str, str]) -> None:
    kind, field = where
    refused(kind, **{field: True})


# --- Landing ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", BAD_IDS)
def test_c8_59_a_landing_s_id_is_an_id(bad: Any) -> None:
    refused("Landing", id=bad)


@pytest.mark.parametrize("bad", [datetime(2026, 12, 1, 12, 0, 0), "2026-12-01T12:00:00Z", None])
def test_c8_59_a_landing_s_time_is_an_aware_datetime(bad: Any) -> None:
    refused("Landing", at=bad)


def test_c8_59_a_time_with_another_offset_is_held_in_utc_and_equals_the_same_instant_given_in_utc() -> (
    None
):
    east = h.landing(1, when=datetime(2026, 12, 1, 14, 0, 0, tzinfo=timezone(timedelta(hours=2))))
    west = h.landing(1, when=datetime(2026, 12, 1, 7, 0, 0, tzinfo=timezone(timedelta(hours=-5))))
    utc = h.landing(1, when=datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC))
    for landing in (east, west, utc):
        assert landing.at.utcoffset() == timedelta(0)
        assert landing.at == datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
        assert (landing.at.hour, landing.at.minute) == (12, 0)
    assert east == west == utc
    assert hash(east) == hash(utc)
    release = h.release(
        "v1", 1, when=datetime(2026, 12, 2, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))
    )
    assert release.at.utcoffset() == timedelta(0) and release.at.hour == 0
    assert release == h.release("v1", 1, when=datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC))


@pytest.mark.parametrize("bad", [0, -3, True, "4", 4.0])
def test_c8_59_a_landing_s_pull_request_is_a_positive_whole_number_or_none(bad: Any) -> None:
    refused("Landing", pr=bad)


def test_c8_59_a_landing_s_pull_request_may_be_none() -> None:
    assert dataclasses.replace(valid()["Landing"], pr=None).pr is None


def test_c8_59_a_landing_s_commits_hold_its_id_once_and_only_ids() -> None:
    own = h.ident(2)
    refused("Landing", commits=())
    refused("Landing", commits=(h.cid(2, 1),))
    refused("Landing", commits=(own, own))
    refused("Landing", commits=(own, h.cid(2, 1), h.cid(2, 1)))
    refused("Landing", commits=(own, "not an id"))
    assert dataclasses.replace(valid()["Landing"], commits=(h.cid(2, 1), own)).commits == (
        h.cid(2, 1),
        own,
    )


@pytest.mark.parametrize("bad", [None, "yes", 1])
def test_c8_59_a_landing_s_fix_signal_is_a_bool(bad: Any) -> None:
    refused("Landing", fix_signal=bad)


def test_c8_59_a_landing_s_repairs_are_refs_with_no_ref_twice_repos_compared_without_case() -> None:
    d = h.D()
    refused("Landing", repairs=("Repairs #4",))
    refused("Landing", repairs=(h.ref(4), h.ref(4)))
    refused("Landing", repairs=(h.ref(4, "Other/Repo"), h.ref(4, "other/repo")))
    kept = dataclasses.replace(
        valid()["Landing"], repairs=(h.ref(4), h.ref(4, "other/repo"), h.ref(5, "other/repo"))
    )
    assert kept.repairs == (
        d.RepairRef(repo=None, number=4),
        d.RepairRef(repo="other/repo", number=4),
        d.RepairRef(repo="other/repo", number=5),
    )


def test_c8_59_a_landing_s_reverts_are_ids_with_no_id_twice() -> None:
    refused("Landing", reverts=(h.cid(1, 1), h.cid(1, 1)))
    refused("Landing", reverts=("HEAD",))
    assert dataclasses.replace(valid()["Landing"], reverts=(h.cid(1, 1), h.ident(1))).reverts == (
        h.cid(1, 1),
        h.ident(1),
    )


@pytest.mark.parametrize("bad", [{"product": 1, "tests_ci": 0, "docs": 0}, (1, 0, 0), None])
def test_c8_59_a_landing_s_paths_is_a_paths_record(bad: Any) -> None:
    refused("Landing", paths=bad)


def test_c8_59_a_landing_s_rewrites_never_target_itself_and_no_two_share_a_target_and_a_class() -> (
    None
):
    refused("Landing", rewrites=(h.rw(2, 3),))
    refused("Landing", rewrites=(h.rw(1, 3), h.rw(1, 4)))
    refused("Landing", rewrites=(h.rw(1, 3, "docs"), h.rw(1, 4, "docs")))
    refused("Landing", rewrites=("a rewrite",))
    kept = dataclasses.replace(
        valid()["Landing"], rewrites=(h.rw(1, 3), h.rw(1, 4, "tests_ci"), h.rw(1, 1, "docs"))
    )
    assert len(kept.rewrites) == 3


def test_c8_59_a_landing_s_nodes_are_names_with_no_node_twice_and_none_is_the_none_group() -> None:
    refused("Landing", nodes=("api", "api"))
    refused("Landing", nodes=("(none)",))
    for bad in BAD_NAMES:
        refused("Landing", nodes=(bad,))
    longest = "n" * 255
    assert dataclasses.replace(valid()["Landing"], nodes=(longest, "none", "é")).nodes == (
        longest,
        "none",
        "é",
    )


# --- Paths, RepairRef, Rewrite, Release ------------------------------------------------------------


@pytest.mark.parametrize("field", ["product", "tests_ci", "docs"])
@pytest.mark.parametrize("bad", [-1, 1.0, None, "2"])
def test_c8_59_each_path_count_is_a_whole_number_zero_or_more(field: str, bad: Any) -> None:
    refused("Paths", **{field: bad})


def test_c8_59_paths_take_zero_in_every_class() -> None:
    assert h.paths(0, 0, 0) == h.D().Paths(product=0, tests_ci=0, docs=0)


@pytest.mark.parametrize("bad", BAD_SLUGS[:-1])
def test_c8_59_a_ref_s_repo_is_none_or_a_slug(bad: Any) -> None:
    refused("RepairRef", repo=bad)


def test_c8_59_a_ref_s_repo_may_be_none_or_any_slug() -> None:
    for repo in (None, "a/b", "Acme-Co/shop.web_2", "./.."):
        assert h.ref(4, repo).repo == repo


@pytest.mark.parametrize("bad", [0, -1, 1.5, None, "4"])
def test_c8_59_a_ref_s_number_is_a_positive_whole_number(bad: Any) -> None:
    refused("RepairRef", number=bad)


def test_c8_59_a_rewrite_names_an_id_one_of_the_classes_and_a_positive_count_of_lines() -> None:
    for bad in BAD_IDS:
        refused("Rewrite", target=bad)
    for bad in ("other", "Product", None, ""):
        refused("Rewrite", cls=bad)
    for bad in (0, -1, 1.5, None):
        refused("Rewrite", lines=bad)
    for cls in ("product", "tests_ci", "docs"):
        assert h.rw(1, 1, cls).cls == cls


def test_c8_59_a_release_is_a_tag_that_is_a_name_an_aware_time_and_an_id() -> None:
    for bad in BAD_NAMES:
        refused("Release", tag=bad)
    refused("Release", at=datetime(2026, 12, 2, 0, 0, 0))
    refused("Release", at=None)
    for bad in BAD_IDS:
        refused("Release", landing=bad)
    assert h.release("v" + "9" * 254, 1).tag == "v" + "9" * 254


# --- Document --------------------------------------------------------------------------------------


def test_c8_59_a_document_s_repo_is_a_slug_and_its_branch_a_name() -> None:
    for bad in BAD_SLUGS:
        refused("Document", repo=bad)
    for bad in BAD_NAMES:
        refused("Document", branch=bad)
    assert dataclasses.replace(valid()["Document"], branch="release/0.2").branch == "release/0.2"


def test_c8_59_a_document_s_head_is_an_id_or_none() -> None:
    for bad in BAD_IDS:
        if bad is not None:
            refused("Document", head=bad)
    empty = h.document()
    assert empty.head is None and empty.landings == ()


def test_c8_59_a_document_s_known_is_sorted_by_number_with_no_number_twice_and_one_of_three_statuses() -> (
    None
):
    refused("Document", known=((9, "issue"), (7, "issue")))
    refused("Document", known=((7, "issue"), (7, "pull_merged")))
    refused("Document", known=((7, "closed"),))
    refused("Document", known=((7, None),))
    refused("Document", known=(("7", "issue"),))
    refused("Document", known=((True, "issue"),))
    refused("Document", known=((7,),))
    kept = dataclasses.replace(
        valid()["Document"], known=((4, "pull_unmerged"), (7, "issue"), (12, "pull_merged"))
    )
    assert kept.known == ((4, "pull_unmerged"), (7, "issue"), (12, "pull_merged"))


@pytest.mark.parametrize("bad", [-1, None, 1.0])
def test_c8_59_a_document_s_skipped_files_is_a_whole_number_zero_or_more(bad: Any) -> None:
    refused("Document", skipped_files=bad)


def test_c8_59_a_document_holds_releases_and_landings_only() -> None:
    document = valid()["Document"]
    refused("Document", releases=(document.landings[0],))
    refused("Document", landings=(document.releases[0],))
    refused("Document", landings=("a landing",))
