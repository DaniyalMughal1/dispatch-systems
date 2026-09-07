"""POST /v1/schedules/generate, /simulate, /compare (docs/specs/scheduling-api.md).

Each handler calls exactly one dispatch_api.services function -- never
dispatch_api.optimizer/independent_validator/explanations directly (enforced by
tests/api/test_controller_boundary_tripwire.py). Transaction/idempotency/audit orchestration is
HTTP-boundary glue, not scheduling business logic.
"""

import uuid
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from dispatch_api.services.comparison import compare_proposals
from dispatch_api.services.errors import ApplicationServiceError
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION, compute_input_fingerprint
from dispatch_api.services.routing_snapshot import (
    RoutingSnapshotInconsistentError,
    TravelProviderUnidentifiedError,
    now_utc,
    record_travel,
)
from dispatch_api.services.scheduling import generate_schedule, simulate_schedule
from dispatch_api.services.types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    SimulationResult,
)
from dispatch_api.travel import TravelTimeProvider

from ..auth import CallerContext, get_caller_context
from ..correlation import (
    CORRELATION_ID_HEADER,
    resolve_request_correlation_id,
    resolve_service_correlation_id,
)
from ..dependencies import get_db_session, get_travel_time_provider
from ..dto.comparison import CompareRequestDTO, ProposalComparisonResponseDTO, comparison_response
from ..dto.schedule_result import (
    ScheduleProposalResponseDTO,
    explanation_to_canonical_json,
    proposal_row_to_domain_result,
    schedule_proposal_response,
    schedule_result_to_canonical_json,
)
from ..dto.scheduling_request import SchedulingRequestDTO
from ..errors import (
    ErrorResponseDTO,
    idempotency_key_conflict,
    map_application_service_error,
    persistence_failed,
    proposal_not_found,
    request_schema_invalid,
    routing_snapshot_inconsistent,
    travel_provider_unidentified,
)
from ..persistence.repository import (
    IdempotencyConflict,
    claim_idempotency_key,
    get_proposal,
    get_settled_idempotency_record,
    insert_audit_event,
    insert_proposal,
    insert_routing_snapshot,
    settle_idempotency_key,
    upsert_scheduling_request,
)

router = APIRouter(prefix="/v1/schedules", tags=["schedules"])

_API_VERSION = "v1"

_GENERATE_SIMULATE_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponseDTO},
    409: {"model": ErrorResponseDTO},
    413: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}
_COMPARE_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponseDTO},
    500: {"model": ErrorResponseDTO},
}

_ServiceFn = Callable[
    [ScheduleCommand, TravelTimeProvider], "GenerateScheduleResult | SimulationResult"
]


