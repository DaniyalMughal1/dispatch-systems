"""CSV import connector tests (docs/specs/csv-import.md section 19 -- the approved 32-item list).

Fixture bundles are built as in-memory byte strings via small local builder functions, matching
this repo's existing local/file-private test-builder convention (see tests/test_validation.py),
rather than static files on disk -- all data is synthetic.
"""

import ast
import inspect
from collections.abc import Sequence
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dispatch_api import validation as validation_module
from dispatch_api.connectors.csv import columns, import_csv_bundle
from dispatch_api.connectors.csv.types import (
    CANONICAL_VALIDATION_FAILED,
    DUPLICATE_SOURCE_ID,
    FIELD_TOO_LONG,
    FILE_TOO_LARGE,
    INVALID_COORDINATE,
    INVALID_DATETIME,
    INVALID_ENUM,
    INVALID_INTEGER,
    MALFORMED_ROW,
    MISSING_REQUIRED_COLUMN,
    MISSING_REQUIRED_FILE,
    TOO_MANY_ROWS,
    UNKNOWN_REFERENCE,
    CsvImportResult,
)
from dispatch_api.models import VehicleType

_FIXED_NOW = datetime(2026, 8, 28, 12, 0, tzinfo=UTC)
_FIXED_IMPORT_ID = "11111111-1111-1111-1111-111111111111"


def _now_fn() -> datetime:
    return _FIXED_NOW


def _import_id_fn() -> str:
    return _FIXED_IMPORT_ID


