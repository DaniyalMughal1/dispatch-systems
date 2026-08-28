"""CSV -> canonical SchedulingRequest connector (docs/specs/csv-import.md).

Two-pass design (section 10): a structural pass parses primitives, resolves references, and
detects duplicates across every file, accumulating every error it finds. Only if that pass finds
zero errors does a canonical pass construct one SchedulingRequest and call the existing,
unmodified dispatch_api.validation.validate_scheduling_request(). The two passes never both
report the same underlying problem.

Pure adapter: never calls dispatch_api.optimizer or dispatch_api.services. Never raises for
malformed *user* data — every expected failure returns as a typed error in CsvImportResult.
"""

import csv
import hashlib
import io
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dispatch_api.connectors.csv import columns
from dispatch_api.connectors.csv.types import (
    CANONICAL_VALIDATION_FAILED,
    DUPLICATE_SOURCE_ID,
    EMPTY_FILE,
    FIELD_TOO_LONG,
    FILE_TOO_LARGE,
    INVALID_COORDINATE,
    INVALID_DATE,
    INVALID_DATETIME,
    INVALID_ENCODING,
    INVALID_ENUM,
    INVALID_INTEGER,
    INVALID_TIMEZONE,
    MALFORMED_CSV_STRUCTURE,
    MALFORMED_ROW,
    MISSING_REQUIRED_COLUMN,
    MISSING_REQUIRED_FILE,
    MISSING_REQUIRED_VALUE,
    TOO_MANY_ROWS,
    UNKNOWN_REFERENCE,
    UNSUPPORTED_SCHEMA_VERSION,
    CsvImportError,
    CsvImportResult,
    CsvRowError,
    ImportProvenance,
    RowProvenance,
)
from dispatch_api.models import (
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)
from dispatch_api.validation import InputValidationError, validate_scheduling_request

_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
_RAW_VALUE_TRUNCATE_LENGTH = 200


def _truncate(value: str, limit: int = _RAW_VALUE_TRUNCATE_LENGTH) -> str:
    return value if len(value) <= limit else value[:limit] + "…"


def _enum_lookup[E: Enum](enum_cls: type[E]) -> dict[str, E]:
    return {member.value: member for member in enum_cls}


