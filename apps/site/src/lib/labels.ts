/**
 * Fixed code -> label tables for engine codes. The site never infers or combines codes; it only
 * names them. Unscheduled-reason and change wording matches the operator workspace
 * (apps/web/src/lib/labels) so both surfaces describe the engine the same way.
 */

export interface HardConstraint {
  hc: string;
  name: string;
  rule: string;
  fact: string; // ScheduledFactCode when satisfied
  violation: string; // ConstraintType when violated
  conditional: boolean; // only applies when the trip/pairing has the relevant field
}

export const HARD_CONSTRAINTS: HardConstraint[] = [
  { hc: "HC1", name: "Seats", rule: "Riders fit the vehicle's seats", fact: "seat_capacity_satisfied", violation: "seat_capacity_exceeded", conditional: false },
  { hc: "HC2", name: "Wheelchair positions", rule: "Wheelchair riders fit the wheelchair positions", fact: "wheelchair_capacity_satisfied", violation: "wheelchair_capacity_exceeded", conditional: false },
  { hc: "HC3", name: "Vehicle type", rule: "The vehicle type can serve the trip's required type", fact: "vehicle_type_compatible", violation: "vehicle_type_incompatible", conditional: false },
  { hc: "HC4", name: "Driver–vehicle", rule: "The driver is qualified for the vehicle type", fact: "driver_vehicle_qualified", violation: "driver_vehicle_qualification_mismatch", conditional: false },
  { hc: "HC5", name: "Driver qualifications", rule: "The driver holds the trip's required qualifications", fact: "trip_driver_qualified", violation: "trip_driver_qualification_mismatch", conditional: false },
  { hc: "HC6", name: "Pickup window", rule: "Pickup falls inside the pickup window", fact: "pickup_window_satisfied", violation: "outside_pickup_window", conditional: false },
  { hc: "HC7", name: "Drop-off window", rule: "Drop-off falls inside the drop-off window, when one is set", fact: "dropoff_window_satisfied", violation: "outside_dropoff_window", conditional: true },
  { hc: "HC8", name: "Start of day", rule: "The first pickup is reachable from the vehicle's start", fact: "start_of_day_reachable", violation: "start_of_day_unreachable", conditional: true },
  { hc: "HC9", name: "Between trips", rule: "Each pickup is reachable after the previous drop-off", fact: "inter_trip_reachable", violation: "inter_trip_unreachable", conditional: true },
  { hc: "HC10", name: "End of day", rule: "The end location is reachable after the last trip, when set", fact: "end_of_day_reachable", violation: "end_of_day_unreachable", conditional: true },
  { hc: "HC11", name: "Shift and availability", rule: "Inside the driver's shift and the vehicle's availability", fact: "resource_window_satisfied", violation: "outside_resource_window", conditional: false },
  { hc: "HC12", name: "Travel time", rule: "Drop-off = pickup + boarding + travel, within ±60 s", fact: "travel_duration_consistent", violation: "travel_duration_mismatch", conditional: false },
  { hc: "HC13", name: "Maximum ride time", rule: "Ride time stays within the trip's maximum, when set", fact: "max_ride_time_satisfied", violation: "max_ride_time_exceeded", conditional: true },
];

export const CONSTRAINT_BY_VIOLATION: Record<string, HardConstraint> = Object.fromEntries(
  HARD_CONSTRAINTS.map((c) => [c.violation, c]),
);

export const UNSCHEDULED_REASON_LABELS: Record<string, string> = {
  insufficient_seat_capacity: "No vehicle had enough seats for this trip.",
  insufficient_wheelchair_capacity: "No vehicle had enough wheelchair positions for this trip.",
  no_compatible_vehicle: "No available vehicle type was compatible with this trip's requirement.",
  no_qualified_driver_for_vehicle: "No driver paired with a compatible vehicle held the required qualification.",
  trip_qualification_unmet: "No available driver held a qualification this trip required.",
  max_ride_time_infeasible: "This trip's maximum ride time could not be satisfied.",
  travel_estimate_unavailable: "A travel-time estimate could not be produced for this trip.",
  no_feasible_pairing: "No driver/vehicle pairing could ever serve this trip, even with the day empty.",
  global_scheduling_contention: "Feasible on its own, but it does not fit alongside the other trips.",
};

