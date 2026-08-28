"""Tests for the deterministic explanation-facts layer (dispatch_api.explanations).

Covers docs/specs/explanations.md section 8: scheduled-fact applicability, the SO1/SO2 facts,
the NO_STATICALLY_ELIGIBLE_PAIRING structured breakdown, direct passthroughs, the
NO_FEASIBLE_PAIRING vs GLOBAL_SCHEDULING_CONTENTION distinction, determinism, and
explanation-classification overhead (measured separately from schedule()'s own solve time).
Builder-function convention mirrors test_optimizer.py (local, file-private, not imported
elsewhere).
"""

from dataclasses import replace
from datetime import UTC, date, datetime
from time import perf_counter

from dispatch_api.explanations import (
    ScheduledFactCode,
    SchedulingExplanation,
    UnscheduledReasonCode,
    explain_result,
)
from dispatch_api.models import (
    ConstraintType,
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
    VehicleTypeCompatibility,
)
from dispatch_api.optimizer import schedule
from tests.fakes import FakeTravelTimeProvider

_NEAR_PICKUP = Location(latitude=43.65, longitude=-79.38, label="near-pickup")
_NEAR_DROPOFF = Location(latitude=43.66, longitude=-79.39, label="near-dropoff")
_DEPOT = Location(latitude=43.645, longitude=-79.375, label="depot")
_FAR_DEPOT = Location(latitude=43.9, longitude=-79.38, label="far-depot")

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


def _facts_for(explanation: SchedulingExplanation, trip_id: str) -> list[ScheduledFactCode]:
    for assignment_explanation in explanation.assignment_explanations:
        if str(assignment_explanation.trip_id) == trip_id:
            return [fact.code for fact in assignment_explanation.facts]
    raise AssertionError(f"no assignment explanation for {trip_id!r}")


# --- Scheduled-fact applicability ----------------------------------------


def test_scheduled_facts_single_trip_first_and_last_no_hc9() -> None:
    trip = _valid_trip()
    request = _request([trip])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    codes = _facts_for(explanation, "trip-1")
    assert ScheduledFactCode.START_OF_DAY_REACHABLE in codes
    assert ScheduledFactCode.END_OF_DAY_REACHABLE in codes
    assert ScheduledFactCode.INTER_TRIP_REACHABLE not in codes


def test_scheduled_facts_first_of_two_no_hc10() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    request = _request([trip1, trip2])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    first_codes = _facts_for(explanation, "trip-1")
    assert ScheduledFactCode.START_OF_DAY_REACHABLE in first_codes
    assert ScheduledFactCode.INTER_TRIP_REACHABLE not in first_codes
    assert ScheduledFactCode.END_OF_DAY_REACHABLE not in first_codes


def test_scheduled_facts_last_of_two_no_hc8() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    request = _request([trip1, trip2])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    last_codes = _facts_for(explanation, "trip-2")
    assert ScheduledFactCode.INTER_TRIP_REACHABLE in last_codes
    assert ScheduledFactCode.END_OF_DAY_REACHABLE in last_codes
    assert ScheduledFactCode.START_OF_DAY_REACHABLE not in last_codes


def test_scheduled_facts_dropoff_window_conditional() -> None:
    with_window = replace(
        _valid_trip("trip-with"), dropoff_window=_window(_instant(8, 0), _instant(9, 0))
    )
    without_window = _valid_trip("trip-without")
    request = _request([with_window], pairings=[_valid_pairing()])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)
    assert ScheduledFactCode.DROPOFF_WINDOW_SATISFIED in _facts_for(explanation, "trip-with")

    request2 = _request([without_window])
    result2 = schedule(request2, _PROVIDER)
    explanation2 = explain_result(request2, result2, _PROVIDER)
    assert ScheduledFactCode.DROPOFF_WINDOW_SATISFIED not in _facts_for(
        explanation2, "trip-without"
    )


def test_scheduled_facts_max_ride_minutes_conditional() -> None:
    with_limit = replace(_valid_trip("trip-with"), max_ride_minutes=60)
    without_limit = _valid_trip("trip-without")

    request = _request([with_limit])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)
    assert ScheduledFactCode.MAX_RIDE_TIME_SATISFIED in _facts_for(explanation, "trip-with")

    request2 = _request([without_limit])
    result2 = schedule(request2, _PROVIDER)
    explanation2 = explain_result(request2, result2, _PROVIDER)
    assert ScheduledFactCode.MAX_RIDE_TIME_SATISFIED not in _facts_for(explanation2, "trip-without")


