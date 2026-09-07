"""Application-service capability for binding explicit human approval to one exact, immutable,
already-computed proposal (docs/specs/approval-workflow.md).

**Exact proposal approval vs. operational readiness -- read this before calling anything here.**
Every function in this module proves ONLY that a human explicitly approved one exact,
already-computed proposal (claim "A" in the approved spec). NONE of them prove, or may be treated
as proving, that it is currently safe/authorized to execute that proposal (claim "B") -- that
would additionally require verifying external routing/data freshness, which nothing in this
codebase persists or checks yet (docs/specs/approval-workflow.md section 2's routing-data gap). A
future execution/export/write-back capability MUST call require_exact_proposal_approval() AND its
own freshness/snapshot gate -- never this module's result alone.

Pure: no I/O, no database session, no scheduling/optimizer call, no LLM. Mirrors
dispatch_api.services.comparison's own pure, side-effect-free, independent-of-other-services
shape.
"""

import uuid
from datetime import datetime

from .approval_types import ApprovalFact, ApprovalId, ApprovalMismatchCode, ProposalApprovalCheck
from .errors import ApprovalPreconditionError
from .types import CorrelationId


def approve_proposal(
    *,
    approval_id: ApprovalId,
    proposal_id: uuid.UUID,
    proposal_version: int,
    canonical_proposal_fingerprint: str,
    canonical_input_fingerprint: str,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
    correlation_id: CorrelationId,
    note: str | None,
    approved_at: datetime,
    actor_id: str | None = None,
) -> ApprovalFact:
    """Pure: no I/O, no scheduling/optimizer call, never recomputes or re-derives the proposal.
    The caller (the HTTP router) has already loaded the canonical proposal identity through the
    repository/application boundary; this function only enforces that the caller's STATED
    expectations exactly match it, then constructs a new, not-yet-persisted ApprovalFact.

    `actor_id` is the authenticated caller's actor label (docs/specs/access-control.md section
    11) -- the additive extension docs/specs/approval-workflow.md section 4 anticipated. It is
    recorded, never fabricated: None only when no authenticated caller exists (pure unit tests).

    Raises ApprovalPreconditionError, accumulating every mismatch found (not just the first), if
    either expected fingerprint does not match the canonical one.
    """
    reasons = _mismatches(
        canonical_proposal_fingerprint=canonical_proposal_fingerprint,
        canonical_input_fingerprint=canonical_input_fingerprint,
        expected_proposal_fingerprint=expected_proposal_fingerprint,
        expected_input_fingerprint=expected_input_fingerprint,
    )
    if reasons:
        raise ApprovalPreconditionError(correlation_id=correlation_id, reasons=reasons)

    return ApprovalFact(
        approval_id=approval_id,
        proposal_id=proposal_id,
        proposal_version=proposal_version,
        proposal_fingerprint=canonical_proposal_fingerprint,
        input_fingerprint=canonical_input_fingerprint,
        approved_at=approved_at,
        correlation_id=correlation_id,
        actor_id=actor_id,
        note=note,
    )


def check_proposal_approval(
    approval: ApprovalFact | None,
    *,
    proposal_id: uuid.UUID,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
) -> ProposalApprovalCheck:
    """Pure, non-raising -- mirrors validate_schedule()'s established contract. Proves ONLY that
    an approval exists and exactly matches the stated proposal/input identity. Proves NOTHING
    about operational/execution readiness or routing-data freshness -- see this module's own
    docstring. A future execution/write-back caller MUST additionally check its own
    freshness/snapshot gate; this function's result alone must never be treated as sufficient
    authorization for a consequential action.
    """
    if approval is None or approval.proposal_id != proposal_id:
        return ProposalApprovalCheck(
            valid=False, approval=None, reasons=(ApprovalMismatchCode.NO_APPROVAL_EXISTS,)
        )

    reasons = _mismatches(
        canonical_proposal_fingerprint=approval.proposal_fingerprint,
        canonical_input_fingerprint=approval.input_fingerprint,
        expected_proposal_fingerprint=expected_proposal_fingerprint,
        expected_input_fingerprint=expected_input_fingerprint,
    )
    if reasons:
        return ProposalApprovalCheck(valid=False, approval=None, reasons=reasons)
    return ProposalApprovalCheck(valid=True, approval=approval, reasons=())


def require_exact_proposal_approval(
    approval: ApprovalFact | None,
    *,
    proposal_id: uuid.UUID,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
    correlation_id: CorrelationId,
) -> ApprovalFact:
    """Fail-loud wrapper -- mirrors validate_schedule_or_raise(). Raises
    ApprovalPreconditionError if check_proposal_approval(...) is invalid; otherwise returns the
    ApprovalFact.

    Same claim-scope as check_proposal_approval: proves only that a human explicitly approved
    this exact proposal. Does NOT prove operational/execution readiness -- a future caller must
    additionally check its own freshness/snapshot gate before treating this as authorization for
    a consequential action.
    """
    result = check_proposal_approval(
        approval,
        proposal_id=proposal_id,
        expected_proposal_fingerprint=expected_proposal_fingerprint,
        expected_input_fingerprint=expected_input_fingerprint,
    )
    if not result.valid:
        raise ApprovalPreconditionError(correlation_id=correlation_id, reasons=result.reasons)
    assert result.approval is not None
    return result.approval


def _mismatches(
    *,
    canonical_proposal_fingerprint: str,
    canonical_input_fingerprint: str,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
) -> tuple[ApprovalMismatchCode, ...]:
    reasons: list[ApprovalMismatchCode] = []
    if expected_proposal_fingerprint != canonical_proposal_fingerprint:
        reasons.append(ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH)
    if expected_input_fingerprint != canonical_input_fingerprint:
        reasons.append(ApprovalMismatchCode.INPUT_FINGERPRINT_MISMATCH)
    return tuple(reasons)
