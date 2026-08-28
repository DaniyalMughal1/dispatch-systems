"""tiny -- a small, human-inspectable representative scheduling dataset.

SYNTHETIC ENGINEERING DATA. Not real operator data, not derived from any real transportation
operator, route, or passenger. All locations, identifiers, and times are fictional placeholders
chosen for reproducibility and readability, not for geographic accuracy.

5 trips, 2 driver-vehicle pairings. Every trip is individually and jointly feasible by
construction -- this is a sanity/demo case, not a contention or failure scenario (see
wheelchair_heavy.py / impossible.py for those). See docs/specs/sample-datasets.md.
"""

from datetime import UTC, date, datetime

from dispatch_api.models import (
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)

from .travel import SampleTravelTimeProvider
from .types import DatasetExpectation, SampleDataset

_OPERATING_DAY = date(2026, 3, 2)


def _t(hour: int, minute: int = 0) -> datetime:
    return datetime(
        _OPERATING_DAY.year, _OPERATING_DAY.month, _OPERATING_DAY.day, hour, minute, tzinfo=UTC
    )


_DEPOT_A = Location(latitude=43.651, longitude=-79.381, label="Sample Depot A (fictional)")
_DEPOT_B = Location(latitude=43.665, longitude=-79.394, label="Sample Depot B (fictional)")

_PICKUP_1 = Location(latitude=43.660, longitude=-79.385, label="Sample Pickup 1 (fictional)")
_DROPOFF_1 = Location(latitude=43.670, longitude=-79.370, label="Sample Dropoff 1 (fictional)")
_PICKUP_2 = Location(latitude=43.645, longitude=-79.400, label="Sample Pickup 2 (fictional)")
_DROPOFF_2 = Location(latitude=43.655, longitude=-79.375, label="Sample Dropoff 2 (fictional)")
_PICKUP_3 = Location(latitude=43.672, longitude=-79.390, label="Sample Pickup 3 (fictional)")
_DROPOFF_3 = Location(latitude=43.680, longitude=-79.360, label="Sample Dropoff 3 (fictional)")
_PICKUP_4 = Location(latitude=43.640, longitude=-79.360, label="Sample Pickup 4 (fictional)")
_DROPOFF_4 = Location(latitude=43.630, longitude=-79.390, label="Sample Dropoff 4 (fictional)")
_PICKUP_5 = Location(latitude=43.658, longitude=-79.410, label="Sample Pickup 5 (fictional)")
_DROPOFF_5 = Location(latitude=43.668, longitude=-79.420, label="Sample Dropoff 5 (fictional)")


def build_dataset() -> SampleDataset:
    vehicles = [
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-1"),
            vehicle_type=VehicleType.AMBULATORY,
            seat_capacity=4,
            wheelchair_capacity=0,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
        ),
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-2"),
            vehicle_type=VehicleType.WHEELCHAIR,
            seat_capacity=4,
            wheelchair_capacity=2,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
        ),
    ]
    drivers = [
        Driver(
            driver_id=DriverId("sample-driver-1"),
            shift=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
            qualifications=set(),
            qualified_vehicle_types={VehicleType.AMBULATORY},
        ),
        Driver(
            driver_id=DriverId("sample-driver-2"),
            shift=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
            qualifications={DriverQualification.WHEELCHAIR_SERVICE},
            qualified_vehicle_types={VehicleType.WHEELCHAIR},
        ),
    ]
    pairings = [
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-1"),
            vehicle_id=VehicleId("sample-vehicle-1"),
            start_location=_DEPOT_A,
            end_location=_DEPOT_A,
        ),
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-2"),
            vehicle_id=VehicleId("sample-vehicle-2"),
            start_location=_DEPOT_B,
            end_location=_DEPOT_B,
        ),
    ]
    trips = [
        Trip(
            trip_id=TripId("sample-trip-1"),
            pickup_location=_PICKUP_1,
            dropoff_location=_DROPOFF_1,
            pickup_window=TimeWindow(start=_t(8, 0), end=_t(9, 0)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
            appointment_time=_t(8, 45),
        ),
        Trip(
            trip_id=TripId("sample-trip-2"),
            pickup_location=_PICKUP_2,
            dropoff_location=_DROPOFF_2,
            pickup_window=TimeWindow(start=_t(10, 0), end=_t(11, 0)),
            dropoff_window=TimeWindow(start=_t(10, 0), end=_t(12, 0)),
            passenger_count=2,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        Trip(
            trip_id=TripId("sample-trip-3"),
            pickup_location=_PICKUP_3,
            dropoff_location=_DROPOFF_3,
            pickup_window=TimeWindow(start=_t(9, 0), end=_t(10, 0)),
            passenger_count=1,
            wheelchair_passenger_count=1,
            required_vehicle_type=VehicleType.WHEELCHAIR,
            required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        ),
        Trip(
            trip_id=TripId("sample-trip-4"),
            pickup_location=_PICKUP_4,
            dropoff_location=_DROPOFF_4,
            pickup_window=TimeWindow(start=_t(13, 0), end=_t(14, 0)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        Trip(
            trip_id=TripId("sample-trip-5"),
            pickup_location=_PICKUP_5,
            dropoff_location=_DROPOFF_5,
            pickup_window=TimeWindow(start=_t(14, 0), end=_t(15, 0)),
            passenger_count=1,
            wheelchair_passenger_count=1,
            required_vehicle_type=VehicleType.WHEELCHAIR,
            required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        ),
    ]

    request = SchedulingRequest(
        operating_day=_OPERATING_DAY,
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=vehicles,
        drivers=drivers,
        pairings=pairings,
        vehicle_type_compatibility={
            VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
            VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR},
        },
    )

    return SampleDataset(
        name="tiny",
        description=(
            "SYNTHETIC. 5 trips, 2 pairings, all individually and jointly feasible by "
            "construction -- a sanity/demo case, not a contention scenario."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=5,
            pairing_count=2,
            min_scheduled=5,
            max_scheduled=5,
            known_reason_codes=frozenset(),
            notes="All 5 trips are expected to schedule; zero exceptions by construction.",
        ),
    )
