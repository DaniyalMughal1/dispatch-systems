"""CSV connector — the first inbound connector (docs/specs/csv-import.md).

Maps a fixed-schema CSV bundle into the existing canonical SchedulingRequest. Pure adapter: never
calls the optimizer or dispatch_api.services; never raises for malformed user data.
"""

from dispatch_api.connectors.csv.importer import import_csv_bundle
from dispatch_api.connectors.csv.types import (
    CsvImportError,
    CsvImportResult,
    CsvRowError,
    ImportProvenance,
    RowProvenance,
)

__all__ = [
    "CsvImportError",
    "CsvImportResult",
    "CsvRowError",
    "ImportProvenance",
    "RowProvenance",
    "import_csv_bundle",
]
