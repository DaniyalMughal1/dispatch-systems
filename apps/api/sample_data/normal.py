"""normal -- a representative ordinary operating day.

SYNTHETIC ENGINEERING DATA. Not real operator data. Deterministically generated from a fixed
seed -- the exact same scenario every call (see test_sample_data.py's determinism test). Pickup
windows are deliberately concentrated into two realistic demand bands (a morning and an afternoon
band), not spread uniformly across the day, to give the dataset a genuine, non-manufactured chance
at realistic sequencing pressure -- the actual observed outcome is measured and documented after
implementation (docs/specs/sample-datasets.md decision D4), never forced.

~30 trips, 6 driver-vehicle pairings (4 AMBULATORY, 2 WHEELCHAIR-capable). One pairing has
end_location=None, exercising the circuit-closure fix with a real, non-toy scenario.
"""

from datetime import UTC, date, datetime, timedelta
from random import Random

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

_SEED = 20260302
_OPERATING_DAY = date(2026, 3, 2)
_NUM_TRIPS = 30
_NUM_AMBULATORY_PAIRINGS = 4
_NUM_WHEELCHAIR_PAIRINGS = 2

_SHIFT = TimeWindow(
    start=datetime(2026, 3, 2, 6, 0, tzinfo=UTC), end=datetime(2026, 3, 2, 20, 0, tzinfo=UTC)
)
_MORNING_BAND = (7 * 60, 9 * 60)  # minutes-from-midnight
_AFTERNOON_BAND = (15 * 60, 17 * 60)


def _t(minute_of_day: int) -> datetime:
    return datetime(2026, 3, 2, 0, 0, tzinfo=UTC) + timedelta(minutes=minute_of_day)


def build_dataset() -> SampleDataset:
    rng = Random(_SEED)

    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []

    for i in range(_NUM_AMBULATORY_PAIRINGS):
        vehicle_id = VehicleId(f"sample-vehicle-amb-{i}")
        driver_id = DriverId(f"sample-driver-amb-{i}")
        depot = Location(
            latitude=43.65 + rng.uniform(-0.02, 0.02),
            longitude=-79.38 + rng.uniform(-0.02, 0.02),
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
        # Exactly one AMBULATORY pairing has no fixed end_location -- exercises the
        # circuit-closure fix (docs/ARCHITECTURE.md's 2026-08-27 end_location=None entry).
        end_location = None if i == 0 else depot
        pairings.append(
            DriverVehiclePairing(
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                start_location=depot,
                end_location=end_location,
            )
        )

    for i in range(_NUM_WHEELCHAIR_PAIRINGS):
        vehicle_id = VehicleId(f"sample-vehicle-wc-{i}")
        driver_id = DriverId(f"sample-driver-wc-{i}")
        depot = Location(
            latitude=43.65 + rng.uniform(-0.02, 0.02),
            longitude=-79.38 + rng.uniform(-0.02, 0.02),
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
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                start_location=depot,
                end_location=depot,
            )
        )

    trips: list[Trip] = []
    for i in range(_NUM_TRIPS):
        band = _MORNING_BAND if rng.random() < 0.5 else _AFTERNOON_BAND
        window_start_minute = rng.randint(band[0], band[1] - 20)
        window_len = rng.randint(15, 40)
        pickup_window = TimeWindow(
            start=_t(window_start_minute), end=_t(window_start_minute + window_len)
        )

        is_wheelchair = rng.random() < 0.2
        pickup = Location(
            latitude=43.65 + rng.uniform(-0.08, 0.08),
            longitude=-79.38 + rng.uniform(-0.08, 0.08),
            label=f"Sample Pickup {i} (fictional)",
        )
        dropoff = Location(
            latitude=43.65 + rng.uniform(-0.08, 0.08),
            longitude=-79.38 + rng.uniform(-0.08, 0.08),
            label=f"Sample Dropoff {i} (fictional)",
        )

        appointment_time = None
        if rng.random() < 0.4:
            appointment_time = pickup_window.end + timedelta(minutes=rng.randint(15, 45))

        trips.append(
            Trip(
                trip_id=TripId(f"sample-trip-{i}"),
                pickup_location=pickup,
                dropoff_location=dropoff,
                pickup_window=pickup_window,
                passenger_count=1 if not is_wheelchair else rng.choice([1, 1, 2]),
                wheelchair_passenger_count=1 if is_wheelchair else 0,
                required_vehicle_type=(
                    VehicleType.WHEELCHAIR if is_wheelchair else VehicleType.AMBULATORY
                ),
                required_driver_qualifications=(
                    {DriverQualification.WHEELCHAIR_SERVICE} if is_wheelchair else set()
                ),
                appointment_time=appointment_time,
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

    return SampleDataset(
        name="normal",
        description=(
            "SYNTHETIC. ~30 trips across 6 pairings, realistic morning/afternoon demand "
            "bands, mixed AMBULATORY/WHEELCHAIR fleet, one pairing with no fixed end "
            "location. See sample-data/normal/README.md for the measured outcome."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=_NUM_TRIPS,
            pairing_count=_NUM_AMBULATORY_PAIRINGS + _NUM_WHEELCHAIR_PAIRINGS,
            # Measured, not assumed (decision D4): this realistic demand-band construction
            # produces zero contention at this seed/size -- all 30 trips schedule. That is a
            # legitimate, honest outcome (a comfortably-provisioned fleet), not a defect. See
            # this stage's implementation report and sample-data/normal/README.md.
            min_scheduled=_NUM_TRIPS,
            max_scheduled=_NUM_TRIPS,
            known_reason_codes=frozenset(),
            notes=(
                "Realistic demand density, not manufactured contention. Measured outcome: all "
                f"{_NUM_TRIPS} trips schedule, zero exceptions, at the fixed seed used here -- "
                "not guaranteed by construction the way tiny/wheelchair_heavy's outcomes are, "
                "just the reproducible, deterministic result of this specific scenario."
            ),
        ),
    )
