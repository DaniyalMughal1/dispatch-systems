"""Orchestration: generate_schedule() and simulate_schedule()
(docs/specs/application-services.md). Thin sequencing only -- HC1-HC13, SO1/SO2,
routing-vendor details, explanation generation, and persistence all stay exactly where they
already live; this module never re-implements or duplicates any of them.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from dispatch_api.explanations import (
    ExplanationInternalError,
    SchedulingExplanation,
    explain_result,
)
from dispatch_api.independent_validator import (
    ScheduleValidationError,
    ValidationResult,
    validate_schedule_or_raise,
)
from dispatch_api.models import SchedulingResult
from dispatch_api.optimizer import OptimizerInternalError, schedule
from dispatch_api.travel import TravelTimeProvider
from dispatch_api.validation import validate_scheduling_request

from .errors import (
    ApplicationServiceError,
    ExplanationGenerationFailedError,
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
    UnexpectedApplicationServiceError,
)
from .fingerprint import (
    OBJECTIVE_SET_IDENTIFIER,
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from .types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    ScheduleMetadata,
    SimulationResult,
)


@dataclass(frozen=True)
class _PipelineOutcome:
    metadata: ScheduleMetadata
    schedule: SchedulingResult
    validation: ValidationResult
    explanation: SchedulingExplanation


def generate_schedule(
    command: ScheduleCommand, travel_time_provider: TravelTimeProvider
) -> GenerateScheduleResult:
    """Generate a candidate operational proposal. See docs/specs/application-services.md
    section 4."""
    outcome = _run_pipeline(command, travel_time_provider)
    return GenerateScheduleResult(
        metadata=outcome.metadata,
        schedule=outcome.schedule,
        validation=outcome.validation,
        explanation=outcome.explanation,
    )


def simulate_schedule(
    command: ScheduleCommand, travel_time_provider: TravelTimeProvider
) -> SimulationResult:
    """Side-effect-free, repeatable simulation using the identical deterministic core as
    generate_schedule. See docs/specs/application-services.md section 5."""
    outcome = _run_pipeline(command, travel_time_provider)
    return SimulationResult(
        metadata=outcome.metadata,
        schedule=outcome.schedule,
        validation=outcome.validation,
        explanation=outcome.explanation,
    )


def _run_pipeline(
    command: ScheduleCommand, travel_time_provider: TravelTimeProvider
) -> _PipelineOutcome:
    correlation_id = _resolve_correlation_id(command.correlation_id)
    try:
        return _run_pipeline_steps(command, travel_time_provider, correlation_id)
    except ApplicationServiceError:
        raise
    except Exception as exc:
        raise UnexpectedApplicationServiceError(correlation_id=correlation_id, cause=exc) from exc


def _run_pipeline_steps(
    command: ScheduleCommand,
    travel_time_provider: TravelTimeProvider,
    correlation_id: CorrelationId,
) -> _PipelineOutcome:
    # Step 2: IV1-IV9 input validation -- before the optimizer ever runs.
    input_errors = validate_scheduling_request(command.request)
    if input_errors:
        raise InvalidScheduleCommandError(
            correlation_id=correlation_id,
            message=f"scheduling request failed input validation ({len(input_errors)} error(s))",
            errors=tuple(input_errors),
        )

    # Step 3: optimizer.
    try:
        result = schedule(command.request, travel_time_provider)
    except OptimizerInternalError as exc:
        raise ScheduleGenerationFailedError(correlation_id=correlation_id, cause=exc) from exc

    # Steps 4-5: independent-validation gate. Reaching the line after this call already
    # proves valid=True, violations=() -- validate_schedule_or_raise's own documented
    # contract -- so constructing that result locally is not a re-derivation of any business
    # logic, only knowledge of that contract, and avoids a second, redundant validation call.
    try:
        validate_schedule_or_raise(command.request, result, travel_time_provider)
    except ScheduleValidationError as exc:
        raise ScheduleValidationFailedError(
            correlation_id=correlation_id, violations=exc.violations
        ) from exc
    validation = ValidationResult(valid=True, violations=())

    # Step 6: explanations -- only reachable after the validation gate passes.
    try:
        explanation = explain_result(command.request, result, travel_time_provider)
    except ExplanationInternalError as exc:
        raise ExplanationGenerationFailedError(correlation_id=correlation_id, cause=exc) from exc

    # Step 7: metadata + fingerprints.
    generated_at = datetime.now(UTC)
    input_fingerprint = compute_input_fingerprint(command.request)
    proposal_fingerprint = compute_proposal_fingerprint(input_fingerprint, result)
    metadata = ScheduleMetadata(
        correlation_id=correlation_id,
        generated_at=generated_at,
        objective_set=OBJECTIVE_SET_IDENTIFIER,
        input_fingerprint=input_fingerprint,
        proposal_fingerprint=proposal_fingerprint,
    )

    # Step 8: return the private outcome for the public function to wrap.
    return _PipelineOutcome(
        metadata=metadata, schedule=result, validation=validation, explanation=explanation
    )


def _resolve_correlation_id(supplied: CorrelationId | None) -> CorrelationId:
    if supplied is None:
        return CorrelationId(str(uuid4()))
    if not supplied.strip():
        raise InvalidScheduleCommandError(
            correlation_id=supplied,
            message="correlation_id must not be blank or whitespace-only",
        )
    return supplied
