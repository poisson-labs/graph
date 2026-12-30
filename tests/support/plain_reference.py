"""What `poisson-graph downstream` prints at a terminal, worked out a second time.

`expected(document, width)` gives the lines for one answer from its JSON alone (the document
`poisson.downstream/1`, as a dictionary). It shares no code with the package, so a line the
command leaves out, words otherwise, or puts under another label shows as a difference.

The rules it follows:

- A verdict line (`answered` or `no match`, two spaces, the sentence), an empty line, then
  `label  value` lines: two spaces, the label padded to eleven characters, two spaces, the value.
- A line is broken only at a space between two units. A unit is a name, a path, an id, a count
  with the word it counts, `and N more`, a scenario with its runs, or an option with its
  placeholder. A unit wider than a line is printed whole.
- A list shows its first eight entries and then `and N more`.
- What could not be placed or read stands first, under `incomplete`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

LABELS = (
    "incomplete",
    "asked",
    "changed",
    "reaches",
    "scenarios",
    "reached",
    "not reached",
    "not known",
    "nearest",
    "on the map",
    "json",
)
#: The kinds of node, in the order they are listed, with the word for one and for several.
KIND_WORDS = {
    "agent": ("agent", "agents"),
    "service": ("service", "services"),
    "job": ("job", "jobs"),
    "channel": ("channel", "channels"),
    "shared": ("shared part", "shared parts"),
    "memory": ("memory store", "memory stores"),
    "index": ("index", "indexes"),
    "model": ("model", "models"),
    "prompt": ("prompt", "prompts"),
    "tool": ("tool", "tools"),
}
#: Why it is not known whether a scenario is reached: for one scenario, and for several.
REASONS = {
    "no_runs": (
        "no run of it is recorded yet, so whether the change reaches it is not known",
        "no run of them is recorded yet, so whether the change reaches them is not known",
    ),
    "too_few_runs": (
        "fewer than {runs} of it are recorded: too few to say the change does not reach it",
        "fewer than {runs} of them are recorded: too few to say the change does not reach them",
    ),
    "stale": (
        "its recorded runs go back to before the last change to the agent or a core part",
        "their recorded runs go back to before the last change to the agent or a core part",
    ),
    "not_observed": (
        "the change reaches the agent by a way that recorded runs do not show",
        "the change reaches the agent by a way that recorded runs do not show",
    ),
    "undeclared_tool": (
        "its runs called a tool that nothing on the map serves, so what is behind that tool is not known",
        "their runs called a tool that nothing on the map serves, so what is behind that tool is not known",
    ),
    "stale_map": (
        "a link on the path was last seen or confirmed before something at one of its ends changed",
        "a link on the path was last seen or confirmed before something at one of its ends changed",
    ),
    "dead_end": (
        "the change is handed on to a part that the map shows nothing after, so where it ends is not known",
        "the change is handed on to a part that the map shows nothing after, so where it ends is not known",
    ),
    "unmatched_path": (
        "a file that changed is on no node of the map, so what it touches is not known",
        "a file that changed is on no node of the map, so what it touches is not known",
    ),
}
NOT_REACHED = (
    "none of its recorded runs called what changed on the map or anything it reaches",
    "none of their recorded runs called what changed on the map or anything it reaches",
)
CLOSING = "what that reaches is not known, so the lines below are not the whole answer"
NOT_LOOKED_AT = "no changed node reaches the agent on this map today"
JSON_LINE = "add --json, or pipe the output, to get the whole answer"
NO_MATCH = "the name matches no node on the map"
NO_DATE = "1970-01-01T00:00:00Z"
SHOWN = 8
INDENT = 15
NARROWEST = 40
#: Holds the words of a unit together until the lines are broken. No value can hold it: a value's
#: own control characters have been written as escapes by then.
HELD = "\x00"


def escaped(text: str) -> str:
    """A value as it is shown: each character that is not printable as Python writes it."""
    return "".join(ch if ch.isprintable() else repr(ch)[1:-1] for ch in text)


def unit(text: str) -> str:
    return text.replace(" ", HELD)


def value(text: str) -> str:
    return unit(escaped(text))


def counted(number: int, one: str, several: str) -> str:
    return unit(f"{number:,} {one if number == 1 else several}")


def listed(entries: Sequence[str]) -> str:
    """Entries that are units already: the first eight, then how many more there are."""
    shown = ", ".join(entries[:SHOWN])
    more = len(entries) - SHOWN
    return shown if more <= 0 else f"{shown}, {unit(f'and {more:,} more')}"


def once(entries: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(entries))


def broken(text: str, width: int | None, first: str, later: str) -> list[str]:
    """The text's units laid out between two indents."""
    units = [word.replace(HELD, " ") for word in text.split(" ")]
    lines = [first + units[0]]
    for one in units[1:]:
        if width is None or len(lines[-1]) + 1 + len(one) <= max(width, NARROWEST):
            lines[-1] += " " + one
        else:
            lines.append(later + one)
    return lines


