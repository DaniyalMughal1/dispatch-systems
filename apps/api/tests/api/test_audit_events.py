"""Tests for audit-event writes and the failure-observation best-effort rule
(docs/specs/scheduling-api.md sections 10, 11).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import AuditEventRow

from .conftest import first_trip, small_request_body


def test_successful_generate_writes_one_success_audit_row(
    client: TestClient, db_session: Session
) -> None:
    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 201
    rows = db_session.query(AuditEventRow).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.event_type == "schedule_generate_succeeded"
    assert row.outcome == "success"
    assert row.caller_type == "http_api"
    assert row.actor_id == "org-a-operator"  # the authenticated credential's actor label
    assert row.proposal_id is not None
    assert row.error_code is None


def test_iv_failure_writes_one_failure_audit_row_with_no_proposal(
    client: TestClient, db_session: Session
) -> None:
    body = small_request_body()
    first_trip(body)["passenger_count"] = 0

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    rows = db_session.query(AuditEventRow).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.outcome == "failure"
    assert row.proposal_id is None
    assert row.error_code == "SCHEDULE_COMMAND_INVALID"
    assert row.actor_id == "org-a-operator"


def test_audit_write_failure_on_definitive_client_error_does_not_change_the_response(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    """Failure-observation auditing is best-effort: if the audit write itself fails, the
    original, already-determined 422 must reach the caller unchanged -- never turned into a
    misleading 500 (docs/specs/scheduling-api.md section 11)."""

    def failing_insert_audit_event(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated audit-store outage")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_audit_event", failing_insert_audit_event
    )

    body = small_request_body()
    first_trip(body)["passenger_count"] = 0

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SCHEDULE_COMMAND_INVALID"


def test_compare_success_writes_audit_row_with_no_proposal_id(
    client: TestClient, db_session: Session
) -> None:
    body = small_request_body()
    baseline = client.post("/v1/schedules/generate", json=body).json()
    db_session.query(AuditEventRow).delete()
    db_session.commit()

    response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": baseline["proposal_id"],
        },
    )

    assert response.status_code == 200
    rows = db_session.query(AuditEventRow).all()
    assert len(rows) == 1
    assert rows[0].event_type == "schedule_compare_succeeded"
    assert rows[0].outcome == "success"
    assert rows[0].proposal_id is None
