"""Every IV1-IV9 failure plus ID_UNIQUENESS, one scenario each, and the valid-but-hostile
inputs that pass IV1-IV9 (disjoint shift/availability). DISPATCH_TEST_ONLY.

Naive datetimes are rejected at model construction (a structural rule, not IV1-IV9) and are
covered directly in tests/corpus/test_input_validation.py rather than as a scenario.
"""

from dataclasses import replace

from dispatch_api.models import (
    DriverId,
    DriverVehiclePairing,
    SchedulingRequest,
    TimeWindow,
    TripId,
    VehicleId,
    VehicleType,
)

from ..builders import Fleet, Plane, at, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import NO_FEASIBLE, provenance


def _base(plane: Plane) -> tuple[Fleet, SchedulingRequest]:
    fleet = Fleet()
    fleet.add("a", plane.loc(0, 0, "depot"))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    return fleet, request([t], fleet)


def _invalid(
    name: str,
    purpose: str,
    invariants: set[str],
    req: SchedulingRequest,
    plane: Plane,
    challenges: set[str],
) -> Scenario:
    return Scenario(
        name=f"iv/{name}",
        category=Category.CONTRACT,
        purpose=purpose,
        request=req,
        travel_time_provider=plane.provider(),
        provenance=provenance(name),
        challenges=frozenset(challenges),
        expect=Expectation(input_invariants=frozenset(invariants)),
    )


def iv1_zero_passengers() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], passenger_count=0)
    return _invalid(
        "iv1_zero_passengers", "passenger_count 0", {"IV1"}, replace(req, trips=[t]), plane, {"IV1"}
    )


def iv2_wheelchair_exceeds_passengers() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], passenger_count=1, wheelchair_passenger_count=2)
    return _invalid(
        "iv2_wheelchair_exceeds_passengers",
        "wheelchair count > passengers",
        {"IV2"},
        replace(req, trips=[t]),
        plane,
        {"IV2"},
    )


def iv2_negative_wheelchair_count() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], wheelchair_passenger_count=-1)
    return _invalid(
        "iv2_negative_wheelchair_count",
        "wheelchair count < 0",
        {"IV2"},
        replace(req, trips=[t]),
        plane,
        {"IV2"},
    )


def iv3_negative_seat_capacity() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    v = replace(req.vehicles[0], seat_capacity=-1)
    return _invalid(
        "iv3_negative_seat_capacity",
        "seat_capacity < 0",
        {"IV3"},
        replace(req, vehicles=[v]),
        plane,
        {"IV3"},
    )


def iv3_negative_wheelchair_capacity() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    v = replace(req.vehicles[0], wheelchair_capacity=-1)
    return _invalid(
        "iv3_negative_wheelchair_capacity",
        "wheelchair_capacity < 0",
        {"IV3"},
        replace(req, vehicles=[v]),
        plane,
        {"IV3"},
    )


def iv4_pickup_window_reversed() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], pickup_window=TimeWindow(start=at(9), end=at(8)))
    return _invalid(
        "iv4_pickup_window_reversed",
        "pickup window start after end",
        {"IV4"},
        replace(req, trips=[t]),
        plane,
        {"IV4"},
    )


def iv4_dropoff_window_reversed() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], dropoff_window=TimeWindow(start=at(10), end=at(9)))
    return _invalid(
        "iv4_dropoff_window_reversed",
        "dropoff window start after end",
        {"IV4"},
        replace(req, trips=[t]),
        plane,
        {"IV4"},
    )


def iv4_vehicle_window_reversed() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    v = replace(req.vehicles[0], availability_window=TimeWindow(start=at(20), end=at(6)))
    return _invalid(
        "iv4_vehicle_window_reversed",
        "availability start after end",
        {"IV4"},
        replace(req, vehicles=[v]),
        plane,
        {"IV4"},
    )


def iv4_driver_shift_reversed() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    d = replace(req.drivers[0], shift=TimeWindow(start=at(20), end=at(6)))
    return _invalid(
        "iv4_driver_shift_reversed",
        "shift start after end",
        {"IV4"},
        replace(req, drivers=[d]),
        plane,
        {"IV4"},
    )


