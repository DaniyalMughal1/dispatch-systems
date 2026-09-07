"""Opt-in PostgreSQL verification for the MVP pilot-readiness end-to-end workflow
(docs/specs/pilot-readiness.md section 13). Skips cleanly with no `DISPATCH_TEST_POSTGRES_URL`
configured, never blocks default CI -- same precedent as every other `live_db` test.

Proves the full supported workflow's persistence continuity -- SchedulingRequest -> proposal ->
manual override -> candidate proposal -> approval -> export -> audit -> idempotency -- against a
real PostgreSQL instance, through the real HTTP API and real repository/application code paths
(never manually constructed rows). The exhaustive per-step behavioral assertions (exact schedule
shape, error envelopes, formula-injection checks, etc.) already live in test_pilot_e2e.py's
SQLite-backed test; this file's job is continuity on the real production database engine, not a
second copy of that behavioral coverage.
"""

import hashlib
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import sample_data
from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.dto.scheduling_request import scheduling_request_dto
from dispatch_api.api.persistence.models import (
    ApprovalRow,
    AuditEventRow,
    ExportRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    ProposalRow,
    SchedulingRequestRow,
)
from tests.api.conftest import SeededCredential
from tests.fakes import FakeTravelTimeProvider

pytestmark = pytest.mark.live_db

_OVERRIDE_TARGET_TRIP_ID = "pilot-trip-9"
_OVERRIDE_NEW_WINDOW = {
    "start": "2026-03-05T12:00:00+00:00",
    "end": "2026-03-05T12:30:00+00:00",
}


@pytest.fixture
def postgres_client(
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> Iterator[TestClient]:
    """Mirrors tests/api/conftest.py's own `client` fixture, wired to the live Postgres session
    factory instead of SQLite."""
    app = create_app()

    def _get_db_session() -> Iterator[Session]:
        session = migrated_postgres_session_factory()
        try:
            yield session
        finally:
            session.close()

    def _get_travel_time_provider() -> FakeTravelTimeProvider:
        return FakeTravelTimeProvider()

    app.dependency_overrides[get_db_session] = _get_db_session
    app.dependency_overrides[get_travel_time_provider] = _get_travel_time_provider
    with TestClient(app, raise_server_exceptions=False) as test_client:
        test_client.headers.update(postgres_credential.headers)
        yield test_client


def _pilot_request_body() -> dict[str, Any]:
    dataset = sample_data.load_dataset("pilot")
    return scheduling_request_dto(dataset.request).model_dump(mode="json")


def test_pilot_workflow_persistence_continuity_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> None:
    generate_response = postgres_client.post("/v1/schedules/generate", json=_pilot_request_body())
    assert generate_response.status_code == 201, generate_response.text
    baseline = generate_response.json()
    baseline_id = baseline["proposal_id"]

    override_response = postgres_client.post(
        f"/v1/schedules/{baseline_id}/overrides/simulate",
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_pickup_window",
                    "trip_id": _OVERRIDE_TARGET_TRIP_ID,
                    "new_pickup_window": _OVERRIDE_NEW_WINDOW,
                }
            ],
            "reason": "pilot readiness PostgreSQL continuity check",
        },
        headers={"Idempotency-Key": "pilot-pg-override-key"},
    )
    assert override_response.status_code == 201, override_response.text
    candidate = override_response.json()["simulation_proposal"]
    candidate_id = candidate["proposal_id"]

    approve_response = postgres_client.post(
        f"/v1/schedules/{candidate_id}/approve",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
            "note": "pilot readiness PostgreSQL continuity check",
        },
        headers={"Idempotency-Key": "pilot-pg-approve-key"},
    )
    assert approve_response.status_code == 201, approve_response.text
    approval = approve_response.json()

    export_response = postgres_client.post(
        f"/v1/schedules/{candidate_id}/exports",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "pilot-pg-export-key"},
    )
    assert export_response.status_code == 200, export_response.text
    content_sha256 = hashlib.sha256(export_response.content).hexdigest()

    session = migrated_postgres_session_factory()
    try:
        assert (
            session.get(
                SchedulingRequestRow,
                (postgres_credential.organization_id, baseline["metadata"]["input_fingerprint"]),
            )
            is not None
        )

        proposal_rows = session.execute(select(ProposalRow)).scalars().all()
        assert {str(p.proposal_id) for p in proposal_rows} == {baseline_id, candidate_id}

        override_rows = session.execute(select(ManualOverrideRow)).scalars().all()
        assert len(override_rows) == 1
        assert str(override_rows[0].baseline_proposal_id) == baseline_id
        assert str(override_rows[0].resulting_simulation_proposal_id) == candidate_id

        approval_row = session.get(ApprovalRow, uuid.UUID(approval["approval_id"]))
        assert approval_row is not None
        assert str(approval_row.proposal_id) == candidate_id

        export_rows = (
            session.execute(
                select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(candidate_id))
            )
            .scalars()
            .all()
        )
        assert len(export_rows) == 1
        assert export_rows[0].content_sha256 == content_sha256
        assert str(export_rows[0].approval_id) == approval["approval_id"]

        audit_event_types = {
            row.event_type for row in session.execute(select(AuditEventRow)).scalars().all()
        }
        assert {"proposal_approved", "schedule_exported"} <= audit_event_types

        settled_keys = {
            row.idempotency_key
            for row in session.execute(select(IdempotencyRecordRow)).scalars().all()
            if row.settled
        }
        assert {
            "pilot-pg-override-key",
            "pilot-pg-approve-key",
            "pilot-pg-export-key",
        } <= settled_keys
    finally:
        session.close()
