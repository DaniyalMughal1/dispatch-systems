"""Typed manual-override domain layer (docs/specs/manual-overrides.md sections 4-5).

Nine V1 change types, matching Category A of the manual-overrides spec exactly -- each is a
deterministic modification to an existing SchedulingRequest field, never a new hard constraint,
optimizer objective, or forced-assignment mechanism.

apply_manual_overrides() is pure, deterministic, structural-only: it never calls the optimizer or
any dispatch_api.services function, and never mutates its `baseline` input or any nested
dataclass in place -- every changed entity is produced via dataclasses.replace(). It re-checks no
IV1-IV9 canonical invariant; those remain the sole responsibility of the existing, unmodified
validate_scheduling_request(), reached via simulate_schedule() downstream of this module.
"""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime

from dispatch_api.models import (
    DriverId,
    SchedulingRequest,
    TimeWindow,
    TripId,
    VehicleId,
    VehicleType,
)

OVERRIDE_TARGET_NOT_FOUND = "OVERRIDE_TARGET_NOT_FOUND"
OVERRIDE_CONFLICTING_CHANGE = "OVERRIDE_CONFLICTING_CHANGE"


@dataclass(frozen=True)
class TripPickupWindowOverride:
    trip_id: TripId
    new_pickup_window: TimeWindow


@dataclass(frozen=True)
class TripDropoffWindowOverride:
    trip_id: TripId
    new_dropoff_window: TimeWindow | None  # None clears it


@dataclass(frozen=True)
class TripAppointmentTimeOverride:
    trip_id: TripId
    new_appointment_time: datetime | None  # None clears it


@dataclass(frozen=True)
class TripRequiredVehicleTypeOverride:
    trip_id: TripId
    new_required_vehicle_type: VehicleType


@dataclass(frozen=True)
class TripPassengerCountOverride:
    trip_id: TripId
    new_passenger_count: int


@dataclass(frozen=True)
class TripWheelchairPassengerCountOverride:
    trip_id: TripId
    new_wheelchair_passenger_count: int


@dataclass(frozen=True)
class TripExclusionOverride:
    """Removes the targeted trip from the DERIVED candidate request only -- never mutates the
    baseline request, never adds an `active`/`excluded` field to the canonical Trip model
    (docs/specs/manual-overrides.md, "Trip exclusion" decision)."""

    trip_id: TripId


@dataclass(frozen=True)
class VehicleAvailabilityWindowOverride:
    vehicle_id: VehicleId
    new_availability_window: TimeWindow


@dataclass(frozen=True)
class DriverShiftOverride:
    driver_id: DriverId
    new_shift: TimeWindow


OverrideChange = (
    TripPickupWindowOverride
    | TripDropoffWindowOverride
    | TripAppointmentTimeOverride
    | TripRequiredVehicleTypeOverride
    | TripPassengerCountOverride
    | TripWheelchairPassengerCountOverride
    | TripExclusionOverride
    | VehicleAvailabilityWindowOverride
    | DriverShiftOverride
)


@dataclass(frozen=True)
class OverrideChangeFact:
    """Factual before/after data only -- never a causal claim."""

    change_code: str
    entity_type: str  # "trip" | "vehicle" | "driver"
    entity_id: str
    old_value: str
    new_value: str | None  # None only for TRIP_EXCLUDED


@dataclass(frozen=True)
class OverrideStructuralError:
    code: str  # OVERRIDE_TARGET_NOT_FOUND | OVERRIDE_CONFLICTING_CHANGE
    entity_type: str
    entity_id: str
    message: str


@dataclass(frozen=True)
class OverrideApplicationResult:
    derived_request: SchedulingRequest | None  # None iff structural_errors is non-empty
    change_facts: tuple[OverrideChangeFact, ...]
    structural_errors: tuple[OverrideStructuralError, ...]


def _window_str(window: TimeWindow) -> str:
    return f"{window.start.isoformat()}|{window.end.isoformat()}"