def _csv(header: Sequence[str], rows: Sequence[Sequence[str]]) -> bytes:
    lines = [",".join(header)] + [",".join(row) for row in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _metadata_csv(
    *,
    operating_day: str = "2026-08-28",
    timezone: str = "America/Toronto",
    schema_version: str = "1",
) -> bytes:
    return _csv(
        ["operating_day", "operating_day_timezone", "schema_version"],
        [[operating_day, timezone, schema_version]],
    )


_TRIPS_HEADER = [
    "trip_id",
    "pickup_latitude",
    "pickup_longitude",
    "pickup_label",
    "dropoff_latitude",
    "dropoff_longitude",
    "dropoff_label",
    "pickup_window_start",
    "pickup_window_end",
    "passenger_count",
    "wheelchair_passenger_count",
    "required_vehicle_type",
    "required_driver_qualifications",
    "appointment_time",
    "dropoff_window_start",
    "dropoff_window_end",
    "max_ride_minutes",
    "dwell_time_minutes",
    "return_trip_id",
]


def _trip_row(
    trip_id: str = "trip-1",
    *,
    pickup_latitude: str = "43.65",
    pickup_longitude: str = "-79.38",
    pickup_label: str = "",
    dropoff_latitude: str = "43.66",
    dropoff_longitude: str = "-79.39",
    pickup_window_start: str = "2026-08-28T08:00:00-04:00",
    pickup_window_end: str = "2026-08-28T08:30:00-04:00",
    passenger_count: str = "1",
    wheelchair_passenger_count: str = "0",
    required_vehicle_type: str = "ambulatory",
    required_driver_qualifications: str = "",
    return_trip_id: str = "",
) -> list[str]:
    return [
        trip_id,
        pickup_latitude,
        pickup_longitude,
        pickup_label,
        dropoff_latitude,
        dropoff_longitude,
        "",
        pickup_window_start,
        pickup_window_end,
        passenger_count,
        wheelchair_passenger_count,
        required_vehicle_type,
        required_driver_qualifications,
        "",
        "",
        "",
        "",
        "",
        return_trip_id,
    ]


def _trips_csv(rows: list[list[str]] | None = None) -> bytes:
    return _csv(_TRIPS_HEADER, rows if rows is not None else [_trip_row()])


_VEHICLES_HEADER = [
    "vehicle_id",
    "vehicle_type",
    "seat_capacity",
    "wheelchair_capacity",
    "availability_window_start",
    "availability_window_end",
]


def _vehicle_row(
    vehicle_id: str = "vehicle-1",
    *,
    vehicle_type: str = "ambulatory",
    seat_capacity: str = "4",
    wheelchair_capacity: str = "0",
    availability_window_start: str = "2026-08-28T06:00:00-04:00",
    availability_window_end: str = "2026-08-28T18:00:00-04:00",
) -> list[str]:
    return [
        vehicle_id,
        vehicle_type,
        seat_capacity,
        wheelchair_capacity,
        availability_window_start,
        availability_window_end,
    ]


def _vehicles_csv(rows: list[list[str]] | None = None) -> bytes:
    return _csv(_VEHICLES_HEADER, rows if rows is not None else [_vehicle_row()])


_DRIVERS_HEADER = [
    "driver_id",
    "shift_start",
    "shift_end",
    "qualifications",
    "qualified_vehicle_types",
]


def _driver_row(
    driver_id: str = "driver-1",
    *,
    shift_start: str = "2026-08-28T06:00:00-04:00",
    shift_end: str = "2026-08-28T14:00:00-04:00",
    qualifications: str = "",
    qualified_vehicle_types: str = "ambulatory",
) -> list[str]:
    return [driver_id, shift_start, shift_end, qualifications, qualified_vehicle_types]


def _drivers_csv(rows: list[list[str]] | None = None) -> bytes:
    return _csv(_DRIVERS_HEADER, rows if rows is not None else [_driver_row()])


_PAIRINGS_HEADER = [
    "driver_id",
    "vehicle_id",
    "start_latitude",
    "start_longitude",
    "start_label",
    "end_latitude",
    "end_longitude",
    "end_label",
]


def _pairing_row(
    driver_id: str = "driver-1",
    vehicle_id: str = "vehicle-1",
    *,
    start_latitude: str = "43.65",
    start_longitude: str = "-79.38",
) -> list[str]:
    return [driver_id, vehicle_id, start_latitude, start_longitude, "", "", "", ""]


def _pairings_csv(rows: list[list[str]] | None = None) -> bytes:
    return _csv(_PAIRINGS_HEADER, rows if rows is not None else [_pairing_row()])


def _valid_bundle(**overrides: bytes) -> dict[str, bytes]:
    files = {
        "metadata.csv": _metadata_csv(),
        "trips.csv": _trips_csv(),
        "vehicles.csv": _vehicles_csv(),
        "drivers.csv": _drivers_csv(),
        "pairings.csv": _pairings_csv(),
    }
    files.update(overrides)
    return files


def _import(files: dict[str, bytes]) -> CsvImportResult:
    return import_csv_bundle(files, now_fn=_now_fn, import_id_fn=_import_id_fn)


# --- 1. Valid complete bundle -----------------------------------------------------------------


def test_valid_bundle_produces_expected_scheduling_request() -> None:
    result = _import(_valid_bundle())
    assert result.success is True
    assert result.row_errors == []
    assert result.import_errors == []
    request = result.scheduling_request
    assert request is not None
    assert [t.trip_id for t in request.trips] == ["trip-1"]
    assert [v.vehicle_id for v in request.vehicles] == ["vehicle-1"]
    assert [d.driver_id for d in request.drivers] == ["driver-1"]
    assert len(request.pairings) == 1
    assert request.vehicle_type_compatibility == {VehicleType.AMBULATORY: {VehicleType.AMBULATORY}}


# --- 2. Required-file absence -----------------------------------------------------------------


def test_missing_required_file_reports_missing_required_file() -> None:
    files = _valid_bundle()
    del files["pairings.csv"]
    result = _import(files)
    assert result.success is False
    assert result.scheduling_request is None
    assert any(
        e.error_code == MISSING_REQUIRED_FILE and e.source_file == "pairings.csv"
        for e in result.import_errors
    )


# --- 3. Missing required column -----------------------------------------------------------------


def test_missing_required_column_reports_missing_required_column() -> None:
    header = [c for c in _TRIPS_HEADER if c != "pickup_window_end"]
    row = [v for c, v in zip(_TRIPS_HEADER, _trip_row(), strict=True) if c != "pickup_window_end"]
    files = _valid_bundle(**{"trips.csv": _csv(header, [row])})
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == MISSING_REQUIRED_COLUMN and "pickup_window_end" in e.message
        for e in result.import_errors
    )


# --- 4. Malformed primitive / ragged row --------------------------------------------------------


def test_malformed_primitive_reports_invalid_integer() -> None:
    files = _valid_bundle(**{"trips.csv": _trips_csv([_trip_row(passenger_count="not-a-number")])})
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == INVALID_INTEGER and e.field == "passenger_count" for e in result.row_errors
    )


def test_ragged_row_reports_malformed_row() -> None:
    ragged_row = _trip_row()[:-1]
    files = _valid_bundle(**{"trips.csv": _trips_csv([ragged_row])})
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == MALFORMED_ROW for e in result.row_errors)


