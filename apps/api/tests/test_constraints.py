"""Tests for HC1-HC13 (one valid + one invalid case per HC, matching the
spec's own Test Matrix), plus HC12 tolerance-boundary tests in both drift
directions, HC13 tolerance-margin tests, and a TRAVEL_ESTIMATE_UNAVAILABLE
test for every HC that resolves a travel estimate (HC8, HC9, HC10, HC12,
and the relocated HC13).
"""

from dataclasses import replace
from datetime import UTC, datetime

from dispatch_api.constraints import (
    HC12_TOLERANCE_SECONDS,
    ScheduledTrip,
    SequenceOrderError,
    check_hc1_seat_capacity,
    check_hc2_wheelchair_capacity,
    check_hc3_vehicle_type_compatibility,
    check_hc4_driver_vehicle_eligibility,
    check_hc5_driver_qualification,
    check_hc6_pickup_window,
    check_hc7_dropoff_window,
    check_hc8_start_of_day_reachability,
    check_hc9_inter_trip_reachability,
    check_hc10_end_of_day_reachability,
    check_hc11_resource_usable_window,
    check_hc12_travel_duration_consistency,
    check_trip_max_ride_time_feasibility,
    evaluate_pairing_sequence,
)
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)
from tests.fakes import FakeTravelTimeProvider

_PICKUP = Location(latitude=43.65, longitude=-79.38)
_DROPOFF = Location(latitude=43.66, longitude=-79.39)


def _aware(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 21, hour, minute, tzinfo=UTC)


def _window(start_hour: int, end_hour: int) -> TimeWindow:
    return TimeWindow(start=_aware(start_hour), end=_aware(end_hour))


def _valid_trip() -> Trip:
    return Trip(
        trip_id=TripId("trip-1"),
        pickup_location=_PICKUP,
        dropoff_location=_DROPOFF,
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )


def _valid_vehicle() -> Vehicle:
    return Vehicle(
        vehicle_id=VehicleId("vehicle-1"),
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=0,
        availability_window=_window(6, 18),
    )


def _valid_driver() -> Driver:
    return Driver(
        driver_id=DriverId("driver-1"),
        shift=_window(6, 14),
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY},
    )


def _valid_pairing() -> DriverVehiclePairing:
    return DriverVehiclePairing(
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        start_location=_PICKUP,
        end_location=_DROPOFF,
    )


def _valid_compatibility() -> VehicleTypeCompatibility:
    return {VehicleType.AMBULATORY: {VehicleType.AMBULATORY}}


def _valid_assignment(trip: Trip | None = None) -> Assignment:
    trip = trip or _valid_trip()
    return Assignment(
        trip_id=trip.trip_id,
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        scheduled_pickup_time=_aware(8, 15),
        scheduled_dropoff_time=_aware(8, 30),
    )


# --- HC1: seat capacity ------------------------------------------------


def test_hc1_valid_within_seat_capacity() -> None:
    trip = replace(_valid_trip(), passenger_count=4)
    vehicle = replace(_valid_vehicle(), seat_capacity=4)
    assert check_hc1_seat_capacity(trip, vehicle) is None


