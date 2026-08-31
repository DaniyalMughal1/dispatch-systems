"""Deterministic CSV/JSON byte serialization for an export bundle (docs/specs/exports.md
sections 13/14/15/16/17).

Pure: converts already-built typed rows/manifest (dispatch_api.services.exports_types) into
bytes. Never mutates canonical persisted or domain data -- formula-injection escaping (section
13) applies only to the rendered representation produced here.
"""

import csv
import io
import json
from collections.abc import Sequence

from .exports_types import ExceptionExportRow, ExportManifest, ScheduleExportRow

_FORMULA_PREFIXES = ("=", "+", "-", "@")

SCHEDULE_CSV_HEADER = (
    "trip_id",
    "driver_id",
    "vehicle_id",
    "scheduled_pickup_time",
    "scheduled_dropoff_time",
    "appointment_time",
    "appointment_lateness_seconds",
    "pickup_location_label",
    "pickup_latitude",
    "pickup_longitude",
    "dropoff_location_label",
    "dropoff_latitude",
    "dropoff_longitude",
)

EXCEPTIONS_CSV_HEADER = (
    "trip_id",
    "reason_code",
    "fact_code",
    "fact_details_json",
    "explanation_text",
)


def _escape_text_cell(value: str | None) -> str:
    """Formula-injection mitigation (docs/specs/exports.md section 13): applied ONLY to
    string/text-typed values, by source field type -- never to a rendered numeric string, so a
    negative number's leading "-" is never mistaken for an injection prefix. A leading apostrophe
    is trivially reversible by a human reader and never deletes any character; canonical data is
    never touched, only this rendered byte representation."""
    if value is None:
        return ""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _numeric_cell(value: float | int | None) -> str:
    """Numeric fields are never escaped, regardless of sign (docs/specs/exports.md section 13)."""
    return "" if value is None else str(value)


def _datetime_cell(value: object) -> str:
    if value is None:
        return ""
    isoformat = getattr(value, "isoformat", None)
    assert isoformat is not None
    result: str = isoformat()
    return result


def _write_csv_bytes(header: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> bytes:
    """UTF-8 with a BOM (utf-8-sig, docs/specs/exports.md section 14) -- these are
    operator-facing artifacts realistically opened in Excel on Windows, which mis-detects
    encoding and mangles non-ASCII characters without a BOM. csv.writer's own default \\r\\n line
    terminator (RFC 4180) is used unmodified."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def serialize_schedule_csv(rows: tuple[ScheduleExportRow, ...]) -> bytes:
    csv_rows = [
        (
            _escape_text_cell(row.trip_id),
            _escape_text_cell(row.driver_id),
            _escape_text_cell(row.vehicle_id),
            _datetime_cell(row.scheduled_pickup_time),
            _datetime_cell(row.scheduled_dropoff_time),
            _datetime_cell(row.appointment_time),
            _numeric_cell(row.appointment_lateness_seconds),
            _escape_text_cell(row.pickup_location_label),
            _numeric_cell(row.pickup_latitude),
            _numeric_cell(row.pickup_longitude),
            _escape_text_cell(row.dropoff_location_label),
            _numeric_cell(row.dropoff_latitude),
            _numeric_cell(row.dropoff_longitude),
        )
        for row in rows
    ]
    return _write_csv_bytes(SCHEDULE_CSV_HEADER, csv_rows)


def serialize_exceptions_csv(rows: tuple[ExceptionExportRow, ...]) -> bytes:
    csv_rows = [
        (
            _escape_text_cell(row.trip_id),
            _escape_text_cell(row.reason_code),
            _escape_text_cell(row.fact_code),
            _escape_text_cell(row.fact_details_json),
            _escape_text_cell(row.explanation_text),
        )
        for row in rows
    ]
    return _write_csv_bytes(EXCEPTIONS_CSV_HEADER, csv_rows)


def serialize_manifest_json(manifest: ExportManifest) -> bytes:
    """Fixed key order (matching docs/specs/exports.md section 17 exactly), indent=2 for human
    readability (an operator may open this directly), UTF-8, no BOM -- BOM is a CSV/Excel-specific
    accommodation, not needed for JSON. Deterministic: identical input always produces identical
    bytes."""
    payload = {
        "export_schema_version": manifest.export_schema_version,
        "export_id": manifest.export_id,
        "proposal_id": manifest.proposal_id,
        "proposal_version": manifest.proposal_version,
        "proposal_kind": manifest.proposal_kind,
        "proposal_fingerprint": manifest.proposal_fingerprint,
        "input_fingerprint": manifest.input_fingerprint,
        "approval_id": manifest.approval_id,
        "approved_at": manifest.approved_at.isoformat(),
        "exported_at": manifest.exported_at.isoformat(),
        "schedule_row_count": manifest.schedule_row_count,
        "exception_row_count": manifest.exception_row_count,
        "routing_snapshot_bound": manifest.routing_snapshot_bound,
        "operational_readiness": manifest.operational_readiness,
        "routing_caveat": manifest.routing_caveat,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
