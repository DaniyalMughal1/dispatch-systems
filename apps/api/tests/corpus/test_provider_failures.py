"""Stateful provider failures the generic runner cannot express: a provider that dies mid-run,
a transport timeout (a non-contract exception), partial batch failures, and malformed estimates.

Contract under test: no travel estimate is ever fabricated. A TravelTimeUnavailableError becomes
a structured reason; anything else must surface as an error to the caller, never as a schedule.
"""

import pytest

from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import ConstraintType, Location, TravelEstimate
from dispatch_api.optimizer import schedule
from dispatch_api.services import errors as service_errors
from dispatch_api.services.scheduling import generate_schedule
from dispatch_api.services.types import ScheduleCommand
from dispatch_api.travel import TravelTimeUnavailableError
from sample_data.corpus.generative import MEDIUM, SMALL, generate
from sample_data.corpus.providers import (
    CountingFailureProvider,
    FailingTravelTimeProvider,
    MatrixTravelTimeProvider,
)


class _Timeout(Exception):
    """Stands in for a transport-level failure (httpx.TimeoutException and friends)."""


def test_transport_timeout_never_becomes_a_schedule() -> None:
    scenario = generate(0, SMALL)
    provider = FailingTravelTimeProvider(_Timeout("read timed out"))
    with pytest.raises(_Timeout):
        schedule(scenario.request, provider)


def test_transport_timeout_surfaces_as_a_typed_service_error() -> None:
    scenario = generate(0, SMALL)
    provider = FailingTravelTimeProvider(_Timeout("read timed out"))
    with pytest.raises(service_errors.ApplicationServiceError) as excinfo:
        generate_schedule(ScheduleCommand(request=scenario.request), provider)
    assert not isinstance(excinfo.value, service_errors.InvalidScheduleCommandError)


def test_provider_entirely_down_yields_only_structured_reasons() -> None:
    scenario = generate(1, SMALL)
    provider = FailingTravelTimeProvider(
        TravelTimeUnavailableError(
            Location(latitude=0, longitude=0), Location(latitude=0, longitude=0), "down"
        )
    )
    result = schedule(scenario.request, provider)
    assert not result.assignments
    assert {e.trip_id for e in result.exceptions} == {t.trip_id for t in scenario.request.trips}
    seen: set[ConstraintType] = set()
    for exception in result.exceptions:
        assert exception.violated_constraints
        for violation in exception.violated_constraints:
            seen.add(violation.constraint_type)
            # A trip that is statically ineligible (e.g. a wheelchair trip with no accessible
            # vehicle) is rejected before any travel lookup; every other trip must carry the
            # explicit travel reason. Nothing else may appear.
            assert violation.constraint_type in (
                ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE,
                ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING,
            ), violation
    assert ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE in seen


@pytest.mark.parametrize("fail_from", [0, 5, 20, 60])
def test_provider_dying_mid_run_never_fabricates(fail_from: int) -> None:
    """Calls fail_from..fail_from+9 raise; everything the optimizer produces must still be valid
    against a provider with the SAME per-pair answers (the inner one) and account for every
    trip."""
    scenario = generate(2, MEDIUM)
    inner = scenario.travel_time_provider
    flaky = CountingFailureProvider(inner, fail_from=fail_from, fail_to=fail_from + 9)
    result = schedule(scenario.request, flaky)
    validation = validate_schedule(scenario.request, result, inner)
    assert validation.valid, [(v.code.value, v.message) for v in validation.violations]
    scheduled = {a.trip_id for a in result.assignments}
    unscheduled = {e.trip_id for e in result.exceptions}
    assert scheduled | unscheduled == {t.trip_id for t in scenario.request.trips}
    assert not (scheduled & unscheduled)


def test_partial_failure_can_only_lose_trips_never_gain_them() -> None:
    scenario = generate(3, MEDIUM)
    inner = scenario.travel_time_provider
    baseline = len(schedule(scenario.request, inner).assignments)
    for fail_from in (0, 10, 40):
        flaky = CountingFailureProvider(inner, fail_from=fail_from, fail_to=fail_from + 4)
        assert len(schedule(scenario.request, flaky).assignments) <= baseline


def test_negative_duration_estimate_cannot_be_constructed() -> None:
    """A negative travel duration or distance is malformed provider output. The domain model
    rejects it at construction (a structural rule, like timezone-aware datetimes), so no
    provider can hand the scheduler a negative arc; the Google client additionally degrades a
    negative element to an unavailable pair before it ever reaches the model."""
    with pytest.raises(ValueError, match="non-negative"):
        TravelEstimate(duration_seconds=-600, distance_meters=100)
    with pytest.raises(ValueError, match="non-negative"):
        TravelEstimate(duration_seconds=600, distance_meters=-1)
    assert TravelEstimate(duration_seconds=0, distance_meters=0).duration_seconds == 0


def test_unavailable_location_reason_names_the_location() -> None:
    scenario = generate(5, SMALL)
    req = scenario.request
    bad = req.trips[0].pickup_location
    matrix = MatrixTravelTimeProvider(
        {},
        fallback=scenario.travel_time_provider.get_travel_estimate,
        unavailable_locations=frozenset({bad}),
    )
    result = schedule(req, matrix)
    exception = next(e for e in result.exceptions if e.trip_id == req.trips[0].trip_id)
    messages = [
        v.message
        for v in exception.violated_constraints
        if v.constraint_type is ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    ]
    assert messages and all(str(bad.label) in m for m in messages)
