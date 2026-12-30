"""The plain answer: what `poisson-graph downstream` prints when standard output is a terminal.

`plain(answer, width)` returns the whole text: a verdict line, an empty line, then `label  value`
lines. It is made from the answer and from nothing else, so it can name only what the envelope
already names: no folder, no path given on the command line, no branch.

What the answer could not place or read is said first, under `incomplete`, and every item of it:
a file on no node of the map, a file in no repo the command was told of, a repo that was not
read. The lines below it speak of the part that was placed.

A value is a list of units. A unit is text that is never broken across two lines: a name, a path,
an id, a count with the word it counts, a scenario with its runs, an option with its placeholder,
`and N more`. Punctuation that touches a unit belongs to it. Lines are broken only between units.

Every name, path and id is escaped before the lines are laid out: a character that is not
printable is written as its backslash escape, so nothing a file or a command line holds can move
the cursor or hide a line.

The lines are for a person. They may gain or change a line in any release; a program reads the
JSON.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence

from poisson_graph import _cli_document as _lines
from poisson_graph._map_objects import UNKNOWN_REASONS, time_text
from poisson_graph.map import Outcome, SystemMap

from ._objects import Answer, Asked

#: The longest label is `not reached`; every label is padded to its length.
_LABEL = 11
_INDENT = " " * (2 + _LABEL + 2)
#: A list shows this many entries and then `and N more`.
_SHOWN = 8
#: Narrower terminals are written as this one.
_NARROWEST = 40
#: The units of the first line's sentence: a count with the word it counts (`1 changed node;`,
#: `0 of 2 scenarios`, `2 unknown`), or one word.
_FIRST_UNITS = re.compile(r"[\d,]+ (?:changed nodes?;|of [\d,]+ scenarios|unknown)|\S+")
#: The time an answer carries when no time was asked for. It is not printed.
_NO_DATE = "1970-01-01T00:00:00Z"

#: The kinds of node in the order they are listed, with the word for one and for several.
_KIND_WORDS: Mapping[str, tuple[str, str]] = {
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

#: Why it is not known whether a scenario is reached, one sentence for each reason the walk
#: gives. `{them}` and `{their}` follow the number of scenarios; `{runs}` is the fewest runs asked
#: for, with its word.
_WHY: Mapping[str, str] = {
    "no_runs": (
        "no run of {them} is recorded yet, so whether the change reaches {them} is not known"
    ),
    "too_few_runs": (
        "fewer than {runs} of {them} are recorded: too few to say the change does not reach {them}"
    ),
    "stale": "{their} recorded runs go back to before the last change to the agent or a core part",
    "not_observed": "the change reaches the agent by a way that recorded runs do not show",
    "undeclared_tool": (
        "{their} runs called a tool that nothing on the map serves, "
        "so what is behind that tool is not known"
    ),
    "stale_map": (
        "a link on the path was last seen or confirmed before something at one of its ends changed"
    ),
    "dead_end": (
        "the change is handed on to a part that the map shows nothing after, "
        "so where it ends is not known"
    ),
    "unmatched_path": (
        "a file that changed is on no node of the map, so what it touches is not known"
    ),
}
_NOT_REACHED = "none of {their} recorded runs called what changed on the map or anything it reaches"
_CORE = "part of every run, so every scenario is reached"
_LEFT_OUT = "what that reaches is not known, so the lines below are not the whole answer"
_NO_SCENARIO = "no scenario was looked at"
_NOT_LOOKED_AT = "looked at: no changed node reaches the agent on this map today"
_JSON = "add --json, or pipe the output, to get the whole answer"


def verdict(answer: Answer) -> tuple[str, str]:
    """The verdict word and its sentence for an answer, as the `--json` document holds them. The
    plain lines take them from here too, but for the one sentence of `_opening`."""
    if answer.asked.ask == "node" and answer.walk.not_on_map:
        return "no match", _lines.NO_MATCH
    counts = answer.counts
    return "answered", _lines.downstream_sentence(
        counts.changed,
        counts.scenarios["reached"],
        counts.scenarios["total"],
        counts.scenarios["unknown"],
    )


def _opening(answer: Answer) -> tuple[str, str]:
    """The first line's verdict word and sentence. Where there are scenarios and none was looked
    at, `0 of 3 scenarios reached, 0 unknown` would read as an all-clear, so the sentence says
    that none was looked at."""
    word, sentence = verdict(answer)
    counts = answer.counts
    if word == "answered" and not answer.walk.connected and counts.scenarios["total"]:
        changed = _counted(counts.changed, "changed node", "changed nodes")
        return word, f"{changed}; {_NO_SCENARIO}"
    return word, sentence


def plain(answer: Answer, width: int, writable: Callable[[str], str] = str) -> str:
    """The answer as plain lines for a terminal `width` characters wide, ending in a newline.
    `writable` gives a text as the terminal can write it, which may be longer, so it is asked
    before the lines are broken."""
    width = max(width, _NARROWEST)
    word, sentence = _opening(answer)
    lines = _laid(_FIRST_UNITS.findall(sentence), width, f"{word}  ", "  ")
    lines.append("")
    for label, values in _statements(answer):
        lead = f"  {label:<{_LABEL}}  "
        for value in values:
            lines += _laid([writable(unit) for unit in value], width, lead, _INDENT)
            lead = _INDENT
    return "\n".join(lines) + "\n"


# --- units and lines ------------------------------------------------------------------------------


def _laid(units: Sequence[str], width: int, first: str, later: str) -> list[str]:
    """Units as lines no wider than `width` where they can be: the first unit stands after
    `first`, and a unit that does not fit goes to a new line after `later`. A unit wider than a
    whole line is printed whole."""
    lines = [first + units[0]]
    for unit in units[1:]:
        if len(lines[-1]) + 1 + len(unit) <= width:
            lines[-1] += " " + unit
        else:
            lines.append(later + unit)
    return lines


def _words(text: str) -> list[str]:
    """Fixed words, each a unit of its own."""
    return text.split(" ")


def _sentence(template: str, **held: str) -> list[str]:
    """A sentence's words, with each `{name}` in it replaced by one unit."""
    return [word.format(**held) for word in template.split(" ")]


