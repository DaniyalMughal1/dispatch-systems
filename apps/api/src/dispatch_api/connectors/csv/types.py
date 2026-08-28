"""Typed result shapes for the CSV import connector (docs/specs/csv-import.md sections 5, 7, 8).

Every CSV-specific concept (rows, headers, filenames, line numbers) stays inside these types and
the connector that produces them. The only thing that crosses into the canonical domain is
CsvImportResult.scheduling_request itself, built from the existing, unmodified
dispatch_api.models/dispatch_api.validation.
"""

from dataclasses import dataclass
from datetime import datetime

from dispatch_api.models import SchedulingRequest

# --- Row-level error codes (docs/specs/csv-import.md section 7) -----------------------------

MISSING_REQUIRED_VALUE = "MISSING_REQUIRED_VALUE"
INVALID_INTEGER = "INVALID_INTEGER"
INVALID_DATETIME = "INVALID_DATETIME"
INVALID_DATE = "INVALID_DATE"
INVALID_TIMEZONE = "INVALID_TIMEZONE"
INVALID_ENUM = "INVALID_ENUM"
INVALID_COORDINATE = "INVALID_COORDINATE"
DUPLICATE_SOURCE_ID = "DUPLICATE_SOURCE_ID"
UNKNOWN_REFERENCE = "UNKNOWN_REFERENCE"
MALFORMED_ROW = "MALFORMED_ROW"
FIELD_TOO_LONG = "FIELD_TOO_LONG"
CANONICAL_VALIDATION_FAILED = "CANONICAL_VALIDATION_FAILED"
# Reserved for pattern completeness; unreachable in V1 (no boolean-typed field exists in the
# current domain model). See docs/specs/csv-import.md section 7.
INVALID_BOOLEAN = "INVALID_BOOLEAN"

# --- Import-level error codes (docs/specs/csv-import.md section 8) --------------------------

MISSING_REQUIRED_FILE = "MISSING_REQUIRED_FILE"
MISSING_REQUIRED_COLUMN = "MISSING_REQUIRED_COLUMN"
INVALID_ENCODING = "INVALID_ENCODING"
EMPTY_FILE = "EMPTY_FILE"
FILE_TOO_LARGE = "FILE_TOO_LARGE"
TOO_MANY_ROWS = "TOO_MANY_ROWS"
UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
MALFORMED_CSV_STRUCTURE = "MALFORMED_CSV_STRUCTURE"


@dataclass(frozen=True)
class RowProvenance:
    """Where one accepted entity came from in the submitted CSV bundle."""

    source_file: str
    source_row_number: int  # 1-indexed as it appears in the physical file; header = row 1
    source_entity_id: str | None  # None only if the id column itself failed to parse


@dataclass(frozen=True)
class ImportProvenance:
    """Import-level provenance for later reconciliation. Content digests only — see section 5."""

    import_id: str
    source_type: str
    imported_at: datetime
    schema_version: str
    file_hashes: dict[str, str]
    bundle_fingerprint: str
    row_counts: dict[str, int]
    accepted_counts: dict[str, int]
    rejected_counts: dict[str, int]


@dataclass(frozen=True)
class CsvRowError:
    error_code: str
    source_file: str
    source_row_number: int
    source_entity_id: str | None
    field: str | None
    message: str
    raw_value: str | None


@dataclass(frozen=True)
class CsvImportError:
    error_code: str
    source_file: str
    message: str


@dataclass(frozen=True)
class CsvImportResult:
    success: bool
    scheduling_request: SchedulingRequest | None
    provenance: ImportProvenance | None
    row_errors: list[CsvRowError]
    import_errors: list[CsvImportError]
    row_provenance: dict[tuple[str, str], RowProvenance]
