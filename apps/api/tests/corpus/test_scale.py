"""Scale ladder (sample_data.corpus.scale) under the benchmark marker. The assertion is only
correctness (validator valid, accounting) for the levels that finish inside MAX_SOLVE_SECONDS;
levels that do not are reported, not failed, because the envelope is what is being measured."""

import pytest

from sample_data.corpus.scale import DEFAULT_LEVELS, HEADER, run_level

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