def _optional_window_str(window: TimeWindow | None) -> str:
    return _window_str(window) if window is not None else "none"


def _optional_datetime_str(value: datetime | None) -> str:
    return value.isoformat() if value is not None else "none"


def _target_of(change: OverrideChange) -> tuple[str, str]:
    if isinstance(change, VehicleAvailabilityWindowOverride):
        return "vehicle", str(change.vehicle_id)
    if isinstance(change, DriverShiftOverride):
        return "driver", str(change.driver_id)
    return "trip", str(change.trip_id)


def apply_manual_overrides(
    baseline: SchedulingRequest, changes: tuple[OverrideChange, ...]
) -> OverrideApplicationResult:
    """Two internal passes (docs/specs/manual-overrides.md section 5):

    1. Structural: every change's target must exist in `baseline`, and no two changes may
       conflict (an exclusion combined with any other change to the same entity, or two changes
       of the identical type targeting the same entity). Every structural error found is
       accumulated -- the whole command is atomic: any structural error means no partial
       application (derived_request is None).
    2. Apply: only reached when the structural pass finds zero errors. No canonical
       (IV1-IV9) check is duplicated here -- that remains validate_scheduling_request()'s job,
       reached downstream via simulate_schedule().
    """
    structural_errors = _find_target_errors(baseline, changes)
    structural_errors.extend(_find_conflict_errors(changes))
    if structural_errors:
        return OverrideApplicationResult(
            derived_request=None, change_facts=(), structural_errors=tuple(structural_errors)
        )
    return _apply(baseline, changes)


def _find_target_errors(
    baseline: SchedulingRequest, changes: tuple[OverrideChange, ...]
) -> list[OverrideStructuralError]:
    trip_ids = {str(t.trip_id) for t in baseline.trips}
    vehicle_ids = {str(v.vehicle_id) for v in baseline.vehicles}
    driver_ids = {str(d.driver_id) for d in baseline.drivers}
    known_ids = {"trip": trip_ids, "vehicle": vehicle_ids, "driver": driver_ids}

    errors: list[OverrideStructuralError] = []
    for change in changes:
        entity_type, entity_id = _target_of(change)
        if entity_id not in known_ids[entity_type]:
            errors.append(
                OverrideStructuralError(
                    code=OVERRIDE_TARGET_NOT_FOUND,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    message=f"{entity_type} {entity_id!r} does not exist in the baseline request",
                )
            )
    return errors


def _find_conflict_errors(changes: tuple[OverrideChange, ...]) -> list[OverrideStructuralError]:
    groups: dict[tuple[str, str], list[OverrideChange]] = {}
    for change in changes:
        groups.setdefault(_target_of(change), []).append(change)

    errors: list[OverrideStructuralError] = []
    for (entity_type, entity_id), group in groups.items():
        if len(group) < 2:
            continue
        has_exclusion = any(isinstance(c, TripExclusionOverride) for c in group)
        type_counts = Counter(type(c) for c in group)
        has_duplicate_type = any(count > 1 for count in type_counts.values())
        if has_exclusion or has_duplicate_type:
            errors.append(
                OverrideStructuralError(
                    code=OVERRIDE_CONFLICTING_CHANGE,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    message=(
                        f"conflicting override changes target the same {entity_type} {entity_id!r}"
                    ),
                )
            )
    return errors


