"""Thin HTTP client wrapper around Google's Compute Route Matrix endpoint.

ALL vendor-specific request/response shapes, field names, and status/condition codes live in
this module, isolated from provider.py's Protocol-facing surface (docs/specs/
travel-provider.md section 4). Never imported outside this package.

Exact Google JSON field names are implemented from documented understanding of the Compute
Route Matrix API, not a live-verified integration -- re-verify against a real sandbox
response before production launch (see docs/specs/travel-provider.md section 2's
verification flag).
"""

from collections.abc import Callable
from dataclasses import dataclass
from time import sleep as real_sleep

import httpx

from dispatch_api.models import Location

_ENDPOINT = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
_FIELD_MASK = "originIndex,destinationIndex,status,condition,duration,distanceMeters"

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 3
_BACKOFF_BASE_SECONDS = 0.5
_MAX_RETRY_AFTER_SECONDS = 10.0
"""Cap on how long a single retry backoff (including a vendor-supplied Retry-After) may wait,
regardless of what the vendor requests -- guarantees the retry loop itself stays bounded, per
the approved timeout/retry modification ("honor Retry-After when reasonable, but never allow
it to exceed the operation's bounded total budget")."""


@dataclass(frozen=True)
class MatrixCell:
    origin_index: int
    destination_index: int
    ok: bool
    duration_seconds: int | None
    distance_meters: int | None
    reason: str | None


class TransientRequestError(Exception):
    """A retryable HTTP-level failure (timeout, connection error, 429, 5xx). Never escapes
    this module's public compute_route_matrix -- raised only after MAX_ATTEMPTS is
    exhausted, and always caught by provider.py."""


class PermanentRequestError(Exception):
    """A non-retryable HTTP-level failure (4xx other than a response body that fails to
    parse -- e.g. bad request, auth failure). Caught by provider.py, never retried."""


class MalformedResponseError(Exception):
    """The HTTP call succeeded but the response body could not be parsed into the expected
    matrix shape. Caught by provider.py and translated into a typed unavailable outcome for
    the affected pair(s) -- never propagated as a raw KeyError/JSONDecodeError/ValueError to
    the scheduling stack."""


class GoogleRoutesClient:
    """Owns exactly one httpx.Client for the lifetime of this instance. `transport` is the
    test seam (an httpx.MockTransport in tests, None -> real network transport in
    production). `sleep_fn` is injected so retry-backoff sleeps are fully testable without a
    real wait."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = real_sleep,
    ) -> None:
        self._api_key = api_key
        self._sleep_fn = sleep_fn
        self._http = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=min(3.0, timeout_seconds)),
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def compute_route_matrix(
        self, origins: list[Location], destinations: list[Location]
    ) -> list[MatrixCell]:
        """One matrix request for `origins` x `destinations` -- the caller (provider.py) is
        responsible for keeping origins*destinations within the vendor's per-request element
        cap; this method does not chunk. Retries transient failures up to MAX_ATTEMPTS times
        with backoff; raises TransientRequestError if every attempt is exhausted,
        PermanentRequestError for a non-retryable HTTP failure, or MalformedResponseError if
        the response cannot be parsed."""
        body = _build_request_body(origins, destinations)
        last_error: Exception | None = None

        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                self._sleep_fn(_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)))

            try:
                response = self._http.post(
                    _ENDPOINT,
                    json=body,
                    headers={
                        "X-Goog-Api-Key": self._api_key,
                        "X-Goog-FieldMask": _FIELD_MASK,
                        "Content-Type": "application/json",
                    },
                )
            except httpx.TimeoutException as exc:
                last_error = TransientRequestError(f"request timed out: {exc}")
                continue
            except httpx.TransportError as exc:
                last_error = TransientRequestError(f"transport error: {exc}")
                continue

            if response.status_code in _RETRYABLE_STATUS_CODES:
                if response.status_code == 429:
                    self._sleep_fn(_retry_after_seconds(response))
                last_error = TransientRequestError(f"retryable status {response.status_code}")
                continue
            if response.status_code >= 400:
                raise PermanentRequestError(f"non-retryable status {response.status_code}")

            try:
                return _parse_response(response.json(), len(origins), len(destinations))
            except (ValueError, KeyError, TypeError) as exc:
                raise MalformedResponseError(f"could not parse response: {exc}") from exc

        assert last_error is not None
        raise last_error


def _retry_after_seconds(response: httpx.Response) -> float:
    header = response.headers.get("Retry-After")
    if header is None:
        return _BACKOFF_BASE_SECONDS
    try:
        return min(float(header), _MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        return _BACKOFF_BASE_SECONDS


def _build_request_body(origins: list[Location], destinations: list[Location]) -> dict[str, object]:
    def waypoint(location: Location) -> dict[str, object]:
        return {
            "waypoint": {
                "location": {
                    "latLng": {"latitude": location.latitude, "longitude": location.longitude}
                }
            }
        }

    return {
        "origins": [waypoint(loc) for loc in origins],
        "destinations": [waypoint(loc) for loc in destinations],
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_UNAWARE",
    }


def _parse_response(data: object, num_origins: int, num_destinations: int) -> list[MatrixCell]:
    if not isinstance(data, list):
        raise ValueError(f"expected a JSON array, got {type(data).__name__}")

    cells: list[MatrixCell] = []
    for raw_element in data:
        if not isinstance(raw_element, dict):
            raise ValueError("matrix element is not an object")

        origin_index = raw_element["originIndex"]
        destination_index = raw_element["destinationIndex"]
        if not isinstance(origin_index, int) or not isinstance(destination_index, int):
            raise ValueError("matrix element index is not an integer")
        if not (0 <= origin_index < num_origins) or not (0 <= destination_index < num_destinations):
            raise ValueError("matrix element index out of range")

        condition = raw_element.get("condition")
        status = raw_element.get("status") or {}
        if not isinstance(status, dict):
            raise ValueError("matrix element status is not an object")
        ok = condition == "ROUTE_EXISTS" and not status.get("code")

        if ok:
            duration_seconds = _parse_duration_seconds(raw_element["duration"])
            distance_meters = raw_element["distanceMeters"]
            if not isinstance(distance_meters, int):
                raise ValueError("distanceMeters is not an integer")
            cells.append(
                MatrixCell(
                    origin_index, destination_index, True, duration_seconds, distance_meters, None
                )
            )
        else:
            reason = status.get("message") or condition or "route not found"
            cells.append(
                MatrixCell(origin_index, destination_index, False, None, None, str(reason))
            )

    return cells


def _parse_duration_seconds(duration: object) -> int:
    if not isinstance(duration, str) or not duration.endswith("s"):
        raise ValueError(f"unexpected duration format: {duration!r}")
    return int(float(duration[:-1]))
