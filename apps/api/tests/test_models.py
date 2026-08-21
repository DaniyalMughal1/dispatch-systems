"""Construction tests for every Phase 3B domain model."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingException,
    SchedulingRequest,
    SchedulingResult,
    TimeWindow,
    TravelEstimate,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    _to_aware_utc,
)


def _aware(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 18, hour, minute, tzinfo=UTC)


def _window(start_hour: int, end_hour: int) -> TimeWindow:
    return TimeWindow(start=_aware(start_hour), end=_aware(end_hour))


# --- _to_aware_utc -----------------------------------------------------


def test_to_aware_utc_passes_through_aware_utc() -> None:
    value = _aware(9)
    assert _to_aware_utc(value, "field") == value


def test_to_aware_utc_normalizes_non_utc_aware() -> None:
    eastern = timezone(timedelta(hours=-5))
    value = datetime(2026, 8, 18, 9, 0, tzinfo=eastern)
    result = _to_aware_utc(value, "field")
    assert result.tzinfo == UTC
    assert result == datetime(2026, 8, 18, 14, 0, tzinfo=UTC)


def test_to_aware_utc_raises_on_naive() -> None:
    with pytest.raises(ValueError, match="field must be timezone-aware"):
        _to_aware_utc(datetime(2026, 8, 18, 9, 0), "field")


# --- TimeWindow ----------------------------------------------------------


def test_time_window_construction_normalizes_to_utc() -> None:
    eastern = timezone(timedelta(hours=-5))
    window = TimeWindow(start=datetime(2026, 8, 18, 9, 0, tzinfo=eastern), end=_aware(15))
    assert window.start.tzinfo == UTC


def test_time_window_naive_start_raises() -> None:
    with pytest.raises(ValueError, match="TimeWindow.start"):
        TimeWindow(start=datetime(2026, 8, 18, 9, 0), end=_aware(15))


# --- Trip ------------------------------------------------------------------


def test_trip_construction_without_appointment_time() -> None:
    trip = Trip(
        trip_id=TripId("trip-1"),
        pickup_location=Location(latitude=43.65, longitude=-79.38),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )
    assert trip.appointment_time is None


def test_trip_construction_with_appointment_time_normalizes() -> None:
    eastern = timezone(timedelta(hours=-5))
    trip = Trip(
        trip_id=TripId("trip-1"),
        pickup_location=Location(latitude=43.65, longitude=-79.38),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.WHEELCHAIR,
        required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        appointment_time=datetime(2026, 8, 18, 9, 0, tzinfo=eastern),
    )
    assert trip.appointment_time is not None
    assert trip.appointment_time.tzinfo == UTC


# --- Vehicle / Driver / DriverVehiclePairing / TravelEstimate -------------


def test_vehicle_construction() -> None:
    vehicle = Vehicle(
        vehicle_id=VehicleId("vehicle-1"),
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=0,
        availability_window=_window(6, 18),
    )
    assert vehicle.seat_capacity == 4


def test_driver_construction() -> None:
    driver = Driver(
        driver_id=DriverId("driver-1"),
        shift=_window(6, 14),
        qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        qualified_vehicle_types={VehicleType.AMBULATORY, VehicleType.WHEELCHAIR},
    )
    assert DriverQualification.WHEELCHAIR_SERVICE in driver.qualifications


def test_driver_vehicle_pairing_construction() -> None:
    pairing = DriverVehiclePairing(
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        start_location=Location(latitude=43.65, longitude=-79.38),
    )
    assert pairing.end_location is None


def test_travel_estimate_construction() -> None:
    estimate = TravelEstimate(duration_seconds=600, distance_meters=5000)
    assert estimate.duration_seconds == 600


# --- SchedulingRequest -------------------------------------------------


def test_scheduling_request_construction_with_valid_timezone() -> None:
    request = SchedulingRequest(
        operating_day=date(2026, 8, 18),
        operating_day_timezone="America/Toronto",
        trips=[],
        vehicles=[],
        drivers=[],
        pairings=[],
        vehicle_type_compatibility={},
    )
    assert request.operating_day_timezone == "America/Toronto"


def test_scheduling_request_invalid_timezone_name_raises() -> None:
    # Well-formed key, unknown zone: ZoneInfo raises ZoneInfoNotFoundError.
    with pytest.raises(ValueError, match="not a valid IANA zone id"):
        SchedulingRequest(
            operating_day=date(2026, 8, 18),
            operating_day_timezone="Not/AZone",
            trips=[],
            vehicles=[],
            drivers=[],
            pairings=[],
            vehicle_type_compatibility={},
        )


def test_scheduling_request_empty_timezone_raises() -> None:
    # Malformed key: ZoneInfo raises ValueError, not ZoneInfoNotFoundError.
    with pytest.raises(ValueError, match="not a valid IANA zone id"):
        SchedulingRequest(
            operating_day=date(2026, 8, 18),
            operating_day_timezone="",
            trips=[],
            vehicles=[],
            drivers=[],
            pairings=[],
            vehicle_type_compatibility={},
        )


# --- ConstraintViolation / Assignment / SchedulingException / Result ------


def test_constraint_violation_construction() -> None:
    violation = ConstraintViolation(
        constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
        trip_id=TripId("trip-1"),
        message="seat capacity exceeded",
    )
    assert violation.candidate_driver_id is None


def test_assignment_construction_normalizes_datetimes() -> None:
    eastern = timezone(timedelta(hours=-5))
    assignment = Assignment(
        trip_id=TripId("trip-1"),
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        scheduled_pickup_time=datetime(2026, 8, 18, 8, 0, tzinfo=eastern),
        scheduled_dropoff_time=datetime(2026, 8, 18, 8, 30, tzinfo=eastern),
    )
    assert assignment.scheduled_pickup_time.tzinfo == UTC
    assert assignment.scheduled_dropoff_time.tzinfo == UTC


def test_scheduling_exception_construction() -> None:
    exception = SchedulingException(
        trip_id=TripId("trip-1"),
        violated_constraints=[
            ConstraintViolation(
                constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
                trip_id=TripId("trip-1"),
                message="seat capacity exceeded",
            )
        ],
    )
    assert len(exception.violated_constraints) == 1


def test_scheduling_result_construction() -> None:
    result = SchedulingResult(operating_day=date(2026, 8, 18), assignments=[], exceptions=[])
    assert result.assignments == []
    assert result.exceptions == []


# --- Hashability (frozen dataclasses with set/list/dict fields) -----------
#
# frozen=True auto-generates __hash__ from all fields, which raises TypeError
# the moment any field is a set/list/dict. Trip, Driver, SchedulingRequest,
# SchedulingException, and SchedulingResult define an explicit __hash__ (via
# the shared _fields_hash helper) to fix this — these tests prove instances
# are actually usable as set members / dict keys, and that equal instances
# still hash equal even when a set field was built in a different order.


def test_trip_is_hashable() -> None:
    trip = Trip(
        trip_id=TripId("trip-1"),
        pickup_location=Location(latitude=43.65, longitude=-79.38),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.WHEELCHAIR,
        required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
    )
    assert trip in {trip}


def test_driver_hashable_with_equal_sets_built_in_different_order() -> None:
    driver_a = Driver(
        driver_id=DriverId("driver-1"),
        shift=_window(6, 14),
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY, VehicleType.WHEELCHAIR},
    )
    types_b: set[VehicleType] = set()
    types_b.add(VehicleType.WHEELCHAIR)
    types_b.add(VehicleType.AMBULATORY)
    driver_b = replace(driver_a, qualified_vehicle_types=types_b)

    assert driver_a == driver_b
    assert hash(driver_a) == hash(driver_b)


def test_scheduling_request_is_hashable() -> None:
    trip = Trip(
        trip_id=TripId("trip-1"),
        pickup_location=Location(latitude=43.65, longitude=-79.38),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )
    request = SchedulingRequest(
        operating_day=date(2026, 8, 18),
        operating_day_timezone="America/Toronto",
        trips=[trip],
        vehicles=[],
        drivers=[],
        pairings=[],
        vehicle_type_compatibility={VehicleType.AMBULATORY: {VehicleType.AMBULATORY}},
    )
    assert request in {request}


def test_scheduling_exception_is_hashable() -> None:
    exception = SchedulingException(
        trip_id=TripId("trip-1"),
        violated_constraints=[
            ConstraintViolation(
                constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
                trip_id=TripId("trip-1"),
                message="seat capacity exceeded",
            )
        ],
    )
    assert exception in {exception}


def test_scheduling_result_is_hashable() -> None:
    assignment = Assignment(
        trip_id=TripId("trip-1"),
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        scheduled_pickup_time=_aware(8),
        scheduled_dropoff_time=_aware(9),
    )
    exception = SchedulingException(
        trip_id=TripId("trip-2"),
        violated_constraints=[
            ConstraintViolation(
                constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
                trip_id=TripId("trip-2"),
                message="seat capacity exceeded",
            )
        ],
    )
    result = SchedulingResult(
        operating_day=date(2026, 8, 18), assignments=[assignment], exceptions=[exception]
    )
    assert result in {result}
