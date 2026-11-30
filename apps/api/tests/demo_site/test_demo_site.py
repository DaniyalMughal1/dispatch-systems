"""Tests for the public-demo adapter (demo_site) and the site data it committed.

The committed-data tests re-validate every schedule the website shows with the independent
validator, re-solve the baseline and a sample of what-ifs to prove the recorded fingerprints are
reproducible, and check that the copies of the engine the browser runs are byte-identical to
their sources.
"""

import hashlib
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from demo_site import envelope
from demo_site.challenge import evaluate, plan_times, schedule_metrics
from demo_site.codec import decode_request, encode_request, instant
from demo_site.export import solve
from demo_site.record import load_matrix, load_stops
from demo_site.scenario import challenge_morning, late_booking_trips, toronto_day
from demo_site.travel import MatrixTravelTimeProvider, Stop, TravelMatrix
from demo_site.whatifs import catalogue, decode_change
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import (
    Assignment,
    DriverId,
    Location,
    SchedulingException,
    SchedulingRequest,
    SchedulingResult,
    TripId,
    VehicleId,
)
from dispatch_api.overrides import apply_manual_overrides
from dispatch_api.services import compute_input_fingerprint, compute_proposal_metrics
from dispatch_api.travel import TravelTimeUnavailableError

REPO = Path(__file__).resolve().parents[4]
SITE_PUBLIC = REPO / "apps" / "site" / "public"
DATA = SITE_PUBLIC / "data"


@cache
def _world() -> tuple[dict[str, Stop], TravelMatrix, MatrixTravelTimeProvider]:
    stops = load_stops()
    matrix = load_matrix()
    return {s.stop_id: s for s in stops}, matrix, MatrixTravelTimeProvider(matrix, stops)


def _json(name: str) -> Any:
    path = DATA / name
    if not path.exists():
        pytest.skip(f"{path} not built (run `python -m demo_site.build`)")
    return json.loads(path.read_text())


def _result_from(payload: dict[str, Any], request: SchedulingRequest) -> SchedulingResult:
    assignments = [
        Assignment(
            trip_id=TripId(a["trip"]),
            driver_id=DriverId(a["driver"]),
            vehicle_id=VehicleId(a["vehicle"]),
            scheduled_pickup_time=instant(a["pickup"]),
            scheduled_dropoff_time=instant(a["dropoff"]),
        )
        for a in payload["assignments"]
    ]
    exceptions = [
        SchedulingException(trip_id=TripId(u["trip"]), violated_constraints=[])
        for u in payload["unscheduled"]
    ]
    return SchedulingResult(request.operating_day, assignments, exceptions)


# ---- travel provider and codec ---------------------------------------------------------------


def test_matrix_provider_replays_recorded_values_and_rejects_unknown_points() -> None:
    stops, matrix, provider = _world()
    a, b = stops["home-04"], stops["fac-dialysis-west"]
    idx = matrix.index()
    estimate = provider.get_travel_estimate(a.location, b.location)
    assert estimate.duration_seconds == matrix.durations[idx[a.stop_id]][idx[b.stop_id]]
    assert estimate.distance_meters == matrix.distances[idx[a.stop_id]][idx[b.stop_id]]
    assert provider.describe().provider_name == "osrm"
    with pytest.raises(TravelTimeUnavailableError):
        provider.get_travel_estimate(Location(43.0, -79.0), b.location)


def test_codec_round_trip_preserves_the_input_fingerprint() -> None:
    stops, matrix, _ = _world()
    request = toronto_day(stops, matrix).request
    stop_id_of = {(s.lat, s.lng): s.stop_id for s in stops.values()}
    decoded = decode_request(json.loads(json.dumps(encode_request(request, stop_id_of))), stops)
    assert decoded == request
    assert compute_input_fingerprint(decoded) == compute_input_fingerprint(request)


# ---- challenge: plan times, validate, score ------------------------------------------------------


def _challenge() -> tuple[SchedulingRequest, MatrixTravelTimeProvider]:
    stops, matrix, provider = _world()
    return challenge_morning(stops, matrix).request, provider


def test_unplaced_trips_are_unscheduled_without_an_invented_reason() -> None:
    request, provider = _challenge()
    result = plan_times(request, provider, {})
    assert result.assignments == []
    assert all(e.violated_constraints == [] for e in result.exceptions)
    assert validate_schedule(request, result, provider).valid


def test_wheelchair_rider_on_a_standard_van_is_rejected_by_the_validator() -> None:
    request, provider = _challenge()
    outcome = evaluate(request, provider, {"V2": ["C2"]})
    assert not outcome["valid"]
    constraints = {v["constraint"] for v in outcome["violations"] if v["trip"] == "C2"}
    assert {"wheelchair_capacity_exceeded", "vehicle_type_incompatible"} <= constraints


