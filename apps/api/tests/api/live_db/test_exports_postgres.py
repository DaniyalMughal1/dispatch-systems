"""Opt-in PostgreSQL verification for the exports stage's persistence/migration path
(docs/specs/exports.md section 28, requested before closing the stage).

Narrowly scoped: reuses the shared `postgres_url`/`migrated_postgres_session_factory` fixtures
from this directory's own conftest.py rather than a second integration harness. Skips cleanly
with no `DISPATCH_TEST_POSTGRES_URL` configured, never blocks default CI.

Proves what SQLite cannot: real Postgres foreign-key enforcement on `exports.proposal_id`/
`exports.approval_id` (SQLite's default-off FK enforcement can't prove either), and real
transaction rollback leaving no orphan `exports` row.
"""

import hashlib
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
from dispatch_api.api.persistence.models import ExportRow, IdempotencyRecordRow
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


def _approve(client: TestClient, proposal: dict[str, Any], key: str) -> None:
    response = client.post(
        f"/v1/schedules/{proposal['proposal_id']}/approve",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
            "note": None,
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201


def _export_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}/exports"


def _export_payload(proposal: dict[str, Any]) -> dict[str, Any]:
    return {
        "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
        "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
    }


def _approved_baseline(client: TestClient, key: str = "pg-approve") -> dict[str, Any]:
    baseline = _generate_baseline(client)
    _approve(client, baseline, key)
    return baseline


# --- item 1: migration upgrade -> downgrade -> upgrade -------------------------------------------


def test_migration_0003_to_0004_downgrade_then_upgrade_again(postgres_url: str) -> None:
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

    command.upgrade(config, "head")
    assert "exports" in _tables()

    # Explicit revision targets, never "-1"/"head"-relative: the chain now continues past 0004
    # (0005 routing_snapshots, 0006 organizations), so walking down to 0003 exercises every
    # later downgrade on real PostgreSQL too (the same maintenance rule earlier stages applied).
    command.downgrade(config, "0003")
    tables_after_downgrade = _tables()
    assert "exports" not in tables_after_downgrade
    assert "organizations" not in tables_after_downgrade
    assert "approvals" in tables_after_downgrade

    command.upgrade(config, "head")
    assert "exports" in _tables()

    engine.dispose()


# --- item 2/3: FK constraints are actually enforced by Postgres ----------------------------------


def test_exports_proposal_fk_is_enforced(
    migrated_postgres_session_factory: sessionmaker[Session],
) -> None:
    session = migrated_postgres_session_factory()
    try:
        row = ExportRow(
            export_id=uuid.uuid4(),
            proposal_id=uuid.uuid4(),  # does not exist in proposals
            approval_id=uuid.uuid4(),  # does not exist in approvals
            export_type="schedule_and_exceptions_zip",
            export_schema_version="v1",
            generated_at=datetime.now(UTC),
            correlation_id="corr",
            content_sha256="deadbeef",
            outcome="success",
        )
        session.add(row)
        with pytest.raises(IntegrityError):
            session.flush()
    finally:
        session.rollback()
        session.close()


