"""Stable HTTP error envelope + typed-exception mapping (docs/specs/scheduling-api.md section 4).

Never leaks a stack trace, SQL statement, httpx/Google internal, credential, or raw
str(exc)/repr(exc) of an untyped exception -- every mapped case below wraps only already-typed,
safe data.
"""

from pydantic import BaseModel

from dispatch_api.services.errors import (
    ExplanationGenerationFailedError,
    InvalidProposalForComparisonError,
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
)


class ErrorDetailDTO(BaseModel):
    code: str
    message: str
    correlation_id: str
    details: dict[str, object] | None = None


class ErrorResponseDTO(BaseModel):
    error: ErrorDetailDTO


class ApiError(Exception):
    """Raised by controller/persistence code for an HTTP-layer-only failure (not one of the
    six dispatch_api.services.errors types). Carries everything needed to build the response.

    `details` is optional, already-typed structured data only -- never a raw exception repr.
    Every pre-existing caller omits it (unchanged behavior); the manual-overrides endpoint is
    the first to populate it (docs/specs/manual-overrides.md section 16).
    """

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        correlation_id: str,
        details: dict[str, object] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.correlation_id = correlation_id
        self.details = details
        super().__init__(message)


def unauthenticated(*, correlation_id: str) -> ApiError:
    """docs/specs/access-control.md section 4: one envelope for every authentication failure
    (missing header, wrong scheme, empty/unknown/disabled token) so nothing reveals whether a
    token or organization exists. Never includes the presented token or any lookup detail."""
    return ApiError(
        status_code=401,
        code="UNAUTHENTICATED",
        message="authentication required",
        correlation_id=correlation_id,
    )


def request_schema_invalid(*, correlation_id: str, message: str) -> ApiError:
    return ApiError(
        status_code=422,
        code="REQUEST_SCHEMA_INVALID",
        message=message,
        correlation_id=correlation_id,
    )


def proposal_not_found(*, correlation_id: str, proposal_id: str) -> ApiError:
    return ApiError(
        status_code=404,
        code="PROPOSAL_NOT_FOUND",
        message=f"proposal {proposal_id} was not found",
        correlation_id=correlation_id,
    )


def idempotency_key_conflict(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=409,
        code="IDEMPOTENCY_KEY_CONFLICT",
        message="Idempotency-Key was reused with a materially different request",
        correlation_id=correlation_id,
    )


def request_too_large(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=413,
        code="REQUEST_TOO_LARGE",
        message="request body exceeds the 5MB limit",
        correlation_id=correlation_id,
    )


def baseline_proposal_not_found(*, correlation_id: str, proposal_id: str) -> ApiError:
    return ApiError(
        status_code=404,
        code="BASELINE_PROPOSAL_NOT_FOUND",
        message=f"baseline proposal {proposal_id} was not found",
        correlation_id=correlation_id,
    )


def baseline_proposal_mismatch(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=409,
        code="BASELINE_PROPOSAL_MISMATCH",
        message=(
            "baseline_proposal_fingerprint does not match the current state of the proposal; "
            "reload and retry"
        ),
        correlation_id=correlation_id,
    )


def override_target_not_found(*, correlation_id: str, details: dict[str, object]) -> ApiError:
    return ApiError(
        status_code=422,
        code="OVERRIDE_TARGET_NOT_FOUND",
        message="one or more override targets do not exist in the baseline request",
        correlation_id=correlation_id,
        details=details,
    )


def override_invalid(*, correlation_id: str, details: dict[str, object]) -> ApiError:
    return ApiError(
        status_code=422,
        code="OVERRIDE_INVALID",
        message="the override command is structurally invalid",
        correlation_id=correlation_id,
        details=details,
    )


def override_unsupported(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=422,
        code="OVERRIDE_UNSUPPORTED",
        message="the requested override type is not supported",
        correlation_id=correlation_id,
    )


def derived_schedule_command_invalid(
    *, correlation_id: str, details: dict[str, object]
) -> ApiError:
    return ApiError(
        status_code=422,
        code="DERIVED_SCHEDULE_COMMAND_INVALID",
        message="the derived scheduling request failed input validation",
        correlation_id=correlation_id,
        details=details,
    )


def proposal_fingerprint_mismatch(*, correlation_id: str, details: dict[str, object]) -> ApiError:
    return ApiError(
        status_code=409,
        code="PROPOSAL_FINGERPRINT_MISMATCH",
        message="expected_proposal_fingerprint does not match the current state of the proposal",
        correlation_id=correlation_id,
        details=details,
    )


def input_fingerprint_mismatch(*, correlation_id: str, details: dict[str, object]) -> ApiError:
    return ApiError(
        status_code=409,
        code="INPUT_FINGERPRINT_MISMATCH",
        message="expected_input_fingerprint does not match the proposal's actual input",
        correlation_id=correlation_id,
        details=details,
    )


