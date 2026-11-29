"""The Envelope: recorded solver runs that show where the exact solver proves optimality.

`RUNS` transcribes the 21 runs of docs/STRESS_TEST_MATRIX.md section 11.10 (shipped solver-profile
selector, single worker, fixed seed, 30 s guard per phase, one development machine, 2026-09-06),
with the section 11.6 "before the selector" status where that section records one. A test parses
the markdown table and fails if this transcription drifts from it.

`verify` re-runs the two headline results on the current machine and records what happened:

    uv run python -m demo_site.envelope verify   # needs the Cordeau inputs downloaded
"""

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SOURCE = "docs/STRESS_TEST_MATRIX.md §11.10 (shipped selector) and §11.6 (before the selector)"
VERIFICATION_FILE = Path(__file__).parent / "data" / "envelope_verification.json"

FAMILIES = {
    "spread": {
        "label": "Synthetic spread-out day",
        "detail": "Two demand bands (06:00-11:00, 13:00-18:00), 15-45 minute pickup windows.",
        "data": "SYNTHETIC",
    },
    "sample": {
        "label": "Repository sample day",
        "detail": "The synthetic sample datasets in sample-data/ (normal, pilot, shadow, stress).",
        "data": "SYNTHETIC",
    },
    "cordeau": {
        "label": "Cordeau DARP benchmark",
        "detail": "Public dial-a-ride instances (Cordeau 2006, Cordeau-Laporte 2003), full-day "
        "windows, adapted to this model (no shared rides) with synthetic wheelchair enrichment.",
        "data": "PUBLIC BENCHMARK + SYNTHETIC ENRICHMENT",
    },
    "dense": {
        "label": "Synthetic one-window day",
        "detail": "Every pickup requested inside the same 15-minute window, 5-15 minute legs.",
        "data": "SYNTHETIC",
    },
    "manhattan": {
        "label": "Manhattan taxi demand",
        "detail": "Real NYC TLC request times and stops (Manhattan Dial-a-Ride Benchmark, "
        "CC BY 4.0, doi:10.5281/zenodo.20452171), OSRM durations, synthetic fleet; one "
        "15-minute window.",
        "data": "PUBLIC DATA + SYNTHETIC FLEET",
    },
}


@dataclass(frozen=True)
class Run:
    run_id: str
    family: str
    label: str
    trips: int
    pairings: int
    mutual_pair_ratio: float | None
    profile: str  # STANDARD_EXACT | DENSE_EXACT
    proven_optimal: bool
    scheduled: int  # SO1 value: proven maximum if proven_optimal, best found at the guard otherwise
    bound: int | None  # SO1 upper bound at the guard when not proven
    seconds: float | None  # build + phase A + phase B, only when proven
    before_selector: str | None = None


RUNS: tuple[Run, ...] = (
    Run("spread-25", "spread", "Spread 25/4", 25, 4, 0.010, "STANDARD_EXACT", True, 17, None, 0.06),
    Run("spread-50", "spread", "Spread 50/8", 50, 8, 0.004, "STANDARD_EXACT", True, 49, None, 5.6),
    Run(
        "spread-60", "spread", "Spread 60/10", 60, 10, 0.003, "STANDARD_EXACT", True, 51, None, 14.5
    ),
    Run(
        "spread-75", "spread", "Spread 75/12", 75, 12, 0.000, "STANDARD_EXACT", True, 63, None, 19.1
    ),
    Run(
        "spread-100",
        "spread",
        "Spread 100/17",
        100,
        17,
        0.002,
        "STANDARD_EXACT",
        False,
        96,
        99,
        None,
    ),
    Run(
        "sample-normal",
        "sample",
        "normal 30/6",
        30,
        6,
        0.044,
        "STANDARD_EXACT",
        True,
        30,
        None,
        0.3,
    ),
    Run(
        "sample-pilot", "sample", "pilot 23/6", 23, 6, 0.070, "STANDARD_EXACT", True, 22, None, 0.15
    ),
    Run(
        "sample-shadow",
        "sample",
        "shadow 42/8",
        42,
        8,
        0.037,
        "STANDARD_EXACT",
        True,
        39,
        None,
        1.5,
    ),
    Run(
        "sample-stress",
        "sample",
        "stress 60/12",
        60,
        12,
        0.004,
        "STANDARD_EXACT",
        True,
        60,
        None,
        17.9,
    ),
    Run(
        "cordeau-a6-60",
        "cordeau",
        "Cordeau a6-60",
        60,
        6,
        0.000,
        "STANDARD_EXACT",
        True,
        60,
        None,
        14.3,
    ),
    Run(
        "cordeau-a8-96",
        "cordeau",
        "Cordeau a8-96",
        96,
        8,
        0.000,
        "STANDARD_EXACT",
        True,
        96,
        None,
        31.3,
    ),
    Run(
        "cordeau-pr02",
        "cordeau",
        "Cordeau pr02",
        48,
        5,
        0.046,
        "STANDARD_EXACT",
        True,
        48,
        None,
        4.7,
    ),
    Run(
        "dense-16",
        "dense",
        "One window 16/4",
        16,
        4,
        0.275,
        "DENSE_EXACT",
        True,
        12,
        None,
        1.6,
        "proven in 3.8 s",
    ),
    Run(
        "dense-20",
        "dense",
        "One window 20/4",
        20,
        4,
        0.137,
        "DENSE_EXACT",
        True,
        12,
        None,
        1.7,
        "proven in 0.5 s",
    ),
    Run(
        "dense-24",
        "dense",
        "One window 24/6",
        24,
        6,
        None,
        "DENSE_EXACT",
        True,
        13,
        None,
        0.9,
        "not proven at the guard",
    ),
    Run(
        "dense-25",
        "dense",
        "One window 25/5",
        25,
        5,
        0.227,
        "DENSE_EXACT",
        True,
        15,
        None,
        12.9,
        "not proven at the guard (found 15, bound 25)",
    ),
    Run(
        "dense-40",
        "dense",
        "One window 40/8",
        40,
        8,
        0.250,
        "DENSE_EXACT",
        False,
        20,
        40,
        None,
        "not proven at the guard (found 22, bound 41)",
    ),
    Run(
        "manhattan-12",
        "manhattan",
        "Manhattan 12/4",
        12,
        4,
        0.460,
        "DENSE_EXACT",
        True,
        11,
        None,
        1.0,
        "proven in 0.4 s",
    ),
    Run(
        "manhattan-16",
        "manhattan",
        "Manhattan 16/4",
        16,
        4,
        0.545,
        "DENSE_EXACT",
        True,
        11,
        None,
        11.3,
        "not proven at the guard (found 11, bound 18)",
    ),
    Run(
        "manhattan-20",
        "manhattan",
        "Manhattan 20/4",
        20,
        4,
        0.377,
        "DENSE_EXACT",
        True,
        11,
        None,
        26.0,
        "not proven at the guard (found 11, bound 22, also after 180 s)",
    ),
    Run(
        "manhattan-40",
        "manhattan",
        "Manhattan 40/8",
        40,
        8,
        0.416,
        "DENSE_EXACT",
        False,
        20,
        38,
        None,
        "not proven at the guard (found 22, bound 39)",
    ),
)


