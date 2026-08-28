"""Response DTOs for POST /v1/schedules/generate and /simulate, plus the canonical-JSON <->
domain-object mapping used by persistence and by /compare's trust boundary
(docs/specs/scheduling-api.md sections 3, 7, 13).

from_domain()/canonicalize() direction: producing the exact JSON stored in `proposals.
canonical_schedule_json`/`canonical_explanation_json` reuses dispatch_api.services.canonical
directly -- one canonical serialization definition, not a second hand-written one.

to-domain direction (schedule_result_from_json/explanation_from_json): reconstructs real
dispatch_api.models/explanations dataclasses from that same canonical JSON. This is what /compare
feeds into dispatch_api.services.compare_proposals() -- always built from the server's own
canonical storage, never from a client-submitted payload (D1's trust boundary).
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from dispatch_api.explanations import (
    AssignmentExplanation,
    ExceptionExplanation,
    ScheduledFactCode,
    ScheduledTripFact,
    SchedulingExplanation,
    UnscheduledReasonCode,
    UnscheduledTripReason,
)
from dispatch_api.independent_validator import ValidationResult
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    DriverId,
    SchedulingException,
    SchedulingResult,
    TripId,
    VehicleId,
)
from dispatch_api.services.canonical import canonicalize
from dispatch_api.services.types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleMetadata,
    SimulationResult,
)

# --- to-domain: canonical JSON -> real dataclasses (used by /compare's trust boundary) ---------


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _constraint_violation_from_json(
    payload: dict[str, object] | None,
) -> ConstraintViolation | None:
    if payload is None:
        return None
    driver_id = payload.get("candidate_driver_id")
    vehicle_id = payload.get("candidate_vehicle_id")
    return ConstraintViolation(
        constraint_type=ConstraintType(payload["constraint_type"]),
        trip_id=TripId(str(payload["trip_id"])),
        message=str(payload["message"]),
        candidate_driver_id=DriverId(str(driver_id)) if driver_id is not None else None,
        candidate_vehicle_id=VehicleId(str(vehicle_id)) if vehicle_id is not None else None,
    )


def _assignment_from_json(payload: dict[str, object]) -> Assignment:
    return Assignment(
        trip_id=TripId(str(payload["trip_id"])),
        driver_id=DriverId(str(payload["driver_id"])),
        vehicle_id=VehicleId(str(payload["vehicle_id"])),
        scheduled_pickup_time=_parse_datetime(str(payload["scheduled_pickup_time"])),
        scheduled_dropoff_time=_parse_datetime(str(payload["scheduled_dropoff_time"])),
    )


def _exception_from_json(payload: dict[str, object]) -> SchedulingException:
    violations = payload["violated_constraints"]
    assert isinstance(violations, list)
    return SchedulingException(
        trip_id=TripId(str(payload["trip_id"])),
        violated_constraints=[
            v
            for v in (_constraint_violation_from_json(item) for item in violations)
            if v is not None
        ],
    )


def schedule_result_from_json(payload: dict[str, object]) -> SchedulingResult:
    assignments = payload["assignments"]
    exceptions = payload["exceptions"]
    assert isinstance(assignments, list) and isinstance(exceptions, list)
    return SchedulingResult(
        operating_day=date.fromisoformat(str(payload["operating_day"])),
        assignments=[_assignment_from_json(a) for a in assignments],
        exceptions=[_exception_from_json(e) for e in exceptions],
    )


def _scheduled_trip_fact_from_json(payload: dict[str, object]) -> ScheduledTripFact:
    driver_id = payload.get("candidate_driver_id")
    vehicle_id = payload.get("candidate_vehicle_id")
    lateness = payload.get("lateness_seconds")
    assert lateness is None or isinstance(lateness, int)
    return ScheduledTripFact(
        code=ScheduledFactCode(payload["code"]),
        trip_id=TripId(str(payload["trip_id"])),
        candidate_driver_id=DriverId(str(driver_id)) if driver_id is not None else None,
        candidate_vehicle_id=VehicleId(str(vehicle_id)) if vehicle_id is not None else None,
        lateness_seconds=lateness,
    )


def _assignment_explanation_from_json(payload: dict[str, object]) -> AssignmentExplanation:
    facts = payload["facts"]
    assert isinstance(facts, list)
    return AssignmentExplanation(
        trip_id=TripId(str(payload["trip_id"])),
        facts=[_scheduled_trip_fact_from_json(f) for f in facts],
    )


def _unscheduled_trip_reason_from_json(payload: dict[str, object]) -> UnscheduledTripReason:
    driver_id = payload.get("candidate_driver_id")
    vehicle_id = payload.get("candidate_vehicle_id")
    source_violation = payload.get("source_violation")
    assert source_violation is None or isinstance(source_violation, dict)
    return UnscheduledTripReason(
        code=UnscheduledReasonCode(payload["code"]),
        trip_id=TripId(str(payload["trip_id"])),
        candidate_driver_id=DriverId(str(driver_id)) if driver_id is not None else None,
        candidate_vehicle_id=VehicleId(str(vehicle_id)) if vehicle_id is not None else None,
        source_violation=_constraint_violation_from_json(source_violation),
    )


def _exception_explanation_from_json(payload: dict[str, object]) -> ExceptionExplanation:
    reasons = payload["reasons"]
    assert isinstance(reasons, list)
    return ExceptionExplanation(
        trip_id=TripId(str(payload["trip_id"])),
        reasons=[_unscheduled_trip_reason_from_json(r) for r in reasons],
    )


def explanation_from_json(payload: dict[str, object]) -> SchedulingExplanation:
    assignment_explanations = payload["assignment_explanations"]
    exception_explanations = payload["exception_explanations"]
    assert isinstance(assignment_explanations, list) and isinstance(exception_explanations, list)
    return SchedulingExplanation(
        operating_day=date.fromisoformat(str(payload["operating_day"])),
        assignment_explanations=[
            _assignment_explanation_from_json(a) for a in assignment_explanations
        ],
        exception_explanations=[
            _exception_explanation_from_json(e) for e in exception_explanations
        ],
    )


def proposal_row_to_domain_result(
    *,
    kind: str,
    correlation_id: str,
    generated_at: datetime,
    objective_set: str,
    input_fingerprint: str,
    proposal_fingerprint: str,
    canonical_schedule_json: dict[str, object],
    canonical_explanation_json: dict[str, object],
) -> GenerateScheduleResult | SimulationResult:
    """Reconstructs a trusted GenerateScheduleResult/SimulationResult from a persisted
    ProposalRow's own canonical columns -- never from client input (D1)."""
    metadata = ScheduleMetadata(
        correlation_id=CorrelationId(correlation_id),
        generated_at=generated_at,
        objective_set=objective_set,
        input_fingerprint=input_fingerprint,
        proposal_fingerprint=proposal_fingerprint,
    )
    schedule = schedule_result_from_json(canonical_schedule_json)
    explanation = explanation_from_json(canonical_explanation_json)
    validation = ValidationResult(valid=True, violations=())
    if kind == "generated":
        return GenerateScheduleResult(
            metadata=metadata, schedule=schedule, validation=validation, explanation=explanation
        )
    return SimulationResult(
        metadata=metadata, schedule=schedule, validation=validation, explanation=explanation
    )


