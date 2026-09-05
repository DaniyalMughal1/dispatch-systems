"""Time edge cases: exact window edges, one-second margins, sub-minute and zero-length legs,
dwell longer than travel, very long legs, shift boundaries, chained one-second fits, and
appointment clusters. One pairing, explicit travel seconds, DISPATCH_TEST_ONLY.

Every "exact" scenario has a "+1 second" twin so the boundary is pinned from both sides.
"""

from datetime import timedelta

from dispatch_api.models import TripId

from ..builders import Plane, at, instant_window, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import (
    NO_FEASIBLE,
    dropoff_at,
    dropoff_within,
    matrix,
    one_pairing,
    pickup_at,
    provenance,
)

# --- pickup exactly at the window edges (HC6 + HC8 together) ---------------------------------


def pickup_exactly_at_window_start() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), appointment=at(8, 9))
    provider = matrix({(depot, p): 3600, (p, d): 600})
    return Scenario(
        name="time/pickup_exactly_at_window_start",
        category=Category.CONTRACT,
        purpose="Depot-out travel lands exactly on the window start; only that pickup is on time.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("pickup_exactly_at_window_start"),
        challenges=frozenset({"HC6", "HC8", "SO2"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(pickup_at("t", at(8)),),
    )


def pickup_exactly_at_window_end() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 7200, (p, d): 600})
    return Scenario(
        name="time/pickup_exactly_at_window_end",
        category=Category.CONTRACT,
        purpose="Earliest possible pickup equals the window end exactly (7:00 + 7200s = 9:00).",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("pickup_exactly_at_window_end"),
        challenges=frozenset({"HC6", "HC8"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(pickup_at("t", at(9)),),
    )


def pickup_one_second_after_window_end() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 7201, (p, d): 600})
    return Scenario(
        name="time/pickup_one_second_after_window_end",
        category=Category.CONTRACT,
        purpose="Earliest possible pickup is one second past the window end: unschedulable.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("pickup_one_second_after_window_end"),
        challenges=frozenset({"HC6", "HC8", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


# --- HC7 dropoff window against the HC12 tolerance band ---------------------------------------


def dropoff_window_end_at_hc12_lower_edge() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    # pickup pinned at 8:00, own leg 600s -> nominal dropoff 8:10; HC12 allows 8:09:00.
    t = trip("t", p, d, instant_window(at(8)), dropoff_window=window(at(7), at(8, 9)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/dropoff_window_end_at_hc12_lower_edge",
        category=Category.CONTRACT,
        purpose="Dropoff deadline is exactly nominal - HC12_TOLERANCE_SECONDS: legal via drift.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dropoff_window_end_at_hc12_lower_edge"),
        challenges=frozenset({"HC7", "HC12", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(dropoff_at("t", at(8, 9)),),
    )


def dropoff_window_end_beyond_hc12_tolerance() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)), dropoff_window=window(at(7), at(8, 8, 59)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/dropoff_window_end_beyond_hc12_tolerance",
        category=Category.CONTRACT,
        purpose="Dropoff deadline is nominal - 61s: no HC12-legal dropoff satisfies HC7.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dropoff_window_end_beyond_hc12_tolerance"),
        challenges=frozenset({"HC7", "HC12", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def dropoff_window_start_at_hc12_upper_edge() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)), dropoff_window=window(at(8, 11), at(9)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/dropoff_window_start_at_hc12_upper_edge",
        category=Category.CONTRACT,
        purpose="Dropoff may not begin before nominal + 60s: exactly at the upper drift edge.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dropoff_window_start_at_hc12_upper_edge"),
        challenges=frozenset({"HC7", "HC12", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(dropoff_at("t", at(8, 11)),),
    )


def dropoff_window_start_beyond_hc12_upper_edge() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)), dropoff_window=window(at(8, 11, 1), at(9)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/dropoff_window_start_beyond_hc12_upper_edge",
        category=Category.CONTRACT,
        purpose="Dropoff window starts at nominal + 61s: unschedulable.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dropoff_window_start_beyond_hc12_upper_edge"),
        challenges=frozenset({"HC7", "HC12", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


# --- sub-minute, zero, identity, dwell-dominated, very long legs ------------------------------


def sub_minute_trip() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(0.1, 0, "p"), plane.loc(0.2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), appointment=at(8))
    provider = matrix({(depot, p): 30, (p, d): 30})
    return Scenario(
        name="time/sub_minute_trip",
        category=Category.CONTRACT,
        purpose="A 30s leg with an early appointment: SO2 pulls dropoff down, never before pickup.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("sub_minute_trip"),
        challenges=frozenset({"HC12", "SO2", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")}), exact_total_lateness_seconds=0),
    )


def zero_travel_identity_trip() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    x = plane.loc(1, 1, "x")
    t = trip("t", x, x, window(at(8), at(9)))
    provider = matrix({(depot, x): 300, (x, x): 0})
    return Scenario(
        name="time/zero_travel_identity_trip",
        category=Category.CONTRACT,
        purpose="Pickup and dropoff at the same coordinate with a 0s estimate (the vendor shape).",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("zero_travel_identity_trip"),
        challenges=frozenset({"HC12", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def identity_trip_then_departure_with_equal_pickups() -> Scenario:
    """Two trips whose only joint solution has identical pickup instants: an identity trip
    (x -> x, 0s) followed by a departure from x. Trip ids are chosen so the departure sorts
    first alphabetically -- any code that orders a route by (pickup_time, trip_id) instead of
    the real sequence will believe the departure came first and reject the schedule."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    x, y = plane.loc(1, 1, "x"), plane.loc(3, 1, "y")
    stay = trip("z-stay", x, x, instant_window(at(8)))
    leave = trip("a-leave", x, y, instant_window(at(8)))
    provider = matrix({(depot, x): 300, (x, x): 0, (x, y): 600, (y, x): 600, (depot, y): 900})
    return Scenario(
        name="time/identity_trip_then_departure_with_equal_pickups",
        category=Category.CONTRACT,
        purpose="Equal pickup instants on one pairing; route order is not the trip-id order.",
        request=request([stay, leave], fleet),
        travel_time_provider=provider,
        provenance=provenance("identity_trip_then_departure_with_equal_pickups"),
        challenges=frozenset({"HC9", "HC12", "TIE_BREAK", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("z-stay"), TripId("a-leave")})),
    )


def dwell_longer_than_travel() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(0.1, 0, "p"), plane.loc(0.2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)), dwell_minutes=30)
    provider = matrix({(depot, p): 60, (p, d): 60})
    return Scenario(
        name="time/dwell_longer_than_travel",
        category=Category.CONTRACT,
        purpose="30 min dwell on a 60s leg: nominal dropoff is pickup + 31 min.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("dwell_longer_than_travel"),
        challenges=frozenset({"HC12"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(dropoff_within("t", at(8, 30), at(8, 32)),),
    )


def very_long_leg_feasible() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(200, 0, "d")
    t = trip("t", p, d, window(at(7), at(8)))
    provider = matrix({(depot, p): 60, (p, d): 10 * 3600})
    return Scenario(
        name="time/very_long_leg_feasible",
        category=Category.CONTRACT,
        purpose="A ten-hour leg that still ends inside the 6:00-20:00 usable window.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("very_long_leg_feasible"),
        challenges=frozenset({"HC11", "HC12"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def very_long_leg_past_shift_end() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(200, 0, "d")
    t = trip("t", p, d, window(at(7), at(8)))
    provider = matrix({(depot, p): 60, (p, d): 14 * 3600})
    return Scenario(
        name="time/very_long_leg_past_shift_end",
        category=Category.CONTRACT,
        purpose="A fourteen-hour leg cannot end inside the usable window: unschedulable.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("very_long_leg_past_shift_end"),
        challenges=frozenset({"HC11", "HC12", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


# --- shift boundaries -----------------------------------------------------------------------


def shift_starts_exactly_when_departure_needed() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 3600, (p, d): 600})
    return Scenario(
        name="time/shift_starts_exactly_when_departure_needed",
        category=Category.CONTRACT,
        purpose="Required depot departure equals shift start to the second (HC8 boundary).",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("shift_starts_exactly_when_departure_needed"),
        challenges=frozenset({"HC8", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def shift_starts_one_second_too_late() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(7, 0, 1), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 3600, (p, d): 600})
    return Scenario(
        name="time/shift_starts_one_second_too_late",
        category=Category.CONTRACT,
        purpose="Shift starts one second after the required depot departure: unschedulable.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("shift_starts_one_second_too_late"),
        challenges=frozenset({"HC8", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def shift_ends_exactly_at_dropoff() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(6), at(8, 10)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/shift_ends_exactly_at_dropoff",
        category=Category.CONTRACT,
        purpose="No end location; nominal dropoff lands exactly on shift end (HC11 boundary).",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("shift_ends_exactly_at_dropoff"),
        challenges=frozenset({"HC11", "HC12", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def shift_ends_beyond_hc12_reach() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane, shift=window(at(6), at(8, 8, 59)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 60, (p, d): 600})
    return Scenario(
        name="time/shift_ends_beyond_hc12_reach",
        category=Category.CONTRACT,
        purpose="Shift ends 61s before nominal dropoff: even the HC12 drift cannot rescue it.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("shift_ends_beyond_hc12_reach"),
        challenges=frozenset({"HC11", "HC12", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def end_location_return_exactly_at_shift_end() -> Scenario:
    plane = Plane()
    depot = plane.loc(0, 0, "depot")
    fleet, depot = one_pairing(plane, start=depot, end=depot, shift=window(at(6), at(8, 20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    # nominal dropoff 8:10, return leg 600s -> 8:20 == shift end.
    provider = matrix({(depot, p): 60, (p, d): 600, (d, depot): 600})
    return Scenario(
        name="time/end_location_return_exactly_at_shift_end",
        category=Category.CONTRACT,
        purpose="Return to end_location completes exactly at shift end (HC10 boundary).",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("end_location_return_exactly_at_shift_end"),
        challenges=frozenset({"HC10", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def end_location_return_one_second_late() -> Scenario:
    plane = Plane()
    depot = plane.loc(0, 0, "depot")
    fleet, depot = one_pairing(plane, start=depot, end=depot, shift=window(at(6), at(8, 18, 59)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    # earliest HC12-legal dropoff 8:09:00 + 600s return = 8:19:00 > 8:18:59.
    provider = matrix({(depot, p): 60, (p, d): 600, (d, depot): 600})
    return Scenario(
        name="time/end_location_return_one_second_late",
        category=Category.CONTRACT,
        purpose="Return to end_location misses shift end by one second: unschedulable.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("end_location_return_one_second_late"),
        challenges=frozenset({"HC10", "HC12", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def end_location_makes_feasible_route_impossible() -> Scenario:
    plane = Plane()
    depot = plane.loc(0, 0, "depot")
    far_end = plane.loc(50, 0, "far-end")
    fleet, depot = one_pairing(plane, start=depot, end=far_end, shift=window(at(6), at(9)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))
    provider = matrix({(depot, p): 60, (p, d): 600, (d, far_end): 3 * 3600})
    return Scenario(
        name="time/end_location_makes_feasible_route_impossible",
        category=Category.CONTRACT,
        purpose="The trip fits the shift; the mandatory return to a far end_location does not.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("end_location_makes_feasible_route_impossible"),
        challenges=frozenset({"HC10", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


# --- chained one-second fits ---------------------------------------------------------------


def _chain(offset_seconds: int) -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    a1, b1 = plane.loc(1, 0, "a1"), plane.loc(2, 0, "b1")
    a2, b2 = plane.loc(3, 0, "a2"), plane.loc(4, 0, "b2")
    a3, b3 = plane.loc(5, 0, "a3"), plane.loc(6, 0, "b3")
    shift = timedelta(seconds=offset_seconds)
    # own 600s, between 300s: t1 8:00-8:10, t2 pickup >= 8:15, t3 pickup >= 8:30. Every dropoff
    # is pinned at nominal by a zero-width dropoff_window so HC12 drift cannot add slack.
    t1 = trip("t1", a1, b1, instant_window(at(8)), dropoff_window=instant_window(at(8, 10)))
    t2 = trip(
        "t2",
        a2,
        b2,
        instant_window(at(8, 15) - shift),
        dropoff_window=instant_window(at(8, 25) - shift),
    )
    t3 = trip("t3", a3, b3, instant_window(at(8, 30)), dropoff_window=instant_window(at(8, 40)))
    provider = matrix(
        {
            (depot, a1): 60,
            (a1, b1): 600,
            (a2, b2): 600,
            (a3, b3): 600,
            (b1, a2): 300,
            (b2, a3): 300,
        },
        default_seconds=3600,
    )
    name = "time/chain_exact_fit" if offset_seconds == 0 else "time/chain_broken_by_one_second"
    return Scenario(
        name=name,
        category=Category.CONTRACT,
        purpose="Three back-to-back trips with zero slack; one second earlier breaks the chain.",
        request=request([t1, t2, t3], fleet),
        travel_time_provider=provider,
        provenance=provenance(name),
        challenges=frozenset({"HC9", "HC7", "HC12", "SO1", "NUMERICAL"}),
        expect=(
            Expectation(scheduled=frozenset({TripId("t1"), TripId("t2"), TripId("t3")}))
            if offset_seconds == 0
            else Expectation(min_scheduled=2, max_scheduled=2)
        ),
    )


def chain_exact_fit() -> Scenario:
    return _chain(0)


def chain_broken_by_one_second() -> Scenario:
    return _chain(1)


def appointment_cluster_exact_lateness() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    pts = [(plane.loc(i, 0, f"p{i}"), plane.loc(i, 1, f"d{i}")) for i in (1, 2, 3)]
    trips = [
        trip(f"t{i}", p, d, window(at(8), at(9)), appointment=at(8, 30))
        for i, (p, d) in zip((1, 2, 3), pts, strict=True)
    ]
    seconds = {(p, d): 600 for p, d in pts}
    seconds.update({(depot, p): 60 for p, _ in pts})
    seconds.update({(d1, p2): 300 for _, d1 in pts for p2, _ in pts})
    provider = matrix(seconds, default_seconds=300)
    return Scenario(
        name="time/appointment_cluster_exact_lateness",
        category=Category.CONTRACT,
        purpose=(
            "Three trips share one 8:30 appointment on one pairing; the SO2 optimum is exactly "
            "420s of lateness, reached by taking every HC12-legal early dropoff."
        ),
        request=request(trips, fleet),
        travel_time_provider=provider,
        provenance=provenance("appointment_cluster_exact_lateness"),
        challenges=frozenset({"SO2", "HC9", "HC12", "NUMERICAL"}),
        expect=Expectation(
            scheduled=frozenset({TripId("t1"), TripId("t2"), TripId("t3")}),
            exact_total_lateness_seconds=420,
        ),
    )


SCENARIOS = [
    pickup_exactly_at_window_start,
    pickup_exactly_at_window_end,
    pickup_one_second_after_window_end,
    dropoff_window_end_at_hc12_lower_edge,
    dropoff_window_end_beyond_hc12_tolerance,
    dropoff_window_start_at_hc12_upper_edge,
    dropoff_window_start_beyond_hc12_upper_edge,
    sub_minute_trip,
    zero_travel_identity_trip,
    identity_trip_then_departure_with_equal_pickups,
    dwell_longer_than_travel,
    very_long_leg_feasible,
    very_long_leg_past_shift_end,
    shift_starts_exactly_when_departure_needed,
    shift_starts_one_second_too_late,
    shift_ends_exactly_at_dropoff,
    shift_ends_beyond_hc12_reach,
    end_location_return_exactly_at_shift_end,
    end_location_return_one_second_late,
    end_location_makes_feasible_route_impossible,
    chain_exact_fit,
    chain_broken_by_one_second,
    appointment_cluster_exact_lateness,
]
