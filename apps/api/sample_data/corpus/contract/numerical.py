"""Numerical / boundary conditions around every threshold the solver transcribes into whole
seconds: HC12's tolerance, HC13's budget, sub-second timestamps, and the SO2 lateness term.
Each threshold gets threshold-1 / threshold / threshold+1 where meaningful. DISPATCH_TEST_ONLY."""

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import TripId

from ..builders import Plane, at, instant_window, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import NO_FEASIBLE, matrix, one_pairing, pickup_at, provenance

MAX_RIDE = frozenset({R.MAX_RIDE_TIME_INFEASIBLE})


def _max_ride(
    own_seconds: int, dwell: int | None, max_ride_minutes: int, feasible: bool, suffix: str
) -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip(
        "t", p, d, window(at(8), at(9)), max_ride_minutes=max_ride_minutes, dwell_minutes=dwell
    )
    provider = matrix({(depot, p): 300, (p, d): own_seconds})
    name = f"numerical/max_ride_{suffix}"
    return Scenario(
        name=name,
        category=Category.CONTRACT,
        purpose=(
            f"own={own_seconds}s dwell={dwell} max_ride={max_ride_minutes}min: budget is "
            f"max_ride*60 - 60 = {max_ride_minutes * 60 - 60}s."
        ),
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance(name),
        challenges=frozenset({"HC13", "HC12", "NUMERICAL"}),
        expect=(
            Expectation(scheduled=frozenset({TripId("t")}))
            if feasible
            else Expectation(
                unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): MAX_RIDE}
            )
        ),
    )


def max_ride_budget_minus_one() -> Scenario:
    return _max_ride(539, None, 10, True, "budget_minus_one")


def max_ride_budget_exact() -> Scenario:
    return _max_ride(540, None, 10, True, "budget_exact")


def max_ride_budget_plus_one() -> Scenario:
    return _max_ride(541, None, 10, False, "budget_plus_one")


def max_ride_with_dwell_exact() -> Scenario:
    # 240s travel + 5 min dwell = 540s == 10*60 - 60.
    return _max_ride(240, 5, 10, True, "with_dwell_exact")


def max_ride_with_dwell_plus_one() -> Scenario:
    return _max_ride(241, 5, 10, False, "with_dwell_plus_one")


