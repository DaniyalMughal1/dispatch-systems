"""Path-aware request-size limits (docs/specs/frontend.md section 8, test-list items 30-31).

Proves the two limits are distinct, both enforced, and neither silently changed:
/v1/schedules/* keeps its original 5MB cap; /v1/imports/csv alone gets a separate, larger cap.
"""

import copy

from fastapi.testclient import TestClient

from dispatch_api.api.app import MAX_IMPORT_REQUEST_BODY_BYTES, MAX_REQUEST_BODY_BYTES

from .conftest import first_trip, small_request_body


def test_existing_limit_constant_is_unchanged() -> None:
    assert MAX_REQUEST_BODY_BYTES == 5 * 1024 * 1024


def test_import_limit_constant_is_32_mebibytes() -> None:
    assert MAX_IMPORT_REQUEST_BODY_BYTES == 32 * 1024 * 1024
    assert MAX_IMPORT_REQUEST_BODY_BYTES > MAX_REQUEST_BODY_BYTES


# --- 30. existing scheduling endpoints retain their 5 MB limit --------------------------------


def test_generate_endpoint_still_rejects_over_5mb(client: TestClient) -> None:
    body = copy.deepcopy(small_request_body())
    pickup_location = first_trip(body)["pickup_location"]
    assert isinstance(pickup_location, dict)
    pickup_location["label"] = "x" * (MAX_REQUEST_BODY_BYTES + 1024)

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_simulate_endpoint_still_rejects_over_5mb(client: TestClient) -> None:
    body = copy.deepcopy(small_request_body())
    pickup_location = first_trip(body)["pickup_location"]
    assert isinstance(pickup_location, dict)
    pickup_location["label"] = "x" * (MAX_REQUEST_BODY_BYTES + 1024)

    response = client.post("/v1/schedules/simulate", json=body)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"


# --- 31. import endpoint uses its own, separately-approved aggregate limit ---------------------


def test_import_endpoint_accepts_a_body_the_scheduling_limit_would_reject(
    client: TestClient,
) -> None:
    """A body between the old 5MB limit and the new 32MiB limit: rejected on /v1/schedules/*
    (test_generate_endpoint_still_rejects_over_5mb above), but reaches /v1/imports/csv."""
    padded_field = b"x" * (6 * 1024 * 1024)
    files = {
        "metadata": (
            "metadata.csv",
            b"operating_day,operating_day_timezone,schema_version\n2026-05-01,UTC,1\n",
            "text/csv",
        ),
        "trips": (
            "trips.csv",
            b"trip_id,pickup_latitude,pickup_longitude,pickup_label,dropoff_latitude,"
            b"dropoff_longitude,dropoff_label,pickup_window_start,pickup_window_end,"
            b"passenger_count,wheelchair_passenger_count,required_vehicle_type,"
            b"required_driver_qualifications,appointment_time,dropoff_window_start,"
            b"dropoff_window_end,max_ride_minutes,dwell_time_minutes,return_trip_id\n"
            b"trip-1,43.65,-79.38," + padded_field + b",43.66,-79.39,,"
            b"2026-05-01T08:00:00+00:00,2026-05-01T08:30:00+00:00,1,0,ambulatory,,,,,,,\n",
            "text/csv",
        ),
    }

    response = client.post("/v1/imports/csv", files=files)

    assert response.status_code == 200