def test_hc1_invalid_exceeds_seat_capacity() -> None:
    trip = replace(_valid_trip(), passenger_count=5)
    vehicle = replace(_valid_vehicle(), seat_capacity=4)
    violation = check_hc1_seat_capacity(trip, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.SEAT_CAPACITY_EXCEEDED
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id is None
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


# --- HC2: wheelchair capacity --------------------------------------------


def test_hc2_valid_within_wheelchair_capacity() -> None:
    trip = replace(_valid_trip(), wheelchair_passenger_count=2)
    vehicle = replace(_valid_vehicle(), wheelchair_capacity=2)
    assert check_hc2_wheelchair_capacity(trip, vehicle) is None


def test_hc2_invalid_exceeds_wheelchair_capacity() -> None:
    trip = replace(_valid_trip(), wheelchair_passenger_count=3)
    vehicle = replace(_valid_vehicle(), wheelchair_capacity=2)
    violation = check_hc2_wheelchair_capacity(trip, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.WHEELCHAIR_CAPACITY_EXCEEDED
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id is None
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


# --- HC3: vehicle type compatibility --------------------------------------


def test_hc3_valid_compatible_vehicle_type() -> None:
    trip = replace(_valid_trip(), required_vehicle_type=VehicleType.AMBULATORY)
    vehicle = replace(_valid_vehicle(), vehicle_type=VehicleType.AMBULATORY)
    assert check_hc3_vehicle_type_compatibility(trip, vehicle, _valid_compatibility()) is None


def test_hc3_invalid_incompatible_vehicle_type() -> None:
    trip = replace(_valid_trip(), required_vehicle_type=VehicleType.WHEELCHAIR)
    vehicle = replace(_valid_vehicle(), vehicle_type=VehicleType.AMBULATORY)
    violation = check_hc3_vehicle_type_compatibility(trip, vehicle, _valid_compatibility())
    assert violation is not None
    assert violation.constraint_type == ConstraintType.VEHICLE_TYPE_INCOMPATIBLE
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id is None
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


# --- HC4: driver-vehicle operating eligibility ----------------------------


def test_hc4_valid_driver_qualified_for_vehicle_type() -> None:
    driver = replace(_valid_driver(), qualified_vehicle_types={VehicleType.AMBULATORY})
    vehicle = replace(_valid_vehicle(), vehicle_type=VehicleType.AMBULATORY)
    assert check_hc4_driver_vehicle_eligibility(_valid_trip(), driver, vehicle) is None


def test_hc4_invalid_driver_not_qualified_for_vehicle_type() -> None:
    trip = _valid_trip()
    driver = replace(_valid_driver(), qualified_vehicle_types={VehicleType.WHEELCHAIR})
    vehicle = replace(_valid_vehicle(), vehicle_type=VehicleType.AMBULATORY)
    violation = check_hc4_driver_vehicle_eligibility(trip, driver, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.DRIVER_VEHICLE_QUALIFICATION_MISMATCH
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


# --- HC5: trip-specific driver qualification ------------------------------


def test_hc5_valid_driver_has_required_qualifications() -> None:
    trip = replace(
        _valid_trip(), required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE}
    )
    driver = replace(_valid_driver(), qualifications={DriverQualification.WHEELCHAIR_SERVICE})
    assert check_hc5_driver_qualification(trip, driver) is None


def test_hc5_invalid_driver_missing_required_qualification() -> None:
    trip = replace(
        _valid_trip(), required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE}
    )
    driver = replace(_valid_driver(), qualifications=set())
    violation = check_hc5_driver_qualification(trip, driver)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRIP_DRIVER_QUALIFICATION_MISMATCH
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id is None


# --- HC6: pickup window ----------------------------------------------------


def test_hc6_valid_pickup_inside_window() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_pickup_time=_aware(8, 30))
    assert check_hc6_pickup_window(trip, assignment) is None


def test_hc6_invalid_pickup_outside_window() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_pickup_time=_aware(10, 0))
    violation = check_hc6_pickup_window(trip, assignment)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_PICKUP_WINDOW
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == assignment.driver_id
    assert violation.candidate_vehicle_id == assignment.vehicle_id


def test_hc6_invalid_pickup_before_window() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_pickup_time=_aware(7, 0))
    violation = check_hc6_pickup_window(trip, assignment)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_PICKUP_WINDOW


# --- HC7: dropoff window ----------------------------------------------------


def test_hc7_valid_dropoff_inside_window() -> None:
    trip = replace(_valid_trip(), dropoff_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_dropoff_time=_aware(8, 45))
    assert check_hc7_dropoff_window(trip, assignment) is None


def test_hc7_invalid_dropoff_outside_window() -> None:
    trip = replace(_valid_trip(), dropoff_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_dropoff_time=_aware(10, 0))
    violation = check_hc7_dropoff_window(trip, assignment)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_DROPOFF_WINDOW
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == assignment.driver_id
    assert violation.candidate_vehicle_id == assignment.vehicle_id


def test_hc7_invalid_dropoff_before_window() -> None:
    trip = replace(_valid_trip(), dropoff_window=_window(8, 9))
    assignment = replace(_valid_assignment(trip), scheduled_dropoff_time=_aware(7, 0))
    violation = check_hc7_dropoff_window(trip, assignment)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_DROPOFF_WINDOW


# --- HC8: start-of-day reachability -----------------------------------------


