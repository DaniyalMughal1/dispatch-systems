"""Tests for the independent post-solve schedule validator
(dispatch_api.independent_validator).

Covers docs/specs/independent-validator.md's required test list: intentionally corrupted
SchedulingResult values built directly (never through schedule()), the HC1-HC13 mapping,
identity/partition/exclusivity checks, end_location=None handling, and integration coverage
against the real optimizer output for the approved sample datasets. Builder-function
convention mirrors test_optimizer.py/test_constraints.py (local, file-private, not imported
elsewhere).
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

import sample_data
from dispatch_api.independent_validator import (
    ScheduleValidationError,
    ValidationResult,
    ValidationViolation,
    ValidationViolationCode,
    validate_schedule,
    validate_schedule_or_raise,
)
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
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)
from dispatch_api.optimizer import schedule
from tests.fakes import FakeTravelTimeProvider

_NEAR_PICKUP = Location(latitude=43.65, longitude=-79.38, label="near-pickup")
_NEAR_DROPOFF = Location(latitude=43.66, longitude=-79.39, label="near-dropoff")
_DEPOT = Location(latitude=43.645, longitude=-79.375, label="depot")
_FAR_LOCATION = Location(latitude=44.0, longitude=-80.0, label="far")

_PROVIDER = FakeTravelTimeProvider()


def _instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 4, 1, hour, minute, tzinfo=UTC)


def _window(start: datetime, end: datetime) -> TimeWindow:
    return TimeWindow(start=start, end=end)


def _trip(
    trip_id: str = "trip-1",
    *,
    pickup_location: Location = _NEAR_PICKUP,
    dropoff_location: Location = _NEAR_DROPOFF,
    pickup_window: TimeWindow | None = None,
    dropoff_window: TimeWindow | None = None,
    passenger_count: int = 1,
    wheelchair_passenger_count: int = 0,
    required_vehicle_type: VehicleType = VehicleType.AMBULATORY,
    required_driver_qualifications: set[DriverQualification] | None = None,
    max_ride_minutes: int | None = None,
) -> Trip:
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=pickup_location,
        dropoff_location=dropoff_location,
        pickup_window=pickup_window or _window(_instant(8, 0), _instant(9, 0)),
        dropoff_window=dropoff_window,
        passenger_count=passenger_count,
        wheelchair_passenger_count=wheelchair_passenger_count,
        required_vehicle_type=required_vehicle_type,
        required_driver_qualifications=required_driver_qualifications or set(),
        max_ride_minutes=max_ride_minutes,
    )


def _vehicle(
    vehicle_id: str = "vehicle-1",
    *,
    vehicle_type: VehicleType = VehicleType.AMBULATORY,
    seat_capacity: int = 4,
    wheelchair_capacity: int = 2,
    availability_window: TimeWindow | None = None,
) -> Vehicle:
    return Vehicle(
        vehicle_id=VehicleId(vehicle_id),
        vehicle_type=vehicle_type,
        seat_capacity=seat_capacity,
        wheelchair_capacity=wheelchair_capacity,
        availability_window=availability_window or _window(_instant(6, 0), _instant(20, 0)),
    )


def _driver(
    driver_id: str = "driver-1",
    *,
    shift: TimeWindow | None = None,
    qualifications: set[DriverQualification] | None = None,
    qualified_vehicle_types: set[VehicleType] | None = None,
) -> Driver:
    return Driver(
        driver_id=DriverId(driver_id),
        shift=shift or _window(_instant(6, 0), _instant(20, 0)),
        qualifications=qualifications or set(),
        qualified_vehicle_types=qualified_vehicle_types or {VehicleType.AMBULATORY},
    )


def _pairing(
    driver_id: str = "driver-1",
    vehicle_id: str = "vehicle-1",
    *,
    start_location: Location = _DEPOT,
    end_location: Location | None = _DEPOT,
) -> DriverVehiclePairing:
    return DriverVehiclePairing(
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        start_location=start_location,
        end_location=end_location,
    )


def _compat() -> VehicleTypeCompatibility:
    return {
        VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
        VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR},
    }


def _request(
    trips: list[Trip],
    vehicles: list[Vehicle] | None = None,
    drivers: list[Driver] | None = None,
    pairings: list[DriverVehiclePairing] | None = None,
) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=date(2026, 4, 1),
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=vehicles if vehicles is not None else [_vehicle()],
        drivers=drivers if drivers is not None else [_driver()],
        pairings=pairings if pairings is not None else [_pairing()],
        vehicle_type_compatibility=_compat(),
    )


def _assignment(
    trip: Trip,
    *,
    driver_id: str = "driver-1",
    vehicle_id: str = "vehicle-1",
    pickup_time: datetime | None = None,
    dropoff_time: datetime | None = None,
) -> Assignment:
    """A genuinely HC1-HC13-clean assignment for `trip` by default: pickup at the trip's
    window start, dropoff computed from the real FakeTravelTimeProvider estimate for the
    trip's own pickup->dropoff leg -- every test starts from a valid baseline and corrupts
    exactly one thing."""
    resolved_pickup = pickup_time if pickup_time is not None else trip.pickup_window.start
    if dropoff_time is not None:
        resolved_dropoff = dropoff_time
    else:
        estimate = _PROVIDER.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
        resolved_dropoff = resolved_pickup + timedelta(seconds=estimate.duration_seconds)
    return Assignment(
        trip_id=trip.trip_id,
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        scheduled_pickup_time=resolved_pickup,
        scheduled_dropoff_time=resolved_dropoff,
    )


def _result(
    assignments: list[Assignment],
    exceptions: list[SchedulingException] | None = None,
) -> SchedulingResult:
    return SchedulingResult(
        operating_day=date(2026, 4, 1), assignments=assignments, exceptions=exceptions or []
    )


# --- Happy path, determinism, fail-loud wrapper -----------------------------


def test_valid_schedule_has_no_violations() -> None:
    trip = _trip()
    request = _request([trip])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    assert outcome == ValidationResult(valid=True, violations=())


def test_validate_schedule_is_deterministic() -> None:
    trip = _trip()
    request = _request([trip])
    result = _result([_assignment(trip)])
    assert validate_schedule(request, result, _PROVIDER) == validate_schedule(
        request, result, _PROVIDER
    )


def test_validate_schedule_or_raise_passes_for_valid_schedule() -> None:
    trip = _trip()
    request = _request([trip])
    validate_schedule_or_raise(request, _result([_assignment(trip)]), _PROVIDER)


def test_validate_schedule_or_raise_raises_for_invalid_schedule() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), driver_id=DriverId("no-such-driver"))
    with pytest.raises(ScheduleValidationError) as exc_info:
        validate_schedule_or_raise(request, _result([bad]), _PROVIDER)
    assert exc_info.value.violations[0].code == ValidationViolationCode.UNKNOWN_DRIVER_ID


def test_validation_result_rejects_contradictory_construction() -> None:
    violation = ValidationViolation(code=ValidationViolationCode.UNKNOWN_TRIP_ID)
    with pytest.raises(ValueError):
        ValidationResult(valid=True, violations=(violation,))
    with pytest.raises(ValueError):
        ValidationResult(valid=False, violations=())


def test_integrity_violations_never_fabricate_a_source_violation() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), trip_id=TripId("does-not-exist"))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    unknown = next(
        v for v in outcome.violations if v.code == ValidationViolationCode.UNKNOWN_TRIP_ID
    )
    assert unknown.source_violation is None


def test_hc_violations_preserve_the_real_source_violation() -> None:
    trip = _trip(passenger_count=5)
    request = _request([trip])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    hc1 = next(
        v
        for v in outcome.violations
        if v.code == ValidationViolationCode.HC1_SEAT_CAPACITY_EXCEEDED
    )
    assert hc1.source_violation is not None
    assert hc1.source_violation.constraint_type == ConstraintType.SEAT_CAPACITY_EXCEEDED


# --- Assignment identity/integrity ------------------------------------------


def test_duplicate_trip_assignment_detected() -> None:
    trip = _trip()
    request = _request(
        [trip],
        vehicles=[_vehicle(), _vehicle("vehicle-2")],
        drivers=[_driver(), _driver("driver-2")],
        pairings=[_pairing(), _pairing("driver-2", "vehicle-2")],
    )
    result = _result(
        [_assignment(trip), _assignment(trip, driver_id="driver-2", vehicle_id="vehicle-2")]
    )
    outcome = validate_schedule(request, result, _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.DUPLICATE_TRIP_ASSIGNMENT in codes


def test_unknown_trip_id_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), trip_id=TripId("does-not-exist"))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.UNKNOWN_TRIP_ID in codes


def test_unknown_driver_id_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), driver_id=DriverId("does-not-exist"))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.UNKNOWN_DRIVER_ID in codes


def test_unknown_vehicle_id_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), vehicle_id=VehicleId("does-not-exist"))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.UNKNOWN_VEHICLE_ID in codes


def test_unknown_pairing_detected() -> None:
    """A real driver and a real vehicle, individually, that are never actually paired
    together -- a malformed assignment/pairing-reference mismatch."""
    trip = _trip()
    request = _request(
        [trip],
        vehicles=[_vehicle(), _vehicle("vehicle-2")],
        drivers=[_driver(), _driver("driver-2")],
        pairings=[_pairing(), _pairing("driver-2", "vehicle-2")],
    )
    bad = replace(
        _assignment(trip), driver_id=DriverId("driver-2"), vehicle_id=VehicleId("vehicle-1")
    )
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.UNKNOWN_PAIRING in codes


def test_trip_scheduled_and_unscheduled_detected() -> None:
    trip = _trip()
    request = _request([trip])
    exception = SchedulingException(
        trip_id=trip.trip_id,
        violated_constraints=[
            ConstraintViolation(
                constraint_type=ConstraintType.RESOURCE_CONTENTION,
                trip_id=trip.trip_id,
                message="synthetic",
            )
        ],
    )
    outcome = validate_schedule(request, _result([_assignment(trip)], [exception]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.TRIP_SCHEDULED_AND_UNSCHEDULED in codes


def test_trip_missing_from_result_detected() -> None:
    trip = _trip()
    request = _request([trip])
    outcome = validate_schedule(request, _result([]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.TRIP_MISSING_FROM_RESULT in codes


# --- Vehicle/driver exclusivity and timing sanity ---------------------------


def _overlapping_pair_result() -> tuple[SchedulingRequest, SchedulingResult]:
    trip_a = _trip("trip-a")
    trip_b = _trip("trip-b")
    request = _request([trip_a, trip_b])
    a = _assignment(trip_a, pickup_time=_instant(8, 0))
    b = _assignment(trip_b, pickup_time=a.scheduled_dropoff_time - timedelta(seconds=30))
    return request, _result([a, b])


def test_vehicle_double_booking_detected() -> None:
    request, result = _overlapping_pair_result()
    outcome = validate_schedule(request, result, _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.VEHICLE_DOUBLE_BOOKED in codes


def test_driver_double_booking_detected() -> None:
    """Under IV7's one-driver-per-vehicle-pairing rule, two overlapping trips on the same
    pairing always trigger both VEHICLE_DOUBLE_BOOKED and DRIVER_DOUBLE_BOOKED together --
    the two checks are independently implemented (separate groupings; see
    dispatch_api.independent_validator._check_pairings vs. _check_driver_exclusivity) but
    necessarily agree here since one pairing means one driver and one vehicle. This test
    exercises DRIVER_DOUBLE_BOOKED's own, separately-coded check."""
    request, result = _overlapping_pair_result()
    outcome = validate_schedule(request, result, _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.DRIVER_DOUBLE_BOOKED in codes


def test_invalid_assignment_timing_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = replace(_assignment(trip), scheduled_dropoff_time=_instant(7, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.INVALID_ASSIGNMENT_TIMING in codes


# --- HC1-HC13 mapping --------------------------------------------------------


def test_hc1_seat_capacity_violation_detected() -> None:
    trip = _trip(passenger_count=5)
    request = _request([trip])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC1_SEAT_CAPACITY_EXCEEDED in codes


def test_hc2_wheelchair_capacity_violation_detected() -> None:
    trip = _trip(
        passenger_count=3,
        wheelchair_passenger_count=3,
        required_vehicle_type=VehicleType.WHEELCHAIR,
    )
    vehicle = _vehicle(vehicle_type=VehicleType.WHEELCHAIR, wheelchair_capacity=2)
    driver = _driver(qualified_vehicle_types={VehicleType.WHEELCHAIR})
    request = _request([trip], vehicles=[vehicle], drivers=[driver])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC2_WHEELCHAIR_CAPACITY_EXCEEDED in codes


def test_hc3_vehicle_type_incompatible_detected() -> None:
    trip = _trip(required_vehicle_type=VehicleType.WHEELCHAIR)
    request = _request([trip])  # default vehicle is AMBULATORY
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC3_VEHICLE_TYPE_INCOMPATIBLE in codes


def test_hc4_driver_vehicle_qualification_mismatch_detected() -> None:
    trip = _trip(required_vehicle_type=VehicleType.WHEELCHAIR)
    vehicle = _vehicle(vehicle_type=VehicleType.WHEELCHAIR)
    driver = _driver()  # only qualified for AMBULATORY
    request = _request([trip], vehicles=[vehicle], drivers=[driver])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH in codes


def test_hc5_trip_driver_qualification_mismatch_detected() -> None:
    trip = _trip(required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE})
    request = _request([trip])  # default driver has no qualifications
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH in codes


def test_hc6_outside_pickup_window_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = _assignment(trip, pickup_time=_instant(10, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC6_OUTSIDE_PICKUP_WINDOW in codes


def test_hc7_outside_dropoff_window_detected() -> None:
    trip = _trip(dropoff_window=_window(_instant(8, 0), _instant(8, 1)))
    request = _request([trip])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC7_OUTSIDE_DROPOFF_WINDOW in codes


def test_hc8_start_of_day_unreachable_detected() -> None:
    trip = _trip(
        pickup_location=_FAR_LOCATION,
        dropoff_location=_NEAR_DROPOFF,
        pickup_window=_window(_instant(6, 0), _instant(6, 5)),
    )
    request = _request([trip])  # depot is _DEPOT, far from _FAR_LOCATION; shift starts 6:00
    bad = _assignment(trip, pickup_time=_instant(6, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC8_START_OF_DAY_UNREACHABLE in codes


def test_hc9_inter_trip_unreachable_detected() -> None:
    trip_a = _trip("trip-a")
    trip_b = _trip(
        "trip-b",
        pickup_location=_FAR_LOCATION,
        dropoff_location=_FAR_LOCATION,
        pickup_window=_window(_instant(8, 0), _instant(20, 0)),
    )
    request = _request([trip_a, trip_b])
    a = _assignment(trip_a, pickup_time=_instant(8, 0))
    b = _assignment(trip_b, pickup_time=a.scheduled_dropoff_time + timedelta(seconds=1))
    outcome = validate_schedule(request, _result([a, b]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC9_INTER_TRIP_UNREACHABLE in codes


def test_hc10_end_of_day_unreachable_with_end_location_present() -> None:
    """end_location is present (not None) -- the real final-leg requirement is enforced."""
    trip = _trip(pickup_location=_FAR_LOCATION, dropoff_location=_FAR_LOCATION)
    vehicle = _vehicle(availability_window=_window(_instant(6, 0), _instant(8, 5)))
    driver = _driver(shift=_window(_instant(6, 0), _instant(8, 5)))
    request = _request([trip], vehicles=[vehicle], drivers=[driver])
    bad = _assignment(trip, pickup_time=_instant(8, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC10_END_OF_DAY_UNREACHABLE in codes


def test_end_location_none_valid_route_has_no_fake_return_requirement() -> None:
    """end_location=None must not create a fake return-to-depot requirement -- a schedule
    that would be END_OF_DAY_UNREACHABLE with a fixed end_location must validate cleanly
    when the pairing has none."""
    trip = _trip(pickup_location=_FAR_LOCATION, dropoff_location=_FAR_LOCATION)
    vehicle = _vehicle(availability_window=_window(_instant(6, 0), _instant(8, 5)))
    driver = _driver(shift=_window(_instant(6, 0), _instant(8, 5)))
    pairing = _pairing(end_location=None)
    request = _request([trip], vehicles=[vehicle], drivers=[driver], pairings=[pairing])
    assignment = _assignment(trip, pickup_time=_instant(8, 0))
    outcome = validate_schedule(request, _result([assignment]), _PROVIDER)
    assert outcome == ValidationResult(valid=True, violations=())


def test_hc11_outside_resource_window_detected() -> None:
    trip = _trip(pickup_window=_window(_instant(5, 0), _instant(5, 30)))
    request = _request([trip])  # default shift/availability starts 6:00
    bad = _assignment(trip, pickup_time=_instant(5, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC11_OUTSIDE_RESOURCE_WINDOW in codes


def test_hc12_travel_duration_mismatch_detected() -> None:
    trip = _trip()
    request = _request([trip])
    bad = _assignment(trip, dropoff_time=_instant(10, 0))
    outcome = validate_schedule(request, _result([bad]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC12_TRAVEL_DURATION_MISMATCH in codes


def test_hc13_max_ride_time_exceeded_detected() -> None:
    trip = _trip(max_ride_minutes=1)
    request = _request([trip])
    outcome = validate_schedule(request, _result([_assignment(trip)]), _PROVIDER)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.HC13_MAX_RIDE_TIME_EXCEEDED in codes


def test_missing_travel_estimate_detected() -> None:
    trip = _trip()
    request = _request([trip])
    provider = FakeTravelTimeProvider(
        unavailable_locations=frozenset({_NEAR_PICKUP, _NEAR_DROPOFF})
    )
    outcome = validate_schedule(request, _result([_assignment(trip)]), provider)
    codes = {v.code for v in outcome.violations}
    assert ValidationViolationCode.TRAVEL_ESTIMATE_UNAVAILABLE in codes


# --- Integration coverage against the real optimizer and sample datasets ---


@pytest.mark.parametrize("dataset_name", ["tiny", "normal", "wheelchair_heavy", "impossible"])
def test_sample_dataset_produces_a_valid_schedule(dataset_name: str) -> None:
    """The real optimizer's real output for each fast-tier representative dataset passes
    independent validation. Datasets may legitimately leave trips unscheduled (impossible
    and wheelchair_heavy both do, by design) -- that alone is never a violation; only an
    internally inconsistent or HC-violating result would be."""
    dataset = sample_data.load_dataset(dataset_name)
    result = schedule(dataset.request, dataset.travel_time_provider)
    outcome = validate_schedule(dataset.request, result, dataset.travel_time_provider)
    assert outcome == ValidationResult(valid=True, violations=())


@pytest.mark.benchmark
def test_stress_dataset_produces_a_valid_schedule() -> None:
    """Opt-in only (decision D7) -- not part of default CI. The stress dataset's own
    solve already costs ~18s (docs/specs/sample-datasets.md); this reuses that same real
    result rather than triggering a second, separate long-running solve."""
    dataset = sample_data.load_dataset("stress")
    result = schedule(dataset.request, dataset.travel_time_provider)
    outcome = validate_schedule(dataset.request, result, dataset.travel_time_provider)
    assert outcome == ValidationResult(valid=True, violations=())
