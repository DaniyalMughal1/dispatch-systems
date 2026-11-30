"""What-if changes the demo offers, expressed as the engine's own typed overrides.

Each entry is either a tuple of `dispatch_api.overrides` changes -- applied with the engine's own
`apply_manual_overrides`, exactly as `POST /v1/schedules/{id}/overrides/simulate` does -- or a new
trip request. The engine's overrides cannot create a trip, so a new request is modelled honestly
as a new day input (the baseline request plus one trip) and re-simulated; the site labels it that
way.

`decode_change` is the strict inverse of `encode_change` and is what the live demo API uses to
accept a visitor's edit: unknown types, unknown ids and malformed values are rejected.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from dispatch_api.models import (
    DriverId,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    VehicleId,
    VehicleType,
)
from dispatch_api.overrides import (
    DriverShiftOverride,
    OverrideChange,
    TripAppointmentTimeOverride,
    TripDropoffWindowOverride,
    TripExclusionOverride,
    TripPassengerCountOverride,
    TripPickupWindowOverride,
    TripRequiredVehicleTypeOverride,
    TripWheelchairPassengerCountOverride,
    VehicleAvailabilityWindowOverride,
)

from .codec import epoch, instant
from .scenario import local

Json = dict[str, Any]

# The nine engine override types, in the order the site lists them.
OPERATIONS: dict[str, type] = {
    "vehicle_availability": VehicleAvailabilityWindowOverride,
    "driver_shift": DriverShiftOverride,
    "pickup_window": TripPickupWindowOverride,
    "dropoff_window": TripDropoffWindowOverride,
    "appointment_time": TripAppointmentTimeOverride,
    "required_vehicle_type": TripRequiredVehicleTypeOverride,
    "passenger_count": TripPassengerCountOverride,
    "wheelchair_passengers": TripWheelchairPassengerCountOverride,
    "trip_exclusion": TripExclusionOverride,
}
TYPE_NAMES = {cls: name for name, cls in OPERATIONS.items()}


@dataclass(frozen=True)
class WhatIf:
    what_if_id: str
    operation: str  # an OPERATIONS key, or "new_request"
    title: str
    detail: str
    changes: tuple[OverrideChange, ...] = ()
    new_trip_id: str | None = None
    extra_types: tuple[str, ...] = field(default_factory=tuple)


def encode_change(change: OverrideChange) -> Json:
    body: Json = {"type": TYPE_NAMES[type(change)]}
    for name, value in change.__dict__.items():
        if isinstance(value, TimeWindow):
            body[name] = [epoch(value.start), epoch(value.end)]
        elif isinstance(value, VehicleType):
            body[name] = value.value
        elif hasattr(value, "timestamp"):
            body[name] = epoch(value)
        else:
            body[name] = value
    return body


def decode_change(payload: Json, request: SchedulingRequest) -> OverrideChange:
    """Strictly decode one change against `request`. Raises ValueError on anything unexpected."""
    kind = payload.get("type")
    trip_ids = {t.trip_id for t in request.trips}
    vehicle_ids = {v.vehicle_id for v in request.vehicles}
    driver_ids = {d.driver_id for d in request.drivers}

    def window(name: str, allow_none: bool = False) -> TimeWindow | None:
        value = payload.get(name)
        if value is None and allow_none:
            return None
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(isinstance(v, int) for v in value)
            or value[0] >= value[1]
        ):
            raise ValueError(f"{name} must be [start, end] epoch seconds with start < end")
        start, end = instant(value[0]), instant(value[1])
        day_start = local("04:00")
        if start < day_start or end > day_start + timedelta(hours=20):
            raise ValueError(f"{name} must stay inside the operating day")
        return TimeWindow(start, end)

    def trip_id() -> TripId:
        value = payload.get("trip_id")
        if value not in trip_ids:
            raise ValueError("unknown trip_id")
        return TripId(str(value))

    def small_int(name: str, low: int, high: int) -> int:
        value = payload.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise ValueError(f"{name} must be an integer between {low} and {high}")
        return value

    if kind == "vehicle_availability":
        if payload.get("vehicle_id") not in vehicle_ids:
            raise ValueError("unknown vehicle_id")
        w = window("new_availability_window")
        assert w is not None
        return VehicleAvailabilityWindowOverride(VehicleId(str(payload["vehicle_id"])), w)
    if kind == "driver_shift":
        if payload.get("driver_id") not in driver_ids:
            raise ValueError("unknown driver_id")
        w = window("new_shift")
        assert w is not None
        return DriverShiftOverride(DriverId(str(payload["driver_id"])), w)
    if kind == "pickup_window":
        w = window("new_pickup_window")
        assert w is not None
        return TripPickupWindowOverride(trip_id(), w)
    if kind == "dropoff_window":
        return TripDropoffWindowOverride(trip_id(), window("new_dropoff_window", allow_none=True))
    if kind == "appointment_time":
        value = payload.get("new_appointment_time")
        if value is not None and not isinstance(value, int):
            raise ValueError("new_appointment_time must be epoch seconds or null")
        return TripAppointmentTimeOverride(trip_id(), None if value is None else instant(value))
    if kind == "required_vehicle_type":
        value = payload.get("new_required_vehicle_type")
        if value not in {t.value for t in VehicleType}:
            raise ValueError("unknown vehicle type")
        return TripRequiredVehicleTypeOverride(trip_id(), VehicleType(str(value)))
    if kind == "passenger_count":
        return TripPassengerCountOverride(trip_id(), small_int("new_passenger_count", 1, 8))
    if kind == "wheelchair_passengers":
        return TripWheelchairPassengerCountOverride(
            trip_id(), small_int("new_wheelchair_passenger_count", 0, 4)
        )
    if kind == "trip_exclusion":
        return TripExclusionOverride(trip_id())
    raise ValueError(f"unsupported change type {kind!r}")


def catalogue(request: SchedulingRequest) -> list[WhatIf]:
    """The precomputed what-ifs for the Toronto day. Deterministic."""
    trips = {t.trip_id: t for t in request.trips}
    vehicles = {v.vehicle_id: v for v in request.vehicles}
    drivers = {d.driver_id: d for d in request.drivers}
    items: list[WhatIf] = []

    for vehicle_id, vehicle in vehicles.items():
        cutoff = local("11:00")
        items.append(
            WhatIf(
                f"vehicle-{vehicle_id.lower()}-off-1100",
                "vehicle_availability",
                f"{vehicle_id} goes off the road at 11:00",
                "The vehicle's availability window now ends at 11:00. Trips that would still be "
                "under way after that must move to another vehicle or go unscheduled.",
                (
                    VehicleAvailabilityWindowOverride(
                        vehicle_id, TimeWindow(vehicle.availability_window.start, cutoff)
                    ),
                ),
            )
        )

    for driver_id, driver in drivers.items():
        if driver.shift.start < local("09:00"):
            new = TimeWindow(local("11:00"), driver.shift.end)
            title = f"Driver {driver_id.removeprefix('D-')} starts at 11:00"
            detail = "The driver's shift now starts at 11:00, so the morning work must move."
        else:
            new = TimeWindow(driver.shift.start, driver.shift.end - timedelta(hours=2))
            title = f"Driver {driver_id.removeprefix('D-')} finishes two hours early"
            detail = "The driver's shift now ends two hours earlier."
        items.append(
            WhatIf(
                f"driver-{driver_id.lower()}-shift",
                "driver_shift",
                title,
                detail,
                (DriverShiftOverride(driver_id, new),),
            )
        )

    for tid in ("T08", "T09", "T11", "T12", "T13", "T16", "T24", "T25"):
        trip = trips[TripId(tid)]
        later = TimeWindow(
            trip.pickup_window.start + timedelta(minutes=30),
            trip.pickup_window.end + timedelta(minutes=30),
        )
        items.append(
            WhatIf(
                f"pickup-{tid.lower()}-plus30",
                "pickup_window",
                f"{tid}: rider asks for a pickup 30 minutes later",
                "The pickup window moves 30 minutes later. The appointment does not move.",
                (TripPickupWindowOverride(trip.trip_id, later),),
            )
        )

    for tid in ("T06", "T09", "T11", "T19", "T24", "T25"):
        items.append(
            WhatIf(
                f"cancel-{tid.lower()}",
                "trip_exclusion",
                f"{tid} is cancelled",
                "The trip is removed from the day. Its return trip, if any, stays booked.",
                (TripExclusionOverride(TripId(tid)),),
            )
        )

    for tid in ("T02", "T05", "T08", "T12", "T26"):
        items.append(
            WhatIf(
                f"wheelchair-{tid.lower()}",
                "wheelchair_passengers",
                f"{tid}: rider now travels in a wheelchair",
                "One wheelchair passenger and a wheelchair-accessible vehicle are now required "
                "(two typed changes applied together).",
                (
                    TripWheelchairPassengerCountOverride(TripId(tid), 1),
                    TripRequiredVehicleTypeOverride(TripId(tid), VehicleType.WHEELCHAIR),
                ),
                extra_types=("required_vehicle_type",),
            )
        )

    for tid, count in (("T11", 4), ("T13", 3)):
        items.append(
            WhatIf(
                f"passengers-{tid.lower()}-{count}",
                "passenger_count",
                f"{tid}: {count} people now travel together",
                "Companions join the rider, so the vehicle needs more free seats.",
                (TripPassengerCountOverride(TripId(tid), count),),
            )
        )

    for tid in ("T08", "T09", "T13", "T15"):
        trip = trips[TripId(tid)]
        assert trip.appointment_time is not None
        items.append(
            WhatIf(
                f"appointment-{tid.lower()}-minus30",
                "appointment_time",
                f"{tid}: appointment moved 30 minutes earlier",
                "The clinic moves the appointment earlier but the pickup window stays the same, "
                "so an on-time arrival may no longer be possible.",
                (
                    TripAppointmentTimeOverride(
                        trip.trip_id, trip.appointment_time - timedelta(minutes=30)
                    ),
                ),
            )
        )

    for tid in ("T12", "T16", "T26"):
        trip = trips[TripId(tid)]
        assert trip.appointment_time is not None
        items.append(
            WhatIf(
                f"dropoff-{tid.lower()}-hard",
                "dropoff_window",
                f"{tid}: arrival before the appointment becomes mandatory",
                "A hard drop-off window now ends at the appointment time. Lateness is no longer "
                "a trade-off for this trip; it is a constraint.",
                (
                    TripDropoffWindowOverride(
                        trip.trip_id,
                        TimeWindow(
                            trip.appointment_time - timedelta(minutes=45), trip.appointment_time
                        ),
                    ),
                ),
            )
        )

    for tid in ("T06", "T09", "T22"):
        items.append(
            WhatIf(
                f"vehicletype-{tid.lower()}-accessible",
                "required_vehicle_type",
                f"{tid}: rider now needs an accessible van",
                "The rider walks but needs the ramp, so only a wheelchair-accessible vehicle "
                "can serve the trip.",
                (TripRequiredVehicleTypeOverride(TripId(tid), VehicleType.WHEELCHAIR),),
            )
        )

    return items


def late_booking_items(new_trips: dict[str, Trip]) -> list[WhatIf]:
    descriptions = {
        "L01": "A wheelchair rider is discharged at 11:45 and needs a ride home.",
        "L02": "A same-day appointment at 13:15 is booked.",
        "L03": "A rider needs a ride home from an appointment at 15:30.",
    }
    return [
        WhatIf(
            f"new-{trip_id.lower()}",
            "new_request",
            f"New request {trip_id}",
            descriptions[trip_id]
            + " The engine's overrides cannot add a trip, so this is a new day input: the "
            "original request plus this trip, re-simulated.",
            new_trip_id=trip_id,
        )
        for trip_id in sorted(new_trips)
    ]
