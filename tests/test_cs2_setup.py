"""The setup source (`poisson_graph.setup:SetupSource`): the files the setup declares as
holding a prompt, a tool schema, a config, an index id or a memory id, read as committed at the
two tips of each movement of a watched ref, hashed on this machine.

CS2.5 (its half), CS2.13, CS2.19, CS2.23 (its half), CS2.28 to CS2.31, and what fails a poll.
What each hand-written case must give is in `tests/own_cases.py`, written with `hashlib` and
`hmac` directly. A declared id that is neither text nor a whole number, and a movement whose
later tip cannot be read, are held at the end; a log that is not whole, which the setup source
shares with the branch source, is in `tests/test_cs2_log.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import shutil
from pathlib import Path
from typing import Any

import pytest

import poisson_graph as pu
from tests import own_cases as cases
from tests import own_git as og
from tests import own_helpers as oh
from tests import own_reference as ref
from tests.own_cases import CREATED, P0, P1, sha
from tests.own_git import Spec
from tests.own_helpers import HASH_KEY_ENV, at, decl, entry, mid
from tests.own_reference import row


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    oh.hermetic(monkeypatch, tmp_path)


N = "support-agent"


def holds(case: cases.Case, **settings: Any) -> list[ref.Row]:
    assert case.setup is not None
    got = oh.rows(oh.polled(oh.setup(case.registry, **settings)))
    assert got == ref.ordered(case.setup)
    return got


def history(
    tmp_path: Path, *trees: dict[str, Any], declared: list[dict[str, Any]]
) -> tuple[og.Repo, list[str], list[dict[str, Any]]]:
    """A repo whose watched ref is created at the first tree and moves to each of the others in
    turn, one a minute, with the declared nodes given."""
    r = og.Repo(tmp_path / N)
    ids = r.commits([Spec(trees[0])] + [Spec(tree, parent=i) for i, tree in enumerate(trees[1:])])
    r.move(ids[0], CREATED)
    for minute, tip in enumerate(ids[1:], start=1):
        r.move(tip, at(minute))
    return r, ids, [entry(r, N, declared=declared)]


def versions(
    tmp_path: Path, *trees: dict[str, Any], declared: list[dict[str, Any]], **settings: Any
) -> list[tuple[str | None, str]]:
    """The `(before, after)` of each change of the one declared node, in order."""
    _, _, registry = history(tmp_path, *trees, declared=declared)
    return [(c.before, c.after) for c in oh.polled(oh.setup(registry, **settings))]


PROMPT = [decl("support-prompt", "prompt", ["prompts/system.md"])]


# --- the record -------------------------------------------------------------------------------


def test_cs2_setup_reports_each_declared_node_whose_version_differs_between_a_movement_s_tips(
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    got = holds(case)
    assert [r["at"] for r in got if r["at"] == at(4)] == [], (
        "the fourth movement changed no declared file"
    )
    assert {r["kind"] for r in got} == {"prompt", "tool_schema", "config", "index", "memory"}


def test_cs2_05_the_setup_source_reports_approximate_and_only_approximate_at_the_movement_s_time(
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    changes = oh.polled(oh.setup(case.registry))
    assert changes
    for change in changes:
        assert change.precision == "approximate" and [s.precision for s in change.sightings] == [
            "approximate"
        ]
        assert change.sources == ("setup",) and change.sightings[0].evidence is None
        assert (change.scope.fraction, change.scope.random) == (1.0, None)
        assert change.effective_at in {at(m) for m in range(1, 6)}, (
            "the movement's time, never a commit's own date"
        )


def test_cs2_setup_s_event_id_is_the_movement_s_the_one_the_branch_source_gives_it(
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    setup_ids = {c.effective_at: c.sightings[0].id for c in oh.polled(oh.setup(case.registry))}
    branch_ids = {c.effective_at: c.sightings[0].id for c in oh.polled(oh.branch(case.registry))}
    assert setup_ids and all(branch_ids[when] == event for when, event in setup_ids.items())
    assert setup_ids[at(1)] == mid(N, case.ids["c0"], case.ids["c1"], at(1))


def test_cs2_setup_when_the_earlier_tip_cannot_be_read_every_node_is_reported_with_no_before(
    tmp_path: Path,
) -> None:
    got = holds(cases.declared_earlier_gone(tmp_path))
    first = [r for r in got if r["at"] == at(1)]
    assert len(first) == 5 and all(r["before"] is None for r in first)
    assert all("before" not in r["pinnable"] for r in first)


def test_cs2_setup_reports_a_node_under_each_watched_ref_s_environment(tmp_path: Path) -> None:
    r = og.Repo(tmp_path / N)
    c0, c1 = r.commits([Spec({"prompts/system.md": P0}), Spec({"prompts/system.md": P1}, parent=0)])
    r.move(c0, CREATED)
    r.move(c0, CREATED, ref=og.STAGING)
    r.move(c1, at(1), ref=og.STAGING)
    r.move(c1, at(2))
    watch = ((og.WATCHED, "production"), (og.STAGING, "staging"))
    got = oh.rows(oh.polled(oh.setup([entry(r, N, watch=watch, declared=PROMPT)])))
    assert got == [
        row(
            "support-prompt",
            sha(P0),
            sha(P1),
            at(1),
            mid(N, c0, c1, at(1), ref_=og.STAGING),
            kind="prompt",
            source="setup",
            environment="staging",
        ),
        row(
            "support-prompt",
            sha(P0),
            sha(P1),
            at(2),
            mid(N, c0, c1, at(2)),
            kind="prompt",
            source="setup",
        ),
    ]


def test_cs2_setup_only_movements_inside_the_interval_are_reported(tmp_path: Path) -> None:
    case = cases.declared(tmp_path)
    assert case.setup is not None
    loaded = oh.setup(case.registry)
    for since, until in ((at(2), at(3)), (at(3), at(5)), (at(5), at(6)), (at(50), at(60))):
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.setup, since, until)


def test_cs2_setup_one_service_may_be_declared_under_two_kinds(tmp_path: Path) -> None:
    # Two nodes: a service's prompt and the same service's config (a node is a service and a kind).
    declared = [
        decl("support", "prompt", ["prompts/system.md"]),
        decl("support", "config", ["config/app.toml"]),
    ]
    first = {"prompts/system.md": P0, "config/app.toml": b"limit = 50\n"}
    second = {"prompts/system.md": P1, "config/app.toml": b"limit = 60\n"}
    _, _, registry = history(tmp_path, first, second, declared=declared)
    got = oh.polled(oh.setup(registry))
    assert sorted((c.service, c.kind) for c in got) == [
        ("support", "config"),
        ("support", "prompt"),
    ]
    assert len({c.key for c in got}) == 2


# --- CS2.28: committed files only --------------------------------------------------------------------


def test_cs2_28_a_declared_file_edited_and_not_committed_is_not_a_change(tmp_path: Path) -> None:
    # The ref has moved twice, once with the prompt and once without it, and the working tree
    # then holds an edit of the prompt that nobody committed.
    edit = b"an edit nobody committed\n"
    r, (c0, c1, c2), registry = history(
        tmp_path,
        {"prompts/system.md": P0, "app.py": "0\n"},
        {"prompts/system.md": P1, "app.py": "0\n"},
        {"prompts/system.md": P1, "app.py": "1\n"},
        declared=PROMPT,
    )
    edited = r.path / "prompts" / "system.md"
    edited.parent.mkdir()
    edited.write_bytes(edit)
    got = oh.rows(oh.polled(oh.setup(registry)))
    # The committed change is reported as it was committed, and the edit is in nothing.
    assert got == [
        row(
            "support-prompt",
            sha(P0),
            sha(P1),
            at(1),
            mid(N, c0, c1, at(1)),
            kind="prompt",
            source="setup",
        )
    ]
    assert oh.polled(oh.setup(registry), at(2), oh.UNTIL) == (), (
        "the second movement did not touch the prompt as committed"
    )
    assert sha(edit) not in {version for r_ in got for version in (r_["before"], r_["after"])}


def test_cs2_28_no_file_is_read_from_the_working_tree(tmp_path: Path) -> None:
    r, (c0, c1), registry = history(
        tmp_path, {"prompts/system.md": P0}, {"prompts/system.md": P1}, declared=PROMPT
    )
    edited = r.path / "prompts" / "system.md"
    edited.parent.mkdir()
    edited.write_bytes(b"an edit nobody committed\n")
    edited.chmod(0o000)
    try:
        with pytest.raises(PermissionError):
            edited.read_bytes()
        got = oh.rows(oh.polled(oh.setup(registry)))
    finally:
        edited.chmod(0o644)
    assert got == [
        row(
            "support-prompt",
            sha(P0),
            sha(P1),
            at(1),
            mid(N, c0, c1, at(1)),
            kind="prompt",
            source="setup",
        )
    ]


def test_cs2_28_once_the_edit_is_committed_and_the_ref_moves_it_is_reported_at_that_movement_s_time(
    tmp_path: Path,
) -> None:
    r, (c0,), registry = history(tmp_path, {"prompts/system.md": P0}, declared=PROMPT)
    (r.path / "prompts").mkdir()
    (r.path / "prompts" / "system.md").write_bytes(P1)
    loaded = oh.setup(registry)
    assert oh.polled(loaded) == ()
    c1 = r.commit({"prompts/system.md": P1}, parent=c0)
    assert oh.polled(loaded) == (), "committed, and the watched ref has not moved"
    r.move(c1, at(9))
    assert oh.rows(oh.polled(loaded)) == [
        row(
            "support-prompt",
            sha(P0),
            sha(P1),
            at(9),
            mid(N, c0, c1, at(9)),
            kind="prompt",
            source="setup",
        ),
    ]


# --- CS2.29: the version, byte for byte --------------------------------------------------------------


def test_cs2_29_the_version_of_one_file_is_the_sha_256_of_its_bytes(tmp_path: Path) -> None:
    got = versions(tmp_path, {"prompts/system.md": P0}, {"prompts/system.md": P1}, declared=PROMPT)
    assert got == [
        ("sha256:" + hashlib.sha256(P0).hexdigest(), "sha256:" + hashlib.sha256(P1).hexdigest())
    ]
    assert len(got[0][1]) == len("sha256:") + 64 and got[0][1] == got[0][1].lower()


def test_cs2_29_the_same_files_at_two_tips_give_the_same_version_and_no_change(
    tmp_path: Path,
) -> None:
    trees = [{"prompts/system.md": P0, "app.py": f"v{i}\n"} for i in range(3)]
    assert versions(tmp_path, *trees, declared=PROMPT) == []


def test_cs2_29_one_byte_changed_in_one_file_changes_the_version(tmp_path: Path) -> None:
    declared = [decl("support-tools", "tool_schema", ["tools/a.json", "tools/b.json"])]
    a, b, b2 = cases.TOOL_A, b"0123456789", b"0123456780"
    got = versions(
        tmp_path,
        {"tools/a.json": a, "tools/b.json": b},
        {"tools/a.json": a, "tools/b.json": b2},
        declared=declared,
    )
    assert got == [(sha(cases.tools(a, b)), sha(cases.tools(a, b2)))]


def test_cs2_29_the_version_of_several_files_holds_their_paths(tmp_path: Path) -> None:
    # Two nodes over files with the same bytes under different paths: the versions differ.
    declared = [
        decl("tools-one", "tool_schema", ["one/a.json", "one/b.json"]),
        decl("tools-two", "tool_schema", ["two/a.json", "two/b.json"]),
    ]
    old = {f"{d}/{f}.json": b"{}\n" for d in ("one", "two") for f in ("a", "b")}
    new = {path: b'{"v": 2}\n' for path in old}
    _, _, registry = history(tmp_path, old, new, declared=declared)
    by_service = {c.service: c.after for c in oh.polled(oh.setup(registry))}
    assert len(by_service) == 2 and by_service["tools-one"] != by_service["tools-two"]

    def two(d: str) -> str:
        digest = hashlib.sha256(b'{"v": 2}\n').digest()
        return sha(
            f"{d}/a.json".encode() + b"\x00" + digest + f"{d}/b.json".encode() + b"\x00" + digest
        )

    assert by_service == {"tools-one": two("one"), "tools-two": two("two")}


def test_cs2_29_the_paths_of_several_files_are_taken_in_sorted_order_however_they_are_declared(
    tmp_path: Path,
) -> None:
    declared = [decl("support-tools", "tool_schema", ["tools/b.json", "tools/a.json"])]
    old = {"tools/a.json": cases.TOOL_A, "tools/b.json": cases.TOOL_B0}
    new = {"tools/a.json": cases.TOOL_A, "tools/b.json": cases.TOOL_B1}
    assert versions(tmp_path, old, new, declared=declared) == [
        (
            sha(cases.tools(cases.TOOL_A, cases.TOOL_B0)),
            sha(cases.tools(cases.TOOL_A, cases.TOOL_B1)),
        ),
    ]


def test_cs2_29_a_file_renamed_changes_the_version(tmp_path: Path) -> None:
    declared = [decl("support-tools", "tool_schema", ["tools/a.json", "tools/b.json"])]
    old = {"tools/a.json": cases.TOOL_A, "tools/b.json": cases.TOOL_B0}
    renamed = {"tools/a.json": cases.TOOL_A, "tools/renamed.json": cases.TOOL_B0}
    got = versions(tmp_path, old, renamed, declared=declared)
    # A node whose files are not all there is `absent`.
    assert got == [(sha(cases.tools(cases.TOOL_A, cases.TOOL_B0)), "absent")]


CRLF, LF = b"line one\r\nline two\r\n", b"line one\nline two\n"


def test_cs2_29_line_endings_are_not_altered_before_hashing(tmp_path: Path) -> None:
    got = versions(
        tmp_path, {"prompts/system.md": LF}, {"prompts/system.md": CRLF}, declared=PROMPT
    )
    assert got == [(sha(LF), sha(CRLF))]


@pytest.mark.parametrize(
    "attributes",
    ["* text=auto eol=crlf\n", "*.md text eol=lf\n", "*.md text working-tree-encoding=UTF-16\n"],
)
def test_cs2_29_the_bytes_hashed_are_the_ones_git_stores_whatever_the_repo_s_attributes_say(
    attributes: str, tmp_path: Path
) -> None:
    old = {".gitattributes": attributes, "prompts/system.md": LF}
    new = {".gitattributes": attributes, "prompts/system.md": CRLF}
    r, _, registry = history(tmp_path, old, new, declared=PROMPT)
    r.git("config", "core.autocrlf", "true")
    assert [(c.before, c.after) for c in oh.polled(oh.setup(registry))] == [(sha(LF), sha(CRLF))]


def test_cs2_29_bytes_that_are_not_text_are_hashed_as_they_are(tmp_path: Path) -> None:
    old, new = b"\x00\xff\xfe binary \r\n\x00", b"\x00\xff\xfe binary \n\x00"
    assert versions(
        tmp_path, {"prompts/system.md": old}, {"prompts/system.md": new}, declared=PROMPT
    ) == [(sha(old), sha(new))]


def test_cs2_29_with_a_hash_key_every_hash_is_an_hmac_under_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = cases.declared_keyed(tmp_path)
    assert case.key is not None
    monkeypatch.setenv(HASH_KEY_ENV, case.key)
    got = holds(case, hash_key_env=HASH_KEY_ENV)
    hashes = [v for r in got for v in (r["before"], r["after"]) if v and ":" in v]
    assert hashes and all(
        v.startswith("hmac-sha256:") and len(v) == len("hmac-sha256:") + 64 for v in hashes
    )


def test_cs2_29_the_keyed_version_differs_from_the_unkeyed_one_and_again_under_another_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _, _, registry = history(
        tmp_path, {"prompts/system.md": P0}, {"prompts/system.md": P1}, declared=PROMPT
    )

    def after(**settings: Any) -> str:
        (change,) = oh.polled(oh.setup(registry, **settings))
        return str(change.after)

    plain = after()
    monkeypatch.setenv(HASH_KEY_ENV, "key-one")
    one = after(hash_key_env=HASH_KEY_ENV)
    monkeypatch.setenv(HASH_KEY_ENV, "key-two")
    two = after(hash_key_env=HASH_KEY_ENV)
    assert plain == sha(P1)
    assert one == "hmac-sha256:" + hmac.new(b"key-one", P1, hashlib.sha256).hexdigest()
    assert two == "hmac-sha256:" + hmac.new(b"key-two", P1, hashlib.sha256).hexdigest()
    assert len({plain, one, two}) == 3
    # Without the setting, the variable changes nothing.
    assert after() == plain


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_cs2_29_a_hash_key_variable_that_is_unset_or_empty_is_an_instrument_error(
    value: str | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _, _, registry = history(
        tmp_path, {"prompts/system.md": P0}, {"prompts/system.md": P1}, declared=PROMPT
    )
    if value is not None:
        monkeypatch.setenv(HASH_KEY_ENV, value)
    oh.assert_failed(oh.intake(oh.setup(registry, hash_key_env=HASH_KEY_ENV)))


# --- CS2.30: ids, hashes and what is absent ---------------------------------------------------------

INDEX = [decl("kb-index", "index", ["index/build.json"], read="id", key="index.build")]
MEMORY = [decl("agent-memory", "memory", ["memory/id.txt"], read="id")]


def test_cs2_30_a_declared_id_that_is_an_identifier_is_emitted_as_it_stands(tmp_path: Path) -> None:
    got = versions(
        tmp_path,
        {"memory/id.txt": "snap-2026-11-01\n"},
        {"memory/id.txt": "\n  snap-2026-11-12\t\n"},
        declared=MEMORY,
    )
    assert got == [("snap-2026-11-01", "snap-2026-11-12")]


def test_cs2_30_a_declared_id_at_a_key_is_the_value_at_that_key(tmp_path: Path) -> None:
    got = versions(
        tmp_path,
        {"index/build.json": cases.index("idx-480")},
        {"index/build.json": cases.index("idx-481")},
        declared=INDEX,
    )
    assert got == [("idx-480", "idx-481")]


def test_cs2_30_a_declared_id_may_be_a_whole_number_and_may_sit_in_a_toml_file(
    tmp_path: Path,
) -> None:
    declared = [decl("kb-index", "index", ["index/build.toml"], read="id", key="index.build")]
    old, new = b'[index]\nbuild = 480\nname = "kb"\n', b'[index]\nbuild = 481\nname = "kb"\n'
    assert versions(
        tmp_path, {"index/build.toml": old}, {"index/build.toml": new}, declared=declared
    ) == [("480", "481")]


def test_cs2_30_a_change_to_another_key_of_the_file_is_not_a_change_to_the_id(
    tmp_path: Path,
) -> None:
    old = b'{"index": {"build": "idx-480", "chunks": 512}}\n'
    new = b'{"index": {"chunks": 1024, "build": "idx-480"}, "note": "re-chunked"}\n'
    assert (
        versions(tmp_path, {"index/build.json": old}, {"index/build.json": new}, declared=INDEX)
        == []
    )


@pytest.mark.parametrize("value", ["new checkout flow", "idxé-481", "x" * 201])
def test_cs2_30_a_declared_id_that_is_not_an_identifier_is_emitted_as_a_hash(
    value: str, tmp_path: Path
) -> None:
    got = versions(
        tmp_path, {"memory/id.txt": "snap-1\n"}, {"memory/id.txt": f"  {value}\n"}, declared=MEMORY
    )
    ((before, after),) = got
    assert before == "snap-1"
    assert after.startswith("sha256:") and len(after) == len("sha256:") + 64 and value not in after
    # The hash is of the value's own text.
    assert after == "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("text", [b"true", b"true\n", b"idx-481", b"x"])
def test_cs2_30_with_read_hash_no_part_of_the_file_s_text_is_in_the_version_however_short(
    text: bytes, tmp_path: Path
) -> None:
    declared = [decl("flag-file", "config", ["config/flag.txt"])]
    ((before, after),) = versions(
        tmp_path, {"config/flag.txt": b"false"}, {"config/flag.txt": text}, declared=declared
    )
    assert (before, after) == (sha(b"false"), sha(text))
    assert text.decode().strip() not in after


def test_cs2_30_a_file_missing_at_a_tip_gives_absent(tmp_path: Path) -> None:
    trees = [{"app.py": "0\n"}, {"app.py": "1\n", "prompts/system.md": P0}, {"app.py": "2\n"}]
    assert versions(tmp_path, *trees, declared=PROMPT) == [("absent", sha(P0)), (sha(P0), "absent")]


def test_cs2_30_a_file_missing_at_both_tips_is_not_a_change(tmp_path: Path) -> None:
    assert (
        versions(tmp_path, {"app.py": "0\n"}, {"app.py": "1\n"}, declared=PROMPT + INDEX + MEMORY)
        == []
    )


def test_cs2_30_a_key_missing_at_a_tip_gives_absent(tmp_path: Path) -> None:
    trees = [
        {"index/build.json": b'{"index": {"chunks": 512}}\n'},
        {"index/build.json": cases.index("idx-481")},
        {"index/build.json": b'{"other": 1}\n'},
        {"app.py": "the file itself is gone\n"},
    ]
    assert versions(tmp_path, *trees, declared=INDEX) == [
        ("absent", "idx-481"),
        ("idx-481", "absent"),
    ]


@pytest.mark.parametrize(
    "name,broken", [("index/build.json", b'{"index": '), ("index/build.toml", b"[index\nbuild = ")]
)
def test_cs2_30_a_file_with_a_key_that_does_not_parse_at_a_tip_is_an_instrument_error(
    name: str, broken: bytes, tmp_path: Path
) -> None:
    declared = [decl("kb-index", "index", [name], read="id", key="index.build")]
    good = cases.index("idx-480") if name.endswith(".json") else b'[index]\nbuild = "idx-480"\n'
    _, _, registry = history(tmp_path, {name: good}, {name: broken}, declared=declared)
    oh.assert_failed(oh.intake(oh.setup(registry)))


# --- a declared id that is neither text nor a whole number --------------------

NOT_AN_ID_JSON = {
    "true": b"true",
    "false": b"false",
    "a-fraction": b"1.5",
    "null": b"null",
    "a-list": b'["idx-481"]',
    "a-mapping": b'{"id": "idx-481"}',
}
NOT_AN_ID_TOML = {
    "true": b"true",
    "a-fraction": b"1.5",
    "a-date": b"2026-11-12",
    "a-list": b'["idx-481"]',
    "a-table": b'{ id = "idx-481" }',
}


@pytest.mark.parametrize("where", ["at-the-earlier-tip", "at-the-later-tip"])
@pytest.mark.parametrize("value", sorted(NOT_AN_ID_JSON))
def test_cs2_declared_id_a_declared_id_that_is_neither_text_nor_a_whole_number_is_an_instrument_error(
    value: str, where: str, tmp_path: Path
) -> None:
    good, bad = (
        cases.index("idx-480"),
        b'{"index": {"build": ' + NOT_AN_ID_JSON[value] + b', "chunks": 512}}\n',
    )
    trees = (bad, good) if where == "at-the-earlier-tip" else (good, bad)
    _, _, registry = history(
        tmp_path, {"index/build.json": trees[0]}, {"index/build.json": trees[1]}, declared=INDEX
    )
    got = oh.intake(oh.setup(registry))
    oh.assert_failed(got)
    assert got.refused == ()


@pytest.mark.parametrize("value", sorted(NOT_AN_ID_TOML))
def test_cs2_declared_id_the_same_in_a_toml_file(value: str, tmp_path: Path) -> None:
    declared = [decl("kb-index", "index", ["index/build.toml"], read="id", key="index.build")]
    good, bad = (
        b'[index]\nbuild = "idx-480"\n',
        b"[index]\nbuild = " + NOT_AN_ID_TOML[value] + b"\n",
    )
    _, _, registry = history(
        tmp_path, {"index/build.toml": good}, {"index/build.toml": bad}, declared=declared
    )
    oh.assert_failed(oh.intake(oh.setup(registry)))


def test_cs2_declared_id_text_and_a_whole_number_are_the_two_values_that_are_taken(
    tmp_path: Path,
) -> None:
    # The control for the refusals above: the same file with the value as text, then as a whole number.
    got = versions(
        tmp_path,
        {"index/build.json": b'{"index": {"build": "idx-480"}}\n'},
        {"index/build.json": b'{"index": {"build": 481}}\n'},
        declared=INDEX,
    )
    assert got == [("idx-480", "481")]


def test_cs2_declared_id_the_failure_shows_nothing_of_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    marker = "MARK7NOTANID7Q"
    bad = ('{"index": {"build": ["' + marker + '"], "note": "' + marker + '"}}\n').encode()
    _, _, registry = history(
        tmp_path,
        {"index/build.json": cases.index("idx-480")},
        {"index/build.json": bad},
        declared=INDEX,
    )
    with oh.all_logs(monkeypatch) as logs:
        got = oh.intake(oh.setup(registry))
    oh.assert_failed(got)
    oh.assert_no_marker([marker], oh.raised_text(got.error), logs.text(), oh.h.everything_in(got))


def test_cs2_declared_id_the_reference_fails_on_the_same_values() -> None:
    # Needs no adapter: the oracle of the generated histories holds the rule too.
    node = ref.Declared("kb-index", "index", ("index/build.json",), read="id", key="index.build")
    for value in NOT_AN_ID_JSON.values():
        with pytest.raises(ref.Fails):
            ref.version(node, {"index/build.json": b'{"index": {"build": ' + value + b"}}"})
    assert ref.version(node, {"index/build.json": b'{"index": {"build": 481}}'}) == "481"


# --- a declared id written with a fractional part ------------------------------

WITH_A_FRACTION = ["481.0", "480.00", "0.0", "-481.0", "481.5", "4.81e2"]


@pytest.mark.parametrize("where", ["at-the-earlier-tip", "at-the-later-tip"])
@pytest.mark.parametrize("written", WITH_A_FRACTION)
def test_cs2_fractional_id_a_declared_id_written_with_a_fractional_part_is_an_instrument_error(
    written: str, where: str, tmp_path: Path
) -> None:
    # 481.0 included: what is written is not a whole number, whatever it is equal to.
    good, bad = cases.index("idx-480"), ('{"index": {"build": ' + written + "}}\n").encode()
    trees = (bad, good) if where == "at-the-earlier-tip" else (good, bad)
    _, _, registry = history(
        tmp_path, {"index/build.json": trees[0]}, {"index/build.json": trees[1]}, declared=INDEX
    )
    got = oh.intake(oh.setup(registry))
    oh.assert_failed(got)
    assert got.refused == ()


@pytest.mark.parametrize("written", ["481.0", "480.00", "4.81e2"])
def test_cs2_fractional_id_the_same_in_a_toml_file(written: str, tmp_path: Path) -> None:
    declared = [decl("kb-index", "index", ["index/build.toml"], read="id", key="index.build")]
    good, bad = b"[index]\nbuild = 480\n", f"[index]\nbuild = {written}\n".encode()
    _, _, registry = history(
        tmp_path, {"index/build.toml": good}, {"index/build.toml": bad}, declared=declared
    )
    oh.assert_failed(oh.intake(oh.setup(registry)))


def test_cs2_fractional_id_the_same_number_written_whole_is_taken_and_never_given_a_fraction(
    tmp_path: Path,
) -> None:
    # The control: 480 and 481 as whole numbers are the ids "480" and "481".
    got = versions(
        tmp_path,
        {"index/build.json": b'{"index": {"build": 480}}\n'},
        {"index/build.json": b'{"index": {"build": 481}}\n'},
        declared=INDEX,
    )
    assert got == [("480", "481")]


def test_cs2_fractional_id_the_reference_fails_on_the_same_values() -> None:
    # Needs no adapter.
    node = ref.Declared("kb-index", "index", ("index/build.json",), read="id", key="index.build")
    for written in WITH_A_FRACTION:
        with pytest.raises(ref.Fails):
            ref.version(
                node, {"index/build.json": ('{"index": {"build": ' + written + "}}").encode()}
            )


# --- CS2.31: pinning -----------------------------------------------------------------------------------


def test_cs2_31_an_index_or_memory_change_offers_no_side_and_is_never_asked_for_a_pin(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    loaded = oh.setup(case.registry)
    unpinned = [c for c in oh.polled(loaded) if c.kind in ("index", "memory")]
    assert len(unpinned) == 3 and all(c.pinnable == frozenset() for c in unpinned)
    asked: list[str] = []
    monkeypatch.setattr(
        type(loaded.source), "pin", lambda self, *, change, side: asked.append(side)
    )
    for change in unpinned:
        for side in ("before", "after"):
            with pytest.raises(ValueError):
                pu.run_pin(loaded, change=change, side=side)
    assert asked == []


def test_cs2_31_a_prompt_schema_or_config_change_is_pinned_at_the_movement_s_tips(
    tmp_path: Path,
) -> None:
    case = cases.declared(tmp_path)
    loaded = oh.setup(case.registry)
    pinned = [c for c in oh.polled(loaded) if c.kind in ("prompt", "tool_schema", "config")]
    assert sorted(c.kind for c in pinned) == ["config", "prompt", "prompt", "tool_schema"]
    tips = {at(1): ("c0", "c1"), at(3): ("c2", "c3"), at(5): ("c4", "c5")}
    for change in pinned:
        assert change.pinnable == oh.BOTH
        earlier, later = (case.ids[name] for name in tips[change.effective_at])
        assert pu.run_pin(loaded, change=change, side="after") == pu.Pin(
            side="after", kind="commit", ref=later
        )
        assert pu.run_pin(loaded, change=change, side="before") == pu.Pin(
            side="before", kind="commit", ref=earlier
        )


def test_cs2_31_a_side_whose_file_is_absent_is_still_pinned_at_its_tip(tmp_path: Path) -> None:
    case = cases.declared(tmp_path)
    loaded = oh.setup(case.registry)
    (config,) = [c for c in oh.polled(loaded) if c.kind == "config"]
    assert config.after == "absent" and config.pinnable == oh.BOTH
    assert pu.run_pin(loaded, change=config, side="after") == pu.Pin(
        side="after", kind="commit", ref=case.ids["c3"]
    )


def test_cs2_31_pin_is_none_when_the_movement_has_left_the_log(tmp_path: Path) -> None:
    case = cases.declared(tmp_path)
    loaded = oh.setup(case.registry)
    (first, *_) = [c for c in oh.polled(loaded) if c.kind == "prompt"]
    assert pu.run_pin(loaded, change=first, side="after") is not None
    case.repos[0].git("reflog", "expire", "--expire=all", og.WATCHED)
    assert case.repos[0].entries() == []
    assert pu.run_pin(loaded, change=first, side="after") is None
    assert pu.run_pin(loaded, change=first, side="before") is None


def test_cs2_31_pin_is_none_when_the_tip_can_no_longer_be_read(tmp_path: Path) -> None:
    case = cases.declared(tmp_path)
    loaded = oh.setup(case.registry)
    (first, *_) = [c for c in oh.polled(loaded) if c.kind == "prompt"]
    case.repos[0].drop(case.ids["c0"])
    assert pu.run_pin(loaded, change=first, side="before") is None
    assert pu.run_pin(loaded, change=first, side="after") == pu.Pin(
        side="after", kind="commit", ref=case.ids["c1"]
    )


# --- CS2.19, CS2.13, CS2.23: the clone ----------------------------------------------------------------


def test_cs2_19_a_shallow_clone_gives_the_setup_source_exactly_what_a_whole_clone_does(
    tmp_path: Path,
) -> None:
    full, shallow, ids = cases.shallow_pair(tmp_path)
    _, expected = cases.shallow_rows(ids)
    answers = [
        oh.polled(
            oh.setup(
                [entry(clone, services=cases.SHALLOW_SERVICES, declared=cases.SHALLOW_DECLARED)]
            ),
            oh.FETCHED_SINCE,
        )
        for clone in (full, shallow)
    ]
    assert answers[0] == answers[1]
    assert oh.rows(answers[1]) == ref.ordered(expected)


def test_cs2_19_a_shallow_clone_reports_a_movement_whose_earlier_tip_it_dropped_with_no_before(
    tmp_path: Path,
) -> None:
    _, shallow, ids = cases.shallow_pair(tmp_path)
    shallow.drop(ids["c1"])
    registered = entry(shallow, services=cases.SHALLOW_SERVICES, declared=cases.SHALLOW_DECLARED)
    got = oh.rows(oh.polled(oh.setup([registered]), oh.FETCHED_SINCE))
    assert got == ref.setup([oh.model_of(shallow, registered)])
    assert (got[0]["before"], got[0]["after"], got[0]["pinnable"]) == (
        None,
        sha(P1),
        frozenset({"after"}),
    )


@pytest.mark.parametrize("broken", ["missing", "not-a-repo", "no-ref", "no-log"])
def test_cs2_13_cs2_23_a_clone_the_setup_source_cannot_read_fails_the_whole_poll(
    broken: str, tmp_path: Path
) -> None:
    good, _, good_registry = history(
        tmp_path / "good", {"prompts/system.md": P0}, {"prompts/system.md": P1}, declared=PROMPT
    )
    bad, _, _ = history(tmp_path / "bad", {"p.md": P0}, {"p.md": P1}, declared=[])
    registry = good_registry + [
        entry(
            bad,
            "other-agent",
            services=[oh.svc("other-api")],
            declared=[decl("other-prompt", "prompt", ["p.md"])],
        )
    ]
    assert len(oh.polled(oh.setup(registry))) == 2
    if broken == "missing":
        shutil.rmtree(bad.path)
    elif broken == "not-a-repo":
        shutil.rmtree(bad.dot_git)
    elif broken == "no-ref":
        bad.git("update-ref", "-d", og.WATCHED)
    else:
        bad.log_path().unlink()
    oh.assert_failed(oh.intake(oh.setup(registry)))


# --- a movement whose later tip cannot be read --------------------------------


def test_cs2_lost_tip_nothing_is_reported_at_a_movement_whose_later_tip_cannot_be_read_and_the_next_reports_every_node(
    tmp_path: Path,
) -> None:
    case = cases.declared_later_gone(tmp_path)
    got = holds(case)
    assert [r for r in got if r["at"] == at(1)] == [], (
        "the version at a commit that cannot be read is not known, and none is made up"
    )
    second = [r for r in got if r["at"] == at(2)]
    assert sorted(r["kind"] for r in second) == [
        "config",
        "index",
        "memory",
        "prompt",
        "tool_schema",
    ]
    assert all(r["before"] is None and "before" not in r["pinnable"] for r in second)
    # The prompt is the same at the commit that cannot be read and at the next: it is reported all the same.
    assert [r["after"] for r in second if r["kind"] == "prompt"] == [sha(P1)]
    assert all(r["before"] is not None for r in got if r["at"] > at(2)), (
        "and every later change has its `before` again"
    )


def test_cs2_lost_tip_the_poll_succeeds_for_every_interval_before_at_and_after_the_lost_tip(
    tmp_path: Path,
) -> None:
    case = cases.declared_later_gone(tmp_path)
    assert case.setup is not None
    loaded = oh.setup(case.registry)
    for since, until in (
        (oh.SINCE, at(1)),
        (at(1), at(2)),
        (at(2), at(3)),
        (at(1), at(3)),
        (at(3), oh.UNTIL),
        (oh.SINCE, oh.UNTIL),
    ):
        assert oh.rows(oh.polled(loaded, since, until)) == ref.inside(case.setup, since, until), (
            since,
            until,
        )
    assert oh.polled(loaded, at(1), at(2)) == ()


def test_cs2_lost_tip_when_the_tip_the_ref_is_at_now_cannot_be_read_nothing_is_reported_there(
    tmp_path: Path,
) -> None:
    case = cases.declared_last_gone(tmp_path)
    got = holds(case)
    assert [r for r in got if r["at"] == at(5)] == [] and len(got) == 5
    assert oh.polled(oh.setup(case.registry), at(5), oh.UNTIL) == ()


def test_cs2_lost_tip_the_change_the_next_movement_reports_is_pinned_at_its_later_tip_only(
    tmp_path: Path,
) -> None:
    case = cases.declared_later_gone(tmp_path)
    loaded = oh.setup(case.registry)
    (prompt,) = [c for c in oh.polled(loaded, at(2), at(3)) if c.kind == "prompt"]
    assert prompt.before is None and prompt.pinnable == frozenset({"after"})
    assert pu.run_pin(loaded, change=prompt, side="after") == pu.Pin(
        side="after", kind="commit", ref=case.ids["c2"]
    )


def test_cs2_lost_tip_a_shallow_clone_that_dropped_a_later_tip_reports_by_the_same_rule(
    tmp_path: Path,
) -> None:
    _, shallow, ids = cases.shallow_pair(tmp_path)
    shallow.drop(ids["c3"])  # the later tip of the second movement, the earlier tip of the third
    registered = entry(shallow, services=cases.SHALLOW_SERVICES, declared=cases.SHALLOW_DECLARED)
    got = oh.rows(oh.polled(oh.setup([registered]), oh.FETCHED_SINCE))
    assert got == ref.setup([oh.model_of(shallow, registered)])
    assert [(r["at"], r["before"], r["after"]) for r in got] == [
        (at(1), sha(P0), sha(P1)),
        (at(3), None, sha(P0)),
        (at(4), sha(P0), sha(P1)),
    ]