# NOTE: a positive "no end_location -> END_OF_DAY_REACHABLE never present" test is not included.
# Discovered while writing this suite: dispatch_api.optimizer currently makes ANY pairing with
# end_location=None completely unschedulable -- _precompute_travel_arcs only populates
# arcs.depot_in when pairing.end_location is not None, and _build_pairing_circuits only adds a
# (node, depot) return arc when a trip has a depot_in entry, so the AddCircuit model has no way to
# close a non-empty route for such a pairing. This is a pre-existing optimizer.py bug (HC10's own
# real semantics in constraints.py already correctly treat end_location=None as "HC10 does not
# apply" -- it's the CP-SAT transcription that can't represent the case), unrelated to and not
# fixed by this explanations slice per "do not alter optimizer production behavior." Every existing
# test_optimizer.py fixture happens to always set end_location, so this was never previously
# exercised. Reported separately; not fixed here.


# --- SO1/SO2 facts ---------------------------------------------------------


def test_assignment_in_max_coverage_schedule_present_for_every_scheduled_trip() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=_window(_instant(12, 0), _instant(13, 0)))
    request = _request([trip1, trip2])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    for trip_id in ("trip-1", "trip-2"):
        assert ScheduledFactCode.ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE in _facts_for(
            explanation, trip_id
        )


def test_appointment_lateness_absent_without_appointment_time() -> None:
    trip = _valid_trip()
    request = _request([trip])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)
    codes = _facts_for(explanation, "trip-1")
    assert ScheduledFactCode.APPOINTMENT_LATENESS not in codes


def test_appointment_lateness_zero_when_on_time() -> None:
    appointment = _instant(8, 10)
    trip = replace(
        _valid_trip(),
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        appointment_time=appointment,
    )
    request = _request([trip])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    lateness_facts = [
        f
        for f in explanation.assignment_explanations[0].facts
        if f.code == ScheduledFactCode.APPOINTMENT_LATENESS
    ]
    assert len(lateness_facts) == 1
    assert lateness_facts[0].lateness_seconds == 0


def test_appointment_lateness_positive_matches_real_drift() -> None:
    unavoidably_late = replace(
        _valid_trip("trip-late"),
        pickup_window=_window(_instant(12, 0), _instant(12, 0)),
        appointment_time=_instant(6, 0),
    )
    request = _request([unavoidably_late])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    assignment = result.assignments[0]
    assert unavoidably_late.appointment_time is not None
    expected_lateness = int(
        (assignment.scheduled_dropoff_time - unavoidably_late.appointment_time).total_seconds()
    )
    lateness_facts = [
        f
        for f in explanation.assignment_explanations[0].facts
        if f.code == ScheduledFactCode.APPOINTMENT_LATENESS
    ]
    assert len(lateness_facts) == 1
    assert lateness_facts[0].lateness_seconds == expected_lateness
    assert expected_lateness > 0


# --- Unscheduled-trip reasons -----------------------------------------------


def test_no_statically_eligible_pairing_breakdown_different_hc_per_pairing() -> None:
    trip = replace(_valid_trip(), passenger_count=5, required_driver_qualifications=set())
    request = _request(
        [trip],
        vehicles=[_valid_vehicle("vehicle-1"), _valid_vehicle("vehicle-2")],
        drivers=[_valid_driver("driver-1"), _valid_driver("driver-2")],
        pairings=[_valid_pairing("driver-1", "vehicle-1"), _valid_pairing("driver-2", "vehicle-2")],
    )
    result = schedule(request, _PROVIDER)
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING
    )
    explanation = explain_result(request, result, _PROVIDER)

    reasons = explanation.exception_explanations[0].reasons
    assert len(reasons) == 2
    assert all(r.code == UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY for r in reasons)
    assert {r.candidate_vehicle_id for r in reasons} == {
        VehicleId("vehicle-1"),
        VehicleId("vehicle-2"),
    }


def test_max_ride_time_infeasible_passthrough() -> None:
    trip = replace(_valid_trip(), max_ride_minutes=1)
    request = _request([trip])
    result = schedule(request, _PROVIDER)
    explanation = explain_result(request, result, _PROVIDER)

    reasons = explanation.exception_explanations[0].reasons
    assert len(reasons) == 1
    assert reasons[0].code == UnscheduledReasonCode.MAX_RIDE_TIME_INFEASIBLE
    assert reasons[0].source_violation is not None