def _shown(text: str) -> str:
    """A name, a path or an id as it is printed: each character that is not printable is written
    as Python's backslash escape for it. A printable character is left as it is."""
    return "".join(
        one if one.isprintable() else one.encode("unicode_escape").decode("ascii") for one in text
    )


def _counted(number: int, one: str, several: str) -> str:
    """A count with the word it counts, as one unit."""
    return f"{number:,} {one if number == 1 else several}"


def _listed(entries: Sequence[str]) -> list[str]:
    """A list in the order given, joined by commas: its first entries, then how many more."""
    shown = list(entries[:_SHOWN])
    more = len(entries) - len(shown)
    if more > 0:
        shown.append(f"and {more:,} more")
    return [f"{entry}," for entry in shown[:-1]] + shown[-1:]


def _once(entries: Iterable[str]) -> list[str]:
    """Each entry once, in the order first met."""
    return list(dict.fromkeys(entries))


class _Nodes:
    """The map's nodes by id: each one's kind and name."""

    def __init__(self, system: SystemMap) -> None:
        self._known = {node.id: (node.kind, node.name) for node in system.nodes}

    def named(self) -> list[str]:
        """Every node a person can ask about: all but the scenarios."""
        return [node for node, (kind, _) in self._known.items() if kind != "scenario"]

    def of_kind(self, nodes: Sequence[str], kind: str) -> list[str]:
        """The names, as printed, of the nodes of one kind, in the order given."""
        return [_shown(name) for held, name in map(self._read, nodes) if held == kind]

    def by_kind(self, nodes: Sequence[str]) -> list[str]:
        """Nodes under their kinds: `1 service: pricing; 2 tools: lookup_order, quote_refund`.
        Empty when there is none."""
        units: list[str] = []
        for kind, (one, several) in _KIND_WORDS.items():
            names = self.of_kind(nodes, kind)
            if not names:
                continue
            if units:
                units[-1] += ";"
            units.append(f"{_counted(len(names), one, several)}:")
            units += _listed(names)
        return units

    def _read(self, node: str) -> tuple[str, str]:
        # A node's id is its kind, a colon and its name, so a node the map does not list is
        # still printed under its own kind and never dropped.
        if node in self._known:
            return self._known[node]
        kind, _, name = node.partition(":")
        return kind, name


