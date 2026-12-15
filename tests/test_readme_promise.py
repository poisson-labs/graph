"""README.md is Graph's promise page: it lists every document Graph prints or writes, states the
rule those documents follow within a major, and lists each refusal class's closed list of reason
words.

The promise is the README's "What is in it" section and the sections it links to. The lists the
README is checked against are read from the code, not written here: every schema id is a string
in `src/poisson_graph` that is exactly an id (`poisson.<name>/<major>`), and every reason word is
the first argument of a refusal class's constructor wherever the package raises one. A new
document or a new reason word therefore fails these tests until the README lists it.

The rule is stated in its own words in one paragraph or list item of the promise: within a
major, only new optional keys are added, and readers ignore keys they do not know, at every
level. That Graph's own readers do so is `test_dwn1_09`'s, not these tests'.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "poisson_graph"
SCHEMA_ID = re.compile(r"^poisson[a-z_-]*\.[a-z_]+/[0-9]+$")
#: The refusal class every class below derives from; each carries a reason word and one line.
REFUSAL_BASE = "DownstreamError"
#: The rule's own words; one paragraph or item of the promise holds them all.
RULE_WORDS = (
    "within a major",
    "new optional keys",
    "ignore keys they do not know",
    "at every level",
)


# --- what the code holds -----------------------------------------------------------------------


def modules() -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(SRC.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def schema_ids() -> set[str]:
    """Every string in the package's source that is exactly a schema id."""
    return {
        node.value
        for _, tree in modules()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and SCHEMA_ID.match(node.value)
    }


