"""Return-trip scenarios. The V1 contract records `return_trip_id` and validates it (IV5) but
enforces no scheduling rule between the two legs; these scenarios assert exactly that and
nothing more. DISPATCH_TEST_ONLY."""

from dispatch_api.models import TripId

from ..builders import Plane, at, instant_window, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import CONTENTION, NO_FEASIBLE, matrix, one_pairing, provenance


def outbound_and_return_both_schedulable() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    home, clinic = plane.loc(1, 0, "home"), plane.loc(3, 0, "clinic")
    out = trip("out", home, clinic, window(at(8), at(9)), return_trip_id="back")
    back = trip("back", clinic, home, window(at(11), at(12)), return_trip_id="out")
    provider = matrix(
        {(depot, home): 300, (home, clinic): 900, (clinic, home): 900, (clinic, clinic): 0}
    )
    return Scenario(
        name="return/outbound_and_return_both_schedulable",
        category=Category.CONTRACT,
        purpose="A linked pair whose return begins where the outbound ended (identity leg).",
        request=request([out, back], fleet),
        travel_time_provider=provider,
        provenance=provenance("outbound_and_return_both_schedulable"),
        challenges=frozenset({"IV5", "RETURN_TRIP", "HC9"}),
        expect=Expectation(scheduled=frozenset({TripId("out"), TripId("back")})),
    )


def outbound_possible_return_impossible() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(6), at(12)))
    home, clinic = plane.loc(1, 0, "home"), plane.loc(3, 0, "clinic")
    out = trip("out", home, clinic, window(at(8), at(9)), return_trip_id="back")
    back = trip("back", clinic, home, window(at(15), at(16)), return_trip_id="out")
    provider = matrix({(depot, home): 300, (home, clinic): 900, (clinic, home): 900})
    return Scenario(
        name="return/outbound_possible_return_impossible",
        category=Category.CONTRACT,
        purpose="The return leg is after every shift; the outbound must still be scheduled.",
        request=request([out, back], fleet),
        travel_time_provider=provider,
        provenance=provenance("outbound_possible_return_impossible"),
        challenges=frozenset({"RETURN_TRIP", "HC11", "EXPLANATION"}),
        expect=Expectation(
            scheduled=frozenset({TripId("out")}),
            unscheduled=frozenset({TripId("back")}),
            reason_codes={TripId("back"): NO_FEASIBLE},
        ),
    )


def return_competes_with_unrelated_trip() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    home, clinic = plane.loc(1, 0, "home"), plane.loc(3, 0, "clinic")
    other_p, other_d = plane.loc(-5, 0, "op"), plane.loc(-6, 0, "od")
    out = trip("out", home, clinic, instant_window(at(8)), return_trip_id="back")
    back = trip("back", clinic, home, instant_window(at(11)), return_trip_id="out")
    other = trip("other", other_p, other_d, instant_window(at(11)))
    provider = matrix(
        {(depot, home): 300, (home, clinic): 900, (clinic, home): 900, (other_p, other_d): 600},
        default_seconds=1800,
    )
    return Scenario(
        name="return/return_competes_with_unrelated_trip",
        category=Category.CONTRACT,
        purpose="The contract does not privilege a return leg: it competes like any other trip.",
        request=request([out, back, other], fleet),
        travel_time_provider=provider,
        provenance=provenance("return_competes_with_unrelated_trip"),
        challenges=frozenset({"RETURN_TRIP", "SO1", "EXPLANATION"}),
        expect=Expectation(min_scheduled=2, max_scheduled=2, every_unscheduled_has=CONTENTION),
    )


def tight_appointment_followed_by_return() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    home, clinic = plane.loc(1, 0, "home"), plane.loc(3, 0, "clinic")
    out = trip(
        "out", home, clinic, window(at(8), at(8, 30)), appointment=at(8, 30), return_trip_id="back"
    )
    back = trip("back", clinic, home, window(at(9, 30), at(10)), return_trip_id="out")
    provider = matrix(
        {(depot, home): 300, (home, clinic): 900, (clinic, home): 900, (clinic, clinic): 0}
    )
    return Scenario(
        name="return/tight_appointment_followed_by_return",
        category=Category.CONTRACT,
        purpose="Outbound must make an 8:30 appointment; the return waits at the clinic.",
        request=request([out, back], fleet),
        travel_time_provider=provider,
        provenance=provenance("tight_appointment_followed_by_return"),
        challenges=frozenset({"RETURN_TRIP", "SO2"}),
        expect=Expectation(
            scheduled=frozenset({TripId("out"), TripId("back")}), exact_total_lateness_seconds=0
        ),
    )


def linked_trips_geographically_far_apart() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    a, b = plane.loc(1, 0, "a"), plane.loc(2, 0, "b")
    c, d = plane.loc(80, 0, "c"), plane.loc(81, 0, "d")
    out = trip("out", a, b, window(at(8), at(9)), return_trip_id="back")
    back = trip("back", c, d, window(at(9, 30), at(10)), return_trip_id="out")
    provider = matrix({(depot, a): 300, (a, b): 600, (c, d): 600, (b, c): 4 * 3600})
    return Scenario(
        name="return/linked_trips_geographically_far_apart",
        category=Category.CONTRACT,
        purpose="A 'return' 80 km from the outbound: the link is informational, HC9 still rules.",
        request=request([out, back], fleet),
        travel_time_provider=provider,
        provenance=provenance("linked_trips_geographically_far_apart"),
        challenges=frozenset({"RETURN_TRIP", "HC9", "SO1"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


SCENARIOS = [
    outbound_and_return_both_schedulable,
    outbound_possible_return_impossible,
    return_competes_with_unrelated_trip,
    tight_appointment_followed_by_return,
    linked_trips_geographically_far_apart,
]
