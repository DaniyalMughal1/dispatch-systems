"""Deterministic proposal comparison (docs/specs/simulation-comparison.md).

compare_proposals() is pure, deterministic, and side-effect-free: it never mutates either
input, never calls the optimizer, never re-runs independent validation, never recomputes a
fingerprint, and never involves an LLM. It returns only typed facts -- metric deltas,
assignment/exception change codes, and a lexicographic SO1/SO2 preference withheld whenever the
two proposals are not comparable. It is independent of simulate_schedule()/generate_schedule();
callers compose those with this function themselves.
"""

from dispatch_api.explanations import (
    ScheduledFactCode,
    SchedulingExplanation,
    UnscheduledReasonCode,
)
from dispatch_api.models import Assignment, SchedulingResult, TripId

from .comparison_types import (
    COMPARISON_SCHEMA_VERSION,
    AssignmentChange,
    AssignmentChangeCode,
    ComparisonCompatibilityCode,
    ExceptionChange,
    ExceptionReasonChangeCode,
    ObjectivePreferenceResult,
    ProposalComparison,
    ProposalCompatibility,
    ProposalLike,
    ProposalMetrics,
    ProposalMetricsDelta,
    ProposalPreference,
)
from .errors import InvalidProposalForComparisonError

_ASSIGNMENT_FIELD_CODE_ORDER: tuple[AssignmentChangeCode, ...] = (
    AssignmentChangeCode.VEHICLE_CHANGED,
    AssignmentChangeCode.DRIVER_CHANGED,
    AssignmentChangeCode.PICKUP_TIME_CHANGED,
    AssignmentChangeCode.DROPOFF_TIME_CHANGED,
)


def compare_proposals(baseline: ProposalLike, candidate: ProposalLike) -> ProposalComparison:
    """Compare two application-service proposals and return typed, deterministic facts.

    Raises InvalidProposalForComparisonError if either proposal's retained validation.valid is
    False (defensive; should be unreachable through normal typed usage). Every other mismatch
    (different input, objective set, operating day, or fingerprint schema version) proceeds --
    metric deltas and assignment/exception changes are always computed and always factual;
    only objective preference is withheld when the two proposals are not comparable.
    """
    if not baseline.validation.valid:
        raise InvalidProposalForComparisonError(
            correlation_id=baseline.metadata.correlation_id, which="baseline"
        )
    if not candidate.validation.valid:
        raise InvalidProposalForComparisonError(
            correlation_id=candidate.metadata.correlation_id, which="candidate"
        )

    compatibility = _compute_compatibility(baseline, candidate)
    baseline_metrics = _compute_metrics(baseline)
    candidate_metrics = _compute_metrics(candidate)
    metrics_delta = _compute_metrics_delta(baseline_metrics, candidate_metrics)
    preference = _compute_preference(baseline_metrics, candidate_metrics, compatibility)
    assignment_changes = _compute_assignment_changes(baseline, candidate)
    exception_changes = _compute_exception_changes(baseline, candidate)

    return ProposalComparison(
        comparison_schema_version=COMPARISON_SCHEMA_VERSION,
        compatibility=compatibility,
        metrics=metrics_delta,
        preference=preference,
        assignment_changes=assignment_changes,
        exception_changes=exception_changes,
        baseline_input_fingerprint=baseline.metadata.input_fingerprint,
        candidate_input_fingerprint=candidate.metadata.input_fingerprint,
        baseline_proposal_fingerprint=baseline.metadata.proposal_fingerprint,
        candidate_proposal_fingerprint=candidate.metadata.proposal_fingerprint,
        baseline_objective_set=baseline.metadata.objective_set,
        candidate_objective_set=candidate.metadata.objective_set,
        baseline_correlation_id=baseline.metadata.correlation_id,
        candidate_correlation_id=candidate.metadata.correlation_id,
    )


def _compute_compatibility(
    baseline: ProposalLike, candidate: ProposalLike
) -> ProposalCompatibility:
    same_input_fingerprint = (
        baseline.metadata.input_fingerprint == candidate.metadata.input_fingerprint
    )
    same_objective_set = baseline.metadata.objective_set == candidate.metadata.objective_set
    same_operating_day = baseline.schedule.operating_day == candidate.schedule.operating_day
    # Only one fingerprint schema version has ever existed; see
    # docs/specs/simulation-comparison.md section 9 for why this cannot be recovered from an
    # opaque fingerprint digest and is therefore always True in the current single-version world.
    same_fingerprint_schema_version = True

    reasons: list[ComparisonCompatibilityCode] = []
    if not same_input_fingerprint:
        reasons.append(ComparisonCompatibilityCode.INPUT_FINGERPRINT_DIFFERS)
    if not same_objective_set:
        reasons.append(ComparisonCompatibilityCode.OBJECTIVE_SET_DIFFERS)
    if not same_operating_day:
        reasons.append(ComparisonCompatibilityCode.OPERATING_DAY_DIFFERS)
    if not same_fingerprint_schema_version:
        reasons.append(ComparisonCompatibilityCode.FINGERPRINT_SCHEMA_VERSION_DIFFERS)

    return ProposalCompatibility(
        comparable_for_objective_preference=(
            same_input_fingerprint
            and same_objective_set
            and same_operating_day
            and same_fingerprint_schema_version
        ),
        same_input_fingerprint=same_input_fingerprint,
        same_objective_set=same_objective_set,
        same_operating_day=same_operating_day,
        same_fingerprint_schema_version=same_fingerprint_schema_version,
        reasons=tuple(reasons),
    )


