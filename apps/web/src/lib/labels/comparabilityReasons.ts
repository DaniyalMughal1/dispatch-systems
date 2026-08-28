/** Static code -> human-readable label lookup for comparison compatibility reasons
 * (docs/specs/frontend.md section 12). Matches
 * dispatch_api.services.comparison_types.ComparisonCompatibilityCode's exact values. */
export const COMPARABILITY_REASON_LABELS: Record<string, string> = {
  input_fingerprint_differs: "The two proposals were built from different imported data.",
  objective_set_differs: "The two proposals used different scheduling objectives.",
  operating_day_differs: "The two proposals are for different operating days.",
  fingerprint_schema_version_differs: "The two proposals use different fingerprint schema versions.",
};

export function comparabilityReasonLabel(code: string): string {
  return COMPARABILITY_REASON_LABELS[code] ?? code;
}

/** dispatch_api.services.comparison_types.AssignmentChangeCode's exact values -> a short label. */
export const ASSIGNMENT_CHANGE_LABELS: Record<string, string> = {
  unchanged: "Unchanged",
  vehicle_changed: "Vehicle changed",
  driver_changed: "Driver changed",
  pickup_time_changed: "Pickup time changed",
  dropoff_time_changed: "Dropoff time changed",
  scheduled_to_unscheduled: "No longer scheduled",
  unscheduled_to_scheduled: "Now scheduled",
  still_unscheduled: "Still unscheduled",
};

/** dispatch_api.services.comparison_types.ExceptionReasonChangeCode's exact values -> a label. */
export const EXCEPTION_CHANGE_LABELS: Record<string, string> = {
  unchanged_reason: "Same reason",
  reason_added: "Reason added",
  reason_removed: "Reason removed",
  reason_set_changed: "Reasons changed",
};
