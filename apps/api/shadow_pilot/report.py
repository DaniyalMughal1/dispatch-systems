"""Typed report shapes for one shadow-pilot run, plus JSON and Markdown rendering.

Every number here is derived from the real product path's own outputs (import response, persisted
proposal, independent validator, deterministic explanations) or from travel estimates the run's
provider returned for the assigned sequences. Nothing is estimated or invented: a value that could
not be computed is `None`, with the reason stated in the neighbouring `detail`/`basis` field.
"""

import json
from dataclasses import asdict, dataclass, field
from typing import Literal

SCHEMA_VERSION = "1"

Status = Literal["ok", "failed"]


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    version: str
    routing_mode: str
    synthetic: bool
    api_key_env_var: str | None
    note: str


@dataclass(frozen=True)
class InputInfo:
    source: Literal["dataset", "csv_dir"]
    dataset_name: str | None
    csv_dir: str | None
    bundle_dir: str
    bundle_fingerprint: str | None
    file_hashes: dict[str, str]


@dataclass(frozen=True)
class ImportSummary:
    success: bool
    row_counts: dict[str, int]
    accepted_counts: dict[str, int]
    rejected_counts: dict[str, int]
    import_errors: list[dict[str, object]]
    row_errors: list[dict[str, object]]


@dataclass(frozen=True)
class ProposalInfo:
    proposal_id: str
    proposal_version: int
    kind: str
    objective_set: str
    input_fingerprint: str
    proposal_fingerprint: str
    correlation_id: str
    generated_at: str


@dataclass(frozen=True)
class ValidationSummary:
    valid: bool
    violation_count: int
    violation_codes: list[str]


@dataclass(frozen=True)
class Counts:
    total_trips: int
    assigned_trips: int
    unresolved_trips: int
    coverage_percent: float | None
    pairings: int
    vehicles_used: int
    drivers_used: int


@dataclass(frozen=True)
class UnresolvedTrip:
    trip_id: str
    reason_codes: list[str]
    messages: list[str]


@dataclass(frozen=True)
class ExceptionSummary:
    by_reason_code: dict[str, int]
    trips: list[UnresolvedTrip]


@dataclass(frozen=True)
class ObjectiveSummary:
    objective_set: str
    trips_with_appointment: int
    assigned_trips_with_appointment: int
    total_appointment_lateness_seconds: int
    max_appointment_lateness_seconds: int
    late_trip_count: int


@dataclass(frozen=True)
class LegTotals:
    legs: int
    seconds: int
    meters: int
    unavailable_legs: int


@dataclass(frozen=True)
class PairingTravel:
    driver_id: str
    vehicle_id: str
    assigned_trips: int
    loaded: LegTotals
    deadhead: LegTotals
    returns_to_end_location: bool


@dataclass(frozen=True)
class TravelSummary:
    basis: str
    loaded: LegTotals
    deadhead: LegTotals
    total_seconds: int
    total_meters: int
    by_pairing: list[PairingTravel]


@dataclass(frozen=True)
class AssignmentRow:
    trip_id: str
    driver_id: str
    vehicle_id: str
    scheduled_pickup_time: str
    scheduled_dropoff_time: str
    appointment_time: str | None
    lateness_seconds: int | None
    pickup_label: str | None
    dropoff_label: str | None


@dataclass(frozen=True)
class ReproducibilityCheck:
    performed: bool
    identical: bool | None
    detail: str
    other_proposal_fingerprint: str | None = None


@dataclass(frozen=True)
class Reproducibility:
    in_process: ReproducibilityCheck
    fresh_process: ReproducibilityCheck


@dataclass(frozen=True)
class ExportSummary:
    requested: bool
    approval_id: str | None = None
    export_id: str | None = None
    file: str | None = None
    content_sha256: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Outcome:
    status: Status
    stage_failed: str | None = None
    error: dict[str, object] | None = None


@dataclass(frozen=True)
class ShadowPilotReport:
    schema_version: str
    run_id: str
    label: str | None
    started_at: str
    finished_at: str
    output_dir: str
    database: str
    provider: ProviderInfo | None
    input: InputInfo | None
    import_summary: ImportSummary | None
    proposal: ProposalInfo | None
    validation: ValidationSummary | None
    counts: Counts | None
    exceptions: ExceptionSummary | None
    objective: ObjectiveSummary | None
    travel: TravelSummary | None
    assignments: list[AssignmentRow]
    reproducibility: Reproducibility
    export: ExportSummary
    timings_seconds: dict[str, float]
    files: dict[str, str]
    outcome: Outcome
    warnings: list[str] = field(default_factory=list)

    def to_json_dict(self) -> dict[str, object]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_json_dict(), indent=2, sort_keys=True) + "\n"

    def to_markdown(self) -> str:
        return render_markdown(self)


