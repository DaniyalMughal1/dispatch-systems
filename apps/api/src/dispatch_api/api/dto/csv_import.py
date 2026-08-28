"""DTOs for POST /v1/imports/csv (docs/specs/frontend.md section 8).

Typed mirror of dispatch_api.connectors.csv.types.CsvImportResult -- the router only maps field
names, it never inspects or revalidates CSV content itself (that stays entirely inside
import_csv_bundle).
"""

from pydantic import BaseModel

from dispatch_api.connectors.csv.types import (
    CsvImportError,
    CsvImportResult,
    CsvRowError,
    ImportProvenance,
    RowProvenance,
)

from .scheduling_request import SchedulingRequestDTO, scheduling_request_dto


class RowProvenanceEntryDTO(BaseModel):
    entity_kind: str
    entity_id: str
    source_file: str
    source_row_number: int
    source_entity_id: str | None


class ImportProvenanceDTO(BaseModel):
    import_id: str
    source_type: str
    imported_at: str
    schema_version: str
    file_hashes: dict[str, str]
    bundle_fingerprint: str
    row_counts: dict[str, int]
    accepted_counts: dict[str, int]
    rejected_counts: dict[str, int]


class CsvRowErrorDTO(BaseModel):
    error_code: str
    source_file: str
    source_row_number: int
    source_entity_id: str | None
    field: str | None
    message: str
    raw_value: str | None


class CsvImportErrorDTO(BaseModel):
    error_code: str
    source_file: str
    message: str


class CsvImportResponseDTO(BaseModel):
    success: bool
    scheduling_request: SchedulingRequestDTO | None
    provenance: ImportProvenanceDTO | None
    row_provenance: list[RowProvenanceEntryDTO]
    row_errors: list[CsvRowErrorDTO]
    import_errors: list[CsvImportErrorDTO]


def _row_provenance_dto(provenance: ImportProvenance) -> ImportProvenanceDTO:
    return ImportProvenanceDTO(
        import_id=provenance.import_id,
        source_type=provenance.source_type,
        imported_at=provenance.imported_at.isoformat(),
        schema_version=provenance.schema_version,
        file_hashes=provenance.file_hashes,
        bundle_fingerprint=provenance.bundle_fingerprint,
        row_counts=provenance.row_counts,
        accepted_counts=provenance.accepted_counts,
        rejected_counts=provenance.rejected_counts,
    )


def _row_error_dto(error: CsvRowError) -> CsvRowErrorDTO:
    return CsvRowErrorDTO(
        error_code=error.error_code,
        source_file=error.source_file,
        source_row_number=error.source_row_number,
        source_entity_id=error.source_entity_id,
        field=error.field,
        message=error.message,
        raw_value=error.raw_value,
    )


def _import_error_dto(error: CsvImportError) -> CsvImportErrorDTO:
    return CsvImportErrorDTO(
        error_code=error.error_code, source_file=error.source_file, message=error.message
    )


def _row_provenance_entries(
    row_provenance: dict[tuple[str, str], RowProvenance],
) -> list[RowProvenanceEntryDTO]:
    return [
        RowProvenanceEntryDTO(
            entity_kind=entity_kind,
            entity_id=entity_id,
            source_file=provenance.source_file,
            source_row_number=provenance.source_row_number,
            source_entity_id=provenance.source_entity_id,
        )
        for (entity_kind, entity_id), provenance in sorted(row_provenance.items())
    ]


def csv_import_response(result: CsvImportResult) -> CsvImportResponseDTO:
    return CsvImportResponseDTO(
        success=result.success,
        scheduling_request=(
            scheduling_request_dto(result.scheduling_request)
            if result.scheduling_request is not None
            else None
        ),
        provenance=(
            _row_provenance_dto(result.provenance) if result.provenance is not None else None
        ),
        row_provenance=_row_provenance_entries(result.row_provenance),
        row_errors=[_row_error_dto(e) for e in result.row_errors],
        import_errors=[_import_error_dto(e) for e in result.import_errors],
    )