def test_an_unreachable_order_is_rejected_by_the_validator() -> None:
    request, provider = _challenge()
    # C3 (window ~07:40-08:20, downtown) then C1 (window ~07:10-07:50, midtown) on one van: C1's
    # window closes before the van can come back north after C3.
    outcome = evaluate(request, provider, {"V2": ["C3", "C1"]})
    assert not outcome["valid"]
    assert outcome["violations"]


def test_solver_plan_replayed_through_the_planner_is_legal_and_scored_like_the_engine() -> None:
    stops, matrix, provider = _world()
    scenario = challenge_morning(stops, matrix)
    run = solve(scenario.request, provider)
    lanes: dict[str, list[str]] = {}
    for a in sorted(run.result.schedule.assignments, key=lambda a: a.scheduled_pickup_time):
        lanes.setdefault(a.vehicle_id, []).append(a.trip_id)
    outcome = evaluate(scenario.request, provider, lanes)
    assert outcome["valid"]
    assert outcome["metrics"]["scheduled_count"] == len(run.result.schedule.assignments)
    # The visitor's score uses the same objective values the engine reports.
    ours = schedule_metrics(scenario.request, provider, run.result.schedule)
    engine = compute_proposal_metrics(run.result.schedule, run.result.explanation)
    assert ours["scheduled_count"] == engine.scheduled_count
    assert ours["total_appointment_lateness_seconds"] == engine.total_appointment_lateness_seconds
    assert ours["late_trip_count"] == engine.late_trip_count
    assert run.diagnostics.phase_a_objective == run.diagnostics.phase_a_bound


# ---- what-if decoding --------------------------------------------------------------------------


def test_every_catalogue_edit_applies_cleanly() -> None:
    stops, matrix, _ = _world()
    request = toronto_day(stops, matrix).request
    for item in catalogue(request):
        applied = apply_manual_overrides(request, item.changes)
        assert applied.structural_errors == (), item.what_if_id
        assert applied.derived_request is not None


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "trip_exclusion", "trip_id": "NOPE"},
        {"type": "pickup_window", "trip_id": "T08", "new_pickup_window": [10, 5]},
        {"type": "pickup_window", "trip_id": "T08", "new_pickup_window": [1, 2]},
        {"type": "passenger_count", "trip_id": "T08", "new_passenger_count": True},
        {"type": "passenger_count", "trip_id": "T08", "new_passenger_count": 99},
        {"type": "vehicle_availability", "vehicle_id": "ZZ", "new_availability_window": [0, 1]},
        {"type": "required_vehicle_type", "trip_id": "T08", "new_required_vehicle_type": "bus"},
        {"type": "unknown"},
    ],
)
def test_decode_change_rejects_malformed_or_unknown_edits(payload: dict[str, Any]) -> None:
    stops, matrix, _ = _world()
    request = toronto_day(stops, matrix).request
    with pytest.raises(ValueError):
        decode_change(payload, request)


# ---- the committed site data ---------------------------------------------------------------------


def test_every_displayed_schedule_passes_the_independent_validator() -> None:
    stops, _, provider = _world()
    day = _json("toronto-day.json")
    base_request = decode_request(day["scenario"]["request"], stops)
    baseline = day["baseline"]
    assert validate_schedule(base_request, _result_from(baseline, base_request), provider).valid
    assert baseline["metrics"]["scheduled_count"] == len(baseline["assignments"])
    late = late_booking_trips(stops, load_matrix())
    for item in day["what_ifs"]:
        body = json.loads((DATA / "what-if" / f"{item['id']}.json").read_text())
        if body["what_if"]["new_trip"]:
            trip = late[body["what_if"]["new_trip"]["id"]]
            request = SchedulingRequest(
                base_request.operating_day,
                base_request.operating_day_timezone,
                [*base_request.trips, trip],
                list(base_request.vehicles),
                list(base_request.drivers),
                list(base_request.pairings),
                {k: set(v) for k, v in base_request.vehicle_type_compatibility.items()},
            )
        else:
            changes = tuple(decode_change(c, base_request) for c in body["what_if"]["changes"])
            derived = apply_manual_overrides(base_request, changes).derived_request
            assert derived is not None
            request = derived
        assert compute_input_fingerprint(request) == body["input_fingerprint"], item["id"]
        result = _result_from(body, request)
        assert validate_schedule(request, result, provider).valid, item["id"]
        assert body["validation"]["valid"] and body["solver"]["status"] == "OPTIMAL"
        assert body["solver"]["phase_a"]["value"] == body["solver"]["phase_a"]["bound"]
        assert body["metrics"]["scheduled_count"] == len(body["assignments"]) == item["scheduled"]
        comparison = body["comparison"]
        assert comparison["candidate_metrics"] == body["metrics"]
        assert comparison["baseline_metrics"] == baseline["metrics"]


