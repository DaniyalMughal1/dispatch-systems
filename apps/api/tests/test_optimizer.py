"""Tests for the Phase 3D Slice 1-2 CP-SAT scheduling solver (dispatch_api.optimizer).

Covers the spec's required test list, the empty-pairing/pairing_used edge
cases from the approved AddCircuit correction, the bounded HC12 dropoff-slack
fix (a narrow dropoff_window that only a drifted-but-legal dropoff can
satisfy), and Slice 2's SO2 lateness-minimization secondary objective.
Builder-function convention mirrors test_constraints.py (local, file-private,
not imported elsewhere).
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

import dispatch_api.optimizer as optimizer
from dispatch_api.constraints import HC12_TOLERANCE_SECONDS
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    TravelEstimate,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)
from dispatch_api.optimizer import OptimizerInternalError, schedule
from dispatch_api.travel import BatchTravelTimeProvider
from tests.fakes import FakeTravelTimeProvider

_NEAR_PICKUP = Location(latitude=43.65, longitude=-79.38, label="near-pickup")
_NEAR_DROPOFF = Location(latitude=43.66, longitude=-79.39, label="near-dropoff")
_DEPOT = Location(latitude=43.645, longitude=-79.375, label="depot")
_FAR_DEPOT = Location(latitude=43.9, longitude=-79.38, label="far-depot")
_PICKUP_B = Location(latitude=43.70, longitude=-79.40, label="pickup-b")
_DROPOFF_B = Location(latitude=43.71, longitude=-79.41, label="dropoff-b")

_PROVIDER = FakeTravelTimeProvider()


def _instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 1, 5, hour, minute, tzinfo=UTC)


def _window(start: datetime, end: datetime) -> TimeWindow:
    return TimeWindow(start=start, end=end)


def _valid_trip(trip_id: str = "trip-1") -> Trip:
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=_NEAR_PICKUP,
        dropoff_location=_NEAR_DROPOFF,
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )


def _valid_vehicle(vehicle_id: str = "vehicle-1") -> Vehicle:
    return Vehicle(
        vehicle_id=VehicleId(vehicle_id),
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=2,
        availability_window=_window(_instant(6, 0), _instant(20, 0)),
    )


def _valid_driver(driver_id: str = "driver-1") -> Driver:
    return Driver(
        driver_id=DriverId(driver_id),
        shift=_window(_instant(6, 0), _instant(20, 0)),
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY},
    )


def _valid_pairing(
    driver_id: str = "driver-1", vehicle_id: str = "vehicle-1"
) -> DriverVehiclePairing:
    return DriverVehiclePairing(
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        start_location=_DEPOT,
        end_location=_DEPOT,
    )


def _compat() -> VehicleTypeCompatibility:
    return {VehicleType.AMBULATORY: {VehicleType.AMBULATORY}}


def _request(
    trips: list[Trip],
    vehicles: list[Vehicle] | None = None,
    drivers: list[Driver] | None = None,
    pairings: list[DriverVehiclePairing] | None = None,
) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=date(2026, 1, 5),
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=vehicles if vehicles is not None else [_valid_vehicle()],
        drivers=drivers if drivers is not None else [_valid_driver()],
        pairings=pairings if pairings is not None else [_valid_pairing()],
        vehicle_type_compatibility=_compat(),
    )


# --- Spec-required cases -----------------------------------------------


def test_one_trip_one_feasible_pairing_scheduled() -> None:
    trip = _valid_trip()
    result = schedule(_request([trip]), _PROVIDER)
    assert result.exceptions == []
    assert len(result.assignments) == 1
    assignment = result.assignments[0]
    assert assignment.trip_id == trip.trip_id
    assert assignment.driver_id == DriverId("driver-1")
    assert assignment.vehicle_id == VehicleId("vehicle-1")


def test_one_trip_no_feasible_pairing_hc13_precheck_unscheduled() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=1)
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    exception = result.exceptions[0]
    assert exception.trip_id == trip.trip_id
    assert (
        exception.violated_constraints[0].constraint_type == ConstraintType.MAX_RIDE_TIME_EXCEEDED
    )


def test_one_trip_no_statically_eligible_pairing_unscheduled() -> None:
    trip = replace(_valid_trip(), passenger_count=5)
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    )


def test_multiple_trips_all_feasible_all_scheduled() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert result.exceptions == []
    assert {a.trip_id for a in result.assignments} == {trip1.trip_id, trip2.trip_id}


def test_more_trips_than_jointly_feasible_max_count_selected() -> None:
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip1 = replace(_valid_trip("trip-1"), pickup_window=same_instant)
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert len(result.assignments) == 1
    assert len(result.exceptions) == 1
    scheduled_id = result.assignments[0].trip_id
    unscheduled = result.exceptions[0]
    assert {scheduled_id, unscheduled.trip_id} == {trip1.trip_id, trip2.trip_id}
    assert unscheduled.violated_constraints[0].constraint_type == ConstraintType.RESOURCE_CONTENTION


def test_no_trip_assigned_twice_across_pairings() -> None:
    trip = _valid_trip()
    request = _request(
        [trip],
        vehicles=[_valid_vehicle("vehicle-1"), _valid_vehicle("vehicle-2")],
        drivers=[_valid_driver("driver-1"), _valid_driver("driver-2")],
        pairings=[_valid_pairing("driver-1", "vehicle-1"), _valid_pairing("driver-2", "vehicle-2")],
    )
    result = schedule(request, _PROVIDER)
    assert len(result.assignments) == 1


def test_eligible_pairing_left_unused_when_another_wins() -> None:
    trip = _valid_trip()
    request = _request(
        [trip],
        vehicles=[_valid_vehicle("vehicle-1"), _valid_vehicle("vehicle-2")],
        drivers=[_valid_driver("driver-1"), _valid_driver("driver-2")],
        pairings=[_valid_pairing("driver-1", "vehicle-1"), _valid_pairing("driver-2", "vehicle-2")],
    )
    result = schedule(request, _PROVIDER)
    assert result.exceptions == []
    assert len(result.assignments) == 1
    winner = result.assignments[0].vehicle_id
    assert winner in {VehicleId("vehicle-1"), VehicleId("vehicle-2")}


def test_no_driver_double_booking_assignments_do_not_overlap() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert len(result.assignments) == 2
    by_driver: dict[DriverId, list[Assignment]] = defaultdict(list)
    for assignment in result.assignments:
        by_driver[assignment.driver_id].append(assignment)
    for assignments in by_driver.values():
        ordered = sorted(assignments, key=lambda a: a.scheduled_pickup_time)
        for earlier, later in zip(ordered, ordered[1:], strict=False):
            assert earlier.scheduled_dropoff_time <= later.scheduled_pickup_time


def test_no_vehicle_double_booking_assignments_do_not_overlap() -> None:
    # IV7 guarantees each pairing's vehicle_id is unique to that pairing (at
    # most one pairing per vehicle_id), so vehicle non-overlap reduces to the
    # same per-pairing sequencing guarantee verified for drivers above.
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert len(result.assignments) == 2
    by_vehicle: dict[VehicleId, list[Assignment]] = defaultdict(list)
    for assignment in result.assignments:
        by_vehicle[assignment.vehicle_id].append(assignment)
    for assignments in by_vehicle.values():
        ordered = sorted(assignments, key=lambda a: a.scheduled_pickup_time)
        for earlier, later in zip(ordered, ordered[1:], strict=False):
            assert earlier.scheduled_dropoff_time <= later.scheduled_pickup_time


def test_hc1_seat_capacity_incompatibility_prevents_assignment() -> None:
    trip = replace(_valid_trip(), passenger_count=5)
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    violation = result.exceptions[0].violated_constraints[0]
    assert violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    assert "seat_capacity" in violation.message


def test_hc2_wheelchair_capacity_incompatibility_prevents_assignment() -> None:
    trip = replace(_valid_trip(), wheelchair_passenger_count=3)
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    violation = result.exceptions[0].violated_constraints[0]
    assert violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    assert "wheelchair_capacity" in violation.message


def test_hc3_vehicle_type_incompatibility_prevents_assignment() -> None:
    trip = replace(_valid_trip(), required_vehicle_type=VehicleType.WHEELCHAIR)
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    violation = result.exceptions[0].violated_constraints[0]
    assert violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    assert "not compatible" in violation.message


def test_hc4_driver_vehicle_eligibility_incompatibility_prevents_assignment() -> None:
    driver = replace(_valid_driver(), qualified_vehicle_types={VehicleType.WHEELCHAIR})
    result = schedule(_request([_valid_trip()], drivers=[driver]), _PROVIDER)
    assert result.assignments == []
    violation = result.exceptions[0].violated_constraints[0]
    assert violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    assert "not qualified" in violation.message


def test_hc5_driver_qualification_incompatibility_prevents_assignment() -> None:
    trip = replace(
        _valid_trip(), required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE}
    )
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    violation = result.exceptions[0].violated_constraints[0]
    assert violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    assert "missing required qualifications" in violation.message


def test_hc7_dropoff_window_infeasibility_prevents_assignment() -> None:
    pickup_instant = _instant(8, 0)
    trip = replace(
        _valid_trip(),
        pickup_window=_window(pickup_instant, pickup_instant),
        dropoff_window=_window(_instant(6, 0), _instant(7, 0)),
    )
    result = schedule(_request([trip]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )


def test_hc8_start_of_day_unreachable_prevents_assignment() -> None:
    pickup_instant = _instant(6, 0)  # exactly shift/availability start
    trip = replace(_valid_trip(), pickup_window=_window(pickup_instant, pickup_instant))
    pairing = replace(_valid_pairing(), start_location=_FAR_DEPOT, end_location=_FAR_DEPOT)
    result = schedule(_request([trip], pairings=[pairing]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )


def test_hc9_inter_trip_unreachable_excludes_the_losing_trip() -> None:
    trip1 = replace(
        _valid_trip("trip-1"),
        pickup_location=_NEAR_PICKUP,
        dropoff_location=_NEAR_DROPOFF,
        pickup_window=_window(_instant(8, 0), _instant(8, 0)),
    )
    trip2 = replace(
        _valid_trip("trip-2"),
        pickup_location=_PICKUP_B,
        dropoff_location=_DROPOFF_B,
        pickup_window=_window(_instant(8, 1), _instant(8, 1)),
    )
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert len(result.assignments) == 1
    assert len(result.exceptions) == 1


def test_hc10_end_of_day_unreachable_prevents_assignment() -> None:
    own_duration = _PROVIDER.get_travel_estimate(_NEAR_PICKUP, _NEAR_DROPOFF).duration_seconds
    pickup_instant = _instant(20, 0) - timedelta(seconds=own_duration + 30)
    trip = replace(_valid_trip(), pickup_window=_window(pickup_instant, pickup_instant))
    pairing = replace(_valid_pairing(), start_location=_DEPOT, end_location=_FAR_DEPOT)
    result = schedule(_request([trip], pairings=[pairing]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )


def test_hc11_outside_resource_window_prevents_assignment() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(_instant(6, 0), _instant(7, 0)))
    vehicle = replace(
        _valid_vehicle(), availability_window=_window(_instant(9, 0), _instant(20, 0))
    )
    result = schedule(_request([trip], vehicles=[vehicle]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )


def test_deterministic_result_for_identical_input() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    trip3 = replace(_valid_trip("trip-3"), pickup_window=same_instant)
    request = _request([trip1, trip2, trip3])
    result_a = schedule(request, _PROVIDER)
    result_b = schedule(request, _PROVIDER)
    assert result_a == result_b


# --- Confirmed-correction cases: empty/unused-pairing AddCircuit support ---


def test_empty_trip_list_returns_empty_result() -> None:
    result = schedule(_request([]), _PROVIDER)
    assert result.assignments == []
    assert result.exceptions == []


def test_all_trips_infeasible_all_become_exceptions() -> None:
    trip1 = replace(_valid_trip("trip-1"), passenger_count=5)
    trip2 = replace(_valid_trip("trip-2"), passenger_count=5)
    result = schedule(_request([trip1, trip2]), _PROVIDER)
    assert result.assignments == []
    assert {e.trip_id for e in result.exceptions} == {trip1.trip_id, trip2.trip_id}
    for exception in result.exceptions:
        assert (
            exception.violated_constraints[0].constraint_type
            == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
        )


def test_multiple_pairings_some_remain_unused() -> None:
    trip = _valid_trip()
    request = _request(
        [trip],
        vehicles=[
            _valid_vehicle("vehicle-1"),
            _valid_vehicle("vehicle-2"),
            _valid_vehicle("vehicle-3"),
        ],
        drivers=[_valid_driver("driver-1"), _valid_driver("driver-2"), _valid_driver("driver-3")],
        pairings=[
            _valid_pairing("driver-1", "vehicle-1"),
            _valid_pairing("driver-2", "vehicle-2"),
            _valid_pairing("driver-3", "vehicle-3"),
        ],
    )
    result = schedule(request, _PROVIDER)
    assert len(result.assignments) == 1
    assert result.exceptions == []


# --- Verification-finding cases -----------------------------------------


def test_travel_estimate_unavailable_excludes_trip() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider(
        unavailable_locations=frozenset({trip.pickup_location, trip.dropoff_location})
    )
    result = schedule(_request([trip]), provider)
    assert result.assignments == []
    assert len(result.exceptions) == 1
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    )


def test_resource_contention_vs_no_statically_eligible_pairing_distinction() -> None:
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    contender_1 = replace(_valid_trip("trip-contend-1"), pickup_window=same_instant)
    contender_2 = replace(_valid_trip("trip-contend-2"), pickup_window=same_instant)
    ineligible = replace(_valid_trip("trip-ineligible"), passenger_count=5)
    result = schedule(_request([contender_1, contender_2, ineligible]), _PROVIDER)

    assert len(result.assignments) == 1
    types_by_trip = {
        e.trip_id: e.violated_constraints[0].constraint_type for e in result.exceptions
    }
    assert types_by_trip[ineligible.trip_id] == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING

    contenders = {contender_1.trip_id, contender_2.trip_id}
    scheduled = {a.trip_id for a in result.assignments}
    losing_contender = next(iter(contenders - scheduled))
    assert types_by_trip[losing_contender] == ConstraintType.RESOURCE_CONTENTION


def test_hc12_drift_tolerance_satisfies_narrow_dropoff_window() -> None:
    """A zero-slack dropoff_time == nominal encoding would wrongly reject this
    candidate; the bounded [nominal-tolerance, nominal+tolerance] encoding
    must accept it, matching the real HC12_TOLERANCE_SECONDS-drift semantics
    evaluate_pairing_sequence already allows.
    """
    own_duration = _PROVIDER.get_travel_estimate(_NEAR_PICKUP, _NEAR_DROPOFF).duration_seconds
    pickup_instant = _instant(8, 0)
    nominal_dropoff = pickup_instant + timedelta(seconds=own_duration)
    narrow_window = _window(
        nominal_dropoff - timedelta(seconds=HC12_TOLERANCE_SECONDS),
        nominal_dropoff - timedelta(seconds=10),
    )
    trip = replace(
        _valid_trip(),
        pickup_window=_window(pickup_instant, pickup_instant),
        dropoff_window=narrow_window,
    )
    result = schedule(_request([trip]), _PROVIDER)
    assert result.exceptions == []
    assert len(result.assignments) == 1
    assignment = result.assignments[0]
    assert narrow_window.start <= assignment.scheduled_dropoff_time <= narrow_window.end


# --- Slice 2: SO2 lateness minimization ----------------------------------


def test_so2_minimizes_lateness_among_so1_tied_schedules() -> None:
    """SO1 (schedule this one trip) is achievable at any pickup instant in
    the window; only SO2 favors an early enough pickup that dropoff meets
    appointment_time with zero lateness instead of an arbitrary later one.
    """
    appointment = _instant(8, 10)
    trip = replace(
        _valid_trip(),
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        appointment_time=appointment,
    )
    result = schedule(_request([trip]), _PROVIDER)
    assert len(result.assignments) == 1
    assert result.assignments[0].scheduled_dropoff_time <= appointment


def test_so2_never_reduces_so1_trip_count() -> None:
    """trip-late's appointment_time is impossible to meet given its fixed
    pickup instant -- dropping it would lower total lateness to zero, but
    SO1's max-count constraint is fixed before SO2 ever runs, so it must
    still be scheduled despite its unavoidable lateness.
    """
    easy = replace(
        _valid_trip("trip-easy"),
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        appointment_time=_instant(8, 10),
    )
    unavoidably_late = replace(
        _valid_trip("trip-late"),
        pickup_window=_window(_instant(12, 0), _instant(12, 0)),
        appointment_time=_instant(6, 0),
    )
    result = schedule(_request([easy, unavoidably_late]), _PROVIDER)
    assert result.exceptions == []
    assert {a.trip_id for a in result.assignments} == {easy.trip_id, unavoidably_late.trip_id}
    late_assignment = next(a for a in result.assignments if a.trip_id == unavoidably_late.trip_id)
    assert unavoidably_late.appointment_time is not None
    assert late_assignment.scheduled_dropoff_time > unavoidably_late.appointment_time


def test_so2_trip_without_appointment_time_does_not_distort_scheduling() -> None:
    with_appointment = replace(
        _valid_trip("trip-appt"),
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        appointment_time=_instant(8, 10),
    )
    without_appointment = replace(
        _valid_trip("trip-no-appt"), pickup_window=_window(_instant(12, 0), _instant(13, 0))
    )
    result = schedule(_request([with_appointment, without_appointment]), _PROVIDER)
    assert result.exceptions == []
    assert {a.trip_id for a in result.assignments} == {
        with_appointment.trip_id,
        without_appointment.trip_id,
    }


def test_so2_deterministic_result_for_identical_input() -> None:
    trip1 = replace(
        _valid_trip("trip-1"),
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        appointment_time=_instant(8, 10),
    )
    trip2 = replace(
        _valid_trip("trip-2"),
        pickup_window=_window(_instant(12, 0), _instant(12, 0)),
        appointment_time=_instant(6, 0),
    )
    request = _request([trip1, trip2])
    result_a = schedule(request, _PROVIDER)
    result_b = schedule(request, _PROVIDER)
    assert result_a == result_b


# --- Invariant-failure branches (docs/specs/phase3d-optimization-quality.md D4) ---


def test_non_optimal_solve_raises_optimizer_internal_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 0.0s override deterministically forces CP-SAT to report a
    non-OPTIMAL status before it can prove optimality, exercising the
    otherwise-unreachable OptimizerInternalError branch. Patches only the
    private, test-only `_TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE` module
    attribute -- never the public MAX_SOLVE_SECONDS constant, and never
    reachable through schedule()'s public signature. No real solve at the
    approved MAX_SOLVE_SECONDS=30.0 has ever hit this branch.
    """
    monkeypatch.setattr(optimizer, "_TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE", 0.0)
    with pytest.raises(OptimizerInternalError, match="did not reach OPTIMAL"):
        schedule(_request([_valid_trip()]), _PROVIDER)


