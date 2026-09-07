"""Tests for the production Google Routes travel-time provider
(dispatch_api.production_travel).

Fully mocked HTTP transport -- no live network calls in default CI (docs/specs/
travel-provider.md section 12/N). See test_production_travel_live.py for the opt-in
live-provider smoke test.
"""

import json
import random
from collections.abc import Callable

import httpx
import pytest

from dispatch_api.models import Location
from dispatch_api.production_travel.cache import cache_key
from dispatch_api.production_travel.client import MAX_ATTEMPTS
from dispatch_api.production_travel.config import (
    API_KEY_ENV_VAR,
    GoogleRoutesConfig,
    MissingApiKeyError,
    load_config,
)
from dispatch_api.production_travel.provider import GoogleRoutesTravelTimeProvider
from dispatch_api.travel import TravelTimeUnavailableError

_ORIGIN = Location(latitude=43.65, longitude=-79.38, label="origin")
_DESTINATION = Location(latitude=43.66, longitude=-79.39, label="destination")


class _FakeClock:
    """Deterministic, injectable clock/sleep pair -- tests never wait in real time."""

    def __init__(self, start: float = 0.0) -> None:
        self.time = start

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.time += seconds


def _config(**overrides: object) -> GoogleRoutesConfig:
    defaults: dict[str, object] = {
        "api_key": "test-key",
        "timeout_seconds": 10.0,
        "cache_ttl_seconds": 86400.0,
        "negative_cache_ttl_seconds": 300.0,
        "max_operation_seconds": 120.0,
    }
    defaults.update(overrides)
    return GoogleRoutesConfig(**defaults)  # type: ignore[arg-type]


def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    clock: _FakeClock | None = None,
    rate_limit_elements_per_minute: int = 3000,
    **config_overrides: object,
) -> GoogleRoutesTravelTimeProvider:
    clock = clock or _FakeClock()
    return GoogleRoutesTravelTimeProvider(
        _config(**config_overrides),
        transport=httpx.MockTransport(handler),
        sleep_fn=clock.sleep,
        now_fn=clock.now,
        rate_limit_elements_per_minute=rate_limit_elements_per_minute,
    )


def _ok_element(
    origin_index: int = 0,
    destination_index: int = 0,
    duration_seconds: int = 100,
    distance_meters: int = 1200,
) -> dict[str, object]:
    return {
        "originIndex": origin_index,
        "destinationIndex": destination_index,
        "status": {},
        "condition": "ROUTE_EXISTS",
        "duration": f"{duration_seconds}s",
        "distanceMeters": distance_meters,
    }


def _not_found_element(origin_index: int = 0, destination_index: int = 0) -> dict[str, object]:
    return {
        "originIndex": origin_index,
        "destinationIndex": destination_index,
        "status": {},
        "condition": "ROUTE_NOT_FOUND",
    }


def _counting_handler(
    responses: list[httpx.Response],
) -> tuple[Callable[[httpx.Request], httpx.Response], list[httpx.Request]]:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        index = min(len(calls) - 1, len(responses) - 1)
        return responses[index]

    return handler, calls


# --- Happy path, provenance, caching ----------------------------------------


def test_happy_path_returns_travel_estimate() -> None:
    handler, calls = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    estimate = provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert estimate.duration_seconds == 100
    assert estimate.distance_meters == 1200
    assert len(calls) == 1


def test_cache_hit_avoids_a_second_network_call() -> None:
    handler, calls = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    first = provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    second = provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert first == second
    assert len(calls) == 1


def test_cache_expiry_triggers_a_fresh_network_call() -> None:
    handler, calls = _counting_handler(
        [httpx.Response(200, json=[_ok_element()]), httpx.Response(200, json=[_ok_element()])]
    )
    clock = _FakeClock()
    provider = _provider(handler, clock=clock, cache_ttl_seconds=10.0)

    provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    clock.time += 11.0
    provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert len(calls) == 2


def test_negative_caching_avoids_repeated_lookups_for_an_unavailable_pair() -> None:
    handler, calls = _counting_handler([httpx.Response(200, json=[_not_found_element()])])
    provider = _provider(handler)

    for _ in range(3):
        with pytest.raises(TravelTimeUnavailableError):
            provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert len(calls) == 1


