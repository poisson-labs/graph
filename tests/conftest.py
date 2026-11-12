"""Settings for the frozen tests of the change record and the source interface (CS1).

The property tests are derandomised: the same examples run every time, so a planted mistake is
caught, or survives, the same way on every run and on every machine.
"""

from hypothesis import HealthCheck, settings

settings.register_profile(
    "cs1",
    deadline=None,
    derandomize=True,
    max_examples=300,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
settings.load_profile("cs1")
