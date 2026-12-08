"""Which changes later needed a repair, counted from a branch's own history.

The engine reads landings, the entries on a branch's first-parent line, and ties each repair to
the landing it repaired on one of four bases: a "Repairs #N" line in a pull request (`labeled`),
a revert (`revert`), a fix that rewrote an earlier landing's lines (`inferred`) and a pair a
person confirmed (`confirmed`). `tally` counts each basis on its own, and `escapes` finds the
repairs of what a release had already shipped. `poisson-graph.landings/1` is the file form of
the landings of one branch.

The engine is pure. It reads no git, no network, no clock, no environment and no file: every
input is an argument, and the same arguments give the same result. It returns counts and never
a rate, an interval or a p-value. A landing's title, body and author are not among its fields:
`parse_repairs` and `fix_signal` turn a body and a title into refs and a bool, and nothing else
of the text is kept.

Every argument after the first is keyword-only and none has a default. A record or a document
that is wrong is refused with `InvalidLanding`; any other wrong argument with `ValueError`.

`import poisson_graph` does not import this subpackage.
"""

from ._escapes import escapes
from ._file import from_json, to_json
from ._link import link
from ._parse import fix_signal, parse_repairs
from ._records import (
    BASES,
    CLASSES,
    DEFECTS_FORMAT,
    FAMILIES,
    FIX_WORDS,
    UNRESOLVED_REASONS,
    Document,
    Escape,
    Escapes,
    InvalidLanding,
    Landing,
    Link,
    Linked,
    Parsed,
    Paths,
    Release,
    RepairRef,
    Rewrite,
    Tally,
    Unresolved,
)
from ._tally import tally

__all__ = [
    "BASES",
    "CLASSES",
    "DEFECTS_FORMAT",
    "FAMILIES",
    "FIX_WORDS",
    "UNRESOLVED_REASONS",
    "Document",
    "Escape",
    "Escapes",
    "InvalidLanding",
    "Landing",
    "Link",
    "Linked",
    "Parsed",
    "Paths",
    "Release",
    "RepairRef",
    "Rewrite",
    "Tally",
    "Unresolved",
    "escapes",
    "fix_signal",
    "from_json",
    "link",
    "parse_repairs",
    "tally",
    "to_json",
]
