"""Write a canonical SchedulingRequest out as the CSV bundle the connector accepts, and read a
bundle directory back as the `{filename: bytes}` mapping `import_csv_bundle` expects
(dispatch_api.connectors.csv.columns is the single source of truth for file and column names).

Writing is the inverse of the connector only for the fields the connector reads; it exists so a
synthetic sample dataset can be pushed through the real import path rather than bypassing it.
"""

import csv
from collections.abc import Iterable
from pathlib import Path

from dispatch_api.connectors.csv import columns
from dispatch_api.models import SchedulingRequest


def _write_rows(path: Path, header: Iterable[str], rows: Iterable[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(list(header))
        for row in rows:
            writer.writerow(row)


def write_csv_bundle(request: SchedulingRequest, out_dir: Path) -> list[Path]:
    """Write metadata/trips/vehicles/drivers/pairings/vehicle_type_compatibility CSV files for
    `request` into `out_dir` (created if needed). Returns the written paths in a fixed order."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    metadata_path = out_dir / columns.METADATA_FILE
    _write_rows(
        metadata_path,
        columns.METADATA_COLUMNS,
        [[request.operating_day.isoformat(), request.operating_day_timezone, "1"]],
    )
    written.append(metadata_path)

    trips_path = out_dir / columns.TRIPS_FILE
    trip_header = (
        *columns.TRIPS_REQUIRED_COLUMNS,
        "pickup_label",
        "dropoff_label",
        "appointment_time",
        "dropoff_window_start",
        "dropoff_window_end",
        "max_ride_minutes",
        "dwell_time_minutes",
        "return_trip_id",
    )
    trip_rows: list[list[object]] = []
    for trip in request.trips:
        trip_rows.append(
            [
                trip.trip_id,
                trip.pickup_location.latitude,
                trip.pickup_location.longitude,
                trip.dropoff_location.latitude,
                trip.dropoff_location.longitude,
                trip.pickup_window.start.isoformat(),
                trip.pickup_window.end.isoformat(),
                trip.passenger_count,
                trip.wheelchair_passenger_count,
                trip.required_vehicle_type.value,
                columns.SET_DELIMITER.join(
                    sorted(q.value for q in trip.required_driver_qualifications)
                ),
                trip.pickup_location.label or "",
                trip.dropoff_location.label or "",
                trip.appointment_time.isoformat() if trip.appointment_time else "",
                trip.dropoff_window.start.isoformat() if trip.dropoff_window else "",
                trip.dropoff_window.end.isoformat() if trip.dropoff_window else "",
                trip.max_ride_minutes if trip.max_ride_minutes is not None else "",
                trip.dwell_time_minutes if trip.dwell_time_minutes is not None else "",
                trip.return_trip_id or "",
            ]
        )
    _write_rows(trips_path, trip_header, trip_rows)
    written.append(trips_path)

    vehicles_path = out_dir / columns.VEHICLES_FILE
    _write_rows(
        vehicles_path,
        columns.VEHICLES_REQUIRED_COLUMNS,
        [
            [
                v.vehicle_id,
                v.vehicle_type.value,
                v.seat_capacity,
                v.wheelchair_capacity,
                v.availability_window.start.isoformat(),
                v.availability_window.end.isoformat(),
            ]
            for v in request.vehicles
        ],
    )
    written.append(vehicles_path)

    drivers_path = out_dir / columns.DRIVERS_FILE
    _write_rows(
        drivers_path,
        columns.DRIVERS_REQUIRED_COLUMNS,
        [
            [
                d.driver_id,
                d.shift.start.isoformat(),
                d.shift.end.isoformat(),
                columns.SET_DELIMITER.join(sorted(q.value for q in d.qualifications)),
                columns.SET_DELIMITER.join(sorted(t.value for t in d.qualified_vehicle_types)),
            ]
            for d in request.drivers
        ],
    )
    written.append(drivers_path)

    pairings_path = out_dir / columns.PAIRINGS_FILE
    pairing_rows: list[list[object]] = []
    for p in request.pairings:
        end = p.end_location
        pairing_rows.append(
            [
                p.driver_id,
                p.vehicle_id,
                p.start_location.latitude,
                p.start_location.longitude,
                p.start_location.label or "",
                end.latitude if end else "",
                end.longitude if end else "",
                (end.label or "") if end else "",
            ]
        )
    _write_rows(
        pairings_path,
        (*columns.PAIRINGS_REQUIRED_COLUMNS, *columns.PAIRINGS_OPTIONAL_COLUMNS),
        pairing_rows,
    )
    written.append(pairings_path)

    compatibility_path = out_dir / columns.COMPATIBILITY_FILE
    compatibility_rows: list[list[object]] = [
        [vehicle_type.value, compatible.value]
        for vehicle_type, compatible_set in sorted(
            request.vehicle_type_compatibility.items(), key=lambda item: item[0].value
        )
        for compatible in sorted(compatible_set, key=lambda t: t.value)
    ]
    _write_rows(compatibility_path, columns.COMPATIBILITY_REQUIRED_COLUMNS, compatibility_rows)
    written.append(compatibility_path)

    return written


def read_csv_bundle(bundle_dir: Path) -> dict[str, bytes]:
    """Read every connector-recognised CSV file present in `bundle_dir`. Files the connector
    does not know are ignored; a missing required file is left for the connector to report as
    MISSING_REQUIRED_FILE rather than raised here."""
    files: dict[str, bytes] = {}
    for filename in (*columns.REQUIRED_FILES, *columns.OPTIONAL_FILES):
        path = bundle_dir / filename
        if path.is_file():
            files[filename] = path.read_bytes()
    return files
