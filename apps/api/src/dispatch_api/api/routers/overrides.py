"""POST /v1/schedules/{proposal_id}/overrides/simulate (docs/specs/manual-overrides.md).

Loads and validates the trusted baseline, applies the typed override command (pure,
dispatch_api.overrides.apply_manual_overrides), re-simulates via the existing, unmodified
simulate_schedule() (never generate_schedule() -- an override is always exploratory), and
persists a durable manual_overrides trace alongside the resulting simulation proposal. Comparison
against the baseline stays a separate, already-existing /v1/schedules/compare call the frontend
makes itself -- this endpoint returns only the override result.

Like schedules.py, this handler calls exactly one dispatch_api.services function
(simulate_schedule) -- never dispatch_api.optimizer/independent_validator/explanations directly
(enforced by tests/api/test_controller_boundary_tripwire.py, which scans all of dispatch_api/api/).
"""

import uuid
from typing import Any, cast

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from dispatch_api.overrides import OverrideChange, OverrideStructuralError, apply_manual_overrides
from dispatch_api.services.canonical import canonicalize, sha256_hex
from dispatch_api.services.errors import ApplicationServiceError, InvalidScheduleCommandError
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION
from dispatch_api.services.routing_snapshot import (
    RoutingSnapshotInconsistentError,
    TravelProviderUnidentifiedError,
    now_utc,
    record_travel,
)
from dispatch_api.services.scheduling import simulate_schedule
from dispatch_api.services.types import CorrelationId, ScheduleCommand
from dispatch_api.travel import TravelTimeProvider

from ..auth import CallerContext, get_caller_context
from ..correlation import (
    CORRELATION_ID_HEADER,
    resolve_service_correlation_id,
)
from ..dependencies import get_db_session, get_travel_time_provider
from ..dto.overrides import (
    ManualOverrideRequestDTO,
    ManualOverrideResponseDTO,
    override_change_fact_dto,
)
from ..dto.schedule_result import (
    explanation_to_canonical_json,
    schedule_proposal_response,
    schedule_result_to_canonical_json,
)
from ..dto.scheduling_request import scheduling_request_from_json
from ..errors import (
    ApiError,
    ErrorResponseDTO,
    baseline_proposal_mismatch,
    baseline_proposal_not_found,
    derived_schedule_command_invalid,
    idempotency_key_conflict,
    map_application_service_error,
    override_invalid,
    override_target_not_found,
    persistence_failed,
    routing_snapshot_inconsistent,
    travel_provider_unidentified,
)
from ..persistence.repository import (
    IdempotencyConflict,
    claim_idempotency_key,
    get_proposal,
    get_scheduling_request,
    get_settled_idempotency_record,
    insert_audit_event,
    insert_manual_override,
    insert_proposal,
    insert_routing_snapshot,
    settle_idempotency_key,
    upsert_scheduling_request,
)

router = APIRouter(prefix="/v1/schedules", tags=["schedules"])

_API_VERSION = "v1"

_OVERRIDE_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponseDTO},
    409: {"model": ErrorResponseDTO},
    422: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}


def _structural_errors_details(errors: tuple[OverrideStructuralError, ...]) -> dict[str, object]:
    return {
        "errors": [
            {
                "code": e.code,
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "message": e.message,
            }
            for e in errors
        ]
    }


def _map_structural_errors(
    errors: tuple[OverrideStructuralError, ...], *, correlation_id: str
) -> ApiError:
    details = _structural_errors_details(errors)
    if all(e.code == "OVERRIDE_TARGET_NOT_FOUND" for e in errors):
        return override_target_not_found(correlation_id=correlation_id, details=details)
    return override_invalid(correlation_id=correlation_id, details=details)


def _input_validation_error_details(exc: InvalidScheduleCommandError) -> dict[str, object]:
    return {
        "errors": [
            {
                "invariant": e.invariant,
                "message": e.message,
                "trip_id": str(e.trip_id) if e.trip_id is not None else None,
                "vehicle_id": str(e.vehicle_id) if e.vehicle_id is not None else None,
                "driver_id": str(e.driver_id) if e.driver_id is not None else None,
            }
            for e in exc.errors
        ]
    }