def max_ride_one_minute_only_identity_fits() -> Scenario:
    # max_ride 1 min -> budget 0s: only a 0s leg with no dwell qualifies.
    plane = Plane()
    fleet, depot = one_pairing(plane)
    x = plane.loc(1, 0, "x")
    t = trip("t", x, x, window(at(8), at(9)), max_ride_minutes=1)
    provider = matrix({(depot, x): 300, (x, x): 0})
    return Scenario(
        name="numerical/max_ride_one_minute_identity_fits",
        category=Category.CONTRACT,
        purpose="max_ride_minutes=1 leaves a 0s budget; a 0s identity leg still fits.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("max_ride_one_minute_identity_fits"),
        challenges=frozenset({"HC13", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def max_ride_zero_minutes() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    x = plane.loc(1, 0, "x")
    t = trip("t", x, x, window(at(8), at(9)), max_ride_minutes=0)
    provider = matrix({(depot, x): 300, (x, x): 0})
    return Scenario(
        name="numerical/max_ride_zero_minutes",
        category=Category.CONTRACT,
        purpose="max_ride_minutes=0 yields a negative budget: even a 0s leg is rejected, cleanly.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("max_ride_zero_minutes"),
        challenges=frozenset({"HC13", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): MAX_RIDE}
        ),
    )


# --- sub-second timestamps ---------------------------------------------------------------------


def pickup_window_with_microseconds() -> Scenario:
    """Window [8:00:00.500, 8:00:01.500]: the only whole-second instant inside it is 8:00:01."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8, 0, 0, 500_000), at(8, 0, 1, 500_000)))
    provider = matrix({(depot, p): 300, (p, d): 600})
    return Scenario(
        name="numerical/pickup_window_with_microseconds",
        category=Category.CONTRACT,
        purpose="Sub-second window edges must be rounded inward, never truncated outward.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("pickup_window_with_microseconds"),
        challenges=frozenset({"HC6", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(pickup_at("t", at(8, 0, 1)),),
    )


def zero_width_window_at_half_second() -> Scenario:
    """A zero-width window at 8:00:00.500 contains no whole-second instant. The solver works in
    whole seconds, so the honest outcome is 'unschedulable', never a pickup at 8:00:00 that the
    validator then rejects."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8, 0, 0, 500_000)))
    provider = matrix({(depot, p): 300, (p, d): 600})
    return Scenario(
        name="numerical/zero_width_window_at_half_second",
        category=Category.CONTRACT,
        purpose="No whole-second instant lies in the window: fail cleanly, not invalidly.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("zero_width_window_at_half_second"),
        challenges=frozenset({"HC6", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def shift_with_microseconds() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7, 0, 0, 250_000), at(20, 0, 0, 750_000)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 3600, (p, d): 600})
    return Scenario(
        name="numerical/shift_with_microseconds",
        category=Category.CONTRACT,
        purpose="Shift 7:00:00.25 - 20:00:00.75; departure 7:00:00 precedes the shift by 0.25s.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("shift_with_microseconds"),
        challenges=frozenset({"HC8", "HC11", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def dropoff_window_with_microseconds() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    # nominal dropoff 8:10:00; window [8:09:59.5, 8:10:00.5] -> only 8:10:00 is legal.
    t = trip(
        "t",
        p,
        d,
        instant_window(at(8)),
        dropoff_window=window(at(8, 9, 59, 500_000), at(8, 10, 0, 500_000)),
    )
    provider = matrix({(depot, p): 300, (p, d): 600})
    return Scenario(
        name="numerical/dropoff_window_with_microseconds",
        category=Category.CONTRACT,
        purpose="Sub-second dropoff window edges are rounded inward too.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dropoff_window_with_microseconds"),
        challenges=frozenset({"HC7", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def appointment_with_microseconds() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)), appointment=at(8, 9, 0, 500_000))
    provider = matrix({(depot, p): 300, (p, d): 600})
    # earliest legal dropoff 8:09:00 (nominal - 60): lateness 0 against 8:09:00.5
    return Scenario(
        name="numerical/appointment_with_microseconds",
        category=Category.CONTRACT,
        purpose="A sub-second appointment: lateness is computed in whole seconds, never negative.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("appointment_with_microseconds"),
        challenges=frozenset({"SO2", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")}), exact_total_lateness_seconds=0),
    )


# --- SO2 against the HC12 band --------------------------------------------------------------


def _lateness(appointment_offset_seconds: int, expected_lateness: int, suffix: str) -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    from datetime import timedelta

    appointment = at(8, 10) + timedelta(seconds=appointment_offset_seconds)
    t = trip("t", p, d, instant_window(at(8)), appointment=appointment)
    provider = matrix({(depot, p): 300, (p, d): 600})
    name = f"numerical/so2_appointment_{suffix}"
    return Scenario(
        name=name,
        category=Category.CONTRACT,
        purpose=(
            "Pickup pinned 8:00, nominal dropoff 8:10, appointment at nominal"
            f"{appointment_offset_seconds:+d}s: SO2 may use the HC12 band, never beyond it."
        ),
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance(name),
        challenges=frozenset({"SO2", "HC12", "NUMERICAL"}),
        expect=Expectation(
            scheduled=frozenset({TripId("t")}), exact_total_lateness_seconds=expected_lateness
        ),
    )


def so2_appointment_at_nominal_minus_60() -> Scenario:
    return _lateness(-60, 0, "nominal_minus_60")


def so2_appointment_at_nominal_minus_61() -> Scenario:
    return _lateness(-61, 1, "nominal_minus_61")


def so2_appointment_at_nominal_minus_600() -> Scenario:
    return _lateness(-600, 540, "nominal_minus_600")


def so2_appointment_before_pickup() -> Scenario:
    return _lateness(-1200, 1140, "before_pickup")


SCENARIOS = [
    max_ride_budget_minus_one,
    max_ride_budget_exact,
    max_ride_budget_plus_one,
    max_ride_with_dwell_exact,
    max_ride_with_dwell_plus_one,
    max_ride_one_minute_only_identity_fits,
    max_ride_zero_minutes,
    pickup_window_with_microseconds,
    zero_width_window_at_half_second,
    shift_with_microseconds,
    dropoff_window_with_microseconds,
    appointment_with_microseconds,
    so2_appointment_at_nominal_minus_60,
    so2_appointment_at_nominal_minus_61,
    so2_appointment_at_nominal_minus_600,
    so2_appointment_before_pickup,
]