class _RowReader:
    """Bundles (filename, row_number) with typed field getters that record CsvRowErrors."""

    def __init__(
        self, filename: str, row_number: int, row: dict[str, str], row_errors: list[CsvRowError]
    ) -> None:
        self.filename = filename
        self.row_number = row_number
        self.row = row
        self.row_errors = row_errors
        self.entity_id_hint: str | None = None

    def error(self, code: str, field: str | None, message: str, raw_value: str | None) -> None:
        self.row_errors.append(
            CsvRowError(
                error_code=code,
                source_file=self.filename,
                source_row_number=self.row_number,
                source_entity_id=self.entity_id_hint,
                field=field,
                message=message,
                raw_value=raw_value,
            )
        )

    def required_str(self, field: str) -> str | None:
        value = self.row.get(field, "").strip()
        if not value:
            self.error(MISSING_REQUIRED_VALUE, field, f"{field} is required", None)
            return None
        return value

    def optional_str(self, field: str) -> str | None:
        value = self.row.get(field, "").strip()
        return value or None

    def required_int(self, field: str) -> int | None:
        raw = self.row.get(field, "").strip()
        if not raw:
            self.error(MISSING_REQUIRED_VALUE, field, f"{field} is required", None)
            return None
        try:
            return int(raw)
        except ValueError:
            self.error(
                INVALID_INTEGER, field, f"{field} must be an integer, got {raw!r}", _truncate(raw)
            )
            return None

    def optional_int(self, field: str) -> tuple[int | None, bool]:
        raw = self.row.get(field, "").strip()
        if not raw:
            return None, True
        try:
            return int(raw), True
        except ValueError:
            self.error(
                INVALID_INTEGER, field, f"{field} must be an integer, got {raw!r}", _truncate(raw)
            )
            return None, False

    def required_coordinate(self, field: str, *, is_latitude: bool) -> float | None:
        raw = self.row.get(field, "").strip()
        if not raw:
            self.error(MISSING_REQUIRED_VALUE, field, f"{field} is required", None)
            return None
        try:
            value = float(raw)
        except ValueError:
            self.error(
                INVALID_COORDINATE,
                field,
                f"{field} must be a number, got {raw!r}",
                _truncate(raw),
            )
            return None
        bound = 90.0 if is_latitude else 180.0
        if not (-bound <= value <= bound):
            self.error(
                INVALID_COORDINATE,
                field,
                f"{field} must be between {-bound} and {bound}, got {value}",
                _truncate(raw),
            )
            return None
        return value

    def _parse_datetime(self, field: str, raw: str) -> datetime | None:
        try:
            value = datetime.fromisoformat(raw)
        except ValueError:
            self.error(
                INVALID_DATETIME,
                field,
                f"{field} is not a valid ISO-8601 datetime, got {raw!r}",
                _truncate(raw),
            )
            return None
        if value.tzinfo is None:
            self.error(
                INVALID_DATETIME,
                field,
                f"{field} must include a UTC offset (naive datetimes are not accepted), "
                f"got {raw!r}",
                _truncate(raw),
            )
            return None
        return value

    def required_datetime(self, field: str) -> datetime | None:
        raw = self.row.get(field, "").strip()
        if not raw:
            self.error(MISSING_REQUIRED_VALUE, field, f"{field} is required", None)
            return None
        return self._parse_datetime(field, raw)

    def optional_datetime(self, field: str) -> tuple[datetime | None, bool]:
        raw = self.row.get(field, "").strip()
        if not raw:
            return None, True
        value = self._parse_datetime(field, raw)
        return value, value is not None

    def required_enum[E: Enum](self, field: str, enum_cls: type[E]) -> E | None:
        raw = self.row.get(field, "").strip()
        if not raw:
            self.error(MISSING_REQUIRED_VALUE, field, f"{field} is required", None)
            return None
        member = _enum_lookup(enum_cls).get(raw.lower())
        if member is None:
            self.error(
                INVALID_ENUM, field, f"{field} has unrecognized value {raw!r}", _truncate(raw)
            )
            return None
        return member

    def enum_set[E: Enum](self, field: str, enum_cls: type[E]) -> set[E] | None:
        raw = self.row.get(field, "").strip()
        if not raw:
            return set()
        lookup = _enum_lookup(enum_cls)
        result: set[E] = set()
        ok = True
        for part in raw.split(columns.SET_DELIMITER):
            part = part.strip()
            if not part:
                continue
            member = lookup.get(part.lower())
            if member is None:
                self.error(
                    INVALID_ENUM,
                    field,
                    f"{field} contains unrecognized value {part!r}",
                    _truncate(part),
                )
                ok = False
                continue
            result.add(member)
        return result if ok else None


@dataclass
class _ParsedFile:
    header: list[str]
    rows: list[list[str]]


def _decode_and_parse(filename: str, raw: bytes) -> tuple[_ParsedFile | None, list[CsvImportError]]:
    if len(raw) > columns.MAX_FILE_SIZE_BYTES:
        return None, [
            CsvImportError(
                FILE_TOO_LARGE,
                filename,
                f"{filename} is {len(raw)} bytes, exceeding the "
                f"{columns.MAX_FILE_SIZE_BYTES}-byte limit",
            )
        ]

    body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, [
            CsvImportError(INVALID_ENCODING, filename, f"{filename} is not valid UTF-8: {exc}")
        ]

    try:
        all_rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        return None, [
            CsvImportError(
                MALFORMED_CSV_STRUCTURE, filename, f"{filename} could not be parsed as CSV: {exc}"
            )
        ]

    if not all_rows:
        return None, [CsvImportError(EMPTY_FILE, filename, f"{filename} has no header row")]

    header, data_rows = all_rows[0], all_rows[1:]
    if not data_rows:
        return None, [
            CsvImportError(EMPTY_FILE, filename, f"{filename} has a header but no data rows")
        ]
    if len(data_rows) > columns.MAX_DATA_ROWS:
        return None, [
            CsvImportError(
                TOO_MANY_ROWS,
                filename,
                f"{filename} has {len(data_rows)} data rows, exceeding the "
                f"{columns.MAX_DATA_ROWS}-row limit",
            )
        ]
    return _ParsedFile(header=header, rows=data_rows), []