def _service_call(
    *,
    kind: Literal["generated", "simulated"],
    operation_verb: Literal["generate", "simulate"],
    endpoint_path: str,
    body: SchedulingRequestDTO,
    session: Session,
    provider: TravelTimeProvider,
    caller: CallerContext,
    header_correlation_id: str | None,
    idempotency_key: str | None,
    service_fn: _ServiceFn,
    response: Response,
) -> ScheduleProposalResponseDTO:
    fallback_correlation_id = header_correlation_id or str(uuid.uuid4())

    try:
        domain_request = body.to_domain()
    except ValueError as exc:
        raise request_schema_invalid(
            correlation_id=fallback_correlation_id, message=str(exc)
        ) from exc

    request_input_fingerprint = compute_input_fingerprint(domain_request)

    if idempotency_key is not None:
        try:
            replay = claim_idempotency_key(
                session,
                organization_id=caller.organization_id,
                idempotency_key=idempotency_key,
                endpoint=endpoint_path,
                request_input_fingerprint=request_input_fingerprint,
            )
        except IdempotencyConflict as exc:
            session.rollback()
            raise idempotency_key_conflict(correlation_id=fallback_correlation_id) from exc
        session.commit()
        if replay is not None:
            response.status_code = replay.response_status
            dto = ScheduleProposalResponseDTO.model_validate(replay.response_body_json)
            response.headers[CORRELATION_ID_HEADER] = str(dto.metadata.correlation_id)
            return dto

    command = ScheduleCommand(
        request=domain_request,
        correlation_id=CorrelationId(header_correlation_id) if header_correlation_id else None,
    )

    # docs/specs/proposal-history.md section 3.3: every travel fact the deterministic core
    # consumes passes through this recorder so the proposal's routing snapshot is exactly what
    # was used -- never re-fetched, never assumed. Fails closed before any scheduling work if
    # the provider cannot describe itself (decision D4).
    try:
        recorder = record_travel(provider)
    except TravelProviderUnidentifiedError as exc:
        error = travel_provider_unidentified(correlation_id=fallback_correlation_id)
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=fallback_correlation_id,
            event_type=f"schedule_{operation_verb}_failed",
            error_code=error.code,
        )
        raise error from exc

    try:
        result = service_fn(command, recorder)
    except ApplicationServiceError as exc:
        error = map_application_service_error(exc, correlation_id=str(exc.correlation_id))
        _best_effort_failure_audit(
            session,
            caller=caller,
            correlation_id=str(exc.correlation_id),
            event_type=f"schedule_{operation_verb}_failed",
            error_code=error.code,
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
            event_type=f"schedule_{operation_verb}_failed",
            error_code=error.code,
        )
        raise error from exc
    routing_snapshot_resolved_at = now_utc()

    proposal_id = uuid.uuid4()
    response_dto = schedule_proposal_response(
        proposal_id=proposal_id, proposal_version=1, kind=kind, result=result
    )
    try:
        upsert_scheduling_request(
            session,
            organization_id=caller.organization_id,
            input_fingerprint=result.metadata.input_fingerprint,
            request=domain_request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        insert_proposal(
            session,
            organization_id=caller.organization_id,
            proposal_id=proposal_id,
            kind=kind,
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
            objective_set=result.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version=_API_VERSION,
            correlation_id=str(result.metadata.correlation_id),
            canonical_schedule_json=schedule_result_to_canonical_json(result.schedule),
            canonical_explanation_json=explanation_to_canonical_json(result.explanation),
        )
        # Same transaction as the proposal (decision D6): if this write fails, the proposal
        # is rolled back too and the client gets PERSISTENCE_FAILED, never 201.
        insert_routing_snapshot(
            session,
            routing_snapshot_id=uuid.uuid4(),
            proposal_id=proposal_id,
            snapshot=routing_snapshot,
            resolved_at=routing_snapshot_resolved_at,
        )
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type=f"schedule_{operation_verb}_succeeded",
            correlation_id=str(result.metadata.correlation_id),
            api_version=_API_VERSION,
            outcome="success",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_id=proposal_id,
            proposal_version=1,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
        )
        if idempotency_key is not None:
            won = settle_idempotency_key(
                session,
                organization_id=caller.organization_id,
                idempotency_key=idempotency_key,
                endpoint=endpoint_path,
                response_status=201,
                response_body_json=response_dto.model_dump(mode="json"),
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
                session.commit()
                response.status_code = settled.response_status
                dto = ScheduleProposalResponseDTO.model_validate(settled.response_body_json)
                response.headers[CORRELATION_ID_HEADER] = str(dto.metadata.correlation_id)
                return dto
        session.commit()
    except Exception as exc:
        session.rollback()
        raise persistence_failed(correlation_id=str(result.metadata.correlation_id)) from exc

    response.status_code = 201
    response.headers[CORRELATION_ID_HEADER] = str(result.metadata.correlation_id)
    return response_dto


def _as_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _best_effort_failure_audit(
    session: Session,
    *,
    caller: CallerContext,
    correlation_id: str,
    event_type: str,
    error_code: str,
) -> None:
    """Failure-observation auditing is best-effort (docs/specs/scheduling-api.md section 11):
    if this write itself fails, the original application error must still reach the caller
    unchanged -- never turn a valid 422 into a misleading 500."""
    try:
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type=event_type,
            correlation_id=correlation_id,
            api_version=_API_VERSION,
            outcome="failure",
            error_code=error_code,
        )
        session.commit()
    except Exception:
        session.rollback()


