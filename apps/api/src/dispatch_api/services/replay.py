"""Historical proposal replay (docs/specs/proposal-history.md section 4).

Answers exactly one question: "given the exact inputs Dispatch Systems used at generation time
-- the persisted normalized SchedulingRequest and the persisted routing snapshot -- does the
current implementation reproduce what it produced, and does the persisted schedule still
independently validate against those inputs?"

Structural guarantees:

- The only travel provider this module ever constructs is SnapshotTravelTimeProvider, which
  holds no client, configuration, or credential. This module never imports
  dispatch_api.production_travel or any HTTP library (pinned by a static tripwire test).
- Replay is a read-only computation. It returns a typed ReplayOutcome and persists nothing: no
  proposal, no audit event, no idempotency record. A replayed result is not a proposal.
- The replayed pipeline is the existing, unmodified simulate_schedule() -- same IV1-IV9 gate,
  same optimizer, same independent-validation gate, same explanations. Only the provider differs.

Fresh generation/simulation is deliberately NOT replay: those endpoints keep using the injected
live provider and mint a new proposal with its own newly recorded snapshot.
"""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from dispatch_api.explanations import SchedulingExplanation
from dispatch_api.independent_validator import ValidationResult, validate_schedule
from dispatch_api.models import SchedulingRequest, SchedulingResult

from .comparison import compute_proposal_metrics
from .comparison_types import ProposalMetrics
from .fingerprint import compute_input_fingerprint
from .routing_snapshot import (
    RoutingLegKey,
    RoutingSnapshot,
    RoutingSnapshotCorruptError,
    SnapshotTravelTimeProvider,
    compute_routing_snapshot_fingerprint,
)
from .scheduling import simulate_schedule
from .types import ScheduleCommand


class ReplayStatus(Enum):
    REPRODUCED = "reproduced"
    DIVERGED = "diverged"


class PersistedRecordInconsistentError(Exception):
    """The persisted request does not hash to the proposal's own input_fingerprint. The record
    cannot be trusted as "the exact inputs used at generation time", so replay refuses it."""


@dataclass(frozen=True)
class ReplayRecord:
    """Everything replay needs, assembled by an API-layer loader from persisted rows (never from
    client input). Shape only; no logic."""

    proposal_id: UUID
    kind: str
    request: SchedulingRequest
    snapshot: RoutingSnapshot
    input_fingerprint: str
    proposal_fingerprint: str
    routing_snapshot_fingerprint: str
    stored_schedule: SchedulingResult
    stored_explanation: SchedulingExplanation


@dataclass(frozen=True)
class ReplayOutcome:
    status: ReplayStatus
    proposal_id: UUID
    stored_proposal_fingerprint: str
    replayed_proposal_fingerprint: str
    fingerprint_match: bool
    replayed_validation: ValidationResult
    """The replayed pipeline's own independent-validation gate (always valid when the pipeline
    returned at all -- included so the outcome is self-describing)."""
    stored_schedule_validation: ValidationResult
    """The PERSISTED schedule re-validated by the independent validator against the snapshot:
    "does what we stored still validate against the exact travel facts it was built from"."""
    stored_metrics: ProposalMetrics
    replayed_metrics: ProposalMetrics
    missing_legs: tuple[RoutingLegKey, ...]
    """Legs the replayed pipeline requested that the snapshot never recorded -- an
    implementation-drift signal, never a routing one."""
    replayed_schedule: SchedulingResult


def replay_proposal(record: ReplayRecord) -> ReplayOutcome:
    """Fails closed on an inconsistent record (input fingerprint or snapshot fingerprint not
    matching its own content); otherwise never raises for an ordinary divergence -- divergence
    is the diagnostic result, reported as DIVERGED."""
    if compute_input_fingerprint(record.request) != record.input_fingerprint:
        raise PersistedRecordInconsistentError(
            f"persisted request for proposal {record.proposal_id} does not hash to its own "
            "input_fingerprint"
        )
    if compute_routing_snapshot_fingerprint(record.snapshot) != record.routing_snapshot_fingerprint:
        raise RoutingSnapshotCorruptError(
            f"stored routing_snapshot_fingerprint for proposal {record.proposal_id} does not "
            "match the fingerprint recomputed from its own legs"
        )

    provider = SnapshotTravelTimeProvider(record.snapshot)
    replayed = simulate_schedule(ScheduleCommand(request=record.request), provider)
    stored_validation = validate_schedule(record.request, record.stored_schedule, provider)

    fingerprint_match = replayed.metadata.proposal_fingerprint == record.proposal_fingerprint
    missing_legs = provider.missing_legs
    status = (
        ReplayStatus.REPRODUCED
        if fingerprint_match and stored_validation.valid and not missing_legs
        else ReplayStatus.DIVERGED
    )
    return ReplayOutcome(
        status=status,
        proposal_id=record.proposal_id,
        stored_proposal_fingerprint=record.proposal_fingerprint,
        replayed_proposal_fingerprint=replayed.metadata.proposal_fingerprint,
        fingerprint_match=fingerprint_match,
        replayed_validation=replayed.validation,
        stored_schedule_validation=stored_validation,
        stored_metrics=compute_proposal_metrics(record.stored_schedule, record.stored_explanation),
        replayed_metrics=compute_proposal_metrics(replayed.schedule, replayed.explanation),
        missing_legs=missing_legs,
        replayed_schedule=replayed.schedule,
    )
