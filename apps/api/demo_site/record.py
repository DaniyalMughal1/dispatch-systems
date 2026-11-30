"""Offline recording of the demo's routing data from a self-hosted OSRM router.

    uv run python -m demo_site.record stops   --osrm http://127.0.0.1:5055
    uv run python -m demo_site.record geometry --osrm http://127.0.0.1:5055

`stops` snaps every synthetic place to the road network and records the full duration/distance
matrix. `geometry` records road geometry for every leg a demo schedule can contain. Both write
into `demo_site/data/`, which is committed; everything downstream (the static site, the live demo
API, tests) replays those files and never needs a router. See apps/site/README.md for how to run a
local OSRM instance.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from dispatch_api.travel import TravelProviderIdentity

from .osrm import OsrmClient
from .places import raw_places
from .travel import Stop, TravelMatrix

DATA_DIR = Path(__file__).parent / "data"
STOPS_FILE = DATA_DIR / "stops.json"
MATRIX_FILE = DATA_DIR / "matrix.json"
GEOMETRY_FILE = DATA_DIR / "geometry.json"

OSM_SOURCE = {
    "osm_extract": "BBBike Toronto extract (Toronto.osm.pbf), last modified 2026-11-28",
    "osm_extract_url": "https://download.bbbike.org/osm/bbbike/Toronto/",
    "osm_extract_sha256": "7e265d976f5d16ee4e8796dba25d5c5a4a978240dbdcb65a4e4345cbfbf48a14",
    "osm_license": "ODbL 1.0, (c) OpenStreetMap contributors",
    "router": "OSRM v6.0.0 (ghcr.io/project-osrm/osrm-backend:v6.0.0), car.lua profile, MLD",
}
IDENTITY = TravelProviderIdentity(
    provider_name="osrm",
    provider_version="6.0.0+osm-toronto-2026-11-28",
    routing_mode="CAR_NO_TRAFFIC",
)


def load_stops() -> list[Stop]:
    payload = json.loads(STOPS_FILE.read_text())
    return [Stop(**item) for item in payload["stops"]]


def load_matrix() -> TravelMatrix:
    return TravelMatrix.from_json(MATRIX_FILE.read_text())


def load_geometry() -> dict[str, str]:
    payload: dict[str, str] = json.loads(GEOMETRY_FILE.read_text())["legs"]
    return payload


def leg_key(a: str, b: str) -> str:
    return f"{a}>{b}"


def record_stops(client: OsrmClient) -> None:
    stops: list[Stop] = []
    seen: set[tuple[float, float]] = set()
    for place in raw_places():
        lat, lng, street = client.nearest(place.lat, place.lng)
        if (lat, lng) in seen:
            raise SystemExit(f"{place.stop_id} snapped onto another stop's coordinates; adjust it")
        seen.add((lat, lng))
        stops.append(Stop(place.stop_id, place.kind, place.label, place.area, lat, lng))
        del street  # street names are not stored: a stop is a point, never an address
    durations, distances = client.table([(s.lat, s.lng) for s in stops])

    def whole(row: list[float | None]) -> tuple[int | None, ...]:
        return tuple(None if value is None else int(round(value)) for value in row)

    matrix = TravelMatrix(
        stop_ids=tuple(s.stop_id for s in stops),
        durations=tuple(whole(row) for row in durations),
        distances=tuple(whole(row) for row in distances),
        identity=IDENTITY,
        source={**OSM_SOURCE, "recorded_at": datetime.now(UTC).strftime("%Y-%m-%d")},
    )
    DATA_DIR.mkdir(exist_ok=True)
    STOPS_FILE.write_text(
        json.dumps(
            {"schema": "dispatch-demo-stops/v1", "stops": [s.__dict__ for s in stops]}, indent=1
        )
        + "\n"
    )
    MATRIX_FILE.write_text(matrix.to_json() + "\n")
    print(f"recorded {len(stops)} stops and a {len(stops)}x{len(stops)} matrix")


def possible_legs() -> set[tuple[str, str]]:
    """Every leg a schedule over the demo scenarios can contain: each trip's own ride, travel from
    a depot or any dropoff to any pickup, and travel from any dropoff back to a depot."""
    from .scenario import challenge_morning, late_booking_trips, toronto_day

    stops = {s.stop_id: s for s in load_stops()}
    matrix = load_matrix()
    by_location = {s.location: s.stop_id for s in stops.values()}
    legs: set[tuple[str, str]] = set()
    scenarios = [toronto_day(stops, matrix), challenge_morning(stops, matrix)]
    for scenario in scenarios:
        trips = list(scenario.request.trips)
        if scenario.scenario_id == "toronto-day":
            trips += list(late_booking_trips(stops, matrix).values())
        depots = [by_location[p.start_location] for p in scenario.request.pairings]
        pickups = [by_location[t.pickup_location] for t in trips]
        dropoffs = [by_location[t.dropoff_location] for t in trips]
        for trip in trips:
            legs.add((by_location[trip.pickup_location], by_location[trip.dropoff_location]))
        for origin in set(depots) | set(dropoffs):
            for pickup in set(pickups):
                legs.add((origin, pickup))
        for dropoff in set(dropoffs):
            for depot in set(depots):
                legs.add((dropoff, depot))
    return {leg for leg in legs if leg[0] != leg[1]}


def record_geometry(client: OsrmClient) -> None:
    stops = {s.stop_id: s for s in load_stops()}
    legs = sorted(possible_legs())
    geometry: dict[str, str] = {}
    for a, b in legs:
        geometry[leg_key(a, b)] = client.route_geometry(
            (stops[a].lat, stops[a].lng), (stops[b].lat, stops[b].lng)
        )
    body = json.dumps({"schema": "dispatch-demo-geometry/v1", "legs": geometry}, sort_keys=True)
    GEOMETRY_FILE.write_text(body + "\n")
    digest = hashlib.sha256(body.encode()).hexdigest()[:12]
    print(f"recorded geometry for {len(geometry)} legs ({len(body) // 1024} KB, sha {digest})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["stops", "geometry"])
    parser.add_argument("--osrm", required=True, help="base URL of a local OSRM router")
    args = parser.parse_args(argv)
    client = OsrmClient(args.osrm)
    if args.what == "stops":
        record_stops(client)
    else:
        record_geometry(client)
    return 0


if __name__ == "__main__":
    sys.exit(main())