@router.post(
    "/generate",
    status_code=201,
    operation_id="generateScheduleV1",
    responses=_GENERATE_SIMULATE_RESPONSES,
)
def generate_schedule_endpoint(
    body: SchedulingRequestDTO,
    response: Response,
    session: Session = Depends(get_db_session),
    provider: TravelTimeProvider = Depends(get_travel_time_provider),
    caller: CallerContext = Depends(get_caller_context),
    header_correlation_id: str | None = Depends(resolve_service_correlation_id),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ScheduleProposalResponseDTO:
    return _service_call(
        kind="generated",
        operation_verb="generate",
        endpoint_path="/v1/schedules/generate",
        body=body,
        session=session,
        provider=provider,
        caller=caller,
        header_correlation_id=header_correlation_id,
        idempotency_key=idempotency_key,
        service_fn=generate_schedule,
        response=response,
    )


@router.post(
    "/simulate",
    status_code=201,
    operation_id="simulateScheduleV1",
    responses=_GENERATE_SIMULATE_RESPONSES,
)
def simulate_schedule_endpoint(
    body: SchedulingRequestDTO,
    response: Response,
    session: Session = Depends(get_db_session),
    provider: TravelTimeProvider = Depends(get_travel_time_provider),
    caller: CallerContext = Depends(get_caller_context),
    header_correlation_id: str | None = Depends(resolve_service_correlation_id),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ScheduleProposalResponseDTO:
    return _service_call(
        kind="simulated",
        operation_verb="simulate",
        endpoint_path="/v1/schedules/simulate",
        body=body,
        session=session,
        provider=provider,
        caller=caller,
        header_correlation_id=header_correlation_id,
        idempotency_key=idempotency_key,
        service_fn=simulate_schedule,
        response=response,
    )


@router.post(
    "/compare", status_code=200, operation_id="compareSchedulesV1", responses=_COMPARE_RESPONSES
)
def compare_schedules_endpoint(
    body: CompareRequestDTO,
    response: Response,
    session: Session = Depends(get_db_session),
    caller: CallerContext = Depends(get_caller_context),
    request_correlation_id: str = Depends(resolve_request_correlation_id),
) -> ProposalComparisonResponseDTO:
    # Both comparison inputs must belong to the caller's organization; a foreign proposal is
    # reported exactly like a nonexistent one (docs/specs/access-control.md section 8).
    baseline_row = get_proposal(
        session, organization_id=caller.organization_id, proposal_id=body.baseline_proposal_id
    )
    if baseline_row is None:
        raise proposal_not_found(
            correlation_id=request_correlation_id, proposal_id=str(body.baseline_proposal_id)
        )
    candidate_row = get_proposal(
        session, organization_id=caller.organization_id, proposal_id=body.candidate_proposal_id
    )
    if candidate_row is None:
        raise proposal_not_found(
            correlation_id=request_correlation_id, proposal_id=str(body.candidate_proposal_id)
        )

    # D1's trust boundary: both comparison inputs are reconstructed from the server's own
    # canonical storage, never from a client-submitted SchedulingResult/SchedulingExplanation.
    baseline = proposal_row_to_domain_result(
        kind=baseline_row.kind,
        correlation_id=baseline_row.correlation_id,
        generated_at=baseline_row.created_at,
        objective_set=baseline_row.objective_set,
        input_fingerprint=baseline_row.input_fingerprint,
        proposal_fingerprint=baseline_row.proposal_fingerprint,
        canonical_schedule_json=_as_json_dict(baseline_row.canonical_schedule_json),
        canonical_explanation_json=_as_json_dict(baseline_row.canonical_explanation_json),
    )
    candidate = proposal_row_to_domain_result(
        kind=candidate_row.kind,
        correlation_id=candidate_row.correlation_id,
        generated_at=candidate_row.created_at,
        objective_set=candidate_row.objective_set,
        input_fingerprint=candidate_row.input_fingerprint,
        proposal_fingerprint=candidate_row.proposal_fingerprint,
        canonical_schedule_json=_as_json_dict(candidate_row.canonical_schedule_json),
        canonical_explanation_json=_as_json_dict(candidate_row.canonical_explanation_json),
    )

    try:
        comparison = compare_proposals(baseline, candidate)
    except ApplicationServiceError as exc:
        raise map_application_service_error(exc, correlation_id=request_correlation_id) from exc

    try:
        insert_audit_event(
            session,
            organization_id=caller.organization_id,
            actor_id=caller.actor_id,
            event_type="schedule_compare_succeeded",
            correlation_id=request_correlation_id,
            api_version=_API_VERSION,
            outcome="success",
            proposal_id=None,
        )
        session.commit()
    except Exception as exc:
        session.rollback()
        raise persistence_failed(correlation_id=request_correlation_id) from exc

    response.headers[CORRELATION_ID_HEADER] = request_correlation_id
    return comparison_response(comparison)
