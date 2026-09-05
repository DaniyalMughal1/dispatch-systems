"""Selective live Google Routes sampling (opt-in, `-m live_provider`, billable, tiny).

Never a large matrix: a handful of single-element lookups plus one 5-trip day. Targets the
shapes the synthetic providers cannot vouch for: a very short route, a same-location pair, a
long cross-city route, an asymmetric one-way pair, an off-network point, and one small
real-coordinate day through the optimizer and the independent validator. The key is read from
the environment by the provider only; nothing here prints or stores it.

    cd apps/api && uv run pytest tests/corpus/test_live_google_sampling.py -m live_provider -v -s
"""

import os

import pytest

from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import Location
from dispatch_api.optimizer import schedule
from dispatch_api.production_travel.config import API_KEY_ENV_VAR
from dispatch_api.production_travel.provider import GoogleRoutesTravelTimeProvider
from dispatch_api.travel import TravelTimeUnavailableError
from sample_data import load_dataset

pytestmark = pytest.mark.live_provider

UNION = Location(latitude=43.6453, longitude=-79.3806, label="Union Station")
UNION_50M = Location(latitude=43.6457, longitude=-79.3808, label="Union Station +50 m")
PEARSON = Location(latitude=43.6777, longitude=-79.6248, label="Pearson Airport")
QUEEN_W = Location(latitude=43.6489, longitude=-79.3960, label="Queen St W (one-way area)")
RICHMOND_W = Location(latitude=43.6503, longitude=-79.3930, label="Richmond St W (one-way)")
LAKE = Location(latitude=43.5825, longitude=-79.3031, label="Lake Ontario (open water)")


@pytest.fixture(scope="module")
def provider() -> GoogleRoutesTravelTimeProvider:
    if not os.environ.get(API_KEY_ENV_VAR):
        pytest.skip(f"{API_KEY_ENV_VAR} not set")
    return GoogleRoutesTravelTimeProvider()


def test_very_short_route(provider: GoogleRoutesTravelTimeProvider) -> None:
    estimate = provider.get_travel_estimate(UNION, UNION_50M)
    print(f"\nRESULT short: {estimate.duration_seconds}s {estimate.distance_meters}m")
    assert 0 <= estimate.duration_seconds < 600


def test_same_location_pair_is_zero(provider: GoogleRoutesTravelTimeProvider) -> None:
    estimate = provider.get_travel_estimate(UNION, UNION)
    print(f"\nRESULT identity: {estimate.duration_seconds}s {estimate.distance_meters}m")
    assert estimate.duration_seconds == 0 and estimate.distance_meters == 0


def test_cross_city_route(provider: GoogleRoutesTravelTimeProvider) -> None:
    estimate = provider.get_travel_estimate(UNION, PEARSON)
    print(f"\nRESULT cross-city: {estimate.duration_seconds}s {estimate.distance_meters}m")
    assert 900 < estimate.duration_seconds < 7200
    assert 15_000 < estimate.distance_meters < 60_000


def test_asymmetric_pair(provider: GoogleRoutesTravelTimeProvider) -> None:
    forward = provider.get_travel_estimate(QUEEN_W, RICHMOND_W)
    backward = provider.get_travel_estimate(RICHMOND_W, QUEEN_W)
    print(
        f"\nRESULT asymmetric: forward {forward.duration_seconds}s/{forward.distance_meters}m "
        f"backward {backward.duration_seconds}s/{backward.distance_meters}m"
    )
    assert forward.duration_seconds >= 0 and backward.duration_seconds >= 0


def test_off_network_point_fails_explicitly(provider: GoogleRoutesTravelTimeProvider) -> None:
    with pytest.raises(TravelTimeUnavailableError) as excinfo:
        provider.get_travel_estimate(UNION, LAKE)
    print(f"\nRESULT off-network: {excinfo.value.reason}")


def test_tiny_day_through_optimizer_and_validator(
    provider: GoogleRoutesTravelTimeProvider,
) -> None:
    dataset = load_dataset("tiny")
    result = schedule(dataset.request, provider)
    validation = validate_schedule(dataset.request, result, provider)
    print(
        f"\nRESULT tiny-live: scheduled={len(result.assignments)}/5 "
        f"valid={validation.valid} violations={len(validation.violations)}"
    )
    assert validation.valid
    assert len(result.assignments) + len(result.exceptions) == 5
