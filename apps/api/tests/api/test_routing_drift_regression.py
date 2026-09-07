"""The 2026-09-04 -> 2026-09-07 Google Routes drift event as a permanent deterministic regression
(docs/specs/proposal-history.md section 9; approved "REQUIRED REGRESSION: GOOGLE DRIFT",
steps 1-12). No live provider anywhere: snapshot A and snapshot B come from the same
deterministic straight-line test double answering with different durations, exactly the
"same provider, same version, same mode, different answers" shape of the real event.
"""

import json
import uuid
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import sample_data
from dispatch_api.api.dto.scheduling_request import scheduling_request_dto
from dispatch_api.api.persistence.models import ProposalRow, RoutingSnapshotRow
from dispatch_api.api.replay import (
    ProposalNotFoundError,
    RoutingSnapshotUnavailableError,
    load_replay_record,
)
from dispatch_api.services.replay import ReplayStatus, replay_proposal
from dispatch_api.services.routing_snapshot import RoutingSnapshotCorruptError
from scripts.replay_proposal import run as replay_cli
from tests.fakes import FakeTravelTimeProvider

from .conftest import SeededCredential
from .test_routing_snapshot_persistence import ClientFactory

_DRIFT_SCALE = 1.6
"""Snapshot B: every duration ~60% longer than snapshot A, distances unchanged -- large enough
that the SO2 optimum (and therefore the proposal fingerprint) moves for the `normal` dataset,
as Google's changed durations moved the pilot dataset's on 2026-09-07."""


def _request_body() -> dict[str, Any]:
    dataset = sample_data.load_dataset("normal")
    return scheduling_request_dto(dataset.request).model_dump(mode="json")


def _generate(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=body)
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def _snapshot_row(session: Session, proposal_id: str) -> RoutingSnapshotRow:
    session.expire_all()
    row = (
        session.query(RoutingSnapshotRow)
        .filter(RoutingSnapshotRow.proposal_id == uuid.UUID(proposal_id))
        .one()
    )
    return row


def _snapshot_bytes(row: RoutingSnapshotRow) -> str:
    return json.dumps(
        {
            "fingerprint": row.routing_snapshot_fingerprint,
            "provider": [row.provider_name, row.provider_version, row.routing_mode],
            "legs": row.canonical_legs_json,
            "leg_count": row.leg_count,
            "unavailable": row.unavailable_leg_count,
            "resolved_at": row.resolved_at.isoformat(),
        },
        sort_keys=True,
    )


def test_vendor_drift_does_not_change_history_and_new_generation_is_distinct(
    client_factory: ClientFactory, db_session: Session, org_a: SeededCredential
) -> None:
    # 1. normalized operating-day request R
    request_body = _request_body()

    # 2. provider returns routing snapshot A
    provider_a = FakeTravelTimeProvider()
    client_a = client_factory(provider_a)

    # 3. proposal P-A is generated and persisted with A
    proposal_a = _generate(client_a, request_body)
    row_a = _snapshot_row(db_session, proposal_a["proposal_id"])
    fingerprint_a = row_a.routing_snapshot_fingerprint
    bytes_a = _snapshot_bytes(row_a)
    assert row_a.leg_count > 1
    calls_a = provider_a.call_count
    assert calls_a > 0

    # 4. simulated live provider later returns snapshot B (same identity, different answers)
    provider_b = FakeTravelTimeProvider(duration_scale=_DRIFT_SCALE)
    client_b = client_factory(provider_b)
    assert provider_b.describe() == provider_a.describe()

    # 5. GET P-A returns its persisted result without using B
    retrieved = client_b.get(f"/v1/schedules/{proposal_a['proposal_id']}")
    assert retrieved.status_code == 200
    detail = retrieved.json()
    assert detail["schedule"] == proposal_a["schedule"]
    assert detail["explanation"] == proposal_a["explanation"]
    assert (
        detail["metadata"]["proposal_fingerprint"]
        == (proposal_a["metadata"]["proposal_fingerprint"])
    )
    assert detail["routing_snapshot"]["routing_snapshot_fingerprint"] == fingerprint_a
    assert provider_b.call_count == 0
    assert provider_a.call_count == calls_a

    # 6. historical replay of P-A uses A only
    record = load_replay_record(
        db_session,
        organization_id=org_a.organization_id,
        proposal_id=uuid.UUID(proposal_a["proposal_id"]),
    )
    assert record.routing_snapshot_fingerprint == fingerprint_a
    outcome = replay_proposal(record)
    assert provider_b.call_count == 0
    assert provider_a.call_count == calls_a

    # 7. replay independently validates
    assert outcome.stored_schedule_validation.valid
    assert outcome.stored_schedule_validation.violations == ()
    assert outcome.replayed_validation.valid

    # 8. replay reproduces the expected proposal/objectives
    assert outcome.status is ReplayStatus.REPRODUCED
    assert outcome.fingerprint_match
    assert outcome.replayed_proposal_fingerprint == proposal_a["metadata"]["proposal_fingerprint"]
    assert outcome.stored_metrics == outcome.replayed_metrics
    assert outcome.missing_legs == ()

    # 9. a new generation of R using B persists a distinct routing snapshot
    proposal_b = _generate(client_b, request_body)
    assert proposal_b["proposal_id"] != proposal_a["proposal_id"]
    row_b = _snapshot_row(db_session, proposal_b["proposal_id"])
    assert row_b.routing_snapshot_id != row_a.routing_snapshot_id
    assert provider_b.call_count > 0

    # 10. B changes the result -> distinct proposal fingerprint
    assert (
        proposal_b["metadata"]["proposal_fingerprint"]
        != (proposal_a["metadata"]["proposal_fingerprint"])
    )

    # 11. input fingerprint unchanged (same normalized operating-day input)
    assert (
        proposal_b["metadata"]["input_fingerprint"] == proposal_a["metadata"]["input_fingerprint"]
    )

    # 12. routing snapshot fingerprint differs, and A's snapshot is byte-identical afterwards
    assert row_b.routing_snapshot_fingerprint != fingerprint_a
    assert row_b.provider_name == row_a.provider_name
    assert row_b.provider_version == row_a.provider_version
    assert row_b.routing_mode == row_a.routing_mode
    assert _snapshot_bytes(_snapshot_row(db_session, proposal_a["proposal_id"])) == bytes_a

    # Same-input + same-snapshot + different-result would be the implementation-drift branch;
    # here same-input + different-snapshot + different-result is provider drift -- the table
    # in docs/specs/proposal-history.md section 6, now decidable from persisted facts alone.
    assert db_session.query(ProposalRow).count() == 2
    assert db_session.query(RoutingSnapshotRow).count() == 2

    # Both proposals still replay from their own snapshots after the drift.
    outcome_b = replay_proposal(
        load_replay_record(
            db_session,
            organization_id=org_a.organization_id,
            proposal_id=uuid.UUID(proposal_b["proposal_id"]),
        )
    )
    assert outcome_b.status is ReplayStatus.REPRODUCED
    assert replay_proposal(record).status is ReplayStatus.REPRODUCED


