import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import type { ChallengePayload, DayPayload, ProposalJson } from "@/lib/contract";
import { duration, hhmm, signedMinutes, windowLabel } from "@/lib/format";
import { CHANGE_LABELS, CONSTRAINT_BY_VIOLATION, HARD_CONSTRAINTS, UNSCHEDULED_REASON_LABELS } from "@/lib/labels";
import { buildView, plannedPosition } from "@/lib/model";
import { VEHICLE_COLORS } from "@/lib/palette";
import { decodePolyline, pointAlong } from "@/lib/polyline";

const data = (name: string) => JSON.parse(readFileSync(path.join(__dirname, "..", "public", "data", name), "utf8"));
const day = data("toronto-day.json") as DayPayload;
const challenge = data("challenge-morning.json") as ChallengePayload;
const geometry = (data("geometry.json") as { legs: Record<string, string> }).legs;

describe("format", () => {
  it("prints Toronto wall-clock times", () => {
    // 2026-12-08 12:00 UTC is 07:00 EST.
    expect(hhmm(Date.UTC(2026, 11, 8, 12, 0) / 1000)).toBe("07:00");
    expect(windowLabel([Date.UTC(2026, 11, 8, 12, 0) / 1000, Date.UTC(2026, 11, 8, 12, 30) / 1000])).toBe("07:00–07:30");
  });
  it("prints durations and signed minutes", () => {
    expect(duration(45)).toBe("45 s");
    expect(duration(12 * 60)).toBe("12 min");
    expect(duration(65 * 60)).toBe("1 h 05 min");
    expect(signedMinutes(-180)).toBe("−3 min");
    expect(signedMinutes(0)).toBe("0 min");
  });
});

describe("polyline", () => {
  it("decodes the reference example", () => {
    // Google's documented example: _p~iF~ps|U_ulLnnqC_mqNvxq`@
    expect(decodePolyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")).toEqual([
      [-120.2, 38.5],
      [-120.95, 40.7],
      [-126.453, 43.252],
    ]);
  });
  it("interpolates along a line", () => {
    const line: [number, number][] = [
      [0, 0],
      [0, 2],
    ];
    expect(pointAlong(line, 0.5)).toEqual([0, 1]);
    expect(pointAlong(line, 0)).toEqual([0, 0]);
    expect(pointAlong(line, 1)).toEqual([0, 2]);
  });
});

describe("view model over the recorded engine output", () => {
  const view = buildView(day.scenario, day.baseline, geometry);

  it("accounts for every trip exactly once", () => {
    expect(view.trips.size).toBe(day.baseline.metrics.total_trip_count);
    const scheduled = [...view.trips.values()].filter((t) => t.assignment).length;
    expect(scheduled).toBe(day.baseline.metrics.scheduled_count);
    expect(view.unscheduled.length).toBe(day.baseline.metrics.unscheduled_count);
  });

  it("keeps each vehicle's colour and lane identical everywhere", () => {
    expect(view.vehicles.map((v) => v.id)).toEqual(day.scenario.fleet.map((f) => f.vehicle));
    view.vehicles.forEach((v, i) => {
      expect(v.color).toBe(VEHICLE_COLORS[i]);
      for (const leg of view.legs.filter((l) => l.vehicle === v.id)) expect(leg.color).toBe(v.color);
    });
  });

  it("matches lanes to assignments and draws real road geometry for every leg", () => {
    const rides = view.vehicles.flatMap((v) => v.tripIds);
    expect(new Set(rides)).toEqual(new Set(day.baseline.assignments.map((a) => a.trip)));
    for (const leg of view.legs) expect(leg.coordinates.length).toBeGreaterThan(2);
  });

  it("never places a vehicle before its first planned departure", () => {
    const v = view.vehicles[0]!;
    const depot = view.stops.get(v.lane.start_stop)!;
    expect(plannedPosition(view, v.id, v.lane.shift[0] - 3600)).toEqual([depot.lng, depot.lat]);
  });

  it("builds the challenge's solver plan with the shared model", () => {
    const solver = buildView(challenge.scenario, challenge.solver as ProposalJson, geometry);
    expect(solver.unscheduled.length).toBe(challenge.solver.metrics.unscheduled_count);
  });
});

describe("labels cover every engine code in the data", () => {
  it("names every scheduled fact as a hard constraint or objective", () => {
    const known = new Set([...HARD_CONSTRAINTS.map((c) => c.fact), "assignment_in_max_coverage_schedule", "appointment_lateness"]);
    for (const a of day.baseline.assignments) for (const f of a.facts ?? []) expect(known.has(f)).toBe(true);
  });
  it("names every unscheduled reason and violation type", () => {
    for (const u of day.baseline.unscheduled)
      for (const r of u.reasons) {
        expect(UNSCHEDULED_REASON_LABELS[r.code]).toBeTruthy();
        if (r.violation) expect(CONSTRAINT_BY_VIOLATION[r.violation.type]).toBeTruthy();
      }
  });
  it("names every change code in the recorded what-ifs", () => {
    for (const item of day.what_ifs) {
      const body = data(`what-if/${item.id}.json`) as ProposalJson;
      for (const change of body.comparison!.changes) for (const code of change.codes) expect(CHANGE_LABELS[code]).toBeTruthy();
    }
  });
  it("lists exactly thirteen hard constraints", () => {
    expect(HARD_CONSTRAINTS.map((c) => c.hc)).toEqual(Array.from({ length: 13 }, (_, i) => `HC${i + 1}`));
  });
});