def test_hc8_valid_departure_after_window_opens() -> None:
    # start_location distinct from pickup_location so this exercises real
    # nonzero travel time, not a 0-duration same-location shortcut.
    pairing = replace(_valid_pairing(), start_location=_DROPOFF)
    trip = _valid_trip()
    assignment = _valid_assignment(trip)  # pickup 08:15, driver/vehicle window opens 06:00
    provider = FakeTravelTimeProvider()
    assert (
        check_hc8_start_of_day_reachability(
            pairing, trip, assignment, _valid_driver(), _valid_vehicle(), provider
        )
        is None
    )


def test_hc8_invalid_required_departure_before_window_opens() -> None:
    pairing = replace(_valid_pairing(), start_location=_DROPOFF)
    trip = _valid_trip()
    driver = replace(_valid_driver(), shift=_window(8, 14))
    vehicle = replace(_valid_vehicle(), availability_window=_window(8, 18))
    # pickup at 08:00 with real nonzero travel time from a distinct
    # start_location requires departure before 08:00, which is before the
    # 08:00 window open.
    assignment = replace(_valid_assignment(trip), scheduled_pickup_time=_aware(8, 0))
    provider = FakeTravelTimeProvider()
    violation = check_hc8_start_of_day_reachability(
        pairing, trip, assignment, driver, vehicle, provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.START_OF_DAY_UNREACHABLE
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


def test_hc8_provider_failure_becomes_travel_estimate_unavailable_violation() -> None:
    pairing = _valid_pairing()
    trip = _valid_trip()
    assignment = _valid_assignment(trip)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({pairing.start_location}))
    violation = check_hc8_start_of_day_reachability(
        pairing, trip, assignment, _valid_driver(), _valid_vehicle(), provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    assert violation.trip_id == trip.trip_id


# --- HC9: inter-trip reachability -------------------------------------------


def test_hc9_valid_sufficient_gap_between_trips() -> None:
    prior_trip = _valid_trip()
    prior_assignment = replace(
        _valid_assignment(prior_trip),
        scheduled_pickup_time=_aware(8, 0),
        scheduled_dropoff_time=_aware(8, 20),
    )
    next_trip = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(9, 10))
    next_assignment = replace(
        _valid_assignment(next_trip),
        scheduled_pickup_time=_aware(9, 0),
        scheduled_dropoff_time=_aware(9, 20),
    )
    provider = FakeTravelTimeProvider()
    assert (
        check_hc9_inter_trip_reachability(
            prior_trip, prior_assignment, next_trip, next_assignment, provider
        )
        is None
    )


