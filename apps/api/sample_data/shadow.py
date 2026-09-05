"""shadow -- a realistic operating-day shape for shadow-pilot rehearsal (docs/SHADOW_PILOT.md).

SYNTHETIC ENGINEERING DATA. Not real operator data, not derived from any real transportation
operator, route, driver, or passenger. Deterministically generated from a fixed seed -- the exact
same scenario every call (see test_sample_data.py's determinism test).

42 trips, 8 driver-vehicle pairings (6 AMBULATORY, 2 WHEELCHAIR-capable). Sized from a measured
solve-time probe of pilot-shaped inputs (40 trips/8 pairings ~1.8s, 50/10 ~3.5-4.7s on the
development machine), deliberately below the 60-trip tier that has shown flaky solve behaviour.
Uses only rules the contract already approves (HC1-HC13, SO1/SO2, fixed pairings); no new
semantics were invented to make the day interesting.

What it adds over `pilot` (which stays the pilot-readiness verification dataset):

- Mixed shifts: four full-day AMBULATORY pairings, one morning-only and one afternoon-only
  AMBULATORY pairing, two full-day WHEELCHAIR pairings (one with `end_location=None`, i.e. no
  fixed return-to-depot requirement).
- Wheelchair trips carry `dwell_time_minutes=5` (lift loading), ~15% of trips carry
  `max_ride_minutes=90` (HC13), and ~10% carry a feasible `dropoff_window` (HC7) -- optional
  fields no other representative dataset exercises together.
- ~45% of trips carry `appointment_time` with tight margins (SO2 pressure).
- One legitimate `return_trip_id` pair.
- Three guaranteed, single-cause, non-adversarial unschedulable trips: wheelchair demand above
  every vehicle's capacity (HC2), seat demand above every vehicle's capacity (HC1), and a pickup
  window that lies entirely after every shift and availability window ends (HC11, surfaced as
  NO_FEASIBLE_PAIRING after the explanation layer's single-trip re-solve).

Every trip is valid canonical input. Whether any *further* trip goes unscheduled through genuine
contention, and whether any scheduled trip is late, is measured after construction and recorded
in `sample-data/shadow/README.md` -- never forced.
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

_SEED = 20260312
_OPERATING_DAY = date(2026, 3, 12)
_NUM_RANDOM_TRIPS = 37
_NUM_FULL_DAY_AMBULATORY_PAIRINGS = 4
_NUM_WHEELCHAIR_PAIRINGS = 2

_MORNING_BAND = (7 * 60, 9 * 60)  # minutes-from-midnight
_AFTERNOON_BAND = (15 * 60, 17 * 60)
_WHEELCHAIR_DWELL_MINUTES = 5
_MAX_RIDE_MINUTES = 90
MEASURED_SCHEDULED = 39
"""Measured with the real optimizer after construction (sample-data/shadow/README.md): the three
constructed unschedulable trips and no others. Re-measure and update if generation changes."""


def _t(minute_of_day: int) -> datetime:
    return datetime(2026, 3, 12, 0, 0, tzinfo=UTC) + timedelta(minutes=minute_of_day)


_FULL_DAY = TimeWindow(start=_t(6 * 60), end=_t(20 * 60))
_MORNING_SHIFT = TimeWindow(start=_t(6 * 60), end=_t(13 * 60))
_AFTERNOON_SHIFT = TimeWindow(start=_t(13 * 60), end=_t(20 * 60))


def _depot(rng: Random, label: str) -> Location:
    return Location(
        latitude=43.65 + rng.uniform(-0.02, 0.02),
        longitude=-79.38 + rng.uniform(-0.02, 0.02),
        label=label,
    )


def _ambulatory_pairing(
    rng: Random, index: int, shift: TimeWindow, *, end_at_depot: bool = True
) -> tuple[Vehicle, Driver, DriverVehiclePairing]:
    vehicle_id = VehicleId(f"shadow-vehicle-amb-{index}")
    driver_id = DriverId(f"shadow-driver-amb-{index}")
    depot = _depot(rng, f"Shadow Depot AMB-{index} (fictional)")
    vehicle = Vehicle(
        vehicle_id=vehicle_id,
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=0,
        availability_window=shift,
    )
    driver = Driver(
        driver_id=driver_id,
        shift=shift,
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY},
    )
    pairing = DriverVehiclePairing(
        driver_id=driver_id,
        vehicle_id=vehicle_id,
        start_location=depot,
        end_location=depot if end_at_depot else None,
    )
    return vehicle, driver, pairing


def _wheelchair_pairing(
    rng: Random, index: int, *, end_at_depot: bool
) -> tuple[Vehicle, Driver, DriverVehiclePairing]:
    vehicle_id = VehicleId(f"shadow-vehicle-wc-{index}")
    driver_id = DriverId(f"shadow-driver-wc-{index}")
    depot = _depot(rng, f"Shadow Depot WC-{index} (fictional)")
    vehicle = Vehicle(
        vehicle_id=vehicle_id,
        vehicle_type=VehicleType.WHEELCHAIR,
        seat_capacity=4,
        wheelchair_capacity=2,
        availability_window=_FULL_DAY,
    )
    driver = Driver(
        driver_id=driver_id,
        shift=_FULL_DAY,
        qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        qualified_vehicle_types={VehicleType.WHEELCHAIR},
    )
    pairing = DriverVehiclePairing(
        driver_id=driver_id,
        vehicle_id=vehicle_id,
        start_location=depot,
        end_location=depot if end_at_depot else None,
    )
    return vehicle, driver, pairing


def build_dataset() -> SampleDataset:
    rng = Random(_SEED)

    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []

    for i in range(_NUM_FULL_DAY_AMBULATORY_PAIRINGS):
        vehicle, driver, pairing = _ambulatory_pairing(rng, i, _FULL_DAY)
        vehicles.append(vehicle)
        drivers.append(driver)
        pairings.append(pairing)
    for i, shift in (
        (_NUM_FULL_DAY_AMBULATORY_PAIRINGS, _MORNING_SHIFT),
        (_NUM_FULL_DAY_AMBULATORY_PAIRINGS + 1, _AFTERNOON_SHIFT),
    ):
        vehicle, driver, pairing = _ambulatory_pairing(rng, i, shift)
        vehicles.append(vehicle)
        drivers.append(driver)
        pairings.append(pairing)
    for i in range(_NUM_WHEELCHAIR_PAIRINGS):
        vehicle, driver, pairing = _wheelchair_pairing(rng, i, end_at_depot=(i == 0))
        vehicles.append(vehicle)
        drivers.append(driver)
        pairings.append(pairing)

    trips: list[Trip] = []

    for i in range(_NUM_RANDOM_TRIPS):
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
            label=f"Shadow Pickup {i} (fictional)",
        )
        dropoff = Location(
            latitude=43.65 + rng.uniform(-0.08, 0.08),
            longitude=-79.38 + rng.uniform(-0.08, 0.08),
            label=f"Shadow Dropoff {i} (fictional)",
        )

        appointment_time = None
        if rng.random() < 0.45:
            appointment_time = pickup_window.end + timedelta(minutes=rng.randint(5, 25))

        # Every optional-field draw happens unconditionally so the RNG stream is stable.
        wants_max_ride = rng.random() < 0.15
        wants_dropoff_window = rng.random() < 0.10
        dropoff_window = None
        if wants_dropoff_window:
            # Feasible by construction: the earliest legal dropoff is at/after the pickup window
            # start, and the longest own leg inside the generation box is well under 45 minutes.
            dropoff_window = TimeWindow(
                start=pickup_window.start, end=pickup_window.end + timedelta(minutes=45)
            )

        trips.append(
            Trip(
                trip_id=TripId(f"shadow-trip-{i}"),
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
                dropoff_window=dropoff_window,
                max_ride_minutes=_MAX_RIDE_MINUTES if wants_max_ride else None,
                dwell_time_minutes=_WHEELCHAIR_DWELL_MINUTES if is_wheelchair else None,
            )
        )

    # Legitimate return_trip_id relationship -- an outbound trip and its same-day return leg.
    clinic = Location(latitude=43.700, longitude=-79.350, label="Shadow Clinic (fictional)")
    home = Location(latitude=43.660, longitude=-79.390, label="Shadow Home (fictional)")
    outbound_trip = Trip(
        trip_id=TripId("shadow-trip-return-outbound"),
        pickup_location=home,
        dropoff_location=clinic,
        pickup_window=TimeWindow(start=_t(8 * 60), end=_t(8 * 60 + 30)),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
        appointment_time=_t(9 * 60),
    )
    return_trip = Trip(
        trip_id=TripId("shadow-trip-return-leg"),
        pickup_location=clinic,
        dropoff_location=home,
        pickup_window=TimeWindow(start=_t(15 * 60), end=_t(15 * 60 + 30)),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
        return_trip_id=outbound_trip.trip_id,
    )
    trips.append(outbound_trip)
    trips.append(return_trip)

    # Guaranteed, single-cause, non-adversarial unschedulable trips.
    trips.append(
        Trip(
            trip_id=TripId("shadow-trip-wc-overcapacity"),
            pickup_location=Location(
                latitude=43.710, longitude=-79.340, label="Shadow Overcapacity Pickup (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.715, longitude=-79.335, label="Shadow Overcapacity Dropoff (fictional)"
            ),
            pickup_window=TimeWindow(start=_t(13 * 60), end=_t(14 * 60)),
            passenger_count=3,
            wheelchair_passenger_count=3,  # > every vehicle's wheelchair_capacity (2): HC2
            required_vehicle_type=VehicleType.WHEELCHAIR,
            required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
            dwell_time_minutes=_WHEELCHAIR_DWELL_MINUTES,
        )
    )
    trips.append(
        Trip(
            trip_id=TripId("shadow-trip-group-overcapacity"),
            pickup_location=Location(
                latitude=43.640, longitude=-79.420, label="Shadow Group Pickup (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.648, longitude=-79.400, label="Shadow Group Dropoff (fictional)"
            ),
            pickup_window=TimeWindow(start=_t(10 * 60), end=_t(11 * 60)),
            passenger_count=5,  # > every vehicle's seat_capacity (4): HC1
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        )
    )
    trips.append(
        Trip(
            trip_id=TripId("shadow-trip-after-hours"),
            pickup_location=Location(
                latitude=43.655, longitude=-79.370, label="Shadow After-hours Pickup (fictional)"
            ),
            dropoff_location=Location(
                latitude=43.670, longitude=-79.360, label="Shadow After-hours Dropoff (fictional)"
            ),
            # Entirely after every shift and availability window ends (20:00): HC11.
            pickup_window=TimeWindow(start=_t(21 * 60), end=_t(21 * 60 + 30)),
            passenger_count=1,
            wheelchair_passenger_count=0,
            required_vehicle_type=VehicleType.AMBULATORY,
            required_driver_qualifications=set(),
        )
    )

    total_trips = _NUM_RANDOM_TRIPS + 2 + 3
    total_pairings = _NUM_FULL_DAY_AMBULATORY_PAIRINGS + 2 + _NUM_WHEELCHAIR_PAIRINGS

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
        name="shadow",
        description=(
            "SYNTHETIC. 42 trips across 8 pairings shaped like a small operator's day for "
            "shadow-pilot rehearsal: mixed full/half-day shifts, wheelchair dwell time, HC7 "
            "dropoff windows and HC13 ride limits on some trips, tight appointments, one "
            "return_trip_id pair, and three guaranteed single-cause unschedulable trips. See "
            "sample-data/shadow/README.md for the measured outcome."
        ),
        request=request,
        travel_time_provider=SampleTravelTimeProvider(),
        expectation=DatasetExpectation(
            trip_count=total_trips,
            pairing_count=total_pairings,
            # Measured, not assumed (mirrors pilot.py): min==max records the reproducible outcome.
            min_scheduled=MEASURED_SCHEDULED,
            max_scheduled=MEASURED_SCHEDULED,
            known_reason_codes=frozenset(
                {
                    UnscheduledReasonCode.INSUFFICIENT_WHEELCHAIR_CAPACITY,
                    UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY,
                    UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
                    UnscheduledReasonCode.NO_COMPATIBLE_VEHICLE,
                    UnscheduledReasonCode.TRIP_QUALIFICATION_UNMET,
                }
            ),
            notes=(
                "Three trips are guaranteed unscheduled by construction, each with one primary "
                "cause: shadow-trip-wc-overcapacity (HC2), shadow-trip-group-overcapacity (HC1), "
                "shadow-trip-after-hours (HC11 -> NO_FEASIBLE_PAIRING). Checked against every "
                "pairing they also co-occur with NO_COMPATIBLE_VEHICLE/TRIP_QUALIFICATION_UNMET "
                "against incompatible vehicle types (honest multi-cause reporting). Measured "
                f"outcome at this seed: {MEASURED_SCHEDULED} of {total_trips} trips scheduled "
                "-- not guaranteed by construction, just the reproducible result. See "
                "sample-data/shadow/README.md."
            ),
        ),
    )
