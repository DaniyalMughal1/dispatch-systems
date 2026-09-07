"""E. Scale ladder -- increasingly large synthetic days to find the practical V1 envelope.

    cd apps/api && uv run python -m sample_data.corpus.scale [--levels 10,25,50,100,200,500]
                                                          [--budget-seconds 600]

Prints one Markdown row per level: trips, pairings, travel pairs requested, generate wall time,
solver outcome (OPTIMAL or the OptimizerInternalError text), scheduled/unscheduled, validator
wall time, explanation wall time, peak RSS. Correctness is never relaxed to hit a number: a
level that exceeds MAX_SOLVE_SECONDS is reported as such, not tuned.
"""

import argparse
import resource
import sys
import time
from dataclasses import dataclass

from dispatch_api.explanations import explain_result
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.optimizer import OptimizerInternalError, schedule
from dispatch_api.validation import validate_scheduling_request

from .generative import generate, scale_profile
from .providers import PlanarTravelTimeProvider
from .scenario import Scenario

DEFAULT_LEVELS: tuple[int, ...] = (10, 25, 50, 100, 200, 500)


def pairings_for(trips: int) -> int:
    return max(2, round(trips / 6))


def scale_scenario(trips: int, *, seed: int = 1) -> Scenario:
    return generate(seed, scale_profile(trips, pairings_for(trips)))


@dataclass(frozen=True)
class LevelResult:
    trips: int
    pairings: int
    travel_pairs: int
    generate_seconds: float
    status: str
    scheduled: int
    unscheduled: int
    validator_seconds: float | None
    validator_valid: bool | None
    explain_seconds: float | None
    peak_rss_mb: float

    def row(self) -> str:
        v = "-" if self.validator_seconds is None else f"{self.validator_seconds:.3f}s"
        e = "-" if self.explain_seconds is None else f"{self.explain_seconds:.2f}s"
        valid = (
            "-"
            if self.validator_valid is None
            else ("valid" if self.validator_valid else "INVALID")
        )
        return (
            f"| {self.trips} | {self.pairings} | {self.travel_pairs} | "
            f"{self.generate_seconds:.2f}s | "
            f"{self.status} | {self.scheduled}/{self.trips} | {v} ({valid}) | {e} | "
            f"{self.peak_rss_mb:.0f} MB |"
        )


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024


def run_level(trips: int, *, seed: int = 1, explain: bool = True) -> LevelResult:
    scenario = scale_scenario(trips, seed=seed)
    provider = scenario.travel_time_provider
    assert isinstance(provider, PlanarTravelTimeProvider)
    assert not validate_scheduling_request(scenario.request)
    started = time.perf_counter()
    try:
        result = schedule(scenario.request, provider)
    except OptimizerInternalError as exc:
        return LevelResult(
            trips,
            len(scenario.request.pairings),
            len(set(provider.calls)),
            time.perf_counter() - started,
            f"OptimizerInternalError: {str(exc)[:80]}",
            0,
            trips,
            None,
            None,
            None,
            _peak_rss_mb(),
        )
    generate_seconds = time.perf_counter() - started
    travel_pairs = len(set(provider.calls))
    started = time.perf_counter()
    validation = validate_schedule(scenario.request, result, provider)
    validator_seconds = time.perf_counter() - started
    explain_seconds: float | None = None
    if explain:
        started = time.perf_counter()
        explain_result(scenario.request, result, provider)
        explain_seconds = time.perf_counter() - started
    return LevelResult(
        trips,
        len(scenario.request.pairings),
        travel_pairs,
        generate_seconds,
        "OPTIMAL",
        len(result.assignments),
        len(result.exceptions),
        validator_seconds,
        validation.valid,
        explain_seconds,
        _peak_rss_mb(),
    )


