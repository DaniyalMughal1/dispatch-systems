import type { CsvImportResponseDTO } from "@/lib/api/imports";
import type { ProposalDetailResponseDTO, ProposalSummaryDTO } from "@/lib/api/proposals";
import type { ProposalComparisonResponseDTO, ScheduleProposalResponseDTO } from "@/lib/api/schedules";

export function csvImportSuccess(): CsvImportResponseDTO {
  return {
    success: true,
    scheduling_request: {
      operating_day: "2026-09-01",
      operating_day_timezone: "America/Toronto",
      trips: [],
      vehicles: [],
      drivers: [],
      pairings: [],
      vehicle_type_compatibility: { ambulatory: ["ambulatory"] },
    },
    provenance: {
      import_id: "11111111-1111-1111-1111-111111111111",
      source_type: "csv",
      imported_at: "2026-09-01T12:00:00+00:00",
      schema_version: "1",
      file_hashes: { "metadata.csv": "abc", "trips.csv": "def" },
      bundle_fingerprint: "0123456789abcdef0123456789abcdef",
      row_counts: { "trips.csv": 1 },
      accepted_counts: { "trips.csv": 1 },
      rejected_counts: { "trips.csv": 0 },
    },
    row_provenance: [],
    row_errors: [],
    import_errors: [],
  };
}

export function csvImportFailure(): CsvImportResponseDTO {
  return {
    success: false,
    scheduling_request: null,
    provenance: null,
    row_provenance: [],
    row_errors: [
      {
        error_code: "INVALID_INTEGER",
        source_file: "trips.csv",
        source_row_number: 2,
        source_entity_id: "trip-1",
        field: "passenger_count",
        message: "passenger_count must be an integer, got 'bad'",
        raw_value: "bad",
      },
    ],
    import_errors: [
      { error_code: "MISSING_REQUIRED_FILE", source_file: "pairings.csv", message: "pairings.csv is required" },
    ],
  };
}

export function proposal(overrides: Partial<ScheduleProposalResponseDTO> = {}): ScheduleProposalResponseDTO {
  return {
    proposal_id: "22222222-2222-2222-2222-222222222222",
    proposal_version: 1,
    kind: "generated",
    metadata: {
      correlation_id: "33333333-3333-3333-3333-333333333333",
      generated_at: "2026-09-01T12:00:00+00:00",
      objective_set: "dispatch-scheduling-so1-so2-v1",
      input_fingerprint: "input-fingerprint-abc",
      proposal_fingerprint: "proposal-fingerprint-def",
    },
    schedule: {
      operating_day: "2026-09-01",
      assignments: [
        {
          trip_id: "trip-1",
          driver_id: "driver-1",
          vehicle_id: "vehicle-1",
          scheduled_pickup_time: "2026-09-01T12:00:00+00:00",
          scheduled_dropoff_time: "2026-09-01T12:30:00+00:00",
        },
      ],
      exceptions: [],
    },
    explanation: {
      operating_day: "2026-09-01",
      assignment_explanations: [
        {
          trip_id: "trip-1",
          facts: [{ code: "seat_capacity_satisfied", trip_id: "trip-1", candidate_driver_id: null, candidate_vehicle_id: null, lateness_seconds: null }],
        },
      ],
      exception_explanations: [],
    },
    ...overrides,
  };
}

