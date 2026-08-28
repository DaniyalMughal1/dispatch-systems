"""wheelchair_heavy -- deterministic wheelchair capacity/resource pressure.

SYNTHETIC ENGINEERING DATA. Not real operator data. Two guarantees are provable by construction,
independent of solver internals (see docs/specs/sample-datasets.md section 4/7):

1. Five wheelchair trips share one exact (zero-width) pickup instant against only two
   wheelchair-capable pairings -- a pigeonhole argument: at most 2 of the 5 can ever be scheduled
   at that instant, so at least 3 are guaranteed unscheduled (NO_FEASIBLE_PAIRING or
   GLOBAL_SCHEDULING_CONTENTION).
2. One trip requests 3 wheelchair passengers against a fleet where every vehicle's
   wheelchair_capacity is 2 -- guaranteed INSUFFICIENT_WHEELCHAIR_CAPACITY regardless of timing.

Standard AMBULATORY filler trips (deterministically generated) round out the scenario so it isn't
purely adversarial.
"""

from datetime import UTC, date, datetime, timedelta
from random import Random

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

_SEED = 20260303
_OPERATING_DAY = date(2026, 3, 3)
_NUM_SIMULTANEOUS_WHEELCHAIR_TRIPS = 5
_NUM_WHEELCHAIR_PAIRINGS = 2
_NUM_AMBULATORY_PAIRINGS = 2
_NUM_FILLER_TRIPS = 14
# NOTE: solve time grows steeply with filler count for this adversarial structure (5 trips
# competing for one exact simultaneous instant) -- measured at implementation time: filler=18
# (24 trips total) took ~4.5s, filler=14 (20 trips total) takes ~0.2s. 14 was chosen to stay
# within the "fast, default CI" tier (docs/specs/sample-datasets.md section 9) while remaining
# at the low end of the originally-targeted 20-30 trip range.

_SHIFT = TimeWindow(
    start=datetime(2026, 3, 3, 6, 0, tzinfo=UTC), end=datetime(2026, 3, 3, 20, 0, tzinfo=UTC)
)
_SIMULTANEOUS_INSTANT = datetime(2026, 3, 3, 10, 0, tzinfo=UTC)


def _t(minute_of_day: int) -> datetime:
    return datetime(2026, 3, 3, 0, 0, tzinfo=UTC) + timedelta(minutes=minute_of_day)


