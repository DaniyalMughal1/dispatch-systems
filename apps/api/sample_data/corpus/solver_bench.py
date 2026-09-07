"""Solver benchmark ladder with model-size diagnostics (dense-demand scalability stage).

    cd apps/api && uv run python -m sample_data.corpus.solver_bench [--out results.jsonl]
                                                                  [--only dense,spread,cordeau,manhattan]

One row per case: trips, pairings, statically eligible (trip, pairing) pairs, assignment
variables, between-arcs considered vs kept (pruning %), CP-SAT variables/constraints, build
time, phase A/B solve time, status, objective, bound, coverage, validator result, peak RSS.
Public cases skip silently when their inputs are not downloaded. Correctness is never relaxed:
a case that exceeds MAX_SOLVE_SECONDS is reported with its status and bound.
"""

import argparse
import json
import resource
import sys
import time
from collections.abc import Callable

from dispatch_api import optimizer
from dispatch_api.independent_validator import validate_schedule

from .scale import dense_window_scenario, scale_scenario
from .scenario import Scenario

HEADER = (
    "| Case | Trips | Pairings | Eligible | Assign vars | Arcs considered | Arcs kept | Pruned | "
    "CP vars | CP constraints | Build | Solve A | Solve B | Status | Objective | Bound | "
    "Scheduled | Validator | RSS |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
)


def _rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024


def run_case(name: str, scenario: Scenario) -> dict[str, object]:
    provider = scenario.travel_time_provider
    started = time.perf_counter()
    status = "OPTIMAL"
    scheduled: int | None = None
    valid: bool | None = None
    try:
        result = optimizer.schedule(scenario.request, provider)
        scheduled = len(result.assignments)
        valid = validate_schedule(scenario.request, result, scenario.provider()).valid
    except optimizer.OptimizerInternalError:
        status = "FAILED"
    wall = time.perf_counter() - started
    d = optimizer._LAST_DIAGNOSTICS
    assert d is not None
    if status == "FAILED":
        status = f"{d.phase_a_status or '?'}/{d.phase_b_status or '-'}"
    considered = d.between_arcs_considered
    pruned_pct = 0.0 if considered == 0 else 100.0 * (considered - d.between_arcs_kept) / considered
    return {
        "case": name,
        "trips": d.trips,
        "pairings": d.pairings,
        "eligible_pairs": d.statically_eligible_pairs,
        "assignment_variables": d.assignment_variables,
        "between_considered": considered,
        "between_kept": d.between_arcs_kept,
        "pruned_pct": round(pruned_pct, 1),
        "pruned_by_rule": dict(d.pruned),
        "depot_out_kept": d.depot_out_arcs_kept,
        "depot_in_kept": d.depot_in_arcs_kept,
        "travel_lookups": d.travel_lookups,
        "symmetry_groups": d.symmetry_groups,
        "symmetry_constraints": d.symmetry_constraints,
        "cp_variables": d.cp_variables,
        "cp_constraints": d.cp_constraints,
        "build_seconds": round(d.build_seconds, 3),
        "phase_a_seconds": round(d.phase_a_seconds, 3),
        "phase_b_seconds": round(d.phase_b_seconds, 3),
        "status": status,
        "phase_a_status": d.phase_a_status,
        "phase_a_objective": d.phase_a_objective,
        "phase_a_bound": d.phase_a_bound,
        "phase_b_objective": d.phase_b_objective,
        "phase_b_bound": d.phase_b_bound,
        "scheduled": scheduled,
        "validator_valid": valid,
        "wall_seconds": round(wall, 3),
        "rss_mb": round(_rss_mb()),
    }


def row(r: dict[str, object]) -> str:
    def f(v: object) -> str:
        if v is None:
            return "-"
        if isinstance(v, float):
            return f"{v:.0f}"
        return str(v)

    scheduled = "-" if r["scheduled"] is None else f"{r['scheduled']}/{r['trips']}"
    valid = {None: "-", True: "valid", False: "INVALID"}[r["validator_valid"]]  # type: ignore[index]
    return (
        f"| {r['case']} | {r['trips']} | {r['pairings']} | {r['eligible_pairs']} | "
        f"{r['assignment_variables']} | {r['between_considered']} | {r['between_kept']} | "
        f"{r['pruned_pct']}% | {r['cp_variables']} | {r['cp_constraints']} | "
        f"{r['build_seconds']}s | {r['phase_a_seconds']}s | {r['phase_b_seconds']}s | "
        f"{r['status']} | {f(r['phase_a_objective'])} | {f(r['phase_a_bound'])} | "
        f"{scheduled} | {valid} | {r['rss_mb']} MB |"
    )


def cases(only: set[str]) -> list[tuple[str, Callable[[], Scenario]]]:
    out: list[tuple[str, Callable[[], Scenario]]] = []
    if "dense" in only:
        for trips, pairings in ((10, 2), (16, 4), (20, 4), (25, 5), (40, 8)):
            out.append(
                (
                    f"dense {trips}/{pairings}",
                    lambda t=trips, p=pairings: dense_window_scenario(t, p),
                )
            )
    if "spread" in only:
        for trips in (25, 50, 75, 100, 200):
            out.append((f"spread {trips}", lambda t=trips: scale_scenario(t)))
    if "cordeau" in only:
        from .benchmarks import cordeau

        for name in ("a2-16", "a4-32", "a6-60", "b4-40", "pr02", "pr07"):
            if (cordeau.DATA_DIR / name).exists():
                out.append((f"cordeau {name}", lambda n=name: cordeau.to_scenario(cordeau.load(n))))
    if "manhattan" in only:
        from .real_demand import manhattan

        if manhattan.available():
            for trips, pairings in ((12, 4), (16, 4), (20, 4), (40, 8)):
                out.append(
                    (
                        f"manhattan {trips}/{pairings}",
                        lambda t=trips, p=pairings: manhattan.build_scenario(
                            max_trips=t, max_vehicles=p
                        ),
                    )
                )
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--only", default="dense,spread,cordeau,manhattan")
    args = parser.parse_args(argv[1:])
    only = set(args.only.split(","))
    print(HEADER)
    records: list[dict[str, object]] = []
    for name, build in cases(only):
        record = run_case(name, build())
        records.append(record)
        print(row(record), flush=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
