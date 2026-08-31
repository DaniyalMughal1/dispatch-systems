"""Tests for the representative sample datasets (docs/specs/sample-datasets.md,
docs/specs/pilot-readiness.md).

Covers tiny/normal/wheelchair_heavy/impossible/pilot -- the fast, default-CI tier. stress lives in
test_sample_data_stress.py, opt-in via the `benchmark` marker.
"""

import inspect
from pathlib import Path

import sample_data
from dispatch_api.explanations import UnscheduledReasonCode, explain_result
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import TripId
from dispatch_api.optimizer import OptimizerInternalError, schedule
from dispatch_api.validation import validate_scheduling_request

_FAST_DATASETS = ["tiny", "normal", "wheelchair_heavy", "impossible", "pilot"]


def test_sample_data_package_does_not_import_from_tests() -> None:
    """Static tripwire for the approved dependency rule: sample-data code must never import
    from apps/api/tests/ -- tests may import sample_data, never the reverse."""
    package_dir = Path(sample_data.__file__).parent
    for path in package_dir.glob("*.py"):
        source = path.read_text()
        assert "import tests" not in source and "from tests" not in source, (
            f"{path} appears to import from apps/api/tests/, violating the approved "
            "sample-data dependency rule"
        )


def test_dataset_registry_covers_all_six_names() -> None:
    assert set(sample_data.DATASETS) == {
        "tiny",
        "normal",
        "wheelchair_heavy",
        "impossible",
        "stress",
        "pilot",
    }


def test_load_dataset_unknown_name_raises_key_error() -> None:
    try:
        sample_data.load_dataset("does-not-exist")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for an unknown dataset name")


class TestFastDatasets:
    """Parametrized-by-hand (not @pytest.mark.parametrize, to keep failure output attributable
    to one specific dataset name without extra ids= plumbing) checks shared by every fast-tier
    dataset."""

    def test_all_fast_datasets_are_valid_input(self) -> None:
        for name in _FAST_DATASETS:
            dataset = sample_data.load_dataset(name)
            errors = validate_scheduling_request(dataset.request)
            assert errors == [], f"{name}: {errors}"

    def test_all_fast_datasets_are_labelled_synthetic(self) -> None:
        for name in _FAST_DATASETS:
            dataset = sample_data.load_dataset(name)
            assert "SYNTHETIC" in dataset.description

    def test_all_fast_datasets_schedule_without_internal_error(self) -> None:
        for name in _FAST_DATASETS:
            dataset = sample_data.load_dataset(name)
            try:
                schedule(dataset.request, dataset.travel_time_provider)
            except OptimizerInternalError as exc:  # pragma: no cover - failure path
                raise AssertionError(f"{name} raised OptimizerInternalError: {exc}") from exc

    def test_all_fast_datasets_match_their_expectation_bounds(self) -> None:
        for name in _FAST_DATASETS:
            dataset = sample_data.load_dataset(name)
            result = schedule(dataset.request, dataset.travel_time_provider)
            expectation = dataset.expectation
            assert len(dataset.request.trips) == expectation.trip_count, name
            assert len(dataset.request.pairings) == expectation.pairing_count, name
            assert (
                expectation.min_scheduled <= len(result.assignments) <= expectation.max_scheduled
            ), (
                name,
                len(result.assignments),
            )
            if expectation.known_reason_codes:
                observed: set[UnscheduledReasonCode] = set()
                explanation = explain_result(dataset.request, result, dataset.travel_time_provider)
                for exception_explanation in explanation.exception_explanations:
                    observed |= {reason.code for reason in exception_explanation.reasons}
                missing = expectation.known_reason_codes - observed
                assert not missing, (name, missing)


def test_tiny_all_five_trips_scheduled_zero_exceptions() -> None:
    dataset = sample_data.load_dataset("tiny")
    result = schedule(dataset.request, dataset.travel_time_provider)
    assert len(result.assignments) == 5
    assert result.exceptions == []


def test_normal_generation_is_deterministic() -> None:
    first = sample_data.normal.build_dataset()
    second = sample_data.normal.build_dataset()
    assert first.request == second.request


