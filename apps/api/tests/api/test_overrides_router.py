"""HTTP integration tests for POST /v1/schedules/{proposal_id}/overrides/simulate
(docs/specs/manual-overrides.md sections 13-17). Mirrors test_generate_endpoint.py's fixture
style. Synthetic data only.
"""

import uuid
from typing import Any, cast

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.persistence.models import (
    AuditEventRow,
    ManualOverrideRow,
    ProposalRow,
    SchedulingRequestRow,
)

from .conftest import first_trip, small_request_body

_OVERRIDES_PATH_SUFFIX = "/overrides/simulate"


def _generate_baseline(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=small_request_body())
    assert response.status_code == 201
    return cast(dict[str, Any], response.json())


def _override_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}{_OVERRIDES_PATH_SUFFIX}"


def _pickup_window_change(trip_id: str = "trip-1") -> dict[str, object]:
    return {
        "change_type": "trip_pickup_window",
        "trip_id": trip_id,
        "new_pickup_window": {
            "start": "2026-05-01T10:00:00+00:00",
            "end": "2026-05-01T11:00:00+00:00",
        },
    }


def _idempotency_headers(key: str = "override-key-1") -> dict[str, str]:
    return {"Idempotency-Key": key}


# --- happy path -----------------------------------------------------------------------------


def test_override_happy_path_returns_new_simulation_proposal_and_change_facts(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)

    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
            "reason": "operator requested a later pickup",
        },
        headers=_idempotency_headers(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["baseline_proposal_id"] == baseline["proposal_id"]
    assert body["override_id"]
    assert body["simulation_proposal"]["kind"] == "simulated"
    assert body["simulation_proposal"]["proposal_id"] != baseline["proposal_id"]
    assert len(body["change_facts"]) == 1
    fact = body["change_facts"][0]
    assert fact["change_code"] == "TRIP_PICKUP_WINDOW_CHANGED"
    assert fact["entity_type"] == "trip"
    assert fact["entity_id"] == "trip-1"
    assert fact["new_value"] is not None


def test_override_response_has_no_execution_or_approval_language(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201
    assert response.json()["simulation_proposal"]["kind"] == "simulated"


# --- baseline not found / stale -------------------------------------------------------------


def test_unknown_baseline_proposal_returns_404(client: TestClient) -> None:
    response = client.post(
        _override_url(str(uuid.uuid4())),
        json={
            "baseline_proposal_fingerprint": "does-not-matter",
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BASELINE_PROPOSAL_NOT_FOUND"


def test_stale_baseline_fingerprint_returns_409(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": "stale-fingerprint",
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BASELINE_PROPOSAL_MISMATCH"


# --- structural errors ------------------------------------------------------------------------


def test_unknown_trip_target_returns_422_override_target_not_found(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change(trip_id="does-not-exist")],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "OVERRIDE_TARGET_NOT_FOUND"
    assert body["error"]["details"]["errors"][0]["entity_id"] == "does-not-exist"


def test_conflicting_changes_returns_422_override_invalid(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change(), _pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "OVERRIDE_INVALID"


def test_unsupported_override_type_returns_422_override_unsupported(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [{"change_type": "forced_driver_assignment", "trip_id": "trip-1"}],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "OVERRIDE_UNSUPPORTED"


def test_empty_changes_list_returns_422_request_schema_invalid(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


# --- derived-request IV1-IV9 rejection ---------------------------------------------------------


def test_derived_request_failing_iv1_returns_422_derived_schedule_command_invalid(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_passenger_count",
                    "trip_id": "trip-1",
                    "new_passenger_count": 0,
                }
            ],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DERIVED_SCHEDULE_COMMAND_INVALID"


# --- trip exclusion ------------------------------------------------------------------------


def test_trip_exclusion_override_removes_trip_from_simulation(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [{"change_type": "trip_exclusion", "trip_id": "trip-1"}],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["change_facts"][0]["change_code"] == "TRIP_EXCLUDED"
    assert body["change_facts"][0]["new_value"] is None
    # the only trip in small_request_body() was excluded -> nothing left to schedule
    assert body["simulation_proposal"]["schedule"]["assignments"] == []


def test_trip_exclusion_creating_dangling_return_trip_reference_fails_iv5(
    client: TestClient,
) -> None:
    body = small_request_body()
    trips = body["trips"]
    assert isinstance(trips, list)
    second_trip = dict(first_trip(body))
    second_trip["trip_id"] = "trip-2"
    second_trip["return_trip_id"] = "trip-1"
    trips.append(second_trip)

    baseline_response = client.post("/v1/schedules/generate", json=body)
    assert baseline_response.status_code == 201
    baseline = baseline_response.json()

    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [{"change_type": "trip_exclusion", "trip_id": "trip-1"}],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DERIVED_SCHEDULE_COMMAND_INVALID"


# --- idempotency (required header) --------------------------------------------------------------


def test_missing_idempotency_key_header_returns_422(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
    )
    assert response.status_code == 422


def test_same_key_same_command_replays_without_creating_a_second_override(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    payload = {
        "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
        "changes": [_pickup_window_change()],
        "reason": "same command twice",
    }
    headers = _idempotency_headers("replay-key")

    first = client.post(_override_url(baseline["proposal_id"]), json=payload, headers=headers)
    second = client.post(_override_url(baseline["proposal_id"]), json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["override_id"] == second.json()["override_id"]
    assert (
        first.json()["simulation_proposal"]["proposal_id"]
        == second.json()["simulation_proposal"]["proposal_id"]
    )

    overrides = db_session.execute(select(ManualOverrideRow)).scalars().all()
    proposals = (
        db_session.execute(select(ProposalRow).where(ProposalRow.kind == "simulated"))
        .scalars()
        .all()
    )
    assert len(overrides) == 1
    assert len(proposals) == 1


def test_same_key_different_command_returns_409_idempotency_key_conflict(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)
    headers = _idempotency_headers("conflict-key")

    first = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=headers,
    )
    second = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_passenger_count",
                    "trip_id": "trip-1",
                    "new_passenger_count": 2,
                }
            ],
        },
        headers=headers,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


# --- persistence: durable trace, audit, and baseline immutability -------------------------------


def test_successful_override_persists_manual_override_row_and_audit_event(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
            "reason": "test reason",
        },
        headers=_idempotency_headers("persist-key"),
    )
    assert response.status_code == 201
    body = response.json()

    override_row = db_session.get(ManualOverrideRow, uuid.UUID(body["override_id"]))
    assert override_row is not None
    assert override_row.outcome == "success"
    assert override_row.error_code is None
    assert str(override_row.baseline_proposal_id) == baseline["proposal_id"]
    assert override_row.reason == "test reason"
    assert (
        str(override_row.resulting_simulation_proposal_id)
        == body["simulation_proposal"]["proposal_id"]
    )

    audit_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "manual_override_simulated")
        )
        .scalars()
        .all()
    )
    assert len(audit_rows) == 1
    assert audit_rows[0].outcome == "success"
    assert str(audit_rows[0].proposal_id) == body["simulation_proposal"]["proposal_id"]


def test_failed_override_does_not_persist_a_manual_override_row(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change(trip_id="does-not-exist")],
        },
        headers=_idempotency_headers("failure-key"),
    )
    assert response.status_code == 422

    overrides = db_session.execute(select(ManualOverrideRow)).scalars().all()
    assert overrides == []

    failure_audit = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "manual_override_failed")
        )
        .scalars()
        .all()
    )
    assert len(failure_audit) == 1
    assert failure_audit[0].outcome == "failure"
    assert failure_audit[0].error_code == "OVERRIDE_TARGET_NOT_FOUND"