def _apply(
    baseline: SchedulingRequest, changes: tuple[OverrideChange, ...]
) -> OverrideApplicationResult:
    trips_by_id = {t.trip_id: t for t in baseline.trips}
    vehicles_by_id = {v.vehicle_id: v for v in baseline.vehicles}
    drivers_by_id = {d.driver_id: d for d in baseline.drivers}
    excluded_trip_ids: set[TripId] = set()
    facts: list[OverrideChangeFact] = []

    for change in changes:
        if isinstance(change, TripPickupWindowOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_PICKUP_WINDOW_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=_window_str(trip.pickup_window),
                    new_value=_window_str(change.new_pickup_window),
                )
            )
            trips_by_id[change.trip_id] = replace(trip, pickup_window=change.new_pickup_window)
        elif isinstance(change, TripDropoffWindowOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_DROPOFF_WINDOW_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=_optional_window_str(trip.dropoff_window),
                    new_value=_optional_window_str(change.new_dropoff_window),
                )
            )
            trips_by_id[change.trip_id] = replace(trip, dropoff_window=change.new_dropoff_window)
        elif isinstance(change, TripAppointmentTimeOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_APPOINTMENT_TIME_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=_optional_datetime_str(trip.appointment_time),
                    new_value=_optional_datetime_str(change.new_appointment_time),
                )
            )
            trips_by_id[change.trip_id] = replace(
                trip, appointment_time=change.new_appointment_time
            )
        elif isinstance(change, TripRequiredVehicleTypeOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_REQUIRED_VEHICLE_TYPE_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=trip.required_vehicle_type.value,
                    new_value=change.new_required_vehicle_type.value,
                )
            )
            trips_by_id[change.trip_id] = replace(
                trip, required_vehicle_type=change.new_required_vehicle_type
            )
        elif isinstance(change, TripPassengerCountOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_PASSENGER_COUNT_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=str(trip.passenger_count),
                    new_value=str(change.new_passenger_count),
                )
            )
            trips_by_id[change.trip_id] = replace(trip, passenger_count=change.new_passenger_count)
        elif isinstance(change, TripWheelchairPassengerCountOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_WHEELCHAIR_PASSENGER_COUNT_CHANGED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value=str(trip.wheelchair_passenger_count),
                    new_value=str(change.new_wheelchair_passenger_count),
                )
            )
            trips_by_id[change.trip_id] = replace(
                trip, wheelchair_passenger_count=change.new_wheelchair_passenger_count
            )
        elif isinstance(change, TripExclusionOverride):
            trip = trips_by_id[change.trip_id]
            facts.append(
                OverrideChangeFact(
                    change_code="TRIP_EXCLUDED",
                    entity_type="trip",
                    entity_id=str(trip.trip_id),
                    old_value="present",
                    new_value=None,
                )
            )
            excluded_trip_ids.add(change.trip_id)
        elif isinstance(change, VehicleAvailabilityWindowOverride):
            vehicle = vehicles_by_id[change.vehicle_id]
            facts.append(
                OverrideChangeFact(
                    change_code="VEHICLE_AVAILABILITY_WINDOW_CHANGED",
                    entity_type="vehicle",
                    entity_id=str(vehicle.vehicle_id),
                    old_value=_window_str(vehicle.availability_window),
                    new_value=_window_str(change.new_availability_window),
                )
            )
            vehicles_by_id[change.vehicle_id] = replace(
                vehicle, availability_window=change.new_availability_window
            )
        elif isinstance(change, DriverShiftOverride):
            driver = drivers_by_id[change.driver_id]
            facts.append(
                OverrideChangeFact(
                    change_code="DRIVER_SHIFT_CHANGED",
                    entity_type="driver",
                    entity_id=str(driver.driver_id),
                    old_value=_window_str(driver.shift),
                    new_value=_window_str(change.new_shift),
                )
            )
            drivers_by_id[change.driver_id] = replace(driver, shift=change.new_shift)
        else:
            raise AssertionError(f"unhandled override change type: {type(change)!r}")

    derived_request = replace(
        baseline,
        trips=[
            trips_by_id[t.trip_id] for t in baseline.trips if t.trip_id not in excluded_trip_ids
        ],
        vehicles=[vehicles_by_id[v.vehicle_id] for v in baseline.vehicles],
        drivers=[drivers_by_id[d.driver_id] for d in baseline.drivers],
    )
    return OverrideApplicationResult(
        derived_request=derived_request, change_facts=tuple(facts), structural_errors=()
    )