def _check_required_columns(
    filename: str, header: Sequence[str], required: Sequence[str]
) -> list[CsvImportError]:
    header_set = set(header)
    return [
        CsvImportError(
            MISSING_REQUIRED_COLUMN, filename, f"{filename} is missing required column {col!r}"
        )
        for col in required
        if col not in header_set
    ]


def _rows_as_dicts(
    filename: str,
    header: list[str],
    data_rows: list[list[str]],
    row_errors: list[CsvRowError],
) -> list[tuple[int, dict[str, str]]]:
    result: list[tuple[int, dict[str, str]]] = []
    for offset, raw_row in enumerate(data_rows):
        row_number = offset + 2  # header = row 1
        if len(raw_row) != len(header):
            row_errors.append(
                CsvRowError(
                    error_code=MALFORMED_ROW,
                    source_file=filename,
                    source_row_number=row_number,
                    source_entity_id=None,
                    field=None,
                    message=f"row has {len(raw_row)} fields, expected {len(header)}",
                    raw_value=None,
                )
            )
            continue
        too_long = [
            col
            for col, val in zip(header, raw_row, strict=True)
            if len(val) > columns.MAX_FIELD_LENGTH
        ]
        if too_long:
            for col in too_long:
                row_errors.append(
                    CsvRowError(
                        error_code=FIELD_TOO_LONG,
                        source_file=filename,
                        source_row_number=row_number,
                        source_entity_id=None,
                        field=col,
                        message=(
                            f"{col!r} exceeds the {columns.MAX_FIELD_LENGTH}-character field limit"
                        ),
                        raw_value=None,
                    )
                )
            continue
        result.append((row_number, dict(zip(header, raw_row, strict=True))))
    return result


def _parse_metadata(
    row: dict[str, str], row_errors: list[CsvRowError]
) -> tuple[date, str, str] | None:
    reader = _RowReader(columns.METADATA_FILE, 2, row, row_errors)

    raw_day = row.get("operating_day", "").strip()
    operating_day: date | None = None
    if not raw_day:
        reader.error(MISSING_REQUIRED_VALUE, "operating_day", "operating_day is required", None)
    elif not _DATE_PATTERN.fullmatch(raw_day):
        reader.error(
            INVALID_DATE,
            "operating_day",
            f"operating_day must be YYYY-MM-DD, got {raw_day!r}",
            _truncate(raw_day),
        )
    else:
        try:
            operating_day = date.fromisoformat(raw_day)
        except ValueError:
            reader.error(
                INVALID_DATE,
                "operating_day",
                f"operating_day is not a valid calendar date, got {raw_day!r}",
                _truncate(raw_day),
            )

    raw_tz = row.get("operating_day_timezone", "").strip()
    operating_day_timezone: str | None = None
    if not raw_tz:
        reader.error(
            MISSING_REQUIRED_VALUE,
            "operating_day_timezone",
            "operating_day_timezone is required",
            None,
        )
    else:
        try:
            ZoneInfo(raw_tz)
            operating_day_timezone = raw_tz
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            reader.error(
                INVALID_TIMEZONE,
                "operating_day_timezone",
                f"operating_day_timezone is not a valid IANA zone id, got {raw_tz!r}",
                _truncate(raw_tz),
            )

    raw_schema = row.get("schema_version", "").strip()
    schema_version: str | None = None
    if not raw_schema:
        reader.error(MISSING_REQUIRED_VALUE, "schema_version", "schema_version is required", None)
    else:
        schema_version = raw_schema

    if operating_day is None or operating_day_timezone is None or schema_version is None:
        return None
    return operating_day, operating_day_timezone, schema_version


