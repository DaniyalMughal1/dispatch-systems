"""DTOs for POST /v1/schedules/compare (docs/specs/scheduling-api.md sections 3, 17).

The HTTP response passes compatibility/preference straight through from
dispatch_api.services.comparison_types.ProposalComparison -- never collapsed, paraphrased, or
re-derived. NOT_COMPARABLE stays NOT_COMPARABLE.
"""

import uuid

from pydantic import BaseModel

from dispatch_api.services.comparison_types import ProposalComparison, ProposalMetrics

from .schedule_result import AssignmentDTO, assignment_dto


class CompareRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}

    baseline_proposal_id: uuid.UUID
    candidate_proposal_id: uuid.UUID


class ProposalCompatibilityDTO(BaseModel):
    comparable_for_objective_preference: bool
    same_input_fingerprint: bool
    same_objective_set: bool
    same_operating_day: bool
    same_fingerprint_schema_version: bool
    reasons: list[str]


class ProposalMetricsDTO(BaseModel):
    scheduled_count: int
    unscheduled_count: int
    total_trip_count: int
    coverage_percent: float | None
    total_appointment_lateness_seconds: int
    max_appointment_lateness_seconds: int
    late_trip_count: int
    vehicles_used_count: int
    drivers_used_count: int
    total_assignment_elapsed_seconds: int


class ProposalMetricsDeltaDTO(BaseModel):
    baseline: ProposalMetricsDTO
    candidate: ProposalMetricsDTO
    scheduled_count_delta: int
    unscheduled_count_delta: int
    coverage_percent_delta: float | None
    total_appointment_lateness_seconds_delta: int
    max_appointment_lateness_seconds_delta: int
    late_trip_count_delta: int
    vehicles_used_count_delta: int
    drivers_used_count_delta: int
    total_assignment_elapsed_seconds_delta: int


class ObjectivePreferenceResultDTO(BaseModel):
    preference: str
    decided_by: str | None
    reasons: list[str]


class AssignmentChangeDTO(BaseModel):
    trip_id: str
    codes: list[str]
    baseline_assignment: AssignmentDTO | None
    candidate_assignment: AssignmentDTO | None


class ExceptionChangeDTO(BaseModel):
    trip_id: str
    code: str
    baseline_reason_codes: list[str]
    candidate_reason_codes: list[str]


class ProposalComparisonResponseDTO(BaseModel):
    comparison_schema_version: str
    compatibility: ProposalCompatibilityDTO
    metrics: ProposalMetricsDeltaDTO
    preference: ObjectivePreferenceResultDTO
    assignment_changes: list[AssignmentChangeDTO]
    exception_changes: list[ExceptionChangeDTO]
    baseline_input_fingerprint: str
    candidate_input_fingerprint: str
    baseline_proposal_fingerprint: str
    candidate_proposal_fingerprint: str
    baseline_objective_set: str
    candidate_objective_set: str
    baseline_correlation_id: str
    candidate_correlation_id: str


def _metrics_dto(m: ProposalMetrics) -> ProposalMetricsDTO:
    return ProposalMetricsDTO(
        scheduled_count=m.scheduled_count,
        unscheduled_count=m.unscheduled_count,
        total_trip_count=m.total_trip_count,
        coverage_percent=m.coverage_percent,
        total_appointment_lateness_seconds=m.total_appointment_lateness_seconds,
        max_appointment_lateness_seconds=m.max_appointment_lateness_seconds,
        late_trip_count=m.late_trip_count,
        vehicles_used_count=m.vehicles_used_count,
        drivers_used_count=m.drivers_used_count,
        total_assignment_elapsed_seconds=m.total_assignment_elapsed_seconds,
    )


def comparison_response(comparison: ProposalComparison) -> ProposalComparisonResponseDTO:
    return ProposalComparisonResponseDTO(
        comparison_schema_version=comparison.comparison_schema_version,
        compatibility=ProposalCompatibilityDTO(
            comparable_for_objective_preference=comparison.compatibility.comparable_for_objective_preference,
            same_input_fingerprint=comparison.compatibility.same_input_fingerprint,
            same_objective_set=comparison.compatibility.same_objective_set,
            same_operating_day=comparison.compatibility.same_operating_day,
            same_fingerprint_schema_version=comparison.compatibility.same_fingerprint_schema_version,
            reasons=[r.value for r in comparison.compatibility.reasons],
        ),
        metrics=ProposalMetricsDeltaDTO(
            baseline=_metrics_dto(comparison.metrics.baseline),
            candidate=_metrics_dto(comparison.metrics.candidate),
            scheduled_count_delta=comparison.metrics.scheduled_count_delta,
            unscheduled_count_delta=comparison.metrics.unscheduled_count_delta,
            coverage_percent_delta=comparison.metrics.coverage_percent_delta,
            total_appointment_lateness_seconds_delta=comparison.metrics.total_appointment_lateness_seconds_delta,
            max_appointment_lateness_seconds_delta=comparison.metrics.max_appointment_lateness_seconds_delta,
            late_trip_count_delta=comparison.metrics.late_trip_count_delta,
            vehicles_used_count_delta=comparison.metrics.vehicles_used_count_delta,
            drivers_used_count_delta=comparison.metrics.drivers_used_count_delta,
            total_assignment_elapsed_seconds_delta=comparison.metrics.total_assignment_elapsed_seconds_delta,
        ),
        preference=ObjectivePreferenceResultDTO(
            preference=comparison.preference.preference.value,
            decided_by=comparison.preference.decided_by,
            reasons=[r.value for r in comparison.preference.reasons],
        ),
        assignment_changes=[
            AssignmentChangeDTO(
                trip_id=str(c.trip_id),
                codes=[code.value for code in c.codes],
                baseline_assignment=(
                    assignment_dto(c.baseline_assignment)
                    if c.baseline_assignment is not None
                    else None
                ),
                candidate_assignment=(
                    assignment_dto(c.candidate_assignment)
                    if c.candidate_assignment is not None
                    else None
                ),
            )
            for c in comparison.assignment_changes
        ],
        exception_changes=[
            ExceptionChangeDTO(
                trip_id=str(c.trip_id),
                code=c.code.value,
                baseline_reason_codes=sorted(code.value for code in c.baseline_reason_codes),
                candidate_reason_codes=sorted(code.value for code in c.candidate_reason_codes),
            )
            for c in comparison.exception_changes
        ],
        baseline_input_fingerprint=comparison.baseline_input_fingerprint,
        candidate_input_fingerprint=comparison.candidate_input_fingerprint,
        baseline_proposal_fingerprint=comparison.baseline_proposal_fingerprint,
        candidate_proposal_fingerprint=comparison.candidate_proposal_fingerprint,
        baseline_objective_set=comparison.baseline_objective_set,
        candidate_objective_set=comparison.candidate_objective_set,
        baseline_correlation_id=str(comparison.baseline_correlation_id),
        candidate_correlation_id=str(comparison.candidate_correlation_id),
    )
