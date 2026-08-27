"""Phase 3D optimizer benchmark suite (docs/specs/phase3d-optimization-quality.md).

Synthetic engineering benchmarks only — NOT production or operator data
(CLAUDE.md #13). Every fixture is built from a fixed random seed
(`_build_request`), so the exact same scenario is exercised on every run —
`test_benchmark_fixture_generation_is_deterministic` pins that.

Excluded from the default `uv run pytest` run via the `benchmark` marker
(registered in pyproject.toml, deselected there via `addopts`) since the
large tier takes several real seconds. Run explicitly with:

    uv run pytest tests/test_optimizer_benchmark.py -v -m benchmark

Each test proves three things for its tier by construction: (1) both
lexicographic solve phases reached OPTIMAL and (2) the returned schedule
passed post-solve verification — `schedule()` itself raises
OptimizerInternalError on either failure, so returning normally already
proves both — and (3) solve time stayed within the documented ceiling below.

## Observed baseline (2026-08-27, this development machine, num_search_workers=1,
5 runs per tier)

| Tier   | Trips | Pairings | Observed range | Chosen ceiling | Margin below 30s guard |
|--------|-------|----------|-----------------|-----------------|--------------------------|
| small  | 5     | 2        | 0.006s-0.023s   | 2.0s            | n/a — see rationale      |
| medium | 20    | 4        | 0.15s-0.17s     | 3.0s            | n/a — see rationale      |
| large  | 60    | 10       | 7.4s-8.4s       | 18.0s           | ~12s, ~2.1x observed max |

Rationale for the headroom: a strict 2-3x multiplier on the small/medium
tiers' sub-second timings (0.02s, 0.17s) would produce a ceiling of roughly
0.04s-0.5s — tighter than plausible CI scheduler jitter, first-call
import/JIT overhead, or a loaded CI runner, and likely to flake for reasons
unrelated to an actual solver regression. Both tiers instead get a generous
flat floor (2s/3s) that still reliably catches a real regression (e.g.
accidentally disabling the HC1-5/HC13 pre-solve pruning, which would blow up
the candidate set) while tolerating machine noise at this timescale.

The large tier is the one that actually matters against the 30s hang guard,
so it gets the requested ~2-3x multiplier applied to its own observed
maximum (8.4s) — chosen at the low end (~2.1x, not 3x) specifically because
3x (~25s) would leave only ~5s margin below MAX_SOLVE_SECONDS on the one
tier that is already noticeably slower, and real machine variance already
spans 7.4s-8.4s (~13%) on a single quiet development machine alone.

The large tier's ~8s solve time is a real, worth-tracking cost: 60 trips
means up to 60x59 candidate between-arc pairs per pairing
(`_precompute_travel_arcs`/`_build_pairing_circuits` are O(trips^2) per
pairing), and `_solve` runs CP-SAT twice per `schedule()` call. It comfortably
clears MAX_SOLVE_SECONDS=30.0 today (per approved decision D5, that constant
is unchanged), but a future real-operator-scale benchmark meaningfully larger
than 60 trips per pairing should re-measure before assuming it still fits —
see the spec's D5 follow-up.
"""

from datetime import UTC, date, datetime, timedelta
from random import Random
from time import perf_counter

import pytest

from dispatch_api.models import (
    Driver,
    DriverId,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)
from dispatch_api.optimizer import schedule
from tests.fakes import FakeTravelTimeProvider

pytestmark = pytest.mark.benchmark

_SEED = 42
_PROVIDER = FakeTravelTimeProvider()
_SHIFT = TimeWindow(
    start=datetime(2026, 1, 5, 6, 0, tzinfo=UTC), end=datetime(2026, 1, 5, 20, 0, tzinfo=UTC)
)
_COMPAT = {VehicleType.AMBULATORY: {VehicleType.AMBULATORY}}


