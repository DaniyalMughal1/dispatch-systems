"""Opt-in PostgreSQL verification for the manual-overrides persistence/migration path
(docs/specs/manual-overrides.md's PostgreSQL verification requirement, requested before closing
the manual-overrides stage).

Narrowly scoped: reuses the shared `postgres_url`/`migrated_postgres_session_factory` fixtures
from this directory's own conftest.py (the same harness test_postgres_integration.py already
uses) rather than building a second integration harness. Skips cleanly with no
`DISPATCH_TEST_POSTGRES_URL` configured, never blocks default CI.

Proves what SQLite cannot: real Postgres foreign-key enforcement on `manual_overrides` (SQLite's
default-off FK enforcement would silently accept a dangling reference) and real transaction
rollback leaving no orphan row across the four tables a successful override touches.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.persistence.models import (
    AuditEventRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    ProposalRow,
)
from dispatch_api.api.persistence.session import build_engine
from tests.api.conftest import SeededCredential
from tests.fakes import FakeTravelTimeProvider

from .. import conftest

pytestmark = pytest.mark.live_db

_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "migrations"
)
_ALEMBIC_INI = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "alembic.ini"
)


@pytest.fixture
def postgres_client(
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> Iterator[TestClient]:
    """Mirrors tests/api/conftest.py's own `client` fixture exactly, wired to the live Postgres
    session factory instead of SQLite."""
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


def _generate_baseline(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=conftest.small_request_body())
    assert response.status_code == 201
    result: dict[str, Any] = response.json()
    return result


def _override_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}/overrides/simulate"


def _pickup_window_change(trip_id: str = "trip-1") -> dict[str, Any]:
    return {
        "change_type": "trip_pickup_window",
        "trip_id": trip_id,
        "new_pickup_window": {
            "start": "2026-05-01T10:00:00+00:00",
            "end": "2026-05-01T11:00:00+00:00",
        },
    }


# --- items 1-3: 0001 -> 0002 -> 0001 -> 0002 on a real Postgres instance ------------------------


def test_migration_0001_to_0002_downgrade_then_upgrade_again(postgres_url: str) -> None:
    engine = build_engine(postgres_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    config = Config(_ALEMBIC_INI)
    config.set_main_option("script_location", _MIGRATIONS_DIR)
    config.set_main_option("sqlalchemy.url", postgres_url)

    def _tables() -> set[str]:
        with engine.connect() as conn:
            return {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema='public'"
                    )
                )
            }

    # Targets the exact 0001<->0002 transition by explicit revision id, not "head"/"-1" -- head
    # has moved past 0002 since this test was written (0003 added approvals), and this test must
    # stay insulated from however many later migrations exist.

    # 1. 0001 -> 0002.
    command.upgrade(config, "0002")
    tables_after_0002 = _tables()
    assert "manual_overrides" in tables_after_0002
    assert {"scheduling_requests", "proposals", "idempotency_records", "audit_events"} <= (
        tables_after_0002
    )

    # 2. 0002 -> 0001 removes manual_overrides only.
    command.downgrade(config, "0001")
    tables_after_downgrade = _tables()
    assert "manual_overrides" not in tables_after_downgrade
    assert {"scheduling_requests", "proposals", "idempotency_records", "audit_events"} <= (
        tables_after_downgrade
    )

    # 3. 0001 -> 0002 again.
    command.upgrade(config, "0002")
    assert "manual_overrides" in _tables()

    engine.dispose()


# --- item 4: manual_overrides FKs to proposals are real, Postgres-enforced constraints ----------


def test_manual_overrides_foreign_keys_are_enforced(
    migrated_postgres_session_factory: sessionmaker[Session],
) -> None:
    session = migrated_postgres_session_factory()
    try:
        row = ManualOverrideRow(
            override_id=uuid.uuid4(),
            baseline_proposal_id=uuid.uuid4(),  # does not exist in proposals
            baseline_proposal_fingerprint="fp",
            resulting_simulation_proposal_id=uuid.uuid4(),  # does not exist in proposals
            submitted_at=datetime.now(UTC),
            correlation_id="corr",
            actor_id=None,
            reason=None,
            override_command_json=[],
            outcome="success",
            error_code=None,
        )
        session.add(row)
        with pytest.raises(IntegrityError):
            session.flush()
    finally:
        session.rollback()
        session.close()


# --- item 5: a successful override atomically persists all four rows ----------------------------


def test_successful_override_persists_atomically_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _override_url(baseline["proposal_id"])

    response = postgres_client.post(
        endpoint,
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
            "reason": "postgres verification",
        },
        headers={"Idempotency-Key": "pg-success-key"},
    )
    assert response.status_code == 201
    body = response.json()

    session = migrated_postgres_session_factory()
    try:
        override_row = session.get(ManualOverrideRow, uuid.UUID(body["override_id"]))
        assert override_row is not None
        assert override_row.outcome == "success"
        assert override_row.error_code is None
        assert str(override_row.baseline_proposal_id) == baseline["proposal_id"]
        assert (
            str(override_row.resulting_simulation_proposal_id)
            == (body["simulation_proposal"]["proposal_id"])
        )

        proposal_row = session.get(
            ProposalRow, uuid.UUID(body["simulation_proposal"]["proposal_id"])
        )
        assert proposal_row is not None
        assert proposal_row.kind == "simulated"

        audit_rows = (
            session.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "manual_override_simulated")
            )
            .scalars()
            .all()
        )
        assert len(audit_rows) == 1
        assert audit_rows[0].outcome == "success"

        idempotency_row = session.get(
            IdempotencyRecordRow, (postgres_credential.organization_id, "pg-success-key", endpoint)
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is True
    finally:
        session.close()


# --- item 6: same key + same command replays without duplicating --------------------------------


def test_same_key_same_command_replays_on_postgres_without_duplicating(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _override_url(baseline["proposal_id"])
    payload = {
        "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
        "changes": [_pickup_window_change()],
    }
    headers = {"Idempotency-Key": "pg-replay-key"}

    first = postgres_client.post(endpoint, json=payload, headers=headers)
    second = postgres_client.post(endpoint, json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["override_id"] == second.json()["override_id"]
    assert (
        first.json()["simulation_proposal"]["proposal_id"]
        == second.json()["simulation_proposal"]["proposal_id"]
    )

    session = migrated_postgres_session_factory()
    try:
        override_count = session.execute(select(ManualOverrideRow)).scalars().all()
        simulated_proposals = (
            session.execute(select(ProposalRow).where(ProposalRow.kind == "simulated"))
            .scalars()
            .all()
        )
        assert len(override_count) == 1
        assert len(simulated_proposals) == 1
    finally:
        session.close()


# --- item 7: same key + different command returns the approved conflict behavior ----------------


def test_same_key_different_command_conflicts_on_postgres(postgres_client: TestClient) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _override_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-conflict-key"}

    first = postgres_client.post(
        endpoint,
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=headers,
    )
    second = postgres_client.post(
        endpoint,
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


# --- item 8: persistence failure rolls back with no orphan row ----------------------------------


def test_persistence_failure_leaves_no_orphan_row_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    postgres_credential: SeededCredential,
) -> None:
    def failing_insert_manual_override(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage mid-persistence")

    monkeypatch.setattr(
        "dispatch_api.api.routers.overrides.insert_manual_override", failing_insert_manual_override
    )

    baseline = _generate_baseline(postgres_client)
    endpoint = _override_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-rollback-key"}

    response = postgres_client.post(
        endpoint,
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=headers,
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PERSISTENCE_FAILED"

    session = migrated_postgres_session_factory()
    try:
        assert session.execute(select(ManualOverrideRow)).scalars().all() == []
        simulated_proposals = (
            session.execute(select(ProposalRow).where(ProposalRow.kind == "simulated"))
            .scalars()
            .all()
        )
        assert simulated_proposals == []  # insert_proposal's own row rolled back too

        # The idempotency claim itself committed before the failing persistence block ran (by
        # design -- docs/specs/scheduling-api.md section 9), so the row exists but must remain
        # unsettled: no orphan *settled* state pointing at a proposal/override that don't exist.
        idempotency_row = session.get(
            IdempotencyRecordRow, (postgres_credential.organization_id, "pg-rollback-key", endpoint)
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is False
        assert idempotency_row.proposal_id is None
    finally:
        session.close()

    monkeypatch.undo()
    retry = postgres_client.post(
        endpoint,
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [_pickup_window_change()],
        },
        headers=headers,
    )
    assert retry.status_code == 201
