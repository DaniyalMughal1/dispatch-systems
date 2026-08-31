"""Pure unit tests for dispatch_api.services.approval -- no HTTP/DB
(docs/specs/approval-workflow.md section 15). Synthetic data only.
"""

import uuid
from datetime import UTC, datetime

import pytest

from dispatch_api.services.approval import (
    approve_proposal,
    check_proposal_approval,
    require_exact_proposal_approval,
)
from dispatch_api.services.approval_types import ApprovalFact, ApprovalId, ApprovalMismatchCode
from dispatch_api.services.errors import ApprovalPreconditionError
from dispatch_api.services.types import CorrelationId

_PROPOSAL_ID = uuid.uuid4()
_PROPOSAL_FINGERPRINT = "proposal-fp-abc"
_INPUT_FINGERPRINT = "input-fp-xyz"
_CORRELATION_ID = CorrelationId("corr-1")
_APPROVED_AT = datetime(2026, 8, 31, tzinfo=UTC)


def _fact(**overrides: object) -> ApprovalFact:
    defaults: dict[str, object] = dict(
        approval_id=ApprovalId(uuid.uuid4()),
        proposal_id=_PROPOSAL_ID,
        proposal_version=1,
        proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        input_fingerprint=_INPUT_FINGERPRINT,
        approved_at=_APPROVED_AT,
        correlation_id=_CORRELATION_ID,
        actor_id=None,
        note=None,
    )
    defaults.update(overrides)
    return ApprovalFact(**defaults)  # type: ignore[arg-type]


# --- approve_proposal ----------------------------------------------------------------------


def test_approve_proposal_succeeds_when_expectations_match() -> None:
    approval_id = ApprovalId(uuid.uuid4())
    fact = approve_proposal(
        approval_id=approval_id,
        proposal_id=_PROPOSAL_ID,
        proposal_version=1,
        canonical_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        canonical_input_fingerprint=_INPUT_FINGERPRINT,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
        correlation_id=_CORRELATION_ID,
        note="looks good",
        approved_at=_APPROVED_AT,
    )
    assert fact.approval_id == approval_id
    assert fact.proposal_id == _PROPOSAL_ID
    assert fact.proposal_version == 1
    assert fact.proposal_fingerprint == _PROPOSAL_FINGERPRINT
    assert fact.input_fingerprint == _INPUT_FINGERPRINT
    assert fact.correlation_id == _CORRELATION_ID
    assert fact.note == "looks good"
    assert fact.actor_id is None  # never fabricated (section 4)


def test_approve_proposal_rejects_stale_proposal_fingerprint() -> None:
    with pytest.raises(ApprovalPreconditionError) as exc_info:
        approve_proposal(
            approval_id=ApprovalId(uuid.uuid4()),
            proposal_id=_PROPOSAL_ID,
            proposal_version=1,
            canonical_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
            canonical_input_fingerprint=_INPUT_FINGERPRINT,
            expected_proposal_fingerprint="stale-fp",
            expected_input_fingerprint=_INPUT_FINGERPRINT,
            correlation_id=_CORRELATION_ID,
            note=None,
            approved_at=_APPROVED_AT,
        )
    assert exc_info.value.reasons == (ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH,)


def test_approve_proposal_rejects_stale_input_fingerprint() -> None:
    with pytest.raises(ApprovalPreconditionError) as exc_info:
        approve_proposal(
            approval_id=ApprovalId(uuid.uuid4()),
            proposal_id=_PROPOSAL_ID,
            proposal_version=1,
            canonical_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
            canonical_input_fingerprint=_INPUT_FINGERPRINT,
            expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
            expected_input_fingerprint="stale-input-fp",
            correlation_id=_CORRELATION_ID,
            note=None,
            approved_at=_APPROVED_AT,
        )
    assert exc_info.value.reasons == (ApprovalMismatchCode.INPUT_FINGERPRINT_MISMATCH,)


