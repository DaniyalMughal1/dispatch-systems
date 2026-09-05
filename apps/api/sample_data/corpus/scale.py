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
