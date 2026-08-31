"""Typed contracts for building an approved-schedule export bundle (docs/specs/exports.md).

This module defines shape only -- no orchestration, serialization, or persistence logic lives
here, mirroring comparison_types.py's/approval_types.py's own "shape only" convention.

**Read before using anything in this module or dispatch_api.services.exports**: an export bundle
built from these types proves only that a human explicitly approved the exact proposal it
represents (see dispatch_api.services.approval's own docstring) -- it does NOT prove routing
conditions remain current, that the underlying TravelEstimate inputs are still applicable, or
that the proposal is safe to execute/dispatch. `routing_snapshot_bound` on ExportManifest is
always False; no future caller may treat an export bundle as proof of operational readiness.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

EXPORT_SCHEMA_VERSION = "v1"
"""Identifies the exported file/column/manifest semantics only -- fully distinct from the HTTP
/v1 path version, FINGERPRINT_SCHEMA_VERSION, COMPARISON_SCHEMA_VERSION, OBJECTIVE_SET_IDENTIFIER,
and the Alembic migration revision (docs/specs/exports.md section 22)."""

EXPORT_TYPE = "schedule_and_exceptions_zip"
"""V1 has exactly one export type -- no format negotiation exists (docs/specs/exports.md Q2)."""

ROUTING_CAVEAT_TEXT = (
    "This export represents a human-approved proposal. Current routing conditions have not "
    "been independently revalidated for execution."
)
"""Stable, factual, compact -- never "execution ready"/"routing verified"/"dispatch ready" or any
synonym (docs/specs/exports.md section 8)."""


@dataclass(frozen=True)
class ScheduleExportRow:
    """One row of schedule.csv -- one scheduled Assignment joined with its Trip's location/
    appointment-time data (docs/specs/exports.md section 15). Every field is sourced directly
    from a persisted/reconstructed field; nothing is reverse-engineered or guessed."""

    trip_id: str
    driver_id: str
    vehicle_id: str
    scheduled_pickup_time: datetime
    scheduled_dropoff_time: datetime
    appointment_time: datetime | None
    appointment_lateness_seconds: int | None
    pickup_location_label: str | None
    pickup_latitude: float
    pickup_longitude: float
    dropoff_location_label: str | None
    dropoff_latitude: float
    dropoff_longitude: float


@dataclass(frozen=True)
class ExceptionExportRow:
    """One row of exceptions.csv -- one UnscheduledTripReason (docs/specs/exports.md section 16).
    One row per reason, never per trip -- a trip with multiple reasons emits multiple rows."""

    trip_id: str
    reason_code: str
    fact_code: str | None
    fact_details_json: str | None
    explanation_text: str | None


@dataclass(frozen=True)
class ExportManifest:
    """manifest.json's typed shape (docs/specs/exports.md section 17). exported_at is always the
    one generated_at value threaded through the whole build -- reused verbatim on a regenerated
    replay, never recomputed (see dispatch_api.services.exports.build_export_manifest)."""

    export_schema_version: str
    export_id: str
    proposal_id: str
    proposal_version: int
    proposal_kind: Literal["generated", "simulated"]
    proposal_fingerprint: str
    input_fingerprint: str
    approval_id: str
    approved_at: datetime
    exported_at: datetime
    schedule_row_count: int
    exception_row_count: int
    routing_snapshot_bound: bool
    operational_readiness: bool
    routing_caveat: str
