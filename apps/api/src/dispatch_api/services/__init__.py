"""Typed application-service orchestration layer (docs/specs/application-services.md).

The one supported product-facing entry point for consequential scheduling workflows. Future
HTTP/API, CLI, vendor-connector, and agent/tool-adapter callers should call
generate_schedule()/simulate_schedule() here rather than dispatch_api.optimizer.schedule()
directly -- see the spec's section 12 for the exact policy and its test-suite exemptions.
"""

from .errors import (
    ApplicationServiceError,
    ExplanationGenerationFailedError,
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
    UnexpectedApplicationServiceError,
)
from .fingerprint import (
    FINGERPRINT_SCHEMA_VERSION,
    OBJECTIVE_SET_IDENTIFIER,
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from .scheduling import generate_schedule, simulate_schedule
from .types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    ScheduleMetadata,
    SimulationResult,
)

__all__ = [
    "FINGERPRINT_SCHEMA_VERSION",
    "OBJECTIVE_SET_IDENTIFIER",
    "ApplicationServiceError",
    "CorrelationId",
    "ExplanationGenerationFailedError",
    "GenerateScheduleResult",
    "InvalidScheduleCommandError",
    "ScheduleCommand",
    "ScheduleGenerationFailedError",
    "ScheduleMetadata",
    "ScheduleValidationFailedError",
    "SimulationResult",
    "UnexpectedApplicationServiceError",
    "compute_input_fingerprint",
    "compute_proposal_fingerprint",
    "generate_schedule",
    "simulate_schedule",
]