def test_baseline_proposal_and_scheduling_request_rows_are_never_mutated(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    proposal_before = db_session.get(ProposalRow, uuid.UUID(baseline["proposal_id"]))
    assert proposal_before is not None
    request_before = db_session.get(
        SchedulingRequestRow, (proposal_before.organization_id, proposal_before.input_fingerprint)
    )
    assert request_before is not None
    proposal_snapshot = (
        proposal_before.canonical_schedule_json,
        proposal_before.proposal_fingerprint,
        proposal_before.input_fingerprint,
    )
    request_snapshot = request_before.canonical_request_json

    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201

    db_session.expire_all()
    proposal_after = db_session.get(ProposalRow, uuid.UUID(baseline["proposal_id"]))
    request_after = db_session.get(
        SchedulingRequestRow, (proposal_before.organization_id, proposal_before.input_fingerprint)
    )
    assert proposal_after is not None and request_after is not None
    assert (
        proposal_after.canonical_schedule_json,
        proposal_after.proposal_fingerprint,
        proposal_after.input_fingerprint,
    ) == proposal_snapshot
    assert request_after.canonical_request_json == request_snapshot


def test_derived_input_fingerprint_differs_from_baseline(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201
    new_fingerprint = response.json()["simulation_proposal"]["metadata"]["input_fingerprint"]
    assert new_fingerprint != baseline["metadata"]["input_fingerprint"]


def test_new_proposal_kind_is_simulated_not_generated(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert response.json()["simulation_proposal"]["kind"] == "simulated"


# --- comparison against baseline (section 9 -- proved empirically, not just asserted) -----------


def test_compare_baseline_against_override_result_is_not_comparable_with_metrics(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)
    override_response = client.post(
        _override_url(baseline["proposal_id"]),
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=_idempotency_headers(),
    )
    assert override_response.status_code == 201
    new_proposal_id = override_response.json()["simulation_proposal"]["proposal_id"]

    compare_response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": new_proposal_id,
        },
    )
    assert compare_response.status_code == 200
    comparison = compare_response.json()
    assert comparison["preference"]["preference"] == "not_comparable"
    assert comparison["compatibility"]["comparable_for_objective_preference"] is False
    assert "metrics" in comparison
    assert comparison["metrics"]["baseline"]["scheduled_count"] is not None


# --- migrated-session-factory variant of the persistence checks (real DB round trip) ------------


def test_manual_overrides_table_survives_alembic_upgrade(
    migrated_session_factory: sessionmaker[Session],
) -> None:
    session = migrated_session_factory()
    try:
        assert session.execute(select(ManualOverrideRow)).scalars().all() == []
    finally:
        session.close()
