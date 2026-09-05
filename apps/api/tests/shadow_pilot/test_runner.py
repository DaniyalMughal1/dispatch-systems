"""Tests for the shadow-pilot runner (shadow_pilot package).

Runs the real in-process application path against the synthetic `pilot` dataset with the
SYNTHETIC sample provider and a throwaway SQLite database -- no network, no key. The one
subprocess test proves the fresh-process reproducibility check itself works end to end.
"""

import json
import zipfile
from pathlib import Path

import pytest

import sample_data
from dispatch_api.production_travel.config import API_KEY_ENV_VAR
from shadow_pilot import ShadowPilotOptions, run_shadow_pilot
from shadow_pilot.__main__ import main
from shadow_pilot.csv_bundle import read_csv_bundle, write_csv_bundle
from shadow_pilot.runner import (
    EXIT_GENERATE,
    EXIT_IMPORT,
    EXIT_OK,
    EXIT_PROVIDER,
    exit_code_for,
)

_FAKE_SECRET = "shadow-test-secret-value-never-written"


def _all_output_text(out_dir: Path) -> str:
    chunks: list[str] = []
    for path in out_dir.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".md", ".csv", ".txt"}:
            chunks.append(path.read_text(errors="replace"))
    return "\n".join(chunks)


def test_pilot_dataset_end_to_end_with_sample_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A fake secret in the environment must never reach any output, even though the sample
    # provider never reads it.
    monkeypatch.setenv(API_KEY_ENV_VAR, _FAKE_SECRET)
    out_dir = tmp_path / "run"

    report = run_shadow_pilot(
        ShadowPilotOptions(
            out_dir=out_dir,
            dataset="pilot",
            provider="sample",
            approve=True,
            fresh_process=True,
            label="test run",
            run_id="test-run-1",
        )
    )

    assert report.outcome.status == "ok", report.outcome
    assert exit_code_for(report) == EXIT_OK
    assert report.provider is not None and report.provider.synthetic is True
    assert report.input is not None and report.input.bundle_fingerprint
    assert report.import_summary is not None and report.import_summary.success is True
    assert report.import_summary.accepted_counts["trips.csv"] == 23

    # Matches the dataset's measured, documented outcome exactly.
    assert report.counts is not None
    assert (
        report.counts.total_trips,
        report.counts.assigned_trips,
        report.counts.unresolved_trips,
    ) == (
        23,
        22,
        1,
    )
    assert report.exceptions is not None
    assert report.exceptions.by_reason_code["insufficient_wheelchair_capacity"] == 1
    assert report.exceptions.trips[0].trip_id == "pilot-trip-wc-overcapacity"
    assert report.exceptions.trips[0].messages  # human-readable reasons present

    assert report.validation is not None and report.validation.valid is True
    assert report.proposal is not None and report.proposal.kind == "generated"
    assert report.objective is not None
    assert report.objective.total_appointment_lateness_seconds == 0
    assert report.travel is not None
    assert report.travel.loaded.legs == 22
    assert report.travel.deadhead.seconds > 0
    assert report.travel.loaded.unavailable_legs == 0
    assert (
        report.travel.total_seconds == report.travel.loaded.seconds + report.travel.deadhead.seconds
    )
    assert len(report.assignments) == 22

    assert report.reproducibility.in_process.identical is True
    assert report.reproducibility.fresh_process.performed is True
    assert report.reproducibility.fresh_process.identical is True, (
        report.reproducibility.fresh_process
    )

    assert report.export.requested is True and report.export.file is not None
    export_path = Path(report.export.file)
    assert export_path.is_file()
    with zipfile.ZipFile(export_path) as archive:
        assert archive.namelist() == ["schedule.csv", "exceptions.csv", "manifest.json"]
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["proposal_id"] == report.proposal.proposal_id
    assert manifest["operational_readiness"] is False

    for name in ("report_json", "report_markdown", "import", "proposal", "export"):
        assert Path(report.files[name]).is_file()
    assert (out_dir / "csv-bundle" / "trips.csv").is_file()

    written = json.loads((out_dir / "shadow_report.json").read_text())
    assert written["proposal"]["proposal_fingerprint"] == report.proposal.proposal_fingerprint
    assert written["database"] == "sqlite"

    markdown = (out_dir / "shadow_report.md").read_text()
    assert "SYNTHETIC routing" in markdown
    assert "pilot-trip-wc-overcapacity" in markdown

    assert _FAKE_SECRET not in _all_output_text(out_dir)