def _called(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def refusal_classes() -> set[str]:
    """The classes that derive from `DownstreamError`, however deep, by their names in the source."""
    bases: dict[str, set[str]] = {}
    for _, tree in modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases.setdefault(node.name, set()).update(
                    b.id if isinstance(b, ast.Name) else b.attr
                    for b in node.bases
                    if isinstance(b, (ast.Name, ast.Attribute))
                )
    found: set[str] = set()
    grew = True
    while grew:
        grew = False
        for name, of in bases.items():
            if name not in found and of & (found | {REFUSAL_BASE}):
                found.add(name)
                grew = True
    return found


def _handlers(tree: ast.Module) -> dict[int, tuple[str, str]]:
    """For each `except C as e:` handler, the line span of its body mapped to (e, C)."""
    spans: dict[int, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.name and isinstance(node.type, ast.Name):
            for inner in node.body:
                for sub in ast.walk(inner):
                    if hasattr(sub, "lineno"):
                        spans[sub.lineno] = (node.name, node.type.id)
    return spans


def reason_words() -> dict[str, set[str]]:
    """Each refusal class's reason words: the literal first argument wherever it is made. A
    reason passed on from another error (`raise SetupError(error.reason, ...)` inside
    `except UnreadSetup as error:`) takes every literal reason that error is made with. A reason
    that is neither is reported, so the list cannot be derived short."""
    classes = refusal_classes()
    literal: dict[str, set[str]] = {}
    passed_on: list[tuple[str, str, str]] = []
    for path, tree in modules():
        spans = _handlers(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = _called(node)
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                literal.setdefault(str(name), set()).add(first.value)
            elif name in classes:
                held = spans.get(node.lineno)
                if (
                    isinstance(first, ast.Attribute)
                    and first.attr == "reason"
                    and isinstance(first.value, ast.Name)
                    and held is not None
                    and held[0] == first.value.id
                ):
                    passed_on.append((name, held[1], f"{path.relative_to(ROOT)}:{node.lineno}"))
                else:
                    raise AssertionError(
                        f"a {name} is made with a reason that is not a word: {path.relative_to(ROOT)}:{node.lineno}"
                    )
    words = {name: set(literal.get(name, set())) for name in classes}
    for name, source, where in passed_on:
        assert literal.get(source), (
            f"{where} passes on the reason of {source}, which is made with no literal reason"
        )
        words[name] |= literal[source]
    return {name: found for name, found in words.items() if found}


# --- what the README promises -------------------------------------------------------------------


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def _sections() -> dict[str, str]:
    """Each `##`-or-deeper section of the README by its anchor, up to the next heading of the
    same or a higher level. Fenced code is left in."""
    lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    fenced = False
    heads: list[tuple[int, int, str]] = []
    for index, line in enumerate(lines):
        if line.startswith("```"):
            fenced = not fenced
        match = None if fenced else re.match(r"^(#{2,6}) (.+)$", line)
        if match:
            heads.append((index, len(match.group(1)), match.group(2)))
    found: dict[str, str] = {}
    for at, (index, level, title) in enumerate(heads):
        end = next((i for i, lv, _ in heads[at + 1 :] if lv <= level), len(lines))
        found[_slug(title)] = "\n".join(lines[index:end])
    return found


def promise() -> str:
    """'What is in it' and every section of the README it links to by anchor."""
    sections = _sections()
    assert "what-is-in-it" in sections, "README.md has no 'What is in it' section"
    taken = ["what-is-in-it"]
    for anchor in re.findall(r"\]\(#([\w-]+)\)", sections["what-is-in-it"]):
        if anchor in sections and anchor not in taken:
            taken.append(anchor)
    return "\n\n".join(sections[a] for a in taken)


def units(text: str) -> list[str]:
    """The promise cut into table rows, list items (with their continuation lines) and
    paragraphs, each with its whitespace closed up."""
    found: list[str] = []
    current: list[str] = []

    def close() -> None:
        if current:
            found.append(re.sub(r"\s+", " ", " ".join(current)).strip())
            current.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            close()
        elif stripped.startswith("|"):
            close()
            found.append(re.sub(r"\s+", " ", stripped))
        elif re.match(r"^([-*+]|\d+[.)]) ", stripped):
            close()
            current.append(stripped)
        else:
            current.append(stripped)
    close()
    return found


def plain(unit: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`*_]", " ", unit)).lower()


# --- the tests -----------------------------------------------------------------------------------


def test_the_schema_ids_are_read_from_the_code_and_hold_at_least_graph_s_seven_documents() -> None:
    assert {
        "poisson.change/1",
        "poisson.change_set/1",
        "poisson.downstream/1",
        "poisson.run_layer/1",
        "poisson.system_map/1",
        "poisson.walk/1",
        "poisson.walk_receipt/1",
    } <= schema_ids()


def test_the_promise_lists_every_document_graph_prints_or_writes_by_its_schema_id() -> None:
    text = promise()
    missing = sorted(i for i in schema_ids() if f"`{i}`" not in text)
    assert missing == [], (
        f"README.md's 'What is in it' (and the sections it links to) does not list {missing}"
    )


def test_the_promise_states_the_additive_rule_for_documents_within_a_major_in_one_place() -> None:
    stated = [u for u in units(promise()) if all(w in plain(u) for w in RULE_WORDS)]
    assert stated, (
        "no paragraph or item of README.md's promise states the rule: within a major, only new optional keys; "
        "readers ignore keys they do not know, at every level"
    )


def test_the_reason_words_are_read_from_the_code_for_each_refusal_class() -> None:
    words = reason_words()
    assert {"SetupError", "RepoError", "LayerError"} <= set(words)
    assert {"not_found", "not_toml", "no_system_name", "not_at_head"} <= words["SetupError"]
    assert "partial_clone" in words["RepoError"] and "folder_not_own" in words["LayerError"]


def test_the_promise_lists_each_refusal_class_with_every_reason_word_it_can_raise_in_one_place() -> (
    None
):
    pieces = units(promise())
    for name, words in sorted(reason_words().items()):
        naming = [u for u in pieces if f"`{name}`" in u]
        assert naming, f"README.md's promise does not name the refusal class `{name}`"
        complete = [u for u in naming if all(f"`{w}`" in u for w in words)]
        if not complete:
            best = max(naming, key=lambda u: sum(f"`{w}`" in u for w in words))
            missing = sorted(w for w in words if f"`{w}`" not in best)
            raise AssertionError(
                f"no row or item of README.md's promise lists `{name}` with all its reasons; missing {missing}"
            )
