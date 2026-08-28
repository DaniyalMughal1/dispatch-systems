"""Correlation-ID resolution (docs/specs/scheduling-api.md section 6).

One canonical header, `Correlation-ID`, resolved once per request. For /generate and /simulate,
the resolved value (or None if absent) flows straight into ScheduleCommand.correlation_id --
the service layer's own UUID4 default applies when None, never duplicated here. For /compare,
the resolved value is used only for the audit event and response header, never passed into
compare_proposals().
"""

import uuid

from fastapi import Header

CORRELATION_ID_HEADER = "Correlation-ID"


def resolve_service_correlation_id(
    correlation_id: str | None = Header(default=None, alias=CORRELATION_ID_HEADER),
) -> str | None:
    """For /generate and /simulate: None means "let the service default apply", never minted
    here. A present-but-blank header is passed through unchanged -- the service layer's own
    InvalidScheduleCommandError already rejects it; not duplicated at this layer."""
    return correlation_id


def resolve_request_correlation_id(
    correlation_id: str | None = Header(default=None, alias=CORRELATION_ID_HEADER),
) -> str:
    """For every request (including /compare and /healthz): always resolves to a concrete
    value, generating a UUID4 here only when the header is absent -- purely for this request's
    own audit-event row and response header, never passed into compare_proposals()."""
    if correlation_id is not None and correlation_id.strip() != "":
        return correlation_id
    return str(uuid.uuid4())
