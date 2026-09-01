"""pilot -- a representative single-day scenario for MVP pilot-readiness verification
(docs/specs/pilot-readiness.md section 4).

SYNTHETIC ENGINEERING DATA. Not real operator data, not derived from any real transportation
operator, route, or passenger. Deterministically generated from a fixed seed -- the exact same
scenario every call (see test_sample_data.py's determinism test).

~23 trips, 6 driver-vehicle pairings (4 AMBULATORY, 2 WHEELCHAIR-capable) -- inside the
already-validated "medium" benchmark tier (20 trips/4 pairings), not the flaky 60-trip large tier.
Deliberately includes, all from real scheduling contention/feasibility under valid canonical
input -- never an artificially invalid input constructed merely to force an exception:

- Standard AMBULATORY and in-capacity WHEELCHAIR trips, reusing `normal.py`'s proven
  morning/afternoon demand-band construction (non-manufactured time-window pressure).
- Mixed vehicle types, per-pairing wheelchair-qualification (`DriverQualification.
  WHEELCHAIR_SERVICE`), vehicle `availability_window`, and driver `shift` constraints -- the same
  established constraint surface every existing dataset already models.
- Exactly one trip whose wheelchair demand (3) exceeds every vehicle's `wheelchair_capacity` (2)
  -- a single-cause, non-adversarial, guaranteed `INSUFFICIENT_WHEELCHAIR_CAPACITY` unscheduled
  outcome (the same *mechanism* `wheelchair_heavy.py` uses for its own "guarantee 2," reused
  standalone here without that dataset's adversarial simultaneous-pickup pigeonhole construction).
- Exactly one legitimate `return_trip_id` relationship -- a real return leg with its own feasible
  pickup window after the outbound trip's dropoff, canonically valid, no new scheduling rule
  beyond existing `return_trip_id`/IV5 semantics.
- ~40% of trips carry `appointment_time` with moderately tight margins. Whether this produces a
  nonzero-`lateness_seconds` scheduled trip is measured after construction and reported honestly
  in `sample-data/pilot/README.md` -- never forced.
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

_SEED = 20260305
_OPERATING_DAY = date(2026, 3, 5)
_NUM_RANDOM_TRIPS = 20
_NUM_AMBULATORY_PAIRINGS = 4
_NUM_WHEELCHAIR_PAIRINGS = 2

_SHIFT = TimeWindow(
    start=datetime(2026, 3, 5, 6, 0, tzinfo=UTC), end=datetime(2026, 3, 5, 20, 0, tzinfo=UTC)
)
_PICKUP_ROUTABILITY_CORRECTIONS = {
    "pilot-trip-4": (43.680, -79.310),
}
"""Pickup coordinates substituted after generation because the random draw produced a point a
real routing provider cannot reach.

Prompted by live Google Routes validation on 2026-09-01, not by any desire to change the
scheduling outcome. The generation box below (43.65 +/- 0.08, -79.38 +/- 0.08) extends roughly
9km south of 43.65, which crosses the Toronto shoreline, so a draw can legitimately land on open
water. `pilot-trip-4`'s pickup drew 43.5825, -79.3031 -- in Lake Ontario -- and the real Compute
Route Matrix correctly returned ROUTE_NOT_FOUND for every arc touching it. A live 1xN probe
confirmed this was the only unroutable point of the dataset's 50 (49/50 routable).