def _parse_trips(
    rows: list[tuple[int, dict[str, str]]],
    row_errors: list[CsvRowError],
    row_provenance: dict[tuple[str, str], RowProvenance],
) -> list[Trip] | None:
    all_ids = {row.get("trip_id", "").strip() for _, row in rows} - {""}
    trips: list[Trip] = []
    seen_ids: dict[str, int] = {}
    ok = True

    for row_number, row in rows:
        reader = _RowReader(columns.TRIPS_FILE, row_number, row, row_errors)
        raw_id = row.get("trip_id", "").strip()
        if not raw_id:
            reader.error(MISSING_REQUIRED_VALUE, "trip_id", "trip_id is required", None)
            ok = False
            continue
        reader.entity_id_hint = raw_id
        if raw_id in seen_ids:
            reader.error(
                DUPLICATE_SOURCE_ID,
                "trip_id",
                f"trip_id {raw_id!r} also appears at row {seen_ids[raw_id]}",
                raw_id,
            )
            ok = False
            continue
        seen_ids[raw_id] = row_number

        pickup_lat = reader.required_coordinate("pickup_latitude", is_latitude=True)
        pickup_lon = reader.required_coordinate("pickup_longitude", is_latitude=False)
        pickup_label = reader.optional_str("pickup_label")
        dropoff_lat = reader.required_coordinate("dropoff_latitude", is_latitude=True)
        dropoff_lon = reader.required_coordinate("dropoff_longitude", is_latitude=False)
        dropoff_label = reader.optional_str("dropoff_label")
        pickup_start = reader.required_datetime("pickup_window_start")
        pickup_end = reader.required_datetime("pickup_window_end")
        passenger_count = reader.required_int("passenger_count")
        wheelchair_passenger_count = reader.required_int("wheelchair_passenger_count")
        required_vehicle_type = reader.required_enum("required_vehicle_type", VehicleType)
        required_qualifications = reader.enum_set(
            "required_driver_qualifications", DriverQualification
        )
        appointment_time, appt_ok = reader.optional_datetime("appointment_time")
        max_ride_minutes, max_ride_ok = reader.optional_int("max_ride_minutes")
        dwell_time_minutes, dwell_ok = reader.optional_int("dwell_time_minutes")
        return_trip_id_raw = reader.optional_str("return_trip_id")

        dropoff_start_raw = row.get("dropoff_window_start", "").strip()
        dropoff_end_raw = row.get("dropoff_window_end", "").strip()
        dropoff_window: TimeWindow | None = None
        dropoff_window_ok = True
        if bool(dropoff_start_raw) != bool(dropoff_end_raw):
            reader.error(
                MISSING_REQUIRED_VALUE,
                "dropoff_window_start/dropoff_window_end",
                "dropoff_window_start and dropoff_window_end must both be present or both be empty",
                None,
            )
            dropoff_window_ok = False
        elif dropoff_start_raw and dropoff_end_raw:
            dropoff_start, ds_ok = reader.optional_datetime("dropoff_window_start")
            dropoff_end, de_ok = reader.optional_datetime("dropoff_window_end")
            dropoff_window_ok = ds_ok and de_ok
            if dropoff_start is not None and dropoff_end is not None:
                dropoff_window = TimeWindow(start=dropoff_start, end=dropoff_end)

        return_trip_id: TripId | None = None
        if return_trip_id_raw is not None:
            if return_trip_id_raw == raw_id or return_trip_id_raw not in all_ids:
                reader.error(
                    UNKNOWN_REFERENCE,
                    "return_trip_id",
                    f"return_trip_id {return_trip_id_raw!r} does not reference a different, "
                    "existing trip_id in this file",
                    return_trip_id_raw,
                )
                ok = False
            else:
                return_trip_id = TripId(return_trip_id_raw)

        row_ok = (
            pickup_lat is not None
            and pickup_lon is not None
            and dropoff_lat is not None
            and dropoff_lon is not None
            and pickup_start is not None
            and pickup_end is not None
            and passenger_count is not None
            and wheelchair_passenger_count is not None
            and required_vehicle_type is not None
            and required_qualifications is not None
            and appt_ok
            and dropoff_window_ok
            and max_ride_ok
            and dwell_ok
        )
        if not row_ok:
            ok = False
            continue

        assert pickup_lat is not None
        assert pickup_lon is not None
        assert dropoff_lat is not None
        assert dropoff_lon is not None
        assert pickup_start is not None
        assert pickup_end is not None
        assert passenger_count is not None
        assert wheelchair_passenger_count is not None
        assert required_vehicle_type is not None
        assert required_qualifications is not None

        trip = Trip(
            trip_id=TripId(raw_id),
            pickup_location=Location(latitude=pickup_lat, longitude=pickup_lon, label=pickup_label),
            dropoff_location=Location(
                latitude=dropoff_lat, longitude=dropoff_lon, label=dropoff_label
            ),
            pickup_window=TimeWindow(start=pickup_start, end=pickup_end),
            passenger_count=passenger_count,
            wheelchair_passenger_count=wheelchair_passenger_count,
            required_vehicle_type=required_vehicle_type,
            required_driver_qualifications=required_qualifications,
            appointment_time=appointment_time,
            dropoff_window=dropoff_window,
            max_ride_minutes=max_ride_minutes,
            dwell_time_minutes=dwell_time_minutes,
            return_trip_id=return_trip_id,
        )
        trips.append(trip)
        row_provenance[("trip", raw_id)] = RowProvenance(columns.TRIPS_FILE, row_number, raw_id)

    return trips if ok else None


