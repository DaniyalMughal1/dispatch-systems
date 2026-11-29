"""Precompute every proposal the static website shows, by running the real engine.

    cd apps/api
    uv run python -m demo_site.build            # writes apps/site/public/data and /engine

Needs no router and no network: travel times and road geometry are replayed from
`demo_site/data/` (recorded once with `python -m demo_site.record`). Output is deterministic
except for timing and timestamp fields; proposal fingerprints are reproducible.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dispatch_api.overrides import apply_manual_overrides

from . import envelope
from .challenge import evaluate, schedule_metrics
from .codec import encode_request, encode_trip
from .export import (
    CONTRACT_SCHEMA,
    SolveRun,
    change_facts_json,
    compare,
    engine_versions,
    machine_label,
    proposal_json,
    solve,
)
from .record import load_geometry, load_matrix, load_stops
from .scenario import Scenario, challenge_morning, late_booking_trips, toronto_day
from .travel import MatrixTravelTimeProvider, Stop, TravelMatrix
from .whatifs import WhatIf, catalogue, encode_change, late_booking_items

Json = dict[str, Any]
API_ROOT = Path(__file__).resolve().parents[1]
# apps/api -> apps/site/public. Resolved from the immediate parent so this module also imports
# where apps/api is the filesystem root's child (the live-solver container's /app).
DEFAULT_OUT = API_ROOT.parent / "site" / "public"

# Files the browser loads into Pyodide for the challenge. Copied verbatim; a test asserts that
# each copy is byte-identical to its source, so the browser runs the real validator.
ENGINE_FILES = (
    "src/dispatch_api/__init__.py",
    "src/dispatch_api/models.py",
    "src/dispatch_api/travel.py",
    "src/dispatch_api/constraints.py",
    "src/dispatch_api/independent_validator.py",
    "demo_site/__init__.py",
    "demo_site/travel.py",
    "demo_site/codec.py",
    "demo_site/lanes.py",
    "demo_site/challenge.py",
)


CODE_PATHSPECS = (":(glob)src/**/*.py", ":(glob)demo_site/**/*.py")


def git_commit() -> str:
    """The engine commit the data was produced from, marked when engine code is uncommitted.

    Only Python sources count (src/ and demo_site/); regenerated data files do not. A container
    without git can pass the commit in DEMO_ENGINE_COMMIT.
    """
    if os.environ.get("DEMO_ENGINE_COMMIT"):
        return os.environ["DEMO_ENGINE_COMMIT"]
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=API_ROOT
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", *CODE_PATHSPECS],
            capture_output=True,
            text=True,
            check=True,
            cwd=API_ROOT,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{sha[:12]}{'+uncommitted' if dirty else ''}"


def write_json(path: Path, payload: object) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, separators=(",", ":"), sort_keys=False)
    path.write_text(body + "\n")
    return len(body)


def scenario_json(
    scenario: Scenario, stops: dict[str, Stop], matrix: TravelMatrix, extra_trip_ids: set[str]
) -> Json:
    stop_id_of = {(s.lat, s.lng): s.stop_id for s in stops.values()}
    request = scenario.request
    idx = matrix.index()
    trips = []
    for trip in request.trips:
        a = stop_id_of[(trip.pickup_location.latitude, trip.pickup_location.longitude)]
        b = stop_id_of[(trip.dropoff_location.latitude, trip.dropoff_location.longitude)]
        trips.append(
            {
                "id": trip.trip_id,
                "ride_seconds": matrix.durations[idx[a]][idx[b]],
                "ride_meters": matrix.distances[idx[a]][idx[b]],
            }
        )
    used = set(scenario.stop_ids) | extra_trip_ids
    return {
        "id": scenario.scenario_id,
        "title": scenario.title,
        "operating_day": request.operating_day.isoformat(),
        "timezone": request.operating_day_timezone,
        "data_label": "Synthetic: riders, trips, appointments and fleet are invented.",
        "stops": [stops[s].__dict__ for s in sorted(used)],
        "fleet": [
            {
                "vehicle": unit.vehicle_id,
                "driver": f"D-{unit.vehicle_id}",
                "label": unit.label,
                "type": unit.vehicle_type.value,
                "seats": unit.seats,
                "wheelchair_positions": unit.wheelchair_positions,
                "depot": unit.depot,
                "returns_to_depot": unit.returns_to_depot,
            }
            for unit in scenario.fleet
        ],
        "trip_rides": trips,
        "request": encode_request(request, stop_id_of),
    }


def run_what_if(
    item: WhatIf,
    baseline: SolveRun,
    provider: MatrixTravelTimeProvider,
    new_trips: dict[str, Any],
) -> tuple[Json, SolveRun]:
    if item.operation == "new_request":
        assert item.new_trip_id is not None
        base = baseline.request
        derived = type(base)(
            operating_day=base.operating_day,
            operating_day_timezone=base.operating_day_timezone,
            trips=[*base.trips, new_trips[item.new_trip_id]],
            vehicles=list(base.vehicles),
            drivers=list(base.drivers),
            pairings=list(base.pairings),
            vehicle_type_compatibility={
                k: set(v) for k, v in base.vehicle_type_compatibility.items()
            },
        )
        facts: list[Json] = []
    else:
        applied = apply_manual_overrides(baseline.request, item.changes)
        if applied.derived_request is None:
            raise SystemExit(f"{item.what_if_id}: {applied.structural_errors}")
        derived = applied.derived_request
        facts = change_facts_json(applied.change_facts)
    run = solve(derived, provider)
    return {"change_facts": facts}, run


def copy_engine(out: Path, commit: str) -> None:
    """Copy the pure-Python engine files the in-browser validator runs, with their digests."""
    manifest = []
    engine_dir = out / "engine"
    if engine_dir.exists():
        shutil.rmtree(engine_dir)
    for rel in ENGINE_FILES:
        source = API_ROOT / rel
        target_rel = rel.removeprefix("src/")
        target = engine_dir / target_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        manifest.append(
            {"path": target_rel, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        )
    write_json(engine_dir / "manifest.json", {"files": manifest, "engine_commit": commit})


def build(out: Path, *, only_baseline: bool = False) -> None:
    started = time.perf_counter()
    stops_list = load_stops()
    stops = {s.stop_id: s for s in stops_list}
    matrix = load_matrix()
    geometry = load_geometry()
    provider = MatrixTravelTimeProvider(matrix, stops_list)
    data_dir = out / "data"
    if data_dir.exists():
        shutil.rmtree(data_dir)
    used_legs: set[str] = set()
    provenance = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine_commit": git_commit(),
        "machine": machine_label(),
        "engine": engine_versions(),
        "travel": {**matrix.source, **provider.describe().__dict__},
        "map_attribution": "© OpenStreetMap contributors",
        "data": "SYNTHETIC",
    }

    # ---- Dispatch a Day -------------------------------------------------------------------
    day = toronto_day(stops, matrix)
    new_trips = late_booking_trips(stops, matrix)
    new_trip_stops = {
        provider.stop_id_for(loc) or ""
        for t in new_trips.values()
        for loc in (t.pickup_location, t.dropoff_location)
    }
    stop_id_of = {(s.lat, s.lng): s.stop_id for s in stops_list}
    baseline = solve(day.request, provider)
    baseline_body, legs = proposal_json(
        baseline, provider, proposal_id="baseline", source="precomputed"
    )
    used_legs |= legs
    items = [] if only_baseline else catalogue(day.request) + late_booking_items(new_trips)
    index = []
    for item in items:
        extra, run = run_what_if(item, baseline, provider, new_trips)
        body, legs = proposal_json(run, provider, proposal_id=item.what_if_id, source="precomputed")
        used_legs |= legs
        body["what_if"] = {
            "id": item.what_if_id,
            "operation": item.operation,
            "title": item.title,
            "detail": item.detail,
            "changes": [encode_change(c) for c in item.changes],
            "new_trip": None
            if item.new_trip_id is None
            else encode_trip(new_trips[item.new_trip_id], stop_id_of),
            **extra,
        }
        body["comparison"] = compare(baseline, run)
        write_json(data_dir / "what-if" / f"{item.what_if_id}.json", body)
        m = body["comparison"]
        index.append(
            {
                "id": item.what_if_id,
                "operation": item.operation,
                "title": item.title,
                "detail": item.detail,
                "targets": sorted(
                    {
                        c.get("trip_id") or c.get("vehicle_id") or c.get("driver_id")
                        for c in body["what_if"]["changes"]
                    }
                    - {None}
                )
                or [item.new_trip_id],
                "scheduled": m["candidate_metrics"]["scheduled_count"],
                "scheduled_delta": m["candidate_metrics"]["scheduled_count"]
                - m["baseline_metrics"]["scheduled_count"],
                "lateness_delta_seconds": m["candidate_metrics"][
                    "total_appointment_lateness_seconds"
                ]
                - m["baseline_metrics"]["total_appointment_lateness_seconds"],
                "changed_trips": len(m["changes"]),
                "solve_seconds": round(
                    body["solver"]["phase_a"]["seconds"] + body["solver"]["phase_b"]["seconds"], 3
                ),
            }
        )
        print(
            f"  {item.what_if_id:<36} {index[-1]['scheduled']:>3} scheduled "
            f"({index[-1]['scheduled_delta']:+d}), {index[-1]['changed_trips']} changed"
        )

    day_payload = {
        "schema": CONTRACT_SCHEMA,
        "provenance": provenance,
        "scenario": scenario_json(day, stops, matrix, new_trip_stops),
        "baseline": baseline_body,
        "what_ifs": index,
        "operations": [
            "vehicle_availability",
            "driver_shift",
            "pickup_window",
            "dropoff_window",
            "appointment_time",
            "required_vehicle_type",
            "passenger_count",
            "wheelchair_passengers",
            "trip_exclusion",
        ],
    }
    write_json(data_dir / "toronto-day.json", day_payload)
    print(
        f"toronto-day: {len(baseline.result.schedule.assignments)}/{len(day.request.trips)} "
        f"scheduled, {len(items)} what-ifs"
    )

    # ---- You vs. CP-SAT ---------------------------------------------------------------------
    challenge = challenge_morning(stops, matrix)
    solver_run = solve(challenge.request, provider)
    solver_body, legs = proposal_json(
        solver_run, provider, proposal_id="cp-sat", source="precomputed"
    )
    used_legs |= legs
    solver_lanes = {
        lane["vehicle"]: [seg["trip"] for seg in lane["segments"] if seg["kind"] == "ride"]
        for lane in solver_body["lanes"]
    }
    # The solver's own schedule, scored with the same function the visitor is scored with.
    solver_body["challenge_metrics"] = schedule_metrics(
        challenge.request, provider, solver_run.result.schedule
    )
    # Whether the solver's van-by-van split, replayed through the visitor's planner, is legal.
    replay = evaluate(challenge.request, provider, solver_lanes)
    reachable = replay["valid"] and replay["metrics"]["scheduled_count"] == len(
        solver_run.result.schedule.assignments
    )
    challenge_payload = {
        "schema": CONTRACT_SCHEMA,
        "provenance": provenance,
        "scenario": scenario_json(challenge, stops, matrix, set()),
        "matrix": json.loads(matrix.subset(list(challenge.stop_ids)).to_json()),
        "solver": solver_body,
        "optimum_reachable_by_hand": reachable,
    }
    write_json(data_dir / "challenge-morning.json", challenge_payload)
    print(
        f"challenge: solver {len(solver_run.result.schedule.assignments)}/"
        f"{len(challenge.request.trips)}, reachable by hand: {reachable}"
    )

    # ---- The Envelope -----------------------------------------------------------------------
    write_json(data_dir / "envelope.json", envelope.payload())

    # ---- Shared geometry + engine files -----------------------------------------------------
    missing = sorted(used_legs - geometry.keys())
    if missing:
        raise SystemExit(
            f"no recorded geometry for {len(missing)} legs, e.g. {missing[:3]}; "
            "run `python -m demo_site.record geometry`"
        )
    write_json(
        data_dir / "geometry.json",
        {
            "schema": "dispatch-demo-geometry/v1",
            "legs": {k: geometry[k] for k in sorted(used_legs)},
        },
    )
    copy_engine(out, str(provenance["engine_commit"]))
    print(f"done in {time.perf_counter() - started:.0f}s -> {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--only-baseline", action="store_true")
    parser.add_argument(
        "--engine-only", action="store_true", help="refresh only the in-browser validator files"
    )
    args = parser.parse_args(argv)
    if args.engine_only:
        copy_engine(args.out, git_commit())
    else:
        build(args.out, only_baseline=args.only_baseline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
