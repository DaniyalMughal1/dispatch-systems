"""Tests for the stress sample dataset (docs/specs/sample-datasets.md).

Opt-in only -- excluded from the default `uv run pytest` run via the `benchmark` marker (same
mechanism as test_optimizer_benchmark.py). Run explicitly:

    uv run pytest tests/test_sample_data_stress.py -v -m benchmark

The committed default (60 trips / 12 pairings) was reduced from the originally-requested 100/20
after measuring the real optimizer -- see sample_data/stress.py's module docstring and
sample-data/stress/README.md for the full measured candidate table. MAX_SOLVE_SECONDS was never
raised to make a larger size fit.
"""

from time import perf_counter

import pytest

import sample_data
from dispatch_api.optimizer import OptimizerInternalError, schedule
from dispatch_api.validation import validate_scheduling_request

pytestmark = pytest.mark.benchmark

# Comfortable ceiling for the committed 60/12 default, measured at ~18s across repeated runs --
# generous headroom, not a brittle assertion (same anti-flakiness posture as
# test_optimizer_benchmark.py).
_DEFAULT_SIZE_CEILING_SECONDS = 25.0


def test_stress_default_is_valid_input() -> None:
    dataset = sample_data.load_dataset("stress")
    assert validate_scheduling_request(dataset.request) == []


def test_stress_generation_is_deterministic() -> None:
    first = sample_data.stress.build_dataset()
    second = sample_data.stress.build_dataset()
    assert first.request == second.request


def test_stress_default_solves_within_ceiling() -> None:
    dataset = sample_data.load_dataset("stress")
    start = perf_counter()
    try:
        result = schedule(dataset.request, dataset.travel_time_provider)
    except OptimizerInternalError as exc:  # pragma: no cover - failure path
        raise AssertionError(f"stress default did not reach OPTIMAL: {exc}") from exc
    elapsed = perf_counter() - start

    assert elapsed < _DEFAULT_SIZE_CEILING_SECONDS, f"stress default took {elapsed:.2f}s"
    assert len(result.assignments) == len(dataset.request.trips)
    assert result.exceptions == []
