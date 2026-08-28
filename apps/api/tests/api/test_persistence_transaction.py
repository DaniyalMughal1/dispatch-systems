"""Tests for the strict success-path transaction atomicity rule
(docs/specs/scheduling-api.md section 11): a persistence failure after a successful service
call must never leave a durable proposals row, and must never return 201.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import ProposalRow

from .conftest import small_request_body


def test_persistence_failure_leaves_no_proposal_row(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session
) -> None:
    def failing_insert_proposal(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_proposal", failing_insert_proposal
    )

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PERSISTENCE_FAILED"
    assert db_session.query(ProposalRow).count() == 0


def test_persistence_failure_during_audit_write_also_rolls_back_proposal(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session
) -> None:
    def failing_insert_audit_event(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated audit write failure")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_audit_event", failing_insert_audit_event
    )

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PERSISTENCE_FAILED"
    assert db_session.query(ProposalRow).count() == 0


def test_successful_generate_leaves_exactly_one_proposal_row(
    client: TestClient, db_session: Session
) -> None:
    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 201
    assert db_session.query(ProposalRow).count() == 1
