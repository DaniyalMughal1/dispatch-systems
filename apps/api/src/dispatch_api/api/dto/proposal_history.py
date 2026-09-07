"""Response DTOs for GET /v1/schedules/{proposal_id} and GET /v1/schedules
(docs/specs/proposal-history.md section 7, decision D10).

Every field is an already-persisted fact or a pure derivation over persisted facts (the same
ProposalMetrics computation /compare uses). Nothing here recomputes scheduling, consults a
travel provider, or writes. Individual routing-snapshot legs are deliberately NOT part of the
detail DTO -- the snapshot is an audit/replay artifact; only its summary is exposed.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from dispatch_api.services.comparison_types import ProposalMetrics

from .approval import ApprovalResponseDTO
from .schedule_result import (
    ScheduleMetadataDTO,
    SchedulingExplanationDTO,
    SchedulingResultDTO,
)


class RoutingSnapshotSummaryDTO(BaseModel):
    routing_snapshot_id: uuid.UUID
    routing_snapshot_fingerprint: str
    routing_snapshot_schema_version: str
    provider_name: str
    provider_version: str
    routing_mode: str
    leg_count: int
    unavailable_leg_count: int
    resolved_at: datetime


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


class ValidationStateDTO(BaseModel):
    """Every persisted proposal passed the independent-validation gate before it could be
    written (docs/specs/scheduling-api.md section 3's documented invariant); this block states
    that invariant explicitly for a client reopening a proposal it did not just create."""

    valid: Literal[True]
    violations: list[None]
    validated_at_generation: Literal[True]


class ProposalLineageDTO(BaseModel):
    override_id: uuid.UUID
    baseline_proposal_id: uuid.UUID
    baseline_proposal_fingerprint: str


class ProposalExportSummaryDTO(BaseModel):
    export_id: uuid.UUID
    export_type: str
    export_schema_version: str
    generated_at: datetime
    content_sha256: str
    outcome: str


class ProposalAuditEventDTO(BaseModel):
    event_id: uuid.UUID
    event_type: str
    occurred_at: datetime
    correlation_id: str
    outcome: str
    error_code: str | None


class ProposalDetailResponseDTO(BaseModel):
    proposal_id: uuid.UUID
    proposal_version: int
    kind: Literal["generated", "simulated"]
    created_at: datetime
    operating_day: date
    api_version: str
    fingerprint_schema_version: str
    metadata: ScheduleMetadataDTO
    schedule: SchedulingResultDTO
    explanation: SchedulingExplanationDTO
    validation: ValidationStateDTO
    metrics: ProposalMetricsDTO
    approval: ApprovalResponseDTO | None
    exports: list[ProposalExportSummaryDTO]
    lineage: ProposalLineageDTO | None
    routing_snapshot: RoutingSnapshotSummaryDTO | None
    audit_events: list[ProposalAuditEventDTO]


class ProposalSummaryDTO(BaseModel):
    proposal_id: uuid.UUID
    proposal_version: int
    kind: Literal["generated", "simulated"]
    created_at: datetime
    operating_day: date
    objective_set: str
    input_fingerprint: str
    proposal_fingerprint: str
    routing_snapshot_fingerprint: str | None
    provider_name: str | None
    provider_version: str | None
    routing_mode: str | None
    scheduled_count: int
    unscheduled_count: int
    total_trip_count: int
    approval_status: Literal["approved", "not_approved"]
    approval_id: uuid.UUID | None


class ProposalListResponseDTO(BaseModel):
    proposals: list[ProposalSummaryDTO]
    limit: int
    truncated: bool


def proposal_metrics_dto(metrics: ProposalMetrics) -> ProposalMetricsDTO:
    return ProposalMetricsDTO(
        scheduled_count=metrics.scheduled_count,
        unscheduled_count=metrics.unscheduled_count,
        total_trip_count=metrics.total_trip_count,
        coverage_percent=metrics.coverage_percent,
        total_appointment_lateness_seconds=metrics.total_appointment_lateness_seconds,
        max_appointment_lateness_seconds=metrics.max_appointment_lateness_seconds,
        late_trip_count=metrics.late_trip_count,
        vehicles_used_count=metrics.vehicles_used_count,
        drivers_used_count=metrics.drivers_used_count,
        total_assignment_elapsed_seconds=metrics.total_assignment_elapsed_seconds,
    )
