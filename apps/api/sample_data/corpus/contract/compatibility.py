"""Compatibility edge cases (HC3, HC4, HC5 and their interaction with time feasibility).
DISPATCH_TEST_ONLY."""

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import TripId

from ..builders import (
    AMBULATORY,
    WHEELCHAIR,
    WHEELCHAIR_SERVES_BOTH,
    Fleet,
    Plane,
    at,
    instant_window,
    request,
    trip,
    window,
)
from ..scenario import Category, Expectation, Scenario
from ._common import CONTENTION, assigned_to, matrix, provenance


def correct_vehicle_wrong_driver() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add(
        "wc",
        plane.loc(0, 0, "depot"),
        vehicle_type=WHEELCHAIR,
        vehicle_types=frozenset({AMBULATORY}),  # driver not licensed for the wheelchair van
    )
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), wheelchair=1, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="compat/correct_vehicle_wrong_driver",
        category=Category.CONTRACT,
        purpose="The vehicle suits the trip; its paired driver may not operate that vehicle type.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("correct_vehicle_wrong_driver"),
        challenges=frozenset({"HC4", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.NO_QUALIFIED_DRIVER_FOR_VEHICLE})},
        ),
    )


def correct_driver_wrong_vehicle() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), vehicle_type=AMBULATORY)  # driver fully qualified
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)), wheelchair=1, vehicle_type=WHEELCHAIR)
    return Scenario(
        name="compat/correct_driver_wrong_vehicle",
        category=Category.CONTRACT,
        purpose="A wheelchair-qualified driver in an ambulatory vehicle cannot take a chair.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("correct_driver_wrong_vehicle"),
        challenges=frozenset({"HC2", "HC3", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={
                TripId("t"): frozenset(
                    {R.NO_COMPATIBLE_VEHICLE, R.INSUFFICIENT_WHEELCHAIR_CAPACITY}
                )
            },
            forbidden_reason_codes={TripId("t"): frozenset({R.TRIP_QUALIFICATION_UNMET})},
        ),
    )


def multiple_compatible_pairings_only_one_time_feasible() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("early", depot, shift=window(at(6), at(12)))
    fleet.add("late", depot, shift=window(at(13), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(15)))
    return Scenario(
        name="compat/multiple_compatible_pairings_only_one_time_feasible",
        category=Category.CONTRACT,
        purpose="Both pairings are statically eligible; only the late shift can make 15:00.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("multiple_compatible_pairings_only_one_time_feasible"),
        challenges=frozenset({"HC11", "HC8"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
        checks=(assigned_to("t", "veh-late"),),
    )


def specialized_vehicle_needed_by_three_trips_at_once() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    fleet.add("amb-1", depot)
    fleet.add("amb-2", depot)
    fleet.add("amb-3", depot)
    trips = [
        trip(
            f"wc-{i}",
            plane.loc(i, 0, f"p{i}"),
            plane.loc(i, 1, f"d{i}"),
            instant_window(at(10)),
            wheelchair=1,
            vehicle_type=WHEELCHAIR,
        )
        for i in (1, 2, 3)
    ]
    return Scenario(
        name="compat/specialized_vehicle_needed_by_three_trips_at_once",
        category=Category.CONTRACT,
        purpose="Three simultaneous wheelchair trips, one accessible vehicle, idle other vans.",
        request=request(trips, fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("specialized_vehicle_needed_by_three_trips_at_once"),
        challenges=frozenset({"HC2", "HC3", "SO1", "EXPLANATION"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


def compatibility_leaves_exactly_one_feasible_assignment() -> Scenario:
    """With WHEELCHAIR_SERVES_BOTH an ambulatory trip may ride the wheelchair van. The
    ambulatory van is busy with a pinned trip at the same instant, so the ambulatory trip's
    only feasible home is the wheelchair van -- and the schedule must use it."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("amb", depot)
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(-1, 0, "p2"), plane.loc(-2, 0, "d2")
    busy = trip("busy", p1, d1, instant_window(at(10)))
    flex = trip("flex", p2, d2, instant_window(at(10)))
    return Scenario(
        name="compat/compatibility_leaves_exactly_one_feasible_assignment",
        category=Category.CONTRACT,
        purpose="Cross-type compatibility is the only way to schedule both trips.",
        request=request([busy, flex], fleet, compatibility=WHEELCHAIR_SERVES_BOTH),
        travel_time_provider=plane.provider(),
        provenance=provenance("compatibility_leaves_exactly_one_feasible_assignment"),
        challenges=frozenset({"HC3", "SO1"}),
        expect=Expectation(scheduled=frozenset({TripId("busy"), TripId("flex")})),
        checks=(_one_on_each_vehicle,),
    )


def _one_on_each_vehicle(request_: object, result: object) -> None:
    from dispatch_api.models import SchedulingResult

    assert isinstance(result, SchedulingResult)
    vehicles = sorted(str(a.vehicle_id) for a in result.assignments)
    assert vehicles == ["veh-amb", "veh-wc"], vehicles


def identity_compatibility_blocks_ambulatory_trip_on_wheelchair_van() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    return Scenario(
        name="compat/identity_compatibility_blocks_ambulatory_on_wheelchair_van",
        category=Category.CONTRACT,
        purpose="Under the identity default a wheelchair van may not take an ambulatory trip.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("identity_compatibility_blocks_ambulatory_on_wheelchair_van"),
        challenges=frozenset({"HC3", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.NO_COMPATIBLE_VEHICLE})},
        ),
    )


def driver_qualified_for_no_vehicle_type() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("amb", plane.loc(0, 0, "depot"), vehicle_types=frozenset())
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    return Scenario(
        name="compat/driver_qualified_for_no_vehicle_type",
        category=Category.CONTRACT,
        purpose="An empty qualified_vehicle_types set is valid input and fails HC4 for every trip.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("driver_qualified_for_no_vehicle_type"),
        challenges=frozenset({"HC4", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.NO_QUALIFIED_DRIVER_FOR_VEHICLE})},
        ),
    )


SCENARIOS = [
    correct_vehicle_wrong_driver,
    correct_driver_wrong_vehicle,
    multiple_compatible_pairings_only_one_time_feasible,
    specialized_vehicle_needed_by_three_trips_at_once,
    compatibility_leaves_exactly_one_feasible_assignment,
    identity_compatibility_blocks_ambulatory_trip_on_wheelchair_van,
    driver_qualified_for_no_vehicle_type,
]

__all__ = ["SCENARIOS", "matrix"]
