"""GET /v1/schedules/{proposal_id} (docs/specs/proposal-history.md section 7.1, decision D10):
persisted facts only, every section of the detail DTO, unknown id, legacy rows without a
snapshot, and the read-only guarantees (no writes, no provider calls, no recomputation).
"""

import uuid
from typing import Any, cast

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import (
    ApprovalRow,
    AuditEventRow,
    ExportRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    ProposalRow,
    RoutingSnapshotRow,
    SchedulingRequestRow,
)
from tests.fakes import FAKE_PROVIDER_IDENTITY, FakeTravelTimeProvider

from .conftest import small_request_body
from .test_routing_snapshot_persistence import ClientFactory

_ALL_TABLES = (
    SchedulingRequestRow,
    ProposalRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    ApprovalRow,
    ExportRow,
    RoutingSnapshotRow,
    AuditEventRow,
)


def _row_counts(session: Session) -> dict[str, int]:
    session.expire_all()
    return {
        table.__tablename__: session.execute(select(func.count()).select_from(table)).scalar_one()
        for table in _ALL_TABLES
    }


def _generate(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=small_request_body())
    assert response.status_code == 201
    return cast(dict[str, Any], response.json())


def _approve(
    client: TestClient, proposal: dict[str, Any], key: str = "approve-1"
) -> dict[str, Any]:
    response = client.post(
        f"/v1/schedules/{proposal['proposal_id']}/approve",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
            "note": "reviewed",
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def _export(client: TestClient, proposal: dict[str, Any], key: str = "export-1") -> None:
    response = client.post(
        f"/v1/schedules/{proposal['proposal_id']}/exports",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code in (200, 201), response.text


def _override(client: TestClient, baseline: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_pickup_window",
                    "trip_id": "trip-1",
                    "new_pickup_window": {
                        "start": "2026-05-01T10:00:00+00:00",
                        "end": "2026-05-01T11:00:00+00:00",
                    },
                }
            ],
            "reason": "later pickup",
        },
        headers={"Idempotency-Key": "override-1"},
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def _get(client: TestClient, proposal_id: str) -> dict[str, Any]:
    response = client.get(f"/v1/schedules/{proposal_id}")
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


# --- successful retrieval ---------------------------------------------------------------------


def test_get_returns_the_persisted_proposal_exactly_as_created(client: TestClient) -> None:
    created = _generate(client)
    detail = _get(client, created["proposal_id"])

    assert detail["proposal_id"] == created["proposal_id"]
    assert detail["proposal_version"] == 1
    assert detail["kind"] == "generated"
    assert detail["operating_day"] == "2026-05-01"
    assert detail["api_version"] == "v1"
    assert detail["fingerprint_schema_version"] == "v1"
    # metadata.generated_at is the only field that can differ: the POST body carries the
    # in-pipeline timestamp, which is never persisted; the row's created_at stands in for it,
    # exactly as /compare's reconstruction already does.
    assert {k: v for k, v in detail["metadata"].items() if k != "generated_at"} == {
        k: v for k, v in created["metadata"].items() if k != "generated_at"
    }
    assert detail["metadata"]["generated_at"] == detail["created_at"]
    assert detail["schedule"] == created["schedule"]
    assert detail["explanation"] == created["explanation"]
    assert detail["created_at"]
    assert len(detail["schedule"]["assignments"]) == 1  # the persisted assignment
    assert detail["schedule"]["exceptions"] == []


def test_get_exposes_validation_state_metrics_and_objective_metadata(client: TestClient) -> None:
    created = _generate(client)
    detail = _get(client, created["proposal_id"])

    assert detail["validation"] == {
        "valid": True,
        "violations": [],
        "validated_at_generation": True,
    }
    metrics = detail["metrics"]
    assert metrics["scheduled_count"] == 1
    assert metrics["unscheduled_count"] == 0
    assert metrics["total_trip_count"] == 1
    assert metrics["coverage_percent"] == 100.0
    assert metrics["vehicles_used_count"] == 1
    assert metrics["drivers_used_count"] == 1
    assert metrics["total_assignment_elapsed_seconds"] > 0
    assert detail["metadata"]["objective_set"] == "dispatch-scheduling-so1-so2-v1"


