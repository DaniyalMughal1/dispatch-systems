"""Loader that turns persisted rows into a dispatch_api.services.replay.ReplayRecord
(docs/specs/proposal-history.md section 4, decisions D5/D7).

Lives in the API/persistence layer because it reads rows and reuses the canonical-JSON ->
domain reconstruction that /compare and /overrides already trust (dto/schedule_result.py,
dto/scheduling_request.py). It never calls a travel provider and never writes.

Outcomes for a proposal that cannot be replayed are explicit, typed, and fail closed:

- ProposalNotFoundError            -- no such proposal.
- RoutingSnapshotUnavailableError  -- a pre-migration proposal with no snapshot row; the
                                      explicit ROUTING_SNAPSHOT_UNAVAILABLE outcome. Never
                                      reconstructed from a live provider.
- RoutingSnapshotCorruptError      -- the stored snapshot cannot be reconstructed, or its
                                      stored fingerprint does not match its own legs.
"""

import uuid
from typing import cast

from sqlalchemy.orm import Session

from dispatch_api.services.replay import ReplayRecord
from dispatch_api.services.routing_snapshot import (
    RoutingSnapshotCorruptError,
    compute_routing_snapshot_fingerprint,
    routing_snapshot_from_canonical_json,
)
from dispatch_api.travel import TravelProviderIdentity

from .dto.schedule_result import explanation_from_json, schedule_result_from_json
from .dto.scheduling_request import scheduling_request_from_json
from .persistence.repository import (
    get_proposal,
    get_routing_snapshot_by_proposal_id,
    get_scheduling_request,
)


class ProposalNotFoundError(Exception):
    def __init__(self, proposal_id: uuid.UUID) -> None:
        self.proposal_id = proposal_id
        super().__init__(f"proposal {proposal_id} not found")


class RoutingSnapshotUnavailableError(Exception):
    """The explicit ROUTING_SNAPSHOT_UNAVAILABLE outcome: this proposal was persisted before
    routing snapshots existed (or its snapshot was never written), so it cannot be replayed.
    Nothing is reconstructed or fetched in its place."""

    def __init__(self, proposal_id: uuid.UUID) -> None:
        self.proposal_id = proposal_id
        super().__init__(
            f"proposal {proposal_id} has no persisted routing snapshot; historical replay is "
            "unavailable and no live provider is consulted"
        )


def load_replay_record(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> ReplayRecord:
    """Organization-scoped (docs/specs/access-control.md section 13): another organization's
    proposal is ProposalNotFoundError, exactly like a nonexistent one."""
    proposal_row = get_proposal(session, organization_id=organization_id, proposal_id=proposal_id)
    if proposal_row is None:
        raise ProposalNotFoundError(proposal_id)
    snapshot_row = get_routing_snapshot_by_proposal_id(
        session, organization_id=organization_id, proposal_id=proposal_id
    )
    if snapshot_row is None:
        raise RoutingSnapshotUnavailableError(proposal_id)
    request_row = get_scheduling_request(
        session, organization_id=organization_id, input_fingerprint=proposal_row.input_fingerprint
    )
    assert request_row is not None  # FK guarantees this

    try:
        provider = TravelProviderIdentity(
            provider_name=snapshot_row.provider_name,
            provider_version=snapshot_row.provider_version,
            routing_mode=snapshot_row.routing_mode,
        )
    except ValueError as exc:
        raise RoutingSnapshotCorruptError(str(exc)) from exc
    snapshot = routing_snapshot_from_canonical_json(
        routing_snapshot_schema_version=snapshot_row.routing_snapshot_schema_version,
        provider=provider,
        legs_json=snapshot_row.canonical_legs_json,
    )
    if compute_routing_snapshot_fingerprint(snapshot) != snapshot_row.routing_snapshot_fingerprint:
        raise RoutingSnapshotCorruptError(
            f"routing snapshot for proposal {proposal_id} does not hash to its stored "
            "routing_snapshot_fingerprint"
        )
    if snapshot.leg_count != snapshot_row.leg_count or (
        snapshot.unavailable_leg_count != snapshot_row.unavailable_leg_count
    ):
        raise RoutingSnapshotCorruptError(
            f"routing snapshot for proposal {proposal_id} has leg counts that disagree with "
            "its stored legs"
        )

    return ReplayRecord(
        proposal_id=proposal_id,
        kind=proposal_row.kind,
        request=scheduling_request_from_json(
            cast(dict[str, object], request_row.canonical_request_json)
        ),
        snapshot=snapshot,
        input_fingerprint=proposal_row.input_fingerprint,
        proposal_fingerprint=proposal_row.proposal_fingerprint,
        routing_snapshot_fingerprint=snapshot_row.routing_snapshot_fingerprint,
        stored_schedule=schedule_result_from_json(
            cast(dict[str, object], proposal_row.canonical_schedule_json)
        ),
        stored_explanation=explanation_from_json(
            cast(dict[str, object], proposal_row.canonical_explanation_json)
        ),
    )