# --- the lines, in order --------------------------------------------------------------------------


def _statements(answer: Answer) -> list[tuple[str, list[list[str]]]]:
    """Each label with its values, in the order they are printed. A label's second value starts
    a line of its own under the first."""
    asked, walk = answer.asked, answer.walk
    nodes = _Nodes(answer.map)
    if asked.ask == "node" and walk.not_on_map:
        nearest = [_shown(name) for name in walk.not_on_map[0].nearest]
        return [
            ("asked", [_asked(asked)]),
            ("nearest", [_listed(nearest) or _words("no name on the map is close to it")]),
            ("on the map", [nodes.by_kind(nodes.named()) or ["nothing"]]),
            ("json", [_words(_JSON)]),
        ]
    out: list[tuple[str, list[list[str]]]] = []
    left_out = _left_out(answer)
    if left_out:
        out.append(("incomplete", [*left_out, _words(_LEFT_OUT)]))
    out.append(("asked", [_asked(asked)]))
    changed = _once(entry.node for entry in walk.changed)
    out.append(("changed", [nodes.by_kind(changed) or _words("nothing on the map")]))
    if changed:
        reached = _once(entry.node for entry in walk.downstream if entry.node not in changed)
        out.append(("reaches", [nodes.by_kind(reached) or _words("nothing else on the map")]))
    total = answer.counts.scenarios["total"]
    if walk.connected:
        out += _groups(answer, nodes)
    elif total == 1:
        out.append(("scenarios", [["the", "1 scenario", *_words(f"was not {_NOT_LOOKED_AT}")]]))
    elif total:
        out.append(("scenarios", [_words(f"none of the {total:,} was {_NOT_LOOKED_AT}")]))
    out.append(("json", [_words(_JSON)]))
    return out


def _left_out(answer: Answer) -> list[list[str]]:
    """What the answer could not place or read, one value for each kind of thing left out, and
    every one that holds. Empty when nothing was left out."""
    asked = answer.asked
    items: list[list[str]] = []
    paths = answer.walk.input.unmatched_paths or ()
    declared = [_shown(entry["repo"]) for entry in asked.repos if entry["declared"] is True]
    if paths:
        items.append(
            [
                _counted(len(paths), "file", "files"),
                *_words("on no node of the map:"),
                *_listed([_shown(path) for path in paths]),
            ]
        )
        if any(path.startswith(f"{asked.home}:") for path in paths):
            _say_no_such_repo(items[-1], asked, declared)
    if asked.unplaced:
        item = [
            _counted(len(asked.unplaced), "file", "files"),
            *_words("in no repo this command was told of"),
            "(--here NAME,",
            "--repo NAME=PATH)",
        ]
        if declared:
            item[-1] += ";"
            item += [*_words("the map's repos:"), *_listed(declared)]
        items.append(item)
    if asked.ask == "working_tree":
        unread = [_shown(entry["repo"]) for entry in asked.repos if entry["looked_at"] is False]
        if unread:
            items.append(
                [
                    _counted(len(unread), "repo", "repos"),
                    *_words("not read"),
                    "(--repo NAME=PATH):",
                    *_listed(unread),
                ]
            )
            if not any(path.startswith(f"{asked.home}:") for path in paths):
                _say_no_such_repo(items[-1], asked, declared)
    return items


def _say_no_such_repo(item: list[str], asked: Asked, declared: Sequence[str]) -> None:
    """Go on, after what was left out, to say that the name `--here` gave is no repo of the map,
    and which the map has. Nothing is added where the name is one, or was not given."""
    if asked.home is None or asked.home_from != "home" or _shown(asked.home) in declared:
        return
    item[-1] += ";"
    item += [*_words("the map has no repo named"), _shown(asked.home)]
    if declared:
        item[-1] += ","
        item += [*_words("it has:"), *_listed(declared)]