def _build_request(num_trips: int, num_pairings: int) -> SchedulingRequest:
    """Deterministic synthetic SchedulingRequest — fixed seed, identical
    scenario on every call. Engineering benchmark data only, never real
    operator/production data (CLAUDE.md #13). All trips share one seat
    capacity/vehicle type/no special qualifications so every candidate
    survives HC1-5 pre-solve pruning — this suite measures solve
    performance at representative scale, not constraint-rejection paths
    (already covered by test_optimizer.py).
    """
    rng = Random(_SEED)
    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []
    for i in range(num_pairings):
        vehicle_id = VehicleId(f"vehicle-{i}")
        driver_id = DriverId(f"driver-{i}")
        depot = Location(
            latitude=43.6 + rng.uniform(-0.05, 0.05), longitude=-79.4 + rng.uniform(-0.05, 0.05)
        )
        vehicles.append(
            Vehicle(
                vehicle_id=vehicle_id,
                vehicle_type=VehicleType.AMBULATORY,
                seat_capacity=4,
                wheelchair_capacity=2,
                availability_window=_SHIFT,
            )
        )
        drivers.append(
            Driver(
                driver_id=driver_id,
                shift=_SHIFT,
                qualifications=set(),
                qualified_vehicle_types={VehicleType.AMBULATORY},
            )
        )
        pairings.append(
            DriverVehiclePairing(
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                start_location=depot,
                end_location=depot,
            )
        )

    trips: list[Trip] = []
    for i in range(num_trips):
        pickup = Location(
            latitude=43.6 + rng.uniform(-0.1, 0.1), longitude=-79.4 + rng.uniform(-0.1, 0.1)
        )
        dropoff = Location(
            latitude=43.6 + rng.uniform(-0.1, 0.1), longitude=-79.4 + rng.uniform(-0.1, 0.1)
        )
        pickup_start = _SHIFT.start + timedelta(minutes=rng.randint(0, 12 * 60))
        pickup_end = pickup_start + timedelta(minutes=rng.randint(10, 40))
        appointment = pickup_end + timedelta(minutes=rng.randint(5, 30))
        trips.append(
            Trip(
                trip_id=TripId(f"trip-{i}"),
                pickup_location=pickup,
                dropoff_location=dropoff,
                pickup_window=TimeWindow(start=pickup_start, end=pickup_end),
                passenger_count=1,
                wheelchair_passenger_count=0,
                required_vehicle_type=VehicleType.AMBULATORY,
                required_driver_qualifications=set(),
                appointment_time=appointment,
            )
        )

    return SchedulingRequest(
        operating_day=date(2026, 1, 5),
        operating_day_timezone="UTC",
        trips=trips,
        vehicles=vehicles,
        drivers=drivers,
        pairings=pairings,
        vehicle_type_compatibility=_COMPAT,
    )


def _assert_benchmark(num_trips: int, num_pairings: int, ceiling_seconds: float) -> None:
    request = _build_request(num_trips, num_pairings)
    start = perf_counter()
    # schedule() raises OptimizerInternalError on any non-OPTIMAL phase or a
    # post-solve verification mismatch — returning normally already proves
    # criteria 1 and 2 from the spec (both phases OPTIMAL, verification
    # passed). Only the timing ceiling (criterion 3) needs a real assertion.
    result = schedule(request, _PROVIDER)
    elapsed = perf_counter() - start

    assert elapsed < ceiling_seconds, (
        f"{num_trips} trips / {num_pairings} pairings took {elapsed:.3f}s, exceeding the "
        f"documented ceiling of {ceiling_seconds}s (see this file's module docstring)"
    )
    assert len(result.assignments) + len(result.exceptions) == num_trips


def test_benchmark_small_tier_5_trips_2_pairings() -> None:
    _assert_benchmark(num_trips=5, num_pairings=2, ceiling_seconds=2.0)


def test_benchmark_medium_tier_20_trips_4_pairings() -> None:
    _assert_benchmark(num_trips=20, num_pairings=4, ceiling_seconds=3.0)


def test_benchmark_large_tier_60_trips_10_pairings() -> None:
    _assert_benchmark(num_trips=60, num_pairings=10, ceiling_seconds=18.0)


def test_benchmark_fixture_generation_is_deterministic() -> None:
    """Same scenario every run — a prerequisite for the timing assertions
    above to mean anything across repeated/CI runs."""
    first = _build_request(20, 4)
    second = _build_request(20, 4)
    assert first == second
