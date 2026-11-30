"""Run the real engine and serialize its outputs into the website's data contract.

`solve()` is the only way the demo produces a schedule:

1. `dispatch_api.optimizer.schedule()` is called once on its own, solely to read
   `SolveDiagnostics` (model size, solver profile, per-phase status/objective/bound/seconds), the
   way the benchmark harness does. Its result is not shown.
2. `dispatch_api.services.simulate_schedule()` then runs the product pipeline (IV1-IV9, CP-SAT,
   independent validator, explanations, fingerprints). Its result is what the site shows.
3. The two schedules are asserted equal, which also re-proves determinism on every build.

Every number the site displays about a proposal is taken from these objects. Derived timeline
segments (travel, waiting, rider aboard) are computed from the proposal's own assignments and the
same travel provider the engine used; they are presentation, never decisions.
"""

import dataclasses
import platform
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version as package_version
from typing import Any

from dispatch_api import optimizer
from dispatch_api.explanations import ScheduledFactCode
from dispatch_api.models import SchedulingRequest
from dispatch_api.overrides import OverrideChangeFact
from dispatch_api.services import (
    OBJECTIVE_SET_IDENTIFIER,
    ProposalComparison,
    ScheduleCommand,
    SimulationResult,
    compare_proposals,
    compute_proposal_metrics,
    simulate_schedule,
)
from dispatch_api.services.fingerprint import FINGERPRINT_SCHEMA_VERSION

from .codec import encode_assignment
from .lanes import lane_segments
from .travel import MatrixTravelTimeProvider

Json = dict[str, Any]
CONTRACT_SCHEMA = "dispatch-demo/v1"


@dataclass(frozen=True)
class SolveRun:
    request: SchedulingRequest
    result: SimulationResult
    diagnostics: optimizer.SolveDiagnostics
    pipeline_seconds: float
    solved_at: datetime


def solve(request: SchedulingRequest, provider: MatrixTravelTimeProvider) -> SolveRun:
    direct = optimizer.schedule(request, provider)
    diagnostics = optimizer._LAST_DIAGNOSTICS  # noqa: SLF001 - read-only, as the benchmarks do
    assert diagnostics is not None
    diagnostics = dataclasses.replace(diagnostics, pruned=dict(diagnostics.pruned))
    started = time.perf_counter()
    result = simulate_schedule(ScheduleCommand(request=request), provider)
    pipeline_seconds = time.perf_counter() - started
    if result.schedule != direct:
        raise AssertionError("the service pipeline and the direct solve disagree (non-determinism)")
    return SolveRun(request, result, diagnostics, pipeline_seconds, datetime.now(UTC))


def machine_label() -> str:
    brand = ""
    if platform.system() == "Darwin":
        try:
            brand = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            brand = ""
    return f"{brand or platform.processor() or platform.machine()} · {platform.system()}"


def engine_versions() -> Json:
    return {
        "python": platform.python_version(),
        "ortools": package_version("ortools"),
        "objective_set": OBJECTIVE_SET_IDENTIFIER,
        "fingerprint_schema": FINGERPRINT_SCHEMA_VERSION,
    }


def solver_json(run: SolveRun) -> Json:
    d = run.diagnostics
    return {
        # schedule() raises OptimizerInternalError unless BOTH phases reach OPTIMAL, so every
        # proposal that exists is proven optimal for SO1 then SO2. The per-phase status below is
        # the solver's own report, kept so the site never has to assume it.
        "status": "OPTIMAL" if d.phase_a_status == d.phase_b_status == "OPTIMAL" else "NOT_PROVEN",
        "profile": d.solver_profile,
        "mutual_pair_ratio": round(d.mutual_pair_ratio, 4),
        "phase_a": {
            "objective": "maximize scheduled trips (SO1)",
            "status": d.phase_a_status,
            "value": d.phase_a_objective,
            "bound": d.phase_a_bound,
            "seconds": round(d.phase_a_seconds, 3),
        },
        "phase_b": {
            "objective": "minimize total appointment lateness in seconds (SO2), SO1 held fixed",
            "status": d.phase_b_status,
            "value": d.phase_b_objective,
            "bound": d.phase_b_bound,
            "seconds": round(d.phase_b_seconds, 3),
        },
        "build_seconds": round(d.build_seconds, 3),
        "pipeline_seconds": round(run.pipeline_seconds, 3),
        "model": {
            "trips": d.trips,
            "pairings": d.pairings,
            "candidate_pairs": d.trips * d.pairings,
            "eligible_pairs": d.statically_eligible_pairs,
            "assignment_variables": d.assignment_variables,
            "between_arcs_considered": d.between_arcs_considered,
            "between_arcs_kept": d.between_arcs_kept,
            "travel_lookups": d.travel_lookups,
            "pruned": dict(sorted(d.pruned.items())),
            "symmetry_groups": d.symmetry_groups,
            "cp_variables": d.cp_variables,
            "cp_constraints": d.cp_constraints,
        },
        "workers": optimizer.STANDARD_EXACT.num_search_workers,
        "seed": optimizer.OPTIMIZER_RANDOM_SEED,
        "guard_seconds_per_phase": optimizer.MAX_SOLVE_SECONDS,
    }


