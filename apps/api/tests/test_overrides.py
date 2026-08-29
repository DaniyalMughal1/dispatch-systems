"""Pure unit tests for dispatch_api.overrides.apply_manual_overrides -- no HTTP/DB
(docs/specs/manual-overrides.md section 17). Synthetic data only.
"""

import ast
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from dispatch_api.api.dto.scheduling_request import scheduling_request_from_json
from dispatch_api.models import (
    ConstraintType,
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)
from dispatch_api.overrides import (
    OVERRIDE_CONFLICTING_CHANGE,
    OVERRIDE_TARGET_NOT_FOUND,
    DriverShiftOverride,
    TripAppointmentTimeOverride,
    TripDropoffWindowOverride,
    TripExclusionOverride,
    TripPassengerCountOverride,
    TripPickupWindowOverride,
    TripRequiredVehicleTypeOverride,
    TripWheelchairPassengerCountOverride,
    VehicleAvailabilityWindowOverride,
    apply_manual_overrides,
)
from dispatch_api.services.canonical import canonicalize

_DAY = datetime(2026, 5, 1, tzinfo=UTC)


def _window(start_hour: int, end_hour: int) -> TimeWindow:
    return TimeWindow(start=_DAY.replace(hour=start_hour), end=_DAY.replace(hour=end_hour))


def _trip(
    trip_id: str,
    *,
    dropoff_window: TimeWindow | None = None,
    appointment_time: datetime | None = None,
    max_ride_minutes: int | None = None,
    dwell_time_minutes: int | None = None,
    return_trip_id: TripId | None = None,
    required_driver_qualifications: set[DriverQualification] | None = None,
) -> Trip:
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=Location(latitude=43.65, longitude=-79.38, label="pickup"),
        dropoff_location=Location(latitude=43.66, longitude=-79.39),
        pickup_window=_window(8, 9),
        passenger_count=1,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=required_driver_qualifications or set(),
        appointment_time=appointment_time,
        dropoff_window=dropoff_window,
        max_ride_minutes=max_ride_minutes,
        dwell_time_minutes=dwell_time_minutes,
        return_trip_id=return_trip_id,
    )


def _vehicle(vehicle_id: str) -> Vehicle:
    return Vehicle(
        vehicle_id=VehicleId(vehicle_id),
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=2,
        availability_window=_window(6, 20),
    )


def _driver(driver_id: str) -> Driver:
    return Driver(
        driver_id=DriverId(driver_id),
        shift=_window(6, 20),
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY},
    )


def _request(trips: list[Trip] | None = None) -> SchedulingRequest:
    trips = trips if trips is not None else [_trip("trip-1"), _trip("trip-2")]
    return SchedulingRequest(
        operating_day=_DAY.date(),
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=[_vehicle("vehicle-1")],
        drivers=[_driver("driver-1")],
        pairings=[
            DriverVehiclePairing(
                driver_id=DriverId("driver-1"),
                vehicle_id=VehicleId("vehicle-1"),
                start_location=Location(latitude=43.645, longitude=-79.375),
            )
        ],
        vehicle_type_compatibility={
            VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
            VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR},
        },
    )


# --- 1: each of the 9 supported override types individually -----------------------------------


def test_trip_pickup_window_override() -> None:
    baseline = _request()
    new_window = _window(10, 11)
    result = apply_manual_overrides(
        baseline, (TripPickupWindowOverride(TripId("trip-1"), new_window),)
    )

    assert result.structural_errors == ()
    assert result.derived_request is not None
    derived_trip = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived_trip.pickup_window == new_window
    assert len(result.change_facts) == 1
    fact = result.change_facts[0]
    assert fact.change_code == "TRIP_PICKUP_WINDOW_CHANGED"
    assert fact.entity_type == "trip"
    assert fact.entity_id == "trip-1"
    original_window = baseline.trips[0].pickup_window
    assert (
        fact.old_value == f"{original_window.start.isoformat()}|{original_window.end.isoformat()}"
    )
    assert fact.new_value == f"{new_window.start.isoformat()}|{new_window.end.isoformat()}"


