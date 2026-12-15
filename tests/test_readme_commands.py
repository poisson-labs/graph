"""The README states the commands as they ship.

Wherever README.md counts the commands, the sentence names the one command `poisson-graph`, its
two subcommands `deploy` and `downstream`, and `--version`, and no other subcommand.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = ("poisson-graph", "deploy", "downstream", "--version")
COUNTED = re.compile(
    r"\b(?:one|two|three|four|five|single|both|\d+)\s+(?:sub)?commands?\b", re.IGNORECASE
)


def sentences() -> list[str]:
    """README.md's prose, one paragraph at a time with its line breaks closed up, cut into
    sentences. Fenced code is left out."""
    text = re.sub(
        r"```.*?```", "", (ROOT / "README.md").read_text(encoding="utf-8"), flags=re.DOTALL
    )
    found: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        flat = re.sub(r"\s+", " ", paragraph).strip()
        found += re.split(r"(?<=[.!?])\s+(?=[A-Z`(\[*])", flat)
    return found


def named(sentence: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", sentence) is not None


def test_every_sentence_that_counts_the_commands_names_poisson_graph_deploy_downstream_and_version_and_no_other() -> (
    None
):
    counting = [s for s in sentences() if COUNTED.search(s)]
    for sentence in counting:
        missing = [w for w in SHIPPED if not named(sentence, w)]
        assert missing == [], (
            f"a sentence counts the commands without naming {missing}: {sentence!r}"
        )
        others = set(re.findall(r"`poisson-graph ([a-z][\w-]*)", sentence)) - {
            "deploy",
            "downstream",
        }
        assert others == set(), f"a sentence names a subcommand that does not ship: {sentence!r}"
