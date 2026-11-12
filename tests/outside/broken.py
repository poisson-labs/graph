"""A source module that cannot be imported: it needs something that is not installed (CS1.15)."""

import no_such_dependency_for_cs1  # noqa: F401


class Source:
    pass