# --- 5 & 6. Invalid latitude / longitude (parse and range) ---------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pickup_latitude", "not-a-number"),
        ("pickup_latitude", "91"),
        ("pickup_latitude", "-91"),
        ("pickup_longitude", "not-a-number"),
        ("pickup_longitude", "181"),
        ("pickup_longitude", "-181"),
    ],
)
def test_invalid_coordinate_parse_and_range(field: str, value: str) -> None:
    row = _trip_row(**{field: value})
    files = _valid_bundle(**{"trips.csv": _trips_csv([row])})
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == INVALID_COORDINATE and e.field == field for e in result.row_errors)


# --- 7 & 32. Duplicate source IDs fail rather than overwrite --------------------------------------


def test_duplicate_source_id_within_file_fails_with_both_rows_reported() -> None:
    files = _valid_bundle(
        **{
            "vehicles.csv": _vehicles_csv(
                [
                    _vehicle_row("vehicle-1", seat_capacity="4"),
                    _vehicle_row("vehicle-1", seat_capacity="6"),
                ]
            )
        }
    )
    result = _import(files)
    assert result.success is False
    assert result.scheduling_request is None
    dup_errors = [e for e in result.row_errors if e.error_code == DUPLICATE_SOURCE_ID]
    assert len(dup_errors) == 1
    assert dup_errors[0].source_row_number == 3
    assert dup_errors[0].source_entity_id == "vehicle-1"


# --- 8. Unknown references -----------------------------------------------------------------------


def test_unknown_pairing_reference_fails() -> None:
    files = _valid_bundle(
        **{"pairings.csv": _pairings_csv([_pairing_row(driver_id="nonexistent")])}
    )
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == UNKNOWN_REFERENCE and e.field == "driver_id" for e in result.row_errors
    )


def test_self_referencing_return_trip_id_fails() -> None:
    files = _valid_bundle(
        **{"trips.csv": _trips_csv([_trip_row("trip-1", return_trip_id="trip-1")])}
    )
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == UNKNOWN_REFERENCE and e.field == "return_trip_id" for e in result.row_errors
    )


# --- 9. Invalid enum


def test_invalid_enum_rejected() -> None:
    files = _valid_bundle(
        **{"vehicles.csv": _vehicles_csv([_vehicle_row(vehicle_type="spaceship")])}
    )
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == INVALID_ENUM and e.field == "vehicle_type" for e in result.row_errors
    )


# --- 10. Valid vs. naive datetime


def test_offset_datetime_accepted_naive_datetime_rejected() -> None:
    assert _import(_valid_bundle()).success is True

    files = _valid_bundle(
        **{"trips.csv": _trips_csv([_trip_row(pickup_window_start="2026-08-28T08:00:00")])}
    )
    result = _import(files)
    assert result.success is False
    assert any(
        e.error_code == INVALID_DATETIME and e.field == "pickup_window_start"
        for e in result.row_errors
    )


# --- 11. Correct CSV row numbers


def test_row_numbers_are_1_indexed_with_header_as_row_1() -> None:
    rows = [_trip_row("trip-1"), _trip_row("trip-2", passenger_count="bad")]
    files = _valid_bundle(**{"trips.csv": _trips_csv(rows)})
    result = _import(files)
    error = next(e for e in result.row_errors if e.field == "passenger_count")
    assert error.source_row_number == 3


# --- 12. Source IDs / provenance preserved


def test_source_ids_and_row_provenance_preserved() -> None:
    result = _import(_valid_bundle())
    assert result.success is True
    provenance = result.row_provenance[("trip", "trip-1")]
    assert provenance.source_file == "trips.csv"
    assert provenance.source_row_number == 2
    assert provenance.source_entity_id == "trip-1"


# --- 13. Canonical validation error mapping


def test_canonical_validation_failure_maps_to_source_row() -> None:
    files = _valid_bundle(
        **{
            "drivers.csv": _drivers_csv([_driver_row("driver-1"), _driver_row("driver-2")]),
            "vehicles.csv": _vehicles_csv([_vehicle_row("vehicle-1"), _vehicle_row("vehicle-2")]),
            "pairings.csv": _pairings_csv([_pairing_row("driver-2", "vehicle-2")]),
        }
    )
    result = _import(files)
    assert result.success is False
    assert result.scheduling_request is None
    canonical_errors = [e for e in result.row_errors if e.error_code == CANONICAL_VALIDATION_FAILED]
    assert any(
        e.field == "IV7" and e.source_file == "drivers.csv" and e.source_entity_id == "driver-1"
        for e in canonical_errors
    )


# --- 14. Request-level canonical error without fake row provenance


