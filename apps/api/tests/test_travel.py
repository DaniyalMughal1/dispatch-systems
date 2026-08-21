"""Tests for the TravelTimeProvider Protocol shape and TravelTimeUnavailableError."""

import pytest

from dispatch_api.models import Location
from dispatch_api.travel import TravelTimeProvider, TravelTimeUnavailableError
from tests.fakes import FakeTravelTimeProvider


def test_fake_travel_time_provider_satisfies_the_protocol() -> None:
    provider: TravelTimeProvider = FakeTravelTimeProvider()
    assert isinstance(provider, TravelTimeProvider)


def test_fake_travel_time_provider_returns_a_travel_estimate() -> None:
    provider = FakeTravelTimeProvider()
    origin = Location(latitude=43.65, longitude=-79.38)
    destination = Location(latitude=43.66, longitude=-79.39)

    estimate = provider.get_travel_estimate(origin, destination)

    assert estimate.duration_seconds > 0
    assert estimate.distance_meters > 0


def test_fake_travel_time_provider_raises_for_unavailable_location() -> None:
    origin = Location(latitude=43.65, longitude=-79.38)
    destination = Location(latitude=43.66, longitude=-79.39)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({destination}))

    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(origin, destination)


def test_travel_time_unavailable_error_carries_origin_destination_reason() -> None:
    origin = Location(latitude=43.65, longitude=-79.38)
    destination = Location(latitude=43.66, longitude=-79.39)

    error = TravelTimeUnavailableError(origin, destination, "routing API timeout")

    assert error.origin == origin
    assert error.destination == destination
    assert error.reason == "routing API timeout"
