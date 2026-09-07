"""GET /v1/schedules/{proposal_id} and GET /v1/schedules (docs/specs/proposal-history.md
section 7, decision D10).

Read-only retrieval of already-persisted proposal facts. These handlers:

- perform no optimization and call no dispatch_api.services orchestration function
  (generate_schedule/simulate_schedule/compare_proposals are never imported here);
- call no travel provider (there is no provider dependency on either route);
- are organization-scoped: every lookup takes the authenticated caller's organization
  (docs/specs/access-control.md section 8), so another organization's proposal is a 404;
- write no database row and mutate no audit state merely because a proposal was read
  (no insert_/upsert_/settle_/claim_ primitive is imported here -- pinned by
  tests/api/test_controller_boundary_tripwire.py).

The only computation is the same pure ProposalMetrics derivation /compare uses, over the
persisted canonical schedule + explanation JSON reconstructed through the existing D1 trust
boundary (dto/schedule_result.py).
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from dispatch_api.services.comparison import compute_proposal_metrics

from ..auth import CallerContext, get_caller_context
from ..correlation import CORRELATION_ID_HEADER, resolve_request_correlation_id
from ..dependencies import get_db_session
from ..dto.approval import ApprovalResponseDTO
from ..dto.proposal_history import (
    ProposalAuditEventDTO,
    ProposalDetailResponseDTO,
    ProposalExportSummaryDTO,
    ProposalLineageDTO,
    ProposalListResponseDTO,
    ProposalSummaryDTO,
    RoutingSnapshotSummaryDTO,
    ValidationStateDTO,
    proposal_metrics_dto,
)
from ..dto.schedule_result import (
    ScheduleMetadataDTO,
    explanation_dto,
    proposal_row_to_domain_result,
    schedule_result_dto,
)
from ..errors import ErrorResponseDTO, proposal_not_found
from ..persistence.models import ApprovalRow, ProposalRow, RoutingSnapshotRow
from ..persistence.repository import (
    MAX_PROPOSAL_LIST_LIMIT,
    get_approval_by_proposal_id,
    get_manual_override_by_result_proposal_id,
    get_proposal,
    get_routing_snapshot_by_proposal_id,
    get_scheduling_request,
    list_audit_events_by_proposal_id,
    list_exports_by_proposal_id,
    list_proposals,
)

router = APIRouter(prefix="/v1/schedules", tags=["schedules"])

_DETAIL_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}
_LIST_RESPONSES: dict[int | str, dict[str, Any]] = {
    500: {"model": ErrorResponseDTO},
}

DEFAULT_PROPOSAL_LIST_LIMIT = 50


def _as_aware_utc(value: datetime) -> datetime:
    """SQLite reads DateTime(timezone=True) back naive; every stored value is UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _kind(value: str) -> Literal["generated", "simulated"]:
    assert value in ("generated", "simulated")
    return cast(Literal["generated", "simulated"], value)


def _as_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _approval_dto(row: ApprovalRow | None, *, kind: str) -> ApprovalResponseDTO | None:
    if row is None:
        return None
    return ApprovalResponseDTO(
        approval_id=row.approval_id,
        proposal_id=row.proposal_id,
        proposal_version=row.proposal_version,
        proposal_fingerprint=row.proposal_fingerprint,
        input_fingerprint=row.input_fingerprint,
        kind=_kind(kind),
        approved_at=_as_aware_utc(row.approved_at),
        note=row.note,
    )


def _snapshot_summary_dto(row: RoutingSnapshotRow | None) -> RoutingSnapshotSummaryDTO | None:
    if row is None:
        return None
    return RoutingSnapshotSummaryDTO(
        routing_snapshot_id=row.routing_snapshot_id,
        routing_snapshot_fingerprint=row.routing_snapshot_fingerprint,
        routing_snapshot_schema_version=row.routing_snapshot_schema_version,
        provider_name=row.provider_name,
        provider_version=row.provider_version,
        routing_mode=row.routing_mode,
        leg_count=row.leg_count,
        unavailable_leg_count=row.unavailable_leg_count,
        resolved_at=_as_aware_utc(row.resolved_at),
    )


def _counts(proposal: ProposalRow) -> tuple[int, int]:
    schedule = _as_json_dict(proposal.canonical_schedule_json)
    assignments = schedule.get("assignments")
    exceptions = schedule.get("exceptions")
    assert isinstance(assignments, list) and isinstance(exceptions, list)
    return len(assignments), len(exceptions)


