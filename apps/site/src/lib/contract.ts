/**
 * The website's data contract ("dispatch-demo/v1"), produced by `apps/api/demo_site` from real
 * engine runs. Every proposal field below is copied from an engine object; nothing here is
 * computed in the browser except presentation.
 */

export type Epoch = number; // UTC seconds

export interface Stop {
  stop_id: string;
  kind: "home" | "facility" | "depot";
  label: string;
  area: string;
  lat: number;
  lng: number;
}

export interface FleetUnit {
  vehicle: string;
  driver: string;
  label: string;
  type: "ambulatory" | "wheelchair";
  seats: number;
  wheelchair_positions: number;
  depot: string;
  returns_to_depot: boolean;
}

export interface RequestTrip {
  id: string;
  pickup: string;
  dropoff: string;
  pickup_window: [Epoch, Epoch];
  dropoff_window: [Epoch, Epoch] | null;
  appointment: Epoch | null;
  passengers: number;
  wheelchair: number;
  vehicle_type: "ambulatory" | "wheelchair";
  qualifications: string[];
  max_ride_minutes: number | null;
  dwell_minutes: number | null;
  return_trip_id: string | null;
}

export interface SchedulingRequestJson {
  operating_day: string;
  timezone: string;
  trips: RequestTrip[];
  vehicles: { id: string; type: string; seats: number; wheelchair: number; availability: [Epoch, Epoch] }[];
  drivers: { id: string; shift: [Epoch, Epoch]; qualifications: string[]; vehicle_types: string[] }[];
  pairings: { driver: string; vehicle: string; start: string; end: string | null }[];
  compatibility: Record<string, string[]>;
}

export interface ScenarioJson {
  id: string;
  title: string;
  operating_day: string;
  timezone: string;
  data_label: string;
  stops: Stop[];
  fleet: FleetUnit[];
  trip_rides: { id: string; ride_seconds: number; ride_meters: number }[];
  request: SchedulingRequestJson;
}

export interface PhaseJson {
  objective: string;
  status: string;
  value: number | null;
  bound: number | null;
  seconds: number;
}

export interface SolverJson {
  status: "OPTIMAL" | "NOT_PROVEN";
  profile: string;
  mutual_pair_ratio: number;
  phase_a: PhaseJson;
  phase_b: PhaseJson;
  build_seconds: number;
  pipeline_seconds: number;
  model: {
    trips: number;
    pairings: number;
    candidate_pairs: number;
    eligible_pairs: number;
    assignment_variables: number;
    between_arcs_considered: number;
    between_arcs_kept: number;
    travel_lookups: number;
    pruned: Record<string, number>;
    symmetry_groups: number;
    cp_variables: number;
    cp_constraints: number;
  };
  workers: number;
  seed: number;
  guard_seconds_per_phase: number;
}

export interface AssignmentJson {
  trip: string;
  vehicle: string;
  driver: string;
  pickup: Epoch;
  dropoff: Epoch;
  lateness_seconds?: number | null;
  facts?: string[];
}

export interface UnscheduledReasonJson {
  code: string;
  vehicle: string | null;
  driver: string | null;
  violation: { type: string; message: string } | null;
}

export interface SegmentJson {
  kind: "travel" | "wait" | "ride";
  start: Epoch;
  end: Epoch;
  from?: string;
  to?: string;
  at?: string;
  trip?: string;
  before?: string | null;
  seconds?: number;
  meters?: number;
  dwell_seconds?: number;
}

export interface LaneJson {
  vehicle: string;
  driver: string;
  shift: [Epoch, Epoch];
  availability: [Epoch, Epoch];
  start_stop: string;
  end_stop: string | null;
  segments: SegmentJson[];
}

export interface ProposalMetricsJson {
  scheduled_count: number;
  unscheduled_count: number;
  total_trip_count: number;
  coverage_percent: number | null;
  total_appointment_lateness_seconds: number;
  max_appointment_lateness_seconds: number;
  late_trip_count: number;
  vehicles_used_count: number;
  drivers_used_count: number;
  total_assignment_elapsed_seconds: number;
}

