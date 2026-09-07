"""POST /v1/schedules/{proposal_id}/exports (docs/specs/exports.md).

Loads the canonical persisted proposal, verifies the caller's stated expected fingerprints
against it (never trusting client-submitted schedule/explanation/approval data), loads the exact
persisted approval, calls the application-service require_exact_proposal_approval() to enforce
it, builds a deterministic export bundle, persists an exports row + success audit event +
idempotency settlement atomically, and returns the ZIP bytes. Proves only that a human explicitly
approved this exact, already-computed proposal -- never that it is currently safe/authorized to
execute (docs/specs/exports.md's core principle).

Like schedules.py/overrides.py/approval.py, this handler calls exactly one set of
dispatch_api.services functions (approval + exports) -- never
dispatch_api.optimizer/independent_validator/explanations directly (enforced by
tests/api/test_controller_boundary_tripwire.py, which scans all of dispatch_api/api/).
"""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from dispatch_api.api.dto.schedule_result import proposal_row_to_domain_result
from dispatch_api.api.dto.scheduling_request import scheduling_request_from_json
from dispatch_api.api.persistence.models import ApprovalRow, ProposalRow, SchedulingRequestRow
from dispatch_api.services.approval import require_exact_proposal_approval
from dispatch_api.services.approval_types import ApprovalFact, ApprovalId
from dispatch_api.services.canonical import sha256_hex
from dispatch_api.services.errors import ApprovalPreconditionError
from dispatch_api.services.exports import (
    ExportInternalError,
    build_approved_schedule_export,
    build_exception_report_export,
    build_export_manifest,
)
from dispatch_api.services.exports_csv import (
    serialize_exceptions_csv,
    serialize_manifest_json,
    serialize_schedule_csv,
)
from dispatch_api.services.exports_types import EXPORT_SCHEMA_VERSION, EXPORT_TYPE
from dispatch_api.services.exports_zip import build_export_zip
from dispatch_api.services.types import CorrelationId

from ..auth import CallerContext, get_caller_context
from ..correlation import CORRELATION_ID_HEADER, resolve_service_correlation_id
from ..dependencies import get_db_session
from ..dto.exports import ExportRequestDTO
from ..errors import (
    ErrorResponseDTO,
    export_generation_failed,
    export_invalid_approval_state,
    export_persistence_failed,
    idempotency_key_conflict,
    idempotency_key_required,
    input_fingerprint_mismatch,
    proposal_fingerprint_mismatch,
    proposal_not_approved,
    proposal_not_found,
)
from ..persistence.repository import (
    IdempotencyConflict,
    claim_idempotency_key,
    get_approval_by_proposal_id,
    get_export,
    get_proposal,
    get_scheduling_request,
    get_settled_idempotency_record,
    insert_audit_event,
    insert_export,
    settle_idempotency_key,
)

router = APIRouter(prefix="/v1/schedules", tags=["schedules"])

_API_VERSION = "v1"
_FILENAME_TEMPLATE = "dispatch-schedule-{proposal_id}.zip"

_EXPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponseDTO},
    409: {"model": ErrorResponseDTO},
    422: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}


