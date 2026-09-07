"""Opt-in PostgreSQL verification for the approval-workflow persistence/migration path
(docs/specs/approval-workflow.md section 15/19, requested before closing the stage).

Narrowly scoped: reuses the shared `postgres_url`/`migrated_postgres_session_factory` fixtures
from this directory's own conftest.py (the same harness test_postgres_integration.py and
test_manual_overrides_postgres.py already use) rather than a second integration harness. Skips
cleanly with no `DISPATCH_TEST_POSTGRES_URL` configured, never blocks default CI.

Proves what SQLite cannot: real Postgres foreign-key enforcement and real UNIQUE-constraint
enforcement on `approvals.proposal_id` (SQLite's default-off FK enforcement, and a
UNIQUE-but-untested constraint, can't prove either), and real transaction rollback leaving no
orphan row across the tables a successful approval touches.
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
from dispatch_api.api.persistence.models import ApprovalRow, AuditEventRow, IdempotencyRecordRow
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


def _generate_baseline(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=conftest.small_request_body())
    assert response.status_code == 201
    result: dict[str, Any] = response.json()
    return result


def _approve_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}/approve"


def _approve_payload(proposal: dict[str, Any]) -> dict[str, Any]:
    return {
        "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
        "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
        "note": None,
    }


# --- items 1: migration upgrade -> downgrade -> upgrade -----------------------------------------


def test_migration_0002_to_0003_downgrade_then_upgrade_again(postgres_url: str) -> None:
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

    # Target the exact 0002<->0003 transition by explicit revision id rather than relying on
    # head/-1 -- head has moved past 0003 (the exports stage added migration 0004), so this test
    # must stay insulated from however many later migrations exist (same fix already applied to
    # test_manual_overrides_postgres.py's own analogous test when 0003 was added).
    command.upgrade(config, "0003")
    assert "approvals" in _tables()

    command.downgrade(config, "0002")
    tables_after_downgrade = _tables()
    assert "approvals" not in tables_after_downgrade
    assert "manual_overrides" in tables_after_downgrade

    command.upgrade(config, "0003")
    assert "approvals" in _tables()

    engine.dispose()


# --- item 2/3: FK and UNIQUE constraints are actually enforced by Postgres ----------------------


def test_approvals_foreign_key_is_enforced(
    migrated_postgres_session_factory: sessionmaker[Session],
) -> None:
    session = migrated_postgres_session_factory()
    try:
        row = ApprovalRow(
            approval_id=uuid.uuid4(),
            proposal_id=uuid.uuid4(),  # does not exist in proposals
            proposal_version=1,
            proposal_fingerprint="fp",
            input_fingerprint="input-fp",
            approved_at=datetime.now(UTC),
            correlation_id="corr",
            actor_id=None,
            note=None,
        )
        session.add(row)
        with pytest.raises(IntegrityError):
            session.flush()
    finally:
        session.rollback()
        session.close()


def test_approvals_proposal_id_unique_constraint_is_enforced(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    baseline = _generate_baseline(postgres_client)
    session = migrated_postgres_session_factory()
    try:
        first = ApprovalRow(
            approval_id=uuid.uuid4(),
            proposal_id=uuid.UUID(baseline["proposal_id"]),
            proposal_version=1,
            proposal_fingerprint=baseline["metadata"]["proposal_fingerprint"],
            input_fingerprint=baseline["metadata"]["input_fingerprint"],
            approved_at=datetime.now(UTC),
            correlation_id="corr-a",
            actor_id=None,
            note=None,
        )
        session.add(first)
        session.flush()
        session.commit()

        duplicate = ApprovalRow(
            approval_id=uuid.uuid4(),
            proposal_id=uuid.UUID(baseline["proposal_id"]),  # same proposal_id -- UNIQUE violation
            proposal_version=1,
            proposal_fingerprint=baseline["metadata"]["proposal_fingerprint"],
            input_fingerprint=baseline["metadata"]["input_fingerprint"],
            approved_at=datetime.now(UTC),
            correlation_id="corr-b",
            actor_id=None,
            note=None,
        )
        session.add(duplicate)
        with pytest.raises(IntegrityError):
            session.flush()
    finally:
        session.rollback()
        session.close()


# --- item 4: a successful approval atomically persists all rows ---------------------------------


def test_successful_approval_persists_atomically_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _approve_url(baseline["proposal_id"])

    response = postgres_client.post(
        endpoint, json=_approve_payload(baseline), headers={"Idempotency-Key": "pg-success-key"}
    )
    assert response.status_code == 201
    body = response.json()

    session = migrated_postgres_session_factory()
    try:
        approval_row = session.get(ApprovalRow, uuid.UUID(body["approval_id"]))
        assert approval_row is not None
        assert str(approval_row.proposal_id) == baseline["proposal_id"]

        audit_rows = (
            session.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "proposal_approved")
            )
            .scalars()
            .all()
        )
        assert len(audit_rows) == 1

        idempotency_row = session.get(
            IdempotencyRecordRow, (postgres_credential.organization_id, "pg-success-key", endpoint)
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is True
    finally:
        session.close()


# --- item 5/6: idempotency replay and conflict ---------------------------------------------------


def test_same_key_same_command_replays_on_postgres_without_duplicating(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _approve_url(baseline["proposal_id"])
    payload = _approve_payload(baseline)
    headers = {"Idempotency-Key": "pg-replay-key"}

    first = postgres_client.post(endpoint, json=payload, headers=headers)
    second = postgres_client.post(endpoint, json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["approval_id"] == second.json()["approval_id"]

    session = migrated_postgres_session_factory()
    try:
        approvals = session.execute(select(ApprovalRow)).scalars().all()
        assert len(approvals) == 1
    finally:
        session.close()


def test_same_key_different_command_conflicts_on_postgres(postgres_client: TestClient) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _approve_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-conflict-key"}

    first = postgres_client.post(
        endpoint,
        json={**_approve_payload(baseline), "note": "first"},
        headers=headers,
    )
    second = postgres_client.post(
        endpoint,
        json={**_approve_payload(baseline), "note": "second"},
        headers=headers,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


# --- item 7: duplicate approval conflict against real persisted Postgres data --------------------


def test_duplicate_approval_conflicts_on_postgres(postgres_client: TestClient) -> None:
    baseline = _generate_baseline(postgres_client)
    endpoint = _approve_url(baseline["proposal_id"])

    first = postgres_client.post(
        endpoint, json=_approve_payload(baseline), headers={"Idempotency-Key": "pg-dup-key-1"}
    )
    second = postgres_client.post(
        endpoint, json=_approve_payload(baseline), headers={"Idempotency-Key": "pg-dup-key-2"}
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "PROPOSAL_ALREADY_APPROVED"


# --- item 8: forced persistence failure rolls back with no orphan row ---------------------------


def test_persistence_failure_leaves_no_orphan_row_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    postgres_credential: SeededCredential,
) -> None:
    def failing_insert_approval(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage mid-persistence")

    monkeypatch.setattr(
        "dispatch_api.api.routers.approval.insert_approval", failing_insert_approval
    )

    baseline = _generate_baseline(postgres_client)
    endpoint = _approve_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-rollback-key"}

    response = postgres_client.post(endpoint, json=_approve_payload(baseline), headers=headers)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "APPROVAL_PERSISTENCE_FAILED"

    session = migrated_postgres_session_factory()
    try:
        assert session.execute(select(ApprovalRow)).scalars().all() == []

        idempotency_row = session.get(
            IdempotencyRecordRow, (postgres_credential.organization_id, "pg-rollback-key", endpoint)
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is False
        assert idempotency_row.proposal_id is None
    finally:
        session.close()

    monkeypatch.undo()
    retry = postgres_client.post(endpoint, json=_approve_payload(baseline), headers=headers)
    assert retry.status_code == 201


# --- item 9: exact approval check works against persisted Postgres data -------------------------


def test_check_proposal_approval_against_persisted_postgres_data(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    from dispatch_api.services.approval import check_proposal_approval
    from dispatch_api.services.approval_types import ApprovalFact, ApprovalId

    baseline = _generate_baseline(postgres_client)
    response = postgres_client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers={"Idempotency-Key": "pg-check-key"},
    )
    assert response.status_code == 201
    body = response.json()

    session = migrated_postgres_session_factory()
    try:
        row = session.get(ApprovalRow, uuid.UUID(body["approval_id"]))
        assert row is not None
        fact = ApprovalFact(
            approval_id=ApprovalId(row.approval_id),
            proposal_id=row.proposal_id,
            proposal_version=row.proposal_version,
            proposal_fingerprint=row.proposal_fingerprint,
            input_fingerprint=row.input_fingerprint,
            approved_at=row.approved_at,
            correlation_id=row.correlation_id,  # type: ignore[arg-type]
            actor_id=row.actor_id,
            note=row.note,
        )
        result = check_proposal_approval(
            fact,
            proposal_id=uuid.UUID(baseline["proposal_id"]),
            expected_proposal_fingerprint=baseline["metadata"]["proposal_fingerprint"],
            expected_input_fingerprint=baseline["metadata"]["input_fingerprint"],
        )
        assert result.valid is True
    finally:
        session.close()