export interface ComparisonJson {
  comparable_for_objective_preference: boolean;
  compatibility_reasons: string[];
  preference: string;
  decided_by: string | null;
  baseline_metrics: ProposalMetricsJson;
  candidate_metrics: ProposalMetricsJson;
  changes: { trip: string; codes: string[]; baseline: AssignmentJson | null; candidate: AssignmentJson | null }[];
  exception_changes: { trip: string; code: string; baseline_reasons: string[]; candidate_reasons: string[] }[];
}

export interface ChangeJson {
  type: string;
  [field: string]: unknown;
}

export interface WhatIfJson {
  id: string;
  operation: string;
  title: string;
  detail: string;
  changes: ChangeJson[];
  new_trip: RequestTrip | null;
  change_facts: { change_code: string; entity_type: string; entity_id: string; old_value: string; new_value: string | null }[];
}

export interface ProposalJson {
  id: string;
  source: "precomputed" | "live";
  solved_at: string;
  input_fingerprint: string;
  proposal_fingerprint: string;
  objective_set: string;
  travel: { provider_name: string; provider_version: string; routing_mode: string };
  solver: SolverJson;
  validation: {
    valid: boolean;
    violations: { code: string; trip: string | null; message: string | null }[];
    assignments_checked: number;
    pairings_checked: number;
  };
  metrics: ProposalMetricsJson;
  assignments: AssignmentJson[];
  unscheduled: { trip: string; reasons: UnscheduledReasonJson[] }[];
  lanes: LaneJson[];
  what_if?: WhatIfJson;
  comparison?: ComparisonJson;
  geometry?: Record<string, string>; // live responses carry their own legs
}

export interface WhatIfIndexItem {
  id: string;
  operation: string;
  title: string;
  detail: string;
  targets: string[];
  scheduled: number;
  scheduled_delta: number;
  lateness_delta_seconds: number;
  changed_trips: number;
  solve_seconds: number;
}

export interface Provenance {
  generated_at: string;
  engine_commit: string;
  machine: string;
  engine: { python: string; ortools: string; objective_set: string; fingerprint_schema: string };
  travel: Record<string, string>;
  map_attribution: string;
  data: string;
}

export interface DayPayload {
  schema: string;
  provenance: Provenance;
  scenario: ScenarioJson;
  baseline: ProposalJson;
  what_ifs: WhatIfIndexItem[];
  operations: string[];
}

export interface ChallengeMetrics {
  scheduled_count: number;
  total_trip_count: number;
  total_appointment_lateness_seconds: number;
  max_appointment_lateness_seconds: number;
  late_trip_count: number;
  vehicles_used_count: number;
  empty_travel_seconds: number;
  empty_travel_meters: number;
  rider_aboard_seconds: number;
}

export interface ChallengePayload {
  schema: string;
  provenance: Provenance;
  scenario: ScenarioJson;
  matrix: {
    schema: string;
    identity: { provider_name: string; provider_version: string; routing_mode: string };
    source: Record<string, string>;
    stop_ids: string[];
    durations: (number | null)[][];
    distances: (number | null)[][];
  };
  solver: ProposalJson & { challenge_metrics: ChallengeMetrics };
  optimum_reachable_by_hand: boolean;
}

export interface ChallengeEvaluation {
  valid: boolean;
  assignments: { trip: string; vehicle: string; pickup: Epoch; dropoff: Epoch }[];
  violations: { code: string; trip: string | null; vehicle: string | null; constraint: string | null; message: string | null }[];
  metrics: ChallengeMetrics;
  lanes: LaneJson[];
}

export interface EnvelopeRun {
  run_id: string;
  family: string;
  label: string;
  trips: number;
  pairings: number;
  mutual_pair_ratio: number | null;
  profile: string;
  proven_optimal: boolean;
  scheduled: number;
  bound: number | null;
  seconds: number | null;
  before_selector: string | null;
}

export interface EnvelopePayload {
  schema: string;
  source: string;
  recorded: string;
  conditions: Record<string, string | number>;
  families: Record<string, { label: string; detail: string; data: string }>;
  runs: EnvelopeRun[];
  verification: {
    verified_at: string;
    engine_commit: string;
    machine: string;
    runs: {
      run_id: string;
      trips: number;
      pairings: number;
      outcome: string;
      profile: string;
      mutual_pair_ratio: number;
      phase_a: { status: string; objective: number | null; bound: number | null; seconds: number };
      phase_b: { status: string; objective: number | null; seconds: number };
      build_seconds: number;
      wall_seconds: number;
    }[];
  } | null;
}
