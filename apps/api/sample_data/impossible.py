"""impossible -- independently diagnosable failure/explanation coverage.

SYNTHETIC ENGINEERING DATA. Not real operator data. Deliberately constructed to demonstrate every
UnscheduledReasonCode the deterministic system currently produces, using only realistic,
understandable scenarios under the real domain model -- no invented fields, no exploited solver
quirks (docs/specs/sample-datasets.md decision D6).

The current placeholder VehicleType (2 members) / DriverQualification (1 member) enums (see
docs/ARCHITECTURE.md's Phase 3B decision log entry) make it structurally impossible to isolate
every reason code onto its own single-cause trip within one shared fleet: e.g. any trip that fails
on every AMBULATORY pairing is, by the same compatibility check, also incompatible with every
WHEELCHAIR pairing -- so NO_COMPATIBLE_VEHICLE naturally co-occurs with whatever else that trip
fails on, rather than needing (or permitting) a separate dedicated trip. This module accepts that
honestly: two trips are deliberately multi-cause (documented per-trip below), the remaining five
codes are cleanly isolated. All nine codes are confirmed present by test_sample_data.py.
"""

from datetime import UTC, date, datetime

from dispatch_api.explanations import UnscheduledReasonCode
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

_OPERATING_DAY = date(2026, 3, 4)


def _t(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, 4, hour, minute, tzinfo=UTC)


_DEPOT_AMB_PRIMARY = Location(
    latitude=43.650, longitude=-79.380, label="Sample Depot AMB-Primary (fictional)"
)
_DEPOT_AMB_SECONDARY = Location(
    latitude=43.660, longitude=-79.370, label="Sample Depot AMB-Secondary (fictional)"
)
_DEPOT_WC_GOOD = Location(
    latitude=43.640, longitude=-79.390, label="Sample Depot WC-Good (fictional)"
)
_DEPOT_WC_BAD_DRIVER = Location(
    latitude=43.670, longitude=-79.360, label="Sample Depot WC-BadDriver (fictional)"
)

_UNAVAILABLE_PICKUP = Location(
    latitude=43.700, longitude=-79.330, label="Sample Pickup Unreachable-Estimate (fictional)"
)
_UNAVAILABLE_DROPOFF = Location(
    latitude=43.710, longitude=-79.320, label="Sample Dropoff Unreachable-Estimate (fictional)"
)


