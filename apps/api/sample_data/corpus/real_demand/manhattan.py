"""Manhattan Dial-a-Ride Benchmark (NYC TLC taxi trips, 2015-2016) adapted to the V1 model.

Source: Amiri, Legrain, El Hallaoui, "Manhattan Dial-a-Ride Benchmark Dataset with NYC TLC Taxi
Trips, 2015-2016", v1.0, 2026-05-30, DOI 10.5281/zenodo.20452171, licence CC BY 4.0.
The record is one 760 MB zip; only the members named in MANIFEST are fetched, individually, by
HTTP range request (`download_manhattan`), and none are committed.

What the source provides (ORIGINAL_PUBLIC_DATA):

- `1_Network/virtual_stops_latlon.geojson`: 1102 virtual stops = OpenStreetMap drivable-road
  intersections filtered to >= 150 m spacing, WGS84 lat/lon.
- `1_Network/edge_time_matrix.txt`: OSRM driving durations in seconds between every stop pair,
  post-processed by the authors to satisfy the triangle inequality (asymmetric in general).
- `3_Benchmark_instances/Instances_<slice>/<date>_<start>-<duration>/TRIP_*.txt`: one row per
  taxi trip in the slice -- `passenger_count pickup_ID dropoff_ID request_time_sec
  pickup_district dropoff_district`; `INSTANCE_*.txt` carries the simulation start (seconds
  from midnight), request and stop counts.
- `3_Benchmark_instances/vehicles_uniform/vehicles_<n>_<cap>.txt`: fleets of n vehicles of
  capacity cap with `depart_ID`/`sink_ID` stops and `depart_Time`/`end_Time` in seconds.

These are yellow-taxi trips: real Manhattan demand geography and timing, NOT non-emergency
medical transportation. The adaptation keeps stop coordinates, durations, passenger counts and
request instants verbatim, and invents everything else with a seeded rule:

| V1 field | origin | rule |
|---|---|---|
| trip.pickup_location / dropoff_location | ORIGINAL_PUBLIC_DATA | virtual stop lat/lon |
| trip.pickup_window | DERIVED | [request_time, request_time + `window_minutes`] |
| trip.passenger_count | ORIGINAL_PUBLIC_DATA | passenger_count |
| trip.wheelchair_passenger_count, required_vehicle_type,
  required_driver_qualifications | SYNTHETIC |
  seeded share of trips flagged wheelchair |
| trip.appointment_time, dropoff_window, max_ride_minutes, dwell_time_minutes,
  return_trip_id | SYNTHETIC / not mapped |
  see `Enrichment` |
| vehicle.seat_capacity | ORIGINAL_PUBLIC_DATA | capacity from the vehicles file |
| vehicle.vehicle_type, wheelchair_capacity, driver.* | SYNTHETIC | seeded |
| vehicle.availability_window / driver.shift | DERIVED | [depart_Time, min(end_Time, 24h)] |
| pairing.start_location | ORIGINAL_PUBLIC_DATA |
  depart_ID stop; end_location = sink_ID stop when it differs, else None |
| travel.duration_seconds | ORIGINAL_PUBLIC_DATA |
  edge_time_matrix; distance_meters DERIVED as duration * 8 m/s (the source has no distances) |

A slice of `max_trips` consecutive requests from the instance's start is used (the full 2-hour
slices hold ~40,000 requests and 2,000 vehicles -- far outside the V1 single-day envelope and
pointless without pooling). Vehicles are the first `max_vehicles` rows of the fleet file.
"""

import hashlib
import io
import json
import urllib.request
import zipfile
from collections.abc import Buffer
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from random import Random

from dispatch_api.models import DriverQualification, Location, TravelEstimate, Trip
from dispatch_api.travel import TravelTimeUnavailableError

from ..builders import (
    AMBULATORY,
    WHEELCHAIR,
    WHEELCHAIR_SERVES_BOTH,
    Fleet,
    at,
    request,
    trip,
    window,
)
from ..provenance import ALL_FIELDS, FieldOrigin, Provenance
from ..scenario import Category, Expectation, Scenario

ZIP_URL = "https://zenodo.org/records/20452171/files/NYC_Dataset_2015-2016.zip?download=1"
ZIP_SIZE_BYTES = 760_749_686
DATA_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "data" / "manhattan"
_PREFIX = "NYC_Dataset_2015-2016/"