def iv5_return_trip_is_self() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], return_trip_id=TripId("t"))
    return _invalid(
        "iv5_return_trip_is_self",
        "return_trip_id == trip_id",
        {"IV5"},
        replace(req, trips=[t]),
        plane,
        {"IV5"},
    )


def iv5_return_trip_unknown() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], return_trip_id=TripId("ghost"))
    return _invalid(
        "iv5_return_trip_unknown",
        "return_trip_id references no trip",
        {"IV5"},
        replace(req, trips=[t]),
        plane,
        {"IV5"},
    )


def iv6_pairing_unknown_driver() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    p = replace(req.pairings[0], driver_id=DriverId("ghost"))
    # The real driver then has 0 pairings, so IV7 fires as well -- both are expected.
    return _invalid(
        "iv6_pairing_unknown_driver",
        "pairing names a driver that does not exist",
        {"IV6", "IV7"},
        replace(req, pairings=[p]),
        plane,
        {"IV6", "IV7"},
    )


def iv6_pairing_unknown_vehicle() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    p = replace(req.pairings[0], vehicle_id=VehicleId("ghost"))
    return _invalid(
        "iv6_pairing_unknown_vehicle",
        "pairing names a vehicle that does not exist",
        {"IV6"},
        replace(req, pairings=[p]),
        plane,
        {"IV6"},
    )


def iv7_driver_in_two_pairings() -> Scenario:
    plane = Plane()
    fleet, req = _base(plane)
    fleet.add("b", plane.loc(0, 1, "depot-b"))
    second = DriverVehiclePairing(
        driver_id=DriverId("drv-a"),
        vehicle_id=VehicleId("veh-b"),
        start_location=fleet.pairings[1].start_location,
    )
    req = request(req.trips, fleet)
    req = replace(req, pairings=[req.pairings[0], second])
    # drv-b now has 0 pairings and drv-a has 2: two IV7 findings, same invariant label.
    return _invalid(
        "iv7_driver_in_two_pairings",
        "a driver appears in two pairings",
        {"IV7"},
        req,
        plane,
        {"IV7"},
    )


def iv7_driver_in_no_pairing() -> Scenario:
    plane = Plane()
    fleet, req = _base(plane)
    fleet.add("b", plane.loc(0, 1, "depot-b"))
    req = request(req.trips, fleet)
    req = replace(req, pairings=[req.pairings[0]])
    return _invalid(
        "iv7_driver_in_no_pairing", "a driver appears in no pairing", {"IV7"}, req, plane, {"IV7"}
    )


def iv7_vehicle_in_two_pairings() -> Scenario:
    plane = Plane()
    fleet, req = _base(plane)
    fleet.add("b", plane.loc(0, 1, "depot-b"))
    req = request(req.trips, fleet)
    second = replace(req.pairings[1], vehicle_id=VehicleId("veh-a"))
    req = replace(req, pairings=[req.pairings[0], second])
    return _invalid(
        "iv7_vehicle_in_two_pairings",
        "a vehicle appears in two pairings",
        {"IV7"},
        req,
        plane,
        {"IV7"},
    )


def iv8_missing_compatibility_entry() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    req = replace(
        req, vehicle_type_compatibility={VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR}}
    )
    return _invalid(
        "iv8_missing_compatibility_entry",
        "vehicle type absent from compatibility",
        {"IV8"},
        req,
        plane,
        {"IV8"},
    )


def iv9_negative_dwell() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(req.trips[0], dwell_time_minutes=-5)
    return _invalid(
        "iv9_negative_dwell",
        "dwell_time_minutes < 0",
        {"IV9"},
        replace(req, trips=[t]),
        plane,
        {"IV9"},
    )


def duplicate_trip_ids() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    return _invalid(
        "duplicate_trip_ids",
        "two trips share an id",
        {"ID_UNIQUENESS"},
        replace(req, trips=[req.trips[0], replace(req.trips[0])]),
        plane,
        {"ID_UNIQUENESS"},
    )


