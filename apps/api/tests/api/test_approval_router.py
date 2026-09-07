"""HTTP integration tests for POST /v1/schedules/{proposal_id}/approve
(docs/specs/approval-workflow.md section 15). Mirrors test_overrides_router.py's fixture style.
Synthetic data only.
"""

import uuid
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import ApprovalRow, AuditEventRow, ProposalRow

from .conftest import first_trip, small_request_body

_APPROVE_PATH_SUFFIX = "/approve"


def _generate_baseline(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=small_request_body())
    assert response.status_code == 201
    return cast(dict[str, Any], response.json())


def _approve_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}{_APPROVE_PATH_SUFFIX}"


def _approve_payload(proposal: dict[str, Any], **overrides: object) -> dict[str, Any]:
    payload = {
        "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
        "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
        "note": None,
    }
    payload.update(overrides)
    return payload


def _idempotency_headers(key: str = "approve-key-1") -> dict[str, str]:
    return {"Idempotency-Key": key}


# --- happy path -----------------------------------------------------------------------------


def test_approve_happy_path_returns_201_with_approval(client: TestClient) -> None:
    baseline = _generate_baseline(client)

    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, note="looks good"),
        headers=_idempotency_headers(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["proposal_id"] == baseline["proposal_id"]
    assert body["proposal_version"] == 1
    assert body["proposal_fingerprint"] == baseline["metadata"]["proposal_fingerprint"]
    assert body["input_fingerprint"] == baseline["metadata"]["input_fingerprint"]
    assert body["kind"] == "generated"
    assert body["note"] == "looks good"
    assert body["approval_id"]
    assert body["approved_at"]


def test_approve_simulated_proposal_also_succeeds(client: TestClient) -> None:
    response = client.post("/v1/schedules/simulate", json=small_request_body())
    assert response.status_code == 201
    simulated = response.json()

    approve_response = client.post(
        _approve_url(simulated["proposal_id"]),
        json=_approve_payload(simulated),
        headers=_idempotency_headers(),
    )
    assert approve_response.status_code == 201
    assert approve_response.json()["kind"] == "simulated"


# --- fingerprint mismatches ------------------------------------------------------------------


def test_stale_proposal_fingerprint_returns_409(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, expected_proposal_fingerprint="stale-fp"),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_FINGERPRINT_MISMATCH"


def test_stale_input_fingerprint_returns_409(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, expected_input_fingerprint="stale-input-fp"),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INPUT_FINGERPRINT_MISMATCH"


def test_both_fingerprints_stale_returns_proposal_fingerprint_mismatch_with_both_reasons(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(
            baseline,
            expected_proposal_fingerprint="stale-fp",
            expected_input_fingerprint="stale-input-fp",
        ),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "PROPOSAL_FINGERPRINT_MISMATCH"
    assert set(body["error"]["details"]["reasons"]) == {
        "proposal_fingerprint_mismatch",
        "input_fingerprint_mismatch",
    }


# --- not found --------------------------------------------------------------------------------


def test_unknown_proposal_returns_404(client: TestClient) -> None:
    response = client.post(
        _approve_url(str(uuid.uuid4())),
        json={
            "expected_proposal_fingerprint": "x",
            "expected_input_fingerprint": "y",
            "note": None,
        },
        headers=_idempotency_headers(),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_FOUND"


# --- persistence / immutability ----------------------------------------------------------------


def test_approval_persisted_correctly(client: TestClient, db_session: Session) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, note="ok"),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201
    body = response.json()

    row = db_session.get(ApprovalRow, uuid.UUID(body["approval_id"]))
    assert row is not None
    assert str(row.proposal_id) == baseline["proposal_id"]
    assert row.proposal_version == 1
    assert row.proposal_fingerprint == baseline["metadata"]["proposal_fingerprint"]
    assert row.input_fingerprint == baseline["metadata"]["input_fingerprint"]
    assert row.actor_id == "org-a-operator"  # authenticated caller, never fabricated
    assert row.note == "ok"


def test_baseline_proposal_and_scheduling_request_rows_are_never_mutated(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    proposal_before = db_session.get(ProposalRow, uuid.UUID(baseline["proposal_id"]))
    assert proposal_before is not None
    snapshot = (
        proposal_before.canonical_schedule_json,
        proposal_before.proposal_fingerprint,
        proposal_before.input_fingerprint,
    )

    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201

    db_session.expire_all()
    proposal_after = db_session.get(ProposalRow, uuid.UUID(baseline["proposal_id"]))
    assert proposal_after is not None
    assert (
        proposal_after.canonical_schedule_json,
        proposal_after.proposal_fingerprint,
        proposal_after.input_fingerprint,
    ) == snapshot


# --- no inherited approval ----------------------------------------------------------------------


def test_new_generate_call_produces_a_proposal_with_no_approval(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("approve-key-a"),
    )

    second = _generate_baseline(client)
    assert second["proposal_id"] != baseline["proposal_id"]

    approval_row = (
        db_session.execute(
            select(ApprovalRow).where(ApprovalRow.proposal_id == uuid.UUID(second["proposal_id"]))
        )
        .scalars()
        .one_or_none()
    )
    assert approval_row is None


def test_modified_reimport_style_generate_call_does_not_inherit_approval(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("approve-key-b"),
    )

    modified_body = small_request_body()
    first_trip(modified_body)["passenger_count"] = 2
    modified_response = client.post("/v1/schedules/generate", json=modified_body)
    assert modified_response.status_code == 201
    modified = modified_response.json()
    assert modified["proposal_id"] != baseline["proposal_id"]

    approval_row = (
        db_session.execute(
            select(ApprovalRow).where(ApprovalRow.proposal_id == uuid.UUID(modified["proposal_id"]))
        )
        .scalars()
        .one_or_none()
    )
    assert approval_row is None


def test_manual_override_resulting_proposal_does_not_inherit_baseline_approval(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("approve-key-c"),
    )

    override_response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_pickup_window",
                    "trip_id": "trip-1",
                    "new_pickup_window": {
                        "start": "2026-05-01T10:00:00+00:00",
                        "end": "2026-05-01T11:00:00+00:00",
                    },
                }
            ],
        },
        headers={"Idempotency-Key": "override-key-1"},
    )
    assert override_response.status_code == 201
    resulting_proposal_id = override_response.json()["simulation_proposal"]["proposal_id"]
    assert resulting_proposal_id != baseline["proposal_id"]

    approval_row = (
        db_session.execute(
            select(ApprovalRow).where(ApprovalRow.proposal_id == uuid.UUID(resulting_proposal_id))
        )
        .scalars()
        .one_or_none()
    )
    assert approval_row is None