MANIFEST: dict[str, str | None] = {
    # member path (relative to the zip root prefix): sha256 of the member bytes, or None until
    # first fetched (the download prints the digest to pin).
    "1_Network/virtual_stops_latlon.geojson": (
        "3bda9be589ff4300b80fe31ba004b1cf31803f3241e7288322d914c9f875c7e3"
    ),
    "1_Network/edge_time_matrix.txt": (
        "2d9ade8a55ff4a7224ca9a1cea2eb5239fcda6fde62a46c59f8d0a9abd910b56"
    ),
    "3_Benchmark_instances/Instances_2h-7/20151008_07-120m/INSTANCE_20151008_07-120m.txt": (
        "e405b18280e9edb9f8bd567c267a09188bf376f58b690224be038a9aba5e0b1a"
    ),
    "3_Benchmark_instances/Instances_2h-7/20151008_07-120m/TRIP_20151008_07-120m.txt": (
        "ec45162b7a2bd2f1ef43d79747c30d8f389ab3081ff50ea3aa5047eab74bf6c6"
    ),
    "3_Benchmark_instances/vehicles_uniform/vehicles_800_4.txt": (
        "5e455d721fabbd9d2906e62d5a85ca912df52deb6e7f6eb5f1f1f2d9a8ad9ad0"
    ),
}
DEFAULT_INSTANCE = "Instances_2h-7/20151008_07-120m"
DEFAULT_FLEET = "vehicles_800_4.txt"


class _RangeReader(io.RawIOBase):
    """Read-only file object over an HTTP resource using range requests."""

    def __init__(self, url: str, size: int) -> None:
        self._url = url
        self._size = size
        self._pos = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self._pos, 2: self._size}[whence]
        self._pos = base + offset
        return self._pos

    def tell(self) -> int:
        return self._pos

    def readinto(self, buffer: Buffer, /) -> int:
        view = memoryview(buffer).cast("B")
        wanted = len(view)
        if wanted == 0 or self._pos >= self._size:
            return 0
        end = min(self._size, self._pos + wanted) - 1
        req = urllib.request.Request(self._url, headers={"Range": f"bytes={self._pos}-{end}"})
        with urllib.request.urlopen(req, timeout=120) as response:  # noqa: S310
            data = response.read()
        view[: len(data)] = data
        self._pos += len(data)
        return len(data)


def download_manhattan(data_dir: Path = DATA_DIR) -> list[Path]:
    """Fetch only the MANIFEST members, verifying pinned digests; prints unpinned ones."""
    paths: list[Path] = []
    pending = [m for m in MANIFEST if not (data_dir / m).exists()]
    if pending:
        reader = _RangeReader(ZIP_URL, ZIP_SIZE_BYTES)
        archive = zipfile.ZipFile(io.BufferedReader(reader, 1 << 20))
        for member in pending:
            data = archive.read(_PREFIX + member)
            digest = hashlib.sha256(data).hexdigest()
            expected = MANIFEST[member]
            if expected is None:
                print(f"UNPINNED {member}: sha256 {digest} -- record it in MANIFEST")
            elif digest != expected:
                raise RuntimeError(f"{member}: checksum mismatch ({digest} != {expected})")
            target = data_dir / member
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    for member, expected in MANIFEST.items():
        path = data_dir / member
        if expected is not None and hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"{member}: on-disk checksum mismatch; delete and re-download")
        paths.append(path)
    return paths


def available(data_dir: Path = DATA_DIR) -> bool:
    return all((data_dir / m).exists() for m in MANIFEST)


# --- parsing --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    passenger_count: int
    pickup_stop: int
    dropoff_stop: int
    request_time_seconds: int


@dataclass(frozen=True)
class FleetRow:
    vehicle_id: int
    capacity: int
    depart_seconds: int
    end_seconds: int
    depart_stop: int
    sink_stop: int


def _rows_after(text: str, marker: str) -> list[list[str]]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == marker) + 1
    return [line.split() for line in lines[start:] if line.strip()]


def parse_trips(text: str) -> list[Request]:
    return [
        Request(int(c[0]), int(c[1]), int(c[2]), int(c[3]))
        for c in _rows_after(text, "REQUESTS_INFO")
    ]


def parse_fleet(text: str) -> list[FleetRow]:
    return [
        FleetRow(int(c[0]), int(c[1]), int(c[2]), int(c[3]), int(c[4]), int(c[5]))
        for c in _rows_after(text, "VEHICLES_INFO")
    ]