def by_kind(nodes: Sequence[str], known: Mapping[str, tuple[str, str]]) -> str:
    parts = []
    for kind, words in KIND_WORDS.items():
        names = [value(known[node][1]) for node in nodes if known[node][0] == kind]
        if names:
            parts.append(f"{counted(len(names), *words)}: {listed(names)}")
    return "; ".join(parts)


def scenarios(entries: Sequence[str], count: int) -> str:
    return f"{counted(count, 'scenario', 'scenarios')}: {listed(entries)}"


def left_out(document: Mapping[str, Any]) -> list[str]:
    """What the answer could not place or read, one sentence an item. Empty when nothing was
    left out."""
    asked = document["asked"]
    paths = document["walk"]["input"]["unmatched_paths"]
    unplaced = asked["unplaced"]
    unread = [
        entry["repo"]
        for entry in asked["repos"]
        if asked["ask"] == "working_tree" and entry["looked_at"] is False
    ]
    items = []
    if paths:
        items.append(
            f"{counted(len(paths), 'file', 'files')} on no node of the map: {listed([value(p) for p in paths])}"
        )
    if unplaced:
        item = f"{counted(len(unplaced), 'file', 'files')} in no repo this command was told of ({unit('--here NAME')}, {unit('--repo NAME=PATH')})"
        declared = [value(entry["repo"]) for entry in asked["repos"] if entry["declared"] is True]
        items.append(item + (f"; the map's repos: {listed(declared)}" if declared else ""))
    if unread:
        items.append(
            f"{counted(len(unread), 'repo', 'repos')} not read ({unit('--repo NAME=PATH')}): {listed([value(r) for r in unread])}"
        )
    # the name `--here` gave, where it is no repo of the map: said once, of its own files first
    repos = [entry["repo"] for entry in asked["repos"] if entry["declared"] is True]
    if asked["home_from"] == "home" and asked["home"] not in repos:
        tail = f"; the map has no repo named {value(asked['home'])}"
        tail += f", it has: {listed([value(r) for r in repos])}" if repos else ""
        if any(path.startswith(f"{asked['home']}:") for path in paths or ()):
            items[0] += tail
        elif unread:
            items[-1] += tail
    return items


def what_was_asked(asked: Mapping[str, Any]) -> str:
    looked_at = [value(entry["repo"]) for entry in asked["repos"] if entry["looked_at"] is True]
    if asked["ask"] == "node":
        text = f"the node {value(asked['name'])}"
        if asked["change_kind"] is not None:
            text += f", change kind {asked['change_kind']}"
    elif asked["ask"] == "files":
        text = counted(asked["files"]["given"], "file", "files")
    elif asked["ask"] == "working_tree":
        if not looked_at:
            text = "the uncommitted changes; no repo was read"
        else:
            text = f"the uncommitted changes in {listed(looked_at)}"
            if asked["since"] is not None:
                text += f", and the commits of {value(asked['home'])} since {asked['since'][:12]}"
    else:
        first, *others = asked["merge_bases"]
        text = f"the commits of {looked_at[0]} from {first[:12]}"
        if others:
            text += f" and {counted(len(others), 'more merge base', 'more merge bases')}"
        text += f" to {asked['head'][:12]}"
    if asked["environment"] is not None:
        text += f"; environment {value(asked['environment'])}"
    if asked["as_of"] is not None and asked["as_of"] != NO_DATE:
        text += f"; as of {asked['as_of']}"
    return text