def proposal_already_approved(*, correlation_id: str, details: dict[str, object]) -> ApiError:
    return ApiError(
        status_code=409,
        code="PROPOSAL_ALREADY_APPROVED",
        message="this proposal already has an approval",
        correlation_id=correlation_id,
        details=details,
    )


def idempotency_key_required(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=422,
        code="IDEMPOTENCY_KEY_REQUIRED",
        message="the Idempotency-Key header is required for this endpoint",
        correlation_id=correlation_id,
    )


def approval_persistence_failed(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="APPROVAL_PERSISTENCE_FAILED",
        message="the approval succeeded but its durable record could not be committed",
        correlation_id=correlation_id,
    )


def proposal_not_approved(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=409,
        code="PROPOSAL_NOT_APPROVED",
        message="this proposal has not been approved -- exact approval is required before export",
        correlation_id=correlation_id,
    )


def export_invalid_approval_state(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="EXPORT_INVALID_APPROVAL_STATE",
        message="the persisted approval did not match the persisted proposal's own identity",
        correlation_id=correlation_id,
    )


def export_generation_failed(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="EXPORT_GENERATION_FAILED",
        message="the export bundle could not be built",
        correlation_id=correlation_id,
    )


def export_persistence_failed(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="EXPORT_PERSISTENCE_FAILED",
        message="the export succeeded but its durable record could not be committed",
        correlation_id=correlation_id,
    )


def travel_provider_unidentified(*, correlation_id: str) -> ApiError:
    """docs/specs/proposal-history.md decision D4: the injected travel provider cannot describe
    itself, so no truthful routing snapshot can be recorded. Raised before any scheduling work;
    nothing is persisted."""
    return ApiError(
        status_code=500,
        code="TRAVEL_PROVIDER_UNIDENTIFIED",
        message=(
            "the configured travel provider does not report its identity; a proposal cannot be "
            "persisted without a truthful routing snapshot"
        ),
        correlation_id=correlation_id,
    )


def routing_snapshot_inconsistent(*, correlation_id: str) -> ApiError:
    """docs/specs/proposal-history.md section 3.3: the same leg was observed with conflicting
    outcomes during one generation, so no single snapshot reproduces what the core consumed.
    The computed result is discarded; nothing is persisted."""
    return ApiError(
        status_code=500,
        code="ROUTING_SNAPSHOT_INCONSISTENT",
        message=(
            "travel estimates were inconsistent during this generation; the proposal was "
            "discarded rather than persisted without a reproducible routing snapshot"
        ),
        correlation_id=correlation_id,
    )


def persistence_failed(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="PERSISTENCE_FAILED",
        message="the operation succeeded but its durable record could not be committed",
        correlation_id=correlation_id,
    )


def internal_error(*, correlation_id: str) -> ApiError:
    return ApiError(
        status_code=500,
        code="INTERNAL_ERROR",
        message="an unexpected error occurred",
        correlation_id=correlation_id,
    )


_INPUT_VALIDATION_ERROR_CODE = "SCHEDULE_COMMAND_INVALID"


def map_application_service_error(exc: Exception, *, correlation_id: str) -> ApiError:
    """Maps one of dispatch_api.services.errors' typed exceptions to a stable ApiError. Every
    `details` value here is already-typed domain data -- never a raw exception repr."""
    if isinstance(exc, InvalidScheduleCommandError):
        return ApiError(
            status_code=422,
            code=_INPUT_VALIDATION_ERROR_CODE,
            message="the request failed input validation",
            correlation_id=correlation_id,
        )
    if isinstance(exc, ScheduleGenerationFailedError):
        return ApiError(
            status_code=500,
            code="SCHEDULE_GENERATION_FAILED",
            message="schedule generation failed unexpectedly",
            correlation_id=correlation_id,
        )
    if isinstance(exc, ScheduleValidationFailedError):
        return ApiError(
            status_code=500,
            code="SCHEDULE_VALIDATION_FAILED",
            message="the generated schedule failed independent validation",
            correlation_id=correlation_id,
        )
    if isinstance(exc, ExplanationGenerationFailedError):
        return ApiError(
            status_code=500,
            code="EXPLANATION_GENERATION_FAILED",
            message="explanation generation failed unexpectedly",
            correlation_id=correlation_id,
        )
    if isinstance(exc, InvalidProposalForComparisonError):
        # Deliberately 500, not 409/422 -- reviewed (docs/specs/scheduling-api.md section 4):
        # only a canonically reloaded, already-persisted proposal ever reaches compare_proposals()
        # in this API, so validation.valid=False here can only mean corrupted persisted state, an
        # internal integrity defect, never a caller mistake.
        return ApiError(
            status_code=500,
            code="COMPARISON_INVALID_PROPOSAL_STATE",
            message="a persisted proposal failed the comparison validity check",
            correlation_id=correlation_id,
        )
    return internal_error(correlation_id=correlation_id)
