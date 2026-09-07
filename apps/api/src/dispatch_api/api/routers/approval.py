"""POST /v1/schedules/{proposal_id}/approve (docs/specs/approval-workflow.md).

Loads the canonical persisted proposal, calls the application-service `approve_proposal()` to
enforce the caller's stated expectations against it and construct one immutable `ApprovalFact`,
then persists it atomically alongside a success audit event and idempotency settlement. Proves
only that a human explicitly approved this exact, already-computed proposal -- never that it is
currently safe/authorized to execute (see `dispatch_api.services.approval`'s module docstring).

Like schedules.py/overrides.py, this handler calls exactly one dispatch_api.services function
(`approve_proposal`) -- never dispatch_api.optimizer/independent_validator/explanations directly
(enforced by tests/api/test_controller_boundary_tripwire.py, which scans all of dispatch_api/api/).
"""

import uuid
from datetime import UTC, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from dispatch_api.services.approval import approve_proposal
from dispatch_api.services.approval_types import ApprovalId, ApprovalMismatchCode
from dispatch_api.services.canonical import sha256_hex
from dispatch_api.services.errors import ApprovalPreconditionError
from dispatch_api.services.types import CorrelationId

from ..auth import CallerContext, get_caller_context
from ..correlation import CORRELATION_ID_HEADER, resolve_service_correlation_id
from ..dependencies import get_db_session
from ..dto.approval import ApprovalResponseDTO, ApproveProposalRequestDTO, approval_response
from ..errors import (
    ErrorResponseDTO,
    approval_persistence_failed,
    idempotency_key_conflict,
    idempotency_key_required,
    input_fingerprint_mismatch,
    proposal_already_approved,
    proposal_fingerprint_mismatch,
    proposal_not_found,
)
from ..persistence.repository import (
    IdempotencyConflict,
    claim_idempotency_key,
    get_approval_by_proposal_id,
    get_proposal,
    get_settled_idempotency_record,
    insert_approval,
    insert_audit_event,
    settle_idempotency_key,
)

router = APIRouter(prefix="/v1/schedules", tags=["schedules"])

_API_VERSION = "v1"

_APPROVE_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponseDTO},
    409: {"model": ErrorResponseDTO},
    422: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}


def _map_precondition_error(exc: ApprovalPreconditionError, *, correlation_id: str) -> Exception:
    details: dict[str, object] = {"reasons": [r.value for r in exc.reasons]}
    if ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH in exc.reasons:
        return proposal_fingerprint_mismatch(correlation_id=correlation_id, details=details)
    return input_fingerprint_mismatch(correlation_id=correlation_id, details=details)


def _best_effort_failure_audit(
    session: Session,
    *,
    caller: CallerContext,
    correlation_id: str,
    error_code: str,
    proposal_id: uuid.UUID,
) -> None:
    """Mirrors routers/schedules.py's/overrides.py's own best-effort failure-audit helper: a
    failed audit write must never turn an already-determined client error into a misleading
    500."""
    try:
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="proposal_approval_failed",
            correlation_id=correlation_id,
            api_version=_API_VERSION,
            outcome="failure",
            proposal_id=proposal_id,
            error_code=error_code,
        )
        session.commit()
    except Exception:
        session.rollback()


