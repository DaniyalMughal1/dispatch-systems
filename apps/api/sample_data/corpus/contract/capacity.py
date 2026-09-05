"""Capacity edge cases (HC1, HC2, the IV2 subset rule, single accessible vehicle, and the
accessible-vehicle-but-unqualified-driver split). DISPATCH_TEST_ONLY."""

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import TripId

from ..builders import (
    AMBULATORY,
    WHEELCHAIR,
    Fleet,
    Plane,
    at,
    instant_window,
    request,
    trip,
    window,
)
from ..scenario import Category, Expectation, Scenario
from ._common import CONTENTION, FULL_DAY, provenance


def _wheelchair_fleet(plane: Plane, *, seats: int, wheelchair_capacity: int) -> Fleet:
    fleet = Fleet()
    fleet.add(
        "wc",
        plane.loc(0, 0, "depot"),
        vehicle_type=WHEELCHAIR,
        seats=seats,
        wheelchair_capacity=wheelchair_capacity,
        shift=FULL_DAY,
        availability=FULL_DAY,
    )
    return fleet


def exactly_full_seats() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), seats=4)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=4)
    return Scenario(
        name="capacity/exactly_full_seats",
        category=Category.CONTRACT,
        purpose="passenger_count == seat_capacity is legal (HC1 is <=).",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("exactly_full_seats"),
        challenges=frozenset({"HC1"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def seats_exceeded_by_one() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), seats=4)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=5)
    return Scenario(
        name="capacity/seats_exceeded_by_one",
        category=Category.CONTRACT,
        purpose="passenger_count == seat_capacity + 1 fails HC1 with a structured reason.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("seats_exceeded_by_one"),
        challenges=frozenset({"HC1", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_SEAT_CAPACITY})},
        ),
    )


def exactly_full_wheelchair_capacity() -> Scenario:
    plane = Plane()
    fleet = _wheelchair_fleet(plane, seats=4, wheelchair_capacity=2)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=2, wheelchair=2, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/exactly_full_wheelchair_capacity",
        category=Category.CONTRACT,
        purpose="wheelchair_passenger_count == wheelchair_capacity is legal (HC2 is <=).",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("exactly_full_wheelchair_capacity"),
        challenges=frozenset({"HC2"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def wheelchair_capacity_exceeded_by_one() -> Scenario:
    plane = Plane()
    fleet = _wheelchair_fleet(plane, seats=4, wheelchair_capacity=2)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=3, wheelchair=3, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/wheelchair_capacity_exceeded_by_one",
        category=Category.CONTRACT,
        purpose="Three wheelchairs into two positions fails HC2 with a structured reason.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("wheelchair_capacity_exceeded_by_one"),
        challenges=frozenset({"HC2", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_WHEELCHAIR_CAPACITY})},
        ),
    )


def wheelchair_passengers_count_against_seats_too() -> Scenario:
    """Approved V1 semantics: wheelchair passengers are a subset of passenger_count, and
    passenger_count is what HC1 compares to seat_capacity. A 2-wheelchair, 3-passenger trip on a
    vehicle with 2 wheelchair positions and 2 seats is seat-limited, not wheelchair-limited."""
    plane = Plane()
    fleet = _wheelchair_fleet(plane, seats=2, wheelchair_capacity=2)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=3, wheelchair=2, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/wheelchair_passengers_count_against_seats_too",
        category=Category.CONTRACT,
        purpose="Wheelchair riders occupy seats as well as wheelchair positions (V1 contract).",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("wheelchair_passengers_count_against_seats_too"),
        challenges=frozenset({"HC1", "HC2", "IV2", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_SEAT_CAPACITY})},
            forbidden_reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_WHEELCHAIR_CAPACITY})},
        ),
    )


def large_group_with_wheelchairs_fits() -> Scenario:
    plane = Plane()
    fleet = _wheelchair_fleet(plane, seats=8, wheelchair_capacity=3)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=8, wheelchair=3, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/large_group_with_wheelchairs_fits",
        category=Category.CONTRACT,
        purpose="Eight riders, three in wheelchairs, exactly fill an 8-seat / 3-position vehicle.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("large_group_with_wheelchairs_fits"),
        challenges=frozenset({"HC1", "HC2"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def only_one_accessible_vehicle_two_simultaneous_wheelchair_trips() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    fleet.add("amb-1", depot)
    fleet.add("amb-2", depot)
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(-1, 0, "p2"), plane.loc(-2, 0, "d2")
    t1 = trip("wc-1", p1, d1, instant_window(at(9)), wheelchair=1, vehicle_type=WHEELCHAIR)
    t2 = trip("wc-2", p2, d2, instant_window(at(9)), wheelchair=1, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/only_one_accessible_vehicle",
        category=Category.CONTRACT,
        purpose="Plenty of ambulatory seats; one accessible vehicle; two 9:00 wheelchair trips.",
        request=request([t1, t2], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("only_one_accessible_vehicle"),
        challenges=frozenset({"HC2", "HC3", "HC5", "SO1", "EXPLANATION"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


def accessible_vehicle_but_driver_unqualified() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add(
        "wc",
        plane.loc(0, 0, "depot"),
        vehicle_type=WHEELCHAIR,
        wheelchair_capacity=2,
        qualifications=frozenset(),  # driver may drive the vehicle but lacks wheelchair_service
        vehicle_types=frozenset({WHEELCHAIR, AMBULATORY}),
    )
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), wheelchair=1, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="capacity/accessible_vehicle_but_driver_unqualified",
        category=Category.CONTRACT,
        purpose="The vehicle can carry the chair; the driver lacks wheelchair_service (HC5).",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("accessible_vehicle_but_driver_unqualified"),
        challenges=frozenset({"HC5", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.TRIP_QUALIFICATION_UNMET})},
            forbidden_reason_codes={
                TripId("t"): frozenset(
                    {R.INSUFFICIENT_WHEELCHAIR_CAPACITY, R.NO_COMPATIBLE_VEHICLE}
                )
            },
        ),
    )


def zero_seat_vehicle_is_valid_but_useless() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), seats=0)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=1)
    return Scenario(
        name="capacity/zero_seat_vehicle",
        category=Category.CONTRACT,
        purpose="IV3 allows seat_capacity 0; every trip then fails HC1 with a clear reason.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("zero_seat_vehicle"),
        challenges=frozenset({"IV3", "HC1", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_SEAT_CAPACITY})},
        ),
    )


def huge_passenger_count() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), seats=4)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), passengers=10**9)
    return Scenario(
        name="capacity/huge_passenger_count",
        category=Category.CONTRACT,
        purpose="An absurd but IV-valid passenger_count is rejected by HC1, not by a crash.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("huge_passenger_count"),
        challenges=frozenset({"HC1", "NUMERICAL"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.INSUFFICIENT_SEAT_CAPACITY})},
        ),
    )


SCENARIOS = [
    exactly_full_seats,
    seats_exceeded_by_one,
    exactly_full_wheelchair_capacity,
    wheelchair_capacity_exceeded_by_one,
    wheelchair_passengers_count_against_seats_too,
    large_group_with_wheelchairs_fits,
    only_one_accessible_vehicle_two_simultaneous_wheelchair_trips,
    accessible_vehicle_but_driver_unqualified,
    zero_seat_vehicle_is_valid_but_useless,
    huge_passenger_count,
]