def test_provenance_cache_hit_and_miss_return_identical_public_value() -> None:
    """A cache hit and a cache miss must return an identical TravelEstimate -- the cache
    never changes what the caller sees, only how the value was obtained (no public
    hit/miss field exists on TravelEstimate itself, per decision D1)."""
    handler, _ = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    miss_result = provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    hit_result = provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert miss_result == hit_result


# --- Timeout, retry, rate limit ----------------------------------------------


def test_timeout_raises_travel_time_unavailable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated timeout", request=request)

    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    assert "timed out" in exc_info.value.reason


def test_transient_failure_is_retried_then_succeeds() -> None:
    handler, calls = _counting_handler(
        [
            httpx.Response(500),
            httpx.Response(502),
            httpx.Response(200, json=[_ok_element()]),
        ]
    )
    provider = _provider(handler)

    estimate = provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert estimate.duration_seconds == 100
    assert len(calls) == 3


def test_permanent_client_error_is_never_retried() -> None:
    handler, calls = _counting_handler([httpx.Response(400, json={"error": "bad request"})])
    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert len(calls) == 1


def test_retry_budget_is_bounded_at_max_attempts() -> None:
    handler, calls = _counting_handler([httpx.Response(500)])
    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert len(calls) == MAX_ATTEMPTS


def test_rate_limit_exhausted_yields_typed_unavailable_error_not_infinite_loop() -> None:
    handler, calls = _counting_handler([httpx.Response(429, headers={"Retry-After": "1"})])
    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)

    assert len(calls) == MAX_ATTEMPTS


# --- Unavailable route, malformed response, partial matrix, missing cell ----


def test_unavailable_route_detected() -> None:
    handler, _ = _counting_handler([httpx.Response(200, json=[_not_found_element()])])
    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)


_BAD_DURATION_ELEMENT = (
    '[{"originIndex": 0, "destinationIndex": 0, "status": {}, "condition": "ROUTE_EXISTS", '
    '"duration": "not-a-duration", "distanceMeters": 100}]'
)
_OUT_OF_RANGE_INDEX_ELEMENT = (
    '[{"originIndex": 99, "destinationIndex": 0, "status": {}, "condition": "ROUTE_EXISTS", '
    '"duration": "1s", "distanceMeters": 1}]'
)


@pytest.mark.parametrize(
    "body",
    [
        "not json at all",
        "{}",  # valid JSON but not a list
        '[{"originIndex": 0}]',  # missing required fields
        _BAD_DURATION_ELEMENT,
        _OUT_OF_RANGE_INDEX_ELEMENT,
    ],
)
def test_malformed_response_never_propagates_raw_to_the_scheduling_stack(body: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    provider = _provider(handler)

    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    assert "malformed response" in exc_info.value.reason


def test_partial_matrix_response_maps_each_cell_to_its_own_pair() -> None:
    destination_2 = Location(latitude=43.70, longitude=-79.42, label="destination-2")
    elements = [
        _ok_element(destination_index=0, duration_seconds=50, distance_meters=500),
        _not_found_element(destination_index=1),
    ]
    handler, calls = _counting_handler([httpx.Response(200, json=elements)])
    provider = _provider(handler)
    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, destination_2)])

    assert len(calls) == 1
    good = provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    assert good.duration_seconds == 50
    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(_ORIGIN, destination_2)


def test_missing_matrix_cell_treated_as_unavailable_not_silently_skipped() -> None:
    destination_2 = Location(latitude=43.70, longitude=-79.42, label="destination-2")
    # Only one element returned for a 1x2 request -- destination_2's cell is missing.
    handler, _ = _counting_handler([httpx.Response(200, json=[_ok_element(destination_index=0)])])
    provider = _provider(handler)

    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, destination_2)])

    provider.get_travel_estimate(_ORIGIN, _DESTINATION)  # does not raise
    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        provider.get_travel_estimate(_ORIGIN, destination_2)
    assert "missing matrix cell" in exc_info.value.reason