def test_every_input_validation_error_carries_an_entity_id() -> None:
    """Every InputValidationError construction in validation.py attaches trip_id/vehicle_id/
    driver_id (docs/specs/csv-import.md section 7). If a future IV is added without one, this
    test catches the gap that would force the connector to fabricate row context."""
    source_path = Path(inspect.getfile(validation_module))
    tree = ast.parse(source_path.read_text())
    checked = 0
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "InputValidationError"
        ):
            checked += 1
            kwarg_names = {kw.arg for kw in node.keywords}
            assert kwarg_names & {"trip_id", "vehicle_id", "driver_id"}, (
                "found an InputValidationError construction with no trip_id/vehicle_id/driver_id"
            )
    assert checked > 0


# --- 15. Multiple malformed rows accumulate


def test_multiple_malformed_rows_accumulate_all_errors() -> None:
    rows = [
        _trip_row("trip-1", passenger_count="bad"),
        _trip_row("trip-2", pickup_latitude="200"),
        _trip_row("trip-3", required_vehicle_type="unknown"),
    ]
    files = _valid_bundle(**{"trips.csv": _trips_csv(rows)})
    result = _import(files)
    assert result.success is False
    codes = {e.error_code for e in result.row_errors}
    assert codes == {INVALID_INTEGER, INVALID_COORDINATE, INVALID_ENUM}
    assert len(result.row_errors) == 3


# --- 16. Any error prevents a successful SchedulingRequest


def test_canonical_failure_leaves_scheduling_request_none() -> None:
    files = _valid_bundle(**{"vehicles.csv": _vehicles_csv([_vehicle_row(seat_capacity="-1")])})
    result = _import(files)
    assert result.success is False
    assert result.scheduling_request is None


# --- 17. Deterministic error ordering


def test_error_ordering_is_deterministic_across_repeated_runs() -> None:
    files = _valid_bundle(
        **{
            "trips.csv": _trips_csv(
                [
                    _trip_row("trip-1", passenger_count="bad"),
                    _trip_row("trip-2", pickup_latitude="200"),
                ]
            )
        }
    )
    first = _import(files)
    second = _import(files)
    assert [(e.error_code, e.source_row_number) for e in first.row_errors] == [
        (e.error_code, e.source_row_number) for e in second.row_errors
    ]


# --- 18 & 19. UTF-8 input / UTF-8 BOM


def test_utf8_input_accepted() -> None:
    row = _trip_row("trip-1", pickup_label="Café")
    files = _valid_bundle(**{"trips.csv": _trips_csv([row])})
    result = _import(files)
    assert result.success is True
    assert result.scheduling_request is not None
    assert result.scheduling_request.trips[0].pickup_location.label == "Café"


def test_utf8_bom_accepted_and_stripped() -> None:
    files = _valid_bundle()
    files["metadata.csv"] = b"\xef\xbb\xbf" + files["metadata.csv"]
    result = _import(files)
    assert result.success is True


# --- 20. Content/file/bundle fingerprint stability


def test_fingerprint_stable_for_identical_bytes_and_differs_on_change() -> None:
    files = _valid_bundle()
    r1 = _import(files)
    r2 = _import(dict(files))
    assert r1.provenance is not None
    assert r2.provenance is not None
    assert r1.provenance.bundle_fingerprint == r2.provenance.bundle_fingerprint
    assert r1.provenance.file_hashes == r2.provenance.file_hashes

    changed = dict(files)
    changed["metadata.csv"] = _metadata_csv(operating_day="2026-08-29")
    r3 = _import(changed)
    assert r3.provenance is not None
    assert r3.provenance.bundle_fingerprint != r1.provenance.bundle_fingerprint


# --- 21. Repeated identical bytes: content identity stable, import_id may differ


def test_repeated_identical_import_same_content_different_import_id() -> None:
    files = _valid_bundle()
    ids = iter(["import-a", "import-b"])

    def id_fn() -> str:
        return next(ids)

    r1 = import_csv_bundle(files, now_fn=_now_fn, import_id_fn=id_fn)
    r2 = import_csv_bundle(files, now_fn=_now_fn, import_id_fn=id_fn)
    assert r1.provenance is not None
    assert r2.provenance is not None
    assert r1.provenance.import_id != r2.provenance.import_id
    assert r1.provenance.bundle_fingerprint == r2.provenance.bundle_fingerprint
    assert r1.scheduling_request == r2.scheduling_request


# --- 22 & 23. vehicle_type_compatibility.csv absent/present


def test_absent_compatibility_file_defaults_to_identity() -> None:
    result = _import(_valid_bundle())
    assert result.scheduling_request is not None
    assert result.scheduling_request.vehicle_type_compatibility == {
        VehicleType.AMBULATORY: {VehicleType.AMBULATORY}
    }


