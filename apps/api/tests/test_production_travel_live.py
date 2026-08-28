"""Opt-in smoke test against the real Google Routes API.

Excluded from default CI via the `live_provider` pytest marker (see pyproject.toml's
addopts). Skips cleanly -- never fails -- when DISPATCH_GOOGLE_ROUTES_API_KEY is not set
locally; not required for stage acceptance without a configured key. Makes the minimum
practical billable request (a single 1x1 element lookup) and never prints or logs the key.

Run explicitly:

    uv run pytest tests/test_production_travel_live.py -v -m live_provider
"""

import os

import pytest

from dispatch_api.models import Location
from dispatch_api.production_travel.config import API_KEY_ENV_VAR
from dispatch_api.production_travel.provider import GoogleRoutesTravelTimeProvider

pytestmark = pytest.mark.live_provider

_TORONTO_UNION_STATION = Location(latitude=43.6453, longitude=-79.3806, label="Union Station")
_TORONTO_CITY_HALL = Location(latitude=43.6534, longitude=-79.3841, label="Toronto City Hall")


def test_real_google_routes_api_returns_a_travel_estimate() -> None:
    if not os.environ.get(API_KEY_ENV_VAR):
        pytest.skip(f"{API_KEY_ENV_VAR} not set -- live-provider smoke test skipped")

    provider = GoogleRoutesTravelTimeProvider()
    try:
        estimate = provider.get_travel_estimate(_TORONTO_UNION_STATION, _TORONTO_CITY_HALL)
    finally:
        provider.close()

    assert estimate.duration_seconds > 0
    assert estimate.distance_meters > 0