def statements(document: Mapping[str, Any]) -> list[tuple[str, list[str]]]:
    """Each label with its sentences, in order."""
    asked, walk = document["asked"], document["walk"]
    known = {node["id"]: (node["kind"], node["name"]) for node in document["map"]["nodes"]}
    out: list[tuple[str, list[str]]] = []
    if asked["ask"] == "node" and walk["not_on_map"]:
        nearest = [value(name) for name in walk["not_on_map"][0]["nearest"]]
        nodes = [node for node, (kind, _) in known.items() if kind != "scenario"]
        return [
            ("asked", [what_was_asked(asked)]),
            ("nearest", [listed(nearest) if nearest else "no name on the map is close to it"]),
            ("on the map", [by_kind(nodes, known) or "nothing"]),
            ("json", [JSON_LINE]),
        ]
    items = left_out(document)
    if items:
        out.append(("incomplete", [*items, CLOSING]))
    out.append(("asked", [what_was_asked(asked)]))
    changed = once(entry["node"] for entry in walk["changed"])
    out.append(("changed", [by_kind(changed, known) or "nothing on the map"]))
    if changed:
        reached_nodes = [e["node"] for e in walk["downstream"] if e["node"] not in changed]
        out.append(("reaches", [by_kind(reached_nodes, known) or "nothing else on the map"]))
    total = document["counts"]["scenarios"]["total"]
    if not walk["connected"]:
        if total == 1:
            out.append(
                (
                    "scenarios",
                    [f"the {unit('1 scenario')} was not looked at: {NOT_LOOKED_AT}"],
                )
            )
        elif total:
            out.append(("scenarios", [f"none of the {total:,} was looked at: {NOT_LOOKED_AT}"]))
    else:
        out += groups(document, known)
    out.append(("json", [JSON_LINE]))
    return out


def groups(
    document: Mapping[str, Any], known: Mapping[str, tuple[str, str]]
) -> list[tuple[str, list[str]]]:
    walk, out = document["walk"], []

    def with_runs(entries: Sequence[Mapping[str, Any]]) -> str:
        shown = []
        for entry in entries:
            reaching = 0 if entry["outcome"] == "not_seen" else entry["reaching"]
            runs = f"({reaching:,} of {entry['runs']:,} runs)"
            shown.append(value(entry["scenario"]) + unit(f" {runs}"))
        return scenarios(shown, len(entries))

    reached = [e for e in walk["scenarios"] if e["outcome"] == "reached"]
    by_runs = [e for e in reached if e["reason"] != "core"]
    by_core = [e for e in reached if e["reason"] == "core"]
    lines = [with_runs(by_runs)] if by_runs else []
    if by_core:
        lines.append(scenarios([value(e["scenario"]) for e in by_core], len(by_core)))
        ids = once(entry["node"] for entry in walk["core"])
        names = [value(known[n][1]) for kind in KIND_WORDS for n in ids if known[n][0] == kind]
        verb = "is" if len(names) == 1 else "are"
        lines.append(f"{listed(names)} {verb} part of every run, so every scenario is reached")
    if lines:
        out.append(("reached", lines))
    not_seen = [e for e in walk["scenarios"] if e["outcome"] == "not_seen"]
    if not_seen:
        sentence = NOT_REACHED[0 if len(not_seen) == 1 else 1]
        out.append(("not reached", [with_runs(not_seen), sentence]))
    lines = []
    for reason, sentences in REASONS.items():
        entries = [
            e["scenario"]
            for e in walk["scenarios"]
            if e["outcome"] == "unknown" and e["reason"] == reason
        ]
        if entries:
            lines.append(scenarios([value(e) for e in entries], len(entries)))
            runs = unit(f"{document['asked']['min_runs']:,} runs")
            lines.append(sentences[0 if len(entries) == 1 else 1].format(runs=runs))
    if lines:
        out.append(("not known", lines))
    return out


def verdict(document: Mapping[str, Any]) -> tuple[str, str]:
    if document["asked"]["ask"] == "node" and document["walk"]["not_on_map"]:
        return "no match", NO_MATCH
    counts = document["counts"]
    of = counts["scenarios"]
    changed = counted(counts["changed"], "changed node", "changed nodes")
    if not document["walk"]["connected"] and of["total"]:
        return "answered", f"{changed}; no scenario was looked at"
    reached = unit(f"{of['reached']:,} of {of['total']:,} scenarios")
    unknown = unit(f"{of['unknown']:,} unknown")
    return "answered", f"{changed}; {reached} reached, {unknown}"


def expected(document: Mapping[str, Any], width: int | None = 80) -> str:
    """The whole of standard output at a terminal of this width. With no width nothing is
    wrapped: each sentence is one line."""
    word, sentence = verdict(document)
    lines = broken(sentence, width, f"{word}  ", "  ")
    lines.append("")
    for label, sentences in statements(document):
        lead = f"  {label:<11}  "
        for sentence in sentences:
            lines += broken(sentence, width, lead, " " * INDENT)
            lead = " " * INDENT
    return "\n".join(lines) + "\n"
