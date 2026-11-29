"""Matrix-backed travel-time provider for the public demo.

Durations and distances were recorded once from a self-hosted OSRM router (car profile, no
traffic) over an OpenStreetMap extract and are replayed from a matrix keyed by stop id. The
provider implements the engine's existing `TravelTimeProvider` contract and the additive
`describe()` capability, so every demo proposal can state truthfully where its travel times came
from. It is deliberately independent of `dispatch_api.production_travel` (Google Routes) and of
the replay-only `SnapshotTravelTimeProvider`.

Pure Python with no third-party imports: this module also runs inside Pyodide in the browser.
"""

import json
from dataclasses import dataclass

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelProviderIdentity, TravelTimeUnavailableError

MATRIX_SCHEMA = "dispatch-demo-matrix/v1"


@dataclass(frozen=True)
class Stop:
    """One synthetic place in the demo city. `lat`/`lng` are the router-snapped coordinates."""

    stop_id: str
    kind: str  # "home" | "facility" | "depot"
    label: str
    area: str
    lat: float
    lng: float

    @property
    def location(self) -> Location:
        return Location(latitude=self.lat, longitude=self.lng, label=self.stop_id)


@dataclass(frozen=True)
class TravelMatrix:
    """Square duration/distance matrix over `stop_ids`, as recorded from the router.

    `durations[i][j]` is whole seconds from stop i to stop j; `None` means the router reported
    no route, which the provider surfaces as `TravelTimeUnavailableError`, never as a guess.
    """

    stop_ids: tuple[str, ...]
    durations: tuple[tuple[int | None, ...], ...]
    distances: tuple[tuple[int | None, ...], ...]
    identity: TravelProviderIdentity
    source: dict[str, str]

    def index(self) -> dict[str, int]:
        return {stop_id: i for i, stop_id in enumerate(self.stop_ids)}

    def to_json(self) -> str:
        payload = {
            "schema": MATRIX_SCHEMA,
            "identity": {
                "provider_name": self.identity.provider_name,
                "provider_version": self.identity.provider_version,
                "routing_mode": self.identity.routing_mode,
            },
            "source": self.source,
            "stop_ids": list(self.stop_ids),
            "durations": [list(row) for row in self.durations],
            "distances": [list(row) for row in self.distances],
        }
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "TravelMatrix":
        payload = json.loads(text)
        if payload.get("schema") != MATRIX_SCHEMA:
            raise ValueError(f"unsupported matrix schema {payload.get('schema')!r}")
        identity = payload["identity"]
        return cls(
            stop_ids=tuple(payload["stop_ids"]),
            durations=tuple(tuple(row) for row in payload["durations"]),
            distances=tuple(tuple(row) for row in payload["distances"]),
            identity=TravelProviderIdentity(
                provider_name=identity["provider_name"],
                provider_version=identity["provider_version"],
                routing_mode=identity["routing_mode"],
            ),
            source=dict(payload["source"]),
        )

    def subset(self, stop_ids: list[str]) -> "TravelMatrix":
        """The same recorded values restricted to `stop_ids` (for the in-browser challenge)."""
        idx = self.index()
        rows = [idx[s] for s in stop_ids]
        return TravelMatrix(
            stop_ids=tuple(stop_ids),
            durations=tuple(tuple(self.durations[i][j] for j in rows) for i in rows),
            distances=tuple(tuple(self.distances[i][j] for j in rows) for i in rows),
            identity=self.identity,
            source=self.source,
        )


class MatrixTravelTimeProvider:
    """Structurally satisfies `TravelTimeProvider` and `DescribedTravelTimeProvider`.

    Locations are resolved to stops by exact coordinates; a location that is not a recorded stop
    is unavailable (the demo only ever builds requests from recorded stops).
    """

    def __init__(self, matrix: TravelMatrix, stops: list[Stop]) -> None:
        self._matrix = matrix
        self._index = matrix.index()
        self._stop_by_coord: dict[tuple[float, float], str] = {
            (stop.lat, stop.lng): stop.stop_id for stop in stops
        }
        self.lookups = 0

    def describe(self) -> TravelProviderIdentity:
        return self._matrix.identity

    def stop_id_for(self, location: Location) -> str | None:
        return self._stop_by_coord.get((location.latitude, location.longitude))

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.lookups += 1
        origin_id = self.stop_id_for(origin)
        destination_id = self.stop_id_for(destination)
        if origin_id is None or destination_id is None:
            raise TravelTimeUnavailableError(origin, destination, "location is not a demo stop")
        i = self._index.get(origin_id)
        j = self._index.get(destination_id)
        if i is None or j is None:
            raise TravelTimeUnavailableError(origin, destination, "stop missing from matrix")
        duration = self._matrix.durations[i][j]
        distance = self._matrix.distances[i][j]
        if duration is None or distance is None:
            raise TravelTimeUnavailableError(origin, destination, "router reported no route")
        return TravelEstimate(duration_seconds=duration, distance_meters=distance)
