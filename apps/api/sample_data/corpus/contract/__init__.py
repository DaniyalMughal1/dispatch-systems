"""A. Contract fixtures -- small deterministic scenarios targeting one rule at a time.

Every module exposes `SCENARIOS: list[ScenarioBuilder]`. All data is DISPATCH_TEST_ONLY.
"""

from ..scenario import ScenarioBuilder
from . import (
    capacity,
    compatibility,
    contention,
    input_validation,
    numerical,
    provider_failures,
    return_trips,
    start_end,
    time_edges,
)

SCENARIOS: list[ScenarioBuilder] = [
    *time_edges.SCENARIOS,
    *capacity.SCENARIOS,
    *compatibility.SCENARIOS,
    *contention.SCENARIOS,
    *return_trips.SCENARIOS,
    *start_end.SCENARIOS,
    *input_validation.SCENARIOS,
    *provider_failures.SCENARIOS,
    *numerical.SCENARIOS,
]
