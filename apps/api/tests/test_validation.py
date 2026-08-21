"""One valid + one invalid test per IV1-IV9, plus boundary and aggregation cases."""

from dataclasses import replace
from datetime import UTC, date, datetime

from dispatch_api.models import (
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
from dispatch_api.validation import validate_scheduling_request


def _aware(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 18, hour, minute, tzinfo=UTC)


def _window(start_hour: int, end_hour: int) -> TimeWindow:
    return TimeWindow(start=_aware(start_hour), end=_aware(end_hour))


def _valid_trip() -> Trip:
    return Trip(
        trip_id=TripId("trip-1"),
        pickup_location=Location(latitude=43.65, longitude=-79.38),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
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
        start_location=Location(latitude=43.65, longitude=-79.38),
    )


def _valid_compatibility() -> VehicleTypeCompatibility:
    return {VehicleType.AMBULATORY: {VehicleType.AMBULATORY}}


def _valid_request(
    *,
    trips: list[Trip] | None = None,
    vehicles: list[Vehicle] | None = None,
    drivers: list[Driver] | None = None,
    pairings: list[DriverVehiclePairing] | None = None,
    vehicle_type_compatibility: VehicleTypeCompatibility | None = None,
) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=date(2026, 8, 18),
        operating_day_timezone="America/Toronto",
        trips=trips if trips is not None else [_valid_trip()],
        vehicles=vehicles if vehicles is not None else [_valid_vehicle()],
        drivers=drivers if drivers is not None else [_valid_driver()],
        pairings=pairings if pairings is not None else [_valid_pairing()],
        vehicle_type_compatibility=(
            vehicle_type_compatibility
            if vehicle_type_compatibility is not None
            else _valid_compatibility()
        ),
    )


def test_valid_request_has_no_violations() -> None:
    assert validate_scheduling_request(_valid_request()) == []


def test_empty_request_is_valid() -> None:
    request = _valid_request(trips=[], vehicles=[], drivers=[], pairings=[])
    assert validate_scheduling_request(request) == []


# --- IV1: passenger_count >= 1 --------------------------------------------


def test_iv1_valid_passenger_count() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "IV1" for e in errors)


def test_iv1_invalid_zero_passenger_count() -> None:
    trip = replace(_valid_trip(), passenger_count=0)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV1" and e.trip_id == trip.trip_id for e in errors)


# --- IV2: 0 <= wheelchair_passenger_count <= passenger_count ---------------


def test_iv2_valid_wheelchair_within_passenger_count() -> None:
    trip = replace(_valid_trip(), passenger_count=2, wheelchair_passenger_count=1)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert not any(e.invariant == "IV2" for e in errors)


def test_iv2_invalid_wheelchair_exceeds_passenger_count() -> None:
    trip = replace(_valid_trip(), passenger_count=1, wheelchair_passenger_count=2)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV2" and e.trip_id == trip.trip_id for e in errors)


# --- IV3: capacities >= 0 ---------------------------------------------------


def test_iv3_valid_non_negative_capacities() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "IV3" for e in errors)


def test_iv3_invalid_negative_seat_capacity() -> None:
    vehicle = replace(_valid_vehicle(), seat_capacity=-1)
    errors = validate_scheduling_request(_valid_request(vehicles=[vehicle]))
    assert any(e.invariant == "IV3" and e.vehicle_id == vehicle.vehicle_id for e in errors)


def test_iv3_invalid_negative_wheelchair_capacity() -> None:
    vehicle = replace(_valid_vehicle(), wheelchair_capacity=-1)
    errors = validate_scheduling_request(_valid_request(vehicles=[vehicle]))
    assert any(e.invariant == "IV3" and e.vehicle_id == vehicle.vehicle_id for e in errors)


# --- IV4: every TimeWindow has start <= end ---------------------------------


def test_iv4_valid_zero_length_window_is_allowed() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(8, 8))
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert not any(e.invariant == "IV4" for e in errors)


def test_iv4_invalid_start_after_end() -> None:
    trip = replace(_valid_trip(), pickup_window=_window(9, 8))
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV4" and e.trip_id == trip.trip_id for e in errors)


def test_iv4_invalid_dropoff_window_start_after_end() -> None:
    trip = replace(_valid_trip(), dropoff_window=_window(9, 8))
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV4" and e.trip_id == trip.trip_id for e in errors)


def test_iv4_invalid_vehicle_availability_window_start_after_end() -> None:
    vehicle = replace(_valid_vehicle(), availability_window=_window(18, 6))
    errors = validate_scheduling_request(_valid_request(vehicles=[vehicle]))
    assert any(e.invariant == "IV4" and e.vehicle_id == vehicle.vehicle_id for e in errors)


def test_iv4_invalid_driver_shift_start_after_end() -> None:
    driver = replace(_valid_driver(), shift=_window(14, 6))
    errors = validate_scheduling_request(_valid_request(drivers=[driver]))
    assert any(e.invariant == "IV4" and e.driver_id == driver.driver_id for e in errors)


# --- IV5: return_trip_id references an existing trip_id --------------------


def test_iv5_valid_return_trip_id_reference() -> None:
    outbound = _valid_trip()
    return_trip = replace(_valid_trip(), trip_id=TripId("trip-2"), return_trip_id=outbound.trip_id)
    errors = validate_scheduling_request(_valid_request(trips=[outbound, return_trip]))
    assert not any(e.invariant == "IV5" for e in errors)


def test_iv5_invalid_dangling_return_trip_id() -> None:
    trip = replace(_valid_trip(), return_trip_id=TripId("does-not-exist"))
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV5" and e.trip_id == trip.trip_id for e in errors)