def _parse_vehicles(
    rows: list[tuple[int, dict[str, str]]],
    row_errors: list[CsvRowError],
    row_provenance: dict[tuple[str, str], RowProvenance],
) -> tuple[list[Vehicle], set[VehicleType]] | None:
    vehicles: list[Vehicle] = []
    vehicle_types_used: set[VehicleType] = set()
    seen_ids: dict[str, int] = {}
    ok = True

    for row_number, row in rows:
        reader = _RowReader(columns.VEHICLES_FILE, row_number, row, row_errors)
        raw_id = row.get("vehicle_id", "").strip()
        if not raw_id:
            reader.error(MISSING_REQUIRED_VALUE, "vehicle_id", "vehicle_id is required", None)
            ok = False
            continue
        reader.entity_id_hint = raw_id
        if raw_id in seen_ids:
            reader.error(
                DUPLICATE_SOURCE_ID,
                "vehicle_id",
                f"vehicle_id {raw_id!r} also appears at row {seen_ids[raw_id]}",
                raw_id,
            )
            ok = False
            continue
        seen_ids[raw_id] = row_number

        vehicle_type = reader.required_enum("vehicle_type", VehicleType)
        seat_capacity = reader.required_int("seat_capacity")
        wheelchair_capacity = reader.required_int("wheelchair_capacity")
        avail_start = reader.required_datetime("availability_window_start")
        avail_end = reader.required_datetime("availability_window_end")

        if (
            vehicle_type is None
            or seat_capacity is None
            or wheelchair_capacity is None
            or avail_start is None
            or avail_end is None
        ):
            ok = False
            continue

        vehicle_types_used.add(vehicle_type)
        vehicles.append(
            Vehicle(
                vehicle_id=VehicleId(raw_id),
                vehicle_type=vehicle_type,
                seat_capacity=seat_capacity,
                wheelchair_capacity=wheelchair_capacity,
                availability_window=TimeWindow(start=avail_start, end=avail_end),
            )
        )
        row_provenance[("vehicle", raw_id)] = RowProvenance(
            columns.VEHICLES_FILE, row_number, raw_id
        )

    return (vehicles, vehicle_types_used) if ok else None


def _parse_drivers(
    rows: list[tuple[int, dict[str, str]]],
    row_errors: list[CsvRowError],
    row_provenance: dict[tuple[str, str], RowProvenance],
) -> list[Driver] | None:
    drivers: list[Driver] = []
    seen_ids: dict[str, int] = {}
    ok = True

    for row_number, row in rows:
        reader = _RowReader(columns.DRIVERS_FILE, row_number, row, row_errors)
        raw_id = row.get("driver_id", "").strip()
        if not raw_id:
            reader.error(MISSING_REQUIRED_VALUE, "driver_id", "driver_id is required", None)
            ok = False
            continue
        reader.entity_id_hint = raw_id
        if raw_id in seen_ids:
            reader.error(
                DUPLICATE_SOURCE_ID,
                "driver_id",
                f"driver_id {raw_id!r} also appears at row {seen_ids[raw_id]}",
                raw_id,
            )
            ok = False
            continue
        seen_ids[raw_id] = row_number

        shift_start = reader.required_datetime("shift_start")
        shift_end = reader.required_datetime("shift_end")
        qualifications = reader.enum_set("qualifications", DriverQualification)
        qualified_vehicle_types = reader.enum_set("qualified_vehicle_types", VehicleType)

        if (
            shift_start is None
            or shift_end is None
            or qualifications is None
            or qualified_vehicle_types is None
        ):
            ok = False
            continue

        drivers.append(
            Driver(
                driver_id=DriverId(raw_id),
                shift=TimeWindow(start=shift_start, end=shift_end),
                qualifications=qualifications,
                qualified_vehicle_types=qualified_vehicle_types,
            )
        )
        row_provenance[("driver", raw_id)] = RowProvenance(columns.DRIVERS_FILE, row_number, raw_id)

    return drivers if ok else None