def test_hc9_invalid_insufficient_gap_between_trips() -> None:
    prior_trip = _valid_trip()
    prior_assignment = replace(
        _valid_assignment(prior_trip),
        scheduled_pickup_time=_aware(8, 0),
        scheduled_dropoff_time=_aware(8, 20),
    )
    next_trip = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(8, 9))
    # next pickup immediately after prior dropoff — no travel time allowed.
    next_assignment = replace(
        _valid_assignment(next_trip),
        scheduled_pickup_time=_aware(8, 20),
        scheduled_dropoff_time=_aware(8, 40),
    )
    provider = FakeTravelTimeProvider()
    violation = check_hc9_inter_trip_reachability(
        prior_trip, prior_assignment, next_trip, next_assignment, provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.INTER_TRIP_UNREACHABLE
    assert violation.trip_id == next_trip.trip_id
    assert violation.candidate_driver_id == next_assignment.driver_id
    assert violation.candidate_vehicle_id == next_assignment.vehicle_id


def test_hc9_provider_failure_becomes_travel_estimate_unavailable_violation() -> None:
    prior_trip = _valid_trip()
    prior_assignment = _valid_assignment(prior_trip)
    next_trip = replace(_valid_trip(), trip_id=TripId("trip-2"))
    next_assignment = _valid_assignment(next_trip)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({_DROPOFF}))
    violation = check_hc9_inter_trip_reachability(
        prior_trip, prior_assignment, next_trip, next_assignment, provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    assert violation.trip_id == next_trip.trip_id


# --- HC10: end-of-day reachability ------------------------------------------


def test_hc10_valid_return_completes_before_window_closes() -> None:
    # end_location distinct from dropoff_location so this exercises real
    # nonzero travel time, not a 0-duration same-location shortcut.
    pairing = replace(_valid_pairing(), end_location=_PICKUP)
    trip = _valid_trip()
    assignment = _valid_assignment(trip)  # dropoff 08:30, windows close 14:00/18:00
    provider = FakeTravelTimeProvider()
    assert (
        check_hc10_end_of_day_reachability(
            pairing, trip, assignment, _valid_driver(), _valid_vehicle(), provider
        )
        is None
    )


def test_hc10_invalid_return_exceeds_window_close() -> None:
    pairing = replace(_valid_pairing(), end_location=_PICKUP)
    trip = _valid_trip()
    driver = replace(_valid_driver(), shift=_window(6, 9))
    vehicle = replace(_valid_vehicle(), availability_window=_window(6, 9))
    # dropoff at 08:59 plus real nonzero travel time back to end_location
    # pushes the required return past the 09:00 window close.
    assignment = replace(_valid_assignment(trip), scheduled_dropoff_time=_aware(8, 59))
    provider = FakeTravelTimeProvider()
    violation = check_hc10_end_of_day_reachability(
        pairing, trip, assignment, driver, vehicle, provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.END_OF_DAY_UNREACHABLE
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


def test_hc10_no_constraint_when_end_location_unset() -> None:
    pairing = replace(_valid_pairing(), end_location=None)
    trip = _valid_trip()
    assignment = _valid_assignment(trip)
    provider = FakeTravelTimeProvider()
    assert (
        check_hc10_end_of_day_reachability(
            pairing, trip, assignment, _valid_driver(), _valid_vehicle(), provider
        )
        is None
    )


def test_hc10_provider_failure_becomes_travel_estimate_unavailable_violation() -> None:
    pairing = _valid_pairing()  # end_location=_DROPOFF set -> HC10 applies
    trip = _valid_trip()
    assignment = _valid_assignment(trip)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({_DROPOFF}))
    violation = check_hc10_end_of_day_reachability(
        pairing, trip, assignment, _valid_driver(), _valid_vehicle(), provider
    )
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    assert violation.trip_id == trip.trip_id


# --- HC11: resource usable-window envelope ----------------------------------


def test_hc11_valid_instants_inside_shift_and_availability() -> None:
    trip = _valid_trip()
    assignment = _valid_assignment(trip)  # 08:15-08:30, shift/availability 06:00-14:00/18:00
    assert (
        check_hc11_resource_usable_window(trip, assignment, _valid_driver(), _valid_vehicle())
        is None
    )


def test_hc11_invalid_instant_outside_driver_shift() -> None:
    trip = _valid_trip()
    assignment = replace(_valid_assignment(trip), scheduled_dropoff_time=_aware(15, 0))
    driver = replace(_valid_driver(), shift=_window(6, 14))
    vehicle = _valid_vehicle()
    violation = check_hc11_resource_usable_window(trip, assignment, driver, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_RESOURCE_WINDOW
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


def test_hc11_invalid_pickup_instant_outside_driver_shift() -> None:
    # Isolates the pickup-instant branch of the check (the test above only
    # exercises the dropoff-instant branch).
    trip = _valid_trip()
    assignment = replace(_valid_assignment(trip), scheduled_pickup_time=_aware(5, 0))
    driver = replace(_valid_driver(), shift=_window(6, 14))
    vehicle = _valid_vehicle()
    violation = check_hc11_resource_usable_window(trip, assignment, driver, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_RESOURCE_WINDOW


def test_hc11_invalid_instant_outside_vehicle_availability() -> None:
    # Isolates the vehicle.availability_window branch (the tests above only
    # exercise driver.shift).
    trip = _valid_trip()
    assignment = _valid_assignment(trip)  # pickup 08:15, dropoff 08:30
    driver = _valid_driver()  # shift 06:00-14:00 covers both instants
    vehicle = replace(_valid_vehicle(), availability_window=_window(9, 18))
    violation = check_hc11_resource_usable_window(trip, assignment, driver, vehicle)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.OUTSIDE_RESOURCE_WINDOW
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == driver.driver_id
    assert violation.candidate_vehicle_id == vehicle.vehicle_id


# --- HC12: travel-duration consistency (+ tolerance boundary) --------------


def test_hc12_valid_duration_matches_travel_estimate_plus_dwell() -> None:
    trip = replace(_valid_trip(), dwell_time_minutes=5)
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    dropoff = datetime.fromtimestamp(
        pickup.timestamp() + 5 * 60 + estimate.duration_seconds, tz=UTC
    )
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    assert check_hc12_travel_duration_consistency(trip, assignment, provider) is None


def test_hc12_invalid_duration_mismatches_travel_estimate() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    # scheduled_dropoff_time far off from pickup + travel_estimate + dwell_time.
    assignment = replace(
        _valid_assignment(trip),
        scheduled_pickup_time=_aware(8, 0),
        scheduled_dropoff_time=_aware(11, 0),
    )
    violation = check_hc12_travel_duration_consistency(trip, assignment, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_DURATION_MISMATCH
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id == assignment.driver_id
    assert violation.candidate_vehicle_id == assignment.vehicle_id


def test_hc12_valid_drift_just_inside_tolerance() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    drift_seconds = HC12_TOLERANCE_SECONDS - 1
    dropoff = datetime.fromtimestamp(
        pickup.timestamp() + estimate.duration_seconds + drift_seconds, tz=UTC
    )
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    assert check_hc12_travel_duration_consistency(trip, assignment, provider) is None


def test_hc12_invalid_drift_just_outside_tolerance() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    drift_seconds = HC12_TOLERANCE_SECONDS + 1
    dropoff = datetime.fromtimestamp(
        pickup.timestamp() + estimate.duration_seconds + drift_seconds, tz=UTC
    )
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    violation = check_hc12_travel_duration_consistency(trip, assignment, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_DURATION_MISMATCH


def test_hc12_valid_negative_drift_just_inside_tolerance() -> None:
    # HC12's tolerance is symmetric: an early dropoff is tolerated the same
    # as a late one, within HC12_TOLERANCE_SECONDS.
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    drift_seconds = HC12_TOLERANCE_SECONDS - 1
    dropoff = datetime.fromtimestamp(
        pickup.timestamp() + estimate.duration_seconds - drift_seconds, tz=UTC
    )
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    assert check_hc12_travel_duration_consistency(trip, assignment, provider) is None


def test_hc12_invalid_negative_drift_just_outside_tolerance() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    drift_seconds = HC12_TOLERANCE_SECONDS + 1
    dropoff = datetime.fromtimestamp(
        pickup.timestamp() + estimate.duration_seconds - drift_seconds, tz=UTC
    )
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    violation = check_hc12_travel_duration_consistency(trip, assignment, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_DURATION_MISMATCH


def test_hc12_provider_failure_becomes_travel_estimate_unavailable_violation() -> None:
    trip = _valid_trip()
    assignment = _valid_assignment(trip)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({_DROPOFF}))
    violation = check_hc12_travel_duration_consistency(trip, assignment, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    assert violation.trip_id == trip.trip_id


# --- HC13 (relocated): per-Trip max-ride-time feasibility -------------------


def test_trip_max_ride_time_feasibility_valid_within_max_ride_minutes() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=60, dwell_time_minutes=0)
    provider = FakeTravelTimeProvider()
    assert check_trip_max_ride_time_feasibility(trip, provider) is None


def test_trip_max_ride_time_feasibility_invalid_exceeds_max_ride_minutes() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=0, dwell_time_minutes=0)
    provider = FakeTravelTimeProvider()
    violation = check_trip_max_ride_time_feasibility(trip, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.MAX_RIDE_TIME_EXCEEDED
    assert violation.trip_id == trip.trip_id
    assert violation.candidate_driver_id is None
    assert violation.candidate_vehicle_id is None


def test_trip_max_ride_time_feasibility_valid_with_headroom_beyond_tolerance() -> None:
    # Headroom comfortably larger than HC12_TOLERANCE_SECONDS -> passes even
    # after the tolerance margin is subtracted.
    trip = replace(_valid_trip(), dwell_time_minutes=0)
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    max_minutes = -(-(estimate.duration_seconds + HC12_TOLERANCE_SECONDS + 60) // 60)
    trip = replace(trip, max_ride_minutes=max_minutes)
    assert check_trip_max_ride_time_feasibility(trip, provider) is None


def test_trip_max_ride_time_feasibility_invalid_within_tolerance_margin() -> None:
    # Headroom under max_ride_minutes exists, but less than
    # HC12_TOLERANCE_SECONDS — the nominal duration alone would fit, but a
    # real HC12-legal assignment could still exceed max_ride_minutes, so
    # this must fail once the tolerance margin is subtracted.
    trip = replace(_valid_trip(), dwell_time_minutes=0)
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    minimal_max_minutes = -(-estimate.duration_seconds // 60)
    headroom = minimal_max_minutes * 60 - estimate.duration_seconds
    assert headroom < HC12_TOLERANCE_SECONDS  # sanity-check the fixture exercises the margin
    trip = replace(trip, max_ride_minutes=minimal_max_minutes)
    violation = check_trip_max_ride_time_feasibility(trip, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.MAX_RIDE_TIME_EXCEEDED


def test_trip_max_ride_time_feasibility_no_constraint_when_max_ride_minutes_unset() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=None)
    provider = FakeTravelTimeProvider()
    assert check_trip_max_ride_time_feasibility(trip, provider) is None


def test_trip_max_ride_time_feasibility_provider_failure_unavailable() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=60)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({_DROPOFF}))
    violation = check_trip_max_ride_time_feasibility(trip, provider)
    assert violation is not None
    assert violation.constraint_type == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    assert violation.trip_id == trip.trip_id


# --- evaluate_pairing_sequence (single-pairing sequence evaluator) ---------


def test_evaluate_pairing_sequence_empty_returns_no_violations() -> None:
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        [],
        _valid_compatibility(),
        FakeTravelTimeProvider(),
    )
    assert violations == []


def test_evaluate_pairing_sequence_valid_single_trip() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 15)
    dropoff = datetime.fromtimestamp(pickup.timestamp() + estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert violations == []


def test_evaluate_pairing_sequence_invalid_single_trip_hc1() -> None:
    trip = replace(_valid_trip(), passenger_count=5)
    provider = FakeTravelTimeProvider()
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 15)
    dropoff = datetime.fromtimestamp(pickup.timestamp() + estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(violations, list)
    assert any(v.constraint_type == ConstraintType.SEAT_CAPACITY_EXCEEDED for v in violations)


def test_evaluate_pairing_sequence_invalid_single_trip_hc8() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    pairing = replace(_valid_pairing(), start_location=_DROPOFF)
    driver = replace(_valid_driver(), shift=_window(8, 14))
    vehicle = replace(_valid_vehicle(), availability_window=_window(8, 18))
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 0)
    dropoff = datetime.fromtimestamp(pickup.timestamp() + estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    violations = evaluate_pairing_sequence(
        pairing, driver, vehicle, sequence, _valid_compatibility(), provider
    )
    assert isinstance(violations, list)
    assert any(v.constraint_type == ConstraintType.START_OF_DAY_UNREACHABLE for v in violations)


def test_evaluate_pairing_sequence_invalid_single_trip_hc10() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider()
    pairing = replace(_valid_pairing(), end_location=_PICKUP)
    driver = replace(_valid_driver(), shift=_window(6, 9))
    vehicle = replace(_valid_vehicle(), availability_window=_window(6, 9))
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    dropoff = _aware(8, 59)
    pickup = datetime.fromtimestamp(dropoff.timestamp() - estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    violations = evaluate_pairing_sequence(
        pairing, driver, vehicle, sequence, _valid_compatibility(), provider
    )
    assert isinstance(violations, list)
    assert any(v.constraint_type == ConstraintType.END_OF_DAY_UNREACHABLE for v in violations)


def test_evaluate_pairing_sequence_valid_two_trips() -> None:
    provider = FakeTravelTimeProvider()
    trip1 = _valid_trip()
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    pickup1 = _aware(8, 0)
    dropoff1 = datetime.fromtimestamp(pickup1.timestamp() + est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(9, 10))
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    pickup2 = _aware(9, 0)
    dropoff2 = datetime.fromtimestamp(pickup2.timestamp() + est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert violations == []


def test_evaluate_pairing_sequence_invalid_two_trips_hc9() -> None:
    provider = FakeTravelTimeProvider()
    trip1 = _valid_trip()
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    pickup1 = _aware(8, 0)
    dropoff1 = datetime.fromtimestamp(pickup1.timestamp() + est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(8, 9))
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    # trip2 pickup immediately at trip1's dropoff — no travel time allowed.
    pickup2 = dropoff1
    dropoff2 = datetime.fromtimestamp(pickup2.timestamp() + est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(violations, list)
    assert any(
        v.constraint_type == ConstraintType.INTER_TRIP_UNREACHABLE and v.trip_id == trip2.trip_id
        for v in violations
    )


def test_evaluate_pairing_sequence_two_trips_different_violations_both_collected() -> None:
    provider = FakeTravelTimeProvider()
    trip1 = replace(_valid_trip(), passenger_count=5)  # violates HC1
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    pickup1 = _aware(8, 0)
    dropoff1 = datetime.fromtimestamp(pickup1.timestamp() + est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    trip2 = replace(
        _valid_trip(),
        trip_id=TripId("trip-2"),
        pickup_window=_window(9, 10),
        passenger_count=3,
        wheelchair_passenger_count=3,  # violates HC2 (default wheelchair_capacity=0)
    )
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    pickup2 = _aware(9, 0)
    dropoff2 = datetime.fromtimestamp(pickup2.timestamp() + est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(violations, list)
    types = {v.constraint_type for v in violations}
    assert ConstraintType.SEAT_CAPACITY_EXCEEDED in types
    assert ConstraintType.WHEELCHAIR_CAPACITY_EXCEEDED in types


def test_evaluate_pairing_sequence_single_trip_two_violations_both_collected() -> None:
    provider = FakeTravelTimeProvider()
    trip = replace(_valid_trip(), passenger_count=5)  # violates HC1
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(10, 0)  # outside pickup_window(8,9) -> violates HC6
    dropoff = datetime.fromtimestamp(pickup.timestamp() + estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    violations = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(violations, list)
    types = {v.constraint_type for v in violations}
    assert ConstraintType.SEAT_CAPACITY_EXCEEDED in types
    assert ConstraintType.OUTSIDE_PICKUP_WINDOW in types


def test_evaluate_pairing_sequence_returns_error_on_decreasing_pickup_times() -> None:
    provider = FakeTravelTimeProvider()
    trip1 = _valid_trip()
    assignment1 = replace(_valid_assignment(trip1), scheduled_pickup_time=_aware(9, 0))
    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"))
    assignment2 = replace(_valid_assignment(trip2), scheduled_pickup_time=_aware(8, 0))
    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    result = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(result, SequenceOrderError)


def test_evaluate_pairing_sequence_allows_equal_pickup_times() -> None:
    # Equal pickup times pass the ordering precondition — HC9 (not the order
    # check) is what determines whether the resulting sequence is feasible.
    # This fixture is deliberately not otherwise HC12-consistent (dropoff
    # times are left at their unadjusted default) — only the ordering
    # precondition itself is under test here.
    provider = FakeTravelTimeProvider()
    trip1 = _valid_trip()
    assignment1 = replace(_valid_assignment(trip1), scheduled_pickup_time=_aware(8, 0))
    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"))
    assignment2 = replace(_valid_assignment(trip2), scheduled_pickup_time=_aware(8, 0))
    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    result = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(result, list)


def test_evaluate_pairing_sequence_hc8_only_checked_against_first_entry() -> None:
    provider = FakeTravelTimeProvider()
    pairing = replace(_valid_pairing(), start_location=_DROPOFF)
    driver = replace(_valid_driver(), shift=_window(8, 14))
    vehicle = replace(_valid_vehicle(), availability_window=_window(8, 18))

    trip1 = _valid_trip()
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    pickup1 = _aware(8, 0)  # requires departure before the 08:00 open -> HC8 violation
    dropoff1 = datetime.fromtimestamp(pickup1.timestamp() + est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    # trip2's pickup is ALSO 08:00 (same pairing.start_location and
    # pickup_location, so the same travel math applies) — if HC8 were
    # (incorrectly) checked against every entry instead of only the first,
    # this entry would produce a violation too. Proves the "only first
    # entry" scoping, not just that HC8 fires at all.
    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(8, 9))
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    pickup2 = _aware(8, 0)
    dropoff2 = datetime.fromtimestamp(pickup2.timestamp() + est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    result = evaluate_pairing_sequence(
        pairing, driver, vehicle, sequence, _valid_compatibility(), provider
    )
    assert isinstance(result, list)
    start_of_day_violations = [
        v for v in result if v.constraint_type == ConstraintType.START_OF_DAY_UNREACHABLE
    ]
    assert len(start_of_day_violations) == 1
    assert start_of_day_violations[0].trip_id == trip1.trip_id


def test_evaluate_pairing_sequence_hc10_only_checked_against_last_entry() -> None:
    provider = FakeTravelTimeProvider()
    pairing = replace(_valid_pairing(), end_location=_PICKUP)
    driver = replace(_valid_driver(), shift=_window(6, 9))
    vehicle = replace(_valid_vehicle(), availability_window=_window(6, 9))

    # trip1's dropoff is ALSO 08:59 (same pairing.end_location and
    # dropoff_location, so the same travel math applies) — if HC10 were
    # (incorrectly) checked against every entry instead of only the last,
    # this entry would produce a violation too. Proves the "only last
    # entry" scoping, not just that HC10 fires at all.
    trip1 = _valid_trip()
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    dropoff1 = _aware(8, 59)
    pickup1 = datetime.fromtimestamp(dropoff1.timestamp() - est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(8, 9))
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    dropoff2 = _aware(8, 59)  # the real return travel then exceeds the 09:00 close
    pickup2 = datetime.fromtimestamp(dropoff2.timestamp() - est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    sequence = [ScheduledTrip(trip1, assignment1), ScheduledTrip(trip2, assignment2)]
    result = evaluate_pairing_sequence(
        pairing, driver, vehicle, sequence, _valid_compatibility(), provider
    )
    assert isinstance(result, list)
    end_of_day_violations = [
        v for v in result if v.constraint_type == ConstraintType.END_OF_DAY_UNREACHABLE
    ]
    assert len(end_of_day_violations) == 1
    assert end_of_day_violations[0].trip_id == trip2.trip_id


def test_evaluate_pairing_sequence_hc9_checks_every_consecutive_pair() -> None:
    provider = FakeTravelTimeProvider()
    trip1 = _valid_trip()
    est1 = provider.get_travel_estimate(trip1.pickup_location, trip1.dropoff_location)
    pickup1 = _aware(7, 0)
    dropoff1 = datetime.fromtimestamp(pickup1.timestamp() + est1.duration_seconds, tz=UTC)
    assignment1 = replace(
        _valid_assignment(trip1), scheduled_pickup_time=pickup1, scheduled_dropoff_time=dropoff1
    )

    # trip1 -> trip2: a generous gap, satisfies HC9.
    trip2 = replace(_valid_trip(), trip_id=TripId("trip-2"), pickup_window=_window(8, 9))
    est2 = provider.get_travel_estimate(trip2.pickup_location, trip2.dropoff_location)
    pickup2 = _aware(8, 0)
    dropoff2 = datetime.fromtimestamp(pickup2.timestamp() + est2.duration_seconds, tz=UTC)
    assignment2 = replace(
        _valid_assignment(trip2), scheduled_pickup_time=pickup2, scheduled_dropoff_time=dropoff2
    )

    # trip2 -> trip3: zero gap, violates HC9 — this is the SECOND pair, not the first.
    trip3 = replace(_valid_trip(), trip_id=TripId("trip-3"), pickup_window=_window(8, 9))
    est3 = provider.get_travel_estimate(trip3.pickup_location, trip3.dropoff_location)
    pickup3 = dropoff2
    dropoff3 = datetime.fromtimestamp(pickup3.timestamp() + est3.duration_seconds, tz=UTC)
    assignment3 = replace(
        _valid_assignment(trip3), scheduled_pickup_time=pickup3, scheduled_dropoff_time=dropoff3
    )

    sequence = [
        ScheduledTrip(trip1, assignment1),
        ScheduledTrip(trip2, assignment2),
        ScheduledTrip(trip3, assignment3),
    ]
    result = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert isinstance(result, list)
    inter_trip_violations = [
        v for v in result if v.constraint_type == ConstraintType.INTER_TRIP_UNREACHABLE
    ]
    assert len(inter_trip_violations) == 1
    assert inter_trip_violations[0].trip_id == trip3.trip_id


def test_evaluate_pairing_sequence_excludes_hc13() -> None:
    provider = FakeTravelTimeProvider()
    trip = replace(_valid_trip(), max_ride_minutes=0)  # would fail HC13 if it were checked here
    estimate = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    pickup = _aware(8, 15)
    dropoff = datetime.fromtimestamp(pickup.timestamp() + estimate.duration_seconds, tz=UTC)
    assignment = replace(
        _valid_assignment(trip), scheduled_pickup_time=pickup, scheduled_dropoff_time=dropoff
    )
    sequence = [ScheduledTrip(trip, assignment)]
    result = evaluate_pairing_sequence(
        _valid_pairing(),
        _valid_driver(),
        _valid_vehicle(),
        sequence,
        _valid_compatibility(),
        provider,
    )
    assert result == []
