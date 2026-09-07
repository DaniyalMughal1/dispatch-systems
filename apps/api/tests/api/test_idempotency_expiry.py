"""Idempotency-expiry reclaim tests (docs/specs/database-persistence-completion.md).

Covers the settled-expired and unsettled-expired reclaim cases, plus the reclaim-race case,
using direct database-row timestamp manipulation to simulate elapsed time (D5, approved) rather
than an injectable clock seam in production code. The reclaim-race tests reuse this project's
existing deterministic two-session interleaving style
(test_idempotency.test_concurrent_settlement_race_yields_exactly_one_durable_proposal) rather
than real threads/a thread pool.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.persistence.models import IdempotencyRecordRow, ProposalRow
from dispatch_api.api.persistence.repository import _try_reclaim_expired_row, claim_idempotency_key
from dispatch_api.models import SchedulingRequest
from dispatch_api.services.fingerprint import compute_input_fingerprint

from .conftest import SeededCredential, first_trip, small_request_body

_ENDPOINT = "/v1/schedules/generate"


def _domain_request() -> SchedulingRequest:
    from dispatch_api.api.dto.scheduling_request import SchedulingRequestDTO

    return SchedulingRequestDTO.model_validate(small_request_body()).to_domain()


def _backdate_expiry(
    db_session: Session,
    *,
    organization_id: uuid.UUID,
    idempotency_key: str,
    endpoint: str = _ENDPOINT,
) -> None:
    """Directly sets an existing idempotency_records row's expires_at into the past, simulating
    elapsed retention time without waiting 24 real hours (D5, approved)."""
    row = db_session.get(IdempotencyRecordRow, (organization_id, idempotency_key, endpoint))
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()


def test_settled_expired_key_is_reclaimed_not_replayed(
    client: TestClient, db_session: Session, org_a: SeededCredential
) -> None:
    key = "expiry-settled-key"
    headers = {"Idempotency-Key": key}
    original_body = small_request_body()

    original = client.post(_ENDPOINT, json=original_body, headers=headers)
    assert original.status_code == 201
    original_proposal_id = original.json()["proposal_id"]

    _backdate_expiry(db_session, organization_id=org_a.organization_id, idempotency_key=key)

    new_body = small_request_body()
    first_trip(new_body)["passenger_count"] = 2  # different content -> different fingerprint

    # No conflict against the stale (pre-expiry) fingerprint, and no replay of the stale response.
    reclaimed = client.post(_ENDPOINT, json=new_body, headers=headers)
    assert reclaimed.status_code == 201
    assert reclaimed.json()["proposal_id"] != original_proposal_id

    # The new operation settled normally: a same-key + same-new-body retry now replays *that*
    # response, never the original pre-expiry one.
    replay = client.post(_ENDPOINT, json=new_body, headers=headers)
    assert replay.status_code == 201
    assert replay.json()["proposal_id"] == reclaimed.json()["proposal_id"]
    assert replay.json()["proposal_id"] != original_proposal_id

    # A third, different body against the same (now unexpired) key conflicts, as normal.
    conflicting_body = small_request_body()
    first_trip(conflicting_body)["passenger_count"] = 3
    conflict = client.post(_ENDPOINT, json=conflicting_body, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_unsettled_expired_key_is_reclaimed(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    org_a: SeededCredential,
) -> None:
    key = "expiry-unsettled-key"
    headers = {"Idempotency-Key": key}

    def failing_insert_proposal(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated mid-flight failure -- leaves the claim unsettled")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_proposal", failing_insert_proposal
    )
    abandoned_body = small_request_body()
    abandoned = client.post(_ENDPOINT, json=abandoned_body, headers=headers)
    assert abandoned.status_code == 500
    monkeypatch.undo()

    row = db_session.get(IdempotencyRecordRow, (org_a.organization_id, key, _ENDPOINT))
    assert row is not None
    assert row.settled is False

    _backdate_expiry(db_session, organization_id=org_a.organization_id, idempotency_key=key)

    fresh_body = small_request_body()
    first_trip(fresh_body)["passenger_count"] = 2

    fresh = client.post(_ENDPOINT, json=fresh_body, headers=headers)
    assert fresh.status_code == 201
    fresh_proposal_id = fresh.json()["proposal_id"]

    # Same-key + same-new-body now replays the freshly settled response.
    replay = client.post(_ENDPOINT, json=fresh_body, headers=headers)
    assert replay.status_code == 201
    assert replay.json()["proposal_id"] == fresh_proposal_id

    # A different body against the same (now unexpired) key conflicts.
    conflicting_body = small_request_body()
    first_trip(conflicting_body)["passenger_count"] = 3
    conflict = client.post(_ENDPOINT, json=conflicting_body, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_expired_reclaim_race_mechanism_yields_exactly_one_winner(
    migrated_session_factory: sessionmaker[Session], org_a: SeededCredential
) -> None:
    """Direct, mechanism-level proof of the reclaim race -- mirrors exactly how the existing
    settlement race (test_idempotency's own
    test_concurrent_settlement_race_yields_exactly_one_durable_proposal) proves its own
    conditional UPDATE via two sequential calls with a commit in between: the
    second caller's conditional UPDATE against the SAME row must correctly see zero matching
    rows once the first caller's commit already changed the precondition (expires_at) it
    depends on. This is the database's own row-state authority, not literal thread concurrency
    -- exactly the mechanism a true concurrent race also relies on."""
    key = "expiry-race-mechanism-key"

    setup_session = migrated_session_factory()
    try:
        setup_session.add(
            IdempotencyRecordRow(
                organization_id=org_a.organization_id,
                idempotency_key=key,
                endpoint=_ENDPOINT,
                request_input_fingerprint="stale-fp",
                settled=True,
                response_status=201,
                response_body_json={"proposal_id": "stale"},
                proposal_id=None,
                created_at=datetime.now(UTC) - timedelta(hours=30),
                expires_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )
        setup_session.commit()
    finally:
        setup_session.close()

    session_a = migrated_session_factory()
    session_b = migrated_session_factory()
    try:
        now = datetime.now(UTC)
        won_a = _try_reclaim_expired_row(
            session_a, org_a.organization_id, key, _ENDPOINT, "fingerprint-a", now
        )
        assert won_a is True
        session_a.commit()

        # Session B's conditional UPDATE targets the same (idempotency_key, endpoint) row,
        # which A's commit has already moved out of the expired window -- B's WHERE clause
        # (expires_at <= now) correctly matches zero rows.
        won_b = _try_reclaim_expired_row(
            session_b, org_a.organization_id, key, _ENDPOINT, "fingerprint-b", now
        )
        assert won_b is False
        session_b.rollback()
    finally:
        session_a.close()
        session_b.close()

    verify_session = migrated_session_factory()
    try:
        row = verify_session.get(IdempotencyRecordRow, (org_a.organization_id, key, _ENDPOINT))
        assert row is not None
        assert row.request_input_fingerprint == "fingerprint-a"  # A's claim, never B's
        assert row.settled is False
    finally:
        verify_session.close()


def test_expired_reclaim_race_outcome_converges_on_one_operation(
    migrated_session_factory: sessionmaker[Session], org_a: SeededCredential
) -> None:
    """Outcome-level proof through the public claim_idempotency_key entry point: two logically
    concurrent callers targeting the same expired key converge on exactly one owner, and the
    loser correctly proceeds from authoritative DB state rather than believing it independently
    owns a second, conflicting fresh claim."""
    request = _domain_request()
    input_fingerprint = compute_input_fingerprint(request)
    key = "expiry-race-outcome-key"

    setup_session = migrated_session_factory()
    try:
        setup_session.add(
            IdempotencyRecordRow(
                organization_id=org_a.organization_id,
                idempotency_key=key,
                endpoint=_ENDPOINT,
                request_input_fingerprint="stale-fp",
                settled=True,
                response_status=201,
                response_body_json={"proposal_id": "stale"},
                proposal_id=None,
                created_at=datetime.now(UTC) - timedelta(hours=30),
                expires_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )
        setup_session.commit()
    finally:
        setup_session.close()

    session_a = migrated_session_factory()
    session_b = migrated_session_factory()
    try:
        replay_a = claim_idempotency_key(
            session_a,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=_ENDPOINT,
            request_input_fingerprint=input_fingerprint,
        )
        session_a.commit()
        assert replay_a is None  # A reclaimed the row -- proceed

        replay_b = claim_idempotency_key(
            session_b,
            organization_id=org_a.organization_id,
            idempotency_key=key,
            endpoint=_ENDPOINT,
            request_input_fingerprint=input_fingerprint,
        )
        session_b.commit()
        # B observes A's already-reclaimed, unsettled, same-fingerprint row and correctly
        # proceeds too (both requests are logically identical) -- neither ever replays the
        # stale pre-expiry response, and no second row/duplicate claim is ever created.
        assert replay_b is None
    finally:
        session_a.close()
        session_b.close()

    verify_session = migrated_session_factory()
    try:
        matching = (
            verify_session.query(IdempotencyRecordRow)
            .filter(IdempotencyRecordRow.idempotency_key == key)
            .all()
        )
        assert len(matching) == 1  # exactly one row -- the primary key guarantees this
        assert matching[0].request_input_fingerprint == input_fingerprint
    finally:
        verify_session.close()


def test_expired_reclaim_never_leaves_duplicate_proposals(
    client: TestClient, db_session: Session, org_a: SeededCredential
) -> None:
    """End-to-end: a settled-expired reclaim followed by a real settle must leave exactly the
    new proposal durable, never the stale one re-surfacing as a second row."""
    key = "expiry-no-duplicate-key"
    headers = {"Idempotency-Key": key}

    original = client.post(_ENDPOINT, json=small_request_body(), headers=headers)
    assert original.status_code == 201

    _backdate_expiry(db_session, organization_id=org_a.organization_id, idempotency_key=key)

    new_body = small_request_body()
    first_trip(new_body)["passenger_count"] = 2
    reclaimed = client.post(_ENDPOINT, json=new_body, headers=headers)
    assert reclaimed.status_code == 201

    proposal_ids = {str(row.proposal_id) for row in db_session.query(ProposalRow).all()}
    assert proposal_ids == {original.json()["proposal_id"], reclaimed.json()["proposal_id"]}
