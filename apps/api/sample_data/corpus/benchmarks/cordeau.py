"""Cordeau / Cordeau-Laporte dial-a-ride benchmark instances adapted to the V1 model.

Sources (both hosted by the Chaire de recherche en distributique, HEC Montreal):

- Cordeau (2006), "A branch-and-cut algorithm for the dial-a-ride problem", instances a2-16 ...
  b8-96: http://neumann.hec.ca/chairedistributique/data/darp/branch-and-cut/<name>
- Cordeau & Laporte (2003), "A tabu search heuristic for the static multi-vehicle dial-a-ride
  problem", instances pr01 ... pr20: http://neumann.hec.ca/chairedistributique/data/darp/tabu/<name>

Licence: the instances are distributed by the authors for research use with no licence text;
they are not redistributed in this repository (see `download.py`, which pins their SHA-256).

File format (both families): a header line `K N T Q L` -- K vehicles, N = number of requests
(a/b files) or number of request nodes 2n (pr files), T maximum route duration in minutes, Q
vehicle capacity, L maximum ride time in minutes -- followed by one node line per row
`id x y d q e l`: planar coordinates in km on [-10, 10]^2, service duration d (min), load q
(+ at pickups, - at dropoffs), time window [e, l] in minutes from midnight. Node 0 is the depot,
nodes 1..n are pickups, node n+i is the dropoff of request i. Travel time between nodes is the
Euclidean distance at one kilometre per minute. Outbound requests carry a tight dropoff window
and a wide [0, 1440] pickup window; inbound requests the reverse.

Mapping to V1 (per-field provenance is recorded on every scenario's Provenance):

| V1 field | origin | rule |
|---|---|---|
| trip.trip_id | DERIVED | `<instance>-r<i>` |
| trip.pickup_location / dropoff_location | DERIVED |
  plane km -> lat/lon projection (builders.Plane); travel uses the plane |
| trip.pickup_window | ORIGINAL_PUBLIC_DATA |
  [e, l] of the pickup node, minutes -> instants on the corpus day |
| trip.dropoff_window | ORIGINAL_PUBLIC_DATA |
  [e, l] of the dropoff node when tighter than the full day, else None |
| trip.passenger_count | ORIGINAL_PUBLIC_DATA | load q of the pickup node |
| trip.dwell_time_minutes | DERIVED |
  pickup service duration d (the dropoff service duration has no V1 field and is dropped) |
| trip.max_ride_minutes | ORIGINAL_PUBLIC_DATA | L from the header, on every trip |
| trip.wheelchair_passenger_count, required_vehicle_type,
  required_driver_qualifications | SYNTHETIC |
  seeded enrichment (`Enrichment`), never from the instance |
| trip.appointment_time, return_trip_id | not mapped | None |
| vehicle.seat_capacity | ORIGINAL_PUBLIC_DATA | Q |
| vehicle.vehicle_type, wheelchair_capacity, driver qualifications | SYNTHETIC | seeded enrichment;
  accessible vehicles serve both trip types (WHEELCHAIR_SERVES_BOTH) |
| driver.shift / vehicle.availability_window | DERIVED |
  the whole day [0, 1440]; the route-duration limit T has no V1 equivalent and is NOT enforced |
| pairing.start_location / end_location | ORIGINAL_PUBLIC_DATA / DERIVED |
  the depot node; end_location = depot |
| travel.duration_seconds | DERIVED | Euclidean km * 60 s, rounded; distance_meters = km * 1000 |

Deliberate mismatch, stated once: DARP allows several requests on board at once (capacity Q >
1 with pooling). V1 serves one trip at a time per pairing, so V1 coverage on these instances is
structurally far below the DARP optimum of 100%. The benchmark is used for robustness (validity,
determinism, runtime, explainability on real instance shapes), never as a solution-quality
comparison.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

from dispatch_api.models import DriverQualification, Trip

from ..builders import (
    AMBULATORY,
    WHEELCHAIR,
    WHEELCHAIR_SERVES_BOTH,
    Fleet,
    Plane,
    at,
    request,
    trip,
    window,
)
from ..provenance import ALL_FIELDS, FieldOrigin, Provenance
from ..scenario import Category, Expectation, Scenario

DATA_DIR = Path(__file__).resolve().parent / "data" / "cordeau"
KM_PER_MINUTE = 1.0
METERS_PER_SECOND = KM_PER_MINUTE * 1000.0 / 60.0
FULL_DAY_MINUTES = 1440


@dataclass(frozen=True)
class Node:
    node_id: int
    x_km: float
    y_km: float
    service_minutes: int
    load: int
    window_start_minute: int
    window_end_minute: int


@dataclass(frozen=True)
class CordeauInstance:
    name: str
    vehicles: int
    requests: int
    route_duration_minutes: int
    capacity: int
    max_ride_minutes: int
    depot: Node
    pickups: list[Node]
    dropoffs: list[Node]
    sha256: str


def parse(text: str, name: str) -> CordeauInstance:
    lines = [line.split() for line in text.strip().splitlines() if line.strip()]
    header = lines[0]
    vehicles, _second, route_duration, capacity, max_ride = (int(float(v)) for v in header[:5])
    nodes = [
        Node(
            node_id=int(cols[0]),
            x_km=float(cols[1]),
            y_km=float(cols[2]),
            service_minutes=int(float(cols[3])),
            load=int(float(cols[4])),
            window_start_minute=int(float(cols[5])),
            window_end_minute=int(float(cols[6])),
        )
        for cols in lines[1:]
    ]
    depot = nodes[0]
    body = [n for n in nodes[1:] if n.load != 0]  # a trailing return-depot row has load 0
    if len(body) % 2:
        raise ValueError(f"{name}: odd number of request nodes ({len(body)})")
    n = len(body) // 2
    pickups, dropoffs = body[:n], body[n:]
    for i, (p, d) in enumerate(zip(pickups, dropoffs, strict=True)):
        if p.load <= 0 or d.load >= 0 or p.load != -d.load:
            raise ValueError(f"{name}: request {i + 1} loads do not pair ({p.load}, {d.load})")
    return CordeauInstance(
        name=name,
        vehicles=vehicles,
        requests=n,
        route_duration_minutes=route_duration,
        capacity=capacity,
        max_ride_minutes=max_ride,
        depot=depot,
        pickups=pickups,
        dropoffs=dropoffs,
        sha256=hashlib.sha256(text.encode()).hexdigest(),
    )


def load(name: str, data_dir: Path = DATA_DIR) -> CordeauInstance:
    path = data_dir / name
    return parse(path.read_text(), name)


@dataclass(frozen=True)
class Enrichment:
    """Seeded SYNTHETIC attributes the instances lack. `seed` is recorded in the provenance."""

    seed: int = 20260401
    wheelchair_request_share: float = 0.15
    accessible_vehicle_share: float = 0.5
    unqualified_driver_share: float = 0.0
    """Share of accessible vehicles whose driver lacks wheelchair_service (a deliberately
    hostile fleet: the vehicle can carry the chair, the driver may not serve it)."""


def to_scenario(
    instance: CordeauInstance,
    *,
    enrichment: Enrichment | None = None,
    max_requests: int | None = None,
) -> Scenario:
    enrichment = enrichment or Enrichment()
    rng = Random(f"cordeau:{instance.name}:{enrichment.seed}")
    plane = Plane()
    depot = plane.loc(instance.depot.x_km, instance.depot.y_km, f"{instance.name} depot")

    fleet = Fleet()
    for k in range(instance.vehicles):
        accessible = rng.random() < enrichment.accessible_vehicle_share
        unqualified = accessible and rng.random() < enrichment.unqualified_driver_share
        fleet.add(
            f"{instance.name}-k{k}",
            depot,
            end=depot,
            vehicle_type=WHEELCHAIR if accessible else AMBULATORY,
            seats=instance.capacity,
            wheelchair_capacity=(1 if instance.capacity <= 3 else 2) if accessible else 0,
            availability=window(at(0), at(24)),
            shift=window(at(0), at(24)),
            qualifications=frozenset()
            if unqualified or not accessible
            else frozenset({DriverQualification.WHEELCHAIR_SERVICE}),
            vehicle_types=frozenset({WHEELCHAIR, AMBULATORY})
            if accessible
            else frozenset({AMBULATORY}),
        )

    trips: list[Trip] = []
    count = instance.requests if max_requests is None else min(max_requests, instance.requests)
    for i in range(count):
        p, d = instance.pickups[i], instance.dropoffs[i]
        pickup = plane.loc(p.x_km, p.y_km, f"{instance.name} n{p.node_id}")
        dropoff = plane.loc(d.x_km, d.y_km, f"{instance.name} n{d.node_id}")
        dropoff_tight = d.window_end_minute - d.window_start_minute < FULL_DAY_MINUTES
        wheelchair = rng.random() < enrichment.wheelchair_request_share
        trips.append(
            trip(
                f"{instance.name}-r{i + 1}",
                pickup,
                dropoff,
                window(_at(p.window_start_minute), _at(p.window_end_minute)),
                passengers=p.load,
                wheelchair=min(p.load, 1) if wheelchair else 0,
                vehicle_type=WHEELCHAIR if wheelchair else AMBULATORY,
                dropoff_window=(
                    window(_at(d.window_start_minute), _at(d.window_end_minute))
                    if dropoff_tight
                    else None
                ),
                max_ride_minutes=instance.max_ride_minutes,
                dwell_minutes=p.service_minutes or None,
            )
        )

    fields = dict.fromkeys(ALL_FIELDS, FieldOrigin.DERIVED)
    fields.update(
        {
            "trip.pickup_window": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.dropoff_window": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.passenger_count": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.max_ride_minutes": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "trip.wheelchair_passenger_count": FieldOrigin.SYNTHETIC,
            "trip.required_vehicle_type": FieldOrigin.SYNTHETIC,
            "trip.required_driver_qualifications": FieldOrigin.SYNTHETIC,
            "trip.appointment_time": FieldOrigin.DISPATCH_TEST_ONLY,
            "trip.return_trip_id": FieldOrigin.DISPATCH_TEST_ONLY,
            "vehicle.seat_capacity": FieldOrigin.ORIGINAL_PUBLIC_DATA,
            "vehicle.vehicle_type": FieldOrigin.SYNTHETIC,
            "vehicle.wheelchair_capacity": FieldOrigin.SYNTHETIC,
            "driver.qualifications": FieldOrigin.SYNTHETIC,
            "driver.qualified_vehicle_types": FieldOrigin.SYNTHETIC,
            "pairing.start_location": FieldOrigin.ORIGINAL_PUBLIC_DATA,
        }
    )
    family = "branch-and-cut" if instance.name[0] in "ab" else "tabu"
    name = f"cordeau/{instance.name}" + (f"/first-{count}" if count < instance.requests else "")
    return Scenario(
        name=name,
        category=Category.PUBLIC_BENCHMARK,
        purpose=(
            f"Cordeau {family} instance {instance.name}: {instance.vehicles} vehicles, "
            f"{instance.requests} requests, Q={instance.capacity}, L={instance.max_ride_minutes} "
            f"min, T={instance.route_duration_minutes} min (T not enforced in V1)."
        ),
        request=request(trips, fleet, compatibility=WHEELCHAIR_SERVES_BOTH),
        travel_time_provider=plane.provider(meters_per_second=METERS_PER_SECOND),
        provenance=Provenance(
            source=f"Cordeau DARP benchmark {instance.name} ({family})",
            source_url=(
                "http://neumann.hec.ca/chairedistributique/data/darp/"
                + ("branch-and-cut/" if family == "branch-and-cut" else "tabu/")
                + instance.name
            ),
            license="research use; no licence text published; not redistributed here",
            checksum=instance.sha256,
            enrichment_seed=enrichment.seed,
            fields=fields,
            notes=(
                "wheelchair/accessibility/qualification attributes are SYNTHETIC enrichment; "
                "route-duration limit T is not mapped; dropoff service time is dropped; "
                "DARP pooling is not modelled so V1 coverage is structurally below 100%."
            ),
        ),
        challenges=frozenset(
            {
                "HC1",
                "HC2",
                "HC3",
                "HC5",
                "HC6",
                "HC7",
                "HC8",
                "HC9",
                "HC10",
                "HC11",
                "HC12",
                "HC13",
                "SO1",
                "DETERMINISM",
            }
        ),
        expect=Expectation(),
    )


def _at(minute: int) -> datetime:
    return at(0) + timedelta(minutes=minute)
