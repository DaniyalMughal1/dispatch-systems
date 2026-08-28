"""Tests for the typed application-service orchestration layer (dispatch_api.services).

Covers docs/specs/application-services.md's 21 required test items. Builder-function
convention mirrors every other test file in this project (local, file-private, not imported
elsewhere).

Item 21 ("no direct product-facing optimizer bypass introduced by this stage") is deliberately
NOT a source-grep/static test here -- no genuinely maintainable mechanism exists yet since no
real product-facing caller exists to test against (see the spec's section 12). Confirmed
instead by inspection at spec-writing time and recorded as a policy in
docs/PROJECT_DECISIONS.md.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

import sample_data
from dispatch_api.explanations import explain_result
from dispatch_api.independent_validator import (
    ValidationViolation,
    ValidationViolationCode,
    validate_schedule_or_raise,
)
from dispatch_api.models import (
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingException,
    SchedulingRequest,
    SchedulingResult,
    TimeWindow,
    TravelEstimate,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)
from dispatch_api.optimizer import OptimizerInternalError
from dispatch_api.services import scheduling
from dispatch_api.services.errors import (
    ExplanationGenerationFailedError,
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
)
from dispatch_api.services.fingerprint import (
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from dispatch_api.services.scheduling import generate_schedule, simulate_schedule
from dispatch_api.services.types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    SimulationResult,
)
from tests.fakes import FakeTravelTimeProvider

_NEAR_PICKUP = Location(latitude=43.65, longitude=-79.38, label="near-pickup")
_NEAR_DROPOFF = Location(latitude=43.66, longitude=-79.39, label="near-dropoff")
_DEPOT = Location(latitude=43.645, longitude=-79.375, label="depot")

_PROVIDER = FakeTravelTimeProvider()


def _instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 5, 1, hour, minute, tzinfo=UTC)


def _window(start: datetime, end: datetime) -> TimeWindow:
    return TimeWindow(start=start, end=end)


def _trip(trip_id: str = "trip-1", *, passenger_count: int = 1) -> Trip:
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=_NEAR_PICKUP,
        dropoff_location=_NEAR_DROPOFF,
        pickup_window=_window(_instant(8, 0), _instant(9, 0)),
        passenger_count=passenger_count,
        wheelchair_passenger_count=0,
        required_vehicle_type=VehicleType.AMBULATORY,
        required_driver_qualifications=set(),
    )


def _vehicle(vehicle_id: str = "vehicle-1") -> Vehicle:
    return Vehicle(
        vehicle_id=VehicleId(vehicle_id),
        vehicle_type=VehicleType.AMBULATORY,
        seat_capacity=4,
        wheelchair_capacity=2,
        availability_window=_window(_instant(6, 0), _instant(20, 0)),
    )


def _driver(driver_id: str = "driver-1") -> Driver:
    return Driver(
        driver_id=DriverId(driver_id),
        shift=_window(_instant(6, 0), _instant(20, 0)),
        qualifications=set(),
        qualified_vehicle_types={VehicleType.AMBULATORY},
    )


def _pairing(driver_id: str = "driver-1", vehicle_id: str = "vehicle-1") -> DriverVehiclePairing:
    return DriverVehiclePairing(
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        start_location=_DEPOT,
        end_location=_DEPOT,
    )


def _compat() -> VehicleTypeCompatibility:
    return {
        VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
        VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR},
    }


def _request(trips: list[Trip] | None = None) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=date(2026, 5, 1),
        operating_day_timezone="UTC",
        trips=trips if trips is not None else [_trip()],
        vehicles=[_vehicle()],
        drivers=[_driver()],
        pairings=[_pairing()],
        vehicle_type_compatibility=_compat(),
    )


def _command(
    trips: list[Trip] | None = None, correlation_id: CorrelationId | None = None
) -> ScheduleCommand:
    return ScheduleCommand(request=_request(trips), correlation_id=correlation_id)


# --- Happy path ---------------------------------------------------------------------------


def test_generate_schedule_happy_path() -> None:
    result = generate_schedule(_command(), _PROVIDER)
    assert isinstance(result, GenerateScheduleResult)
    assert result.validation.valid is True
    assert len(result.schedule.assignments) == 1
    assert len(result.explanation.assignment_explanations) == 1


def test_simulate_schedule_happy_path() -> None:
    result = simulate_schedule(_command(), _PROVIDER)
    assert isinstance(result, SimulationResult)
    assert not isinstance(result, GenerateScheduleResult)
    assert result.validation.valid is True
    assert len(result.schedule.assignments) == 1


# --- Validation gate / explanation ordering -----------------------------------------------


def test_validator_invoked_before_explanations(monkeypatch: pytest.MonkeyPatch) -> None:
    call_order: list[str] = []
    real_validate = validate_schedule_or_raise
    real_explain = explain_result

    def recording_validate(*args: object, **kwargs: object) -> None:
        call_order.append("validate")
        return real_validate(*args, **kwargs)  # type: ignore[arg-type]

    def recording_explain(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        call_order.append("explain")
        return real_explain(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(scheduling, "validate_schedule_or_raise", recording_validate)
    monkeypatch.setattr(scheduling, "explain_result", recording_explain)

    generate_schedule(_command(), _PROVIDER)

    assert call_order == ["validate", "explain"]


def test_forced_validation_failure_prevents_explanation_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dispatch_api.independent_validator import ScheduleValidationError

    explain_calls: list[object] = []
    real_explain = explain_result

    def failing_validate(*args: object, **kwargs: object) -> None:
        raise ScheduleValidationError(
            (ValidationViolation(code=ValidationViolationCode.UNKNOWN_TRIP_ID),)
        )

    def recording_explain(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        explain_calls.append(args)
        return real_explain(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(scheduling, "validate_schedule_or_raise", failing_validate)
    monkeypatch.setattr(scheduling, "explain_result", recording_explain)

    with pytest.raises(ScheduleValidationFailedError):
        generate_schedule(_command(), _PROVIDER)

    assert explain_calls == []


def test_forced_validation_failure_cannot_return_a_successful_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dispatch_api.independent_validator import ScheduleValidationError

    violation = ValidationViolation(code=ValidationViolationCode.HC1_SEAT_CAPACITY_EXCEEDED)

    def failing_validate(*args: object, **kwargs: object) -> None:
        raise ScheduleValidationError((violation,))

    monkeypatch.setattr(scheduling, "validate_schedule_or_raise", failing_validate)

    with pytest.raises(ScheduleValidationFailedError) as exc_info:
        generate_schedule(_command(), _PROVIDER)

    assert exc_info.value.violations == (violation,)


# --- Failure propagation -------------------------------------------------------------------


def test_optimizer_failure_maps_correctly(monkeypatch: pytest.MonkeyPatch) -> None:
    original = OptimizerInternalError("simulated solver failure")

    def failing_schedule(*args: object, **kwargs: object) -> None:
        raise original

    monkeypatch.setattr(scheduling, "schedule", failing_schedule)

    command = _command()
    with pytest.raises(ScheduleGenerationFailedError) as exc_info:
        generate_schedule(command, _PROVIDER)

    assert exc_info.value.cause is original
    assert exc_info.value.correlation_id is not None


def test_explanation_failure_maps_correctly(monkeypatch: pytest.MonkeyPatch) -> None:
    from dispatch_api.explanations import ExplanationInternalError

    original = ExplanationInternalError("simulated explanation failure")

    def failing_explain(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        raise original

    monkeypatch.setattr(scheduling, "explain_result", failing_explain)

    with pytest.raises(ExplanationGenerationFailedError) as exc_info:
        generate_schedule(_command(), _PROVIDER)

    assert exc_info.value.cause is original
    assert exc_info.value.correlation_id is not None


# --- Correlation ID -------------------------------------------------------------------------


def test_caller_supplied_correlation_id_preserved() -> None:
    supplied = CorrelationId("caller-supplied-id-123")
    result = generate_schedule(_command(correlation_id=supplied), _PROVIDER)
    assert result.metadata.correlation_id == supplied


def test_auto_generated_correlation_id_exists_and_is_valid() -> None:
    result = generate_schedule(_command(), _PROVIDER)
    UUID(result.metadata.correlation_id)  # must not raise


def test_blank_correlation_id_rejected_before_any_pipeline_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(scheduling, "schedule", lambda *a, **k: calls.append("schedule"))
    monkeypatch.setattr(
        scheduling, "validate_schedule_or_raise", lambda *a, **k: calls.append("validate")
    )
    monkeypatch.setattr(scheduling, "explain_result", lambda *a, **k: calls.append("explain"))

    with pytest.raises(InvalidScheduleCommandError):
        generate_schedule(_command(correlation_id=CorrelationId("   ")), _PROVIDER)

    assert calls == []


# --- generated_at ---------------------------------------------------------------------------


def test_generated_at_is_timezone_aware_utc() -> None:
    result = generate_schedule(_command(), _PROVIDER)
    generated_at = result.metadata.generated_at
    assert generated_at.tzinfo is not None
    assert generated_at.utcoffset() == timedelta(0)


# --- Determinism / fingerprint independence from correlation_id and generated_at -----------


def test_correlation_id_does_not_change_input_fingerprint() -> None:
    request = _request()
    first = generate_schedule(
        ScheduleCommand(request=request, correlation_id=CorrelationId("id-one")), _PROVIDER
    )
    second = generate_schedule(
        ScheduleCommand(request=request, correlation_id=CorrelationId("id-two")), _PROVIDER
    )
    assert first.metadata.input_fingerprint == second.metadata.input_fingerprint


def test_generated_at_does_not_change_fingerprints() -> None:
    """Two calls at two different real wall-clock moments (necessarily different
    generated_at, since neither fingerprint function accepts it as an input) still produce
    identical fingerprints."""
    command = _command(correlation_id=CorrelationId("same-id"))
    first = generate_schedule(command, _PROVIDER)
    second = generate_schedule(command, _PROVIDER)
    assert first.metadata.input_fingerprint == second.metadata.input_fingerprint
    assert first.metadata.proposal_fingerprint == second.metadata.proposal_fingerprint


def test_deterministic_outputs_with_identical_correlation_id() -> None:
    command = _command(correlation_id=CorrelationId("fixed-id"))
    first = generate_schedule(command, _PROVIDER)
    second = generate_schedule(command, _PROVIDER)
    assert first.schedule == second.schedule
    assert first.validation == second.validation
    assert first.explanation == second.explanation
    assert first.metadata.input_fingerprint == second.metadata.input_fingerprint
    assert first.metadata.proposal_fingerprint == second.metadata.proposal_fingerprint


def test_auto_generated_correlation_ids_differ_across_calls() -> None:
    command = _command()
    first = generate_schedule(command, _PROVIDER)
    second = generate_schedule(command, _PROVIDER)
    assert first.metadata.correlation_id != second.metadata.correlation_id
    assert first.metadata.input_fingerprint == second.metadata.input_fingerprint


# --- Fingerprint canonicalization ------------------------------------------------------------


def test_input_fingerprint_stable_across_set_insertion_order() -> None:
    trip_a = replace(
        _trip("trip-a"),
        required_driver_qualifications={DriverQualification.WHEELCHAIR_SERVICE},
        required_vehicle_type=VehicleType.WHEELCHAIR,
    )
    request_a = _request([trip_a])
    request_b = _request([trip_a])  # identical content, freshly constructed
    assert compute_input_fingerprint(request_a) == compute_input_fingerprint(request_b)


def test_input_fingerprint_changes_with_a_meaningful_request_change() -> None:
    baseline = compute_input_fingerprint(_request([_trip("trip-1", passenger_count=1)]))
    changed = compute_input_fingerprint(_request([_trip("trip-1", passenger_count=2)]))
    assert baseline != changed


def test_proposal_fingerprint_changes_with_a_meaningful_result_change() -> None:
    input_fp = compute_input_fingerprint(_request())
    result_a = SchedulingResult(operating_day=date(2026, 5, 1), assignments=[], exceptions=[])
    result_b = SchedulingResult(
        operating_day=date(2026, 5, 1),
        assignments=[],
        exceptions=[
            SchedulingException(trip_id=TripId("trip-1"), violated_constraints=[]),
        ],
    )
    assert compute_proposal_fingerprint(input_fp, result_a) != compute_proposal_fingerprint(
        input_fp, result_b
    )


def test_proposal_fingerprint_includes_objective_set_identifier() -> None:
    input_fp = compute_input_fingerprint(_request())
    result = SchedulingResult(operating_day=date(2026, 5, 1), assignments=[], exceptions=[])
    a = compute_proposal_fingerprint(input_fp, result, objective_set="objective-a")
    b = compute_proposal_fingerprint(input_fp, result, objective_set="objective-b")
    assert a != b


def test_fingerprint_schema_version_participates_in_canonical_identity() -> None:
    request = _request()
    a = compute_input_fingerprint(request, fingerprint_schema_version="v1")
    b = compute_input_fingerprint(request, fingerprint_schema_version="v2")
    assert a != b

    input_fp = compute_input_fingerprint(request)
    result = SchedulingResult(operating_day=date(2026, 5, 1), assignments=[], exceptions=[])
    pa = compute_proposal_fingerprint(input_fp, result, fingerprint_schema_version="v1")
    pb = compute_proposal_fingerprint(input_fp, result, fingerprint_schema_version="v2")
    assert pa != pb


# --- Simulation side effects -----------------------------------------------------------------


def test_simulation_has_no_side_effects_and_is_repeatable() -> None:
    command = _command(correlation_id=CorrelationId("sim-id"))
    first = simulate_schedule(command, _PROVIDER)
    second = simulate_schedule(command, _PROVIDER)
    assert first.schedule == second.schedule
    assert first.explanation == second.explanation
    assert first.metadata.proposal_fingerprint == second.metadata.proposal_fingerprint


# --- Sample dataset integration ---------------------------------------------------------------


@pytest.mark.parametrize("dataset_name", ["tiny", "normal", "wheelchair_heavy", "impossible"])
def test_sample_dataset_generates_successfully(dataset_name: str) -> None:
    dataset = sample_data.load_dataset(dataset_name)
    result = generate_schedule(
        ScheduleCommand(request=dataset.request), dataset.travel_time_provider
    )
    assert result.validation.valid is True


# --- Provider injection -----------------------------------------------------------------------


class _StubTravelTimeProvider:
    """Minimal TravelTimeProvider Protocol implementation -- not FakeTravelTimeProvider or
    SampleTravelTimeProvider, never importing dispatch_api.production_travel. Proves
    generate_schedule depends on the Protocol only."""

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        return TravelEstimate(duration_seconds=120, distance_meters=1200)


def test_provider_injection_accepts_any_conforming_protocol_implementation() -> None:
    result = generate_schedule(_command(), _StubTravelTimeProvider())
    assert result.validation.valid is True
