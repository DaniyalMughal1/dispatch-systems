"""Tests for the TravelTimeProvider Protocol shape and TravelTimeUnavailableError."""

import pytest

from dispatch_api.models import Location
from dispatch_api.travel import (
    DescribedTravelTimeProvider,
    TravelProviderIdentity,
    TravelTimeProvider,
    TravelTimeUnavailableError,
)
from sample_data.travel import SampleTravelTimeProvider
from tests.fakes import FAKE_PROVIDER_IDENTITY, FakeTravelTimeProvider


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


# --- DescribedTravelTimeProvider (docs/specs/proposal-history.md section 3.2, decision D4) ------


def test_fake_and_sample_providers_describe_themselves_truthfully() -> None:
    fake = FakeTravelTimeProvider()
    sample = SampleTravelTimeProvider()

    assert isinstance(fake, DescribedTravelTimeProvider)
    assert isinstance(sample, DescribedTravelTimeProvider)
    assert fake.describe() == FAKE_PROVIDER_IDENTITY
    assert fake.describe().provider_name == "fake-haversine"
    assert sample.describe().provider_name == "sample-haversine"
    # Straight-line test doubles never claim a real routing mode.
    assert fake.describe().routing_mode == "STRAIGHT_LINE"
    assert sample.describe().routing_mode == "STRAIGHT_LINE"


def test_fake_provider_identity_does_not_change_with_duration_scale() -> None:
    """The drift regression models "same vendor, different answers": scaling durations must
    not alter the reported identity, or the test would prove the wrong thing."""
    assert (
        FakeTravelTimeProvider(duration_scale=1.5).describe() == FakeTravelTimeProvider().describe()
    )


def test_fake_provider_duration_scale_changes_duration_only() -> None:
    origin = Location(latitude=43.65, longitude=-79.38)
    destination = Location(latitude=43.66, longitude=-79.39)
    base = FakeTravelTimeProvider().get_travel_estimate(origin, destination)
    scaled = FakeTravelTimeProvider(duration_scale=2.0).get_travel_estimate(origin, destination)

    assert scaled.distance_meters == base.distance_meters
    # int() truncation happens after scaling, so the scaled value is 2x the base within one
    # second of rounding.
    assert scaled.duration_seconds in (2 * base.duration_seconds, 2 * base.duration_seconds + 1)


def test_fake_provider_counts_calls() -> None:
    provider = FakeTravelTimeProvider()
    origin = Location(latitude=43.65, longitude=-79.38)
    destination = Location(latitude=43.66, longitude=-79.39)
    assert provider.call_count == 0
    provider.get_travel_estimate(origin, destination)
    provider.get_travel_estimate(destination, origin)
    assert provider.call_count == 2


def test_a_provider_without_describe_is_not_a_described_provider() -> None:
    class BareProvider:
        def get_travel_estimate(self, origin: Location, destination: Location) -> object:
            raise NotImplementedError

    assert isinstance(BareProvider(), TravelTimeProvider)
    assert not isinstance(BareProvider(), DescribedTravelTimeProvider)


@pytest.mark.parametrize("field_name", ["provider_name", "provider_version", "routing_mode"])
def test_travel_provider_identity_rejects_blank_fields(field_name: str) -> None:
    values = {"provider_name": "x", "provider_version": "y", "routing_mode": "z"}
    values[field_name] = "  "
    with pytest.raises(ValueError):
        TravelProviderIdentity(**values)
