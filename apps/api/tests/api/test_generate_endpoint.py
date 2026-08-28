"""Tests for POST /v1/schedules/generate (docs/specs/scheduling-api.md section 15)."""

from fastapi.testclient import TestClient

from .conftest import small_request_body


def test_generate_happy_path_returns_201_with_proposal(client: TestClient) -> None:
    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "generated"
    assert body["proposal_version"] == 1
    assert body["proposal_id"]
    assert len(body["schedule"]["assignments"]) == 1
    assert body["schedule"]["exceptions"] == []
    assert body["metadata"]["correlation_id"]
    assert body["metadata"]["input_fingerprint"]
    assert body["metadata"]["proposal_fingerprint"]


def test_generate_response_has_no_validation_field(client: TestClient) -> None:
    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert "validation" not in response.json()