def test_approve_proposal_accumulates_both_mismatches() -> None:
    with pytest.raises(ApprovalPreconditionError) as exc_info:
        approve_proposal(
            approval_id=ApprovalId(uuid.uuid4()),
            proposal_id=_PROPOSAL_ID,
            proposal_version=1,
            canonical_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
            canonical_input_fingerprint=_INPUT_FINGERPRINT,
            expected_proposal_fingerprint="stale-fp",
            expected_input_fingerprint="stale-input-fp",
            correlation_id=_CORRELATION_ID,
            note=None,
            approved_at=_APPROVED_AT,
        )
    assert set(exc_info.value.reasons) == {
        ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH,
        ApprovalMismatchCode.INPUT_FINGERPRINT_MISMATCH,
    }


def test_approve_proposal_never_fabricates_actor_id() -> None:
    fact = approve_proposal(
        approval_id=ApprovalId(uuid.uuid4()),
        proposal_id=_PROPOSAL_ID,
        proposal_version=1,
        canonical_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        canonical_input_fingerprint=_INPUT_FINGERPRINT,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
        correlation_id=_CORRELATION_ID,
        note=None,
        approved_at=_APPROVED_AT,
    )
    assert fact.actor_id is None


# --- check_proposal_approval -----------------------------------------------------------------


def test_check_proposal_approval_valid_case() -> None:
    fact = _fact()
    result = check_proposal_approval(
        fact,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
    )
    assert result.valid is True
    assert result.approval == fact
    assert result.reasons == ()


def test_check_proposal_approval_no_approval_exists() -> None:
    result = check_proposal_approval(
        None,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
    )
    assert result.valid is False
    assert result.approval is None
    assert result.reasons == (ApprovalMismatchCode.NO_APPROVAL_EXISTS,)


def test_check_proposal_approval_wrong_proposal_id_is_no_approval_exists() -> None:
    fact = _fact(proposal_id=uuid.uuid4())
    result = check_proposal_approval(
        fact,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
    )
    assert result.valid is False
    assert result.reasons == (ApprovalMismatchCode.NO_APPROVAL_EXISTS,)


def test_check_proposal_approval_proposal_fingerprint_mismatch() -> None:
    fact = _fact()
    result = check_proposal_approval(
        fact,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint="different-fp",
        expected_input_fingerprint=_INPUT_FINGERPRINT,
    )
    assert result.valid is False
    assert result.approval is None
    assert result.reasons == (ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH,)


def test_check_proposal_approval_input_fingerprint_mismatch() -> None:
    fact = _fact()
    result = check_proposal_approval(
        fact,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint="different-input-fp",
    )
    assert result.valid is False
    assert result.reasons == (ApprovalMismatchCode.INPUT_FINGERPRINT_MISMATCH,)


# --- require_exact_proposal_approval -----------------------------------------------------------


def test_require_exact_proposal_approval_returns_fact_when_valid() -> None:
    fact = _fact()
    result = require_exact_proposal_approval(
        fact,
        proposal_id=_PROPOSAL_ID,
        expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
        expected_input_fingerprint=_INPUT_FINGERPRINT,
        correlation_id=_CORRELATION_ID,
    )
    assert result == fact


def test_require_exact_proposal_approval_raises_when_no_approval_exists() -> None:
    with pytest.raises(ApprovalPreconditionError) as exc_info:
        require_exact_proposal_approval(
            None,
            proposal_id=_PROPOSAL_ID,
            expected_proposal_fingerprint=_PROPOSAL_FINGERPRINT,
            expected_input_fingerprint=_INPUT_FINGERPRINT,
            correlation_id=_CORRELATION_ID,
        )
    assert exc_info.value.reasons == (ApprovalMismatchCode.NO_APPROVAL_EXISTS,)


def test_require_exact_proposal_approval_raises_on_mismatch() -> None:
    fact = _fact()
    with pytest.raises(ApprovalPreconditionError) as exc_info:
        require_exact_proposal_approval(
            fact,
            proposal_id=_PROPOSAL_ID,
            expected_proposal_fingerprint="stale-fp",
            expected_input_fingerprint=_INPUT_FINGERPRINT,
            correlation_id=_CORRELATION_ID,
        )
    assert exc_info.value.reasons == (ApprovalMismatchCode.PROPOSAL_FINGERPRINT_MISMATCH,)