# --- from-domain: real dataclasses -> canonical JSON (persisted verbatim) ----------------------


def schedule_result_to_canonical_json(schedule: SchedulingResult) -> dict[str, object]:
    payload = canonicalize(schedule)
    assert isinstance(payload, dict)
    return payload


def explanation_to_canonical_json(explanation: SchedulingExplanation) -> dict[str, object]:
    payload = canonicalize(explanation)
    assert isinstance(payload, dict)
    return payload


def request_to_canonical_json(request: object) -> dict[str, object]:
    payload = canonicalize(request)
    assert isinstance(payload, dict)
    return payload


# --- HTTP response DTOs --------------------------------------------------------------------


class ScheduleMetadataDTO(BaseModel):
    correlation_id: str
    generated_at: datetime
    objective_set: str
    input_fingerprint: str
    proposal_fingerprint: str


class AssignmentDTO(BaseModel):
    trip_id: str
    driver_id: str
    vehicle_id: str
    scheduled_pickup_time: datetime
    scheduled_dropoff_time: datetime


class ConstraintViolationDTO(BaseModel):
    constraint_type: str
    trip_id: str
    message: str
    candidate_driver_id: str | None
    candidate_vehicle_id: str | None


class SchedulingExceptionDTO(BaseModel):
    trip_id: str
    violated_constraints: list[ConstraintViolationDTO]


class SchedulingResultDTO(BaseModel):
    operating_day: date
    assignments: list[AssignmentDTO]
    exceptions: list[SchedulingExceptionDTO]


class ScheduledTripFactDTO(BaseModel):
    code: str
    trip_id: str
    candidate_driver_id: str | None
    candidate_vehicle_id: str | None
    lateness_seconds: int | None


class AssignmentExplanationDTO(BaseModel):
    trip_id: str
    facts: list[ScheduledTripFactDTO]