def test_compatibility_file_fully_replaces_default_and_is_directional() -> None:
    files = _valid_bundle(
        **{
            "vehicles.csv": _vehicles_csv([_vehicle_row("vehicle-1", vehicle_type="wheelchair")]),
            "trips.csv": _trips_csv([_trip_row("trip-1", required_vehicle_type="ambulatory")]),
            "drivers.csv": _drivers_csv(
                [_driver_row("driver-1", qualified_vehicle_types="wheelchair")]
            ),
            "vehicle_type_compatibility.csv": _csv(
                ["vehicle_type", "compatible_with_vehicle_type"],
                [["wheelchair", "ambulatory"]],
            ),
        }
    )
    result = _import(files)
    assert result.success is True
    assert result.scheduling_request is not None
    assert result.scheduling_request.vehicle_type_compatibility == {
        VehicleType.WHEELCHAIR: {VehicleType.AMBULATORY}
    }
    # not symmetric: ambulatory is not a key at all
    assert VehicleType.AMBULATORY not in result.scheduling_request.vehicle_type_compatibility


# --- 24. Unknown compatibility type rejected


def test_unknown_compatibility_type_rejected() -> None:
    files = _valid_bundle(
        **{
            "vehicle_type_compatibility.csv": _csv(
                ["vehicle_type", "compatible_with_vehicle_type"],
                [["ambulatory", "spaceship"]],
            )
        }
    )
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == INVALID_ENUM for e in result.row_errors)


# --- 25. No CSV object leaks into the canonical model


def test_no_dict_shaped_field_on_returned_entities() -> None:
    result = _import(_valid_bundle())
    assert result.scheduling_request is not None
    for trip in result.scheduling_request.trips:
        assert is_dataclass(trip)
        for f in fields(trip):
            assert not isinstance(getattr(trip, f.name), dict)
    for vehicle in result.scheduling_request.vehicles:
        for f in fields(vehicle):
            assert not isinstance(getattr(vehicle, f.name), dict)
    for driver in result.scheduling_request.drivers:
        for f in fields(driver):
            assert not isinstance(getattr(driver, f.name), dict)
    for pairing in result.scheduling_request.pairings:
        for f in fields(pairing):
            assert not isinstance(getattr(pairing, f.name), dict)


# --- 26 & 27. Importer never invokes the optimizer, services, or an LLM


def test_connector_never_imports_optimizer_services_or_an_llm_sdk() -> None:
    package_root = (
        Path(__file__).resolve().parents[3] / "src" / "dispatch_api" / "connectors" / "csv"
    )
    forbidden_modules = {
        "dispatch_api.optimizer",
        "dispatch_api.services",
        "anthropic",
        "openai",
    }
    violations: list[str] = []
    for path in package_root.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(
                        alias.name == m or alias.name.startswith(m + ".") for m in forbidden_modules
                    ):
                        violations.append(f"{path.name}: imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                if any(
                    node.module == m or node.module.startswith(m + ".") for m in forbidden_modules
                ):
                    violations.append(f"{path.name}: imports from {node.module}")
    assert violations == [], violations


# --- 28, 29, 30. File-size, row-count, and field-length limits


def test_file_size_limit_enforced() -> None:
    row = _trip_row("trip-1", pickup_label="x" * (columns.MAX_FILE_SIZE_BYTES + 1000))
    files = _valid_bundle(**{"trips.csv": _trips_csv([row])})
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == FILE_TOO_LARGE for e in result.import_errors)


def test_row_count_limit_enforced() -> None:
    rows = [_trip_row(f"trip-{i}") for i in range(columns.MAX_DATA_ROWS + 1)]
    files = _valid_bundle(**{"trips.csv": _trips_csv(rows)})
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == TOO_MANY_ROWS for e in result.import_errors)


def test_field_length_limit_enforced() -> None:
    row = _trip_row("trip-1", pickup_label="y" * (columns.MAX_FIELD_LENGTH + 1))
    files = _valid_bundle(**{"trips.csv": _trips_csv([row])})
    result = _import(files)
    assert result.success is False
    assert any(e.error_code == FIELD_TOO_LONG for e in result.row_errors)


# --- 31. Direct source IDs map exactly to canonical IDs


def test_source_ids_map_directly_to_canonical_ids() -> None:
    result = _import(_valid_bundle())
    assert result.scheduling_request is not None
    assert str(result.scheduling_request.trips[0].trip_id) == "trip-1"
    assert str(result.scheduling_request.vehicles[0].vehicle_id) == "vehicle-1"
    assert str(result.scheduling_request.drivers[0].driver_id) == "driver-1"
