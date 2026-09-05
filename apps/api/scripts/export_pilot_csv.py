"""Exports the `pilot` sample dataset to a CSV bundle matching the connector's exact schema
(dispatch_api.connectors.csv.columns), for the pilot-readiness browser smoke test
(docs/specs/pilot-readiness.md section 12). Not part of dispatch_api's importable package
surface -- a one-off verification helper only.

Usage: uv run --no-sync python scripts/export_pilot_csv.py <output_dir>
"""

import csv
import sys
from pathlib import Path

import sample_data
from dispatch_api.models import SchedulingRequest


def _write_metadata(out_dir: Path, request: SchedulingRequest) -> None:
    with (out_dir / "metadata.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["operating_day", "operating_day_timezone", "schema_version"])
        writer.writerow([request.operating_day.isoformat(), request.operating_day_timezone, "1"])


def _write_trips(out_dir: Path, request: SchedulingRequest) -> None:
    with (out_dir / "trips.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "trip_id",
                "pickup_latitude",
                "pickup_longitude",
                "dropoff_latitude",
                "dropoff_longitude",
                "pickup_window_start",
                "pickup_window_end",
                "passenger_count",
                "wheelchair_passenger_count",
                "required_vehicle_type",
                "required_driver_qualifications",
                "pickup_label",
                "dropoff_label",
                "appointment_time",
                "return_trip_id",
            ]
        )
        for t in request.trips:
            writer.writerow(
                [
                    t.trip_id,
                    t.pickup_location.latitude,
                    t.pickup_location.longitude,
                    t.dropoff_location.latitude,
                    t.dropoff_location.longitude,
                    t.pickup_window.start.isoformat(),
                    t.pickup_window.end.isoformat(),
                    t.passenger_count,
                    t.wheelchair_passenger_count,
                    t.required_vehicle_type.value,
                    ";".join(q.value for q in t.required_driver_qualifications),
                    t.pickup_location.label or "",
                    t.dropoff_location.label or "",
                    t.appointment_time.isoformat() if t.appointment_time else "",
                    t.return_trip_id or "",
                ]
            )


def _write_vehicles(out_dir: Path, request: SchedulingRequest) -> None:
    with (out_dir / "vehicles.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "vehicle_id",
                "vehicle_type",
                "seat_capacity",
                "wheelchair_capacity",
                "availability_window_start",
                "availability_window_end",
            ]
        )
        for v in request.vehicles:
            writer.writerow(
                [
                    v.vehicle_id,
                    v.vehicle_type.value,
                    v.seat_capacity,
                    v.wheelchair_capacity,
                    v.availability_window.start.isoformat(),
                    v.availability_window.end.isoformat(),
                ]
            )


def _write_drivers(out_dir: Path, request: SchedulingRequest) -> None:
    with (out_dir / "drivers.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["driver_id", "shift_start", "shift_end", "qualifications", "qualified_vehicle_types"]
        )
        for d in request.drivers:
            writer.writerow(
                [
                    d.driver_id,
                    d.shift.start.isoformat(),
                    d.shift.end.isoformat(),
                    ";".join(q.value for q in d.qualifications),
                    ";".join(v.value for v in d.qualified_vehicle_types),
                ]
            )


def _write_pairings(out_dir: Path, request: SchedulingRequest) -> None:
    with (out_dir / "pairings.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "driver_id",
                "vehicle_id",
                "start_latitude",
                "start_longitude",
                "start_label",
                "end_latitude",
                "end_longitude",
                "end_label",
            ]
        )
        for p in request.pairings:
            end = p.end_location
            writer.writerow(
                [
                    p.driver_id,
                    p.vehicle_id,
                    p.start_location.latitude,
                    p.start_location.longitude,
                    p.start_location.label or "",
                    end.latitude if end else "",
                    end.longitude if end else "",
                    end.label if end else "",
                ]
            )


def main() -> None:
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    dataset = sample_data.load_dataset("pilot")
    request = dataset.request
    _write_metadata(out_dir, request)
    _write_trips(out_dir, request)
    _write_vehicles(out_dir, request)
    _write_drivers(out_dir, request)
    _write_pairings(out_dir, request)
    print(f"wrote pilot CSV bundle to {out_dir}")


if __name__ == "__main__":
    main()
