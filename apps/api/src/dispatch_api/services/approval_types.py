"""Typed contracts for binding explicit human approval to one exact, immutable, already-computed
proposal (docs/specs/approval-workflow.md).

This module defines shape only -- no orchestration logic lives here, mirroring
comparison_types.py's own "shape only" convention.

**Read before using anything in this module or dispatch_api.services.approval**: an `ApprovalFact`
proves exactly one claim -- "a human explicitly approved this exact, already-computed proposal,"
identified by `proposal_id` + `proposal_fingerprint` + `input_fingerprint`. It does NOT prove, and
must never be treated as proving, that the proposal remains safe or authorized to execute right
now -- that would additionally require verifying external routing/data freshness, which no
capability in this codebase persists or checks yet (docs/specs/approval-workflow.md section 2's
routing-data gap). A future execution/export/write-back capability MUST check both this fact AND
its own freshness/snapshot gate -- never this fact alone.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import NewType

from .types import CorrelationId

ApprovalId = NewType("ApprovalId", uuid.UUID)


@dataclass(frozen=True)
class ApprovalFact:
    """One immutable historical fact: a human explicitly approved one exact, already-computed
    proposal. `actor_id` is the authenticated caller's actor label once access control exists
    (docs/specs/access-control.md section 11); None only on rows persisted before it did --
    never fabricated (docs/specs/approval-workflow.md section 4)."""

    approval_id: ApprovalId
    proposal_id: uuid.UUID
    proposal_version: int
    proposal_fingerprint: str
    input_fingerprint: str
    approved_at: datetime
    correlation_id: CorrelationId
    actor_id: str | None
    note: str | None


class ApprovalMismatchCode(Enum):
    NO_APPROVAL_EXISTS = "no_approval_exists"
    PROPOSAL_FINGERPRINT_MISMATCH = "proposal_fingerprint_mismatch"
    INPUT_FINGERPRINT_MISMATCH = "input_fingerprint_mismatch"


@dataclass(frozen=True)
class ProposalApprovalCheck:
    """Proves ONLY that an approval exists and exactly matches the stated proposal/input
    identity -- proves nothing about operational/execution readiness. See this module's own
    docstring."""

    valid: bool
    approval: ApprovalFact | None
    reasons: tuple[ApprovalMismatchCode, ...]
