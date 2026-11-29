"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ChangeJson, DayPayload, ProposalJson, WhatIfIndexItem } from "@/lib/contract";
import { hhmm, seconds, windowLabel } from "@/lib/format";
import { buildView } from "@/lib/model";
import { liveStatus, LiveSolveError, loadRecorded, solveLive, type LiveStatus } from "@/lib/whatifClient";

import { RouteMap, type Selection } from "../map/RouteMap";
import { Timeline } from "../timeline/Timeline";
import { ComparisonPanel } from "./ComparisonPanel";
import styles from "./Day.module.css";
import { MetricsBar } from "./MetricsBar";
import { Overview } from "./Overview";
import { TripDetail } from "./TripDetail";
import { ValidationPanel } from "./ValidationPanel";
import { VehicleDetail } from "./VehicleDetail";
import { WhatIfPanel } from "./WhatIfPanel";

interface Props {
  day: DayPayload;
  geometry: Record<string, string>;
  startTime: number;
}

type Tab = "inspect" | "whatif" | "constraints";

interface Active {
  id: string;
  title: string;
  source: "precomputed" | "live";
  proposal: ProposalJson;
}

export function DispatchDay({ day, geometry, startTime }: Props) {
  const [tab, setTab] = useState<Tab>("inspect");
  const [selection, setSelection] = useState<Selection>({ vehicle: null, trip: null });
  const [time, setTime] = useState<number>(startTime);
  const [active, setActive] = useState<Active | null>(null);
  const [showOriginal, setShowOriginal] = useState(false);
  const [busy, setBusy] = useState<{ label: string; started: number } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState<LiveStatus | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    panelRef.current?.scrollTo({ top: 0 });
  }, [active, selection.trip, selection.vehicle]);

  useEffect(() => {
    const controller = new AbortController();
    liveStatus(controller.signal).then(setLive, () => setLive({ available: false, detail: "The live solver is unreachable." }));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!busy) return;
    const id = window.setInterval(() => setElapsed((performance.now() - busy.started) / 1000), 100);
    return () => window.clearInterval(id);
  }, [busy]);

  const baselineView = useMemo(() => buildView(day.scenario, day.baseline, geometry), [day, geometry]);
  const activeView = useMemo(
    () => (active ? buildView(day.scenario, active.proposal, geometry) : null),
    [active, day.scenario, geometry],
  );
  const view = active && !showOriginal ? activeView! : baselineView;
  const comparison = active && !showOriginal ? (active.proposal.comparison ?? null) : null;
  const changedTrips = useMemo(
    () => new Set(comparison?.changes.map((c) => c.trip) ?? []),
    [comparison],
  );

  const select = useCallback((s: Selection) => {
    setSelection(s);
    if (s.trip || s.vehicle) setTab((t) => (t === "whatif" ? t : "inspect"));
  }, []);

  async function openRecorded(item: WhatIfIndexItem) {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setError(null);
    setBusy({ label: "Loading the recorded result", started: performance.now() });
    try {
      const proposal = await loadRecorded(item.id, controller.signal);
      setActive({ id: item.id, title: item.title, source: "precomputed", proposal });
      setShowOriginal(false);
      setSelection({ vehicle: null, trip: null });
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function runLive(changes: ChangeJson[], newTrip: string | null, title: string) {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setError(null);
    setBusy({ label: "Solving with the live engine", started: performance.now() });
    try {
      const proposal = await solveLive(changes, newTrip, controller.signal);
      setActive({ id: `live:${title}`, title, source: "live", proposal });
      setShowOriginal(false);
      setSelection({ vehicle: null, trip: null });
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      if (e instanceof LiveSolveError) {
        setError(
          e.code === "RATE_LIMITED"
            ? `The live solver is busy. Try again${e.retryAfter ? ` in ${e.retryAfter} s` : " shortly"}, or open a recorded result.`
            : e.message,
        );
        if (e.code === "UNREACHABLE") setLive({ available: false, detail: "The live solver became unreachable." });
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(null);
    }
  }

  function reset() {
    abortRef.current?.abort();
    setActive(null);
    setShowOriginal(false);
    setError(null);
    setSelection({ vehicle: null, trip: null });
  }

  const selectedTrip = selection.trip ? view.trips.get(selection.trip) : undefined;
  const selectedVehicle = selection.vehicle && !selection.trip ? view.vehicles.find((v) => v.id === selection.vehicle) : undefined;
  const proposal = view.proposal;
  const solveSeconds = proposal.solver.phase_a.seconds + proposal.solver.phase_b.seconds;

  return (
    <div className={styles.workspace}>
      <div className={styles.contextBar}>
        <div className={styles.contextLeft}>
          {active ? (
            <>
              <span className={active.source === "live" ? styles.badgeLive : styles.badgeRecorded}>
                {active.source === "live" ? "Live" : "Recorded"}
              </span>
              <span className={styles.contextTitle}>{active.title}</span>
              <div className={styles.segmented} role="group" aria-label="Which plan to show">
                <button aria-pressed={!showOriginal} onClick={() => setShowOriginal(false)}>
                  What-if
                </button>
                <button aria-pressed={showOriginal} onClick={() => setShowOriginal(true)}>
                  Original
                </button>
              </div>
              <button className={styles.linkButton} onClick={reset}>
                Back to the original plan
              </button>
            </>
          ) : (
            <>
              <span className={styles.badgeRecorded}>Recorded</span>
              <span className={styles.contextTitle}>Original plan · {day.scenario.title}</span>
            </>
          )}
        </div>
        <div className={styles.contextRight}>
          {busy ? (
            <span className={styles.busy} role="status">
              <span className={styles.pulse} />
              {busy.label}… <span className="mono">{elapsed.toFixed(1)} s</span>
              <button className={styles.linkButton} onClick={() => abortRef.current?.abort()}>
                Cancel
              </button>
            </span>
          ) : (
            <span className={styles.provenance}>
              {proposal.source === "live"
                ? `Solved just now by the live engine in ${seconds(solveSeconds)}`
                : `Solved by the engine at build time, ${proposal.solved_at.slice(0, 10)}`}
            </span>
          )}
        </div>
      </div>
      {error ? (
        <div className={styles.error} role="alert">
          {error}
          <button className={styles.linkButton} onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      <MetricsBar proposal={proposal} baseline={active && !showOriginal ? day.baseline : null} vehiclesAvailable={day.scenario.fleet.length} />

      <div className={styles.body}>
        <RouteMap
          view={view}
          selection={selection}
          onSelect={select}
          time={time}
          className={styles.map}
          ariaLabel="Map of Toronto with each vehicle's route, pickups as filled dots and drop-offs as rings"
          fitKey={active?.id ?? "baseline"}
        />
        <aside className={styles.panel} aria-label="Inspector">
          <div className={styles.tabs} role="tablist">
            {(
              [
                ["inspect", "Inspect"],
                ["whatif", "What if"],
                ["constraints", "Constraints"],
              ] as [Tab, string][]
            ).map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? styles.tabActive : styles.tab} onClick={() => setTab(id)}>
                {label}
              </button>
            ))}
          </div>
          <div className={styles.panelBody} ref={panelRef}>
            {tab === "inspect" ? (
              <>
                {selection.trip || selection.vehicle ? (
                  <button className={styles.backLink} onClick={() => setSelection({ vehicle: null, trip: null })}>
                    ← All vehicles
                  </button>
                ) : null}
                {selectedTrip ? (
                  <TripDetail trip={selectedTrip} view={view} comparison={comparison} onSelect={select} />
                ) : selectedVehicle ? (
                  <VehicleDetail vehicle={selectedVehicle} view={view} onSelect={select} />
                ) : active && comparison && !showOriginal ? (
                  <ComparisonPanel proposal={active.proposal} comparison={comparison} onSelect={select} />
                ) : (
                  <Overview view={view} onSelect={select} />
                )}
              </>
            ) : null}
            {tab === "whatif" ? (
              <>
                {active && comparison && !showOriginal ? (
                  <ComparisonPanel proposal={active.proposal} comparison={comparison} onSelect={select} />
                ) : null}
                <WhatIfPanel
                  day={day}
                  activeId={active?.id ?? null}
                  live={live}
                  busy={busy !== null}
                  onRecorded={openRecorded}
                  onLive={runLive}
                />
              </>
            ) : null}
            {tab === "constraints" ? <ValidationPanel view={view} /> : null}
          </div>
        </aside>
      </div>

      <div className={styles.timelineWrap}>
        <div className={styles.timelineHead}>
          <span>Vehicle timelines</span>
          <span className={styles.legend}>
            <span className={styles.legendRide} /> rider aboard
            <span className={styles.legendTravel} /> driving empty
            <span className={styles.legendWait} /> waiting
            <span className={styles.legendOff} /> outside shift
            <span className={styles.legendUn} /> not scheduled
            <span className={styles.legendClock}>Drag the clock: map shows planned positions at {hhmm(time)}</span>
          </span>
        </div>
        <div className={styles.timelineScroll}>
          <Timeline view={view} selection={selection} onSelect={select} time={time} onTime={setTime} changedTrips={changedTrips} />
        </div>
        <details className={styles.tableToggle}>
          <summary>Schedule as a table</summary>
          <div className={styles.tableScroll}>
            <table className={styles.scheduleTable}>
              <caption className="visually-hidden">Every trip in the plan shown above, by vehicle</caption>
              <thead>
                <tr>
                  <th scope="col">Vehicle</th>
                  <th scope="col">Trip</th>
                  <th scope="col">Pickup</th>
                  <th scope="col">Drop-off</th>
                  <th scope="col">From</th>
                  <th scope="col">To</th>
                  <th scope="col">Pickup window</th>
                </tr>
              </thead>
              <tbody>
                {view.vehicles.flatMap((v) =>
                  v.tripIds.map((id) => {
                    const trip = view.trips.get(id)!;
                    return (
                      <tr key={id}>
                        <td className="mono">{v.id}</td>
                        <td>
                          <button className={styles.linkButton} onClick={() => select({ vehicle: v.id, trip: id })}>
                            {id}
                          </button>
                        </td>
                        <td className="mono">{hhmm(trip.assignment!.pickup)}</td>
                        <td className="mono">{hhmm(trip.assignment!.dropoff)}</td>
                        <td>{trip.pickup.label}</td>
                        <td>{trip.dropoff.label}</td>
                        <td className="mono">{windowLabel(trip.request.pickup_window)}</td>
                      </tr>
                    );
                  }),
                )}
                {view.unscheduled.map((trip) => (
                  <tr key={trip.id}>
                    <td className={styles.critical}>Not scheduled</td>
                    <td>
                      <button className={styles.linkButton} onClick={() => select({ vehicle: null, trip: trip.id })}>
                        {trip.id}
                      </button>
                    </td>
                    <td>–</td>
                    <td>–</td>
                    <td>{trip.pickup.label}</td>
                    <td>{trip.dropoff.label}</td>
                    <td className="mono">{windowLabel(trip.request.pickup_window)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </div>
  );
}
