"""Determinism and reproducibility under everything the contract says must not matter:
repeated runs, fresh processes with different hash seeds, shuffled input row order, shuffled
provider prefetch order, and cache hit/miss combinations.

What the contract guarantees (docs/specs/application-services.md, docs/SHADOW_PILOT.md): the
identical canonical request yields the identical proposal fingerprint, in one process and
across processes. Shuffling the *lists* changes the canonical request, so the assertion for
that case is the SO1/SO2 objective value (scheduled count, total lateness) and validity, not the
fingerprint.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from random import Random

import pytest

from dispatch_api.independent_validator import validate_schedule
from dispatch_api.optimizer import schedule
from dispatch_api.services.fingerprint import (
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from sample_data.corpus import REGISTRY, Scenario
from sample_data.corpus.contract.contention import tie_break_torture
from sample_data.corpus.generative import MEDIUM, PROFILES, generate
from sample_data.corpus.providers import CachingBatchProvider

from .runner import run_pipeline

_APPS_API = Path(__file__).resolve().parents[2]


def _fingerprint(scenario: Scenario) -> str:
    return run_pipeline(scenario).proposal_fingerprint


def _objective(scenario: Scenario) -> tuple[int, int]:
    outcome = run_pipeline(scenario)
    return len(outcome.result.assignments), outcome.total_lateness_seconds


def test_same_request_one_hundred_times() -> None:
    scenario = tie_break_torture()
    first = _fingerprint(scenario)
    for _ in range(99):
        assert _fingerprint(scenario) == first


@pytest.mark.parametrize("seed", range(3))
def test_fresh_process_with_different_hash_seeds(seed: int) -> None:
    scenario = generate(seed, MEDIUM)
    expected = _fingerprint(scenario)
    script = (
        "import json, sys\n"
        "from sample_data.corpus.generative import MEDIUM, generate\n"
        "from tests.corpus.runner import run_pipeline\n"
        f"print(json.dumps(run_pipeline(generate({seed}, MEDIUM)).proposal_fingerprint))\n"
    )
    for hash_seed in ("1", "4242", "999983"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=_APPS_API,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(completed.stdout.strip()) == expected, hash_seed


def _shuffled(scenario: Scenario, seed: int) -> Scenario:
    rng = Random(seed)
    req = scenario.request
    trips, vehicles, drivers, pairings = (
        list(req.trips),
        list(req.vehicles),
        list(req.drivers),
        list(req.pairings),
    )
    for group in (trips, vehicles, drivers, pairings):
        rng.shuffle(group)
    from dataclasses import replace

    return replace(
        scenario,
        request=replace(req, trips=trips, vehicles=vehicles, drivers=drivers, pairings=pairings),
    )


@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.name)
@pytest.mark.parametrize("seed", range(4))
def test_shuffled_input_order_keeps_the_objective(profile: object, seed: int) -> None:
    from sample_data.corpus.generative import Profile

    assert isinstance(profile, Profile)
    scenario = generate(seed, profile)
    base = _objective(scenario)
    for permutation in range(3):
        shuffled = _shuffled(scenario, 1000 * seed + permutation)
        assert _objective(shuffled) == base, (profile.name, seed, permutation)


def test_shuffled_prefetch_order_and_cache_hits_do_not_change_the_proposal() -> None:
    scenario = generate(7, MEDIUM)
    inner = scenario.travel_time_provider
    request = scenario.request
    input_fp = compute_input_fingerprint(request)

    plain = compute_proposal_fingerprint(input_fp, schedule(request, inner))

    warm = CachingBatchProvider(inner)
    warm_fp = compute_proposal_fingerprint(input_fp, schedule(request, warm))
    assert warm.prefetched, "prefetch was never called"
    # The HC13 precheck (check_trip_max_ride_time_feasibility) runs before the batch prefetch,
    # so each trip with max_ride_minutes costs one cold own-leg lookup. Everything else must hit.
    max_ride_trips = sum(1 for t in request.trips if t.max_ride_minutes is not None)
    assert warm.misses <= max_ride_trips, (warm.misses, max_ride_trips)

    reversed_order = CachingBatchProvider(inner, prefetch_order=lambda pairs: list(reversed(pairs)))
    reversed_fp = compute_proposal_fingerprint(input_fp, schedule(request, reversed_order))

    shuffled_order = CachingBatchProvider(
        inner, prefetch_order=lambda pairs: Random(5).sample(pairs, len(pairs))
    )
    shuffled_fp = compute_proposal_fingerprint(input_fp, schedule(request, shuffled_order))

    assert plain == warm_fp == reversed_fp == shuffled_fp


def test_partial_cache_then_cold_lookups_agree_with_the_plain_provider() -> None:
    scenario = generate(11, MEDIUM)
    inner = scenario.travel_time_provider
    request = scenario.request
    plain = schedule(request, inner)
    half_warm = CachingBatchProvider(inner, prefetch_order=lambda pairs: pairs[: len(pairs) // 2])
    result = schedule(request, half_warm)
    assert half_warm.misses > 0
    assert result == plain
    assert validate_schedule(request, result, inner).valid


def test_every_registry_scenario_is_deterministic_across_two_fresh_builds() -> None:
    """Building the scenario twice (fresh Locations, fresh providers) must give the same
    proposal -- catches accidental dependence on object identity or hash order."""
    for build in REGISTRY:
        a, b = build(), build()
        if a.expect.input_invariants is not None:
            continue
        assert _fingerprint(a) == _fingerprint(b), a.name