def build_dataset() -> SampleDataset:
    vehicles = [
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-amb-primary"),
            vehicle_type=VehicleType.AMBULATORY,
            seat_capacity=4,
            wheelchair_capacity=0,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
        ),
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-amb-secondary"),
            vehicle_type=VehicleType.AMBULATORY,
            seat_capacity=4,
            wheelchair_capacity=0,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(9, 0)),
        ),
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-wc-good"),
            vehicle_type=VehicleType.WHEELCHAIR,
            seat_capacity=4,
            wheelchair_capacity=1,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
        ),
        Vehicle(
            vehicle_id=VehicleId("sample-vehicle-wc-bad-driver"),
            vehicle_type=VehicleType.WHEELCHAIR,
            seat_capacity=4,
            wheelchair_capacity=2,
            availability_window=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
        ),
    ]
    drivers = [
        Driver(
            driver_id=DriverId("sample-driver-amb-primary"),
            shift=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
            qualifications=set(),
            qualified_vehicle_types={VehicleType.AMBULATORY},
        ),
        Driver(
            driver_id=DriverId("sample-driver-amb-secondary"),
            shift=TimeWindow(start=_t(6, 0), end=_t(9, 0)),
            qualifications=set(),
            qualified_vehicle_types={VehicleType.AMBULATORY},
        ),
        Driver(
            driver_id=DriverId("sample-driver-wc-good"),
            shift=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
            qualifications={DriverQualification.WHEELCHAIR_SERVICE},
            qualified_vehicle_types={VehicleType.WHEELCHAIR},
        ),
        Driver(
            # Deliberately mismatched: drives a WHEELCHAIR-typed vehicle but is only
            # qualified for AMBULATORY -- the HC4/NO_QUALIFIED_DRIVER_FOR_VEHICLE case.
            driver_id=DriverId("sample-driver-wc-bad-driver"),
            shift=TimeWindow(start=_t(6, 0), end=_t(20, 0)),
            qualifications=set(),
            qualified_vehicle_types={VehicleType.AMBULATORY},
        ),
    ]
    pairings = [
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-amb-primary"),
            vehicle_id=VehicleId("sample-vehicle-amb-primary"),
            start_location=_DEPOT_AMB_PRIMARY,
            end_location=_DEPOT_AMB_PRIMARY,
        ),
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-amb-secondary"),
            vehicle_id=VehicleId("sample-vehicle-amb-secondary"),
            start_location=_DEPOT_AMB_SECONDARY,
            end_location=_DEPOT_AMB_SECONDARY,
        ),
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-wc-good"),
            vehicle_id=VehicleId("sample-vehicle-wc-good"),
            start_location=_DEPOT_WC_GOOD,
            end_location=_DEPOT_WC_GOOD,
        ),
        DriverVehiclePairing(
            driver_id=DriverId("sample-driver-wc-bad-driver"),
            vehicle_id=VehicleId("sample-vehicle-wc-bad-driver"),
            start_location=_DEPOT_WC_BAD_DRIVER,
            end_location=_DEPOT_WC_BAD_DRIVER,
        ),
    ]

    contention_instant = _t(14, 0)
    max_ride_pickup = Location(
        latitude=43.645, longitude=-79.385, label="Sample Pickup MaxRide (fictional)"
    )
    max_ride_dropoff = Location(
        latitude=43.665, longitude=-79.355, label="Sample Dropoff MaxRide (fictional)"
    )
    no_feasible_pickup = Location(
        latitude=43.652, longitude=-79.382, label="Sample Pickup Unreachable-Timing (fictional)"
    )

    trips = [
        # 1. INSUFFICIENT_SEAT_CAPACITY (+ NO_COMPATIBLE_VEHICLE on the wheelchair pairings,
        #    a genuine side effect: an AMBULATORY-required trip is never compatible with a
        #    WHEELCHAIR-typed vehicle under standard compatibility -- see module docstring).
        Trip(
            trip_id=TripId("sample-trip-seat-capacity"),
            pickup_location=Location(
                latitude=43.651, longitude=-79.381, label="Sample Pickup SeatCap (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.653, longitude=-79.383, label="Sample Dropoff SeatCap (fictional)"
            ),
            pickup_window=TimeWindow(start=_t(8, 0), end=_t(8, 30)),
            passenger_count=5,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        # 2. INSUFFICIENT_WHEELCHAIR_CAPACITY + NO_QUALIFIED_DRIVER_FOR_VEHICLE +
        #    TRIP_QUALIFICATION_UNMET (+ NO_COMPATIBLE_VEHICLE on the ambulatory pairings):
        #    demands 2 wheelchair seats (exceeds the "good" vehicle's capacity of 1) and
        #    requires WHEELCHAIR_SERVICE (the "bad driver" pairing's driver has neither the
        #    vehicle-type qualification nor this trip qualification).
        Trip(
            trip_id=TripId("sample-trip-wheelchair-multi-constraint"),
            pickup_location=Location(
                latitude=43.641, longitude=-79.389, label="Sample Pickup WCMulti (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.643, longitude=-79.387, label="Sample Dropoff WCMulti (fictional)"
            ),
            pickup_window=TimeWindow(start=_t(9, 0), end=_t(9, 30)),
            passenger_count=2,
            wheelchair_passenger_count=2,
            required_vehicle_type=VehicleType.WHEELCHAIR,
            required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        ),
        # 3. MAX_RIDE_TIME_INFEASIBLE: a 1-minute budget against a real multi-kilometre leg.
        Trip(
            trip_id=TripId("sample-trip-max-ride-time"),
            pickup_location=max_ride_pickup,
            dropoff_location=max_ride_dropoff,
            pickup_window=TimeWindow(start=_t(10, 0), end=_t(11, 0)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
            max_ride_minutes=1,
        ),
        # 4. TRAVEL_ESTIMATE_UNAVAILABLE: pickup/dropoff marked unavailable below.
        Trip(
            trip_id=TripId("sample-trip-travel-unavailable"),
            pickup_location=_UNAVAILABLE_PICKUP,
            dropoff_location=_UNAVAILABLE_DROPOFF,
            pickup_window=TimeWindow(start=_t(11, 0), end=_t(12, 0)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        # 5. NO_FEASIBLE_PAIRING: pickup pinned exactly at both ambulatory pairings' shift
        #    start (6:00) with a nonzero depot distance -- start-of-day unreachable on both,
        #    confirmed infeasible even alone by the explanations mini-resolve.
        Trip(
            trip_id=TripId("sample-trip-no-feasible-pairing"),
            pickup_location=no_feasible_pickup,
            dropoff_location=Location(
                latitude=43.654,
                longitude=-79.379,
                label="Sample Dropoff Unreachable-Timing (fictional)",
            ),
            pickup_window=TimeWindow(start=_t(6, 0), end=_t(6, 0)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        # 6/7. GLOBAL_SCHEDULING_CONTENTION: two trips, one exact pickup instant, in the
        #    afternoon when only the primary ambulatory pairing is still on shift (the
        #    secondary pairing's shift ends at 9:00) -- genuine single-pairing contention.
        Trip(
            trip_id=TripId("sample-trip-contention-a"),
            # Pickup/dropoff several km apart -- own-leg travel time must comfortably exceed
            # HC12_TOLERANCE_SECONDS (60s) so the dropoff-time slack (docs/ARCHITECTURE.md's
            # HC12 tolerance decision) can never place a dropoff before its own pickup. A
            # too-short leg here previously let two same-instant trips appear to share one
            # vehicle -- discovered while building this dataset, fixed by using a realistic
            # trip distance, not by touching HC1-HC13.
            pickup_location=Location(
                latitude=43.648, longitude=-79.378, label="Sample Pickup Contention-A (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.700, longitude=-79.320, label="Sample Dropoff Contention-A (fictional)"
            ),
            pickup_window=TimeWindow(start=contention_instant, end=contention_instant),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        ),
        Trip(
            trip_id=TripId("sample-trip-contention-b"),
            pickup_location=Location(
                latitude=43.647, longitude=-79.379, label="Sample Pickup Contention-B (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.600, longitude=-79.440, label="Sample Dropoff Contention-B (fictional)"
            ),
            pickup_window=TimeWindow(start=contention_instant, end=contention_instant),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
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

    travel_time_provider = SampleTravelTimeProvider(
        unavailable_locations=frozenset({_UNAVAILABLE_PICKUP, _UNAVAILABLE_DROPOFF})
    )

    return SampleDataset(
        name="impossible",
        description=(
            "SYNTHETIC. 7 trips, 4 pairings, each trip constructed to demonstrate one or more "
            "real UnscheduledReasonCode values -- no fabricated fields, no exploited solver "
            "quirks. See this module's docstring for which trips are multi-cause and why."
        ),
        request=request,
        travel_time_provider=travel_time_provider,
        expectation=DatasetExpectation(
            trip_count=len(trips),
            pairing_count=len(pairings),
            # Exactly one of the two contention trips always wins (neither is individually
            # infeasible, and exactly one pairing slot is available); every other trip is
            # infeasible by construction -- so exactly 1 is provable, not just a bound.
            min_scheduled=1,
            max_scheduled=1,
            known_reason_codes=frozenset(
                {
                    UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY,
                    UnscheduledReasonCode.INSUFFICIENT_WHEELCHAIR_CAPACITY,
                    UnscheduledReasonCode.NO_COMPATIBLE_VEHICLE,
                    UnscheduledReasonCode.NO_QUALIFIED_DRIVER_FOR_VEHICLE,
                    UnscheduledReasonCode.TRIP_QUALIFICATION_UNMET,
                    UnscheduledReasonCode.MAX_RIDE_TIME_INFEASIBLE,
                    UnscheduledReasonCode.TRAVEL_ESTIMATE_UNAVAILABLE,
                    UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
                    UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
                }
            ),
            notes=(
                "All nine UnscheduledReasonCode values are confirmed present by "
                "test_sample_data.py."
            ),
        ),
    )