The replacement is a road-accessible point inside that same generation box (Danforth/Coxwell
area, east-side Toronto), chosen to keep the trip's east-side character. The random draw is still
performed for every trip, so every other value in this dataset is byte-identical; only this one
location is substituted. This changes what the dataset can prove against a live provider -- it is
not tuned toward any particular scheduled/unscheduled count.
"""

_MORNING_BAND = (7 * 60, 9 * 60)  # minutes-from-midnight
_AFTERNOON_BAND = (15 * 60, 17 * 60)


def _t(minute_of_day: int) -> datetime:
    return datetime(2026, 3, 5, 0, 0, tzinfo=UTC) + timedelta(minutes=minute_of_day)


def build_dataset() -> SampleDataset:
    rng = Random(_SEED)

    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []

    for i in range(_NUM_AMBULATORY_PAIRINGS):
        vehicle_id = VehicleId(f"pilot-vehicle-amb-{i}")
        driver_id = DriverId(f"pilot-driver-amb-{i}")
        depot = Location(
            latitude=43.65 + rng.uniform(-0.02, 0.02),
            longitude=-79.38 + rng.uniform(-0.02, 0.02),
            label=f"Pilot Depot AMB-{i} (fictional)",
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

    for i in range(_NUM_WHEELCHAIR_PAIRINGS):
        vehicle_id = VehicleId(f"pilot-vehicle-wc-{i}")
        driver_id = DriverId(f"pilot-driver-wc-{i}")
        depot = Location(
            latitude=43.65 + rng.uniform(-0.02, 0.02),
            longitude=-79.38 + rng.uniform(-0.02, 0.02),
            label=f"Pilot Depot WC-{i} (fictional)",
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

    trips: list[Trip] = []

    # Realistic demand-band trips (reuses normal.py's proven, non-manufactured pattern).
    for i in range(_NUM_RANDOM_TRIPS):
        band = _MORNING_BAND if rng.random() < 0.5 else _AFTERNOON_BAND
        window_start_minute = rng.randint(band[0], band[1] - 20)
        window_len = rng.randint(15, 40)
        pickup_window = TimeWindow(
            start=_t(window_start_minute), end=_t(window_start_minute + window_len)
        )

        is_wheelchair = rng.random() < 0.2
        pickup_latitude = 43.65 + rng.uniform(-0.08, 0.08)
        pickup_longitude = -79.38 + rng.uniform(-0.08, 0.08)
        # The draw always happens, so substituting a correction never shifts the RNG stream
        # for any other trip.
        correction = _PICKUP_ROUTABILITY_CORRECTIONS.get(f"pilot-trip-{i}")
        if correction is not None:
            pickup_latitude, pickup_longitude = correction
        pickup = Location(
            latitude=pickup_latitude,
            longitude=pickup_longitude,
            label=f"Pilot Pickup {i} (fictional)",
        )
        dropoff = Location(
            latitude=43.65 + rng.uniform(-0.08, 0.08),
            longitude=-79.38 + rng.uniform(-0.08, 0.08),
            label=f"Pilot Dropoff {i} (fictional)",
        )

        appointment_time = None
        if rng.random() < 0.4:
            # Tighter margin than normal.py's 15-45min -- deliberately closer pressure so a
            # naturally-occurring nonzero lateness case has a real chance to occur, never forced.
            appointment_time = pickup_window.end + timedelta(minutes=rng.randint(5, 25))

        trips.append(
            Trip(
                trip_id=TripId(f"pilot-trip-{i}"),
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

    # Legitimate return_trip_id relationship -- an outbound trip and its same-day return leg.
    # No existing sample dataset exercises this field at all.
    outbound_pickup = Location(
        latitude=43.700, longitude=-79.350, label="Pilot Outbound Pickup (fictional, clinic)"
    )
    outbound_dropoff = Location(
        latitude=43.660, longitude=-79.390, label="Pilot Outbound Dropoff (fictional, home)"
    )
    outbound_trip = Trip(
        trip_id=TripId("pilot-trip-return-outbound"),
        pickup_location=outbound_dropoff,  # picked up from home
        dropoff_location=outbound_pickup,  # dropped off at the clinic
        pickup_window=TimeWindow(start=_t(8 * 60), end=_t(8 * 60 + 30)),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )
    return_trip = Trip(
        trip_id=TripId("pilot-trip-return-leg"),
        pickup_location=outbound_pickup,  # picked up from the clinic
        dropoff_location=outbound_dropoff,  # returned home
        pickup_window=TimeWindow(start=_t(15 * 60), end=_t(15 * 60 + 30)),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
        return_trip_id=outbound_trip.trip_id,
    )
    trips.append(outbound_trip)
    trips.append(return_trip)

    # Guaranteed, single-cause, non-adversarial unscheduled outcome: wheelchair demand (3)
    # exceeds every vehicle's wheelchair_capacity (2), regardless of timing.
    overcapacity_trip = Trip(
        trip_id=TripId("pilot-trip-wc-overcapacity"),
        pickup_location=Location(
            latitude=43.710, longitude=-79.340, label="Pilot Overcapacity Pickup (fictional)"
        ),
        dropoff_location=Location(
            latitude=43.715, longitude=-79.335, label="Pilot Overcapacity Dropoff (fictional)"
        ),
        pickup_window=TimeWindow(start=_t(13 * 60), end=_t(14 * 60)),
        passenger_count=3,
        wheelchair_passenger_count=3,
        required_vehicle_type=VehicleType.WHEELCHAIR,
        required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
    )
    trips.append(overcapacity_trip)

    total_trips = _NUM_RANDOM_TRIPS + 2 + 1
    total_pairings = _NUM_AMBULATORY_PAIRINGS + _NUM_WHEELCHAIR_PAIRINGS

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
        name="pilot",
        description=(
            "SYNTHETIC. ~23 trips across 6 pairings for MVP pilot-readiness verification: "
            "realistic morning/afternoon demand bands, mixed AMBULATORY/WHEELCHAIR fleet, one "
            "legitimate return_trip_id relationship, and one guaranteed, non-adversarial "
            "wheelchair-overcapacity unscheduled trip. See sample-data/pilot/README.md for the "
            "measured outcome."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=total_trips,
            pairing_count=total_pairings,
            # Measured, not assumed (mirrors normal.py's own discipline): at this fixed seed,
            # exactly 1 trip (the guaranteed-by-construction overcapacity trip) is unscheduled;
            # all 22 others schedule. min==max records the actual reproducible outcome.
            min_scheduled=total_trips - 1,
            max_scheduled=total_trips - 1,
            known_reason_codes=frozenset(
                {
                    UnscheduledReasonCode.INSUFFICIENT_WHEELCHAIR_CAPACITY,
                    UnscheduledReasonCode.NO_COMPATIBLE_VEHICLE,
                    UnscheduledReasonCode.TRIP_QUALIFICATION_UNMET,
                }
            ),
            notes=(
                "Exactly 1 trip (pilot-trip-wc-overcapacity) is guaranteed unscheduled by "
                "construction (wheelchair demand exceeds every vehicle's capacity) -- checked "
                "against every pairing, it also co-occurs with NO_COMPATIBLE_VEHICLE/"
                "TRIP_QUALIFICATION_UNMET against the AMBULATORY pairings (honest multi-cause "
                "reporting, same as impossible.py's documented pattern). Measured outcome at "
                f"this seed: all other {total_trips - 1} trips schedule, zero appointment "
                "lateness (every APPOINTMENT_LATENESS fact observed was 0) -- not guaranteed by "
                "construction, just the reproducible, deterministic result of this scenario. See "
                "sample-data/pilot/README.md."
            ),
        ),
    )