def _as_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _as_aware_utc(value: datetime) -> datetime:
    """Normalizes a timestamp read back from either database to a canonical, deterministic
    UTC-aware value before it is serialized into a manifest/response or turned into a ZIP entry
    date_time -- required so a regenerated idempotent replay is byte-identical to the original
    (docs/specs/exports.md section 11), regardless of which database produced the value.

    Two distinct dialect behaviors, both handled: SQLite's DateTime(timezone=True) does not
    round-trip tzinfo on read (a known limitation documented throughout this codebase's
    repository layer) -- every value written here was already UTC, so a naive value read back is
    already UTC wall-clock and only needs tagging. PostgreSQL DOES round-trip tzinfo, but may
    report it in the connection's session timezone (e.g. America/Toronto) rather than UTC -- the
    same absolute instant, but different year/month/day/hour/minute/second components, which
    silently broke byte-identical ZIP-entry-timestamp replay when only .replace(tzinfo=UTC) was
    used (that call only tags a value, it does not convert it) -- astimezone(UTC) is required for
    the aware case to actually convert to canonical UTC components."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _best_effort_failure_audit(
    session: Session,
    *,
    caller: CallerContext,
    correlation_id: str,
    error_code: str,
    proposal_id: uuid.UUID,
) -> None:
    """Mirrors approval.py's own best-effort failure-audit helper: a failed audit write must
    never turn an already-determined client error into a misleading 500."""
    try:
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="schedule_export_failed",
            correlation_id=correlation_id,
            api_version=_API_VERSION,
            outcome="failure",
            proposal_id=proposal_id,
            error_code=error_code,
        )
        session.commit()
    except Exception:
        session.rollback()


def _build_zip_bytes(
    *,
    proposal_row: ProposalRow,
    approval_row: ApprovalRow,
    request_row: SchedulingRequestRow,
    export_id: uuid.UUID,
    generated_at: datetime,
) -> bytes:
    """Pure assembly, given already-loaded canonical rows -- reconstructs domain objects from
    the server's own canonical storage only (never client input), builds typed export rows, and
    serializes deterministically. generated_at is always supplied by the caller -- fresh on first
    generation, the persisted ExportRow's own value on a regenerated replay -- never
    datetime.now(UTC) computed inside here."""
    request = scheduling_request_from_json(_as_json_dict(request_row.canonical_request_json))
    result = proposal_row_to_domain_result(
        kind=proposal_row.kind,
        correlation_id=proposal_row.correlation_id,
        generated_at=proposal_row.created_at,
        objective_set=proposal_row.objective_set,
        input_fingerprint=proposal_row.input_fingerprint,
        proposal_fingerprint=proposal_row.proposal_fingerprint,
        canonical_schedule_json=_as_json_dict(proposal_row.canonical_schedule_json),
        canonical_explanation_json=_as_json_dict(proposal_row.canonical_explanation_json),
    )
    schedule_rows = build_approved_schedule_export(
        schedule=result.schedule, explanation=result.explanation, request=request
    )
    exception_rows = build_exception_report_export(explanation=result.explanation)
    manifest = build_export_manifest(
        export_id=export_id,
        proposal_id=proposal_row.proposal_id,
        proposal_version=proposal_row.proposal_version,
        proposal_kind=cast(Literal["generated", "simulated"], proposal_row.kind),
        proposal_fingerprint=proposal_row.proposal_fingerprint,
        input_fingerprint=proposal_row.input_fingerprint,
        approval_id=approval_row.approval_id,
        approved_at=_as_aware_utc(approval_row.approved_at),
        exported_at=generated_at,
        schedule_row_count=len(schedule_rows),
        exception_row_count=len(exception_rows),
    )
    return build_export_zip(
        generated_at=generated_at,
        schedule_csv_bytes=serialize_schedule_csv(schedule_rows),
        exceptions_csv_bytes=serialize_exceptions_csv(exception_rows),
        manifest_json_bytes=serialize_manifest_json(manifest),
    )


def _zip_response(
    *, zip_bytes: bytes, status_code: int, correlation_id: str, proposal_id: uuid.UUID
) -> Response:
    filename = _FILENAME_TEMPLATE.format(proposal_id=proposal_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        status_code=status_code,
        headers={
            CORRELATION_ID_HEADER: correlation_id,
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


def _regenerate_from_export_id(
    session: Session,
    *,
    caller: CallerContext,
    export_id: uuid.UUID,
    proposal_row: ProposalRow,
    proposal_id: uuid.UUID,
    fallback_correlation_id: str,
) -> bytes:
    export_row = get_export(session, organization_id=caller.organization_id, export_id=export_id)
    assert export_row is not None
    approval_row = get_approval_by_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    assert approval_row is not None
    request_row = get_scheduling_request(
        session,
        organization_id=caller.organization_id,
        input_fingerprint=proposal_row.input_fingerprint,
    )
    assert request_row is not None
    try:
        return _build_zip_bytes(
            proposal_row=proposal_row,
            approval_row=approval_row,
            request_row=request_row,
            export_id=export_row.export_id,
            generated_at=_as_aware_utc(export_row.generated_at),
        )
    except ExportInternalError as exc:
        raise export_generation_failed(correlation_id=fallback_correlation_id) from exc


@router.post(
    "/{proposal_id}/exports",
    operation_id="exportScheduleV1",
    responses=_EXPORT_RESPONSES,
)
def export_schedule_endpoint(
    proposal_id: uuid.UUID,
    body: ExportRequestDTO,
    session: Session = Depends(get_db_session),
    caller: CallerContext = Depends(get_caller_context),
    header_correlation_id: str | None = Depends(resolve_service_correlation_id),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    fallback_correlation_id = header_correlation_id or str(uuid.uuid4())
    endpoint_path = f"/v1/schedules/{proposal_id}/exports"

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
        # Regenerate, never replay-from-storage (docs/specs/exports.md section 11): the stored
        # response_body_json is a minimal pointer, {"export_id": ...} -- byte-identical bytes are
        # reproduced from the persisted export row's own generated_at, never datetime.now(UTC).
        pointer = replay.response_body_json
        assert isinstance(pointer, dict)
        zip_bytes = _regenerate_from_export_id(
            session,
            caller=caller,
            export_id=uuid.UUID(str(pointer["export_id"])),
            proposal_row=proposal_row,
            proposal_id=proposal_id,
            fallback_correlation_id=fallback_correlation_id,
        )
        return _zip_response(
            zip_bytes=zip_bytes,
            status_code=replay.response_status,
            correlation_id=fallback_correlation_id,
            proposal_id=proposal_id,
        )

    correlation_id = (
        CorrelationId(header_correlation_id)
        if header_correlation_id
        else CorrelationId(fallback_correlation_id)
    )

    if body.expected_proposal_fingerprint != proposal_row.proposal_fingerprint:
        raise proposal_fingerprint_mismatch(correlation_id=fallback_correlation_id, details={})
    if body.expected_input_fingerprint != proposal_row.input_fingerprint:
        raise input_fingerprint_mismatch(correlation_id=fallback_correlation_id, details={})

    approval_row = get_approval_by_proposal_id(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    if approval_row is None:
        error = proposal_not_approved(correlation_id=fallback_correlation_id)
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=fallback_correlation_id,
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error

    approval_fact = ApprovalFact(
        approval_id=ApprovalId(approval_row.approval_id),
        proposal_id=approval_row.proposal_id,
        proposal_version=approval_row.proposal_version,
        proposal_fingerprint=approval_row.proposal_fingerprint,
        input_fingerprint=approval_row.input_fingerprint,
        approved_at=approval_row.approved_at,
        correlation_id=correlation_id,
        actor_id=approval_row.actor_id,
        note=approval_row.note,
    )
    try:
        require_exact_proposal_approval(
            approval_fact,
            proposal_id=proposal_id,
            expected_proposal_fingerprint=proposal_row.proposal_fingerprint,
            expected_input_fingerprint=proposal_row.input_fingerprint,
            correlation_id=correlation_id,
        )
    except ApprovalPreconditionError as exc:
        # Defensive integrity insurance, not an expected-case gate (docs/specs/exports.md
        # section 7 step 5) -- proposals/approvals are immutable, and approve_proposal() only
        # ever wrote approval_row after matching it against this exact proposal_row. Reaching
        # here means persisted state has been corrupted.
        raise export_invalid_approval_state(correlation_id=fallback_correlation_id) from exc

    request_row = get_scheduling_request(
        session,
        organization_id=caller.organization_id,
        input_fingerprint=proposal_row.input_fingerprint,
    )
    assert request_row is not None  # FK to scheduling_requests guarantees this

    export_id = uuid.uuid4()
    generated_at = datetime.now(UTC)
    try:
        zip_bytes = _build_zip_bytes(
            proposal_row=proposal_row,
            approval_row=approval_row,
            request_row=request_row,
            export_id=export_id,
            generated_at=generated_at,
        )
    except ExportInternalError as exc:
        raise export_generation_failed(correlation_id=fallback_correlation_id) from exc

    content_sha256 = hashlib.sha256(zip_bytes).hexdigest()

    try:
        insert_export(
            session,
            export_id=export_id,
            proposal_id=proposal_id,
            approval_id=approval_row.approval_id,
            export_type=EXPORT_TYPE,
            export_schema_version=EXPORT_SCHEMA_VERSION,
            generated_at=generated_at,
            correlation_id=str(correlation_id),
            actor_id=caller.actor_id,
            content_sha256=content_sha256,
            outcome="success",
        )
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="schedule_exported",
            correlation_id=str(correlation_id),
            api_version=_API_VERSION,
            outcome="success",
            input_fingerprint=proposal_row.input_fingerprint,
            proposal_id=proposal_id,
            proposal_version=proposal_row.proposal_version,
            proposal_fingerprint=proposal_row.proposal_fingerprint,
        )
        won = settle_idempotency_key(
            session,
            organization_id=caller.organization_id,
            idempotency_key=idempotency_key,
            endpoint=endpoint_path,
            response_status=200,
            response_body_json={"export_id": str(export_id)},
            proposal_id=proposal_id,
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
            pointer = settled.response_body_json
            assert isinstance(pointer, dict)
            session.commit()
            zip_bytes = _regenerate_from_export_id(
                session,
                caller=caller,
                export_id=uuid.UUID(str(pointer["export_id"])),
                proposal_row=proposal_row,
                proposal_id=proposal_id,
                fallback_correlation_id=fallback_correlation_id,
            )
            return _zip_response(
                zip_bytes=zip_bytes,
                status_code=settled.response_status,
                correlation_id=str(correlation_id),
                proposal_id=proposal_id,
            )
        session.commit()
    except Exception as exc:
        session.rollback()
        raise export_persistence_failed(correlation_id=str(correlation_id)) from exc

    return _zip_response(
        zip_bytes=zip_bytes,
        status_code=200,
        correlation_id=str(correlation_id),
        proposal_id=proposal_id,
    )
