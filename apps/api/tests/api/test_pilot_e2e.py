"""End-to-end MVP pilot-readiness workflow test (docs/specs/pilot-readiness.md sections 3/6/8/9/
14/15). One consolidated, narratively-ordered integration scenario proving continuity across the
full supported workflow on the representative `pilot` dataset -- CSV import is exercised
separately (the connector already has its own dedicated suite); this file starts from an already
canonical `SchedulingRequest` and proves generate -> independent validation -> explanations ->
manual override -> simulation -> comparison -> approval -> export -> persistence/audit
continuity -> idempotent retries, against the real HTTP API and a real database.

Synthetic data only (`sample_data.pilot`, docs/specs/pilot-readiness.md section 4).
"""

import hashlib
import io
import json
import uuid
import zipfile
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import sample_data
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

_OVERRIDE_TARGET_TRIP_ID = "pilot-trip-9"
_OVERRIDE_NEW_WINDOW = {
    "start": "2026-03-05T12:00:00+00:00",
    "end": "2026-03-05T12:30:00+00:00",
}


def _pilot_request_body() -> dict[str, Any]:
    dataset = sample_data.load_dataset("pilot")
    dto = scheduling_request_dto(dataset.request)
    return dto.model_dump(mode="json")


def test_pilot_end_to_end_workflow(client: TestClient, db_session: Session) -> None:
    request_body = _pilot_request_body()

    # --- 1/2/3: generate (canonical validation + generation are structural to this one call) ---
    generate_response = client.post("/v1/schedules/generate", json=request_body)
    assert generate_response.status_code == 201, generate_response.text
    baseline = generate_response.json()
    baseline_id = baseline["proposal_id"]
    assert baseline["kind"] == "generated"

    # --- 4/5/6/7: independent validation + explanations were already gated inside
    # generate_schedule() (a 201 is impossible otherwise) -- assert the response's own scheduled/
    # unscheduled shape matches the dataset's measured, documented outcome exactly.
    schedule = baseline["schedule"]
    explanation = baseline["explanation"]
    assert len(schedule["assignments"]) == 22
    assert len(schedule["exceptions"]) == 1
    assert schedule["exceptions"][0]["trip_id"] == "pilot-trip-wc-overcapacity"

    exception_explanations = explanation["exception_explanations"]
    assert len(exception_explanations) == 1
    overcapacity_reasons = exception_explanations[0]["reasons"]
    observed_codes = {r["code"] for r in overcapacity_reasons}
    assert "insufficient_wheelchair_capacity" in observed_codes
    for reason in overcapacity_reasons:
        if reason["source_violation"] is not None:
            assert reason["source_violation"]["message"]  # non-empty, deterministic text

    # Every scheduled trip's facts are structurally present (no assignment left unexplained).
    scheduled_trip_ids = {a["trip_id"] for a in schedule["assignments"]}
    explained_trip_ids = {a["trip_id"] for a in explanation["assignment_explanations"]}
    assert scheduled_trip_ids == explained_trip_ids

    baseline_row_before = db_session.get(ProposalRow, uuid.UUID(baseline_id))
    assert baseline_row_before is not None
    baseline_canonical_schedule_before = baseline_row_before.canonical_schedule_json

    # --- 8/9: manual override -- a realistic pickup-window change on a baseline-scheduled trip.
    baseline_assignment = next(
        a for a in schedule["assignments"] if a["trip_id"] == _OVERRIDE_TARGET_TRIP_ID
    )
    override_payload = {
        "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
        "changes": [
            {
                "change_type": "trip_pickup_window",
                "trip_id": _OVERRIDE_TARGET_TRIP_ID,
                "new_pickup_window": _OVERRIDE_NEW_WINDOW,
            }
        ],
        "reason": "pilot readiness: shift one trip's pickup window to midday",
    }
    override_response = client.post(
        f"/v1/schedules/{baseline_id}/overrides/simulate",
        json=override_payload,
        headers={"Idempotency-Key": "pilot-override-key"},
    )
    assert override_response.status_code == 201, override_response.text
    override_body = override_response.json()
    candidate = override_body["simulation_proposal"]
    candidate_id = candidate["proposal_id"]
    assert candidate["kind"] == "simulated"
    assert candidate_id != baseline_id

    # Baseline is provably untouched (identical canonical data before/after the override).
    db_session.expire_all()
    baseline_row_after = db_session.get(ProposalRow, uuid.UUID(baseline_id))
    assert baseline_row_after is not None
    assert baseline_row_after.canonical_schedule_json == baseline_canonical_schedule_before

    # The override observably changed the target trip's schedule (Q2's requirement) -- the
    # candidate's own new assignment for this trip must differ from the baseline's.
    candidate_assignment = next(
        (
            a
            for a in candidate["schedule"]["assignments"]
            if a["trip_id"] == _OVERRIDE_TARGET_TRIP_ID
        ),
        None,
    )
    if candidate_assignment is not None:
        assert (
            candidate_assignment["scheduled_pickup_time"]
            != baseline_assignment["scheduled_pickup_time"]
        )
    else:
        # An acceptable alternative observable effect (Q2): the retargeted trip became
        # unscheduled under its new window.
        candidate_unscheduled_ids = {e["trip_id"] for e in candidate["schedule"]["exceptions"]}
        assert _OVERRIDE_TARGET_TRIP_ID in candidate_unscheduled_ids

    # Idempotent retry of the same override command -- no duplicate manual_overrides row.
    retry_override_response = client.post(
        f"/v1/schedules/{baseline_id}/overrides/simulate",
        json=override_payload,
        headers={"Idempotency-Key": "pilot-override-key"},
    )
    assert retry_override_response.status_code == 201
    assert retry_override_response.json()["simulation_proposal"]["proposal_id"] == candidate_id
    override_rows = db_session.execute(select(ManualOverrideRow)).scalars().all()
    assert len(override_rows) == 1

    # --- comparison: factual deltas, NOT_COMPARABLE objective preference (input changed). ---
    compare_response = client.post(
        "/v1/schedules/compare",
        json={"baseline_proposal_id": baseline_id, "candidate_proposal_id": candidate_id},
    )
    assert compare_response.status_code == 200, compare_response.text
    comparison = compare_response.json()
    assert comparison["compatibility"]["same_input_fingerprint"] is False
    assert comparison["preference"]["preference"] == "not_comparable"
    # Factual deltas are still real numbers, never withheld merely because objective preference is.
    assert isinstance(comparison["metrics"]["scheduled_count_delta"], int)

    # --- approval gate: no export without exact approval; approval never leaks across proposals.
    unapproved_export = client.post(
        f"/v1/schedules/{baseline_id}/exports",
        json={
            "expected_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": baseline["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "pilot-export-baseline-key"},
    )
    assert unapproved_export.status_code == 409
    assert unapproved_export.json()["error"]["code"] == "PROPOSAL_NOT_APPROVED"

    approve_response = client.post(
        f"/v1/schedules/{candidate_id}/approve",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
            "note": "pilot readiness supervised rehearsal",
        },
        headers={"Idempotency-Key": "pilot-approve-key"},
    )
    assert approve_response.status_code == 201, approve_response.text
    approval = approve_response.json()

    # Idempotent retry of the same approval -- no duplicate approvals row.
    retry_approve_response = client.post(
        f"/v1/schedules/{candidate_id}/approve",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
            "note": "pilot readiness supervised rehearsal",
        },
        headers={"Idempotency-Key": "pilot-approve-key"},
    )
    assert retry_approve_response.status_code == 201
    assert retry_approve_response.json()["approval_id"] == approval["approval_id"]
    approval_rows = db_session.execute(select(ApprovalRow)).scalars().all()
    assert len(approval_rows) == 1

    # --- export: succeeds now that the candidate is approved; unapproved baseline still can't. ---
    still_unapproved_export = client.post(
        f"/v1/schedules/{baseline_id}/exports",
        json={
            "expected_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": baseline["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "pilot-export-baseline-key-2"},
    )
    assert still_unapproved_export.status_code == 409
    assert still_unapproved_export.json()["error"]["code"] == "PROPOSAL_NOT_APPROVED"

    export_response = client.post(
        f"/v1/schedules/{candidate_id}/exports",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "pilot-export-key"},
    )
    assert export_response.status_code == 200, export_response.text
    zip_bytes = export_response.content
    content_sha256 = hashlib.sha256(zip_bytes).hexdigest()

    # Idempotent retry -- byte-identical bytes, no duplicate exports row, no duplicate audit event.
    retry_export_response = client.post(
        f"/v1/schedules/{candidate_id}/exports",
        json={
            "expected_proposal_fingerprint": candidate["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": candidate["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "pilot-export-key"},
    )
    assert retry_export_response.status_code == 200
    assert retry_export_response.content == zip_bytes
    export_rows = (
        db_session.execute(
            select(ExportRow).where(ExportRow.proposal_id == uuid.UUID(candidate_id))
        )
        .scalars()
        .all()
    )
    assert len(export_rows) == 1
    assert export_rows[0].content_sha256 == content_sha256
    success_export_audit_rows = (
        db_session.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "schedule_exported")
        )
        .scalars()
        .all()
    )
    assert len(success_export_audit_rows) == 1

    # --- export artifact review (docs/specs/pilot-readiness.md section 15) ---
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        assert archive.namelist() == ["schedule.csv", "exceptions.csv", "manifest.json"]
        schedule_csv = archive.read("schedule.csv").decode("utf-8-sig")
        exceptions_csv = archive.read("exceptions.csv").decode("utf-8-sig")
        manifest = json.loads(archive.read("manifest.json"))

    schedule_lines = [line for line in schedule_csv.splitlines() if line]
    assert schedule_lines[0].split(",") == [
        "trip_id",
        "driver_id",
        "vehicle_id",
        "scheduled_pickup_time",
        "scheduled_dropoff_time",
        "appointment_time",
        "appointment_lateness_seconds",
        "pickup_location_label",
        "pickup_latitude",
        "pickup_longitude",
        "dropoff_location_label",
        "dropoff_latitude",
        "dropoff_longitude",
    ]
    # Row count matches the candidate's own assignment count exactly.
    assert len(schedule_lines) - 1 == len(candidate["schedule"]["assignments"])
    # Negative longitude values stay numeric (never formula-injection-escaped).
    for line in schedule_lines[1:]:
        longitude_cell = line.split(",")[9]
        assert not longitude_cell.startswith("'")

    exceptions_lines = [line for line in exceptions_csv.splitlines() if line]
    assert exceptions_lines[0].split(",") == [
        "trip_id",
        "reason_code",
        "fact_code",
        "fact_details_json",
        "explanation_text",
    ]
    assert any("pilot-trip-wc-overcapacity" in line for line in exceptions_lines[1:])

    assert manifest["proposal_id"] == candidate_id
    assert manifest["approval_id"] == approval["approval_id"]
    assert manifest["proposal_kind"] == "simulated"
    assert manifest["routing_snapshot_bound"] is False
    assert manifest["operational_readiness"] is False
    assert "routing" in manifest["routing_caveat"].lower()

    # --- persistence/audit continuity: one coherent, correlated trace, no orphans. ---
    scheduling_request_rows = db_session.execute(select(SchedulingRequestRow)).scalars().all()
    assert len(scheduling_request_rows) >= 1  # baseline + candidate may share one fingerprint row
    proposal_rows = db_session.execute(select(ProposalRow)).scalars().all()
    assert {str(p.proposal_id) for p in proposal_rows} == {baseline_id, candidate_id}
    idempotency_rows = db_session.execute(select(IdempotencyRecordRow)).scalars().all()
    settled_keys = {row.idempotency_key for row in idempotency_rows if row.settled}
    assert {
        "pilot-override-key",
        "pilot-approve-key",
        "pilot-export-key",
    } <= settled_keys


# --- failure scenarios (docs/specs/pilot-readiness.md section 22) --------------------------
#
# Most failure-envelope behavior already has dedicated coverage elsewhere (CSV-import errors:
# apps/api/tests/connectors/csv/; provider-unavailable: test_travel.py/test_production_travel.py;
# stale-fingerprint/malformed-override generically: test_overrides_router.py). These two are
# pilot-dataset-specific evidence, not a re-derivation of that existing coverage.


def test_pilot_stale_proposal_fingerprint_is_rejected_safely(client: TestClient) -> None:
    generate_response = client.post("/v1/schedules/generate", json=_pilot_request_body())
    baseline = generate_response.json()

    response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json={
            "baseline_proposal_fingerprint": "stale-fingerprint-does-not-match",
            "changes": [
                {
                    "change_type": "trip_pickup_window",
                    "trip_id": _OVERRIDE_TARGET_TRIP_ID,
                    "new_pickup_window": _OVERRIDE_NEW_WINDOW,
                }
            ],
            "reason": "pilot failure-scenario check",
        },
        headers={"Idempotency-Key": "pilot-stale-fp-key"},
    )

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "BASELINE_PROPOSAL_MISMATCH"
    assert "traceback" not in json.dumps(body).lower()
    assert "sqlalchemy" not in json.dumps(body).lower()


def test_pilot_malformed_override_target_is_rejected_safely(client: TestClient) -> None:
    generate_response = client.post("/v1/schedules/generate", json=_pilot_request_body())
    baseline = generate_response.json()

    response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json={
            "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
            "changes": [
                {
                    "change_type": "trip_pickup_window",
                    "trip_id": "trip-does-not-exist-in-pilot-dataset",
                    "new_pickup_window": _OVERRIDE_NEW_WINDOW,
                }
            ],
            "reason": "pilot failure-scenario check",
        },
        headers={"Idempotency-Key": "pilot-malformed-override-key"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "OVERRIDE_TARGET_NOT_FOUND"
    assert "traceback" not in json.dumps(body).lower()
