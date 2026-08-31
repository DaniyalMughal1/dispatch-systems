"""Pure, deterministic builders for an approved-schedule export bundle (docs/specs/exports.md
sections 6/15/16/17).

Pure: no I/O, no database session, no scheduling/optimizer/simulation call, no LLM. Mirrors
dispatch_api.services.comparison's/approval's own pure, side-effect-free shape. The caller (the
HTTP router) is responsible for loading the canonical proposal/request/approval and calling
require_exact_proposal_approval() BEFORE calling anything here -- this module never calls the
approval service itself, and never re-derives approval from anything other than an already-
checked ApprovalFact-shaped caller input.

generated_at/exported_at is always supplied BY THE CALLER, never computed here via
datetime.now(UTC) -- this is what makes a regenerated idempotent replay byte-identical to the
original (docs/specs/exports.md section 11).
"""

import json
import uuid
from datetime import datetime
from typing import Literal

from dispatch_api.explanations import ScheduledFactCode, SchedulingExplanation
from dispatch_api.models import SchedulingRequest, SchedulingResult

from .exports_types import (
    EXPORT_SCHEMA_VERSION,
    ROUTING_CAVEAT_TEXT,
    ExceptionExportRow,
    ExportManifest,
    ScheduleExportRow,
)


class ExportInternalError(Exception):
    """Raised when an Assignment references a trip_id absent from the reconstructed
    SchedulingRequest -- should be structurally impossible in normal operation (an Assignment
    always comes from the same request the schedule was computed against). A data-integrity
    defect, never a caller mistake -- mapped by the router to a defensive 500, never silently
    skipped (docs/specs/exports.md section 15)."""


def build_approved_schedule_export(
    *, schedule: SchedulingResult, explanation: SchedulingExplanation, request: SchedulingRequest
) -> tuple[ScheduleExportRow, ...]:
    """One row per scheduled Assignment, joined with its Trip's location/appointment-time data.
    Sorted deterministically by (driver_id, vehicle_id, scheduled_pickup_time, trip_id) --
    matches apps/web's ScheduleView.tsx grouping convention, trip_id as a final tiebreak."""
    trips_by_id = {trip.trip_id: trip for trip in request.trips}
    lateness_by_trip_id = _lateness_by_trip_id(explanation)

    rows = []
    for assignment in schedule.assignments:
        trip = trips_by_id.get(assignment.trip_id)
        if trip is None:
            raise ExportInternalError(
                f"assignment references trip_id {assignment.trip_id!r} not found in the "
                "reconstructed SchedulingRequest"
            )
        rows.append(
            ScheduleExportRow(
                trip_id=str(assignment.trip_id),
                driver_id=str(assignment.driver_id),
                vehicle_id=str(assignment.vehicle_id),
                scheduled_pickup_time=assignment.scheduled_pickup_time,
                scheduled_dropoff_time=assignment.scheduled_dropoff_time,
                appointment_time=trip.appointment_time,
                appointment_lateness_seconds=lateness_by_trip_id.get(assignment.trip_id),
                pickup_location_label=trip.pickup_location.label,
                pickup_latitude=trip.pickup_location.latitude,
                pickup_longitude=trip.pickup_location.longitude,
                dropoff_location_label=trip.dropoff_location.label,
                dropoff_latitude=trip.dropoff_location.latitude,
                dropoff_longitude=trip.dropoff_location.longitude,
            )
        )
    rows.sort(key=lambda r: (r.driver_id, r.vehicle_id, r.scheduled_pickup_time, r.trip_id))
    return tuple(rows)


def _lateness_by_trip_id(explanation: SchedulingExplanation) -> dict[object, int]:
    lateness: dict[object, int] = {}
    for assignment_explanation in explanation.assignment_explanations:
        for fact in assignment_explanation.facts:
            if (
                fact.code == ScheduledFactCode.APPOINTMENT_LATENESS
                and fact.lateness_seconds is not None
            ):
                lateness[assignment_explanation.trip_id] = fact.lateness_seconds
    return lateness


def build_exception_report_export(
    *, explanation: SchedulingExplanation
) -> tuple[ExceptionExportRow, ...]:
    """One row per UnscheduledTripReason (per reason, not per trip) -- a trip with multiple
    violated constraints/reasons emits multiple rows, never a flattened comma-separated
    combination. Sorted deterministically by (trip_id, reason_code)."""
    rows = []
    for exception_explanation in explanation.exception_explanations:
        for reason in exception_explanation.reasons:
            source_violation = reason.source_violation
            fact_code = (
                source_violation.constraint_type.value if source_violation is not None else None
            )
            explanation_text = source_violation.message if source_violation is not None else None
            fact_details_json = _fact_details_json(
                candidate_driver_id=(
                    str(reason.candidate_driver_id)
                    if reason.candidate_driver_id is not None
                    else None
                ),
                candidate_vehicle_id=(
                    str(reason.candidate_vehicle_id)
                    if reason.candidate_vehicle_id is not None
                    else None
                ),
            )
            rows.append(
                ExceptionExportRow(
                    trip_id=str(reason.trip_id),
                    reason_code=reason.code.value,
                    fact_code=fact_code,
                    fact_details_json=fact_details_json,
                    explanation_text=explanation_text,
                )
            )
    rows.sort(key=lambda r: (r.trip_id, r.reason_code))
    return tuple(rows)


def _fact_details_json(
    *, candidate_driver_id: str | None, candidate_vehicle_id: str | None
) -> str | None:
    """Deterministic, compact JSON (fixed key order, no incidental whitespace) capturing the
    reason's own structured candidate data. Empty (None) when neither candidate id is present --
    never written as "{}" merely to have something there (docs/specs/exports.md section 16)."""
    if candidate_driver_id is None and candidate_vehicle_id is None:
        return None
    return json.dumps(
        {"candidate_driver_id": candidate_driver_id, "candidate_vehicle_id": candidate_vehicle_id},
        sort_keys=True,
        separators=(",", ":"),
    )


def build_export_manifest(
    *,
    export_id: uuid.UUID,
    proposal_id: uuid.UUID,
    proposal_version: int,
    proposal_kind: Literal["generated", "simulated"],
    proposal_fingerprint: str,
    input_fingerprint: str,
    approval_id: uuid.UUID,
    approved_at: datetime,
    exported_at: datetime,
    schedule_row_count: int,
    exception_row_count: int,
) -> ExportManifest:
    """routing_snapshot_bound/operational_readiness are always False -- this stage never proves
    either (docs/specs/exports.md Q1/section 8). exported_at must be the SAME generated_at value
    used to build the schedule/exception rows and the ZIP entry timestamps -- the caller is
    responsible for threading one single value through the whole build."""
    return ExportManifest(
        export_schema_version=EXPORT_SCHEMA_VERSION,
        export_id=str(export_id),
        proposal_id=str(proposal_id),
        proposal_version=proposal_version,
        proposal_kind=proposal_kind,
        proposal_fingerprint=proposal_fingerprint,
        input_fingerprint=input_fingerprint,
        approval_id=str(approval_id),
        approved_at=approved_at,
        exported_at=exported_at,
        schedule_row_count=schedule_row_count,
        exception_row_count=exception_row_count,
        routing_snapshot_bound=False,
        operational_readiness=False,
        routing_caveat=ROUTING_CAVEAT_TEXT,
    )
