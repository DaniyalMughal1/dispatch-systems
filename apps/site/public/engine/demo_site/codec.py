"""JSON codec between the demo's wire format and the engine's typed `SchedulingRequest`.

Locations travel as stop ids and instants as UTC epoch seconds. Decoding always produces the exact
`Location` objects the matrix provider resolves (`Stop.location`), so a request decoded in the
browser (Pyodide) or in the live demo API is byte-for-byte the request the offline build solved,
and has the same input fingerprint.

Pure Python, standard library and `dispatch_api.models` only: it also runs inside Pyodide.
"""

from datetime import UTC, date, datetime
from typing import Any

from dispatch_api.models import (
    Assignment,
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)

from .travel import Stop

Json = dict[str, Any]


def epoch(instant: datetime) -> int:
    return int(instant.timestamp())


def instant(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC)


def _window(window: TimeWindow | None) -> list[int] | None:
    return None if window is None else [epoch(window.start), epoch(window.end)]


def _from_window(value: list[int] | None) -> TimeWindow | None:
    return None if value is None else TimeWindow(instant(value[0]), instant(value[1]))


def encode_trip(t: Trip, stop_id_of: dict[tuple[float, float], str]) -> Json:
    def sid(location: Any) -> str:
        return stop_id_of[(location.latitude, location.longitude)]

    return {
        "id": t.trip_id,
        "pickup": sid(t.pickup_location),
        "dropoff": sid(t.dropoff_location),
        "pickup_window": _window(t.pickup_window),
        "dropoff_window": _window(t.dropoff_window),
        "appointment": None if t.appointment_time is None else epoch(t.appointment_time),
        "passengers": t.passenger_count,
        "wheelchair": t.wheelchair_passenger_count,
        "vehicle_type": t.required_vehicle_type.value,
        "qualifications": sorted(q.value for q in t.required_driver_qualifications),
        "max_ride_minutes": t.max_ride_minutes,
        "dwell_minutes": t.dwell_time_minutes,
        "return_trip_id": t.return_trip_id,
    }


def encode_request(request: SchedulingRequest, stop_id_of: dict[tuple[float, float], str]) -> Json:
    def sid(location: Any) -> str:
        return stop_id_of[(location.latitude, location.longitude)]

    return {
        "operating_day": request.operating_day.isoformat(),
        "timezone": request.operating_day_timezone,
        "trips": [encode_trip(t, stop_id_of) for t in request.trips],
        "vehicles": [
            {
                "id": v.vehicle_id,
                "type": v.vehicle_type.value,
                "seats": v.seat_capacity,
                "wheelchair": v.wheelchair_capacity,
                "availability": _window(v.availability_window),
            }
            for v in request.vehicles
        ],
        "drivers": [
            {
                "id": d.driver_id,
                "shift": _window(d.shift),
                "qualifications": sorted(q.value for q in d.qualifications),
                "vehicle_types": sorted(t.value for t in d.qualified_vehicle_types),
            }
            for d in request.drivers
        ],
        "pairings": [
            {
                "driver": p.driver_id,
                "vehicle": p.vehicle_id,
                "start": sid(p.start_location),
                "end": None if p.end_location is None else sid(p.end_location),
            }
            for p in request.pairings
        ],
        "compatibility": {
            k.value: sorted(t.value for t in v)
            for k, v in sorted(
                request.vehicle_type_compatibility.items(), key=lambda kv: kv[0].value
            )
        },
    }


def decode_request(payload: Json, stops: dict[str, Stop]) -> SchedulingRequest:
    def loc(stop_id: str) -> Any:
        return stops[stop_id].location

    trips = []
    for t in payload["trips"]:
        pickup_window = _from_window(t["pickup_window"])
        assert pickup_window is not None
        trips.append(
            Trip(
                trip_id=TripId(t["id"]),
                pickup_location=loc(t["pickup"]),
                dropoff_location=loc(t["dropoff"]),
                pickup_window=pickup_window,
                passenger_count=t["passengers"],
                wheelchair_passenger_count=t["wheelchair"],
                required_vehicle_type=VehicleType(t["vehicle_type"]),
                required_driver_qualifications={
                    DriverQualification(q) for q in t["qualifications"]
                },
                appointment_time=None if t["appointment"] is None else instant(t["appointment"]),
                dropoff_window=_from_window(t["dropoff_window"]),
                max_ride_minutes=t["max_ride_minutes"],
                dwell_time_minutes=t["dwell_minutes"],
                return_trip_id=None if t["return_trip_id"] is None else TripId(t["return_trip_id"]),
            )
        )
    vehicles = []
    for v in payload["vehicles"]:
        availability = _from_window(v["availability"])
        assert availability is not None
        vehicles.append(
            Vehicle(
                vehicle_id=VehicleId(v["id"]),
                vehicle_type=VehicleType(v["type"]),
                seat_capacity=v["seats"],
                wheelchair_capacity=v["wheelchair"],
                availability_window=availability,
            )
        )
    drivers = []
    for d in payload["drivers"]:
        shift = _from_window(d["shift"])
        assert shift is not None
        drivers.append(
            Driver(
                driver_id=DriverId(d["id"]),
                shift=shift,
                qualifications={DriverQualification(q) for q in d["qualifications"]},
                qualified_vehicle_types={VehicleType(t) for t in d["vehicle_types"]},
            )
        )
    pairings = [
        DriverVehiclePairing(
            driver_id=DriverId(p["driver"]),
            vehicle_id=VehicleId(p["vehicle"]),
            start_location=loc(p["start"]),
            end_location=None if p["end"] is None else loc(p["end"]),
        )
        for p in payload["pairings"]
    ]
    return SchedulingRequest(
        operating_day=date.fromisoformat(payload["operating_day"]),
        operating_day_timezone=payload["timezone"],
        trips=trips,
        vehicles=vehicles,
        drivers=drivers,
        pairings=pairings,
        vehicle_type_compatibility={
            VehicleType(k): {VehicleType(t) for t in v} for k, v in payload["compatibility"].items()
        },
    )


def encode_assignment(a: Assignment) -> Json:
    return {
        "trip": a.trip_id,
        "vehicle": a.vehicle_id,
        "driver": a.driver_id,
        "pickup": epoch(a.scheduled_pickup_time),
        "dropoff": epoch(a.scheduled_dropoff_time),
    }
