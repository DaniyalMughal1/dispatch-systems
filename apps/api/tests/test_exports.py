"""Pure unit tests for dispatch_api.services.exports/exports_csv/exports_zip -- no HTTP/DB
(docs/specs/exports.md section 28). Synthetic data only.
"""

import csv
import hashlib
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime

import pytest

from dispatch_api.explanations import (
    AssignmentExplanation,
    ExceptionExplanation,
    ScheduledFactCode,
    ScheduledTripFact,
    SchedulingExplanation,
    UnscheduledReasonCode,
    UnscheduledTripReason,
)
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    DriverId,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    SchedulingResult,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)
from dispatch_api.models import Driver as DriverModel
from dispatch_api.services.exports import (
    ExportInternalError,
    build_approved_schedule_export,
    build_exception_report_export,
    build_export_manifest,
)
from dispatch_api.services.exports_csv import (
    serialize_exceptions_csv,
    serialize_manifest_json,
    serialize_schedule_csv,
)
from dispatch_api.services.exports_types import EXPORT_SCHEMA_VERSION
from dispatch_api.services.exports_zip import build_export_zip

_DAY = datetime(2026, 5, 1, tzinfo=UTC)
_EXPORT_ID = "aaaaaaaa-0000-0000-0000-000000000000"
_PROPOSAL_ID = "bbbbbbbb-0000-0000-0000-000000000000"
_APPROVAL_ID = "cccccccc-0000-0000-0000-000000000000"


def _window(start_hour: int, end_hour: int) -> TimeWindow:
    return TimeWindow(start=_DAY.replace(hour=start_hour), end=_DAY.replace(hour=end_hour))


def _trip(
    trip_id: str,
    *,
    pickup_label: str | None = "pickup",
    pickup_lat: float = 43.65,
    pickup_lon: float = -79.38,
    dropoff_label: str | None = None,
    dropoff_lat: float = 43.66,
    dropoff_lon: float = -79.39,
    appointment_time: datetime | None = None,
) -> Trip:
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=Location(latitude=pickup_lat, longitude=pickup_lon, label=pickup_label),
        dropoff_location=Location(latitude=dropoff_lat, longitude=dropoff_lon, label=dropoff_label),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
        appointment_time=appointment_time,
    )


def _request(trips: list[Trip]) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=_DAY.date(),
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=[
            Vehicle(
                vehicle_id=VehicleId("vehicle-1"),
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=2,
                availability_window=_window(6, 20),
            )
        ],
        drivers=[
            DriverModel(
                driver_id=DriverId("driver-1"),
                shift=_window(6, 20),
                qualifications=set(),
                qualified_vehicle_types={VehicleType.AMBULATORY},
            )
        ],
        pairings=[
            DriverVehiclePairing(
                driver_id=DriverId("driver-1"),
                vehicle_id=VehicleId("vehicle-1"),
                start_location=Location(latitude=43.645, longitude=-79.375),
            )
        ],
        vehicle_type_compatibility={VehicleType.AMBULATORY: {VehicleType.AMBULATORY}},
    )


def _assignment(
    trip_id: str, *, driver_id: str = "driver-1", vehicle_id: str = "vehicle-1"
) -> Assignment:
    return Assignment(
        trip_id=TripId(trip_id),
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        scheduled_pickup_time=_DAY.replace(hour=8),
        scheduled_dropoff_time=_DAY.replace(hour=8, minute=30),
    )


def _empty_explanation() -> SchedulingExplanation:
    return SchedulingExplanation(
        operating_day=_DAY.date(), assignment_explanations=[], exception_explanations=[]
    )


# --- build_approved_schedule_export --------------------------------------------------------