def _parse_pairings(
    rows: list[tuple[int, dict[str, str]]],
    row_errors: list[CsvRowError],
    known_driver_ids: set[str],
    known_vehicle_ids: set[str],
) -> list[DriverVehiclePairing] | None:
    pairings: list[DriverVehiclePairing] = []
    ok = True

    for row_number, row in rows:
        reader = _RowReader(columns.PAIRINGS_FILE, row_number, row, row_errors)
        driver_id_raw = reader.required_str("driver_id")
        vehicle_id_raw = reader.required_str("vehicle_id")
        reader.entity_id_hint = f"{driver_id_raw or '?'}/{vehicle_id_raw or '?'}"

        if driver_id_raw is not None and driver_id_raw not in known_driver_ids:
            reader.error(
                UNKNOWN_REFERENCE,
                "driver_id",
                f"driver_id {driver_id_raw!r} does not reference an existing driver",
                driver_id_raw,
            )
            ok = False
        if vehicle_id_raw is not None and vehicle_id_raw not in known_vehicle_ids:
            reader.error(
                UNKNOWN_REFERENCE,
                "vehicle_id",
                f"vehicle_id {vehicle_id_raw!r} does not reference an existing vehicle",
                vehicle_id_raw,
            )
            ok = False

        start_lat = reader.required_coordinate("start_latitude", is_latitude=True)
        start_lon = reader.required_coordinate("start_longitude", is_latitude=False)
        start_label = reader.optional_str("start_label")

        end_lat_raw = row.get("end_latitude", "").strip()
        end_lon_raw = row.get("end_longitude", "").strip()
        end_location: Location | None = None
        end_ok = True
        if bool(end_lat_raw) != bool(end_lon_raw):
            reader.error(
                MISSING_REQUIRED_VALUE,
                "end_latitude/end_longitude",
                "end_latitude and end_longitude must both be present or both be empty",
                None,
            )
            end_ok = False
        elif end_lat_raw and end_lon_raw:
            end_lat = reader.required_coordinate("end_latitude", is_latitude=True)
            end_lon = reader.required_coordinate("end_longitude", is_latitude=False)
            end_label = reader.optional_str("end_label")
            if end_lat is None or end_lon is None:
                end_ok = False
            else:
                end_location = Location(latitude=end_lat, longitude=end_lon, label=end_label)

        row_ok = (
            driver_id_raw is not None
            and vehicle_id_raw is not None
            and driver_id_raw in known_driver_ids
            and vehicle_id_raw in known_vehicle_ids
            and start_lat is not None
            and start_lon is not None
            and end_ok
        )
        if not row_ok:
            ok = False
            continue

        assert driver_id_raw is not None
        assert vehicle_id_raw is not None
        assert start_lat is not None
        assert start_lon is not None

        pairings.append(
            DriverVehiclePairing(
                driver_id=DriverId(driver_id_raw),
                vehicle_id=VehicleId(vehicle_id_raw),
                start_location=Location(latitude=start_lat, longitude=start_lon, label=start_label),
                end_location=end_location,
            )
        )

    return pairings if ok else None


def _build_compatibility(
    vehicle_types_used: set[VehicleType],
    compat_file_present: bool,
    compat_rows: list[tuple[int, dict[str, str]]],
    row_errors: list[CsvRowError],
) -> VehicleTypeCompatibility | None:
    if not compat_file_present:
        return {vt: {vt} for vt in vehicle_types_used}

    compatibility: VehicleTypeCompatibility = {}
    seen_pairs: dict[tuple[VehicleType, VehicleType], int] = {}
    ok = True

    for row_number, row in compat_rows:
        reader = _RowReader(columns.COMPATIBILITY_FILE, row_number, row, row_errors)
        vehicle_type = reader.required_enum("vehicle_type", VehicleType)
        compatible_type = reader.required_enum("compatible_with_vehicle_type", VehicleType)
        if vehicle_type is None or compatible_type is None:
            ok = False
            continue
        pair = (vehicle_type, compatible_type)
        if pair in seen_pairs:
            reader.error(
                DUPLICATE_SOURCE_ID,
                None,
                f"({vehicle_type.value}, {compatible_type.value}) also appears at row "
                f"{seen_pairs[pair]}",
                None,
            )
            ok = False
            continue
        seen_pairs[pair] = row_number
        compatibility.setdefault(vehicle_type, set()).add(compatible_type)

    return compatibility if ok else None