def _compute_metrics(proposal: ProposalLike) -> ProposalMetrics:
    return compute_proposal_metrics(proposal.schedule, proposal.explanation)


def compute_proposal_metrics(
    schedule: SchedulingResult, explanation: SchedulingExplanation
) -> ProposalMetrics:
    """Pure derivation of ProposalMetrics from an already-produced schedule + explanation --
    the same computation /compare has always used, now also callable for a persisted proposal
    (GET retrieval) and for replay comparison (docs/specs/proposal-history.md). Reads facts
    only; never re-decides anything."""
    scheduled_count = len(schedule.assignments)
    unscheduled_count = len(schedule.exceptions)
    total_trip_count = scheduled_count + unscheduled_count
    coverage_percent = scheduled_count / total_trip_count * 100 if total_trip_count > 0 else None

    lateness_values = [
        fact.lateness_seconds
        for assignment_explanation in explanation.assignment_explanations
        for fact in assignment_explanation.facts
        if fact.code == ScheduledFactCode.APPOINTMENT_LATENESS and fact.lateness_seconds is not None
    ]
    total_appointment_lateness_seconds = sum(lateness_values)
    max_appointment_lateness_seconds = max(lateness_values, default=0)
    late_trip_count = sum(1 for value in lateness_values if value > 0)

    vehicles_used_count = len({a.vehicle_id for a in schedule.assignments})
    drivers_used_count = len({a.driver_id for a in schedule.assignments})
    total_assignment_elapsed_seconds = int(
        sum(
            (a.scheduled_dropoff_time - a.scheduled_pickup_time).total_seconds()
            for a in schedule.assignments
        )
    )

    return ProposalMetrics(
        scheduled_count=scheduled_count,
        unscheduled_count=unscheduled_count,
        total_trip_count=total_trip_count,
        coverage_percent=coverage_percent,
        total_appointment_lateness_seconds=total_appointment_lateness_seconds,
        max_appointment_lateness_seconds=max_appointment_lateness_seconds,
        late_trip_count=late_trip_count,
        vehicles_used_count=vehicles_used_count,
        drivers_used_count=drivers_used_count,
        total_assignment_elapsed_seconds=total_assignment_elapsed_seconds,
    )


def _compute_metrics_delta(
    baseline: ProposalMetrics, candidate: ProposalMetrics
) -> ProposalMetricsDelta:
    coverage_percent_delta = (
        candidate.coverage_percent - baseline.coverage_percent
        if candidate.coverage_percent is not None and baseline.coverage_percent is not None
        else None
    )
    return ProposalMetricsDelta(
        baseline=baseline,
        candidate=candidate,
        scheduled_count_delta=candidate.scheduled_count - baseline.scheduled_count,
        unscheduled_count_delta=candidate.unscheduled_count - baseline.unscheduled_count,
        coverage_percent_delta=coverage_percent_delta,
        total_appointment_lateness_seconds_delta=(
            candidate.total_appointment_lateness_seconds
            - baseline.total_appointment_lateness_seconds
        ),
        max_appointment_lateness_seconds_delta=(
            candidate.max_appointment_lateness_seconds - baseline.max_appointment_lateness_seconds
        ),
        late_trip_count_delta=candidate.late_trip_count - baseline.late_trip_count,
        vehicles_used_count_delta=candidate.vehicles_used_count - baseline.vehicles_used_count,
        drivers_used_count_delta=candidate.drivers_used_count - baseline.drivers_used_count,
        total_assignment_elapsed_seconds_delta=(
            candidate.total_assignment_elapsed_seconds - baseline.total_assignment_elapsed_seconds
        ),
    )


def _compute_preference(
    baseline: ProposalMetrics,
    candidate: ProposalMetrics,
    compatibility: ProposalCompatibility,
) -> ObjectivePreferenceResult:
    if not compatibility.comparable_for_objective_preference:
        return ObjectivePreferenceResult(
            preference=ProposalPreference.NOT_COMPARABLE,
            decided_by=None,
            reasons=compatibility.reasons,
        )
    if candidate.scheduled_count != baseline.scheduled_count:  # SO1
        winner = (
            ProposalPreference.CANDIDATE_PREFERRED
            if candidate.scheduled_count > baseline.scheduled_count
            else ProposalPreference.BASELINE_PREFERRED
        )
        return ObjectivePreferenceResult(preference=winner, decided_by="SO1", reasons=())
    if candidate.total_appointment_lateness_seconds != baseline.total_appointment_lateness_seconds:
        # SO2 -- only reached when SO1 is exactly tied
        winner = (
            ProposalPreference.CANDIDATE_PREFERRED
            if candidate.total_appointment_lateness_seconds
            < baseline.total_appointment_lateness_seconds
            else ProposalPreference.BASELINE_PREFERRED
        )
        return ObjectivePreferenceResult(preference=winner, decided_by="SO2", reasons=())
    return ObjectivePreferenceResult(
        preference=ProposalPreference.OBJECTIVE_TIE, decided_by=None, reasons=()
    )