export const REASON_SHORT: Record<string, string> = {
  insufficient_seat_capacity: "Not enough seats",
  insufficient_wheelchair_capacity: "Not enough wheelchair positions",
  no_compatible_vehicle: "Vehicle type",
  no_qualified_driver_for_vehicle: "Driver not qualified for vehicle",
  trip_qualification_unmet: "Driver qualification",
  max_ride_time_infeasible: "Maximum ride time",
  travel_estimate_unavailable: "No travel estimate",
  no_feasible_pairing: "No feasible vehicle",
  global_scheduling_contention: "Lost to competing trips",
};

export const CHANGE_LABELS: Record<string, string> = {
  unchanged: "Unchanged",
  vehicle_changed: "Vehicle changed",
  driver_changed: "Driver changed",
  pickup_time_changed: "Pickup time changed",
  dropoff_time_changed: "Drop-off time changed",
  scheduled_to_unscheduled: "No longer scheduled",
  unscheduled_to_scheduled: "Now scheduled",
  still_unscheduled: "Still unscheduled",
};

export const COMPARABILITY_LABELS: Record<string, string> = {
  input_fingerprint_differs: "The two proposals were solved from different inputs.",
  objective_set_differs: "The two proposals used different objectives.",
  operating_day_differs: "The two proposals are for different days.",
  fingerprint_schema_version_differs: "The two proposals use different fingerprint versions.",
};

export const OPERATION_LABELS: Record<string, { name: string; engineType: string | null }> = {
  vehicle_availability: { name: "Vehicle availability", engineType: "VehicleAvailabilityWindowOverride" },
  driver_shift: { name: "Driver shift", engineType: "DriverShiftOverride" },
  pickup_window: { name: "Pickup window", engineType: "TripPickupWindowOverride" },
  dropoff_window: { name: "Drop-off window", engineType: "TripDropoffWindowOverride" },
  appointment_time: { name: "Appointment time", engineType: "TripAppointmentTimeOverride" },
  required_vehicle_type: { name: "Required vehicle type", engineType: "TripRequiredVehicleTypeOverride" },
  passenger_count: { name: "Passenger count", engineType: "TripPassengerCountOverride" },
  wheelchair_passengers: { name: "Wheelchair passengers", engineType: "TripWheelchairPassengerCountOverride" },
  trip_exclusion: { name: "Cancel a trip", engineType: "TripExclusionOverride" },
  new_request: { name: "New request", engineType: null },
};

/** Plain-language summary of an independent-validator violation for the challenge. */
export const VALIDATOR_CODE_LABELS: Record<string, string> = {
  seat_capacity_exceeded: "More riders than seats in this van.",
  wheelchair_capacity_exceeded: "This van has no free wheelchair position for this rider.",
  vehicle_type_incompatible: "This rider needs a wheelchair-accessible van.",
  driver_vehicle_qualification_mismatch: "This driver is not qualified for this van.",
  trip_driver_qualification_mismatch: "This rider needs a driver trained for wheelchair service.",
  outside_pickup_window: "The van cannot pick this rider up inside the pickup window.",
  outside_dropoff_window: "The van cannot drop this rider off inside the drop-off window.",
  outside_resource_window: "This trip runs outside the van's working hours.",
  start_of_day_unreachable: "The van cannot get from its depot to this pickup in time.",
  inter_trip_unreachable: "After its previous drop-off, the van cannot reach this pickup in time.",
  end_of_day_unreachable: "The van cannot get back to its depot before its shift ends.",
  travel_duration_mismatch: "The ride time does not match the road travel time.",
  max_ride_time_exceeded: "The ride would take longer than this rider's maximum.",
  travel_estimate_unavailable: "There is no road travel estimate for this leg.",
  vehicle_double_booked: "The van would be in two places at once.",
  driver_double_booked: "The driver would be in two places at once.",
  invalid_assignment_timing: "The drop-off would come before the pickup.",
  duplicate_trip_assignment: "This trip is assigned twice.",
};

export function profileLabel(profile: string): string {
  return profile === "DENSE_EXACT" ? "Dense exact" : profile === "STANDARD_EXACT" ? "Standard exact" : profile;
}