def test_schedule_export_matches_exact_schema() -> None:
    trip = _trip("trip-1", appointment_time=_DAY.replace(hour=8, minute=15))
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )
    explanation = SchedulingExplanation(
        operating_day=_DAY.date(),
        assignment_explanations=[
            AssignmentExplanation(
                trip_id=TripId("trip-1"),
                facts=[
                    ScheduledTripFact(
                        code=ScheduledFactCode.APPOINTMENT_LATENESS,
                        trip_id=TripId("trip-1"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        lateness_seconds=90,
                    )
                ],
            )
        ],
        exception_explanations=[],
    )

    rows = build_approved_schedule_export(
        schedule=schedule, explanation=explanation, request=request
    )

    assert len(rows) == 1
    row = rows[0]
    assert row.trip_id == "trip-1"
    assert row.driver_id == "driver-1"
    assert row.vehicle_id == "vehicle-1"
    assert row.appointment_time == _DAY.replace(hour=8, minute=15)
    assert row.appointment_lateness_seconds == 90
    assert row.pickup_location_label == "pickup"
    assert row.pickup_latitude == 43.65
    assert row.pickup_longitude == -79.38
    assert row.dropoff_location_label is None
    assert row.dropoff_latitude == 43.66
    assert row.dropoff_longitude == -79.39


def test_schedule_export_no_appointment_time_leaves_lateness_and_appointment_time_none() -> None:
    trip = _trip("trip-1")  # appointment_time=None
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )

    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    assert rows[0].appointment_time is None
    assert rows[0].appointment_lateness_seconds is None


def test_schedule_export_deterministic_row_ordering() -> None:
    trips = [_trip("trip-a"), _trip("trip-b")]
    request = _request(trips)
    schedule = SchedulingResult(
        operating_day=_DAY.date(),
        assignments=[
            _assignment("trip-b", driver_id="driver-2", vehicle_id="vehicle-2"),
            _assignment("trip-a", driver_id="driver-1", vehicle_id="vehicle-1"),
        ],
        exceptions=[],
    )

    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    assert [r.trip_id for r in rows] == ["trip-a", "trip-b"]  # driver-1 sorts before driver-2


def test_schedule_export_missing_trip_raises_export_internal_error() -> None:
    request = _request([_trip("trip-1")])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-does-not-exist")], exceptions=[]
    )

    with pytest.raises(ExportInternalError):
        build_approved_schedule_export(
            schedule=schedule, explanation=_empty_explanation(), request=request
        )


def test_empty_schedule_produces_zero_rows() -> None:
    request = _request([_trip("trip-1")])
    schedule = SchedulingResult(operating_day=_DAY.date(), assignments=[], exceptions=[])

    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    assert rows == ()


# --- build_exception_report_export ---------------------------------------------------------