def _compute_assignment_changes(
    baseline: ProposalLike, candidate: ProposalLike
) -> tuple[AssignmentChange, ...]:
    baseline_assignments: dict[TripId, Assignment] = {
        a.trip_id: a for a in baseline.schedule.assignments
    }
    candidate_assignments: dict[TripId, Assignment] = {
        a.trip_id: a for a in candidate.schedule.assignments
    }
    baseline_unscheduled = {e.trip_id for e in baseline.schedule.exceptions}
    candidate_unscheduled = {e.trip_id for e in candidate.schedule.exceptions}
    all_trip_ids = (
        set(baseline_assignments)
        | set(candidate_assignments)
        | baseline_unscheduled
        | candidate_unscheduled
    )

    changes = []
    for trip_id in sorted(all_trip_ids):
        baseline_assignment = baseline_assignments.get(trip_id)
        candidate_assignment = candidate_assignments.get(trip_id)
        changes.append(
            AssignmentChange(
                trip_id=trip_id,
                codes=_assignment_change_codes(baseline_assignment, candidate_assignment),
                baseline_assignment=baseline_assignment,
                candidate_assignment=candidate_assignment,
            )
        )
    return tuple(changes)


def _assignment_change_codes(
    baseline_assignment: Assignment | None, candidate_assignment: Assignment | None
) -> tuple[AssignmentChangeCode, ...]:
    if baseline_assignment is None and candidate_assignment is None:
        return (AssignmentChangeCode.STILL_UNSCHEDULED,)
    if baseline_assignment is None:
        return (AssignmentChangeCode.UNSCHEDULED_TO_SCHEDULED,)
    if candidate_assignment is None:
        return (AssignmentChangeCode.SCHEDULED_TO_UNSCHEDULED,)

    field_changes: list[AssignmentChangeCode] = []
    if baseline_assignment.vehicle_id != candidate_assignment.vehicle_id:
        field_changes.append(AssignmentChangeCode.VEHICLE_CHANGED)
    if baseline_assignment.driver_id != candidate_assignment.driver_id:
        field_changes.append(AssignmentChangeCode.DRIVER_CHANGED)
    if baseline_assignment.scheduled_pickup_time != candidate_assignment.scheduled_pickup_time:
        field_changes.append(AssignmentChangeCode.PICKUP_TIME_CHANGED)
    if baseline_assignment.scheduled_dropoff_time != candidate_assignment.scheduled_dropoff_time:
        field_changes.append(AssignmentChangeCode.DROPOFF_TIME_CHANGED)

    if not field_changes:
        return (AssignmentChangeCode.UNCHANGED,)
    return tuple(code for code in _ASSIGNMENT_FIELD_CODE_ORDER if code in field_changes)


def _compute_exception_changes(
    baseline: ProposalLike, candidate: ProposalLike
) -> tuple[ExceptionChange, ...]:
    baseline_unscheduled = {e.trip_id for e in baseline.schedule.exceptions}
    candidate_unscheduled = {e.trip_id for e in candidate.schedule.exceptions}
    still_unscheduled = baseline_unscheduled & candidate_unscheduled

    baseline_reasons: dict[TripId, frozenset[UnscheduledReasonCode]] = {
        e.trip_id: frozenset(r.code for r in e.reasons)
        for e in baseline.explanation.exception_explanations
    }
    candidate_reasons: dict[TripId, frozenset[UnscheduledReasonCode]] = {
        e.trip_id: frozenset(r.code for r in e.reasons)
        for e in candidate.explanation.exception_explanations
    }

    changes = []
    for trip_id in sorted(still_unscheduled):
        baseline_codes = baseline_reasons.get(trip_id, frozenset())
        candidate_codes = candidate_reasons.get(trip_id, frozenset())
        changes.append(
            ExceptionChange(
                trip_id=trip_id,
                code=_exception_reason_change_code(baseline_codes, candidate_codes),
                baseline_reason_codes=baseline_codes,
                candidate_reason_codes=candidate_codes,
            )
        )
    return tuple(changes)


def _exception_reason_change_code(
    baseline_codes: frozenset[UnscheduledReasonCode],
    candidate_codes: frozenset[UnscheduledReasonCode],
) -> ExceptionReasonChangeCode:
    if baseline_codes == candidate_codes:
        return ExceptionReasonChangeCode.UNCHANGED_REASON
    if baseline_codes < candidate_codes:
        return ExceptionReasonChangeCode.REASON_ADDED
    if candidate_codes < baseline_codes:
        return ExceptionReasonChangeCode.REASON_REMOVED
    return ExceptionReasonChangeCode.REASON_SET_CHANGED
