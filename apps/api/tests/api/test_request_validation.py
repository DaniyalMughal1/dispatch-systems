"""Structural request-validation tests (docs/specs/scheduling-api.md sections 3, 4, 18/D6)."""

import copy

from fastapi.testclient import TestClient

from dispatch_api.api.app import MAX_REQUEST_BODY_BYTES

from .conftest import small_request_body


def test_unknown_field_rejected(client: TestClient) -> None:
    body = small_request_body()
    body["unexpected_field"] = "surprise"

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_malformed_datetime_rejected(client: TestClient) -> None:
    body = small_request_body()
    trips = body["trips"]
    assert isinstance(trips, list)
    trip = trips[0]
    assert isinstance(trip, dict)
    pickup_window = trip["pickup_window"]
    assert isinstance(pickup_window, dict)
    pickup_window["start"] = "not-a-datetime"

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_unsupported_enum_value_rejected(client: TestClient) -> None:
    body = small_request_body()
    trips = body["trips"]
    assert isinstance(trips, list)
    trip = trips[0]
    assert isinstance(trip, dict)
    trip["required_vehicle_type"] = "spaceship"

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_missing_required_field_rejected(client: TestClient) -> None:
    body = small_request_body()
    del body["trips"]

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_malformed_timezone_rejected_via_domain_construction(client: TestClient) -> None:
    body = small_request_body()
    body["operating_day_timezone"] = "Not/A_Real_Zone"

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_oversized_payload_rejected_before_any_work(client: TestClient) -> None:
    body = copy.deepcopy(small_request_body())
    # Pad well past the 5MB limit with an oversized label -- cheap to construct, guarantees
    # Content-Length exceeds MAX_REQUEST_BODY_BYTES regardless of JSON encoding overhead.
    trips = body["trips"]
    assert isinstance(trips, list)
    trip = trips[0]
    assert isinstance(trip, dict)
    pickup_location = trip["pickup_location"]
    assert isinstance(pickup_location, dict)
    pickup_location["label"] = "x" * (MAX_REQUEST_BODY_BYTES + 1024)

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
