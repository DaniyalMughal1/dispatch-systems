"""Guarded outbound write-back port -- CONTRACT ONLY, not connected (docs/specs/exports.md
section 27, Q5). BUILD_PLAN's `exports` stage requires "define, but do not yet connect, a
guarded outbound connector port that accepts only approved commands and returns typed
execution/reconciliation results."

No implementation exists. No caller exists. Nothing under dispatch_api/ imports
ApprovedScheduleWritebackPort/ApprovedScheduleWritebackCommand except this module itself and
tests/test_outbound_port_no_connection.py, which statically proves that (mirroring
tests/api/test_controller_boundary_tripwire.py's AST-based approach, not a brittle string grep).

The command type structurally requires an already-gated approved artifact -- a proposal_id,
approval_id, export_id, content hash, and the already-built typed export rows -- never an
arbitrary SchedulingResult. A future caller cannot construct one without having gone through the
approval+export gate first (dispatch_api.services.approval.require_exact_proposal_approval() and
dispatch_api.services.exports). If a future stage adds a routing-freshness gate before invoking
this port, that gate belongs in the FUTURE ORCHESTRATION LAYER that calls the port, never inside
this port's own (still nonexistent) implementation. This module calls nothing -- no optimizer, no
approval service, no Google Routes, no I/O of any kind.
"""

import uuid
from dataclasses import dataclass
from typing import Protocol

from dispatch_api.services.exports_types import ExceptionExportRow, ScheduleExportRow


@dataclass(frozen=True)
class ApprovedScheduleWritebackCommand:
    """Structurally requires an already-gated approved artifact. Cannot be constructed from a
    raw SchedulingResult alone -- proposal_id/approval_id/export_id only exist once a proposal
    has actually passed require_exact_proposal_approval() and been exported."""

    proposal_id: uuid.UUID
    approval_id: uuid.UUID
    export_id: uuid.UUID
    content_sha256: str
    schedule_rows: tuple[ScheduleExportRow, ...]
    exception_rows: tuple[ExceptionExportRow, ...]


@dataclass(frozen=True)
class WritebackResult:
    """Shape only -- typed outcome/reconciliation facts a future adapter would return. No field
    here is populated by anything in this stage; this dataclass has no producer yet."""

    outcome: str
    detail: str | None


class ApprovedScheduleWritebackPort(Protocol):
    """No implementation exists in this codebase. Defining this Protocol satisfies BUILD_PLAN's
    "define, but do not yet connect" requirement literally -- a type that exists and compiles,
    nothing more."""

    def write_approved_schedule(
        self, command: ApprovedScheduleWritebackCommand
    ) -> WritebackResult: ...