def _seconds_to_hm(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    return f"{hours}h{minutes:02d}m"


def render_markdown(report: ShadowPilotReport) -> str:
    lines: list[str] = []
    lines.append(f"# Shadow pilot run `{report.run_id}`")
    lines.append("")
    if report.label:
        lines.append(f"Label: {report.label}")
    lines.append(f"Started {report.started_at}, finished {report.finished_at}.")
    if report.provider is not None:
        synthetic = " (SYNTHETIC routing, not real roads)" if report.provider.synthetic else ""
        lines.append(
            f"Travel provider: {report.provider.name} {report.provider.version} / "
            f"{report.provider.routing_mode}{synthetic}."
        )
    lines.append(f"Database: {report.database}.")
    lines.append("")
    lines.append(f"**Outcome: {report.outcome.status.upper()}**")
    if report.outcome.stage_failed:
        lines.append(f"Failed at stage `{report.outcome.stage_failed}`: {report.outcome.error}")
    lines.append("")

    if report.input is not None:
        lines.append("## Input")
        lines.append("")
        source = (
            f"sample dataset `{report.input.dataset_name}`"
            if report.input.source == "dataset"
            else f"CSV bundle `{report.input.csv_dir}`"
        )
        lines.append(f"- Source: {source}")
        lines.append(f"- Bundle fingerprint: `{report.input.bundle_fingerprint}`")
        lines.append("")

    if report.import_summary is not None:
        lines.append("## Import")
        lines.append("")
        lines.append(f"- Success: {report.import_summary.success}")
        lines.append(f"- Accepted rows: {report.import_summary.accepted_counts}")
        if report.import_summary.rejected_counts:
            lines.append(f"- Rejected rows: {report.import_summary.rejected_counts}")
        for error in report.import_summary.import_errors:
            lines.append(f"- Import error: {error}")
        for error in report.import_summary.row_errors[:20]:
            lines.append(f"- Row error: {error}")
        lines.append("")

    if report.proposal is not None and report.counts is not None:
        lines.append("## Proposal")
        lines.append("")
        version = report.proposal.proposal_version
        lines.append(
            f"- Proposal id: `{report.proposal.proposal_id}` (version {version}, "
            f"{report.proposal.kind})"
        )
        lines.append(f"- Proposal fingerprint: `{report.proposal.proposal_fingerprint}`")
        lines.append(f"- Input fingerprint: `{report.proposal.input_fingerprint}`")
        lines.append(f"- Objective set: `{report.proposal.objective_set}`")
        coverage = (
            f"{report.counts.coverage_percent:.1f}%"
            if report.counts.coverage_percent is not None
            else "n/a"
        )
        lines.append(
            f"- Trips: {report.counts.total_trips} total, {report.counts.assigned_trips} assigned, "
            f"{report.counts.unresolved_trips} unresolved ({coverage} coverage)"
        )
        lines.append(
            f"- Resources: {report.counts.pairings} pairings, {report.counts.vehicles_used} "
            f"vehicles used, {report.counts.drivers_used} drivers used"
        )
        lines.append("")

    if report.validation is not None:
        lines.append("## Independent validation")
        lines.append("")
        lines.append(
            f"- Valid: {report.validation.valid} ({report.validation.violation_count} violation(s))"
        )
        if report.validation.violation_codes:
            lines.append(f"- Violation codes: {report.validation.violation_codes}")
        lines.append("")

    if report.objective is not None:
        lines.append("## Objective metrics (SO1 coverage, SO2 appointment lateness)")
        lines.append("")
        lines.append(
            f"- Trips with an appointment: {report.objective.trips_with_appointment} "
            f"({report.objective.assigned_trips_with_appointment} assigned)"
        )
        lines.append(
            "- Total appointment lateness: "
            f"{report.objective.total_appointment_lateness_seconds}s, "
            f"max {report.objective.max_appointment_lateness_seconds}s, "
            f"{report.objective.late_trip_count} late trip(s)"
        )
        lines.append("")

    if report.travel is not None:
        lines.append("## Travel (from this run's provider estimates)")
        lines.append("")
        lines.append(f"- Basis: {report.travel.basis}")
        lines.append(
            f"- Loaded: {_seconds_to_hm(report.travel.loaded.seconds)} over "
            f"{report.travel.loaded.meters / 1000:.1f} km ({report.travel.loaded.legs} legs)"
        )
        lines.append(
            f"- Deadhead: {_seconds_to_hm(report.travel.deadhead.seconds)} over "
            f"{report.travel.deadhead.meters / 1000:.1f} km ({report.travel.deadhead.legs} legs)"
        )
        lines.append(
            f"- Total: {_seconds_to_hm(report.travel.total_seconds)} over "
            f"{report.travel.total_meters / 1000:.1f} km"
        )
        unavailable = (
            report.travel.loaded.unavailable_legs + report.travel.deadhead.unavailable_legs
        )
        if unavailable:
            lines.append(f"- Legs with no estimate (excluded from totals): {unavailable}")
        lines.append("")
        lines.append("| Driver | Vehicle | Trips | Loaded | Deadhead | Returns to end |")
        lines.append("|---|---|---|---|---|---|")
        for pairing in report.travel.by_pairing:
            lines.append(
                f"| {pairing.driver_id} | {pairing.vehicle_id} | {pairing.assigned_trips} | "
                f"{_seconds_to_hm(pairing.loaded.seconds)} / "
                f"{pairing.loaded.meters / 1000:.1f} km | "
                f"{_seconds_to_hm(pairing.deadhead.seconds)} / "
                f"{pairing.deadhead.meters / 1000:.1f} km | {pairing.returns_to_end_location} |"
            )
        lines.append("")

    if report.exceptions is not None:
        lines.append("## Unresolved trips")
        lines.append("")
        if not report.exceptions.trips:
            lines.append("None.")
        else:
            lines.append(f"By reason code: {report.exceptions.by_reason_code}")
            lines.append("")
            lines.append("| Trip | Reason codes | Reasons |")
            lines.append("|---|---|---|")
            for trip in report.exceptions.trips:
                messages = "<br>".join(m.replace("|", "\\|") for m in trip.messages)
                lines.append(f"| {trip.trip_id} | {', '.join(trip.reason_codes)} | {messages} |")
        lines.append("")

    if report.assignments:
        lines.append("## Assignments")
        lines.append("")
        lines.append(
            "| Trip | Driver | Vehicle | Pickup | Dropoff | Appointment | Late (s) | From | To |"
        )
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for row in report.assignments:
            lines.append(
                f"| {row.trip_id} | {row.driver_id} | {row.vehicle_id} | "
                f"{row.scheduled_pickup_time} | {row.scheduled_dropoff_time} | "
                f"{row.appointment_time or ''} | "
                f"{'' if row.lateness_seconds is None else row.lateness_seconds} | "
                f"{row.pickup_label or ''} | {row.dropoff_label or ''} |"
            )
        lines.append("")

    lines.append("## Reproducibility")
    lines.append("")
    for name, check in (
        ("Same process, second generate", report.reproducibility.in_process),
        ("Fresh process (different hash seed)", report.reproducibility.fresh_process),
    ):
        if not check.performed:
            lines.append(f"- {name}: not performed ({check.detail})")
        else:
            lines.append(f"- {name}: identical={check.identical} ({check.detail})")
    lines.append("")

    lines.append("## Export")
    lines.append("")
    if not report.export.requested:
        lines.append(
            "Not requested. No approval was recorded and no export was produced; pass "
            "`--approve` to record an explicit approval of this exact proposal and export it."
        )
    elif report.export.file:
        lines.append(f"- Approval id: `{report.export.approval_id}`")
        lines.append(f"- Export id: `{report.export.export_id}`")
        lines.append(f"- File: `{report.export.file}` (sha256 `{report.export.content_sha256}`)")
        lines.append(f"- Approval note: {report.export.note}")
    else:
        lines.append(f"Requested but not produced: {report.export.note}")
    lines.append("")

    if report.warnings:
        lines.append("## Warnings")
        lines.append("")
        for warning in report.warnings:
            lines.append(f"- {warning}")
        lines.append("")

    lines.append("## Timings (observed, seconds)")
    lines.append("")
    for name, seconds in sorted(report.timings_seconds.items()):
        lines.append(f"- {name}: {seconds:.3f}")
    lines.append("")
    lines.append("## Files")
    lines.append("")
    for name, path in sorted(report.files.items()):
        lines.append(f"- {name}: `{path}`")
    lines.append("")
    return "\n".join(lines)