def test_get_metrics_equal_the_compare_endpoints_metrics_for_the_same_proposal(
    client: TestClient,
) -> None:
    created = _generate(client)
    compared = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": created["proposal_id"],
            "candidate_proposal_id": created["proposal_id"],
        },
    )
    assert compared.status_code == 200
    detail = _get(client, created["proposal_id"])
    assert detail["metrics"] == compared.json()["metrics"]["baseline"]


def test_get_exposes_persisted_exceptions(client_factory: ClientFactory) -> None:
    from dispatch_api.models import Location

    provider = FakeTravelTimeProvider(
        unavailable_locations=frozenset({Location(latitude=43.66, longitude=-79.39)})
    )
    client = client_factory(provider)
    created = _generate(client)
    assert created["schedule"]["assignments"] == []

    detail = _get(client, created["proposal_id"])
    assert detail["schedule"]["exceptions"] == created["schedule"]["exceptions"]
    assert len(detail["schedule"]["exceptions"]) == 1
    assert detail["metrics"]["unscheduled_count"] == 1
    assert detail["routing_snapshot"]["unavailable_leg_count"] >= 1


def test_get_reports_routing_snapshot_summary_without_individual_legs(
    client: TestClient, db_session: Session
) -> None:
    created = _generate(client)
    detail = _get(client, created["proposal_id"])
    row = db_session.query(RoutingSnapshotRow).one()

    snapshot = detail["routing_snapshot"]
    assert snapshot == {
        "routing_snapshot_id": str(row.routing_snapshot_id),
        "routing_snapshot_fingerprint": row.routing_snapshot_fingerprint,
        "routing_snapshot_schema_version": "v1",
        "provider_name": FAKE_PROVIDER_IDENTITY.provider_name,
        "provider_version": FAKE_PROVIDER_IDENTITY.provider_version,
        "routing_mode": FAKE_PROVIDER_IDENTITY.routing_mode,
        "leg_count": row.leg_count,
        "unavailable_leg_count": row.unavailable_leg_count,
        "resolved_at": snapshot["resolved_at"],
    }
    assert "legs" not in snapshot
    assert "canonical_legs_json" not in snapshot


def test_get_reports_approval_state_before_and_after_approval(client: TestClient) -> None:
    created = _generate(client)
    assert _get(client, created["proposal_id"])["approval"] is None

    approval = _approve(client, created)
    detail = _get(client, created["proposal_id"])
    assert detail["approval"] == approval
    assert detail["approval"]["note"] == "reviewed"
    assert detail["kind"] == "generated"  # approval never changes kind


def test_get_reports_export_relationship(client: TestClient, db_session: Session) -> None:
    created = _generate(client)
    _approve(client, created)
    assert _get(client, created["proposal_id"])["exports"] == []

    _export(client, created)
    detail = _get(client, created["proposal_id"])
    export_row = db_session.query(ExportRow).one()
    assert len(detail["exports"]) == 1
    export = detail["exports"][0]
    assert export["export_id"] == str(export_row.export_id)
    assert export["content_sha256"] == export_row.content_sha256
    assert export["outcome"] == "success"
    assert export["export_type"] == export_row.export_type


def test_get_reports_override_lineage_on_the_derived_proposal_only(client: TestClient) -> None:
    baseline = _generate(client)
    override = _override(client, baseline)
    derived_id = override["simulation_proposal"]["proposal_id"]

    assert _get(client, baseline["proposal_id"])["lineage"] is None
    derived = _get(client, derived_id)
    assert derived["kind"] == "simulated"
    assert derived["lineage"] == {
        "override_id": override["override_id"],
        "baseline_proposal_id": baseline["proposal_id"],
        "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
    }
    assert derived["routing_snapshot"] is not None