def test_csv_bundle_round_trips_through_the_real_connector(tmp_path: Path) -> None:
    from dispatch_api.connectors.csv import import_csv_bundle

    dataset = sample_data.load_dataset("pilot")
    write_csv_bundle(dataset.request, tmp_path)
    result = import_csv_bundle(read_csv_bundle(tmp_path))
    assert result.success is True, (result.import_errors, result.row_errors[:5])
    assert result.scheduling_request == dataset.request


def test_import_failure_stops_before_generation(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    dataset = sample_data.load_dataset("tiny")
    write_csv_bundle(dataset.request, bundle)
    (bundle / "pairings.csv").unlink()

    report = run_shadow_pilot(
        ShadowPilotOptions(out_dir=tmp_path / "run", csv_dir=bundle, run_id="test-import-fail")
    )

    assert report.outcome.status == "failed"
    assert report.outcome.stage_failed == "import"
    assert exit_code_for(report) == EXIT_IMPORT
    assert report.import_summary is not None and report.import_summary.success is False
    assert any(
        e.get("error_code") == "MISSING_REQUIRED_FILE" for e in report.import_summary.import_errors
    )
    assert report.proposal is None
    assert (tmp_path / "run" / "shadow_report.json").is_file()


def test_google_provider_without_key_fails_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(API_KEY_ENV_VAR, raising=False)

    report = run_shadow_pilot(
        ShadowPilotOptions(
            out_dir=tmp_path / "run", dataset="tiny", provider="google", run_id="test-no-key"
        )
    )

    assert report.outcome.status == "failed"
    assert report.outcome.stage_failed == "provider"
    assert exit_code_for(report) == EXIT_PROVIDER
    assert report.outcome.error is not None
    assert API_KEY_ENV_VAR in str(report.outcome.error["message"])
    assert report.proposal is None


def test_generate_failure_is_reported_with_the_typed_error_envelope(tmp_path: Path) -> None:
    """A bundle the connector rejects, or one it accepts but scheduling validation rejects, must
    surface the product's own typed error code in the report -- never a traceback."""
    bundle = tmp_path / "bundle"
    dataset = sample_data.load_dataset("tiny")
    write_csv_bundle(dataset.request, bundle)
    trips = (bundle / "trips.csv").read_text().splitlines()
    # Duplicate the first data row under a new id with its pickup window reversed: the
    # connector accepts the row shape, canonical validation (IV rules) rejects the request.
    header, first = trips[0], trips[1]
    cells = first.split(",")
    start_index = header.split(",").index("pickup_window_start")
    end_index = header.split(",").index("pickup_window_end")
    cells[0] = "reversed-window-trip"
    cells[start_index], cells[end_index] = cells[end_index], cells[start_index]
    (bundle / "trips.csv").write_text("\n".join([*trips, ",".join(cells)]) + "\n")

    report = run_shadow_pilot(
        ShadowPilotOptions(out_dir=tmp_path / "run", csv_dir=bundle, run_id="test-generate-fail")
    )

    assert report.outcome.status == "failed"
    assert report.outcome.stage_failed in {"import", "generate"}
    if report.outcome.stage_failed == "generate":
        assert exit_code_for(report) == EXIT_GENERATE
        assert report.outcome.error is not None
        assert report.outcome.error["code"] == "SCHEDULE_COMMAND_INVALID"
    text = (tmp_path / "run" / "shadow_report.json").read_text()
    assert "Traceback" not in text


def test_cli_main_returns_exit_code_and_prints_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(API_KEY_ENV_VAR, _FAKE_SECRET)
    code = main(["--dataset", "tiny", "--out", str(tmp_path / "run"), "--run-id", "cli-1"])
    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "cli-1: OK" in captured.out
    assert _FAKE_SECRET not in captured.out + captured.err


def test_travel_metrics_split_loaded_and_deadhead_legs() -> None:
    from dispatch_api.models import Assignment, SchedulingResult
    from shadow_pilot.metrics import compute_travel

    dataset = sample_data.load_dataset("tiny")
    request = dataset.request
    provider = dataset.travel_time_provider
    pairing = request.pairings[0]
    trip = request.trips[0]
    result = SchedulingResult(
        operating_day=request.operating_day,
        assignments=[
            Assignment(
                trip_id=trip.trip_id,
                driver_id=pairing.driver_id,
                vehicle_id=pairing.vehicle_id,
                scheduled_pickup_time=trip.pickup_window.start,
                scheduled_dropoff_time=trip.pickup_window.start,
            )
        ],
        exceptions=[],
    )

    travel = compute_travel(request, result, provider, basis="test")

    loaded = provider.get_travel_estimate(trip.pickup_location, trip.dropoff_location)
    expected_deadhead = provider.get_travel_estimate(pairing.start_location, trip.pickup_location)
    expected_deadhead_seconds = expected_deadhead.duration_seconds
    expected_deadhead_legs = 1
    if pairing.end_location is not None:
        back = provider.get_travel_estimate(trip.dropoff_location, pairing.end_location)
        expected_deadhead_seconds += back.duration_seconds
        expected_deadhead_legs += 1
    assert travel.loaded.legs == 1 and travel.loaded.seconds == loaded.duration_seconds
    assert travel.deadhead.legs == expected_deadhead_legs
    assert travel.deadhead.seconds == expected_deadhead_seconds
    assert travel.total_seconds == travel.loaded.seconds + travel.deadhead.seconds
    unused = [p for p in travel.by_pairing if p.assigned_trips == 0]
    assert all(p.loaded.legs == 0 and p.deadhead.legs == 0 for p in unused)


def test_unavailable_leg_is_counted_not_fabricated() -> None:
    from dispatch_api.models import Assignment, SchedulingResult
    from sample_data.travel import SampleTravelTimeProvider
    from shadow_pilot.metrics import compute_travel

    dataset = sample_data.load_dataset("tiny")
    request = dataset.request
    pairing = request.pairings[0]
    trip = request.trips[0]
    provider = SampleTravelTimeProvider(unavailable_locations=frozenset({trip.pickup_location}))
    result = SchedulingResult(
        operating_day=request.operating_day,
        assignments=[
            Assignment(
                trip_id=trip.trip_id,
                driver_id=pairing.driver_id,
                vehicle_id=pairing.vehicle_id,
                scheduled_pickup_time=trip.pickup_window.start,
                scheduled_dropoff_time=trip.pickup_window.start,
            )
        ],
        exceptions=[],
    )

    travel = compute_travel(request, result, provider, basis="test")

    assert travel.loaded.unavailable_legs == 1 and travel.loaded.seconds == 0
    assert travel.deadhead.unavailable_legs == 1


def test_runner_package_does_not_import_from_tests() -> None:
    import shadow_pilot

    package_dir = Path(shadow_pilot.__file__).parent
    for path in package_dir.glob("*.py"):
        source = path.read_text()
        assert "import tests" not in source and "from tests" not in source, path


def test_child_process_hash_seed_differs_from_parent() -> None:
    """The fresh-process check must actually vary the hash seed, otherwise it proves nothing."""
    from shadow_pilot.runner import _CHILD_HASH_SEEDS

    assert len(set(_CHILD_HASH_SEEDS)) == 2
