"""Tests for POST /v1/schedules/simulate (docs/specs/scheduling-api.md section 15)."""

from fastapi.testclient import TestClient

from .conftest import small_request_body


def test_simulate_happy_path_returns_201_with_simulated_kind(client: TestClient) -> None:
    response = client.post("/v1/schedules/simulate", json=small_request_body())

    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "simulated"
    assert body["proposal_version"] == 1
    assert len(body["schedule"]["assignments"]) == 1


def test_generate_and_simulate_produce_distinct_proposal_ids(client: TestClient) -> None:
    body = small_request_body()

    generated = client.post("/v1/schedules/generate", json=body).json()
    simulated = client.post("/v1/schedules/simulate", json=body).json()

    assert generated["proposal_id"] != simulated["proposal_id"]
    assert generated["kind"] == "generated"
    assert simulated["kind"] == "simulated"