@router.post(
    "/{proposal_id}/approve",
    status_code=201,
    operation_id="approveScheduleV1",
    responses=_APPROVE_RESPONSES,
)
def approve_proposal_endpoint(
    proposal_id: uuid.UUID,
    body: ApproveProposalRequestDTO,
    response: Response,
    session: Session = Depends(get_db_session),
    caller: CallerContext = Depends(get_caller_context),
    header_correlation_id: str | None = Depends(resolve_service_correlation_id),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ApprovalResponseDTO:
    fallback_correlation_id = header_correlation_id or str(uuid.uuid4())
    endpoint_path = f"/v1/schedules/{proposal_id}/approve"

    proposal_row = get_proposal(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    if proposal_row is None:
        raise proposal_not_found(
            correlation_id=fallback_correlation_id, proposal_id=str(proposal_id)
        )

    if idempotency_key is None:
        raise idempotency_key_required(correlation_id=fallback_correlation_id)

    idempotency_fingerprint = sha256_hex(
        {
            "proposal_id": str(proposal_id),
            "expected_proposal_fingerprint": body.expected_proposal_fingerprint,
            "expected_input_fingerprint": body.expected_input_fingerprint,
            "note": body.note,
        }
    )

    try:
        replay = claim_idempotency_key(
            session,
            organization_id=caller.organization_id,
            idempotency_key=idempotency_key,
            endpoint=endpoint_path,
            request_input_fingerprint=idempotency_fingerprint,
        )
    except IdempotencyConflict as exc:
        session.rollback()
        raise idempotency_key_conflict(correlation_id=fallback_correlation_id) from exc
    session.commit()
    if replay is not None:
        response.status_code = replay.response_status
        dto = ApprovalResponseDTO.model_validate(replay.response_body_json)
        response.headers[CORRELATION_ID_HEADER] = fallback_correlation_id
        return dto

    existing_approval = get_approval_by_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    if existing_approval is not None:
        error = proposal_already_approved(
            correlation_id=fallback_correlation_id,
            details={
                "approval_id": str(existing_approval.approval_id),
                "approved_at": existing_approval.approved_at.isoformat(),
            },
        )
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=fallback_correlation_id,
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error

    correlation_id = (
        CorrelationId(header_correlation_id)
        if header_correlation_id
        else CorrelationId(fallback_correlation_id)
    )
    approval_id = ApprovalId(uuid.uuid4())
    try:
        fact = approve_proposal(
            approval_id=approval_id,
            proposal_id=proposal_id,
            proposal_version=proposal_row.proposal_version,
            canonical_proposal_fingerprint=proposal_row.proposal_fingerprint,
            canonical_input_fingerprint=proposal_row.input_fingerprint,
            expected_proposal_fingerprint=body.expected_proposal_fingerprint,
            expected_input_fingerprint=body.expected_input_fingerprint,
            correlation_id=correlation_id,
            note=body.note,
            approved_at=datetime.now(UTC),
            actor_id=caller.actor_id,
        )
    except ApprovalPreconditionError as exc:
        raise _map_precondition_error(exc, correlation_id=fallback_correlation_id) from exc

    response_dto = approval_response(
        fact, kind=cast(Literal["generated", "simulated"], proposal_row.kind)
    )

    try:
        insert_approval(
            session,
            approval_id=uuid.UUID(str(fact.approval_id)),
            proposal_id=fact.proposal_id,
            proposal_version=fact.proposal_version,
            proposal_fingerprint=fact.proposal_fingerprint,
            input_fingerprint=fact.input_fingerprint,
            approved_at=fact.approved_at,
            correlation_id=str(fact.correlation_id),
            actor_id=fact.actor_id,
            note=fact.note,
        )
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="proposal_approved",
            correlation_id=str(fact.correlation_id),
            api_version=_API_VERSION,
            outcome="success",
            input_fingerprint=fact.input_fingerprint,
            proposal_id=fact.proposal_id,
            proposal_version=fact.proposal_version,
            proposal_fingerprint=fact.proposal_fingerprint,
        )
        won = settle_idempotency_key(
            session,
            organization_id=caller.organization_id,
            idempotency_key=idempotency_key,
            endpoint=endpoint_path,
            response_status=201,
            response_body_json=response_dto.model_dump(mode="json"),
            proposal_id=fact.proposal_id,
        )
        if not won:
            session.rollback()
            settled = get_settled_idempotency_record(
                session,
                organization_id=caller.organization_id,
                idempotency_key=idempotency_key,
                endpoint=endpoint_path,
            )
            assert settled is not None and settled.response_status is not None
            session.commit()
            response.status_code = settled.response_status
            dto = ApprovalResponseDTO.model_validate(settled.response_body_json)
            response.headers[CORRELATION_ID_HEADER] = str(fact.correlation_id)
            return dto
        session.commit()
    except Exception as exc:
        session.rollback()
        raise approval_persistence_failed(correlation_id=str(fact.correlation_id)) from exc

    response.status_code = 201
    response.headers[CORRELATION_ID_HEADER] = str(fact.correlation_id)
    return response_dto