def parse_stops(text: str) -> dict[int, tuple[float, float]]:
    """stop id -> (latitude, longitude). The id is taken from the first integer-valued property
    (the file names it `id`/`stop_id`/`ID` in different versions); ordering fallback otherwise."""
    data = json.loads(text)
    stops: dict[int, tuple[float, float]] = {}
    for index, feature in enumerate(data["features"]):
        props = feature.get("properties") or {}
        stop_id = index
        for key in ("id", "stop_id", "ID", "stopID", "node_id"):
            if key in props:
                stop_id = int(props[key])
                break
        lon, lat = feature["geometry"]["coordinates"][:2]
        stops[stop_id] = (float(lat), float(lon))
    return stops


def parse_matrix(text: str, needed: set[int]) -> dict[tuple[int, int], int]:
    """Only the rows touching `needed` stops are kept (the full matrix is 1.2 M entries)."""
    matrix: dict[tuple[int, int], int] = {}
    for cols in _rows_after(text, "DURATION_INFO"):
        a, b = int(cols[0]), int(cols[1])
        if a in needed and b in needed:
            matrix[(a, b)] = int(cols[2])
    return matrix


class StopMatrixProvider:
    """ORIGINAL_PUBLIC_DATA durations between virtual stops; distance is DERIVED."""

    def __init__(self, matrix: dict[tuple[int, int], int], stop_of: dict[Location, int]) -> None:
        self._matrix = matrix
        self._stop_of = stop_of
        self.calls = 0

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.calls += 1
        a, b = self._stop_of.get(origin), self._stop_of.get(destination)
        if a is None or b is None:
            raise TravelTimeUnavailableError(origin, destination, "location is not a virtual stop")
        duration = self._matrix.get((a, b))
        if duration is None:
            raise TravelTimeUnavailableError(origin, destination, "pair absent from edge matrix")
        return TravelEstimate(duration_seconds=duration, distance_meters=duration * 8)


# --- adaptation -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Enrichment:
    seed: int = 20260401
    window_minutes: int = 15
    wheelchair_trip_share: float = 0.12
    accessible_vehicle_share: float = 0.35
    appointment_share: float = 0.25
    dwell_minutes_for_wheelchair: int = 5


