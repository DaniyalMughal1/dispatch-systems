"""Per-vehicle timeline segments derived from a schedule (presentation only).

For each pairing, in route order, the vehicle drives empty to the next pickup (`travel`), waits if
it arrives early (`wait`), and carries the rider from pickup to drop-off (`ride`, which includes
boarding time). Durations come from the same travel provider the schedule was checked against.
Nothing here decides anything; it only lays out an existing schedule.

Pure Python: used by the offline build and, for the challenge, inside Pyodide.
"""

from typing import Any

from dispatch_api.models import Assignment, Location, SchedulingRequest

from .codec import epoch
from .travel import MatrixTravelTimeProvider

Json = dict[str, Any]


def lane_segments(
    request: SchedulingRequest, assignments: list[Assignment], provider: MatrixTravelTimeProvider
) -> tuple[list[Json], set[str]]:
    trips = {t.trip_id: t for t in request.trips}
    vehicles = {v.vehicle_id: v for v in request.vehicles}
    drivers = {d.driver_id: d for d in request.drivers}
    legs: set[str] = set()
    lanes: list[Json] = []

    def stop(location: Location) -> str:
        stop_id = provider.stop_id_for(location)
        assert stop_id is not None
        return stop_id

    def travel(a: str, b: str, origin: Location, destination: Location) -> tuple[int, int]:
        estimate = provider.get_travel_estimate(origin, destination)
        if a != b:
            legs.add(f"{a}>{b}")
        return estimate.duration_seconds, estimate.distance_meters

    for pairing in request.pairings:
        driver = drivers[pairing.driver_id]
        vehicle = vehicles[pairing.vehicle_id]
        mine = sorted(
            (a for a in assignments if a.vehicle_id == pairing.vehicle_id),
            key=lambda a: (a.scheduled_pickup_time, a.scheduled_dropoff_time, str(a.trip_id)),
        )
        segments: list[Json] = []
        here, here_location = stop(pairing.start_location), pairing.start_location
        free_at: int | None = None
        for a in mine:
            trip = trips[a.trip_id]
            pickup_stop = stop(trip.pickup_location)
            seconds, meters = travel(here, pickup_stop, here_location, trip.pickup_location)
            pickup = epoch(a.scheduled_pickup_time)
            start = pickup - seconds if free_at is None else free_at
            if seconds > 0:
                segments.append(
                    {
                        "kind": "travel",
                        "start": start,
                        "end": start + seconds,
                        "from": here,
                        "to": pickup_stop,
                        "seconds": seconds,
                        "meters": meters,
                        "before": a.trip_id,
                    }
                )
            if free_at is not None and start + seconds < pickup:
                segments.append(
                    {
                        "kind": "wait",
                        "start": start + seconds,
                        "end": pickup,
                        "at": pickup_stop,
                        "before": a.trip_id,
                    }
                )
            dropoff_stop = stop(trip.dropoff_location)
            ride_seconds, ride_meters = travel(
                pickup_stop, dropoff_stop, trip.pickup_location, trip.dropoff_location
            )
            segments.append(
                {
                    "kind": "ride",
                    "start": pickup,
                    "end": epoch(a.scheduled_dropoff_time),
                    "trip": a.trip_id,
                    "from": pickup_stop,
                    "to": dropoff_stop,
                    "dwell_seconds": (trip.dwell_time_minutes or 0) * 60,
                    "seconds": ride_seconds,
                    "meters": ride_meters,
                }
            )
            here, here_location = dropoff_stop, trip.dropoff_location
            free_at = epoch(a.scheduled_dropoff_time)
        if mine and pairing.end_location is not None and free_at is not None:
            end_stop = stop(pairing.end_location)
            seconds, meters = travel(here, end_stop, here_location, pairing.end_location)
            if seconds > 0:
                segments.append(
                    {
                        "kind": "travel",
                        "start": free_at,
                        "end": free_at + seconds,
                        "from": here,
                        "to": end_stop,
                        "seconds": seconds,
                        "meters": meters,
                        "before": None,
                    }
                )
        lanes.append(
            {
                "vehicle": pairing.vehicle_id,
                "driver": pairing.driver_id,
                "shift": [epoch(driver.shift.start), epoch(driver.shift.end)],
                "availability": [
                    epoch(vehicle.availability_window.start),
                    epoch(vehicle.availability_window.end),
                ],
                "start_stop": stop(pairing.start_location),
                "end_stop": None if pairing.end_location is None else stop(pairing.end_location),
                "segments": segments,
            }
        )
    return lanes, legs