@router.get(
    "/{proposal_id}",
    status_code=200,
    operation_id="getScheduleProposalV1",
    responses=_DETAIL_RESPONSES,
)
def get_schedule_proposal_endpoint(
    proposal_id: uuid.UUID,
    response: Response,
    session: Session = Depends(get_db_session),
    caller: CallerContext = Depends(get_caller_context),
    request_correlation_id: str = Depends(resolve_request_correlation_id),
) -> ProposalDetailResponseDTO:
    proposal_row = get_proposal(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    if proposal_row is None:
        raise proposal_not_found(
            correlation_id=request_correlation_id, proposal_id=str(proposal_id)
        )
    request_row = get_scheduling_request(
        session,
        organization_id=caller.organization_id,
        input_fingerprint=proposal_row.input_fingerprint,
    )
    assert request_row is not None  # FK guarantees this

    # D1's trust boundary: reconstructed from the server's own canonical storage, never from
    # client input, and never recomputed.
    result = proposal_row_to_domain_result(
        kind=proposal_row.kind,
        correlation_id=proposal_row.correlation_id,
        generated_at=_as_aware_utc(proposal_row.created_at),
        objective_set=proposal_row.objective_set,
        input_fingerprint=proposal_row.input_fingerprint,
        proposal_fingerprint=proposal_row.proposal_fingerprint,
        canonical_schedule_json=_as_json_dict(proposal_row.canonical_schedule_json),
        canonical_explanation_json=_as_json_dict(proposal_row.canonical_explanation_json),
    )
    approval_row = get_approval_by_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    override_row = get_manual_override_by_result_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    snapshot_row = get_routing_snapshot_by_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )

    response.headers[CORRELATION_ID_HEADER] = request_correlation_id
    return ProposalDetailResponseDTO(
        proposal_id=proposal_row.proposal_id,
        proposal_version=proposal_row.proposal_version,
        kind=_kind(proposal_row.kind),
        created_at=_as_aware_utc(proposal_row.created_at),
        operating_day=request_row.operating_day,
        api_version=proposal_row.api_version,
        fingerprint_schema_version=proposal_row.fingerprint_schema_version,
        metadata=ScheduleMetadataDTO(
            correlation_id=str(result.metadata.correlation_id),
            generated_at=result.metadata.generated_at,
            objective_set=result.metadata.objective_set,
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
        ),
        schedule=schedule_result_dto(result.schedule),
        explanation=explanation_dto(result.explanation),
        validation=ValidationStateDTO(valid=True, violations=[], validated_at_generation=True),
        metrics=proposal_metrics_dto(compute_proposal_metrics(result.schedule, result.explanation)),
        approval=_approval_dto(approval_row, kind=proposal_row.kind),
        exports=[
            ProposalExportSummaryDTO(
                export_id=row.export_id,
                export_type=row.export_type,
                export_schema_version=row.export_schema_version,
                generated_at=_as_aware_utc(row.generated_at),
                content_sha256=row.content_sha256,
                outcome=row.outcome,
            )
            for row in list_exports_by_proposal_id(
                session, organization_id=caller.organization_id, proposal_id=proposal_id
            )
        ],
        lineage=(
            ProposalLineageDTO(
                override_id=override_row.override_id,
                baseline_proposal_id=override_row.baseline_proposal_id,
                baseline_proposal_fingerprint=override_row.baseline_proposal_fingerprint,
            )
            if override_row is not None
            else None
        ),
        routing_snapshot=_snapshot_summary_dto(snapshot_row),
        audit_events=[
            ProposalAuditEventDTO(
                event_id=row.event_id,
                event_type=row.event_type,
                occurred_at=_as_aware_utc(row.occurred_at),
                correlation_id=row.correlation_id,
                outcome=row.outcome,
                error_code=row.error_code,
            )
            for row in list_audit_events_by_proposal_id(
                session, organization_id=caller.organization_id, proposal_id=proposal_id
            )
        ],
    )


@router.get(
    "",
    status_code=200,
    operation_id="listScheduleProposalsV1",
    responses=_LIST_RESPONSES,
)
def list_schedule_proposals_endpoint(
    response: Response,
    operating_day: date | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PROPOSAL_LIST_LIMIT, ge=1, le=MAX_PROPOSAL_LIST_LIMIT),
    session: Session = Depends(get_db_session),
    caller: CallerContext = Depends(get_caller_context),
    request_correlation_id: str = Depends(resolve_request_correlation_id),
) -> ProposalListResponseDTO:
    records, truncated = list_proposals(
        session,
        organization_id=caller.organization_id,
        operating_day=operating_day,
        limit=limit,
    )
    summaries: list[ProposalSummaryDTO] = []
    for record in records:
        scheduled_count, unscheduled_count = _counts(record.proposal)
        snapshot = record.routing_snapshot
        summaries.append(
            ProposalSummaryDTO(
                proposal_id=record.proposal.proposal_id,
                proposal_version=record.proposal.proposal_version,
                kind=_kind(record.proposal.kind),
                created_at=_as_aware_utc(record.proposal.created_at),
                operating_day=record.operating_day,
                objective_set=record.proposal.objective_set,
                input_fingerprint=record.proposal.input_fingerprint,
                proposal_fingerprint=record.proposal.proposal_fingerprint,
                routing_snapshot_fingerprint=(
                    snapshot.routing_snapshot_fingerprint if snapshot is not None else None
                ),
                provider_name=snapshot.provider_name if snapshot is not None else None,
                provider_version=snapshot.provider_version if snapshot is not None else None,
                routing_mode=snapshot.routing_mode if snapshot is not None else None,
                scheduled_count=scheduled_count,
                unscheduled_count=unscheduled_count,
                total_trip_count=scheduled_count + unscheduled_count,
                approval_status="approved" if record.approval is not None else "not_approved",
                approval_id=record.approval.approval_id if record.approval is not None else None,
            )
        )
    response.headers[CORRELATION_ID_HEADER] = request_correlation_id
    return ProposalListResponseDTO(proposals=summaries, limit=limit, truncated=truncated)
