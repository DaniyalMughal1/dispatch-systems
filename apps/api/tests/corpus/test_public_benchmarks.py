"""C/D: public benchmark adaptations through the oracle runner. Opt-in (`-m public_benchmark`)
because the inputs are downloaded, never committed:

    uv run python -m sample_data.corpus.benchmarks.download
    uv run pytest tests/corpus/test_public_benchmarks.py -m public_benchmark -v -s

Each run prints one result row per instance (trips, pairings, scheduled, runtime) for
docs/STRESS_TEST_MATRIX.md.
"""

from time import perf_counter

import pytest

from sample_data.corpus.benchmarks import cordeau
from sample_data.corpus.benchmarks.download import CORDEAU_MANIFEST
from sample_data.corpus.real_demand import manhattan

from .runner import run_scenario

pytestmark = pytest.mark.public_benchmark

_CORDEAU_PARSE_ONLY = {"pr05", "pr09", "a8-96", "pr03"}
"""Instances larger than the V1 envelope: parsed and adapted (format coverage), solved only
under the scale ladder's budget rules, not here."""


def _cordeau_available(name: str) -> bool:
    return (cordeau.DATA_DIR / name).exists()


@pytest.mark.parametrize("name", sorted(CORDEAU_MANIFEST))
def test_cordeau_instance_parses_and_pairs_requests(name: str) -> None:
    if not _cordeau_available(name):
        pytest.skip(f"{name} not downloaded")
    instance = cordeau.load(name)
    assert instance.requests == len(instance.pickups) == len(instance.dropoffs)
    assert instance.vehicles >= 1 and instance.capacity >= 1 and instance.max_ride_minutes > 0
    scenario = cordeau.to_scenario(instance)
    assert len(scenario.request.trips) == instance.requests
    assert len(scenario.request.pairings) == instance.vehicles


@pytest.mark.parametrize(
    "name", sorted(n for n in CORDEAU_MANIFEST if n not in _CORDEAU_PARSE_ONLY)
)
def test_cordeau_instance_passes_the_oracle(name: str) -> None:
    if not _cordeau_available(name):
        pytest.skip(f"{name} not downloaded")
    instance = cordeau.load(name)
    scenario = cordeau.to_scenario(instance)
    started = perf_counter()
    outcome = run_scenario(scenario)
    elapsed = perf_counter() - started
    assert outcome is not None
    scheduled = len(outcome.result.assignments)
    print(
        f"\nRESULT cordeau {name}: trips={instance.requests} pairings={instance.vehicles} "
        f"scheduled={scheduled} coverage={scheduled / instance.requests:.0%} "
        f"lateness={outcome.total_lateness_seconds}s wall={elapsed:.2f}s (two solves + explain)"
    )


@pytest.mark.parametrize("name", ["a2-16", "b2-16", "pr01"])
def test_cordeau_hostile_enrichment_unqualified_drivers(name: str) -> None:
    if not _cordeau_available(name):
        pytest.skip(f"{name} not downloaded")
    instance = cordeau.load(name)
    scenario = cordeau.to_scenario(
        instance,
        enrichment=cordeau.Enrichment(
            seed=7,
            wheelchair_request_share=0.4,
            accessible_vehicle_share=0.5,
            unqualified_driver_share=0.5,
        ),
    )
    outcome = run_scenario(scenario)
    assert outcome is not None


@pytest.mark.parametrize(
    ("max_trips", "max_vehicles", "offset"), [(20, 4, 0), (40, 8, 0), (40, 8, 500), (80, 12, 1000)]
)
def test_manhattan_slice_passes_the_oracle(max_trips: int, max_vehicles: int, offset: int) -> None:
    if not manhattan.available():
        pytest.skip("Manhattan benchmark members not downloaded")
    scenario = manhattan.build_scenario(
        max_trips=max_trips, max_vehicles=max_vehicles, offset_trips=offset
    )
    started = perf_counter()
    outcome = run_scenario(scenario)
    elapsed = perf_counter() - started
    assert outcome is not None
    scheduled = len(outcome.result.assignments)
    print(
        f"\nRESULT manhattan {scenario.name}: trips={len(scenario.request.trips)} "
        f"pairings={len(scenario.request.pairings)} scheduled={scheduled} "
        f"coverage={scheduled / len(scenario.request.trips):.0%} "
        f"lateness={outcome.total_lateness_seconds}s wall={elapsed:.2f}s"
    )
