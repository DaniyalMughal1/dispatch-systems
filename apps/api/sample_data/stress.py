"""stress -- a larger synthetic scenario for future performance/regression engineering work.

SYNTHETIC ENGINEERING DATA. Not real operator data. Same generation style as
apps/api/tests/test_optimizer_benchmark.py's benchmark tiers: deterministically seeded, uniform
AMBULATORY, realistic spread -- performance/regression coverage, not explanation-case coverage.

Opt-in only (docs/specs/sample-datasets.md decision D5): this dataset is not part of the default
`uv run pytest` run. See apps/api/tests/test_sample_data_stress.py, which reuses the existing
`benchmark` pytest marker.

SIZE NOTE (decision D3): the requested 100-trip/20-pairing candidate was built and measured
against the real optimizer first, as required. It did not reach OPTIMAL within the per-phase
MAX_SOLVE_SECONDS=30.0 guard (phase A reached only FEASIBLE after ~31s). Per the approved safety
rule, MAX_SOLVE_SECONDS was not raised; the committed size was reduced instead. Measured
candidates: 100/20 failed (~31s), 80/16 failed (~52s), 70/14 failed (~41s), 65/13 failed (~39s),
60/12 succeeded reliably (~18s, confirmed deterministic across repeated runs), 60/10 succeeded
comfortably (~7.5s, matching the existing optimization-quality benchmark's large tier exactly).
60/12 was chosen as the committed default: the largest size that reliably reached OPTIMAL with
real margin below the guard, while still being a distinct, non-redundant scenario from the
existing 60/10 benchmark tier (same trip count, more pairings -- a different combinatorial
dimension). 150/30 was never attempted, per the approved instruction not to without stopping for
approval first.
"""

from datetime import UTC, date, datetime, timedelta
from random import Random

from dispatch_api.models import (
    Driver,
    DriverId,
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

_SEED = 42
_OPERATING_DAY = date(2026, 3, 5)
_SHIFT = TimeWindow(
    start=datetime(2026, 3, 5, 6, 0, tzinfo=UTC), end=datetime(2026, 3, 5, 20, 0, tzinfo=UTC)
)

# Reduced from the originally-requested 100/20 after measurement -- see this module's docstring
# SIZE NOTE for the full measured candidate list and rationale.
DEFAULT_NUM_TRIPS = 60
DEFAULT_NUM_PAIRINGS = 12


def build_dataset(
    num_trips: int = DEFAULT_NUM_TRIPS, num_pairings: int = DEFAULT_NUM_PAIRINGS
) -> SampleDataset:
    rng = Random(_SEED)

    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []
    for i in range(num_pairings):
        vehicle_id = VehicleId(f"sample-vehicle-{i}")
        driver_id = DriverId(f"sample-driver-{i}")
        depot = Location(
            latitude=43.6 + rng.uniform(-0.05, 0.05), longitude=-79.4 + rng.uniform(-0.05, 0.05)
        )
        vehicles.append(
            Vehicle(
                vehicle_id=vehicle_id,
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=2,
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
    for i in range(num_trips):
        pickup = Location(
            latitude=43.6 + rng.uniform(-0.1, 0.1), longitude=-79.4 + rng.uniform(-0.1, 0.1)
        )
        dropoff = Location(
            latitude=43.6 + rng.uniform(-0.1, 0.1), longitude=-79.4 + rng.uniform(-0.1, 0.1)
        )
        pickup_start = _SHIFT.start + timedelta(minutes=rng.randint(0, 12 * 60))
        pickup_end = pickup_start + timedelta(minutes=rng.randint(10, 40))
        appointment = pickup_end + timedelta(minutes=rng.randint(5, 30))
        trips.append(
            Trip(
                trip_id=TripId(f"sample-trip-{i}"),
                pickup_location=pickup,
                dropoff_location=dropoff,
                pickup_window=TimeWindow(start=pickup_start, end=pickup_end),
                passenger_count=1,
                wheelchair_passenger_count=0,
                required_vehicle_type=VehicleType.AMBULATORY,
                required_driver_qualifications=set(),
                appointment_time=appointment,
            )
        )

    request = SchedulingRequest(
        operating_day=_OPERATING_DAY,
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=vehicles,
        drivers=drivers,
        pairings=pairings,
        vehicle_type_compatibility={VehicleType.AMBULATORY: {VehicleType.AMBULATORY}},
    )

    return SampleDataset(
        name="stress",
        description=(
            f"SYNTHETIC. {num_trips} trips across {num_pairings} pairings, uniform AMBULATORY, "
            "deterministically generated -- an opt-in performance/regression engineering "
            "fixture, not an explanation-case dataset."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=num_trips,
            pairing_count=num_pairings,
            min_scheduled=0,
            max_scheduled=num_trips,
            known_reason_codes=frozenset(),
            notes="Performance/regression coverage only -- see test_sample_data_stress.py.",
        ),
    )