def test_wheelchair_heavy_generation_is_deterministic() -> None:
    first = sample_data.wheelchair_heavy.build_dataset()
    second = sample_data.wheelchair_heavy.build_dataset()
    assert first.request == second.request


def test_wheelchair_heavy_pigeonhole_guarantee_holds() -> None:
    """At least 3 of the 5 simultaneous wheelchair trips, plus the 1 over-capacity trip, must
    be unscheduled -- a provable lower bound (docs/specs/sample-datasets.md section 4/7), not a
    measured coincidence."""
    dataset = sample_data.load_dataset("wheelchair_heavy")
    result = schedule(dataset.request, dataset.travel_time_provider)
    unscheduled_ids = {e.trip_id for e in result.exceptions}
    simultaneous_ids = {f"sample-trip-wc-sim-{i}" for i in range(5)}
    assert len(unscheduled_ids & simultaneous_ids) >= 3
    assert "sample-trip-wc-overcapacity" in unscheduled_ids


def test_impossible_all_nine_reason_codes_present() -> None:
    dataset = sample_data.load_dataset("impossible")
    result = schedule(dataset.request, dataset.travel_time_provider)
    explanation = explain_result(dataset.request, result, dataset.travel_time_provider)
    observed: set[UnscheduledReasonCode] = set()
    for exception_explanation in explanation.exception_explanations:
        observed |= {reason.code for reason in exception_explanation.reasons}
    assert observed == set(UnscheduledReasonCode)


def test_impossible_exactly_one_contention_trip_scheduled() -> None:
    dataset = sample_data.load_dataset("impossible")
    result = schedule(dataset.request, dataset.travel_time_provider)
    scheduled_ids = {a.trip_id for a in result.assignments}
    contenders = {"sample-trip-contention-a", "sample-trip-contention-b"}
    assert scheduled_ids <= contenders
    assert len(scheduled_ids) == 1


def test_pilot_generation_is_deterministic() -> None:
    first = sample_data.pilot.build_dataset()
    second = sample_data.pilot.build_dataset()
    assert first.request == second.request


def test_pilot_overcapacity_trip_guaranteed_unscheduled() -> None:
    """Single-cause, non-adversarial guarantee: wheelchair demand (3) exceeds every vehicle's
    wheelchair_capacity (2) regardless of timing (docs/specs/pilot-readiness.md section 4)."""
    dataset = sample_data.load_dataset("pilot")
    result = schedule(dataset.request, dataset.travel_time_provider)
    unscheduled_ids = {e.trip_id for e in result.exceptions}
    assert "pilot-trip-wc-overcapacity" in unscheduled_ids


def test_pilot_return_trip_relationship_present_and_canonically_valid() -> None:
    dataset = sample_data.load_dataset("pilot")
    trips_by_id = {t.trip_id: t for t in dataset.request.trips}
    return_trip = trips_by_id[TripId("pilot-trip-return-leg")]
    assert return_trip.return_trip_id == TripId("pilot-trip-return-outbound")
    assert return_trip.return_trip_id in trips_by_id
    # IV5's dangling-reference rule is a non-issue here since the referenced trip exists --
    # confirmed structurally valid input, not merely absence of a validation error.
    assert validate_scheduling_request(dataset.request) == []


def test_pilot_independent_validator_reports_zero_violations() -> None:
    """The crucial pilot requirement: zero independent-validator violations on the final
    schedule, not merely "the optimizer returned without raising" (docs/specs/pilot-readiness.md
    section 6)."""
    dataset = sample_data.load_dataset("pilot")
    result = schedule(dataset.request, dataset.travel_time_provider)
    validation = validate_schedule(dataset.request, result, dataset.travel_time_provider)
    assert validation.valid is True
    assert validation.violations == ()


def test_sample_dataset_modules_expose_build_dataset() -> None:
    for name, builder in sample_data.DATASETS.items():
        assert callable(builder), name
        signature = inspect.signature(builder)
        if name != "stress":
            assert len(signature.parameters) == 0, name