def _compute_override_idempotency_fingerprint(
    *,
    proposal_id: uuid.UUID,
    baseline_proposal_fingerprint: str,
    changes: tuple[OverrideChange, ...],
    reason: str | None,
) -> str:
    """Request identity for idempotency purposes: baseline proposal id/fingerprint + canonical
    changes + reason (docs/specs/manual-overrides.md's Idempotency-Key decision) -- reuses the
    existing canonicalize()/sha256_hex() utilities, no new hashing logic."""
    payload = {
        "baseline_proposal_id": str(proposal_id),
        "baseline_proposal_fingerprint": baseline_proposal_fingerprint,
        "changes": canonicalize(changes),
        "reason": reason,
    }
    return sha256_hex(payload)


def _best_effort_failure_audit(
    session: Session,
    *,
    caller: CallerContext,
    correlation_id: str,
    error_code: str,
    proposal_id: uuid.UUID,
) -> None:
    """Mirrors routers/schedules.py's own best-effort failure-audit helper exactly: a failed
    audit write must never turn an already-determined client error into a misleading 500."""
    try:
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="manual_override_failed",
            correlation_id=correlation_id,
            api_version=_API_VERSION,
            outcome="failure",
            error_code=error_code,
        )
        session.commit()
    except Exception:
        session.rollback()