# --- Batching / chunking ------------------------------------------------------


def test_prefetch_chunks_a_shared_origin_to_the_element_cap() -> None:
    destinations = [Location(latitude=43.0 + i * 0.001, longitude=-79.0) for i in range(1300)]
    call_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read()
        import json as _json

        payload = _json.loads(body)
        size = len(payload["destinations"])
        call_sizes.append(size)
        elements = [_ok_element(destination_index=i) for i in range(size)]
        return httpx.Response(200, json=elements)

    provider = _provider(handler)
    provider.prefetch([(_ORIGIN, destination) for destination in destinations])

    assert call_sizes == [625, 625, 50]
    for destination in destinations:
        provider.get_travel_estimate(_ORIGIN, destination)  # all warm, no error


def test_prefetch_warms_cache_so_get_travel_estimate_makes_no_extra_calls() -> None:
    handler, calls = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    provider.prefetch([(_ORIGIN, _DESTINATION)])
    assert len(calls) == 1

    provider.get_travel_estimate(_ORIGIN, _DESTINATION)
    assert len(calls) == 1


def test_prefetch_deduplicates_repeated_pairs() -> None:
    handler, calls = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, _DESTINATION), (_ORIGIN, _DESTINATION)])

    assert len(calls) == 1


def test_prefetch_groups_pairs_by_different_origins_independently() -> None:
    origin_2 = Location(latitude=44.0, longitude=-80.0, label="origin-2")
    handler, calls = _counting_handler([httpx.Response(200, json=[_ok_element()])])
    provider = _provider(handler)

    provider.prefetch([(_ORIGIN, _DESTINATION), (origin_2, _DESTINATION)])

    assert len(calls) == 2


def test_prefetch_request_sequence_is_independent_of_pair_iteration_order() -> None:
    """Regression for the cross-process variance recorded in docs/PILOT_READINESS.md ("Live
    Google Routes attempt (2026-09-01)"): the optimizer hands prefetch() a set of Location
    pairs, and Location's hash covers its str label, so set iteration order -- and therefore
    which pairs shared one matrix request -- changed with each process's hash seed. Two
    fresh-process runs of the same pilot input returned 17/6 and 18/5. The sequence of matrix
    requests must be a function of the pair set alone, never of arrival order."""
    origins = [
        Location(latitude=43.60 + i * 0.01, longitude=-79.40, label=f"origin-{i}") for i in range(3)
    ]
    destinations = [
        Location(latitude=43.70, longitude=-79.30 + j * 0.01, label=None if j == 0 else f"dest-{j}")
        for j in range(4)
    ]
    pairs = [(origin, destination) for origin in origins for destination in destinations]

    # One matrix request, reduced to the coordinates it asked for, in the order it asked.
    Request = tuple[tuple[float, float], tuple[tuple[float, float], ...]]

    def lat_lng(waypoint: object) -> tuple[float, float]:
        assert isinstance(waypoint, dict)
        point = waypoint["waypoint"]["location"]["latLng"]
        return (float(point["latitude"]), float(point["longitude"]))

    def run(ordered_pairs: list[tuple[Location, Location]]) -> list[Request]:
        requests: list[Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.read())
            assert isinstance(payload, dict)
            requested_origins = payload["origins"]
            requested_destinations = payload["destinations"]
            assert isinstance(requested_origins, list)
            assert isinstance(requested_destinations, list)
            requests.append(
                (
                    lat_lng(requested_origins[0]),
                    tuple(lat_lng(waypoint) for waypoint in requested_destinations),
                )
            )
            size = len(requested_destinations)
            return httpx.Response(200, json=[_ok_element(destination_index=i) for i in range(size)])

        provider = _provider(handler)
        provider.prefetch(ordered_pairs)
        return requests

    forward = run(list(pairs))
    backward = run(list(reversed(pairs)))
    shuffled = run(random.Random(7).sample(pairs, len(pairs)))

    assert forward == backward == shuffled
    assert len(forward) == len(origins)

    # The order is the pairs' own coordinates, ascending -- not whatever a hash seed produced.
    assert [origin for origin, _ in forward] == sorted(origin for origin, _ in forward)
    for _, requested_destinations in forward:
        assert list(requested_destinations) == sorted(requested_destinations)