@pytest.mark.parametrize("what_if", [None, "vehicle-w3-off-1100", "new-l01"])
def test_recorded_proposals_reproduce_exactly(what_if: str | None) -> None:
    stops, matrix, provider = _world()
    day = _json("toronto-day.json")
    request = toronto_day(stops, matrix).request
    stored = day["baseline"]
    if what_if is not None:
        stored = json.loads((DATA / "what-if" / f"{what_if}.json").read_text())
        if stored["what_if"]["new_trip"]:
            trip = late_booking_trips(stops, matrix)[stored["what_if"]["new_trip"]["id"]]
            request = SchedulingRequest(
                request.operating_day,
                request.operating_day_timezone,
                [*request.trips, trip],
                list(request.vehicles),
                list(request.drivers),
                list(request.pairings),
                {k: set(v) for k, v in request.vehicle_type_compatibility.items()},
            )
        else:
            changes = tuple(decode_change(c, request) for c in stored["what_if"]["changes"])
            derived = apply_manual_overrides(request, changes).derived_request
            assert derived is not None
            request = derived
    run = solve(request, provider)
    assert run.result.metadata.input_fingerprint == stored["input_fingerprint"]
    assert run.result.metadata.proposal_fingerprint == stored["proposal_fingerprint"]
    reasons = {
        e.trip_id: sorted({r.code.value for r in e.reasons})
        for e in run.result.explanation.exception_explanations
    }
    recorded = {u["trip"]: sorted({r["code"] for r in u["reasons"]}) for u in stored["unscheduled"]}
    assert reasons == recorded


def test_challenge_data_matches_a_fresh_solve() -> None:
    stops, matrix, provider = _world()
    data = _json("challenge-morning.json")
    run = solve(challenge_morning(stops, matrix).request, provider)
    assert run.result.metadata.proposal_fingerprint == data["solver"]["proposal_fingerprint"]
    assert data["optimum_reachable_by_hand"] is True


def test_browser_engine_files_are_byte_identical_to_their_sources() -> None:
    manifest_path = SITE_PUBLIC / "engine" / "manifest.json"
    if not manifest_path.exists():
        pytest.skip("engine files not built")
    manifest = json.loads(manifest_path.read_text())
    api = REPO / "apps" / "api"
    for entry in manifest["files"]:
        path = entry["path"]
        source = api / ("src" if path.startswith("dispatch_api/") else "") / path
        copy = SITE_PUBLIC / "engine" / path
        assert hashlib.sha256(source.read_bytes()).hexdigest() == entry["sha256"], path
        assert copy.read_bytes() == source.read_bytes(), path


def test_browser_engine_files_do_not_import_the_optimizer() -> None:
    manifest_path = SITE_PUBLIC / "engine" / "manifest.json"
    if not manifest_path.exists():
        pytest.skip("engine files not built")
    forbidden = re.compile(r"^\s*(from|import)\s+(ortools|dispatch_api\.optimizer)\b", re.MULTILINE)
    for entry in json.loads(manifest_path.read_text())["files"]:
        text = (SITE_PUBLIC / "engine" / entry["path"]).read_text()
        assert not forbidden.search(text), entry["path"]


# ---- envelope transcription --------------------------------------------------------------------


def test_envelope_runs_match_the_stress_test_matrix() -> None:
    doc = (REPO / "docs" / "STRESS_TEST_MATRIX.md").read_text()
    section = doc[doc.index("### 11.10") : doc.index("Reading: spread and moderately")]
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("| ") and not line.startswith("| Demand shape")
    ]
    assert len(rows) == len(envelope.RUNS) == 21
    for row, run in zip(rows, envelope.RUNS, strict=True):
        _, trips, pairings, ratio, profile, status, seconds = row
        assert int(trips) == run.trips and int(pairings) == run.pairings, run.run_id
        assert (ratio == "—") == (run.mutual_pair_ratio is None), run.run_id
        if run.mutual_pair_ratio is not None:
            assert float(ratio) == pytest.approx(run.mutual_pair_ratio), run.run_id
        assert run.profile.startswith(profile), run.run_id
        if run.proven_optimal:
            assert status == f"OPTIMAL {run.scheduled}/{run.trips}", run.run_id
            assert seconds == f"{run.seconds} s", run.run_id
        else:
            match = re.search(r"FEASIBLE (\d+), bound (\d+)", status)
            assert match and int(match[1]) == run.scheduled and int(match[2]) == run.bound


def test_envelope_headline_runs_were_re_verified() -> None:
    verification = envelope.payload()["verification"]
    assert verification is not None
    runs = {r["run_id"]: r for r in verification["runs"]}
    a8 = runs["cordeau-a8-96"]
    assert a8["outcome"] == "OPTIMAL 96/96"
    assert a8["phase_a"]["seconds"] < 30 and a8["phase_b"]["seconds"] < 30
    dense = runs["dense-40"]
    assert dense["trips"] == 40 and dense["phase_a"]["status"] == "FEASIBLE"
    assert dense["phase_a"]["objective"] < dense["phase_a"]["bound"]