def test_get_reports_audit_linkage(client: TestClient, db_session: Session) -> None:
    created = _generate(client)
    _approve(client, created)
    detail = _get(client, created["proposal_id"])

    rows = (
        db_session.query(AuditEventRow)
        .filter(AuditEventRow.proposal_id == uuid.UUID(created["proposal_id"]))
        .all()
    )
    assert {e["event_id"] for e in detail["audit_events"]} == {str(r.event_id) for r in rows}
    assert [e["event_type"] for e in detail["audit_events"]] == [
        "schedule_generate_succeeded",
        "proposal_approved",
    ]
    assert all(e["outcome"] == "success" for e in detail["audit_events"])
    assert detail["audit_events"][0]["correlation_id"] == created["metadata"]["correlation_id"]


def test_get_echoes_the_correlation_id_header(client: TestClient) -> None:
    created = _generate(client)
    response = client.get(
        f"/v1/schedules/{created['proposal_id']}", headers={"Correlation-ID": "corr-get-1"}
    )
    assert response.status_code == 200
    assert response.headers["Correlation-ID"] == "corr-get-1"


# --- unknown / malformed ----------------------------------------------------------------------


def test_get_unknown_proposal_returns_404(client: TestClient) -> None:
    response = client.get(f"/v1/schedules/{uuid.uuid4()}")
    assert response.status_code == 404
    body = response.json()["error"]
    assert body["code"] == "PROPOSAL_NOT_FOUND"
    assert body["correlation_id"]


def test_get_non_uuid_path_returns_422_request_schema_invalid(client: TestClient) -> None:
    response = client.get("/v1/schedules/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


# --- legacy proposals (pre-migration rows) -----------------------------------------------------


def test_get_legacy_proposal_without_snapshot_still_returns_every_other_fact(
    client: TestClient, db_session: Session
) -> None:
    created = _generate(client)
    # Simulate a row persisted before routing snapshots existed: the proposal survives, its
    # snapshot row never did. Never backfilled (decision D5).
    db_session.query(RoutingSnapshotRow).delete()
    db_session.commit()

    detail = _get(client, created["proposal_id"])
    assert detail["routing_snapshot"] is None
    assert detail["schedule"] == created["schedule"]
    assert detail["explanation"] == created["explanation"]
    assert detail["metrics"]["scheduled_count"] == 1
    assert detail["validation"]["valid"] is True


# --- read-only guarantees ---------------------------------------------------------------------


def test_get_writes_no_rows_and_mutates_no_audit_state(
    client: TestClient, db_session: Session
) -> None:
    created = _generate(client)
    _approve(client, created)
    before = _row_counts(db_session)

    for _ in range(3):
        _get(client, created["proposal_id"])
    client.get(f"/v1/schedules/{uuid.uuid4()}")

    assert _row_counts(db_session) == before


def test_get_calls_no_travel_provider(client_factory: ClientFactory) -> None:
    provider = FakeTravelTimeProvider()
    client = client_factory(provider)
    created = _generate(client)
    calls = provider.call_count
    assert calls > 0

    _get(client, created["proposal_id"])
    _get(client, created["proposal_id"])
    assert provider.call_count == calls


def test_get_does_not_recompute_the_schedule(monkeypatch: object, client: TestClient) -> None:
    """The persisted schedule is returned even if the optimizer would now answer differently:
    the stored row is the source, never a re-run."""
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    created = _generate(client)

    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("GET must not run the scheduling pipeline")

    monkeypatch.setattr("dispatch_api.optimizer.schedule", explode)
    monkeypatch.setattr("dispatch_api.services.scheduling.schedule", explode)
    detail = _get(client, created["proposal_id"])
    assert detail["schedule"] == created["schedule"]