def test_iv5_invalid_return_trip_id_references_itself() -> None:
    trip = _valid_trip()
    trip = replace(trip, return_trip_id=trip.trip_id)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV5" and e.trip_id == trip.trip_id for e in errors)


# --- IV6: pairing driver_id/vehicle_id reference existing entities ----------


def test_iv6_valid_pairing_references() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "IV6" for e in errors)


def test_iv6_invalid_dangling_driver_reference() -> None:
    pairing = replace(_valid_pairing(), driver_id=DriverId("does-not-exist"))
    errors = validate_scheduling_request(_valid_request(pairings=[pairing]))
    assert any(e.invariant == "IV6" and e.driver_id == pairing.driver_id for e in errors)


def test_iv6_invalid_dangling_vehicle_reference() -> None:
    pairing = replace(_valid_pairing(), vehicle_id=VehicleId("does-not-exist"))
    errors = validate_scheduling_request(_valid_request(pairings=[pairing]))
    assert any(e.invariant == "IV6" and e.vehicle_id == pairing.vehicle_id for e in errors)


# --- IV7: every driver paired exactly once, vehicle at most once -----------


def test_iv7_valid_every_driver_paired_exactly_once() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "IV7" for e in errors)


def test_iv7_invalid_unpaired_driver() -> None:
    extra_driver = replace(_valid_driver(), driver_id=DriverId("driver-2"))
    errors = validate_scheduling_request(_valid_request(drivers=[_valid_driver(), extra_driver]))
    assert any(e.invariant == "IV7" and e.driver_id == extra_driver.driver_id for e in errors)


def test_iv7_invalid_vehicle_paired_twice() -> None:
    driver2 = replace(_valid_driver(), driver_id=DriverId("driver-2"))
    pairing2 = replace(_valid_pairing(), driver_id=driver2.driver_id)  # same vehicle_id as pairing1
    errors = validate_scheduling_request(
        _valid_request(drivers=[_valid_driver(), driver2], pairings=[_valid_pairing(), pairing2])
    )
    assert any(e.invariant == "IV7" and e.vehicle_id == VehicleId("vehicle-1") for e in errors)


def test_iv7_valid_pairing_with_zero_trips_is_still_valid() -> None:
    # Documented V1 decision: an unused pairing is valid — no utilization requirement.
    errors = validate_scheduling_request(_valid_request(trips=[]))
    assert errors == []


# --- IV8: every vehicle_type has a vehicle_type_compatibility entry --------


def test_iv8_valid_vehicle_type_has_compatibility_entry() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "IV8" for e in errors)


def test_iv8_invalid_missing_compatibility_entry() -> None:
    vehicle = replace(_valid_vehicle(), vehicle_type=VehicleType.WHEELCHAIR)
    errors = validate_scheduling_request(_valid_request(vehicles=[vehicle]))
    assert any(e.invariant == "IV8" and e.vehicle_id == vehicle.vehicle_id for e in errors)


# --- IV9: dwell_time_minutes >= 0, if set -----------------------------------


def test_iv9_valid_non_negative_dwell_time() -> None:
    trip = replace(_valid_trip(), dwell_time_minutes=5)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert not any(e.invariant == "IV9" for e in errors)


def test_iv9_invalid_negative_dwell_time() -> None:
    trip = replace(_valid_trip(), dwell_time_minutes=-1)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    assert any(e.invariant == "IV9" and e.trip_id == trip.trip_id for e in errors)


# --- ID_UNIQUENESS: trip_id/driver_id/vehicle_id must be unique ------------
# Not part of the approved spec's IV1-IV9 — added as a standalone correctness
# check because a duplicated id would silently collapse in any id-keyed lookup.


def test_id_uniqueness_valid_all_ids_unique() -> None:
    errors = validate_scheduling_request(_valid_request())
    assert not any(e.invariant == "ID_UNIQUENESS" for e in errors)


def test_id_uniqueness_invalid_duplicate_trip_id() -> None:
    trip1 = _valid_trip()
    trip2 = replace(_valid_trip(), pickup_window=_window(9, 10))
    errors = validate_scheduling_request(_valid_request(trips=[trip1, trip2]))
    assert any(e.invariant == "ID_UNIQUENESS" and e.trip_id == trip1.trip_id for e in errors)


def test_id_uniqueness_invalid_duplicate_driver_id() -> None:
    driver1 = _valid_driver()
    driver2 = replace(_valid_driver(), shift=_window(10, 18))
    errors = validate_scheduling_request(_valid_request(drivers=[driver1, driver2]))
    assert any(e.invariant == "ID_UNIQUENESS" and e.driver_id == driver1.driver_id for e in errors)


def test_id_uniqueness_invalid_duplicate_vehicle_id() -> None:
    vehicle1 = _valid_vehicle()
    vehicle2 = replace(_valid_vehicle(), seat_capacity=6)
    errors = validate_scheduling_request(_valid_request(vehicles=[vehicle1, vehicle2]))
    assert any(
        e.invariant == "ID_UNIQUENESS" and e.vehicle_id == vehicle1.vehicle_id for e in errors
    )


# --- Multi-violation aggregation --------------------------------------------


def test_multiple_simultaneous_violations_all_returned() -> None:
    trip = replace(_valid_trip(), passenger_count=0, wheelchair_passenger_count=5)
    errors = validate_scheduling_request(_valid_request(trips=[trip]))
    invariants = {e.invariant for e in errors}
    assert "IV1" in invariants
    assert "IV2" in invariants
