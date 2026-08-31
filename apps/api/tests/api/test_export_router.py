"""HTTP integration tests for POST /v1/schedules/{proposal_id}/exports (docs/specs/exports.md
section 28). Mirrors test_approval_router.py's fixture style. Synthetic data only.
"""

import hashlib
import io
import json
import uuid
import zipfile
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import AuditEventRow, ExportRow

from .conftest import small_request_body

_APPROVE_SUFFIX = "/approve"
_EXPORT_SUFFIX = "/exports"


def _generate_baseline(client: TestClient) -> dict[str, Any]:
    response = client.post("/v1/schedules/generate", json=small_request_body())
    assert response.status_code == 201
    return cast(dict[str, Any], response.json())


def _approve(client: TestClient, proposal: dict[str, Any], key: str = "approve-key") -> None:
    response = client.post(
        f"/v1/schedules/{proposal['proposal_id']}{_APPROVE_SUFFIX}",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
            "note": None,
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201


def _export_url(proposal_id: str) -> str:
    return f"/v1/schedules/{proposal_id}{_EXPORT_SUFFIX}"


def _export_payload(proposal: dict[str, Any], **overrides: object) -> dict[str, Any]:
    payload = {
        "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
        "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
    }
    payload.update(overrides)
    return payload


def _export(
    client: TestClient, proposal: dict[str, Any], *, key: str = "export-key", **overrides: object
) -> Any:
    return client.post(
        _export_url(proposal["proposal_id"]),
        json=_export_payload(proposal, **overrides),
        headers={"Idempotency-Key": key},
    )


def _approved_baseline(client: TestClient) -> dict[str, Any]:
    baseline = _generate_baseline(client)
    _approve(client, baseline)
    return baseline


def _zip_names(content: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return archive.namelist()


# --- happy path -------------------------------------------------------------------------------


def test_export_happy_path_returns_zip_bundle(client: TestClient) -> None:
    proposal = _approved_baseline(client)

    response = _export(client, proposal)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="dispatch-schedule-{proposal["proposal_id"]}.zip"'
    )
    assert _zip_names(response.content) == ["schedule.csv", "exceptions.csv", "manifest.json"]


def test_export_simulated_proposal_manifest_retains_simulated_kind(client: TestClient) -> None:
    response = client.post("/v1/schedules/simulate", json=small_request_body())
    assert response.status_code == 201
    simulated = response.json()
    _approve(client, simulated, key="approve-sim")

    export_response = _export(client, simulated, key="export-sim")

    assert export_response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["proposal_kind"] == "simulated"
    assert manifest["operational_readiness"] is False
    assert manifest["routing_snapshot_bound"] is False


# --- approval gate ------------------------------------------------------------------------------


def test_unapproved_proposal_returns_409_proposal_not_approved(client: TestClient) -> None:
    baseline = _generate_baseline(client)

    response = _export(client, baseline)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_APPROVED"


def test_nonexistent_proposal_returns_404(client: TestClient) -> None:
    response = client.post(
        _export_url(str(uuid.uuid4())),
        json={"expected_proposal_fingerprint": "x", "expected_input_fingerprint": "y"},
        headers={"Idempotency-Key": "k"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_FOUND"


def test_new_regenerated_proposal_does_not_inherit_export_eligibility(client: TestClient) -> None:
    _approved_baseline(client)  # an unrelated approved proposal exists

    fresh = _generate_baseline(client)  # a brand-new, never-approved proposal
    response = _export(client, fresh, key="export-fresh")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_APPROVED"


# --- fingerprint preconditions ------------------------------------------------------------------


def test_stale_proposal_fingerprint_returns_409(client: TestClient) -> None:
    proposal = _approved_baseline(client)

    response = _export(client, proposal, expected_proposal_fingerprint="stale-fp")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_FINGERPRINT_MISMATCH"


def test_stale_input_fingerprint_returns_409(client: TestClient) -> None:
    proposal = _approved_baseline(client)

    response = _export(client, proposal, expected_input_fingerprint="stale-if")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INPUT_FINGERPRINT_MISMATCH"


# --- idempotency ----------------------------------------------------------------------------


def test_missing_idempotency_key_returns_422(client: TestClient) -> None:
    proposal = _approved_baseline(client)

    response = client.post(_export_url(proposal["proposal_id"]), json=_export_payload(proposal))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_same_key_same_command_regenerates_byte_identical_bytes_no_duplicate_row(
    client: TestClient, db_session: Session
) -> None:
    proposal = _approved_baseline(client)

    first = _export(client, proposal, key="dup-key")
    second = _export(client, proposal, key="dup-key")

    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert hashlib.sha256(first.content).hexdigest() == hashlib.sha256(second.content).hexdigest()

    rows = (
        db_session.execute(
            select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(proposal["proposal_id"]))
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1

    success_audit_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "schedule_exported")
        )
        .scalars()
        .all()
    )
    assert len(success_audit_rows) == 1


def test_same_key_different_command_returns_409_conflict(client: TestClient) -> None:
    proposal = _approved_baseline(client)
    _export(client, proposal, key="conflict-key")

    response = _export(
        client, proposal, key="conflict-key", expected_proposal_fingerprint="different-fp"
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_different_key_same_proposal_creates_a_second_export(
    client: TestClient, db_session: Session
) -> None:
    proposal = _approved_baseline(client)

    _export(client, proposal, key="key-1")
    _export(client, proposal, key="key-2")

    rows = (
        db_session.execute(
            select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(proposal["proposal_id"]))
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2


# --- audit ----------------------------------------------------------------------------------


def test_export_persists_row_with_correct_content_hash(
    client: TestClient, db_session: Session
) -> None:
    proposal = _approved_baseline(client)

    response = _export(client, proposal)

    export_row = db_session.execute(
        select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(proposal["proposal_id"]))
    ).scalar_one()
    assert export_row.content_sha256 == hashlib.sha256(response.content).hexdigest()
    assert str(export_row.proposal_id) == proposal["proposal_id"]


def test_proposal_not_approved_case_is_best_effort_audited(
    client: TestClient, db_session: Session
) -> None:
    baseline = _generate_baseline(client)

    _export(client, baseline)

    failure_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "schedule_export_failed")
        )
        .scalars()
        .all()
    )
    assert len(failure_rows) == 1


def test_not_found_case_is_not_audited(client: TestClient, db_session: Session) -> None:
    client.post(
        _export_url(str(uuid.uuid4())),
        json={"expected_proposal_fingerprint": "x", "expected_input_fingerprint": "y"},
        headers={"Idempotency-Key": "k"},
    )

    failure_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "schedule_export_failed")
        )
        .scalars()
        .all()
    )
    assert failure_rows == []


# --- persistence failure / rollback -----------------------------------------------------------


def test_persistence_failure_rolls_back_with_no_orphan_export_row(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_insert_export(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr("dispatch_api.api.routers.exports.insert_export", failing_insert_export)

    proposal = _approved_baseline(client)
    response = _export(client, proposal, key="rollback-key")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "EXPORT_PERSISTENCE_FAILED"

    rows = (
        db_session.execute(
            select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(proposal["proposal_id"]))
        )
        .scalars()
        .all()
    )
    assert rows == []

    monkeypatch.undo()
    retry = _export(client, proposal, key="rollback-key")
    assert retry.status_code == 200


# --- error responses stay JSON ---------------------------------------------------------------


def test_error_response_is_valid_json_never_a_corrupt_zip(client: TestClient) -> None:
    baseline = _generate_baseline(client)

    response = _export(client, baseline)

    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert "error" in body
    assert body["error"]["code"] == "PROPOSAL_NOT_APPROVED"