def payload() -> dict[str, Any]:
    verification: Any = None
    if VERIFICATION_FILE.exists():
        verification = json.loads(VERIFICATION_FILE.read_text())
    return {
        "schema": "dispatch-demo-envelope/v1",
        "source": SOURCE,
        "recorded": "2026-09-06, one development machine (docs/STRESS_TEST_MATRIX.md §11)",
        "conditions": {
            "workers": 1,
            "seed": 0,
            "guard_seconds_per_phase": 30.0,
            "selector_threshold": 0.09,
            "seconds_measure": "build + phase A (SO1) + phase B (SO2), wall clock",
            "not_proven_meaning": "phase A reached the 30 s guard without proving the maximum; "
            "the product returns no schedule (OptimizerInternalError)",
        },
        "families": FAMILIES,
        "runs": [asdict(run) for run in RUNS],
        "verification": verification,
    }


def _run_one(name: str, scenario: Any) -> dict[str, Any]:
    from dispatch_api import optimizer
    from dispatch_api.optimizer import OptimizerInternalError

    started = time.perf_counter()
    try:
        result = optimizer.schedule(scenario.request, scenario.travel_time_provider)
        outcome = f"OPTIMAL {len(result.assignments)}/{len(scenario.request.trips)}"
    except OptimizerInternalError:
        outcome = "OptimizerInternalError (no schedule returned)"
    seconds = time.perf_counter() - started
    d = optimizer._LAST_DIAGNOSTICS  # noqa: SLF001 - read-only, as the benchmarks do
    assert d is not None
    return {
        "run_id": name,
        "trips": len(scenario.request.trips),
        "pairings": len(scenario.request.pairings),
        "outcome": outcome,
        "profile": d.solver_profile,
        "mutual_pair_ratio": round(d.mutual_pair_ratio, 3),
        "phase_a": {
            "status": d.phase_a_status,
            "objective": d.phase_a_objective,
            "bound": d.phase_a_bound,
            "seconds": round(d.phase_a_seconds, 2),
        },
        "phase_b": {
            "status": d.phase_b_status,
            "objective": d.phase_b_objective,
            "seconds": round(d.phase_b_seconds, 2),
        },
        "build_seconds": round(d.build_seconds, 2),
        "wall_seconds": round(seconds, 1),
    }


def verify() -> None:
    from sample_data.corpus.benchmarks import cordeau
    from sample_data.corpus.scale import dense_window_scenario

    from .build import git_commit
    from .export import machine_label

    runs = [
        _run_one("cordeau-a8-96", cordeau.to_scenario(cordeau.load("a8-96"))),
        _run_one("dense-40", dense_window_scenario(40, 8)),
    ]
    VERIFICATION_FILE.write_text(
        json.dumps(
            {
                "verified_at": datetime.now(UTC).strftime("%Y-%m-%d"),
                "engine_commit": git_commit(),
                "machine": machine_label(),
                "runs": runs,
            },
            indent=1,
        )
        + "\n"
    )
    for run in runs:
        print(json.dumps(run))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["verify"])
    parser.parse_args(argv)
    verify()
    return 0


if __name__ == "__main__":
    sys.exit(main())