def test_verification_mismatch_raises_optimizer_internal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Patches the *optimizer module's* imported reference to
    evaluate_pairing_sequence (never the real function in
    dispatch_api.constraints, and never anything reachable from a
    schedule() caller) so an otherwise-valid solve is forced through the
    post-solve verification-mismatch branch -- proving _assemble_result
    fails loudly instead of trusting an unverified schedule. Production
    verification is untouched; only this one test's call sees the fake.
    """
    fake_violation = ConstraintViolation(
        constraint_type=ConstraintType.OUTSIDE_PICKUP_WINDOW,
        trip_id=TripId("trip-1"),
        message="synthetic mismatch injected by test",
    )
    monkeypatch.setattr(
        optimizer, "evaluate_pairing_sequence", lambda *args, **kwargs: [fake_violation]
    )
    with pytest.raises(OptimizerInternalError, match="post-solve verification"):
        schedule(_request([_valid_trip()]), _PROVIDER)


# --- end_location=None circuit-closure fix ---------------------------------


def test_end_location_none_single_trip_scheduled() -> None:
    trip = _valid_trip()
    pairing = replace(_valid_pairing(), end_location=None)
    result = schedule(_request([trip], pairings=[pairing]), _PROVIDER)
    assert result.exceptions == []
    assert len(result.assignments) == 1


def test_end_location_none_multiple_sequential_trips_scheduled() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    pairing = replace(_valid_pairing(), end_location=None)
    result = schedule(_request([trip1, trip2], pairings=[pairing]), _PROVIDER)
    assert result.exceptions == []
    assert {a.trip_id for a in result.assignments} == {trip1.trip_id, trip2.trip_id}


def test_end_location_none_hc8_start_of_day_still_enforced() -> None:
    """The closure fix must not bypass HC8 -- start-of-day reachability is
    unrelated to end_location and must still fail when genuinely unreachable.
    """
    pickup_instant = _instant(6, 0)
    trip = replace(_valid_trip(), pickup_window=_window(pickup_instant, pickup_instant))
    pairing = replace(_valid_pairing(), start_location=_FAR_DEPOT, end_location=None)
    result = schedule(_request([trip], pairings=[pairing]), _PROVIDER)
    assert result.assignments == []
    assert len(result.exceptions) == 1


def test_end_location_none_inter_trip_infeasibility_still_fails() -> None:
    """The closure fix must not let the solver "cheat" a Hamiltonian circuit
    by skipping real HC9 inter-trip reachability -- an infeasible transition
    stays infeasible with end_location=None exactly as it does with it set.
    """
    pairing = replace(_valid_pairing(), end_location=None)
    trip1 = replace(
        _valid_trip("trip-1"),
        pickup_location=_NEAR_PICKUP,
        dropoff_location=_NEAR_DROPOFF,
        pickup_window=_window(_instant(8, 0), _instant(8, 0)),
    )
    trip2 = replace(
        _valid_trip("trip-2"),
        pickup_location=_PICKUP_B,
        dropoff_location=_DROPOFF_B,
        pickup_window=_window(_instant(8, 1), _instant(8, 1)),
    )
    result = schedule(_request([trip1, trip2], pairings=[pairing]), _PROVIDER)
    assert len(result.assignments) == 1
    assert len(result.exceptions) == 1


def test_end_location_none_deterministic_result_for_identical_input() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    trip3 = replace(_valid_trip("trip-3"), pickup_window=same_instant)
    pairing = replace(_valid_pairing(), end_location=None)
    request = _request([trip1, trip2, trip3], pairings=[pairing])
    result_a = schedule(request, _PROVIDER)
    result_b = schedule(request, _PROVIDER)
    assert result_a == result_b


# --- Travel-provider batching touch (docs/specs/travel-provider.md decision D5) -----------
#
# _enumerate_travel_pairs and the isinstance(travel_time_provider, BatchTravelTimeProvider)
# prefetch call are the only changes this stage made to optimizer.py. These tests prove that
# touch is a strict no-op for every existing provider (FakeTravelTimeProvider implements only
# TravelTimeProvider, never BatchTravelTimeProvider) and that a batch-capable provider
# produces a byte-identical schedule to a non-batch-capable one.


class _RecordingBatchProvider:
    """Wraps a real TravelTimeProvider and additionally satisfies BatchTravelTimeProvider,
    recording every prefetch() call without changing any answer -- delegates every
    get_travel_estimate call to the wrapped provider unmodified."""

    def __init__(self, wrapped: FakeTravelTimeProvider) -> None:
        self._wrapped = wrapped
        self.prefetch_calls: list[set[tuple[Location, Location]]] = []

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        return self._wrapped.get_travel_estimate(origin, destination)

    def prefetch(self, pairs: Iterable[tuple[Location, Location]]) -> None:
        self.prefetch_calls.append(set(pairs))


def test_enumerate_travel_pairs_matches_the_real_precompute_pass() -> None:
    trip1 = _valid_trip("trip-1")
    trip2 = replace(_valid_trip("trip-2"), pickup_location=_PICKUP_B, dropoff_location=_DROPOFF_B)
    trip_by_id = {trip1.trip_id: trip1, trip2.trip_id: trip2}
    pairing = _valid_pairing()
    candidate_pairings = {pairing.vehicle_id: [trip1.trip_id, trip2.trip_id]}

    driver, vehicle = _valid_driver(), _valid_vehicle()
    pairs = optimizer._enumerate_travel_pairs(
        trip_by_id,
        [pairing],
        candidate_pairings,
        {driver.driver_id: driver},
        {vehicle.vehicle_id: vehicle},
    )

    assert (trip1.pickup_location, trip1.dropoff_location) in pairs  # own leg
    assert (pairing.start_location, trip1.pickup_location) in pairs  # depot_out
    assert (trip1.dropoff_location, pairing.end_location) in pairs  # depot_in
    assert (trip1.dropoff_location, trip2.pickup_location) in pairs  # between, trip1 -> trip2
    assert (trip2.dropoff_location, trip1.pickup_location) in pairs  # between, trip2 -> trip1


def test_enumerate_travel_pairs_empty_when_no_candidates() -> None:
    pairing = _valid_pairing()
    driver, vehicle = _valid_driver(), _valid_vehicle()
    pairs = optimizer._enumerate_travel_pairs(
        {}, [pairing], {}, {driver.driver_id: driver}, {vehicle.vehicle_id: vehicle}
    )
    assert pairs == set()


def test_batch_capable_provider_is_prefetched_before_the_real_precompute_pass() -> None:
    trip = _valid_trip()
    recording = _RecordingBatchProvider(_PROVIDER)

    result = schedule(_request([trip]), recording)

    assert len(recording.prefetch_calls) == 1
    assert len(result.assignments) == 1


def test_non_batch_provider_never_receives_a_prefetch_call() -> None:
    """FakeTravelTimeProvider implements only TravelTimeProvider -- the isinstance check
    must be a strict no-op for it, exactly as it was before this stage's optimizer.py touch.
    """
    trip = _valid_trip()
    assert not isinstance(_PROVIDER, BatchTravelTimeProvider)
    result = schedule(_request([trip]), _PROVIDER)
    assert len(result.assignments) == 1


def test_batching_touch_does_not_change_the_schedule_produced() -> None:
    """The exact regression D5 point 7 requires: schedule() output must be byte-identical
    whether the provider implements BatchTravelTimeProvider or not."""
    trip1 = _valid_trip("trip-1")
    trip2 = replace(_valid_trip("trip-2"), pickup_location=_PICKUP_B, dropoff_location=_DROPOFF_B)
    request = _request([trip1, trip2])

    baseline = schedule(request, _PROVIDER)
    recording = _RecordingBatchProvider(_PROVIDER)
    with_batching = schedule(request, recording)

    assert baseline == with_batching
    assert len(recording.prefetch_calls) == 1


# --- Regression: dropoff must never precede pickup ----------------------------


def test_dropoff_never_precedes_pickup_when_own_leg_is_shorter_than_hc12_tolerance() -> None:
    """Regression found on pilot-shaped inputs at 30-50 trips (2026-09-04): when dwell +
    travel for a trip's own leg is shorter than HC12_TOLERANCE_SECONDS, the HC12-legal dropoff
    band's lower edge lies before the pickup itself, and SO2 selected a dropoff that preceded
    its own pickup. The independent validator rejects that as INVALID_ASSIGNMENT_TIMING, so
    generate_schedule() failed loud on valid input. An appointment at the window start makes
    the earliest dropoff the SO2-optimal one, which forces the illegal choice pre-fix."""
    pickup = Location(latitude=43.65, longitude=-79.38)
    dropoff = Location(latitude=43.6536, longitude=-79.38)  # ~400m north, ~36s at 11 m/s
    own_leg = _PROVIDER.get_travel_estimate(pickup, dropoff)
    assert own_leg.duration_seconds < HC12_TOLERANCE_SECONDS  # premise of the regression

    trip = replace(
        _valid_trip(),
        pickup_location=pickup,
        dropoff_location=dropoff,
        pickup_window=_window(_instant(8, 0), _instant(8, 30)),
        appointment_time=_instant(8, 0),
    )
    request = _request([trip])
    result = schedule(request, _PROVIDER)

    assert len(result.assignments) == 1
    assignment = result.assignments[0]
    assert assignment.scheduled_dropoff_time >= assignment.scheduled_pickup_time
    assert validate_schedule(request, result, _PROVIDER).valid is True
