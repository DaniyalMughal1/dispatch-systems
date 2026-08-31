"""Typed application-service error hierarchy (docs/specs/application-services.md section 11).

Every error carries correlation_id so a caller can correlate any failure back to its
originating call -- the one field the approved error model requires on every application-level
error. No raw vendor/HTTP internals are ever exposed here -- every error wraps only
already-typed domain/application data.

input_fingerprint is deliberately NOT carried on error types: the approved 8-step gate orders
fingerprint computation last (after explanations succeed), so an error raised at any earlier
step has no natural fingerprint to attach without computing one out of order. Keeping errors to
correlation_id only avoids that ambiguity; fingerprints appear exclusively on successful
ScheduleMetadata.
"""

from dispatch_api.explanations import ExplanationInternalError
from dispatch_api.independent_validator import ValidationViolation
from dispatch_api.optimizer import OptimizerInternalError
from dispatch_api.validation import InputValidationError

from .approval_types import ApprovalMismatchCode
from .types import CorrelationId


class ApplicationServiceError(Exception):
    """Base class for every typed application-service error. Never raised directly."""

    def __init__(self, message: str, *, correlation_id: CorrelationId) -> None:
        self.correlation_id = correlation_id
        super().__init__(message)


class InvalidScheduleCommandError(ApplicationServiceError):
    """command.request failed IV1-IV9 input validation, or command.correlation_id was
    supplied but blank/whitespace-only. `errors` is populated only for the IV1-IV9 case
    (empty for the correlation-id case) -- the real structured IV codes, never flattened into
    one message."""

    def __init__(
        self,
        *,
        correlation_id: CorrelationId,
        message: str,
        errors: tuple[InputValidationError, ...] = (),
    ) -> None:
        self.errors = errors
        super().__init__(message, correlation_id=correlation_id)


class ScheduleGenerationFailedError(ApplicationServiceError):
    """optimizer.schedule() raised OptimizerInternalError -- a solver/modeling bug, never a
    legitimate scheduling infeasibility (which is SchedulingException data, not an
    exception)."""

    def __init__(self, *, correlation_id: CorrelationId, cause: OptimizerInternalError) -> None:
        self.cause = cause
        super().__init__(str(cause), correlation_id=correlation_id)


class ScheduleValidationFailedError(ApplicationServiceError):
    """independent_validator found the produced schedule invalid -- the fail-loud gate
    (docs/specs/application-services.md section 6) tripped. Carries the real, typed,
    machine-readable violations -- never a flattened message."""

    def __init__(
        self, *, correlation_id: CorrelationId, violations: tuple[ValidationViolation, ...]
    ) -> None:
        self.violations = violations
        super().__init__(
            f"schedule failed independent validation ({len(violations)} violation(s))",
            correlation_id=correlation_id,
        )


class ExplanationGenerationFailedError(ApplicationServiceError):
    """explanations.explain_result() raised ExplanationInternalError -- reached only after
    successful validation."""

    def __init__(self, *, correlation_id: CorrelationId, cause: ExplanationInternalError) -> None:
        self.cause = cause
        super().__init__(str(cause), correlation_id=correlation_id)


class InvalidProposalForComparisonError(ApplicationServiceError):
    """Raised by compare_proposals() when either input's retained validation.valid is False.
    Should be structurally unreachable through normal typed usage -- GenerateScheduleResult/
    SimulationResult can only be constructed after passing independent validation -- so this is
    defensive insurance against a manually-constructed malformed object, never a re-run of
    independent_validator.validate_schedule (docs/specs/simulation-comparison.md section 4)."""

    def __init__(self, *, correlation_id: CorrelationId, which: str) -> None:
        self.which = which
        super().__init__(
            f"{which} proposal has validation.valid=False and cannot be compared",
            correlation_id=correlation_id,
        )


class ApprovalPreconditionError(ApplicationServiceError):
    """Raised by dispatch_api.services.approval when the caller's stated expectations
    (approve_proposal) or an existing approval (require_exact_proposal_approval) did not
    exactly match the canonical proposal/input identity. Never a database or optimizer failure.
    Accumulates every mismatch found in `reasons` -- not just the first
    (docs/specs/approval-workflow.md section 5)."""

    def __init__(
        self,
        *,
        correlation_id: CorrelationId,
        reasons: tuple[ApprovalMismatchCode, ...],
    ) -> None:
        self.reasons = reasons
        super().__init__(
            f"approval precondition failed ({len(reasons)} reason(s))",
            correlation_id=correlation_id,
        )


class UnexpectedApplicationServiceError(ApplicationServiceError):
    """Boundary catch-all for a truly unanticipated exception from any pipeline step -- never
    used to hide a known, typed failure above; only wraps something genuinely unexpected, and
    always preserves the original exception as `cause`. Exists so a future HTTP/API layer has
    exactly one exception type it must always be prepared to catch, never a raw, unclassified
    exception leaking through."""

    def __init__(self, *, correlation_id: CorrelationId, cause: Exception) -> None:
        self.cause = cause
        super().__init__(
            f"unexpected application-service failure: {cause}", correlation_id=correlation_id
        )
