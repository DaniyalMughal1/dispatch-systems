"""Typed contracts for deterministic proposal comparison
(docs/specs/simulation-comparison.md).

This module defines shape only -- no comparison logic lives here, mirroring types.py's own
"shape only" convention. Every fact these types can carry is a truthful, deterministic
computation over data already retained on GenerateScheduleResult/SimulationResult -- never a
persuasive judgment, never LLM-generated, never a claim about data these types don't hold.
"""

from dataclasses import dataclass
from enum import Enum

from dispatch_api.explanations import UnscheduledReasonCode
from dispatch_api.models import Assignment, TripId

from .types import CorrelationId, GenerateScheduleResult, SimulationResult

COMPARISON_SCHEMA_VERSION = "v1"
"""Explicit version for ProposalComparison's own shape (metrics + changes + preference +
compatibility). If comparison semantics evolve later (a metric or code added, removed, or
redefined), a persisted or rendered comparison must never silently claim the same semantics as
a differently-shaped one. Scoped strictly to this type's shape -- not a general API version."""

ProposalLike = GenerateScheduleResult | SimulationResult
"""Either concrete application-service result type is an acceptable comparison input --
comparing a real generated proposal against a simulated what-if is the primary intended use
case. The original SchedulingRequest is not required as a separate argument this stage; every
metric/fact here is derived from metadata + schedule + explanation alone."""


class ComparisonCompatibilityCode(Enum):
    """Structured reasons a comparison is not fully apples-to-apples. Populated whenever the
    matching same_* flag on ProposalCompatibility is False -- never inferred, never silent."""

    INPUT_FINGERPRINT_DIFFERS = "input_fingerprint_differs"
    OBJECTIVE_SET_DIFFERS = "objective_set_differs"
    OPERATING_DAY_DIFFERS = "operating_day_differs"
    FINGERPRINT_SCHEMA_VERSION_DIFFERS = "fingerprint_schema_version_differs"


@dataclass(frozen=True)
class ProposalCompatibility:
    """Every flag is a truthful field comparison; comparable_for_objective_preference is the
    single AND of all four (docs/specs/simulation-comparison.md section 4)."""

    comparable_for_objective_preference: bool
    same_input_fingerprint: bool
    same_objective_set: bool
    same_operating_day: bool
    same_fingerprint_schema_version: bool
    reasons: tuple[ComparisonCompatibilityCode, ...]


@dataclass(frozen=True)
class ProposalMetrics:
    scheduled_count: int
    unscheduled_count: int
    total_trip_count: int
    coverage_percent: float | None
    """None when total_trip_count == 0 -- never a fabricated 100%."""
    total_appointment_lateness_seconds: int
    max_appointment_lateness_seconds: int
    late_trip_count: int
    vehicles_used_count: int
    drivers_used_count: int
    total_assignment_elapsed_seconds: int
    """sum(dropoff - pickup) across assignments. MAY include passenger/service/dwell time,
    since Trip.dwell_time_minutes is not retained on the result and cannot be subtracted out.
    MUST NOT be presented as travel time, loaded travel time, or driving time."""


@dataclass(frozen=True)
class ProposalMetricsDelta:
    baseline: ProposalMetrics
    candidate: ProposalMetrics
    scheduled_count_delta: int
    unscheduled_count_delta: int
    coverage_percent_delta: float | None
    total_appointment_lateness_seconds_delta: int
    max_appointment_lateness_seconds_delta: int
    late_trip_count_delta: int
    vehicles_used_count_delta: int
    drivers_used_count_delta: int
    total_assignment_elapsed_seconds_delta: int
    """Every delta is candidate - baseline. No delta is labelled good/bad here -- objective
    preference is handled separately by ObjectivePreferenceResult (section 6)."""


class ProposalPreference(Enum):
    CANDIDATE_PREFERRED = "candidate_preferred"
    BASELINE_PREFERRED = "baseline_preferred"
    OBJECTIVE_TIE = "objective_tie"
    NOT_COMPARABLE = "not_comparable"


@dataclass(frozen=True)
class ObjectivePreferenceResult:
    preference: ProposalPreference
    decided_by: str | None
    """"SO1" | "SO2" | None. None for OBJECTIVE_TIE and for NOT_COMPARABLE."""
    reasons: tuple[ComparisonCompatibilityCode, ...]
    """Populated (equal to compatibility.reasons) only when preference is NOT_COMPARABLE;
    empty otherwise. Typed codes, never free-text prose."""


class AssignmentChangeCode(Enum):
    UNCHANGED = "unchanged"
    VEHICLE_CHANGED = "vehicle_changed"
    DRIVER_CHANGED = "driver_changed"
    PICKUP_TIME_CHANGED = "pickup_time_changed"
    DROPOFF_TIME_CHANGED = "dropoff_time_changed"
    SCHEDULED_TO_UNSCHEDULED = "scheduled_to_unscheduled"
    UNSCHEDULED_TO_SCHEDULED = "unscheduled_to_scheduled"
    STILL_UNSCHEDULED = "still_unscheduled"
    """Represents a trip unscheduled in both proposals, so every trip in the union gets exactly
    one AssignmentChange with a well-defined code -- without it there would be no code at all
    for that case."""


@dataclass(frozen=True)
class AssignmentChange:
    trip_id: TripId
    codes: tuple[AssignmentChangeCode, ...]
    """Sorted by AssignmentChangeCode's fixed declaration order -- spec-guaranteed, never an
    incidental property of set/frozenset iteration."""
    baseline_assignment: Assignment | None
    candidate_assignment: Assignment | None


class ExceptionReasonChangeCode(Enum):
    UNCHANGED_REASON = "unchanged_reason"
    REASON_ADDED = "reason_added"
    REASON_REMOVED = "reason_removed"
    REASON_SET_CHANGED = "reason_set_changed"


@dataclass(frozen=True)
class ExceptionChange:
    """Only for trips unscheduled in BOTH proposals -- a trip that transitioned between
    scheduled/unscheduled is already fully captured by AssignmentChange's own transition
    codes; this type is not a second place that tracks the same transition."""

    trip_id: TripId
    code: ExceptionReasonChangeCode
    baseline_reason_codes: frozenset[UnscheduledReasonCode]
    candidate_reason_codes: frozenset[UnscheduledReasonCode]


@dataclass(frozen=True)
class ProposalComparison:
    comparison_schema_version: str
    compatibility: ProposalCompatibility
    metrics: ProposalMetricsDelta
    preference: ObjectivePreferenceResult
    assignment_changes: tuple[AssignmentChange, ...]
    exception_changes: tuple[ExceptionChange, ...]
    baseline_input_fingerprint: str
    candidate_input_fingerprint: str
    baseline_proposal_fingerprint: str
    candidate_proposal_fingerprint: str
    baseline_objective_set: str
    candidate_objective_set: str
    baseline_correlation_id: CorrelationId
    candidate_correlation_id: CorrelationId
    """Copied verbatim from each input's own metadata.correlation_id -- not a new correlation
    identity minted for the comparison call itself."""