def test_exception_export_one_row_per_reason_with_source_violation() -> None:
    explanation = SchedulingExplanation(
        operating_day=_DAY.date(),
        assignment_explanations=[],
        exception_explanations=[
            ExceptionExplanation(
                trip_id=TripId("trip-1"),
                reasons=[
                    UnscheduledTripReason(
                        code=UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY,
                        trip_id=TripId("trip-1"),
                        candidate_driver_id=DriverId("driver-1"),
                        candidate_vehicle_id=VehicleId("vehicle-1"),
                        source_violation=ConstraintViolation(
                            constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
                            trip_id=TripId("trip-1"),
                            message="not enough seats",
                        ),
                    ),
                    UnscheduledTripReason(
                        code=UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
                        trip_id=TripId("trip-1"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        source_violation=None,
                    ),
                ],
            )
        ],
    )

    rows = build_exception_report_export(explanation=explanation)

    assert len(rows) == 2
    with_violation = next(r for r in rows if r.reason_code == "insufficient_seat_capacity")
    assert with_violation.fact_code == "seat_capacity_exceeded"
    assert with_violation.explanation_text == "not enough seats"
    assert json.loads(with_violation.fact_details_json or "{}") == {
        "candidate_driver_id": "driver-1",
        "candidate_vehicle_id": "vehicle-1",
    }

    without_violation = next(r for r in rows if r.reason_code == "global_scheduling_contention")
    assert without_violation.fact_code is None
    assert without_violation.explanation_text is None
    assert without_violation.fact_details_json is None


def test_exception_export_fact_details_json_empty_when_no_candidates() -> None:
    explanation = SchedulingExplanation(
        operating_day=_DAY.date(),
        assignment_explanations=[],
        exception_explanations=[
            ExceptionExplanation(
                trip_id=TripId("trip-1"),
                reasons=[
                    UnscheduledTripReason(
                        code=UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
                        trip_id=TripId("trip-1"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        source_violation=None,
                    )
                ],
            )
        ],
    )

    rows = build_exception_report_export(explanation=explanation)

    assert rows[0].fact_details_json is None


def test_exception_export_deterministic_ordering() -> None:
    explanation = SchedulingExplanation(
        operating_day=_DAY.date(),
        assignment_explanations=[],
        exception_explanations=[
            ExceptionExplanation(
                trip_id=TripId("trip-b"),
                reasons=[
                    UnscheduledTripReason(
                        code=UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
                        trip_id=TripId("trip-b"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        source_violation=None,
                    )
                ],
            ),
            ExceptionExplanation(
                trip_id=TripId("trip-a"),
                reasons=[
                    UnscheduledTripReason(
                        code=UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
                        trip_id=TripId("trip-a"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        source_violation=None,
                    )
                ],
            ),
        ],
    )

    rows = build_exception_report_export(explanation=explanation)

    assert [r.trip_id for r in rows] == ["trip-a", "trip-b"]


def test_empty_exceptions_produces_zero_rows() -> None:
    rows = build_exception_report_export(explanation=_empty_explanation())
    assert rows == ()


# --- build_export_manifest -----------------------------------------------------------------


def test_manifest_carries_simulated_kind_and_never_claims_routing_readiness() -> None:
    manifest = build_export_manifest(
        export_id=_uuid(_EXPORT_ID),
        proposal_id=_uuid(_PROPOSAL_ID),
        proposal_version=1,
        proposal_kind="simulated",
        proposal_fingerprint="pf",
        input_fingerprint="if",
        approval_id=_uuid(_APPROVAL_ID),
        approved_at=_DAY,
        exported_at=_DAY,
        schedule_row_count=0,
        exception_row_count=0,
    )

    assert manifest.proposal_kind == "simulated"
    assert manifest.export_schema_version == EXPORT_SCHEMA_VERSION
    assert manifest.routing_snapshot_bound is False
    assert manifest.operational_readiness is False
    assert "not" in manifest.routing_caveat.lower()
    for banned in ("execution ready", "routing verified", "dispatch ready"):
        assert banned not in manifest.routing_caveat.lower()


def _uuid(value: str) -> uuid.UUID:
    return uuid.UUID(value)


# --- CSV formula-injection escaping ---------------------------------------------------------


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@"])
def test_formula_injection_prefixes_are_escaped_in_text_cells(prefix: str) -> None:
    trip = _trip("trip-1", pickup_label=f"{prefix}HYPERLINK(evil)")
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )
    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    csv_bytes = serialize_schedule_csv(rows)
    text = csv_bytes.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(text)))
    label_index = parsed[0].index("pickup_location_label")
    assert parsed[1][label_index] == f"'{prefix}HYPERLINK(evil)"


def test_negative_longitude_and_lateness_are_not_escaped() -> None:
    trip = _trip("trip-1", pickup_lon=-79.123)
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )
    explanation = SchedulingExplanation(
        operating_day=_DAY.date(),
        assignment_explanations=[
            AssignmentExplanation(
                trip_id=TripId("trip-1"),
                facts=[
                    ScheduledTripFact(
                        code=ScheduledFactCode.APPOINTMENT_LATENESS,
                        trip_id=TripId("trip-1"),
                        candidate_driver_id=None,
                        candidate_vehicle_id=None,
                        lateness_seconds=0,
                    )
                ],
            )
        ],
        exception_explanations=[],
    )
    rows = build_approved_schedule_export(
        schedule=schedule, explanation=explanation, request=request
    )

    csv_bytes = serialize_schedule_csv(rows)
    text = csv_bytes.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(text)))
    header, values = parsed[0], parsed[1]
    assert values[header.index("pickup_longitude")] == "-79.123"
    assert values[header.index("appointment_lateness_seconds")] == "0"


def test_normal_text_is_unmodified() -> None:
    trip = _trip("trip-1", pickup_label="Main Street Clinic")
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )
    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    csv_bytes = serialize_schedule_csv(rows)
    text = csv_bytes.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(text)))
    label_index = parsed[0].index("pickup_location_label")
    assert parsed[1][label_index] == "Main Street Clinic"


def test_utf8_non_ascii_labels_round_trip_through_bom_encoding() -> None:
    trip = _trip("trip-1", pickup_label="Clinique de Sainte-Foy é")
    request = _request([trip])
    schedule = SchedulingResult(
        operating_day=_DAY.date(), assignments=[_assignment("trip-1")], exceptions=[]
    )
    rows = build_approved_schedule_export(
        schedule=schedule, explanation=_empty_explanation(), request=request
    )

    csv_bytes = serialize_schedule_csv(rows)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
    text = csv_bytes.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(text)))
    label_index = parsed[0].index("pickup_location_label")
    assert parsed[1][label_index] == "Clinique de Sainte-Foy é"