@router.post(
    "/{proposal_id}/overrides/simulate",
    status_code=201,
    operation_id="simulateManualOverrideV1",
    responses=_OVERRIDE_RESPONSES,
)
def simulate_manual_override_endpoint(
    proposal_id: uuid.UUID,
    body: ManualOverrideRequestDTO,
    response: Response,
    session: Session = Depends(get_db_session),
    provider: TravelTimeProvider = Depends(get_travel_time_provider),
    caller: CallerContext = Depends(get_caller_context),
    header_correlation_id: str | None = Depends(resolve_service_correlation_id),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ManualOverrideResponseDTO:
    fallback_correlation_id = header_correlation_id or str(uuid.uuid4())
    endpoint_path = f"/v1/schedules/{proposal_id}/overrides/simulate"

    baseline_row = get_proposal(
        session, organization_id=caller.organization_id, proposal_id=proposal_id
    )
    if baseline_row is None:
        raise baseline_proposal_not_found(
            correlation_id=fallback_correlation_id, proposal_id=str(proposal_id)
        )
    if baseline_row.proposal_fingerprint != body.baseline_proposal_fingerprint:
        raise baseline_proposal_mismatch(correlation_id=fallback_correlation_id)

    domain_changes = tuple(c.to_domain() for c in body.changes)
    idempotency_fingerprint = _compute_override_idempotency_fingerprint(
        proposal_id=proposal_id,
        baseline_proposal_fingerprint=body.baseline_proposal_fingerprint,
        changes=domain_changes,
        reason=body.reason,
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
        dto = ManualOverrideResponseDTO.model_validate(replay.response_body_json)
        response.headers[CORRELATION_ID_HEADER] = fallback_correlation_id
        return dto

    baseline_request_row = get_scheduling_request(
        session,
        organization_id=caller.organization_id,
        input_fingerprint=baseline_row.input_fingerprint,
    )
    assert baseline_request_row is not None  # FK to scheduling_requests guarantees this
    baseline_request = scheduling_request_from_json(
        cast(dict[str, object], baseline_request_row.canonical_request_json)
    )

    application_result = apply_manual_overrides(baseline_request, domain_changes)
    if application_result.structural_errors:
        error = _map_structural_errors(
            application_result.structural_errors, correlation_id=fallback_correlation_id
        )
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=fallback_correlation_id,
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error
    assert application_result.derived_request is not None

    command = ScheduleCommand(
        request=application_result.derived_request,
        correlation_id=CorrelationId(header_correlation_id) if header_correlation_id else None,
    )
    # docs/specs/proposal-history.md decision D6: an override-derived proposal is a proposal-
    # creation path too, so it records and persists its own routing snapshot exactly like
    # /generate and /simulate do.
    try:
        recorder = record_travel(provider)
    except TravelProviderUnidentifiedError as exc:
        error = travel_provider_unidentified(correlation_id=fallback_correlation_id)
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=fallback_correlation_id,
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error from exc
    try:
        result = simulate_schedule(command, recorder)
    except ApplicationServiceError as exc:
        correlation_id = str(exc.correlation_id)
        if isinstance(exc, InvalidScheduleCommandError):
            error = derived_schedule_command_invalid(
                correlation_id=correlation_id, details=_input_validation_error_details(exc)
            )
        else:
            error = map_application_service_error(exc, correlation_id=correlation_id)
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=correlation_id,
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error from exc

    try:
        routing_snapshot = recorder.snapshot()
    except RoutingSnapshotInconsistentError as exc:
        error = routing_snapshot_inconsistent(correlation_id=str(result.metadata.correlation_id))
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=str(result.metadata.correlation_id),
            error_code=error.code,
            proposal_id=proposal_id,
        )
        raise error from exc
    routing_snapshot_resolved_at = now_utc()

    simulation_proposal_id = uuid.uuid4()
    override_id = uuid.uuid4()
    response_dto = ManualOverrideResponseDTO(
        override_id=override_id,
        baseline_proposal_id=proposal_id,
        simulation_proposal=schedule_proposal_response(
            proposal_id=simulation_proposal_id,
            proposal_version=1,
            kind="simulated",
            result=result,
        ),
        change_facts=[override_change_fact_dto(f) for f in application_result.change_facts],
    )

    try:
        upsert_scheduling_request(
            session,
            organization_id=caller.organization_id,
            input_fingerprint=result.metadata.input_fingerprint,
            request=application_result.derived_request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        insert_proposal(
            session,
            organization_id=caller.organization_id,
            proposal_id=simulation_proposal_id,
            kind="simulated",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
            objective_set=result.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version=_API_VERSION,
            correlation_id=str(result.metadata.correlation_id),
            canonical_schedule_json=schedule_result_to_canonical_json(result.schedule),
            canonical_explanation_json=explanation_to_canonical_json(result.explanation),
        )
        insert_routing_snapshot(
            session,
            routing_snapshot_id=uuid.uuid4(),
            proposal_id=simulation_proposal_id,
            snapshot=routing_snapshot,
            resolved_at=routing_snapshot_resolved_at,
        )
        insert_manual_override(
            session,
            override_id=override_id,
            baseline_proposal_id=proposal_id,
            baseline_proposal_fingerprint=body.baseline_proposal_fingerprint,
            resulting_simulation_proposal_id=simulation_proposal_id,
            correlation_id=str(result.metadata.correlation_id),
            actor_id=caller.actor_id,
            reason=body.reason,
            override_command_json=canonicalize(domain_changes),
            outcome="success",
            error_code=None,
        )
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="manual_override_simulated",
            correlation_id=str(result.metadata.correlation_id),
            api_version=_API_VERSION,
            outcome="success",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_id=simulation_proposal_id,
            proposal_version=1,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
        )
        won = settle_idempotency_key(
            session,
            organization_id=caller.organization_id,
            idempotency_key=idempotency_key,
            endpoint=endpoint_path,
            response_status=201,
            response_body_json=response_dto.model_dump(mode="json"),
            proposal_id=simulation_proposal_id,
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
            dto = ManualOverrideResponseDTO.model_validate(settled.response_body_json)
            response.headers[CORRELATION_ID_HEADER] = str(result.metadata.correlation_id)
            return dto
        session.commit()
    except Exception as exc:
        session.rollback()
        raise persistence_failed(correlation_id=str(result.metadata.correlation_id)) from exc

    response.status_code = 201
    response.headers[CORRELATION_ID_HEADER] = str(result.metadata.correlation_id)
    return response_dto