def lanes_json(run: SolveRun, provider: MatrixTravelTimeProvider) -> tuple[list[Json], set[str]]:
    return lane_segments(run.request, run.result.schedule.assignments, provider)


def proposal_json(
    run: SolveRun, provider: MatrixTravelTimeProvider, *, proposal_id: str, source: str
) -> tuple[Json, set[str]]:
    result = run.result
    lateness_by_trip: dict[str, int | None] = {}
    facts_by_trip: dict[str, list[str]] = {}
    for explanation in result.explanation.assignment_explanations:
        facts_by_trip[explanation.trip_id] = [f.code.value for f in explanation.facts]
        for fact in explanation.facts:
            if fact.code is ScheduledFactCode.APPOINTMENT_LATENESS:
                lateness_by_trip[explanation.trip_id] = fact.lateness_seconds
    assignments = []
    for a in result.schedule.assignments:
        item = encode_assignment(a)
        item["lateness_seconds"] = lateness_by_trip.get(a.trip_id)
        item["facts"] = facts_by_trip.get(a.trip_id, [])
        assignments.append(item)
    unscheduled = []
    for exception_explanation in result.explanation.exception_explanations:
        unscheduled.append(
            {
                "trip": exception_explanation.trip_id,
                "reasons": [
                    {
                        "code": r.code.value,
                        "vehicle": r.candidate_vehicle_id,
                        "driver": r.candidate_driver_id,
                        "violation": None
                        if r.source_violation is None
                        else {
                            "type": r.source_violation.constraint_type.value,
                            "message": r.source_violation.message,
                        },
                    }
                    for r in exception_explanation.reasons
                ],
            }
        )
    lanes, legs = lanes_json(run, provider)
    metrics = compute_proposal_metrics(result.schedule, result.explanation)
    validation = result.validation
    body = {
        "id": proposal_id,
        "source": source,
        "solved_at": run.solved_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_fingerprint": result.metadata.input_fingerprint,
        "proposal_fingerprint": result.metadata.proposal_fingerprint,
        "objective_set": result.metadata.objective_set,
        "travel": dataclasses.asdict(provider.describe()),
        "solver": solver_json(run),
        "validation": {
            "valid": validation.valid,
            "violations": [
                {"code": v.code.value, "trip": v.trip_id, "message": v.message}
                for v in validation.violations
            ],
            "assignments_checked": len(result.schedule.assignments),
            "pairings_checked": len({a.vehicle_id for a in result.schedule.assignments}),
        },
        "metrics": dataclasses.asdict(metrics),
        "assignments": assignments,
        "unscheduled": unscheduled,
        "lanes": lanes,
    }
    return body, legs


def comparison_json(comparison: ProposalComparison) -> Json:
    def metrics(m: Any) -> Json:
        return dataclasses.asdict(m)

    delta = comparison.metrics
    return {
        "comparable_for_objective_preference": (
            comparison.compatibility.comparable_for_objective_preference
        ),
        "compatibility_reasons": [r.value for r in comparison.compatibility.reasons],
        "preference": comparison.preference.preference.value,
        "decided_by": comparison.preference.decided_by,
        "baseline_metrics": metrics(delta.baseline),
        "candidate_metrics": metrics(delta.candidate),
        "changes": [
            {
                "trip": change.trip_id,
                "codes": [c.value for c in change.codes],
                "baseline": None
                if change.baseline_assignment is None
                else encode_assignment(change.baseline_assignment),
                "candidate": None
                if change.candidate_assignment is None
                else encode_assignment(change.candidate_assignment),
            }
            for change in comparison.assignment_changes
            if [c.value for c in change.codes] != ["unchanged"]
        ],
        "exception_changes": [
            {
                "trip": change.trip_id,
                "code": change.code.value,
                "baseline_reasons": sorted(r.value for r in change.baseline_reason_codes),
                "candidate_reasons": sorted(r.value for r in change.candidate_reason_codes),
            }
            for change in comparison.exception_changes
        ],
    }


def compare(baseline: SolveRun, candidate: SolveRun) -> Json:
    return comparison_json(compare_proposals(baseline.result, candidate.result))


def change_facts_json(facts: tuple[OverrideChangeFact, ...]) -> list[Json]:
    return [dataclasses.asdict(f) for f in facts]
