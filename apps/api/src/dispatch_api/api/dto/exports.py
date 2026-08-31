"""Request DTO for POST /v1/schedules/{proposal_id}/exports (docs/specs/exports.md section 18).

No `format`/`export_type` field -- V1 has exactly one bundle format, so there is nothing to
negotiate (Q2). The success response is the raw ZIP bytes, not a Pydantic model -- there is no
response DTO here.
"""

from pydantic import BaseModel


class ExportRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}

    expected_proposal_fingerprint: str
    expected_input_fingerprint: str