def _asked(asked: Asked) -> list[str]:
    """What was asked. A part the answer does not hold is left out."""
    read = [_shown(entry["repo"]) for entry in asked.repos if entry["looked_at"] is True]
    units: list[str]
    if asked.ask == "node":
        units = _words("the node")
        if asked.name is not None:
            units.append(_shown(asked.name))
        if asked.change_kind is not None:
            units[-1] += ","
            units += [*_words("change kind"), _shown(asked.change_kind)]
    elif asked.ask == "files":
        given = 0 if asked.files is None else asked.files["given"]
        units = [_counted(given, "file", "files")]
    elif asked.ask == "working_tree":
        if not read:
            units = _words("the uncommitted changes; no repo was read")
        else:
            units = [*_words("the uncommitted changes in"), *_listed(read)]
            if asked.since is not None:
                units[-1] += ","
                units += _words("and the commits")
                if asked.home is not None:
                    units += ["of", _shown(asked.home)]
                units += ["since", _shown(asked.since[:12])]
    else:
        units = _words("the commits")
        if read:
            units += ["of", read[0]]
        bases = asked.merge_bases or ()
        if bases:
            units += ["from", _shown(bases[0][:12])]
            if len(bases) > 1:
                more = len(bases) - 1
                units += ["and", _counted(more, "more merge base", "more merge bases")]
        if asked.head is not None:
            units += ["to", _shown(asked.head[:12])]
    if asked.environment is not None:
        units[-1] += ";"
        units += ["environment", _shown(asked.environment)]
    if asked.as_of is not None and time_text(asked.as_of) != _NO_DATE:
        units[-1] += ";"
        units += ["as", "of", time_text(asked.as_of)]
    return units


def _groups(answer: Answer, nodes: _Nodes) -> list[tuple[str, list[list[str]]]]:
    """The scenarios, each under the one label its outcome names: reached, not reached, not
    known. A group with no scenario prints nothing."""
    walk = answer.walk
    out: list[tuple[str, list[list[str]]]] = []

    reached = [entry for entry in walk.scenarios if entry.outcome == "reached"]
    by_runs = [entry for entry in reached if entry.reason != "core"]
    by_core = [entry for entry in reached if entry.reason == "core"]
    values: list[list[str]] = []
    if by_runs:
        values.append(_scenarios([_with_runs(entry, entry.reaching) for entry in by_runs]))
    if by_core:
        values.append(_scenarios([_shown(entry.scenario) for entry in by_core]))
        core = _once(entry.node for entry in walk.core)
        names = [name for kind in _KIND_WORDS for name in nodes.of_kind(core, kind)]
        values.append([*_listed(names), "is" if len(names) == 1 else "are", *_words(_CORE)])
    if values:
        out.append(("reached", values))

    not_seen = [entry for entry in walk.scenarios if entry.outcome == "not_seen"]
    if not_seen:
        out.append(
            (
                "not reached",
                [
                    _scenarios([_with_runs(entry, 0) for entry in not_seen]),
                    _agreeing(_NOT_REACHED, len(not_seen)),
                ],
            )
        )

    unknown = [entry for entry in walk.scenarios if entry.outcome == "unknown"]
    values = []
    for reason in UNKNOWN_REASONS:
        group = [_shown(entry.scenario) for entry in unknown if entry.reason == reason]
        if group:
            values.append(_scenarios(group))
            runs = f"{answer.asked.min_runs:,} runs"
            values.append(_agreeing(_WHY[reason], len(group), runs=runs))
    if values:
        out.append(("not known", values))
    return out


def _scenarios(entries: Sequence[str]) -> list[str]:
    """`N scenarios:` and the scenarios, the count being of all of them."""
    return [f"{_counted(len(entries), 'scenario', 'scenarios')}:", *_listed(entries)]


def _with_runs(entry: Outcome, reaching: int) -> str:
    """A scenario with how many of its recorded runs reached the change, as one unit."""
    return f"{_shown(entry.scenario)} ({reaching:,} of {entry.runs:,} runs)"


def _agreeing(template: str, scenarios: int, **held: str) -> list[str]:
    """A sentence about a group's scenarios, worded for one of them or for several."""
    one = scenarios == 1
    return _sentence(
        template, them="it" if one else "them", their="its" if one else "their", **held
    )
