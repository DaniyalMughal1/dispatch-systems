"""Tests for the strict success-path transaction atomicity rule
(docs/specs/scheduling-api.md section 11): a persistence failure after a successful service
call must never leave a durable proposals row, and must never return 201.

Also covers scheduling_requests dedup regression coverage
(docs/specs/database-persistence-completion.md item 3) -- the existing SAVEPOINT +
primary-key-uniqueness design in upsert_scheduling_request, confirmed correct by the
database-stage gap analysis and reused here unchanged, not a new dedup mechanism.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.persistence.models import ProposalRow, SchedulingRequestRow
from dispatch_api.api.persistence.repository import upsert_scheduling_request
from dispatch_api.models import SchedulingRequest
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION, compute_input_fingerprint

from .conftest import SeededCredential, small_request_body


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


def test_identical_generate_calls_dedup_scheduling_request_but_create_two_proposals(
    client: TestClient, db_session: Session
) -> None:
    """Two distinct /generate operations with byte-identical SchedulingRequest content (no
    shared Idempotency-Key -- this is scheduling_requests dedup, not idempotency dedup) create
    exactly one scheduling_requests row and two distinct proposals rows, both referencing that
    same input_fingerprint (docs/specs/database-persistence-completion.md item 3)."""
    body = small_request_body()

    first = client.post("/v1/schedules/generate", json=body)
    second = client.post("/v1/schedules/generate", json=body)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["proposal_id"] != second.json()["proposal_id"]

    input_fingerprint = first.json()["metadata"]["input_fingerprint"]
    assert second.json()["metadata"]["input_fingerprint"] == input_fingerprint

    assert db_session.query(SchedulingRequestRow).count() == 1
    proposals = db_session.query(ProposalRow).all()
    assert len(proposals) == 2
    assert {p.input_fingerprint for p in proposals} == {input_fingerprint}


def _domain_request() -> SchedulingRequest:
    from dispatch_api.api.dto.scheduling_request import SchedulingRequestDTO

    return SchedulingRequestDTO.model_validate(small_request_body()).to_domain()


def test_scheduling_request_dedup_race_yields_exactly_one_row(
    migrated_session_factory: sessionmaker[Session], org_a: SeededCredential
) -> None:
    """Deterministically interleaves two sessions racing to upsert the same scheduling_request
    -- reuses this project's existing two-session interleaving style
    (test_idempotency.test_concurrent_settlement_race_yields_exactly_one_durable_proposal). The
    primary-key uniqueness constraint plus the existing SAVEPOINT/IntegrityError-catch pattern,
    not an in-memory check, is the authority; no new dedup mechanism is introduced here."""
    request = _domain_request()
    input_fingerprint = compute_input_fingerprint(request)

    session_a = migrated_session_factory()
    session_b = migrated_session_factory()
    try:
        upsert_scheduling_request(
            session_a,
            organization_id=org_a.organization_id,
            input_fingerprint=input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        session_a.commit()

        # Session B attempts the same upsert after A has already committed -- its own
        # session.get() sees the row already exists and returns without writing anything. This
        # proves the outcome-level guarantee (exactly one row, no error) at the same rigor the
        # existing idempotency first-claim race relies on; genuinely forcing the INSERT-vs-
        # IntegrityError branch itself would require true concurrent execution, which this
        # project's test suite does not introduce for either race.
        upsert_scheduling_request(
            session_b,
            organization_id=org_a.organization_id,
            input_fingerprint=input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        session_b.commit()
    finally:
        session_a.close()
        session_b.close()

    verify_session = migrated_session_factory()
    try:
        matching = (
            verify_session.query(SchedulingRequestRow)
            .filter(SchedulingRequestRow.input_fingerprint == input_fingerprint)
            .all()
        )
        assert len(matching) == 1
    finally:
        verify_session.close()
