"""Input validation for SchedulingRequest — IV1-IV9 from the approved V1 spec.

Not scheduling constraints (HC1-HC13): these run once, before any scheduling
logic, and reject a malformed SchedulingRequest outright rather than producing
a per-Trip exception. Every violation is returned as structured data, never
raised — see docs/ARCHITECTURE.md's Architectural Decision Log, the entry on
validate_scheduling_request's pure/non-raising API shape, for why.
"""

from collections import Counter
from dataclasses import dataclass

from dispatch_api.models import (
    Driver,
    DriverId,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleTypeCompatibility,
)


@dataclass(frozen=True)
class InputValidationError:
    invariant: str
    message: str
    trip_id: TripId | None = None
    vehicle_id: VehicleId | None = None
    driver_id: DriverId | None = None


def validate_scheduling_request(request: SchedulingRequest) -> list[InputValidationError]:
    """Check IV1-IV9 against a SchedulingRequest, returning every violation found."""
    trip_ids = {trip.trip_id for trip in request.trips}

    errors: list[InputValidationError] = []
    errors.extend(_validate_unique_ids(request))
    for trip in request.trips:
        errors.extend(_validate_trip(trip, trip_ids))
    for vehicle in request.vehicles:
        errors.extend(_validate_vehicle(vehicle, request.vehicle_type_compatibility))
    for driver in request.drivers:
        errors.extend(_validate_driver(driver))
    errors.extend(_validate_pairings(request))
    return errors


def _validate_trip(trip: Trip, trip_ids: set[TripId]) -> list[InputValidationError]:
    errors: list[InputValidationError] = []

    if trip.passenger_count < 1:
        errors.append(
            InputValidationError(
                invariant="IV1",
                message=f"passenger_count must be >= 1, got {trip.passenger_count}",
                trip_id=trip.trip_id,
            )
        )

    if not (0 <= trip.wheelchair_passenger_count <= trip.passenger_count):
        errors.append(
            InputValidationError(
                invariant="IV2",
                message=(
                    f"wheelchair_passenger_count ({trip.wheelchair_passenger_count}) must be "
                    f"between 0 and passenger_count ({trip.passenger_count})"
                ),
                trip_id=trip.trip_id,
            )
        )

    time_window_error = _check_time_window_order(trip.pickup_window, "Trip.pickup_window")
    if time_window_error is not None:
        errors.append(
            InputValidationError(invariant="IV4", message=time_window_error, trip_id=trip.trip_id)
        )
    if trip.dropoff_window is not None:
        time_window_error = _check_time_window_order(trip.dropoff_window, "Trip.dropoff_window")
        if time_window_error is not None:
            errors.append(
                InputValidationError(
                    invariant="IV4", message=time_window_error, trip_id=trip.trip_id
                )
            )

    if trip.return_trip_id is not None:
        if trip.return_trip_id == trip.trip_id:
            errors.append(
                InputValidationError(
                    invariant="IV5",
                    message=f"return_trip_id cannot reference its own trip_id ({trip.trip_id!r})",
                    trip_id=trip.trip_id,
                )
            )
        elif trip.return_trip_id not in trip_ids:
            errors.append(
                InputValidationError(
                    invariant="IV5",
                    message=(
                        f"return_trip_id {trip.return_trip_id!r} does not reference "
                        "an existing trip_id"
                    ),
                    trip_id=trip.trip_id,
                )
            )

    if trip.dwell_time_minutes is not None and trip.dwell_time_minutes < 0:
        errors.append(
            InputValidationError(
                invariant="IV9",
                message=f"dwell_time_minutes must be >= 0, got {trip.dwell_time_minutes}",
                trip_id=trip.trip_id,
            )
        )

    return errors


def _validate_vehicle(
    vehicle: Vehicle, compatibility: VehicleTypeCompatibility
) -> list[InputValidationError]:
    errors: list[InputValidationError] = []

    if vehicle.seat_capacity < 0:
        errors.append(
            InputValidationError(
                invariant="IV3",
                message=f"seat_capacity must be >= 0, got {vehicle.seat_capacity}",
                vehicle_id=vehicle.vehicle_id,
            )
        )
    if vehicle.wheelchair_capacity < 0:
        errors.append(
            InputValidationError(
                invariant="IV3",
                message=f"wheelchair_capacity must be >= 0, got {vehicle.wheelchair_capacity}",
                vehicle_id=vehicle.vehicle_id,
            )
        )

    time_window_error = _check_time_window_order(
        vehicle.availability_window, "Vehicle.availability_window"
    )
    if time_window_error is not None:
        errors.append(
            InputValidationError(
                invariant="IV4", message=time_window_error, vehicle_id=vehicle.vehicle_id
            )
        )

    if vehicle.vehicle_type not in compatibility:
        errors.append(
            InputValidationError(
                invariant="IV8",
                message=(
                    f"vehicle_type {vehicle.vehicle_type.name} has no entry "
                    "in vehicle_type_compatibility"
                ),
                vehicle_id=vehicle.vehicle_id,
            )
        )

    return errors


