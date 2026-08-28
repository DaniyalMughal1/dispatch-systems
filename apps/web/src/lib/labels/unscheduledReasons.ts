/** Static code -> human-readable label lookup (docs/specs/frontend.md section 10). The frontend
 * performs zero inference beyond this fixed table: it never combines codes, ranks severity, or
 * suggests a fix. Codes are dispatch_api.explanations.UnscheduledReasonCode's exact values. */
export const UNSCHEDULED_REASON_LABELS: Record<string, string> = {
  insufficient_seat_capacity: "No vehicle had enough seats for this trip.",
  insufficient_wheelchair_capacity: "No vehicle had enough wheelchair capacity for this trip.",
  no_compatible_vehicle: "No available vehicle type was compatible with this trip's requirement.",
  no_qualified_driver_for_vehicle: "No driver paired with a compatible vehicle held the required qualification.",
  trip_qualification_unmet: "No available driver held a qualification this trip required.",
  max_ride_time_infeasible: "This trip's maximum ride time could not be satisfied.",
  travel_estimate_unavailable: "A travel-time estimate could not be produced for this trip.",
  no_feasible_pairing: "No driver/vehicle pairing could ever satisfy this trip's requirements.",
  global_scheduling_contention: "Feasible on its own, but lost to competing trips in this schedule.",
};

export function unscheduledReasonLabel(code: string): string {
  return UNSCHEDULED_REASON_LABELS[code] ?? code;
}
