"""Settings for the frozen tests of the change record and the source interface (CS1).

The property tests are derandomised: the same examples run every time, so a planted mistake is
caught, or survives, the same way on every run and on every machine.

Hypothesis also draws, now and then, from a pool of literals read from the local modules imported
so far. Which of the package's modules are imported depends on which test files were collected and
which tests ran before, so a derandomised test would get other examples when its file runs alone
than in the whole suite. The pool is fixed here instead: the literals of every module of the
package, read from its source without importing it, whatever has been imported.
"""

import functools
import importlib.util
from pathlib import Path
from types import ModuleType

from hypothesis import HealthCheck, settings
from hypothesis.internal.conjecture import providers
from hypothesis.internal.constants_ast import constants_from_module

settings.register_profile(
    "cs1",
    deadline=None,
    derandomize=True,
    max_examples=300,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
settings.load_profile("cs1")


@functools.cache
def _package_constants() -> providers.Constants:
    """Read at the first draw that wants a literal, not while the conftest loads."""
    spec = importlib.util.find_spec("poisson_graph")
    assert spec is not None and spec.submodule_search_locations, "poisson_graph is not installed"
    pool = providers._local_constants
    assert not any(pool.set_for_type(kind) for kind in (int, float, bytes, str)), (
        "Hypothesis read local literals before the pool was fixed"
    )
    for root in spec.submodule_search_locations:
        for path in sorted(Path(root).rglob("*.py")):
            module = ModuleType(path.stem)
            module.__file__ = str(path)
            pool = pool | constants_from_module(module)
    return pool


assert callable(getattr(providers, "_get_local_constants", None)), (
    "Hypothesis no longer reads local literals through providers._get_local_constants; "
    "the fixed pool above needs another place to go"
)
providers._get_local_constants = _package_constants