def test_empty_csv_has_header_only() -> None:
    schedule_csv = serialize_schedule_csv(())
    exceptions_csv = serialize_exceptions_csv(())

    schedule_rows = list(csv.reader(io.StringIO(schedule_csv.decode("utf-8-sig"))))
    exceptions_rows = list(csv.reader(io.StringIO(exceptions_csv.decode("utf-8-sig"))))

    assert len(schedule_rows) == 1
    assert len(exceptions_rows) == 1


def test_manifest_json_is_valid_and_matches_fields() -> None:
    manifest = build_export_manifest(
        export_id=_uuid(_EXPORT_ID),
        proposal_id=_uuid(_PROPOSAL_ID),
        proposal_version=1,
        proposal_kind="generated",
        proposal_fingerprint="pf",
        input_fingerprint="if",
        approval_id=_uuid(_APPROVAL_ID),
        approved_at=_DAY,
        exported_at=_DAY,
        schedule_row_count=3,
        exception_row_count=1,
    )

    payload = json.loads(serialize_manifest_json(manifest))
    assert payload["export_id"] == _EXPORT_ID
    assert payload["proposal_kind"] == "generated"
    assert payload["routing_snapshot_bound"] is False
    assert payload["operational_readiness"] is False
    assert payload["schedule_row_count"] == 3
    assert payload["exception_row_count"] == 1


# --- ZIP determinism --------------------------------------------------------------------------


def _sample_zip_inputs() -> tuple[bytes, bytes, bytes]:
    return b"schedule-bytes", b"exceptions-bytes", b"manifest-bytes"


def test_zip_bytes_are_deterministic_across_repeated_builds() -> None:
    schedule_bytes, exceptions_bytes, manifest_bytes = _sample_zip_inputs()

    zip_a = build_export_zip(
        generated_at=_DAY,
        schedule_csv_bytes=schedule_bytes,
        exceptions_csv_bytes=exceptions_bytes,
        manifest_json_bytes=manifest_bytes,
    )
    zip_b = build_export_zip(
        generated_at=_DAY,
        schedule_csv_bytes=schedule_bytes,
        exceptions_csv_bytes=exceptions_bytes,
        manifest_json_bytes=manifest_bytes,
    )

    assert zip_a == zip_b
    assert hashlib.sha256(zip_a).hexdigest() == hashlib.sha256(zip_b).hexdigest()


def test_zip_member_order_and_metadata_are_fixed() -> None:
    schedule_bytes, exceptions_bytes, manifest_bytes = _sample_zip_inputs()

    zip_bytes = build_export_zip(
        generated_at=_DAY,
        schedule_csv_bytes=schedule_bytes,
        exceptions_csv_bytes=exceptions_bytes,
        manifest_json_bytes=manifest_bytes,
    )

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        names = archive.namelist()
        assert names == ["schedule.csv", "exceptions.csv", "manifest.json"]
        for info in archive.infolist():
            assert info.date_time == (2026, 5, 1, 0, 0, 0)
            assert info.external_attr == 0o644 << 16
            assert info.compress_type == zipfile.ZIP_STORED
        assert archive.read("schedule.csv") == schedule_bytes
        assert archive.read("exceptions.csv") == exceptions_bytes
        assert archive.read("manifest.json") == manifest_bytes


def test_zip_bytes_differ_when_generated_at_differs() -> None:
    schedule_bytes, exceptions_bytes, manifest_bytes = _sample_zip_inputs()

    zip_a = build_export_zip(
        generated_at=_DAY,
        schedule_csv_bytes=schedule_bytes,
        exceptions_csv_bytes=exceptions_bytes,
        manifest_json_bytes=manifest_bytes,
    )
    zip_b = build_export_zip(
        generated_at=_DAY.replace(hour=9),
        schedule_csv_bytes=schedule_bytes,
        exceptions_csv_bytes=exceptions_bytes,
        manifest_json_bytes=manifest_bytes,
    )

    assert zip_a != zip_b