def _validate_driver(driver: Driver) -> list[InputValidationError]:
    time_window_error = _check_time_window_order(driver.shift, "Driver.shift")
    if time_window_error is None:
        return []
    return [
        InputValidationError(invariant="IV4", message=time_window_error, driver_id=driver.driver_id)
    ]


def _validate_unique_ids(request: SchedulingRequest) -> list[InputValidationError]:
    """Not one of the approved spec's IV1-IV9 — a separate correctness check that
    trip_id/driver_id/vehicle_id are each unique within the request, added because
    a duplicated id would silently collapse in any id-keyed lookup downstream.
    """
    errors: list[InputValidationError] = []

    trip_id_counts = Counter(trip.trip_id for trip in request.trips)
    for trip_id, count in trip_id_counts.items():
        if count > 1:
            errors.append(
                InputValidationError(
                    invariant="ID_UNIQUENESS",
                    message=f"trip_id {trip_id!r} appears {count} times; trip_id must be unique",
                    trip_id=trip_id,
                )
            )

    driver_id_counts = Counter(driver.driver_id for driver in request.drivers)
    for driver_id, count in driver_id_counts.items():
        if count > 1:
            errors.append(
                InputValidationError(
                    invariant="ID_UNIQUENESS",
                    message=(
                        f"driver_id {driver_id!r} appears {count} times; driver_id must be unique"
                    ),
                    driver_id=driver_id,
                )
            )

    vehicle_id_counts = Counter(vehicle.vehicle_id for vehicle in request.vehicles)
    for vehicle_id, count in vehicle_id_counts.items():
        if count > 1:
            errors.append(
                InputValidationError(
                    invariant="ID_UNIQUENESS",
                    message=(
                        f"vehicle_id {vehicle_id!r} appears {count} times; "
                        "vehicle_id must be unique"
                    ),
                    vehicle_id=vehicle_id,
                )
            )

    return errors


def _validate_pairings(request: SchedulingRequest) -> list[InputValidationError]:
    errors: list[InputValidationError] = []

    driver_ids = {driver.driver_id for driver in request.drivers}
    vehicle_ids = {vehicle.vehicle_id for vehicle in request.vehicles}

    for pairing in request.pairings:
        if pairing.driver_id not in driver_ids:
            errors.append(
                InputValidationError(
                    invariant="IV6",
                    message=(
                        f"pairing references driver_id {pairing.driver_id!r}, which does not exist"
                    ),
                    driver_id=pairing.driver_id,
                )
            )
        if pairing.vehicle_id not in vehicle_ids:
            errors.append(
                InputValidationError(
                    invariant="IV6",
                    message=(
                        f"pairing references vehicle_id {pairing.vehicle_id!r}, "
                        "which does not exist"
                    ),
                    vehicle_id=pairing.vehicle_id,
                )
            )

    driver_pairing_counts: Counter[DriverId] = Counter(
        pairing.driver_id for pairing in request.pairings
    )
    for driver in request.drivers:
        count = driver_pairing_counts[driver.driver_id]
        if count != 1:
            errors.append(
                InputValidationError(
                    invariant="IV7",
                    message=(
                        f"driver_id {driver.driver_id!r} appears in {count} "
                        "pairings, expected exactly 1"
                    ),
                    driver_id=driver.driver_id,
                )
            )

    vehicle_pairing_counts: Counter[VehicleId] = Counter(
        pairing.vehicle_id for pairing in request.pairings
    )
    for vehicle in request.vehicles:
        count = vehicle_pairing_counts[vehicle.vehicle_id]
        if count > 1:
            errors.append(
                InputValidationError(
                    invariant="IV7",
                    message=(
                        f"vehicle_id {vehicle.vehicle_id!r} appears in {count} "
                        "pairings, expected at most 1"
                    ),
                    vehicle_id=vehicle.vehicle_id,
                )
            )

    return errors


def _check_time_window_order(window: TimeWindow, source: str) -> str | None:
    if window.start > window.end:
        return (
            f"{source}: start ({window.start.isoformat()}) is after end ({window.end.isoformat()})"
        )
    return None