def dense_window_scenario(trips: int, pairings: int, *, seed: int = 3) -> Scenario:
    """Every trip requests pickup inside the same 15-minute window (the shape of a real
    Manhattan taxi slice: consecutive requests arrive seconds apart). This is the regime where
    SO1's optimality proof stops fitting in MAX_SOLVE_SECONDS long before the spread-out ladder
    does; see docs/STRESS_TEST_MATRIX.md, "Dense-window envelope". SYNTHETIC."""
    from datetime import timedelta
    from random import Random

    from .builders import Fleet, Plane, at, request, trip, window
    from .provenance import synthetic_provenance
    from .scenario import Category, Expectation

    rng = Random(f"dense:{trips}:{pairings}:{seed}")
    plane = Plane()
    fleet = Fleet()
    for i in range(pairings):
        fleet.add(f"p{i}", plane.loc(rng.uniform(-3, 3), rng.uniform(-3, 3), f"depot{i}"))
    day = []
    for i in range(trips):
        start = at(7) + timedelta(seconds=rng.randint(0, 60))
        day.append(
            trip(
                f"t{i:02d}",
                plane.loc(rng.uniform(-3, 3), rng.uniform(-3, 3), f"p{i}"),
                plane.loc(rng.uniform(-3, 3), rng.uniform(-3, 3), f"d{i}"),
                window(start, start + timedelta(minutes=15)),
            )
        )
    name = f"scale/dense-window-{trips}x{pairings}"
    return Scenario(
        name=name,
        category=Category.SCALE,
        purpose=f"{trips} trips in one 15-minute window on {pairings} pairings, 5-15 min legs.",
        request=request(day, fleet),
        travel_time_provider=plane.provider(meters_per_second=6.0),
        provenance=synthetic_provenance(name),
        challenges=frozenset({"SO1", "HC9", "DETERMINISM"}),
        expect=Expectation(),
    )


def run_scenario_level(scenario: Scenario, *, explain: bool = False) -> LevelResult:
    provider = scenario.travel_time_provider
    assert isinstance(provider, PlanarTravelTimeProvider)
    trips = len(scenario.request.trips)
    started = time.perf_counter()
    try:
        result = schedule(scenario.request, provider)
    except OptimizerInternalError as exc:
        return LevelResult(
            trips,
            len(scenario.request.pairings),
            len(set(provider.calls)),
            time.perf_counter() - started,
            f"OptimizerInternalError: {str(exc)[:80]}",
            0,
            trips,
            None,
            None,
            None,
            _peak_rss_mb(),
        )
    generate_seconds = time.perf_counter() - started
    started = time.perf_counter()
    validation = validate_schedule(scenario.request, result, provider)
    validator_seconds = time.perf_counter() - started
    explain_seconds: float | None = None
    if explain:
        started = time.perf_counter()
        explain_result(scenario.request, result, provider)
        explain_seconds = time.perf_counter() - started
    return LevelResult(
        trips,
        len(scenario.request.pairings),
        len(set(provider.calls)),
        generate_seconds,
        "OPTIMAL",
        len(result.assignments),
        len(result.exceptions),
        validator_seconds,
        validation.valid,
        explain_seconds,
        _peak_rss_mb(),
    )


HEADER = (
    "| Trips | Pairings | Travel pairs | Generate | Solver | Scheduled | Validator | Explain "
    "| Peak RSS |\n"
    "|---|---|---|---|---|---|---|---|---|"
)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", default=",".join(str(x) for x in DEFAULT_LEVELS))
    parser.add_argument("--budget-seconds", type=float, default=900.0)
    parser.add_argument("--no-explain", action="store_true")
    args = parser.parse_args(argv[1:])
    levels = [int(x) for x in args.levels.split(",")]
    print(HEADER)
    spent = 0.0
    for trips in levels:
        if spent > args.budget_seconds:
            print(f"| {trips} | - | - | skipped: budget {args.budget_seconds:.0f}s | | | | | |")
            continue
        started = time.perf_counter()
        print(run_level(trips, explain=not args.no_explain).row(), flush=True)
        spent += time.perf_counter() - started
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
