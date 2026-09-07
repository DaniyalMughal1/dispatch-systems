"""Opt-in PostgreSQL integration test (docs/specs/scheduling-api.md sections 9, 15, D9).

Mirrors the existing `live_provider` opt-in-marker precedent exactly: skips cleanly with no
`DISPATCH_TEST_POSTGRES_URL` configured, never blocks default CI. Proves what SQLite cannot:
real Postgres migration application and real database-level locking/atomicity for the
idempotency settlement race.
"""

import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.dto.scheduling_request import SchedulingRequestDTO
from dispatch_api.api.persistence.models import AuditEventRow, ProposalRow
from dispatch_api.api.persistence.repository import (
    claim_idempotency_key,
    get_settled_idempotency_record,
    insert_audit_event,
    insert_proposal,
    settle_idempotency_key,
    upsert_scheduling_request,
)
from dispatch_api.api.persistence.session import build_engine
from dispatch_api.models import SchedulingRequest
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION, compute_input_fingerprint
from dispatch_api.services.scheduling import generate_schedule, simulate_schedule
from dispatch_api.services.types import ScheduleCommand
from tests.api.conftest import SeededCredential
from tests.fakes import FakeTravelTimeProvider

from .. import conftest

pytestmark = pytest.mark.live_db

# postgres_url/migrated_postgres_session_factory fixtures now live in this directory's own
# conftest.py, shared with test_manual_overrides_postgres.py -- not duplicated here.
_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "migrations"
)
_ALEMBIC_INI = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "alembic.ini"
)


def _domain_request() -> SchedulingRequest:
    return SchedulingRequestDTO.model_validate(conftest.small_request_body()).to_domain()


def test_migration_applies_cleanly_to_a_clean_postgres_database(postgres_url: str) -> None:
    engine = build_engine(postgres_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    config = Config(_ALEMBIC_INI)
    config.set_main_option("script_location", _MIGRATIONS_DIR)
    config.set_main_option("sqlalchemy.url", postgres_url)
    command.upgrade(config, "head")

    with engine.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            )
        }
    assert {
        "scheduling_requests",
        "proposals",
        "idempotency_records",
        "audit_events",
        "manual_overrides",
        "routing_snapshots",
        "organizations",
        "api_credentials",
    } <= tables
    engine.dispose()


