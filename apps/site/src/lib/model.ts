/**
 * One view model shared by the map, the timeline and every panel, so all three always describe the
 * same proposal. Built from a scenario plus one proposal; derives nothing an engine object does
 * not already state, apart from presentation (labels, colours, geometry lookups, totals of the
 * proposal's own timeline segments).
 */
import type {
  AssignmentJson,
  FleetUnit,
  LaneJson,
  ProposalJson,
  RequestTrip,
  ScenarioJson,
  Stop,
  UnscheduledReasonJson,
} from "./contract";
import { decodePolyline, pointAlong } from "./polyline";
import { vehicleColor } from "./palette";

export interface TripView {
  id: string;
  request: RequestTrip;
  pickup: Stop;
  dropoff: Stop;
  rideSeconds: number;
  rideMeters: number;
  assignment: AssignmentJson | null;
  reasons: UnscheduledReasonJson[];
  wheelchair: boolean;
  isReturn: boolean;
}

export interface VehicleView {
  id: string;
  unit: FleetUnit;
  color: string;
  lane: LaneJson;
  tripIds: string[];
  riderSeconds: number;
  emptySeconds: number;
  emptyMeters: number;
  waitSeconds: number;
}

export interface LegFeature {
  key: string;
  vehicle: string;
  color: string;
  kind: "travel" | "ride";
  trip: string | null;
  coordinates: [number, number][];
  start: number;
  end: number;
  /** Boarding time at the pickup, before the vehicle moves (rides only). */
  dwell: number;
}

/** The parts of a proposal the map and timeline need; a challenge plan provides just these. */
export type ViewSource = Pick<ProposalJson, "assignments" | "unscheduled" | "lanes"> &
  Partial<Pick<ProposalJson, "what_if" | "geometry">>;

export interface ProposalView<P extends ViewSource = ProposalJson> {
  proposal: P;
  trips: Map<string, TripView>;
  tripOrder: string[];
  vehicles: VehicleView[];
  stops: Map<string, Stop>;
  legs: LegFeature[];
  unscheduled: TripView[];
  timeRange: [number, number];
}

export function stopsById(scenario: ScenarioJson): Map<string, Stop> {
  return new Map(scenario.stops.map((s) => [s.stop_id, s]));
}

export function tripLabel(trip: TripView): string {
  return `${trip.pickup.label} → ${trip.dropoff.label}`;
}