def test_travel_estimate_unavailable_passthrough() -> None:
    trip = _valid_trip()
    provider = FakeTravelTimeProvider(
        unavailable_locations=frozenset({trip.pickup_location, trip.dropoff_location})
    )
    request = _request([trip])
    result = schedule(request, provider)
    explanation = explain_result(request, result, provider)

    reasons = explanation.exception_explanations[0].reasons
    assert len(reasons) == 1
    assert reasons[0].code == UnscheduledReasonCode.TRAVEL_ESTIMATE_UNAVAILABLE


def test_no_feasible_pairing_confirmed_infeasible_even_alone() -> None:
    pickup_instant = _instant(6, 0)  # exactly shift/availability start
    trip = replace(_valid_trip(), pickup_window=_window(pickup_instant, pickup_instant))
    pairing = replace(_valid_pairing(), start_location=_FAR_DEPOT, end_location=_FAR_DEPOT)
    request = _request([trip], pairings=[pairing])
    result = schedule(request, _PROVIDER)
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )
    explanation = explain_result(request, result, _PROVIDER)

    reasons = explanation.exception_explanations[0].reasons
    assert len(reasons) == 1
    assert reasons[0].code == UnscheduledReasonCode.NO_FEASIBLE_PAIRING


def test_global_scheduling_contention_confirmed_feasible_alone() -> None:
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip1 = replace(_valid_trip("trip-1"), pickup_window=same_instant)
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    request = _request([trip1, trip2])
    result = schedule(request, _PROVIDER)
    assert (
        result.exceptions[0].violated_constraints[0].constraint_type
        == ConstraintType.RESOURCE_CONTENTION
    )
    explanation = explain_result(request, result, _PROVIDER)

    reasons = explanation.exception_explanations[0].reasons
    assert len(reasons) == 1
    assert reasons[0].code == UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION


# --- Determinism -------------------------------------------------------


def test_explain_result_deterministic() -> None:
    trip1 = replace(_valid_trip("trip-1"), pickup_window=_window(_instant(8, 0), _instant(9, 0)))
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    trip3 = replace(_valid_trip("trip-3"), pickup_window=same_instant)
    request = _request([trip1, trip2, trip3])
    result = schedule(request, _PROVIDER)

    explanation_a = explain_result(request, result, _PROVIDER)
    explanation_b = explain_result(request, result, _PROVIDER)
    assert explanation_a == explanation_b


# --- Explanation-classification overhead (measured separately from schedule()) ---


def test_explanation_overhead_single_contention_trip() -> None:
    """One GLOBAL_SCHEDULING_CONTENTION classification -- one mini single-trip
    schedule() re-solve. Timed separately from the primary schedule() call. A
    generous, documented ceiling (not a brittle assertion) -- see
    docs/specs/explanations.md section 8.
    """
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trip1 = replace(_valid_trip("trip-1"), pickup_window=same_instant)
    trip2 = replace(_valid_trip("trip-2"), pickup_window=same_instant)
    request = _request([trip1, trip2])
    result = schedule(request, _PROVIDER)

    start = perf_counter()
    explanation = explain_result(request, result, _PROVIDER)
    elapsed = perf_counter() - start

    assert elapsed < 2.0, f"single-contention explanation overhead took {elapsed:.3f}s"
    assert len(explanation.exception_explanations) == 1


def test_explanation_overhead_multiple_contention_trips() -> None:
    """Several unscheduled, individually-feasible trips in one result -- several
    mini single-trip re-solves in one explain_result() call. Timed separately from
    the primary schedule() call. A generous, documented ceiling, not a brittle
    assertion -- see docs/specs/explanations.md section 8.
    """
    same_instant = _window(_instant(8, 0), _instant(8, 0))
    trips = [replace(_valid_trip(f"trip-{i}"), pickup_window=same_instant) for i in range(5)]
    request = _request(trips)
    result = schedule(request, _PROVIDER)
    assert len(result.assignments) == 1
    assert len(result.exceptions) == 4

    start = perf_counter()
    explanation = explain_result(request, result, _PROVIDER)
    elapsed = perf_counter() - start

    assert elapsed < 5.0, f"multi-contention (4 trips) explanation overhead took {elapsed:.3f}s"
    assert len(explanation.exception_explanations) == 4
    for exception_explanation in explanation.exception_explanations:
        assert (
            exception_explanation.reasons[0].code
            == UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION
        )
