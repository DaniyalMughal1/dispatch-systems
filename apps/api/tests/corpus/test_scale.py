"""Scale ladder (sample_data.corpus.scale) under the benchmark marker. The assertion is only
correctness (validator valid, accounting) for the levels that finish inside MAX_SOLVE_SECONDS;
levels that do not are reported, not failed, because the envelope is what is being measured."""

import pytest

from sample_data.corpus.scale import (
    DEFAULT_LEVELS,
    HEADER,
    dense_window_scenario,
    run_level,
    run_scenario_level,
)

pytestmark = pytest.mark.benchmark


@pytest.mark.parametrize("trips", DEFAULT_LEVELS)
def test_scale_level(trips: int) -> None:
    result = run_level(trips)
    print("\n" + HEADER + "\n" + result.row())
    if result.status == "OPTIMAL":
        assert result.validator_valid is True
        assert result.scheduled + result.unscheduled == trips
    else:
        pytest.xfail(f"{trips} trips: {result.status}")


DENSE_LEVELS = [(12, 4), (16, 4), (20, 4), (24, 6)]


@pytest.mark.parametrize(("trips", "pairings"), DENSE_LEVELS)
def test_dense_window_level(trips: int, pairings: int) -> None:
    """Public-data-free reproducer of the Manhattan cliff (measured 2026-09-05 under the default
    search: 12/4 and 16/4 prove optimal, 20/4 and 24/6 do not inside MAX_SOLVE_SECONDS;
    re-measured 2026-09-06 under the structural DENSE_EXACT profile, docs/STRESS_TEST_MATRIX.md
    section 11)."""
    result = run_scenario_level(dense_window_scenario(trips, pairings))
    print("\n" + HEADER + "\n" + result.row())
    if result.status == "OPTIMAL":
        assert result.validator_valid is True
        assert result.scheduled + result.unscheduled == trips
    else:
        pytest.xfail(f"dense {trips}/{pairings}: {result.status}")