class UnscheduledTripReasonDTO(BaseModel):
    code: str
    trip_id: str
    candidate_driver_id: str | None
    candidate_vehicle_id: str | None
    source_violation: ConstraintViolationDTO | None


class ExceptionExplanationDTO(BaseModel):
    trip_id: str
    reasons: list[UnscheduledTripReasonDTO]


class SchedulingExplanationDTO(BaseModel):
    operating_day: date
    assignment_explanations: list[AssignmentExplanationDTO]
    exception_explanations: list[ExceptionExplanationDTO]


class ScheduleProposalResponseDTO(BaseModel):
    proposal_id: uuid.UUID
    proposal_version: int
    kind: Literal["generated", "simulated"]
    metadata: ScheduleMetadataDTO
    schedule: SchedulingResultDTO
    explanation: SchedulingExplanationDTO


def assignment_dto(a: Assignment) -> AssignmentDTO:
    return AssignmentDTO(
        trip_id=str(a.trip_id),
        driver_id=str(a.driver_id),
        vehicle_id=str(a.vehicle_id),
        scheduled_pickup_time=a.scheduled_pickup_time,
        scheduled_dropoff_time=a.scheduled_dropoff_time,
    )


def _constraint_violation_dto(v: ConstraintViolation) -> ConstraintViolationDTO:
    return ConstraintViolationDTO(
        constraint_type=v.constraint_type.value,
        trip_id=str(v.trip_id),
        message=v.message,
        candidate_driver_id=str(v.candidate_driver_id)
        if v.candidate_driver_id is not None
        else None,
        candidate_vehicle_id=str(v.candidate_vehicle_id)
        if v.candidate_vehicle_id is not None
        else None,
    )


def schedule_result_dto(schedule: SchedulingResult) -> SchedulingResultDTO:
    return SchedulingResultDTO(
        operating_day=schedule.operating_day,
        assignments=[assignment_dto(a) for a in schedule.assignments],
        exceptions=[
            SchedulingExceptionDTO(
                trip_id=str(e.trip_id),
                violated_constraints=[_constraint_violation_dto(v) for v in e.violated_constraints],
            )
            for e in schedule.exceptions
        ],
    )


def explanation_dto(explanation: SchedulingExplanation) -> SchedulingExplanationDTO:
    return SchedulingExplanationDTO(
        operating_day=explanation.operating_day,
        assignment_explanations=[
            AssignmentExplanationDTO(
                trip_id=str(a.trip_id),
                facts=[
                    ScheduledTripFactDTO(
                        code=f.code.value,
                        trip_id=str(f.trip_id),
                        candidate_driver_id=(
                            str(f.candidate_driver_id)
                            if f.candidate_driver_id is not None
                            else None
                        ),
                        candidate_vehicle_id=(
                            str(f.candidate_vehicle_id)
                            if f.candidate_vehicle_id is not None
                            else None
                        ),
                        lateness_seconds=f.lateness_seconds,
                    )
                    for f in a.facts
                ],
            )
            for a in explanation.assignment_explanations
        ],
        exception_explanations=[
            ExceptionExplanationDTO(
                trip_id=str(e.trip_id),
                reasons=[
                    UnscheduledTripReasonDTO(
                        code=r.code.value,
                        trip_id=str(r.trip_id),
                        candidate_driver_id=(
                            str(r.candidate_driver_id)
                            if r.candidate_driver_id is not None
                            else None
                        ),
                        candidate_vehicle_id=(
                            str(r.candidate_vehicle_id)
                            if r.candidate_vehicle_id is not None
                            else None
                        ),
                        source_violation=(
                            _constraint_violation_dto(r.source_violation)
                            if r.source_violation is not None
                            else None
                        ),
                    )
                    for r in e.reasons
                ],
            )
            for e in explanation.exception_explanations
        ],
    )


def schedule_proposal_response(
    *,
    proposal_id: uuid.UUID,
    proposal_version: int,
    kind: Literal["generated", "simulated"],
    result: GenerateScheduleResult | SimulationResult,
) -> ScheduleProposalResponseDTO:
    return ScheduleProposalResponseDTO(
        proposal_id=proposal_id,
        proposal_version=proposal_version,
        kind=kind,
        metadata=ScheduleMetadataDTO(
            correlation_id=str(result.metadata.correlation_id),
            generated_at=result.metadata.generated_at,
            objective_set=result.metadata.objective_set,
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
        ),
        schedule=schedule_result_dto(result.schedule),
        explanation=explanation_dto(result.explanation),
    )