# --- idempotency (required header) --------------------------------------------------------------


def test_missing_idempotency_key_returns_422_idempotency_key_required(client: TestClient) -> None:
    baseline = _generate_baseline(client)
    response = client.post(_approve_url(baseline["proposal_id"]), json=_approve_payload(baseline))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_same_key_same_command_replays_without_creating_a_second_approval(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    payload = _approve_payload(baseline, note="same command twice")
    headers = _idempotency_headers("replay-key")

    first = client.post(_approve_url(baseline["proposal_id"]), json=payload, headers=headers)
    second = client.post(_approve_url(baseline["proposal_id"]), json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["approval_id"] == second.json()["approval_id"]

    approvals = db_session.execute(select(ApprovalRow)).scalars().all()
    assert len(approvals) == 1


def test_same_key_different_command_returns_409_idempotency_key_conflict(
    client: TestClient,
) -> None:
    baseline = _generate_baseline(client)
    headers = _idempotency_headers("conflict-key")

    first = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, note="first note"),
        headers=headers,
    )
    second = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline, note="different note"),
        headers=headers,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


# --- duplicate approval -------------------------------------------------------------------------


def test_reapproving_already_approved_proposal_returns_409_and_no_duplicate_row(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    first = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("first-approve-key"),
    )
    assert first.status_code == 201

    second = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("second-approve-key"),
    )
    assert second.status_code == 409
    body = second.json()
    assert body["error"]["code"] == "PROPOSAL_ALREADY_APPROVED"
    assert body["error"]["details"]["approval_id"] == first.json()["approval_id"]

    approvals = db_session.execute(select(ApprovalRow)).scalars().all()
    assert len(approvals) == 1


# --- audit ----------------------------------------------------------------------------------


def test_successful_approval_writes_proposal_approved_audit_event(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers(),
    )
    assert response.status_code == 201

    audit_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "proposal_approved")
        )
        .scalars()
        .all()
    )
    assert len(audit_rows) == 1
    assert audit_rows[0].outcome == "success"
    assert str(audit_rows[0].proposal_id) == baseline["proposal_id"]


def test_already_approved_writes_best_effort_failure_audit_event(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)
    client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("dup-audit-key-1"),
    )
    client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("dup-audit-key-2"),
    )

    failure_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "proposal_approval_failed")
        )
        .scalars()
        .all()
    )
    assert len(failure_rows) == 1
    assert failure_rows[0].error_code == "PROPOSAL_ALREADY_APPROVED"


def test_not_found_and_missing_key_do_not_write_failure_audit_events(
    client: TestClient, db_session: Session
) -> None:
    client.post(
        _approve_url(str(uuid.uuid4())),
        json={
            "expected_proposal_fingerprint": "x",
            "expected_input_fingerprint": "y",
            "note": None,
        },
        headers=_idempotency_headers(),
    )
    baseline = _generate_baseline(client)
    client.post(_approve_url(baseline["proposal_id"]), json=_approve_payload(baseline))

    failure_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "proposal_approval_failed")
        )
        .scalars()
        .all()
    )
    assert failure_rows == []


# --- persistence failure / rollback --------------------------------------------------------------


def test_persistence_failure_rolls_back_with_no_orphan_row(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_insert_approval(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(
        "dispatch_api.api.routers.approval.insert_approval", failing_insert_approval
    )

    baseline = _generate_baseline(client)
    response = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("rollback-key"),
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "APPROVAL_PERSISTENCE_FAILED"

    approvals = db_session.execute(select(ApprovalRow)).scalars().all()
    assert approvals == []

    monkeypatch.undo()
    retry = client.post(
        _approve_url(baseline["proposal_id"]),
        json=_approve_payload(baseline),
        headers=_idempotency_headers("rollback-key"),
    )
    assert retry.status_code == 201