def duplicate_driver_ids() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    # The duplicate driver also makes IV7 count 'drv-a' twice per driver row (1 pairing each is
    # still exactly 1), so only ID_UNIQUENESS is expected.
    return _invalid(
        "duplicate_driver_ids",
        "two drivers share an id",
        {"ID_UNIQUENESS"},
        replace(req, drivers=[req.drivers[0], replace(req.drivers[0])]),
        plane,
        {"ID_UNIQUENESS"},
    )


def duplicate_vehicle_ids() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    return _invalid(
        "duplicate_vehicle_ids",
        "two vehicles share an id",
        {"ID_UNIQUENESS"},
        replace(req, vehicles=[req.vehicles[0], replace(req.vehicles[0])]),
        plane,
        {"ID_UNIQUENESS"},
    )


def multiple_invariants_at_once() -> Scenario:
    plane = Plane()
    _, req = _base(plane)
    t = replace(
        req.trips[0],
        passenger_count=0,
        wheelchair_passenger_count=1,
        dwell_time_minutes=-1,
        return_trip_id=TripId("t"),
    )
    return _invalid(
        "multiple_invariants_at_once",
        "IV1, IV2, IV5 and IV9 on one trip",
        {"IV1", "IV2", "IV5", "IV9"},
        replace(req, trips=[t]),
        plane,
        {"IV1", "IV2", "IV5", "IV9"},
    )


# --- valid input that is hostile anyway ------------------------------------------------------


def disjoint_shift_and_availability() -> Scenario:
    """Each window is well-ordered (IV4 passes) but the driver's shift and the vehicle's
    availability never overlap: no instant satisfies HC11 on that pairing."""
    plane = Plane()
    fleet = Fleet()
    fleet.add(
        "a",
        plane.loc(0, 0, "depot"),
        shift=window(at(6), at(12)),
        availability=window(at(13), at(20)),
    )
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    return Scenario(
        name="iv/disjoint_shift_and_availability_is_valid_input",
        category=Category.CONTRACT,
        purpose="Inconsistent availability passes IV1-IV9 and must fail cleanly at HC11.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("disjoint_shift_and_availability_is_valid_input"),
        challenges=frozenset({"IV4", "HC11", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): NO_FEASIBLE}
        ),
    )


def no_pairings_at_all() -> Scenario:
    """Zero drivers, vehicles and pairings is IV-valid (IV7 quantifies over drivers). Every
    trip must still be accounted for with a structured, non-empty explanation."""
    plane = Plane()
    fleet = Fleet()
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    return Scenario(
        name="iv/no_pairings_at_all",
        category=Category.CONTRACT,
        purpose="An empty fleet: the trip is unscheduled and its explanation is not empty.",
        request=request([t], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("no_pairings_at_all"),
        challenges=frozenset({"IV7", "EXPLANATION"}),
        expect=Expectation(unscheduled=frozenset({TripId("t")})),
    )


def no_trips_at_all() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    fleet.add("a", plane.loc(0, 0, "depot"))
    return Scenario(
        name="iv/no_trips_at_all",
        category=Category.CONTRACT,
        purpose="An empty day schedules nothing and fails nothing.",
        request=request([], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("no_trips_at_all"),
        challenges=frozenset({"SO1"}),
        expect=Expectation(min_scheduled=0, max_scheduled=0),
    )


SCENARIOS = [
    iv1_zero_passengers,
    iv2_wheelchair_exceeds_passengers,
    iv2_negative_wheelchair_count,
    iv3_negative_seat_capacity,
    iv3_negative_wheelchair_capacity,
    iv4_pickup_window_reversed,
    iv4_dropoff_window_reversed,
    iv4_vehicle_window_reversed,
    iv4_driver_shift_reversed,
    iv5_return_trip_is_self,
    iv5_return_trip_unknown,
    iv6_pairing_unknown_driver,
    iv6_pairing_unknown_vehicle,
    iv7_driver_in_two_pairings,
    iv7_driver_in_no_pairing,
    iv7_vehicle_in_two_pairings,
    iv8_missing_compatibility_entry,
    iv9_negative_dwell,
    duplicate_trip_ids,
    duplicate_driver_ids,
    duplicate_vehicle_ids,
    multiple_invariants_at_once,
    disjoint_shift_and_availability,
    no_pairings_at_all,
    no_trips_at_all,
]