def build_dataset() -> SampleDataset:
    rng = Random(_SEED)

    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []

    for i in range(_NUM_WHEELCHAIR_PAIRINGS):
        vehicle_id = VehicleId(f"sample-vehicle-wc-{i}")
        driver_id = DriverId(f"sample-driver-wc-{i}")
        depot = Location(
            latitude=43.65 + 0.01 * i,
            longitude=-79.38 - 0.01 * i,
            label=f"Sample Depot WC-{i} (fictional)",
        )
        vehicles.append(
            Vehicle(
                vehicle_id=vehicle_id,
                vehicle_type=VehicleType.WHEELCHAIR,
                seat_capacity=4,
                wheelchair_capacity=2,
                availability_window=_SHIFT,
            )
        )
        drivers.append(
            Driver(
                driver_id=driver_id,
                shift=_SHIFT,
                qualifications={DriverQualification.WHEELCHAIR_SERVICE},
                qualified_vehicle_types={VehicleType.WHEELCHAIR},
            )
        )
        pairings.append(
            DriverVehiclePairing(
                driver_id=driver_id, vehicle_id=vehicle_id, start_location=depot, end_location=depot
            )
        )

    for i in range(_NUM_AMBULATORY_PAIRINGS):
        vehicle_id = VehicleId(f"sample-vehicle-amb-{i}")
        driver_id = DriverId(f"sample-driver-amb-{i}")
        depot = Location(
            latitude=43.66 + 0.01 * i,
            longitude=-79.37 - 0.01 * i,
            label=f"Sample Depot AMB-{i} (fictional)",
        )
        vehicles.append(
            Vehicle(
                vehicle_id=vehicle_id,
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=0,
                availability_window=_SHIFT,
            )
        )
        drivers.append(
            Driver(
                driver_id=driver_id,
                shift=_SHIFT,
                qualifications=set(),
                qualified_vehicle_types={VehicleType.AMBULATORY},
            )
        )
        pairings.append(
            DriverVehiclePairing(
                driver_id=driver_id, vehicle_id=vehicle_id, start_location=depot, end_location=depot
            )
        )

    trips: list[Trip] = []

    # Guarantee 1: 5 simultaneous wheelchair trips, only 2 wheelchair-capable pairings.
    for i in range(_NUM_SIMULTANEOUS_WHEELCHAIR_TRIPS):
        pickup = Location(
            latitude=43.65 + rng.uniform(-0.05, 0.05),
            longitude=-79.38 + rng.uniform(-0.05, 0.05),
            label=f"Sample Pickup WC-Sim-{i} (fictional)",
        )
        dropoff = Location(
            latitude=43.65 + rng.uniform(-0.05, 0.05),
            longitude=-79.38 + rng.uniform(-0.05, 0.05),
            label=f"Sample Dropoff WC-Sim-{i} (fictional)",
        )
        trips.append(
            Trip(
                trip_id=TripId(f"sample-trip-wc-sim-{i}"),
                pickup_location=pickup,
                dropoff_location=dropoff,
                pickup_window=TimeWindow(start=_SIMULTANEOUS_INSTANT, end=_SIMULTANEOUS_INSTANT),
                passenger_count=1,
                wheelchair_passenger_count=1,
                required_vehicle_type=VehicleType.WHEELCHAIR,
                required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
            )
        )

    # Guarantee 2: wheelchair demand (3) exceeds every vehicle's wheelchair_capacity (2).
    trips.append(
        Trip(
            trip_id=TripId("sample-trip-wc-overcapacity"),
            pickup_location=Location(
                latitude=43.70, longitude=-79.35, label="Sample Pickup Overcap (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.71, longitude=-79.34, label="Sample Dropoff Overcap (fictional)"
            ),
            pickup_window=TimeWindow(start=_t(13 * 60), end=_t(14 * 60)),
            passenger_count=3,
            wheelchair_passenger_count=3,
            required_vehicle_type=VehicleType.WHEELCHAIR,
            required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        )
    )

    # Realistic AMBULATORY filler, spread through the day.
    for i in range(_NUM_FILLER_TRIPS):
        window_start_minute = rng.randint(7 * 60, 18 * 60)
        window_len = rng.randint(20, 45)
        pickup = Location(
            latitude=43.66 + rng.uniform(-0.06, 0.06),
            longitude=-79.37 + rng.uniform(-0.06, 0.06),
            label=f"Sample Pickup Filler-{i} (fictional)",
        )
        dropoff = Location(
            latitude=43.66 + rng.uniform(-0.06, 0.06),
            longitude=-79.37 + rng.uniform(-0.06, 0.06),
            label=f"Sample Dropoff Filler-{i} (fictional)",
        )
        trips.append(
            Trip(
                trip_id=TripId(f"sample-trip-filler-{i}"),
                pickup_location=pickup,
                dropoff_location=dropoff,
                pickup_window=TimeWindow(
                    start=_t(window_start_minute), end=_t(window_start_minute + window_len)
                ),
                passenger_count=1,
                wheelchair_passenger_count=0,
                required_vehicle_type=VehicleType.AMBULATORY,
                required_driver_qualifications=set(),
            )
        )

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

    total_trips = _NUM_SIMULTANEOUS_WHEELCHAIR_TRIPS + 1 + _NUM_FILLER_TRIPS
    total_pairings = _NUM_WHEELCHAIR_PAIRINGS + _NUM_AMBULATORY_PAIRINGS
    # At least 3 of the 5 simultaneous wheelchair trips, plus the 1 over-capacity trip, are
    # guaranteed unscheduled -- see this module's docstring. Filler trips are not guaranteed.
    guaranteed_unscheduled = (_NUM_SIMULTANEOUS_WHEELCHAIR_TRIPS - _NUM_WHEELCHAIR_PAIRINGS) + 1

    return SampleDataset(
        name="wheelchair_heavy",
        description=(
            "SYNTHETIC. Deterministic wheelchair capacity/resource pressure: 5 simultaneous "
            "wheelchair trips against 2 wheelchair-capable pairings (pigeonhole guarantee), "
            "plus 1 trip whose wheelchair demand exceeds every vehicle's capacity, plus "
            "realistic AMBULATORY filler."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=total_trips,
            pairing_count=total_pairings,
            min_scheduled=0,
            max_scheduled=total_trips - guaranteed_unscheduled,
            known_reason_codes=frozenset(
                {
                    UnscheduledReasonCode.INSUFFICIENT_WHEELCHAIR_CAPACITY,
                    UnscheduledReasonCode.NO_COMPATIBLE_VEHICLE,
                    UnscheduledReasonCode.TRIP_QUALIFICATION_UNMET,
                    UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
                }
            ),
            notes=(
                f"At least {guaranteed_unscheduled} trips are guaranteed unscheduled by "
                "construction (pigeonhole on the 5 simultaneous wheelchair trips, plus the "
                "over-capacity trip) -- a provable lower bound, not a solver guess."
            ),
        ),
    )
