"""The corpus scenario contract: one runnable scheduling situation plus what may safely be
asserted about it and which product behaviours it challenges.

A scenario never carries an exact expected schedule unless the outcome is provably unique --
the same rule `sample_data.types.DatasetExpectation` already follows. What it does carry is
enough for one generic runner (`tests/corpus/runner.py`) to execute every scenario the same
way: IV1-IV9 -> optimizer -> independent validator -> explanations -> determinism, then the
scenario-specific expectations.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum

from dispatch_api.explanations import UnscheduledReasonCode
from dispatch_api.models import SchedulingRequest, SchedulingResult, TripId
from dispatch_api.travel import TravelTimeProvider

from .provenance import Provenance


class Category(Enum):
    CONTRACT = "A. contract fixture"
    ADVERSARIAL = "B. adversarial synthetic day"
    PUBLIC_BENCHMARK = "C. public benchmark adaptation"
    REAL_DEMAND = "D. real-demand-derived day"
    SCALE = "E. scale / stress"
    GENERATIVE = "F. generative (seeded random)"
    REPRESENTATIVE = "representative sample dataset (sample_data)"


@dataclass(frozen=True)
class Expectation:
    """Safely-assertable facts. Every field is optional; `None` means "not asserted"."""

    scheduled: frozenset[TripId] | None = None
    """Exact set of scheduled trip ids -- only when provably the unique SO1/SO2 optimum."""
    unscheduled: frozenset[TripId] | None = None
    """Exact set of unscheduled trip ids -- only when provable."""
    min_scheduled: int | None = None
    max_scheduled: int | None = None
    reason_codes: Mapping[TripId, frozenset[UnscheduledReasonCode]] = field(default_factory=dict)
    """Reason codes that MUST appear on the named unscheduled trip."""
    forbidden_reason_codes: Mapping[TripId, frozenset[UnscheduledReasonCode]] = field(
        default_factory=dict
    )
    """Reason codes that must NOT appear on the named unscheduled trip (an inaccurate reason is
    a defect even when the scheduled/unscheduled split is right)."""
    every_unscheduled_has: frozenset[UnscheduledReasonCode] = frozenset()
    """Reason codes that MUST appear on every unscheduled trip, whichever trips those are --
    for contention scenarios where the losing trip is not determined by the contract."""
    input_invariants: frozenset[str] | None = None
    """For input-validation scenarios: the exact set of IV invariant labels expected from
    validate_scheduling_request. When set the scenario is never scheduled."""
    max_total_lateness_seconds: int | None = None
    exact_total_lateness_seconds: int | None = None
    notes: str = ""


@dataclass(frozen=True)
class Scenario:
    name: str
    category: Category
    purpose: str
    request: SchedulingRequest
    travel_time_provider: TravelTimeProvider
    provenance: Provenance
    challenges: frozenset[str]
    """Behaviour labels this scenario exercises: HC1..HC13, IV1..IV9, ID_UNIQUENESS, SO1, SO2,
    PROVIDER_FAILURE, DETERMINISM, TIE_BREAK, RETURN_TRIP, START_END, NUMERICAL,
    EXPLANATION."""
    expect: Expectation = field(default_factory=Expectation)
    fresh_provider: Callable[[], TravelTimeProvider] | None = None
    """When set, the runner uses a fresh provider per schedule() call (stateful providers)."""
    checks: tuple[Callable[[SchedulingRequest, SchedulingResult], None], ...] = ()
    """Scenario-specific assertions on the real result, run after the generic pipeline."""

    def provider(self) -> TravelTimeProvider:
        if self.fresh_provider is not None:
            return self.fresh_provider()
        return self.travel_time_provider


ScenarioBuilder = Callable[[], Scenario]