export function buildView<P extends ViewSource>(
  scenario: ScenarioJson,
  proposal: P,
  geometry: Record<string, string>,
  requestTrips: RequestTrip[] = scenario.request.trips,
): ProposalView<P> {
  const stops = stopsById(scenario);
  const fleetOrder = scenario.fleet.map((f) => f.vehicle);
  const rides = new Map(scenario.trip_rides.map((r) => [r.id, r]));
  const assignments = new Map(proposal.assignments.map((a) => [a.trip, a]));
  const reasons = new Map(proposal.unscheduled.map((u) => [u.trip, u.reasons]));
  const legGeometry = { ...geometry, ...(proposal.geometry ?? {}) };

  // Trips: the scenario's request trips, plus a new request a what-if added; minus a cancelled one.
  const present = new Set([...proposal.assignments.map((a) => a.trip), ...proposal.unscheduled.map((u) => u.trip)]);
  const extra = proposal.what_if?.new_trip ? [proposal.what_if.new_trip] : [];
  const trips = new Map<string, TripView>();
  for (const request of [...requestTrips, ...extra]) {
    if (!present.has(request.id)) continue;
    const ride = rides.get(request.id);
    const rideSegment = proposal.lanes
      .flatMap((l) => l.segments)
      .find((s) => s.kind === "ride" && s.trip === request.id);
    trips.set(request.id, {
      id: request.id,
      request,
      pickup: stops.get(request.pickup)!,
      dropoff: stops.get(request.dropoff)!,
      rideSeconds: ride?.ride_seconds ?? rideSegment?.seconds ?? 0,
      rideMeters: ride?.ride_meters ?? rideSegment?.meters ?? 0,
      assignment: assignments.get(request.id) ?? null,
      reasons: reasons.get(request.id) ?? [],
      wheelchair: request.wheelchair > 0,
      isReturn: request.id.endsWith("R") && request.id.length > 1,
    });
  }

  const legs: LegFeature[] = [];
  const vehicles: VehicleView[] = proposal.lanes.map((lane) => {
    const unit = scenario.fleet.find((f) => f.vehicle === lane.vehicle)!;
    const color = vehicleColor(fleetOrder, lane.vehicle);
    let riderSeconds = 0;
    let emptySeconds = 0;
    let emptyMeters = 0;
    let waitSeconds = 0;
    const tripIds: string[] = [];
    for (const seg of lane.segments) {
      if (seg.kind === "ride") {
        riderSeconds += seg.end - seg.start;
        tripIds.push(seg.trip!);
      } else if (seg.kind === "travel") {
        emptySeconds += seg.seconds ?? seg.end - seg.start;
        emptyMeters += seg.meters ?? 0;
      } else {
        waitSeconds += seg.end - seg.start;
      }
      if ((seg.kind === "ride" || seg.kind === "travel") && seg.from && seg.to && seg.from !== seg.to) {
        const key = `${seg.from}>${seg.to}`;
        const encoded = legGeometry[key];
        const a = stops.get(seg.from)!;
        const b = stops.get(seg.to)!;
        legs.push({
          key: `${lane.vehicle}:${key}:${seg.start}`,
          vehicle: lane.vehicle,
          color,
          kind: seg.kind,
          trip: seg.kind === "ride" ? seg.trip! : (seg.before ?? null),
          coordinates: encoded ? decodePolyline(encoded) : [[a.lng, a.lat], [b.lng, b.lat]],
          start: seg.start,
          end: seg.end,
          dwell: seg.kind === "ride" ? (seg.dwell_seconds ?? 0) : 0,
        });
      }
    }
    return { id: lane.vehicle, unit, color, lane, tripIds, riderSeconds, emptySeconds, emptyMeters, waitSeconds };
  });

  const unscheduled = [...trips.values()].filter((t) => !t.assignment);
  const allTimes = proposal.lanes.flatMap((l) => [l.shift[0], l.shift[1], l.availability[0], l.availability[1]]);
  const tripOrder = [...trips.values()]
    .sort((a, b) => a.request.pickup_window[0] - b.request.pickup_window[0] || a.id.localeCompare(b.id))
    .map((t) => t.id);
  return {
    proposal,
    trips,
    tripOrder,
    vehicles,
    stops,
    legs,
    unscheduled,
    timeRange: [Math.min(...allTimes), Math.max(...allTimes)],
  };
}

/** Planned position of a vehicle at time t, from its own proposal (never live tracking). */
export function plannedPosition(view: ProposalView<ViewSource>, vehicleId: string, t: number): [number, number] | null {
  const vehicle = view.vehicles.find((v) => v.id === vehicleId);
  if (!vehicle) return null;
  const start = view.stops.get(vehicle.lane.start_stop)!;
  const legs = view.legs.filter((l) => l.vehicle === vehicleId).sort((a, b) => a.start - b.start);
  if (legs.length === 0) return [start.lng, start.lat];
  let last: [number, number] = [start.lng, start.lat];
  for (const leg of legs) {
    if (t < leg.start) return last;
    if (t <= leg.end) {
      const moving = leg.start + leg.dwell;
      if (t <= moving) return leg.coordinates[0]!;
      const f = leg.end === moving ? 1 : (t - moving) / (leg.end - moving);
      return pointAlong(leg.coordinates, f);
    }
    last = leg.coordinates[leg.coordinates.length - 1]!;
  }
  return last;
}