def build_scenario(
    *,
    instance: str = DEFAULT_INSTANCE,
    fleet_file: str = DEFAULT_FLEET,
    max_trips: int = 40,
    max_vehicles: int = 8,
    offset_trips: int = 0,
    enrichment: Enrichment | None = None,
    data_dir: Path = DATA_DIR,
) -> Scenario:
    enrichment = enrichment or Enrichment()
    stops = parse_stops((data_dir / "1_Network/virtual_stops_latlon.geojson").read_text())
    instance_dir = data_dir / "3_Benchmark_instances" / instance
    trip_file = next(instance_dir.glob("TRIP_*.txt"))
    requests = parse_trips(trip_file.read_text())[offset_trips : offset_trips + max_trips]
    fleet_rows = parse_fleet(
        (data_dir / "3_Benchmark_instances/vehicles_uniform" / fleet_file).read_text()
    )[:max_vehicles]

    needed = {r.pickup_stop for r in requests} | {r.dropoff_stop for r in requests}
    needed |= {v.depart_stop for v in fleet_rows} | {v.sink_stop for v in fleet_rows}
    matrix = parse_matrix((data_dir / "1_Network/edge_time_matrix.txt").read_text(), needed)

    location_of: dict[int, Location] = {}
    stop_of: dict[Location, int] = {}

    def loc(stop: int) -> Location:
        if stop not in location_of:
            lat, lon = stops[stop]
            location = Location(latitude=lat, longitude=lon, label=f"virtual stop {stop}")
            location_of[stop] = location
            stop_of[location] = stop
        return location_of[stop]

    rng = Random(f"manhattan:{instance}:{fleet_file}:{offset_trips}:{enrichment.seed}")
    fleet = Fleet()
    for row in fleet_rows:
        accessible = rng.random() < enrichment.accessible_vehicle_share
        start = at(0) + timedelta(seconds=row.depart_seconds)
        end = at(0) + timedelta(seconds=min(row.end_seconds, 24 * 3600))
        fleet.add(
            f"nyc-v{row.vehicle_id}",
            loc(row.depart_stop),
            end=loc(row.sink_stop) if row.sink_stop != row.depart_stop else None,
            vehicle_type=WHEELCHAIR if accessible else AMBULATORY,
            seats=row.capacity,
            wheelchair_capacity=1 if accessible else 0,
            availability=window(start, end),
            shift=window(start, end),
            qualifications=frozenset({DriverQualification.WHEELCHAIR_SERVICE})
            if accessible
            else frozenset(),
            vehicle_types=frozenset({WHEELCHAIR, AMBULATORY})
            if accessible
            else frozenset({AMBULATORY}),
        )

    trips: list[Trip] = []
    for i, r in enumerate(requests):
        start = at(0) + timedelta(seconds=r.request_time_seconds)
        end = start + timedelta(minutes=enrichment.window_minutes)
        wheelchair = rng.random() < enrichment.wheelchair_trip_share
        trips.append(
            trip(
                f"nyc-{offset_trips + i:05d}",
                loc(r.pickup_stop),
                loc(r.dropoff_stop),
                window(start, end),
                passengers=max(1, r.passenger_count),
                wheelchair=1 if wheelchair else 0,
                vehicle_type=WHEELCHAIR if wheelchair else AMBULATORY,
                appointment=end + timedelta(minutes=rng.randint(10, 40))
                if rng.random() < enrichment.appointment_share
                else None,
                dwell_minutes=enrichment.dwell_minutes_for_wheelchair if wheelchair else None,
            )
        )

    fields = dict.fromkeys(ALL_FIELDS, FieldOrigin.SYNTHETIC)
    fields.update(
        {
            "trip.trip_id": FieldOrigin.DERIVED,
            "trip.pickup_location": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.dropoff_location": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.pickup_window": FieldOrigin.DERIVED,
            "trip.passenger_count": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.dropoff_window": FieldOrigin.DISPATCH_TEST_ONLY,
            "trip.max_ride_minutes": FieldOrigin.DISPATCH_TEST_ONLY,
            "trip.return_trip_id": FieldOrigin.DISPATCH_TEST_ONLY,
            "vehicle.vehicle_id": FieldOrigin.DERIVED,
            "vehicle.seat_capacity": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "vehicle.availability_window": FieldOrigin.DERIVED,
            "driver.driver_id": FieldOrigin.DERIVED,
            "driver.shift": FieldOrigin.DERIVED,
            "pairing.driver_id": FieldOrigin.DERIVED,
            "pairing.vehicle_id": FieldOrigin.DERIVED,
            "pairing.start_location": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "pairing.end_location": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "travel.duration_seconds": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "travel.distance_meters": FieldOrigin.DERIVED,
        }
    )
    digests = ",".join(
        hashlib.sha256((data_dir / m).read_bytes()).hexdigest()[:12] for m in MANIFEST
    )
    name = (
        f"manhattan/{instance.split('/')[-1]}/{fleet_file.removesuffix('.txt')}"
        f"/trips-{offset_trips}-{offset_trips + len(trips)}-veh-{len(fleet_rows)}"
    )
    return Scenario(
        name=name,
        category=Category.REAL_DEMAND,
        purpose=(
            f"NYC TLC-derived Manhattan demand slice {instance}: {len(trips)} consecutive taxi "
            f"requests from the slice start, {len(fleet_rows)} vehicles, OSRM stop-to-stop "
            "durations. Taxi demand used for geography/timing only; not NEMT data."
        ),
        request=request(
            trips, fleet, compatibility=WHEELCHAIR_SERVES_BOTH, timezone="America/New_York"
        ),
        travel_time_provider=StopMatrixProvider(matrix, stop_of),
        provenance=Provenance(
            source="Manhattan Dial-a-Ride Benchmark Dataset (NYC TLC 2015-2016), v1.0",
            source_url="https://doi.org/10.5281/zenodo.20452171",
            license="CC BY 4.0",
            checksum=digests,
            enrichment_seed=enrichment.seed,
            fields=fields,
            notes=(
                "Yellow-taxi demand, not NEMT. Pickup windows, wheelchair flags, accessibility, "
                "qualifications, appointments and dwell are SYNTHETIC enrichment with the "
                "recorded seed. Distances are derived from durations at 8 m/s."
            ),
        ),
        challenges=frozenset(
            {
                "HC1",
                "HC2",
                "HC3",
                "HC5",
                "HC6",
                "HC8",
                "HC9",
                "HC10",
                "HC11",
                "HC12",
                "SO1",
                "SO2",
                "DETERMINISM",
            }
        ),
        expect=Expectation(),
    )