def test_trip_dropoff_window_override_sets_and_clears() -> None:
    baseline = _request([_trip("trip-1", dropoff_window=_window(9, 10)), _trip("trip-2")])
    new_window = _window(11, 12)

    set_result = apply_manual_overrides(
        baseline, (TripDropoffWindowOverride(TripId("trip-2"), new_window),)
    )
    assert set_result.derived_request is not None
    derived = next(t for t in set_result.derived_request.trips if t.trip_id == "trip-2")
    assert derived.dropoff_window == new_window
    fact = set_result.change_facts[0]
    assert fact.change_code == "TRIP_DROPOFF_WINDOW_CHANGED"
    assert fact.old_value == "none"
    assert fact.new_value == f"{new_window.start.isoformat()}|{new_window.end.isoformat()}"

    clear_result = apply_manual_overrides(
        baseline, (TripDropoffWindowOverride(TripId("trip-1"), None),)
    )
    assert clear_result.derived_request is not None
    derived = next(t for t in clear_result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.dropoff_window is None
    fact = clear_result.change_facts[0]
    assert fact.new_value == "none"
    assert fact.old_value != "none"


def test_trip_appointment_time_override_sets_and_clears() -> None:
    appointment = _DAY.replace(hour=9)
    baseline = _request([_trip("trip-1", appointment_time=appointment), _trip("trip-2")])
    new_appointment = _DAY.replace(hour=10)

    result = apply_manual_overrides(
        baseline, (TripAppointmentTimeOverride(TripId("trip-1"), new_appointment),)
    )
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.appointment_time == new_appointment
    fact = result.change_facts[0]
    assert fact.old_value == appointment.isoformat()
    assert fact.new_value == new_appointment.isoformat()

    clear_result = apply_manual_overrides(
        baseline, (TripAppointmentTimeOverride(TripId("trip-1"), None),)
    )
    assert clear_result.derived_request is not None
    derived = next(t for t in clear_result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.appointment_time is None
    assert clear_result.change_facts[0].new_value == "none"


def test_trip_required_vehicle_type_override() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline, (TripRequiredVehicleTypeOverride(TripId("trip-1"), VehicleType.WHEELCHAIR),)
    )
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.required_vehicle_type == VehicleType.WHEELCHAIR
    fact = result.change_facts[0]
    assert fact.old_value == "ambulatory"
    assert fact.new_value == "wheelchair"


def test_trip_passenger_count_override() -> None:
    baseline = _request()
    result = apply_manual_overrides(baseline, (TripPassengerCountOverride(TripId("trip-1"), 3),))
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.passenger_count == 3
    assert result.change_facts[0].old_value == "1"
    assert result.change_facts[0].new_value == "3"


def test_trip_wheelchair_passenger_count_override() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline, (TripWheelchairPassengerCountOverride(TripId("trip-1"), 1),)
    )
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.wheelchair_passenger_count == 1
    assert result.change_facts[0].old_value == "0"
    assert result.change_facts[0].new_value == "1"


def test_trip_exclusion_override_removes_trip_and_reports_no_new_value() -> None:
    baseline = _request()
    result = apply_manual_overrides(baseline, (TripExclusionOverride(TripId("trip-1")),))
    assert result.derived_request is not None
    assert {t.trip_id for t in result.derived_request.trips} == {"trip-2"}
    fact = result.change_facts[0]
    assert fact.change_code == "TRIP_EXCLUDED"
    assert fact.old_value == "present"
    assert fact.new_value is None


def test_vehicle_availability_window_override() -> None:
    baseline = _request()
    new_window = _window(7, 21)
    result = apply_manual_overrides(
        baseline, (VehicleAvailabilityWindowOverride(VehicleId("vehicle-1"), new_window),)
    )
    assert result.derived_request is not None
    derived = result.derived_request.vehicles[0]
    assert derived.availability_window == new_window
    fact = result.change_facts[0]
    assert fact.entity_type == "vehicle"
    assert fact.entity_id == "vehicle-1"


def test_driver_shift_override() -> None:
    baseline = _request()
    new_shift = _window(5, 22)
    result = apply_manual_overrides(
        baseline, (DriverShiftOverride(DriverId("driver-1"), new_shift),)
    )
    assert result.derived_request is not None
    derived = result.derived_request.drivers[0]
    assert derived.shift == new_shift
    fact = result.change_facts[0]
    assert fact.entity_type == "driver"
    assert fact.entity_id == "driver-1"


# --- 2/4/20 (baseline unchanged): multiple valid changes applied atomically --------------------


