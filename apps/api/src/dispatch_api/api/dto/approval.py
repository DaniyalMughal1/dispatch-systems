"""DTOs for POST /v1/schedules/{proposal_id}/approve (docs/specs/approval-workflow.md section 8).

Proves only that a human explicitly approved this exact, already-computed proposal -- never that
it is currently safe/authorized to execute (see dispatch_api.services.approval's module
docstring).
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from dispatch_api.services.approval_types import ApprovalFact


class ApproveProposalRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}

    expected_proposal_fingerprint: str
    expected_input_fingerprint: str
    note: str | None = None


class ApprovalResponseDTO(BaseModel):
    approval_id: uuid.UUID
    proposal_id: uuid.UUID
    proposal_version: int
    proposal_fingerprint: str
    input_fingerprint: str
    kind: Literal["generated", "simulated"]
    approved_at: datetime
    note: str | None


def approval_response(
    fact: ApprovalFact, *, kind: Literal["generated", "simulated"]
) -> ApprovalResponseDTO:
    return ApprovalResponseDTO(
        approval_id=uuid.UUID(str(fact.approval_id)),
        proposal_id=fact.proposal_id,
        proposal_version=fact.proposal_version,
        proposal_fingerprint=fact.proposal_fingerprint,
        input_fingerprint=fact.input_fingerprint,
        kind=kind,
        approved_at=fact.approved_at,
        note=fact.note,
    )
