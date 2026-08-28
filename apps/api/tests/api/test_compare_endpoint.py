"""Tests for POST /v1/schedules/compare (docs/specs/scheduling-api.md sections 15, 17)."""

import uuid

from fastapi.testclient import TestClient

from .conftest import first_trip, small_request_body


def test_compare_identical_proposal_is_objective_tie(client: TestClient) -> None:
    body = small_request_body()
    baseline = client.post("/v1/schedules/generate", json=body).json()
    candidate = client.post("/v1/schedules/generate", json=body).json()

    response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": candidate["proposal_id"],
        },
    )

    assert response.status_code == 200
    comparison = response.json()
    assert comparison["compatibility"]["comparable_for_objective_preference"] is True
    assert comparison["preference"]["preference"] == "objective_tie"
    assert comparison["metrics"]["scheduled_count_delta"] == 0


def test_compare_different_input_is_not_comparable(client: TestClient) -> None:
    baseline_body = small_request_body()
    candidate_body = small_request_body()
    first_trip(candidate_body)["passenger_count"] = (
        2  # changes input content -> different input_fingerprint
    )

    baseline = client.post("/v1/schedules/generate", json=baseline_body).json()
    candidate = client.post("/v1/schedules/generate", json=candidate_body).json()

    response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": candidate["proposal_id"],
        },
    )

    assert response.status_code == 200
    comparison = response.json()
    assert comparison["compatibility"]["same_input_fingerprint"] is False
    assert comparison["preference"]["preference"] == "not_comparable"
    assert "input_fingerprint_differs" in comparison["preference"]["reasons"]


def test_compare_unknown_proposal_id_returns_404(client: TestClient) -> None:
    baseline = client.post("/v1/schedules/generate", json=small_request_body()).json()

    response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": str(uuid.uuid4()),
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROPOSAL_NOT_FOUND"


def test_compare_never_accepts_inline_schedule_payload(client: TestClient) -> None:
    """The request DTO structurally has no field for a client-submitted SchedulingResult/
    SchedulingExplanation -- an attempt to smuggle one in is rejected as an unknown field
    (D1's trust boundary enforced at the schema level, not just by convention)."""
    baseline = client.post("/v1/schedules/generate", json=small_request_body()).json()

    response = client.post(
        "/v1/schedules/compare",
        json={
            "baseline_proposal_id": baseline["proposal_id"],
            "candidate_proposal_id": baseline["proposal_id"],
            "candidate_schedule": {
                "operating_day": "2026-05-01",
                "assignments": [],
                "exceptions": [],
            },
        },
    )

    assert response.status_code == 422