export function comparison(
  overrides: Partial<ProposalComparisonResponseDTO> = {},
): ProposalComparisonResponseDTO {
  const metrics = {
    scheduled_count: 5,
    unscheduled_count: 0,
    total_trip_count: 5,
    coverage_percent: 100,
    total_appointment_lateness_seconds: 0,
    max_appointment_lateness_seconds: 0,
    late_trip_count: 0,
    vehicles_used_count: 2,
    drivers_used_count: 2,
    total_assignment_elapsed_seconds: 1800,
  };
  return {
    comparison_schema_version: "v1",
    compatibility: {
      comparable_for_objective_preference: true,
      same_input_fingerprint: false,
      same_objective_set: true,
      same_operating_day: true,
      same_fingerprint_schema_version: true,
      reasons: [],
    },
    metrics: {
      baseline: metrics,
      candidate: metrics,
      scheduled_count_delta: 0,
      unscheduled_count_delta: 0,
      coverage_percent_delta: 0,
      total_appointment_lateness_seconds_delta: 0,
      max_appointment_lateness_seconds_delta: 0,
      late_trip_count_delta: 0,
      vehicles_used_count_delta: 0,
      drivers_used_count_delta: 0,
      total_assignment_elapsed_seconds_delta: 0,
    },
    preference: { preference: "objective_tie", decided_by: null, reasons: [] },
    assignment_changes: [],
    exception_changes: [],
    baseline_input_fingerprint: "a",
    candidate_input_fingerprint: "b",
    baseline_proposal_fingerprint: "c",
    candidate_proposal_fingerprint: "d",
    baseline_objective_set: "dispatch-scheduling-so1-so2-v1",
    candidate_objective_set: "dispatch-scheduling-so1-so2-v1",
    baseline_correlation_id: "e",
    candidate_correlation_id: "f",
    ...overrides,
  };
}


/** A persisted proposal record as GET /v1/schedules/{proposal_id} returns it -- the same
 * schedule/explanation as proposal() plus the stored-only facts (created_at, metrics,
 * approval, exports, lineage, routing snapshot, audit events). */
export function proposalDetail(
  overrides: Partial<ProposalDetailResponseDTO> = {},
): ProposalDetailResponseDTO {
  const base = proposal();
  return {
    proposal_id: base.proposal_id,
    proposal_version: base.proposal_version,
    kind: base.kind,
    created_at: "2026-09-01T12:00:00+00:00",
    operating_day: "2026-09-01",
    api_version: "v1",
    fingerprint_schema_version: "v1",
    metadata: base.metadata,
    schedule: base.schedule,
    explanation: base.explanation,
    validation: { valid: true, violations: [], validated_at_generation: true },
    metrics: {
      scheduled_count: 1,
      unscheduled_count: 0,
      total_trip_count: 1,
      coverage_percent: 100,
      total_appointment_lateness_seconds: 0,
      max_appointment_lateness_seconds: 0,
      late_trip_count: 0,
      vehicles_used_count: 1,
      drivers_used_count: 1,
      total_assignment_elapsed_seconds: 1800,
    },
    approval: null,
    exports: [],
    lineage: null,
    routing_snapshot: {
      routing_snapshot_id: "44444444-4444-4444-4444-444444444444",
      routing_snapshot_fingerprint: "routing-fingerprint-a",
      routing_snapshot_schema_version: "v1",
      provider_name: "google-routes",
      provider_version: "google-routes-v1",
      routing_mode: "TRAFFIC_UNAWARE",
      leg_count: 2,
      unavailable_leg_count: 0,
      resolved_at: "2026-09-01T12:00:01+00:00",
    },
    audit_events: [
      {
        event_id: "55555555-5555-5555-5555-555555555555",
        event_type: "schedule_generate_succeeded",
        occurred_at: "2026-09-01T12:00:01+00:00",
        correlation_id: base.metadata.correlation_id,
        outcome: "success",
        error_code: null,
      },
    ],
    ...overrides,
  };
}

export function proposalSummary(overrides: Partial<ProposalSummaryDTO> = {}): ProposalSummaryDTO {
  return {
    proposal_id: "22222222-2222-2222-2222-222222222222",
    proposal_version: 1,
    kind: "generated",
    created_at: "2026-09-01T12:00:00+00:00",
    operating_day: "2026-09-01",
    objective_set: "dispatch-scheduling-so1-so2-v1",
    input_fingerprint: "input-fingerprint-abc",
    proposal_fingerprint: "proposal-fingerprint-def",
    routing_snapshot_fingerprint: "routing-fingerprint-a",
    provider_name: "google-routes",
    provider_version: "google-routes-v1",
    routing_mode: "TRAFFIC_UNAWARE",
    scheduled_count: 1,
    unscheduled_count: 0,
    total_trip_count: 1,
    approval_status: "not_approved",
    approval_id: null,
    ...overrides,
  };
}
