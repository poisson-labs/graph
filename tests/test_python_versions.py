"""The Python versions agree: the classifiers, the README's Python line and `requires-python`.

`requires-python` is exactly `>=3.11`, with no upper bound. The classifiers' Python versions are
the range the README states, from its lowest to its highest, and that range is 3.11 to 3.14.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLASSIFIER = re.compile(r"Programming Language :: Python :: 3\.(\d+)$")


def readme_range() -> tuple[int, int]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = re.findall(r"^- Python 3\.(\d+) to 3\.(\d+)\b", text, flags=re.MULTILINE)
    assert len(lines) == 1, (
        f"the README states its Python range {len(lines)} times as `- Python 3.X to 3.Y`"
    )
    low, high = (int(n) for n in lines[0])
    return low, high


def test_the_classifiers_the_readme_and_requires_python_name_the_same_pythons_3_11_to_3_14_with_no_upper_bound() -> (
    None
):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    requires = project["requires-python"]
    assert requires == ">=3.11"
    assert "<" not in requires and "!" not in requires and "," not in requires, (
        "requires-python has an upper bound"
    )
    minors = sorted(int(m.group(1)) for c in project["classifiers"] if (m := CLASSIFIER.match(c)))
    low, high = readme_range()
    assert minors == list(range(low, high + 1)), (
        f"classifiers name 3.{minors}; the README states 3.{low} to 3.{high}"
    )
    assert f">=3.{minors[0]}" == requires, (
        "the requires-python floor is not the lowest Python named"
    )
    assert (low, high) == (11, 14), f"the Pythons named are 3.{low} to 3.{high}, not 3.11 to 3.14"