def test_multiple_valid_changes_on_different_trips_apply_atomically() -> None:
    baseline = _request()
    new_window = _window(10, 11)
    result = apply_manual_overrides(
        baseline,
        (
            TripPickupWindowOverride(TripId("trip-1"), new_window),
            TripPassengerCountOverride(TripId("trip-2"), 2),
        ),
    )
    assert result.structural_errors == ()
    assert result.derived_request is not None
    assert len(result.change_facts) == 2
    t1 = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    t2 = next(t for t in result.derived_request.trips if t.trip_id == "trip-2")
    assert t1.pickup_window == new_window
    assert t2.passenger_count == 2
    # baseline itself must never be mutated
    assert baseline.trips[0].pickup_window != new_window
    assert baseline.trips[1].passenger_count == 1


def test_multiple_different_type_changes_to_same_trip_apply_together() -> None:
    baseline = _request()
    new_window = _window(10, 11)
    result = apply_manual_overrides(
        baseline,
        (
            TripPickupWindowOverride(TripId("trip-1"), new_window),
            TripPassengerCountOverride(TripId("trip-1"), 4),
        ),
    )
    assert result.structural_errors == ()
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.pickup_window == new_window
    assert derived.passenger_count == 4


# --- 3: unknown target --------------------------------------------------------------------------


def test_unknown_trip_id_returns_target_not_found_and_no_partial_application() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline, (TripPassengerCountOverride(TripId("does-not-exist"), 2),)
    )
    assert result.derived_request is None
    assert result.change_facts == ()
    assert len(result.structural_errors) == 1
    assert result.structural_errors[0].code == OVERRIDE_TARGET_NOT_FOUND
    assert result.structural_errors[0].entity_type == "trip"
    assert result.structural_errors[0].entity_id == "does-not-exist"


def test_unknown_vehicle_id_returns_target_not_found() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline,
        (VehicleAvailabilityWindowOverride(VehicleId("does-not-exist"), _window(6, 20)),),
    )
    assert result.derived_request is None
    assert result.structural_errors[0].code == OVERRIDE_TARGET_NOT_FOUND
    assert result.structural_errors[0].entity_type == "vehicle"


def test_unknown_driver_id_returns_target_not_found() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline, (DriverShiftOverride(DriverId("does-not-exist"), _window(6, 20)),)
    )
    assert result.derived_request is None
    assert result.structural_errors[0].code == OVERRIDE_TARGET_NOT_FOUND
    assert result.structural_errors[0].entity_type == "driver"


# --- 4: atomic rejection when one change invalid ------------------------------------------------


def test_one_invalid_change_rejects_the_entire_command() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline,
        (
            TripPassengerCountOverride(TripId("trip-1"), 3),  # structurally fine on its own
            TripPassengerCountOverride(TripId("does-not-exist"), 2),  # invalid target
        ),
    )
    assert result.derived_request is None
    assert result.change_facts == ()
    assert len(result.structural_errors) == 1


# --- 5/6: conflicting changes to same target field, and exclusion + edit conflict --------------


def test_two_identical_change_types_on_same_trip_conflict() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline,
        (
            TripPickupWindowOverride(TripId("trip-1"), _window(9, 10)),
            TripPickupWindowOverride(TripId("trip-1"), _window(10, 11)),
        ),
    )
    assert result.derived_request is None
    assert len(result.structural_errors) == 1
    assert result.structural_errors[0].code == OVERRIDE_CONFLICTING_CHANGE
    assert result.structural_errors[0].entity_type == "trip"
    assert result.structural_errors[0].entity_id == "trip-1"


def test_exclusion_combined_with_another_change_to_same_trip_conflicts() -> None:
    baseline = _request()
    result = apply_manual_overrides(
        baseline,
        (
            TripExclusionOverride(TripId("trip-1")),
            TripPassengerCountOverride(TripId("trip-1"), 2),
        ),
    )
    assert result.derived_request is None
    assert len(result.structural_errors) == 1
    assert result.structural_errors[0].code == OVERRIDE_CONFLICTING_CHANGE


# --- exclusion creating canonical invalidity (return-trip reference) ---------------------------


def test_exclusion_creating_dangling_return_trip_reference_is_structurally_accepted() -> None:
    """apply_manual_overrides only checks structure -- a dangling return_trip_id reference left
    behind by an exclusion is a canonical (IV5) concern, caught downstream by
    validate_scheduling_request()/simulate_schedule(), never repaired or pre-judged here."""
    baseline = _request([_trip("trip-1", return_trip_id=TripId("trip-2")), _trip("trip-2")])
    result = apply_manual_overrides(baseline, (TripExclusionOverride(TripId("trip-2")),))
    assert result.structural_errors == ()
    assert result.derived_request is not None
    remaining = result.derived_request.trips
    assert len(remaining) == 1
    assert remaining[0].return_trip_id == "trip-2"  # left dangling, not repaired


