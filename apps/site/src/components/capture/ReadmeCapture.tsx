"use client";

import { useEffect, useMemo, useState } from "react";

import type { DayPayload, ProposalJson } from "@/lib/contract";
import { hhmm, seconds, windowLabel } from "@/lib/format";
import { buildView } from "@/lib/model";

import { RouteMap, type Selection } from "../map/RouteMap";
import { Timeline } from "../timeline/Timeline";
import styles from "./ReadmeCapture.module.css";

/**
 * A fixed 1280x720 storyboard for the README animation. Every state is one of two recorded engine
 * proposals (the original day and the "W3 goes off the road at 11:00" what-if); the clock only
 * decides which parts are visible. The recorder calls window.__setFrame(t) for each frame.
 */
interface Props {
  day: DayPayload;
  whatIf: ProposalJson;
  geometry: Record<string, string>;
  focusTrip: string;
}

export const DURATION = 20;

const ease = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : 1 - Math.pow(1 - x, 3));
const span = (t: number, a: number, b: number) => ease((t - a) / (b - a));
const mix = (a: number, b: number, f: number) => a + (b - a) * f;

export function ReadmeCapture({ day, whatIf, geometry, focusTrip }: Props) {
  const [t, setT] = useState(0);
  useEffect(() => {
    (window as unknown as { __setFrame?: (x: number) => void }).__setFrame = (x: number) => setT(x);
    const auto = new URLSearchParams(window.location.search).get("play");
    if (!auto) return;
    const start = performance.now();
    let raf = 0;
    const loop = () => {
      setT(((performance.now() - start) / 1000) % DURATION);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);

  const baseView = useMemo(() => buildView(day.scenario, day.baseline, geometry), [day, geometry]);
  const changedView = useMemo(() => buildView(day.scenario, whatIf, geometry), [day.scenario, whatIf, geometry]);
  const b = day.baseline;
  const w = whatIf;
  const trip = changedView.trips.get(focusTrip)!;
  const reason = trip.reasons[0]?.code ?? "";
  const moved = (w.comparison?.changes ?? []).filter((c) => c.codes.includes("vehicle_changed")).length;
  const wheelchair = day.scenario.request.trips.filter((x) => x.wheelchair > 0).length;

  // Beats (seconds).
  const solved = t >= 2.6;
  const afterChange = t >= 12.8;
  const view = afterChange ? changedView : baseView;
  const proposal = afterChange ? w : b;
  const reveal = afterChange ? span(t, 12.9, 14.8) : span(t, 4.2, 9.0);
  const requestReveal = span(t, 0.2, 2.4);
  const showRoutes = t >= 4.2;
  let selection: Selection = { vehicle: null, trip: null };
  if (t >= 10.8 && t < 12.8) selection = { vehicle: "W3", trip: null };
  if (t >= 15.6) selection = { vehicle: null, trip: focusTrip };
  const zoomIn = span(t, 15.6, 17.4);
  const camera = {
    center: [
      mix(-79.392, (trip.pickup.lng + trip.dropoff.lng) / 2, zoomIn),
      mix(43.705, (trip.pickup.lat + trip.dropoff.lat) / 2, zoomIn),
    ] as [number, number],
    zoom: mix(10.15, 11.05, zoomIn),
  };
  const solve = proposal.solver.phase_a.seconds + proposal.solver.phase_b.seconds;

  let caption: { kicker: string; title: string; body: string };
  if (t < 2.6) {
    caption = {
      kicker: "Synthetic weekday · Toronto",
      title: `${b.metrics.total_trip_count} trip requests, ${day.scenario.fleet.length} vehicles`,
      body: `${wheelchair} riders travel in a wheelchair. Pickups appear in order of their pickup window.`,
    };
  } else if (t < 4.2) {
    caption = {
      kicker: "OR-Tools CP-SAT",
      title: "Maximize trips, then minimize lateness",
      body: `Two exact phases under 13 hard constraints. Phase A proved ${b.solver.phase_a.value} = bound ${b.solver.phase_a.bound}.`,
    };
  } else if (t < 10.8) {
    caption = {
      kicker: "Proven optimal",
      title: `${b.metrics.scheduled_count} of ${b.metrics.total_trip_count} trips placed`,
      body: "Routes follow OSRM road paths. The independent validator re-checked every assignment: 0 violations.",
    };
  } else if (t < 12.8) {
    caption = {
      kicker: "Planning change",
      title: "W3 goes off the road at 11:00",
      body: "A typed override shortens the van's availability window. The engine re-solves the whole day.",
    };
  } else if (t < 15.6) {
    caption = {
      kicker: "Re-solved · proven optimal",
      title: `${w.metrics.scheduled_count} of ${w.metrics.total_trip_count} trips placed`,
      body: `${moved} trips moved between vehicles. Both plans are optimal for their own inputs; 0 violations.`,
    };
  } else {
    caption = {
      kicker: `Why ${focusTrip} is unscheduled`,
      title: reason === "no_feasible_pairing" ? "No vehicle can serve it, even alone" : reason,
      body: `${trip.pickup.label} → home, pickup ${windowLabel(trip.request.pickup_window)}, wheelchair. W3 was the only accessible van on shift then. Reason code: ${reason}.`,
    };
  }

  return (
    <div className={styles.stage} data-frame={t.toFixed(2)}>
      <div className={styles.top}>
        <span className={styles.brand}>Dispatch Systems</span>
        <span className={styles.topMeta}>Real CP-SAT engine · synthetic data · OSRM on OpenStreetMap</span>
      </div>
      <div className={styles.main}>
        <RouteMap
          view={view}
          selection={selection}
          onSelect={() => undefined}
          time={null}
          showRoutes={showRoutes}
          reveal={showRoutes ? reveal : requestReveal}
          className={styles.map}
          ariaLabel="Animated map"
          followSelection={false}
          camera={camera}
          exposeMap
        />
        <aside className={styles.side}>
          <p className={styles.kicker}>{caption.kicker}</p>
          <h1 className={styles.title}>{caption.title}</h1>
          <p className={styles.body}>{caption.body}</p>
          <dl className={styles.metrics}>
            <div>
              <dt>Scheduled</dt>
              <dd>
                {solved ? proposal.metrics.scheduled_count : "–"}
                <span>/{proposal.metrics.total_trip_count}</span>
                {afterChange ? <em className={styles.delta}> −{b.metrics.scheduled_count - w.metrics.scheduled_count}</em> : null}
              </dd>
            </div>
            <div>
              <dt>CP-SAT</dt>
              <dd>{solved ? seconds(solve) : "–"}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd className={solved ? styles.ok : ""}>{solved ? "Optimal" : "–"}</dd>
            </div>
            <div>
              <dt>Violations</dt>
              <dd className={solved ? styles.ok : ""}>{solved ? proposal.validation.violations.length : "–"}</dd>
            </div>
          </dl>
          {t >= 15.6 ? (
            <div className={styles.reasonCard}>
              <span className={styles.reasonCode}>{reason}</span>
              <span className={styles.reasonTrip}>
                {focusTrip} · pickup {hhmm(trip.request.pickup_window[0])}
              </span>
            </div>
          ) : null}
        </aside>
      </div>
      <div className={styles.lanes}>
        <Timeline
          view={view}
          selection={selection}
          onSelect={() => undefined}
          time={null}
          reveal={showRoutes ? reveal : 0}
          laneHeight={21}
          showUnscheduledLane={showRoutes}
        />
      </div>
    </div>
  );
}