# --- Rate-limit pacing and bounded operation budget --------------------------


def test_rate_limiter_paces_chunks_via_injected_sleep() -> None:
    destinations = [Location(latitude=43.0 + i * 0.001, longitude=-79.0) for i in range(20)]
    handler, calls = _counting_handler(
        [httpx.Response(200, json=[_ok_element(destination_index=i) for i in range(10)])]
    )
    clock = _FakeClock()
    provider = _provider(handler, clock=clock, rate_limit_elements_per_minute=10)

    provider.prefetch([(_ORIGIN, destination) for destination in destinations[:10]])
    assert clock.time == 0.0  # first 10 elements fit the window, no sleep needed

    provider.prefetch([(_ORIGIN, destination) for destination in destinations[10:20]])
    assert clock.time > 0.0  # the second 10 elements exceeded the window, forcing a sleep
    assert len(calls) == 2


def test_prefetch_respects_bounded_overall_operation_budget() -> None:
    """A prefetch() call whose transport always fails must not hang or exceed the
    configured max_operation_seconds -- every chunk it could not attempt in time gets
    negatively cached with an explicit reason instead."""
    destinations = [Location(latitude=43.0 + i * 0.001, longitude=-79.0) for i in range(1300)]

    def always_fails(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    clock = _FakeClock()
    provider = _provider(always_fails, clock=clock, max_operation_seconds=1.0)

    provider.prefetch([(_ORIGIN, destination) for destination in destinations])

    # The first chunk's own bounded retry backoff already exceeds the 1s budget, so later
    # chunks must be skipped and marked unavailable without ever reaching the network again.
    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        provider.get_travel_estimate(_ORIGIN, destinations[-1])
    assert exc_info.value.reason in (
        "prefetch budget exceeded",
        "transient failure: retryable status 500",
    )


# --- Deterministic cache keys (module-level, since ROUTING_MODE/PROVIDER_VERSION are fixed
# constants on the public provider) -------------------------------------------------------


def test_cache_key_ignores_location_label() -> None:
    labelled = Location(latitude=43.65, longitude=-79.38, label="some label")
    unlabelled = Location(latitude=43.65, longitude=-79.38, label=None)

    assert cache_key(labelled, _DESTINATION, "mode", "v1") == cache_key(
        unlabelled, _DESTINATION, "mode", "v1"
    )


def test_cache_key_distinguishes_routing_mode_and_provider_version() -> None:
    base = cache_key(_ORIGIN, _DESTINATION, "TRAFFIC_UNAWARE", "google-routes-v1")
    different_mode = cache_key(_ORIGIN, _DESTINATION, "TRAFFIC_AWARE", "google-routes-v1")
    different_version = cache_key(_ORIGIN, _DESTINATION, "TRAFFIC_UNAWARE", "google-routes-v2")

    assert base != different_mode
    assert base != different_version


# --- Config -------------------------------------------------------------------


def test_missing_api_key_fails_loudly_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(API_KEY_ENV_VAR, raising=False)

    with pytest.raises(MissingApiKeyError):
        load_config()


def test_config_defaults_used_when_only_api_key_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(API_KEY_ENV_VAR, "test-key")
    for env_var in (
        "DISPATCH_TRAVEL_PROVIDER_TIMEOUT_SECONDS",
        "DISPATCH_TRAVEL_PROVIDER_CACHE_TTL_SECONDS",
        "DISPATCH_TRAVEL_PROVIDER_NEGATIVE_CACHE_TTL_SECONDS",
        "DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS",
    ):
        monkeypatch.delenv(env_var, raising=False)

    config = load_config()

    assert config.api_key == "test-key"
    assert config.timeout_seconds == 10.0
    assert config.cache_ttl_seconds == 86400.0
    assert config.negative_cache_ttl_seconds == 300.0
    assert config.max_operation_seconds == 120.0


def test_no_construction_attempts_a_network_call_before_first_use() -> None:
    """Constructing the provider must never itself issue a network call -- confirmed by
    using a transport that raises for any request and asserting construction alone does not
    trigger it."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no network call should happen at construction time")

    _provider(handler)  # must not raise


# --- Proto3 zero-value omission (identity routes) -----------------------------


_IDENTITY_ELEMENT_OMITTING_DISTANCE = {
    "originIndex": 0,
    "destinationIndex": 0,
    "status": {},
    "duration": "0s",
    "condition": "ROUTE_EXISTS",
}
"""The exact element shape a real Compute Route Matrix response returns for an identity route
(origin == destination), captured live on 2026-09-01. Google serialises proto3 JSON, which omits
scalar fields holding their default value, so `distanceMeters` is absent rather than `0`."""


def test_identity_route_omitting_distance_meters_parses_as_zero() -> None:
    """A ROUTE_EXISTS element with distanceMeters omitted is a valid zero-distance route, not a
    malformed response. Regression for the live-provider defect found during pilot verification:
    the previous parser raised KeyError -> MalformedResponseError here, which negative-cached the
    pair and silently dropped every round trip whose return leg started at the outbound dropoff."""
    handler, _ = _counting_handler(
        [httpx.Response(200, json=[_IDENTITY_ELEMENT_OMITTING_DISTANCE])]
    )
    provider = _provider(handler)

    estimate = provider.get_travel_estimate(_ORIGIN, _ORIGIN)

    assert estimate.duration_seconds == 0
    assert estimate.distance_meters == 0


def test_identity_route_zero_distance_is_the_proto3_default_not_a_fabricated_value() -> None:
    """The zero is the semantically correct proto3 default for an omitted scalar -- nothing else
    is defaulted. An explicit distanceMeters is still honoured verbatim, and a present-but-wrong
    type is still malformed."""
    explicit = dict(_IDENTITY_ELEMENT_OMITTING_DISTANCE, distanceMeters=7)
    handler, _ = _counting_handler([httpx.Response(200, json=[explicit])])
    assert _provider(handler).get_travel_estimate(_ORIGIN, _ORIGIN).distance_meters == 7

    wrong_type = dict(_IDENTITY_ELEMENT_OMITTING_DISTANCE, distanceMeters="120")
    handler, _ = _counting_handler([httpx.Response(200, json=[wrong_type])])
    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        _provider(handler).get_travel_estimate(_ORIGIN, _ORIGIN)
    assert "malformed response" in exc_info.value.reason


def test_omitted_duration_is_still_malformed_only_distance_meters_defaults() -> None:
    """`duration` is not subject to the same defaulting -- an absent duration remains malformed,
    so the fix cannot be read as 'treat any missing field as zero'."""
    no_duration = {
        "originIndex": 0,
        "destinationIndex": 0,
        "status": {},
        "condition": "ROUTE_EXISTS",
    }
    handler, _ = _counting_handler([httpx.Response(200, json=[no_duration])])

    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        _provider(handler).get_travel_estimate(_ORIGIN, _ORIGIN)
    assert "malformed response" in exc_info.value.reason


# --- Element-level failure containment ----------------------------------------


def test_one_malformed_element_does_not_poison_sibling_valid_elements() -> None:
    """A parse failure on one element must not invalidate pairs the vendor answered correctly in
    the same response. Regression for the chunk-wide negative-cache poisoning found during pilot
    verification, where one unparseable cell cost up to MAX_ELEMENTS_PER_REQUEST valid arcs."""
    destination_2 = Location(latitude=43.70, longitude=-79.42, label="destination-2")
    destination_3 = Location(latitude=43.71, longitude=-79.43, label="destination-3")
    elements = [
        _ok_element(destination_index=0, duration_seconds=50, distance_meters=500),
        # Identity is intact; only this element's own payload is unparseable.
        {
            "originIndex": 0,
            "destinationIndex": 1,
            "status": {},
            "condition": "ROUTE_EXISTS",
            "duration": "not-a-duration",
            "distanceMeters": 100,
        },
        _ok_element(destination_index=2, duration_seconds=70, distance_meters=700),
    ]
    handler, calls = _counting_handler([httpx.Response(200, json=elements)])
    provider = _provider(handler)

    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, destination_2), (_ORIGIN, destination_3)])
    assert len(calls) == 1

    # Both valid siblings survive, with their real values, and need no extra network call.
    assert provider.get_travel_estimate(_ORIGIN, _DESTINATION).duration_seconds == 50
    assert provider.get_travel_estimate(_ORIGIN, destination_3).duration_seconds == 70
    assert len(calls) == 1

    # The one bad element stays unavailable, per existing negative-cache policy.
    with pytest.raises(TravelTimeUnavailableError) as exc_info:
        provider.get_travel_estimate(_ORIGIN, destination_2)
    assert "malformed response" in exc_info.value.reason


def test_unassociable_response_still_fails_the_whole_request() -> None:
    """When an element cannot be tied to a specific pair, the response says nothing trustworthy
    about ANY pair, so request-level failure remains correct and deliberately broad."""
    destination_2 = Location(latitude=43.70, longitude=-79.42, label="destination-2")
    # originIndex out of range -- this element cannot be associated with any requested pair.
    elements = [
        _ok_element(destination_index=0),
        {
            "originIndex": 99,
            "destinationIndex": 0,
            "status": {},
            "condition": "ROUTE_EXISTS",
            "duration": "1s",
            "distanceMeters": 1,
        },
    ]
    handler, _ = _counting_handler([httpx.Response(200, json=elements)])
    provider = _provider(handler)
    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, destination_2)])

    for destination in (_DESTINATION, destination_2):
        with pytest.raises(TravelTimeUnavailableError) as exc_info:
            provider.get_travel_estimate(_ORIGIN, destination)
        assert "malformed response" in exc_info.value.reason


def test_whole_request_network_failure_still_marks_every_pair_unavailable() -> None:
    """Transport-level failure returns no element identities at all, so chunk-wide negative
    caching remains the correct behaviour there."""
    destination_2 = Location(latitude=43.70, longitude=-79.42, label="destination-2")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    provider = _provider(handler)
    provider.prefetch([(_ORIGIN, _DESTINATION), (_ORIGIN, destination_2)])

    for destination in (_DESTINATION, destination_2):
        with pytest.raises(TravelTimeUnavailableError) as exc_info:
            provider.get_travel_estimate(_ORIGIN, destination)
        assert "transient failure" in exc_info.value.reason


def test_negative_duration_element_degrades_to_an_unavailable_pair() -> None:
    """A negative duration or distance in a ROUTE_EXISTS element is malformed and must become an
    unavailable pair for that element only, never a negative estimate."""
    from dispatch_api.production_travel.client import _parse_identified_element

    for raw in (
        {"condition": "ROUTE_EXISTS", "status": {}, "duration": "-5s", "distanceMeters": 10},
        {"condition": "ROUTE_EXISTS", "status": {}, "duration": "5s", "distanceMeters": -10},
    ):
        with pytest.raises(ValueError, match="negative"):
            _parse_identified_element(raw, 0, 0)
    ok = _parse_identified_element(
        {"condition": "ROUTE_EXISTS", "status": {}, "duration": "0s"}, 0, 0
    )
    assert ok.ok and ok.duration_seconds == 0 and ok.distance_meters == 0


# --- DescribedTravelTimeProvider (docs/specs/proposal-history.md section 3.2, decision D4) ------


def test_google_provider_describes_itself_from_its_own_constants() -> None:
    from dispatch_api.production_travel.provider import (
        PROVIDER_NAME,
        PROVIDER_VERSION,
        ROUTING_MODE,
    )
    from dispatch_api.travel import DescribedTravelTimeProvider

    provider = _provider(lambda request: httpx.Response(500))
    assert isinstance(provider, DescribedTravelTimeProvider)
    identity = provider.describe()
    assert identity.provider_name == PROVIDER_NAME == "google-routes"
    assert identity.provider_version == PROVIDER_VERSION == "google-routes-v1"
    assert identity.routing_mode == ROUTING_MODE == "TRAFFIC_UNAWARE"
    # describe() is a constant fact, never a network call.
    assert provider.describe() == identity