def test_replay_of_a_legacy_proposal_is_explicitly_unavailable_and_never_fetches(
    client_factory: ClientFactory, db_session: Session, org_a: SeededCredential
) -> None:
    provider = FakeTravelTimeProvider()
    client = client_factory(provider)
    proposal = _generate(client, _request_body())
    db_session.query(RoutingSnapshotRow).delete()
    db_session.commit()
    calls = provider.call_count

    with pytest.raises(RoutingSnapshotUnavailableError):
        load_replay_record(
            db_session,
            organization_id=org_a.organization_id,
            proposal_id=uuid.UUID(proposal["proposal_id"]),
        )
    assert provider.call_count == calls

    with pytest.raises(ProposalNotFoundError):
        load_replay_record(
            db_session, organization_id=org_a.organization_id, proposal_id=uuid.uuid4()
        )


def test_replay_of_a_corrupt_snapshot_row_fails_closed(
    client: TestClient, db_session: Session, org_a: SeededCredential
) -> None:
    proposal = _generate(client, _request_body())
    row = _snapshot_row(db_session, proposal["proposal_id"])
    row.routing_snapshot_fingerprint = "0" * 64
    db_session.commit()
    with pytest.raises(RoutingSnapshotCorruptError):
        load_replay_record(
            db_session,
            organization_id=org_a.organization_id,
            proposal_id=uuid.UUID(proposal["proposal_id"]),
        )

    row = _snapshot_row(db_session, proposal["proposal_id"])
    legs = cast(list[dict[str, object]], row.canonical_legs_json)
    row.canonical_legs_json = legs[:-1]  # incomplete: a leg silently dropped
    db_session.commit()
    with pytest.raises(RoutingSnapshotCorruptError):
        load_replay_record(
            db_session,
            organization_id=org_a.organization_id,
            proposal_id=uuid.UUID(proposal["proposal_id"]),
        )


def test_replay_cli_reports_reproduced_diverged_and_unavailable(
    client: TestClient, db_session: Session, org_a: SeededCredential, db_url: str, tmp_path: Path
) -> None:
    proposal = _generate(client, _request_body())
    proposal_id = uuid.UUID(proposal["proposal_id"])

    code, payload = replay_cli(proposal_id, org_a.organization_id, db_url)
    assert code == 0
    assert payload["status"] == "REPRODUCED"
    assert payload["fingerprint_match"] is True
    validation = cast(dict[str, object], payload["stored_schedule_validation"])
    assert validation["valid"] is True
    assert payload["missing_legs"] == []
    assert payload["stored_metrics"] == payload["replayed_metrics"]

    # A proposal whose stored schedule was tampered with diverges (fingerprint mismatch).
    row = db_session.get(ProposalRow, proposal_id)
    assert row is not None
    row.proposal_fingerprint = "f" * 64
    db_session.commit()
    code, payload = replay_cli(proposal_id, org_a.organization_id, db_url)
    assert code == 1
    assert payload["status"] == "DIVERGED"
    assert payload["fingerprint_match"] is False

    db_session.query(RoutingSnapshotRow).delete()
    db_session.commit()
    code, payload = replay_cli(proposal_id, org_a.organization_id, db_url)
    assert code == 2
    assert payload["status"] == "ROUTING_SNAPSHOT_UNAVAILABLE"

    code, payload = replay_cli(uuid.uuid4(), org_a.organization_id, db_url)
    assert code == 2
    assert payload["status"] == "PROPOSAL_NOT_FOUND"
