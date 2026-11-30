"""Minimal client for a self-hosted OSRM router, used only by the offline build.

Never called by the live demo API or the website: the build records the router's answers into
`demo_site/data/` once, and everything downstream replays those files. Standard library only.
"""

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class OsrmClient:
    base_url: str  # e.g. http://127.0.0.1:5055
    profile: str = "driving"
    timeout_seconds: float = 30.0

    def _get(self, service: str, coordinates: str, params: dict[str, str]) -> dict[str, object]:
        query = urllib.parse.urlencode(params)
        url = f"{self.base_url}/{service}/v1/{self.profile}/{coordinates}?{query}"
        with urllib.request.urlopen(url, timeout=self.timeout_seconds) as response:  # noqa: S310
            payload: dict[str, object] = json.loads(response.read())
        if payload.get("code") != "Ok":
            raise RuntimeError(
                f"OSRM {service} failed: {payload.get('code')} {payload.get('message')}"
            )
        return payload

    def nearest(self, lat: float, lng: float) -> tuple[float, float, str]:
        """Snap a point to the routable network. Returns (lat, lng, street name)."""
        payload = self._get("nearest", f"{lng:.6f},{lat:.6f}", {"number": "1"})
        waypoints = payload["waypoints"]
        assert isinstance(waypoints, list)
        first = waypoints[0]
        snapped_lng, snapped_lat = first["location"]
        return round(snapped_lat, 6), round(snapped_lng, 6), str(first.get("name") or "")

    def table(
        self, points: list[tuple[float, float]]
    ) -> tuple[list[list[float | None]], list[list[float | None]]]:
        """Full N x N durations (s) and distances (m) in one request."""
        coordinates = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
        payload = self._get("table", coordinates, {"annotations": "duration,distance"})
        durations = payload["durations"]
        distances = payload["distances"]
        assert isinstance(durations, list) and isinstance(distances, list)
        return durations, distances

    def route_geometry(self, a: tuple[float, float], b: tuple[float, float]) -> str:
        """Encoded polyline (precision 5) of the fastest route from a to b, simplified by OSRM."""
        coordinates = f"{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}"
        payload = self._get(
            "route",
            coordinates,
            {"overview": "simplified", "geometries": "polyline", "steps": "false"},
        )
        routes = payload["routes"]
        assert isinstance(routes, list)
        return str(routes[0]["geometry"])
