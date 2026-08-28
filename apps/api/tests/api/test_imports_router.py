"""POST /v1/imports/csv (docs/specs/frontend.md section 8, test-list items 27-29).

Local, file-private CSV builders -- mirrors this repo's existing test-builder convention
(tests/connectors/csv/test_csv_import.py builds its own fixtures the same way; not shared across
test files by design).
"""

from fastapi.testclient import TestClient

from dispatch_api.api.app import MAX_IMPORT_REQUEST_BODY_BYTES


def _metadata_csv() -> bytes:
    return b"operating_day,operating_day_timezone,schema_version\n2026-05-01,UTC,1\n"


def _trips_csv(passenger_count: str = "1") -> bytes:
    header = (
        b"trip_id,pickup_latitude,pickup_longitude,pickup_label,dropoff_latitude,"
        b"dropoff_longitude,dropoff_label,pickup_window_start,pickup_window_end,"
        b"passenger_count,wheelchair_passenger_count,required_vehicle_type,"
        b"required_driver_qualifications,appointment_time,dropoff_window_start,"
        b"dropoff_window_end,max_ride_minutes,dwell_time_minutes,return_trip_id\n"
    )
    row = (
        b"trip-1,43.65,-79.38,,43.66,-79.39,,2026-05-01T08:00:00+00:00,"
        b"2026-05-01T08:30:00+00:00," + passenger_count.encode() + b",0,ambulatory,,,,,,,\n"
    )
    return header + row


def _vehicles_csv() -> bytes:
    return (
        b"vehicle_id,vehicle_type,seat_capacity,wheelchair_capacity,"
        b"availability_window_start,availability_window_end\n"
        b"vehicle-1,ambulatory,4,0,2026-05-01T06:00:00+00:00,2026-05-01T20:00:00+00:00\n"
    )


def _drivers_csv() -> bytes:
    return (
        b"driver_id,shift_start,shift_end,qualifications,qualified_vehicle_types\n"
        b"driver-1,2026-05-01T06:00:00+00:00,2026-05-01T20:00:00+00:00,,ambulatory\n"
    )


def _pairings_csv() -> bytes:
    return (
        b"driver_id,vehicle_id,start_latitude,start_longitude,start_label,"
        b"end_latitude,end_longitude,end_label\n"
        b"driver-1,vehicle-1,43.645,-79.375,,,,\n"
    )


def _valid_files() -> dict[str, tuple[str, bytes, str]]:
    return {
        "metadata": ("metadata.csv", _metadata_csv(), "text/csv"),
        "trips": ("trips.csv", _trips_csv(), "text/csv"),
        "vehicles": ("vehicles.csv", _vehicles_csv(), "text/csv"),
        "drivers": ("drivers.csv", _drivers_csv(), "text/csv"),
        "pairings": ("pairings.csv", _pairings_csv(), "text/csv"),
    }


# --- 27. valid bundle -----------------------------------------------------------------------


def test_valid_bundle_returns_200_with_scheduling_request(client: TestClient) -> None:
    response = client.post("/v1/imports/csv", files=_valid_files())

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["scheduling_request"]["trips"][0]["trip_id"] == "trip-1"
    assert body["scheduling_request"]["vehicles"][0]["vehicle_id"] == "vehicle-1"
    assert body["provenance"]["source_type"] == "csv"
    assert body["row_errors"] == []
    assert body["import_errors"] == []


def test_valid_scheduling_request_is_accepted_by_generate(client: TestClient) -> None:
    """Proves the round-trip: an imported SchedulingRequest, unchanged, is a valid /generate
    body -- exactly the frontend workflow this endpoint exists to enable."""
    import_response = client.post("/v1/imports/csv", files=_valid_files())
    scheduling_request = import_response.json()["scheduling_request"]

    generate_response = client.post("/v1/schedules/generate", json=scheduling_request)

    assert generate_response.status_code == 201


# --- 28. malformed-data result ---------------------------------------------------------------


def test_missing_required_file_returns_200_with_typed_error(client: TestClient) -> None:
    files = _valid_files()
    del files["pairings"]

    response = client.post("/v1/imports/csv", files=files)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["scheduling_request"] is None
    assert any(
        e["error_code"] == "MISSING_REQUIRED_FILE" and e["source_file"] == "pairings.csv"
        for e in body["import_errors"]
    )


def test_malformed_row_returns_200_with_row_error(client: TestClient) -> None:
    files = _valid_files()
    files["trips"] = ("trips.csv", _trips_csv(passenger_count="not-a-number"), "text/csv")

    response = client.post("/v1/imports/csv", files=files)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    row_error = body["row_errors"][0]
    assert row_error["error_code"] == "INVALID_INTEGER"
    assert row_error["source_file"] == "trips.csv"
    assert row_error["field"] == "passenger_count"
    assert row_error["source_row_number"] == 2


# --- 29. request-size behavior -----------------------------------------------------------------


def test_import_accepts_a_body_between_5mb_and_32mib(client: TestClient) -> None:
    files = _valid_files()
    # A single oversized (but well under the connector's own 5MB-per-file cap) label pads this
    # request past the OLD 5MB whole-request limit while staying under the new 32MiB one --
    # proving the widened limit actually took effect for this route.
    padded_row = (
        b"trip-1,43.65,-79.38,"
        + b"x" * (6 * 1024 * 1024)
        + b",43.66,-79.39,,2026-05-01T08:00:00+00:00,2026-05-01T08:30:00+00:00,1,0,"
        b"ambulatory,,,,,,,\n"
    )
    header = _trips_csv().splitlines(keepends=True)[0]
    files["trips"] = ("trips.csv", header + padded_row, "text/csv")

    response = client.post("/v1/imports/csv", files=files)

    assert response.status_code == 200


def test_import_rejects_a_body_over_32mib(client: TestClient) -> None:
    files = _valid_files()
    oversized_row = (
        b"trip-1,43.65,-79.38,"
        + b"x" * (MAX_IMPORT_REQUEST_BODY_BYTES + 1024)
        + b",43.66,-79.39,,2026-05-01T08:00:00+00:00,2026-05-01T08:30:00+00:00,1,0,"
        b"ambulatory,,,,,,,\n"
    )
    header = _trips_csv().splitlines(keepends=True)[0]
    files["trips"] = ("trips.csv", header + oversized_row, "text/csv")

    response = client.post("/v1/imports/csv", files=files)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
