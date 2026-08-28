"""Regression test proving dispatch_api.services.canonical.py's extraction out of
fingerprint.py (docs/specs/scheduling-api.md section 13) did not change any existing
fingerprint value. Values below were captured from the pre-refactor fingerprint.py on a fixed
sample SchedulingRequest/SchedulingResult and must remain byte-identical forever.
"""

from datetime import UTC, date, datetime

from dispatch_api.models import (
    Assignment,
    Driver,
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
from dispatch_api.services.fingerprint import (
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)

_EXPECTED_INPUT_FINGERPRINT = "479882d7ca1ea989ec368380404407412df560a2d63b030cd46313b8f37d7103"
_EXPECTED_PROPOSAL_FINGERPRINT = "ab9c607a8c8124edaf01903ef50c517396cc597fa5206913cf61c170b7ea1bbb"


def _instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 5, 1, hour, minute, tzinfo=UTC)


def test_fixed_sample_input_fingerprint_unchanged_after_canonical_refactor() -> None:
    location_a = Location(latitude=43.65, longitude=-79.38, label="a")
    location_b = Location(latitude=43.66, longitude=-79.39, label="b")
    request = SchedulingRequest(
        operating_day=date(2026, 5, 1),
        operating_day_timezone="UTC",
        trips=[
            Trip(
                trip_id=TripId("trip-1"),
                pickup_location=location_a,
                dropoff_location=location_b,
                pickup_window=TimeWindow(start=_instant(8, 0), end=_instant(9, 0)),
                passenger_count=1,
                wheelchair_passenger_count=0,
                required_vehicle_type=VehicleType.AMBULATORY,
                required_driver_qualifications=set(),
            )
        ],
        vehicles=[
            Vehicle(
                vehicle_id=VehicleId("vehicle-1"),
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=2,
                availability_window=TimeWindow(start=_instant(6, 0), end=_instant(20, 0)),
            )
        ],
        drivers=[
            Driver(
                driver_id=DriverId("driver-1"),
                shift=TimeWindow(start=_instant(6, 0), end=_instant(20, 0)),
                qualifications=set(),
                qualified_vehicle_types={VehicleType.AMBULATORY},
            )
        ],
        pairings=[
            DriverVehiclePairing(
                driver_id=DriverId("driver-1"),
                vehicle_id=VehicleId("vehicle-1"),
                start_location=location_a,
                end_location=location_a,
            )
        ],
        vehicle_type_compatibility={VehicleType.AMBULATORY: {VehicleType.AMBULATORY}},
    )

    input_fingerprint = compute_input_fingerprint(request)

    assert input_fingerprint == _EXPECTED_INPUT_FINGERPRINT


def test_fixed_sample_proposal_fingerprint_unchanged_after_canonical_refactor() -> None:
    location_a = Location(latitude=43.65, longitude=-79.38, label="a")
    location_b = Location(latitude=43.66, longitude=-79.39, label="b")
    request = SchedulingRequest(
        operating_day=date(2026, 5, 1),
        operating_day_timezone="UTC",
        trips=[
            Trip(
                trip_id=TripId("trip-1"),
                pickup_location=location_a,
                dropoff_location=location_b,
                pickup_window=TimeWindow(start=_instant(8, 0), end=_instant(9, 0)),
                passenger_count=1,
                wheelchair_passenger_count=0,
                required_vehicle_type=VehicleType.AMBULATORY,
                required_driver_qualifications=set(),
            )
        ],
        vehicles=[
            Vehicle(
                vehicle_id=VehicleId("vehicle-1"),
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=2,
                availability_window=TimeWindow(start=_instant(6, 0), end=_instant(20, 0)),
            )
        ],
        drivers=[
            Driver(
                driver_id=DriverId("driver-1"),
                shift=TimeWindow(start=_instant(6, 0), end=_instant(20, 0)),
                qualifications=set(),
                qualified_vehicle_types={VehicleType.AMBULATORY},
            )
        ],
        pairings=[
            DriverVehiclePairing(
                driver_id=DriverId("driver-1"),
                vehicle_id=VehicleId("vehicle-1"),
                start_location=location_a,
                end_location=location_a,
            )
        ],
        vehicle_type_compatibility={VehicleType.AMBULATORY: {VehicleType.AMBULATORY}},
    )
    result = SchedulingResult(
        operating_day=date(2026, 5, 1),
        assignments=[
            Assignment(
                trip_id=TripId("trip-1"),
                driver_id=DriverId("driver-1"),
                vehicle_id=VehicleId("vehicle-1"),
                scheduled_pickup_time=_instant(8, 0),
                scheduled_dropoff_time=_instant(8, 30),
            )
        ],
        exceptions=[],
    )
    input_fingerprint = compute_input_fingerprint(request)

    proposal_fingerprint = compute_proposal_fingerprint(input_fingerprint, result)

    assert proposal_fingerprint == _EXPECTED_PROPOSAL_FINGERPRINT