def test_exports_approval_fk_is_enforced(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    baseline = _approved_baseline(postgres_client, key="pg-approval-fk")
    session = migrated_postgres_session_factory()
    try:
        row = ExportRow(
            export_id=uuid.uuid4(),
            proposal_id=uuid.UUID(baseline["proposal_id"]),
            approval_id=uuid.uuid4(),  # does not exist in approvals
            export_type="schedule_and_exceptions_zip",
            export_schema_version="v1",
            generated_at=datetime.now(UTC),
            correlation_id="corr",
            content_sha256="deadbeef",
            outcome="success",
        )
        session.add(row)
        with pytest.raises(IntegrityError):
            session.flush()
    finally:
        session.rollback()
        session.close()


# --- item 4/5: a successful export atomically persists, with the exact content hash --------------


def test_successful_export_persists_atomically_with_exact_content_hash(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    postgres_credential: SeededCredential,
) -> None:
    baseline = _approved_baseline(postgres_client, key="pg-export-success-approve")
    endpoint = _export_url(baseline["proposal_id"])

    response = postgres_client.post(
        endpoint,
        json=_export_payload(baseline),
        headers={"Idempotency-Key": "pg-export-success-key"},
    )
    assert response.status_code == 200

    session = migrated_postgres_session_factory()
    try:
        rows = (
            session.execute(
                select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(baseline["proposal_id"]))
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].content_sha256 == hashlib.sha256(response.content).hexdigest()
        assert rows[0].outcome == "success"

        idempotency_row = session.get(
            IdempotencyRecordRow,
            (postgres_credential.organization_id, "pg-export-success-key", endpoint),
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is True
    finally:
        session.close()


# --- item 6/7: idempotency replay and conflict ----------------------------------------------------


def test_same_key_same_command_replays_without_duplicating_on_postgres(
    postgres_client: TestClient, migrated_postgres_session_factory: sessionmaker[Session]
) -> None:
    baseline = _approved_baseline(postgres_client, key="pg-export-replay-approve")
    endpoint = _export_url(baseline["proposal_id"])
    payload = _export_payload(baseline)
    headers = {"Idempotency-Key": "pg-export-replay-key"}

    first = postgres_client.post(endpoint, json=payload, headers=headers)
    second = postgres_client.post(endpoint, json=payload, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.content == second.content

    session = migrated_postgres_session_factory()
    try:
        rows = (
            session.execute(
                select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(baseline["proposal_id"]))
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
    finally:
        session.close()


def test_same_key_different_command_conflicts_on_postgres(postgres_client: TestClient) -> None:
    baseline = _approved_baseline(postgres_client, key="pg-export-conflict-approve")
    endpoint = _export_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-export-conflict-key"}

    first = postgres_client.post(endpoint, json=_export_payload(baseline), headers=headers)
    second = postgres_client.post(
        endpoint,
        json={**_export_payload(baseline), "expected_proposal_fingerprint": "different-fp"},
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


# --- item 8: forced persistence failure leaves no orphan export/unsettled idempotency ------------


def test_persistence_failure_leaves_no_orphan_export_on_postgres(
    postgres_client: TestClient,
    migrated_postgres_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    postgres_credential: SeededCredential,
) -> None:
    def failing_insert_export(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage mid-persistence")

    monkeypatch.setattr("dispatch_api.api.routers.exports.insert_export", failing_insert_export)

    baseline = _approved_baseline(postgres_client, key="pg-export-rollback-approve")
    endpoint = _export_url(baseline["proposal_id"])
    headers = {"Idempotency-Key": "pg-export-rollback-key"}

    response = postgres_client.post(endpoint, json=_export_payload(baseline), headers=headers)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "EXPORT_PERSISTENCE_FAILED"

    session = migrated_postgres_session_factory()
    try:
        assert session.execute(select(ExportRow)).scalars().all() == []

        idempotency_row = session.get(
            IdempotencyRecordRow,
            (postgres_credential.organization_id, "pg-export-rollback-key", endpoint),
        )
        assert idempotency_row is not None
        assert idempotency_row.settled is False
    finally:
        session.close()

    monkeypatch.undo()
    retry = postgres_client.post(endpoint, json=_export_payload(baseline), headers=headers)
    assert retry.status_code == 200


# --- item 9: approved-only gate proven against real persisted Postgres data -----------------------


def test_unapproved_proposal_cannot_export_on_postgres(postgres_client: TestClient) -> None:
    baseline = _generate_baseline(postgres_client)

    response = postgres_client.post(
        _export_url(baseline["proposal_id"]),
        json=_export_payload(baseline),
        headers={"Idempotency-Key": "pg-export-unapproved-key"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_APPROVED"