# --- structural pass does not duplicate IV1-IV9 -------------------------------------------------


def test_malformed_value_is_accepted_structurally_not_rejected_here() -> None:
    baseline = _request()
    result = apply_manual_overrides(baseline, (TripPassengerCountOverride(TripId("trip-1"), -1),))
    assert result.structural_errors == ()
    assert result.derived_request is not None
    derived = next(t for t in result.derived_request.trips if t.trip_id == "trip-1")
    assert derived.passenger_count == -1  # IV1 rejection is simulate_schedule()'s job, not here


# --- baseline never mutated ----------------------------------------------------------------------


def test_baseline_request_object_is_never_mutated() -> None:
    baseline = _request()
    original_trips = list(baseline.trips)
    original_vehicles = list(baseline.vehicles)
    original_drivers = list(baseline.drivers)

    apply_manual_overrides(
        baseline,
        (
            TripPickupWindowOverride(TripId("trip-1"), _window(10, 11)),
            TripExclusionOverride(TripId("trip-2")),
            VehicleAvailabilityWindowOverride(VehicleId("vehicle-1"), _window(7, 21)),
            DriverShiftOverride(DriverId("driver-1"), _window(5, 22)),
        ),
    )

    assert baseline.trips == original_trips
    assert baseline.vehicles == original_vehicles
    assert baseline.drivers == original_drivers


# --- 9/13 (round trip): scheduling_request_from_json(canonicalize(x)) == x ----------------------


def test_scheduling_request_from_json_round_trips_losslessly() -> None:
    original = _request(
        [
            _trip(
                "trip-1",
                dropoff_window=_window(9, 10),
                appointment_time=_DAY.replace(hour=9, minute=30),
                max_ride_minutes=45,
                dwell_time_minutes=5,
                return_trip_id=TripId("trip-2"),
                required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
            ),
            _trip("trip-2"),  # every optional field left at its None/default value
        ]
    )

    reconstructed = scheduling_request_from_json(cast(dict[str, object], canonicalize(original)))

    assert reconstructed == original


def test_scheduling_request_from_json_round_trips_with_optional_pairing_end_location() -> None:
    baseline = _request()
    pairing_with_end = DriverVehiclePairing(
        driver_id=DriverId("driver-1"),
        vehicle_id=VehicleId("vehicle-1"),
        start_location=Location(latitude=43.645, longitude=-79.375),
        end_location=Location(latitude=43.648, longitude=-79.372, label="garage"),
    )
    original = SchedulingRequest(
        operating_day=baseline.operating_day,
        operating_day_timezone=baseline.operating_day_timezone,
        trips=baseline.trips,
        vehicles=baseline.vehicles,
        drivers=baseline.drivers,
        pairings=[pairing_with_end],
        vehicle_type_compatibility=baseline.vehicle_type_compatibility,
    )

    reconstructed = scheduling_request_from_json(cast(dict[str, object], canonicalize(original)))

    assert reconstructed == original


# --- static tripwires (test items 20-21) ---------------------------------------------------------


def test_overrides_module_does_not_import_optimizer_or_constraints() -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "dispatch_api" / "overrides.py"
    tree = ast.parse(source.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("dispatch_api.optimizer")
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            assert not node.module.startswith("dispatch_api.optimizer")


def test_no_new_hard_constraint_types_were_introduced() -> None:
    """Regression tripwire, not an exhaustive proof: pins the known HC1-HC13 ConstraintType
    membership so an accidental new hard-constraint value added anywhere in this diff would
    fail this test."""
    assert {c.value for c in ConstraintType} == {
        "seat_capacity_exceeded",
        "wheelchair_capacity_exceeded",
        "vehicle_type_incompatible",
        "driver_vehicle_qualification_mismatch",
        "trip_driver_qualification_mismatch",
        "outside_pickup_window",
        "outside_dropoff_window",
        "outside_resource_window",
        "start_of_day_unreachable",
        "inter_trip_unreachable",
        "end_of_day_unreachable",
        "travel_duration_mismatch",
        "max_ride_time_exceeded",
        "no_statically_eligible_pairing",
        "resource_contention",
        "travel_estimate_unavailable",
    }