def _map_canonical_error(
    error: InputValidationError,
    row_provenance: dict[tuple[str, str], RowProvenance],
) -> CsvRowError | CsvImportError:
    provenance: RowProvenance | None = None
    if error.trip_id is not None:
        provenance = row_provenance.get(("trip", str(error.trip_id)))
    elif error.vehicle_id is not None:
        provenance = row_provenance.get(("vehicle", str(error.vehicle_id)))
    elif error.driver_id is not None:
        provenance = row_provenance.get(("driver", str(error.driver_id)))

    if provenance is None:
        return CsvImportError(
            CANONICAL_VALIDATION_FAILED, "<request>", f"[{error.invariant}] {error.message}"
        )
    return CsvRowError(
        error_code=CANONICAL_VALIDATION_FAILED,
        source_file=provenance.source_file,
        source_row_number=provenance.source_row_number,
        source_entity_id=provenance.source_entity_id,
        field=error.invariant,
        message=error.message,
        raw_value=None,
    )


def import_csv_bundle(
    files: Mapping[str, bytes],
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    import_id_fn: Callable[[], str] = lambda: str(uuid.uuid4()),
) -> CsvImportResult:
    import_errors: list[CsvImportError] = []
    row_errors: list[CsvRowError] = []
    row_provenance: dict[tuple[str, str], RowProvenance] = {}
    row_counts: dict[str, int] = {}
    scheduling_request: SchedulingRequest | None = None
    schema_version = "0"

    for filename in columns.REQUIRED_FILES:
        if filename not in files:
            import_errors.append(
                CsvImportError(
                    MISSING_REQUIRED_FILE, filename, f"{filename} is required but was not provided"
                )
            )

    file_hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}

    parsed: dict[str, _ParsedFile] = {}
    if not import_errors:
        for filename in (*columns.REQUIRED_FILES, *columns.OPTIONAL_FILES):
            raw = files.get(filename)
            if raw is None:
                continue
            result, errs = _decode_and_parse(filename, raw)
            import_errors.extend(errs)
            if result is not None:
                parsed[filename] = result
                row_counts[filename] = len(result.rows)

    if not import_errors:
        header_specs: dict[str, Sequence[str]] = {
            columns.METADATA_FILE: columns.METADATA_COLUMNS,
            columns.TRIPS_FILE: columns.TRIPS_REQUIRED_COLUMNS,
            columns.VEHICLES_FILE: columns.VEHICLES_REQUIRED_COLUMNS,
            columns.DRIVERS_FILE: columns.DRIVERS_REQUIRED_COLUMNS,
            columns.PAIRINGS_FILE: columns.PAIRINGS_REQUIRED_COLUMNS,
        }
        if columns.COMPATIBILITY_FILE in parsed:
            header_specs[columns.COMPATIBILITY_FILE] = columns.COMPATIBILITY_REQUIRED_COLUMNS
        for filename, required_cols in header_specs.items():
            import_errors.extend(
                _check_required_columns(filename, parsed[filename].header, required_cols)
            )

    if not import_errors and parsed:
        metadata_rows = _rows_as_dicts(
            columns.METADATA_FILE,
            parsed[columns.METADATA_FILE].header,
            parsed[columns.METADATA_FILE].rows,
            row_errors,
        )
        if len(metadata_rows) != 1:
            import_errors.append(
                CsvImportError(
                    MALFORMED_CSV_STRUCTURE,
                    columns.METADATA_FILE,
                    f"metadata.csv must contain exactly one data row, found {len(metadata_rows)}",
                )
            )
        else:
            metadata_result = _parse_metadata(metadata_rows[0][1], row_errors)
            if metadata_result is not None:
                schema_version = metadata_result[2]

            trips_rows = _rows_as_dicts(
                columns.TRIPS_FILE,
                parsed[columns.TRIPS_FILE].header,
                parsed[columns.TRIPS_FILE].rows,
                row_errors,
            )
            vehicles_rows = _rows_as_dicts(
                columns.VEHICLES_FILE,
                parsed[columns.VEHICLES_FILE].header,
                parsed[columns.VEHICLES_FILE].rows,
                row_errors,
            )
            drivers_rows = _rows_as_dicts(
                columns.DRIVERS_FILE,
                parsed[columns.DRIVERS_FILE].header,
                parsed[columns.DRIVERS_FILE].rows,
                row_errors,
            )
            pairings_rows = _rows_as_dicts(
                columns.PAIRINGS_FILE,
                parsed[columns.PAIRINGS_FILE].header,
                parsed[columns.PAIRINGS_FILE].rows,
                row_errors,
            )
            compat_rows = (
                _rows_as_dicts(
                    columns.COMPATIBILITY_FILE,
                    parsed[columns.COMPATIBILITY_FILE].header,
                    parsed[columns.COMPATIBILITY_FILE].rows,
                    row_errors,
                )
                if columns.COMPATIBILITY_FILE in parsed
                else []
            )

            trips_result = _parse_trips(trips_rows, row_errors, row_provenance)
            vehicles_result = _parse_vehicles(vehicles_rows, row_errors, row_provenance)
            drivers_result = _parse_drivers(drivers_rows, row_errors, row_provenance)

            known_driver_ids = {row.get("driver_id", "").strip() for _, row in drivers_rows} - {""}
            known_vehicle_ids = {row.get("vehicle_id", "").strip() for _, row in vehicles_rows} - {
                ""
            }
            pairings_result = _parse_pairings(
                pairings_rows, row_errors, known_driver_ids, known_vehicle_ids
            )

            vehicle_types_used = vehicles_result[1] if vehicles_result is not None else set()
            compatibility_result = _build_compatibility(
                vehicle_types_used, columns.COMPATIBILITY_FILE in parsed, compat_rows, row_errors
            )

            if (
                not row_errors
                and metadata_result is not None
                and trips_result is not None
                and vehicles_result is not None
                and drivers_result is not None
                and pairings_result is not None
                and compatibility_result is not None
            ):
                operating_day, operating_day_timezone, schema_version = metadata_result
                if schema_version != "1":
                    import_errors.append(
                        CsvImportError(
                            UNSUPPORTED_SCHEMA_VERSION,
                            columns.METADATA_FILE,
                            f'schema_version {schema_version!r} is not supported (expected "1")',
                        )
                    )
                else:
                    candidate_request = SchedulingRequest(
                        operating_day=operating_day,
                        operating_day_timezone=operating_day_timezone,
                        trips=trips_result,
                        vehicles=vehicles_result[0],
                        drivers=drivers_result,
                        pairings=pairings_result,
                        vehicle_type_compatibility=compatibility_result,
                    )
                    for iv_error in validate_scheduling_request(candidate_request):
                        mapped = _map_canonical_error(iv_error, row_provenance)
                        if isinstance(mapped, CsvRowError):
                            row_errors.append(mapped)
                        else:
                            import_errors.append(mapped)
                    if not row_errors and not import_errors:
                        scheduling_request = candidate_request

    rejected_counts = {
        filename: len({e.source_row_number for e in row_errors if e.source_file == filename})
        for filename in row_counts
    }
    accepted_counts = {
        filename: max(row_counts[filename] - rejected_counts.get(filename, 0), 0)
        for filename in row_counts
    }
    bundle_bytes = b"".join(files[name] for name in sorted(files))
    provenance = ImportProvenance(
        import_id=import_id_fn(),
        source_type="csv",
        imported_at=now_fn(),
        schema_version=schema_version,
        file_hashes=file_hashes,
        bundle_fingerprint=hashlib.sha256(bundle_bytes).hexdigest(),
        row_counts=row_counts,
        accepted_counts=accepted_counts,
        rejected_counts=rejected_counts,
    )

    return CsvImportResult(
        success=scheduling_request is not None,
        scheduling_request=scheduling_request,
        provenance=provenance,
        row_errors=row_errors,
        import_errors=import_errors,
        row_provenance=row_provenance,
    )
