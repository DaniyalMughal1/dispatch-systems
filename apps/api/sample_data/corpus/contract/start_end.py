"""Start/end location scenarios (HC8, HC10, and pairings that differ only in position).
DISPATCH_TEST_ONLY."""

from dispatch_api.models import TripId

from ..builders import Fleet, Plane, at, instant_window, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import NO_FEASIBLE, assigned_to, matrix, one_pairing, provenance


def first_pickup_next_to_start() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(8), at(20)))
    p, d = plane.loc(0.001, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 0, (p, d): 600})
    return Scenario(
        name="start_end/first_pickup_next_to_start",
        category=Category.CONTRACT,
        purpose="Zero deadhead: pickup at the shift start instant is legal.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("first_pickup_next_to_start"),
        challenges=frozenset({"HC8", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def first_pickup_extremely_far_from_start() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(6), at(20)))
    p, d = plane.loc(500, 0, "p"), plane.loc(501, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 20 * 3600, (p, d): 600})
    return Scenario(
        name="start_end/first_pickup_extremely_far_from_start",
        category=Category.CONTRACT,
        purpose="A 20-hour deadhead cannot precede an 8:00-9:00 pickup on a 6:00 shift.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("first_pickup_extremely_far_from_start"),
        challenges=frozenset({"HC8", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def twin_pairings_differ_only_in_start_position() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    near = plane.loc(0, 0, "near-depot")
    far = plane.loc(60, 0, "far-depot")
    fleet.add("near", near, shift=window(at(7, 30), at(20)))
    fleet.add("far", far, shift=window(at(7, 30), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(near, p): 600, (far, p): 3 * 3600, (p, d): 600})
    return Scenario(
        name="start_end/twin_pairings_differ_only_in_start_position",
        category=Category.CONTRACT,
        purpose="Identical pairings except position; only the near one can reach 8:00.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("twin_pairings_differ_only_in_start_position"),
        challenges=frozenset({"HC8"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(assigned_to("t", "veh-near"),),
    )


def route_feasible_only_if_start_deadhead_ignored() -> Scenario:
    """Trip fits the shift window (pickup 8:00 is after shift start 7:30) but the depot-out
    leg needs 45 minutes: departure would be 7:15, before the shift. Correct: unschedulable."""
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7, 30), at(20)))
    p, d = plane.loc(10, 0, "p"), plane.loc(11, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 45 * 60, (p, d): 600})
    return Scenario(
        name="start_end/route_feasible_only_if_start_deadhead_ignored",
        category=Category.CONTRACT,
        purpose="HC11 alone would accept the pickup; HC8's deadhead correctly rejects it.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("route_feasible_only_if_start_deadhead_ignored"),
        challenges=frozenset({"HC8", "HC11", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def end_location_none_versus_far_end() -> Scenario:
    """Two pairings, identical except one must return to a far end_location. The late trip
    only fits on the one with no end location; the schedule must use it."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    far_end = plane.loc(70, 0, "far-end")
    fleet.add("free", depot, end=None, shift=window(at(6), at(19)))
    fleet.add("bound", depot, end=far_end, shift=window(at(6), at(19)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(18)))
    provider = matrix({(depot, p): 600, (p, d): 600, (d, far_end): 3 * 3600})
    return Scenario(
        name="start_end/end_location_none_versus_far_end",
        category=Category.CONTRACT,
        purpose="HC10 applies only to the pairing with an end_location.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("end_location_none_versus_far_end"),
        challenges=frozenset({"HC10"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(assigned_to("t", "veh-free"),),
    )


def last_trip_must_leave_time_for_return() -> Scenario:
    """Two trips; the second ends too late to return to the end location, so SO1 keeps the first
    and drops the second even though the second alone (with no return) would fit the shift."""
    plane = Plane()
    depot = plane.loc(0, 0, "depot")
    fleet, depot = one_pairing(plane, start=depot, end=depot, shift=window(at(6), at(12)))
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(3, 0, "p2"), plane.loc(40, 0, "d2")
    t1 = trip("t1", p1, d1, instant_window(at(8)))
    t2 = trip("t2", p2, d2, instant_window(at(10)))
    provider = matrix(
        {(depot, p1): 600, (p1, d1): 600, (d1, p2): 600, (p2, d2): 3600, (d2, depot): 2 * 3600},
        default_seconds=600,
    )
    return Scenario(
        name="start_end/last_trip_must_leave_time_for_return",
        category=Category.CONTRACT,
        purpose="The far dropoff at 11:00 cannot return to depot by 12:00 (HC10 on the last trip).",
        request=request([t1, t2], fleet),
        travel_time_provider=provider,
        provenance=provenance("last_trip_must_leave_time_for_return"),
        challenges=frozenset({"HC10", "SO1", "EXPLANATION"}),
        expect=Expectation(
            scheduled=frozenset({TripId("t1")}),
            unscheduled=frozenset({TripId("t2")}),
            reason_codes={TripId("t2"): NO_FEASIBLE},
        ),
    )


SCENARIOS = [
    first_pickup_next_to_start,
    first_pickup_extremely_far_from_start,
    twin_pairings_differ_only_in_start_position,
    route_feasible_only_if_start_deadhead_ignored,
    end_location_none_versus_far_end,
    last_trip_must_leave_time_for_return,
]
