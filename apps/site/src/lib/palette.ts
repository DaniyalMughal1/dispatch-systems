/**
 * Vehicle identity colours, assigned in fleet order and never by rank, so a vehicle keeps its
 * colour on the map, in its timeline lane and in every panel.
 *
 * Validated with the dataviz skill's validate_palette.js against the page surface #101317 in dark
 * mode: lightness band, chroma floor, adjacent CVD separation (worst 8.4) and normal-vision floor
 * (worst 15.5) all pass, and every slot clears 3:1. Red is deliberately absent: it is reserved for
 * unscheduled trips and constraint violations. Eight colours cannot all be told apart pairwise on a
 * map, so every route, marker and lane also carries the vehicle's id as a label.
 */
export const VEHICLE_COLORS = [
  "#3987e5", // blue
  "#d95926", // orange
  "#199e70", // aqua
  "#c98500", // yellow
  "#d55181", // magenta
  "#0ca30c", // green
  "#9085e9", // violet
  "#21a3b5", // cyan
] as const;

export const CRITICAL = "#e5484d";
export const UNASSIGNED = "#8b93a1";

export function vehicleColor(fleetOrder: string[], vehicleId: string): string {
  const index = fleetOrder.indexOf(vehicleId);
  return index < 0 ? UNASSIGNED : VEHICLE_COLORS[index % VEHICLE_COLORS.length]!;
}
