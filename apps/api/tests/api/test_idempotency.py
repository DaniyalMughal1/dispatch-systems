"""Idempotency tests, including race handling (docs/specs/scheduling-api.md sections 9, 15).

The concurrency test deterministically interleaves two separate Session objects bound to the
same database rather than using real OS threads against a live server -- SQLite's coarse
file-level locking makes genuine multi-threaded timing flaky without extra tuning (WAL mode,
busy_timeout). Interleaving two sessions by hand exercises the actual database-level race-
detection mechanism (the conditional UPDATE ... WHERE settled = false) deterministically, which
is the real authority this design relies on -- not a stand-in for it. The opt-in live_db suite
additionally proves the same behavior against real PostgreSQL under real concurrent connections.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.persistence.repository import (
    claim_idempotency_key,
    get_settled_idempotency_record,
    insert_proposal,
    settle_idempotency_key,
    upsert_scheduling_request,
)
from dispatch_api.models import SchedulingRequest
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION, compute_input_fingerprint
from dispatch_api.services.scheduling import generate_schedule
from dispatch_api.services.types import ScheduleCommand
from tests.fakes import FakeTravelTimeProvider

from .conftest import SeededCredential, first_trip, small_request_body


def test_same_key_same_body_replays_without_recomputation(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    call_count = 0
    real_generate = generate_schedule

    def counting_generate(command: object, provider: object):  # type: ignore[no-untyped-def]
        nonlocal call_count
        call_count += 1
        return real_generate(command, provider)  # type: ignore[arg-type]

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", counting_generate)

    body = small_request_body()
    headers = {"Idempotency-Key": "key-1"}

    first = client.post("/v1/schedules/generate", json=body, headers=headers)
    second = client.post("/v1/schedules/generate", json=body, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["proposal_id"] == second.json()["proposal_id"]
    assert call_count == 1


def test_same_key_different_body_returns_409(client: TestClient) -> None:
    headers = {"Idempotency-Key": "key-2"}
    body_a = small_request_body()
    body_b = small_request_body()
    first_trip(body_b)["passenger_count"] = 2

    first = client.post("/v1/schedules/generate", json=body_a, headers=headers)
    second = client.post("/v1/schedules/generate", json=body_b, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_no_idempotency_key_always_creates_a_new_proposal(client: TestClient) -> None:
    body = small_request_body()

    first = client.post("/v1/schedules/generate", json=body)
    second = client.post("/v1/schedules/generate", json=body)

    assert first.json()["proposal_id"] != second.json()["proposal_id"]


def test_unsettled_claim_after_persistence_failure_allows_retry(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def failing_insert_proposal(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_proposal", failing_insert_proposal
    )

    headers = {"Idempotency-Key": "key-3"}
    body = small_request_body()

    first = client.post("/v1/schedules/generate", json=body, headers=headers)
    assert first.status_code == 500
    assert first.json()["error"]["code"] == "PERSISTENCE_FAILED"

    monkeypatch.undo()

    second = client.post("/v1/schedules/generate", json=body, headers=headers)
    assert second.status_code == 201


def _domain_request() -> SchedulingRequest:
    from dispatch_api.api.dto.scheduling_request import SchedulingRequestDTO

    return SchedulingRequestDTO.model_validate(small_request_body()).to_domain()


def test_concurrent_settlement_race_yields_exactly_one_durable_proposal(
    migrated_session_factory: sessionmaker[Session], org_a: SeededCredential
) -> None:
    """Deterministically interleaves two sessions racing to settle the same idempotency key --
    the database-level conditional UPDATE, not an in-memory guard, must ensure exactly one
    proposal is ever durably visible and both callers see the identical response."""
    request = _domain_request()
    input_fingerprint = compute_input_fingerprint(request)
    provider = FakeTravelTimeProvider()
    key, endpoint = "race-key", "/v1/schedules/generate"

    session_a = migrated_session_factory()
    session_b = migrated_session_factory()
    try:
        # Both requests observe "not claimed yet" and each claims/creates the placeholder --
        # session A claims first and commits, session B's claim then finds it already
        # unsettled (never inserts a second placeholder).
        replay_a = claim_idempotency_key(
            session_a,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            request_input_fingerprint=input_fingerprint,
        )
        session_a.commit()
        assert replay_a is None

        replay_b = claim_idempotency_key(
            session_b,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            request_input_fingerprint=input_fingerprint,
        )
        session_b.commit()
        assert replay_b is None

        # Both independently compute the same deterministic result and attempt to persist it.
        result_a = generate_schedule(ScheduleCommand(request=request), provider)
        result_b = generate_schedule(ScheduleCommand(request=request), provider)
        proposal_id_a = uuid.uuid4()
        proposal_id_b = uuid.uuid4()

        upsert_scheduling_request(
            session_a,
            organization_id=org_a.organization_id,
            input_fingerprint=result_a.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        insert_proposal(
            session_a,
            organization_id=org_a.organization_id,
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
        # Session A wins the settlement race (its UPDATE runs and commits first).
        won_a = settle_idempotency_key(
            session_a,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            response_status=201,
            response_body_json={"proposal_id": str(proposal_id_a)},
            proposal_id=proposal_id_a,
        )
        assert won_a is True
        session_a.commit()

        upsert_scheduling_request(
            session_b,
            organization_id=org_a.organization_id,
            input_fingerprint=result_b.metadata.input_fingerprint,
            request=request,
            fingerprint_schema_version=FINGERPRINT_SCHEMA_VERSION,
        )
        insert_proposal(
            session_b,
            organization_id=org_a.organization_id,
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
        # Session B's settlement attempt must lose -- A already flipped settled=true.
        won_b = settle_idempotency_key(
            session_b,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=endpoint,
            response_status=201,
            response_body_json={"proposal_id": str(proposal_id_b)},
            proposal_id=proposal_id_b,
        )
        assert won_b is False
        session_b.rollback()  # B's own proposal insert must never survive

        settled = get_settled_idempotency_record(
            session_b, organization_id=org_a.organization_id, idempotency_key=key, endpoint=endpoint
        )
        assert settled is not None
        assert settled.proposal_id == proposal_id_a  # the winner's proposal, not B's
    finally:
        session_a.close()
        session_b.close()

    verify_session = migrated_session_factory()
    try:
        from dispatch_api.api.persistence.models import ProposalRow

        proposal_ids = {row.proposal_id for row in verify_session.query(ProposalRow).all()}
        assert proposal_ids == {proposal_id_a}  # exactly one durable proposal, never two
    finally:
        verify_session.close()