def test_generate_persistence_transaction_succeeds(
    migrated_postgres_session_factory: sessionmaker[Session], postgres_credential: SeededCredential
) -> None:
    session = migrated_postgres_session_factory()
    try:
        request = _domain_request()
        result = generate_schedule(ScheduleCommand(request=request), FakeTravelTimeProvider())

        upsert_scheduling_request(
            session,
            organization_id=postgres_credential.organization_id,
            input_fingerprint=result.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        proposal_id = uuid.uuid4()
        insert_proposal(
            session,
            organization_id=postgres_credential.organization_id,
            proposal_id=proposal_id,
            kind="generated",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
            objective_set=result.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version="v1",
            correlation_id=str(result.metadata.correlation_id),
            canonical_schedule_json={"stub": True},
            canonical_explanation_json={"stub": True},
        )
        insert_audit_event(
            session,
            organization_id=postgres_credential.organization_id,
            actor_id=postgres_credential.actor_id,
            event_type="schedule_generate_succeeded",
            correlation_id=str(result.metadata.correlation_id),
            api_version="v1",
            outcome="success",
            proposal_id=proposal_id,
        )
        session.commit()

        assert session.query(ProposalRow).count() == 1
        assert session.query(AuditEventRow).count() == 1
    finally:
        session.close()


def test_simulate_persistence_transaction_succeeds(
    migrated_postgres_session_factory: sessionmaker[Session], postgres_credential: SeededCredential
) -> None:
    session = migrated_postgres_session_factory()
    try:
        request = _domain_request()
        result = simulate_schedule(ScheduleCommand(request=request), FakeTravelTimeProvider())

        upsert_scheduling_request(
            session,
            organization_id=postgres_credential.organization_id,
            input_fingerprint=result.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        proposal_id = uuid.uuid4()
        insert_proposal(
            session,
            organization_id=postgres_credential.organization_id,
            proposal_id=proposal_id,
            kind="simulated",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
            objective_set=result.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version="v1",
            correlation_id=str(result.metadata.correlation_id),
            canonical_schedule_json={"stub": True},
            canonical_explanation_json={"stub": True},
        )
        session.commit()

        row = session.get(ProposalRow, proposal_id)
        assert row is not None
        assert row.kind == "simulated"
    finally:
        session.close()


def test_idempotency_uniqueness_conflict_and_race_behavior(
    migrated_postgres_session_factory: sessionmaker[Session], postgres_credential: SeededCredential
) -> None:
    """proposal_id on idempotency_records is a real foreign key against proposals (enforced by
    Postgres, unlike SQLite's default-off FK enforcement) -- each side's own proposal row must
    exist before that side attempts to settle, exactly matching the real code path in
    routers/schedules.py (insert_proposal always precedes settle_idempotency_key)."""
    request = _domain_request()
    input_fingerprint = compute_input_fingerprint(request)
    key, endpoint = "pg-race-key", "/v1/schedules/generate"

    session_a = migrated_postgres_session_factory()
    session_b = migrated_postgres_session_factory()
    try:
        assert (
            claim_idempotency_key(
                session_a,
                organization_id=postgres_credential.organization_id,
                idempotency_key=key,
                endpoint=endpoint,
                request_input_fingerprint=input_fingerprint,
            )
            is None
        )
        session_a.commit()

        # A second claim for the same, still-unsettled key must not insert a duplicate row --
        # the (idempotency_key, endpoint) primary key is the real Postgres-enforced constraint.
        assert (
            claim_idempotency_key(
                session_b,
                organization_id=postgres_credential.organization_id,
                idempotency_key=key,
                endpoint=endpoint,
                request_input_fingerprint=input_fingerprint,
            )
            is None
        )
        session_b.commit()

        result_a = generate_schedule(ScheduleCommand(request=request), FakeTravelTimeProvider())
        upsert_scheduling_request(
            session_a,
            organization_id=postgres_credential.organization_id,
            input_fingerprint=result_a.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        proposal_id_a = uuid.uuid4()
        insert_proposal(
            session_a,
            organization_id=postgres_credential.organization_id,
            proposal_id=proposal_id_a,
            kind="generated",
            input_fingerprint=result_a.metadata.input_fingerprint,
            proposal_fingerprint=result_a.metadata.proposal_fingerprint,
            objective_set=result_a.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version="v1",
            correlation_id=str(result_a.metadata.correlation_id),
            canonical_schedule_json={"stub": "a"},
            canonical_explanation_json={"stub": "a"},
        )
        won_a = settle_idempotency_key(
            session_a,
            organization_id=postgres_credential.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            response_status=201,
            response_body_json={"proposal_id": str(proposal_id_a)},
            proposal_id=proposal_id_a,
        )
        assert won_a is True
        session_a.commit()

        result_b = generate_schedule(ScheduleCommand(request=request), FakeTravelTimeProvider())
        upsert_scheduling_request(
            session_b,
            organization_id=postgres_credential.organization_id,
            input_fingerprint=result_b.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        proposal_id_b = uuid.uuid4()
        insert_proposal(
            session_b,
            organization_id=postgres_credential.organization_id,
            proposal_id=proposal_id_b,
            kind="generated",
            input_fingerprint=result_b.metadata.input_fingerprint,
            proposal_fingerprint=result_b.metadata.proposal_fingerprint,
            objective_set=result_b.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version="v1",
            correlation_id=str(result_b.metadata.correlation_id),
            canonical_schedule_json={"stub": "b"},
            canonical_explanation_json={"stub": "b"},
        )
        won_b = settle_idempotency_key(
            session_b,
            organization_id=postgres_credential.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            response_status=201,
            response_body_json={"proposal_id": str(proposal_id_b)},
            proposal_id=proposal_id_b,
        )
        assert won_b is False
        session_b.rollback()  # B's own proposal insert must never survive

        settled = get_settled_idempotency_record(
            session_b,
            organization_id=postgres_credential.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
        )
        assert settled is not None
        assert settled.proposal_id == proposal_id_a
    finally:
        session_a.close()
        session_b.close()


def test_audit_and_proposal_transaction_atomicity(
    migrated_postgres_session_factory: sessionmaker[Session], postgres_credential: SeededCredential
) -> None:
    """A forced mid-transaction failure leaves zero rows -- real Postgres transaction
    rollback, not SQLite's coarser locking, is the authority here."""
    session = migrated_postgres_session_factory()
    try:
        request = _domain_request()
        result = generate_schedule(ScheduleCommand(request=request), FakeTravelTimeProvider())

        upsert_scheduling_request(
            session,
            organization_id=postgres_credential.organization_id,
            input_fingerprint=result.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        insert_proposal(
            session,
            organization_id=postgres_credential.organization_id,
            proposal_id=uuid.uuid4(),
            kind="generated",
            input_fingerprint=result.metadata.input_fingerprint,
            proposal_fingerprint=result.metadata.proposal_fingerprint,
            objective_set=result.metadata.objective_set,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
            api_version="v1",
            correlation_id=str(result.metadata.correlation_id),
            canonical_schedule_json={"stub": True},
            canonical_explanation_json={"stub": True},
        )
        # Simulate the audit write failing -- roll back instead of committing.
        session.rollback()

        assert session.query(ProposalRow).count() == 0
        assert session.query(AuditEventRow).count() == 0
    finally:
        session.close()
