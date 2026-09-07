"""POST /v1/imports/csv (docs/specs/frontend.md section 8).

Thin HTTP adapter over dispatch_api.connectors.csv.import_csv_bundle -- this module never
inspects CSV content itself; it only reads uploaded bytes and forwards them. Malformed CSV data is
never a 4xx/5xx: this endpoint always returns 200 with a typed CsvImportResponseDTO whose
`success` field mirrors CsvImportResult.success exactly, matching the connector's own
never-raises-for-malformed-user-data contract. Only a genuine transport/schema failure (handled by
FastAPI's existing RequestValidationError path) or a request-size violation
(PayloadSizeLimitMiddleware in app.py) produces a non-200 status.
"""

from fastapi import APIRouter, Depends, File, UploadFile

from dispatch_api.connectors.csv import columns, import_csv_bundle

from ..auth import CallerContext, get_caller_context
from ..dto.csv_import import CsvImportResponseDTO, csv_import_response

router = APIRouter(prefix="/v1/imports", tags=["imports"])


@router.post("/csv", status_code=200, operation_id="importCsvV1")
async def import_csv_endpoint(
    metadata: UploadFile | None = File(default=None),
    trips: UploadFile | None = File(default=None),
    vehicles: UploadFile | None = File(default=None),
    drivers: UploadFile | None = File(default=None),
    pairings: UploadFile | None = File(default=None),
    vehicle_type_compatibility: UploadFile | None = File(default=None),
    caller: CallerContext = Depends(get_caller_context),
) -> CsvImportResponseDTO:
    # Authenticated because operational data is in transit (docs/specs/access-control.md
    # section 1); nothing is persisted here, so the caller context is required but unused.
    del caller
    uploads: dict[str, UploadFile | None] = {
        columns.METADATA_FILE: metadata,
        columns.TRIPS_FILE: trips,
        columns.VEHICLES_FILE: vehicles,
        columns.DRIVERS_FILE: drivers,
        columns.PAIRINGS_FILE: pairings,
        columns.COMPATIBILITY_FILE: vehicle_type_compatibility,
    }
    files: dict[str, bytes] = {}
    for filename, upload in uploads.items():
        if upload is not None:
            files[filename] = await upload.read()

    result = import_csv_bundle(files)
    return csv_import_response(result)
