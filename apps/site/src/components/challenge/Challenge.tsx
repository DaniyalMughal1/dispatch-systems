"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import type { ChallengeEvaluation, ChallengeMetrics, ChallengePayload, LaneJson } from "@/lib/contract";
import { duration, hhmm, km, seconds, windowLabel } from "@/lib/format";
import { CONSTRAINT_BY_VIOLATION, VALIDATOR_CODE_LABELS } from "@/lib/labels";
import { buildView, type ViewSource } from "@/lib/model";
import { startValidator, type Validator, type ValidatorStatus } from "@/lib/validator";

import { RouteMap, type Selection } from "../map/RouteMap";
import { Timeline } from "../timeline/Timeline";
import styles from "./Challenge.module.css";

interface Props {
  payload: ChallengePayload;
  geometry: Record<string, string>;
}

type Lanes = Record<string, string[]>;

function emptyLanes(payload: ChallengePayload): Lanes {
  return Object.fromEntries(payload.scenario.request.pairings.map((p) => [p.vehicle, []]));
}

function idleLanes(payload: ChallengePayload): LaneJson[] {
  const req = payload.scenario.request;
  return req.pairings.map((p) => {
    const v = req.vehicles.find((x) => x.id === p.vehicle)!;
    const d = req.drivers.find((x) => x.id === p.driver)!;
    return { vehicle: p.vehicle, driver: p.driver, shift: d.shift, availability: v.availability, start_stop: p.start, end_stop: p.end, segments: [] };
  });
}

function planSource(payload: ChallengePayload, evaluation: ChallengeEvaluation | null): ViewSource {
  const req = payload.scenario.request;
  const driverOf = new Map(req.pairings.map((p) => [p.vehicle, p.driver]));
  const assignments = (evaluation?.assignments ?? []).map((a) => ({ ...a, driver: driverOf.get(a.vehicle) ?? "" }));
  const placed = new Set(assignments.map((a) => a.trip));
  return {
    assignments,
    unscheduled: req.trips.filter((t) => !placed.has(t.id)).map((t) => ({ trip: t.id, reasons: [] })),
    lanes: evaluation?.lanes ?? idleLanes(payload),
  };
}

export function Challenge({ payload, geometry }: Props) {
  const req = payload.scenario.request;
  const tripById = useMemo(() => new Map(req.trips.map((t) => [t.id, t])), [req.trips]);
  const stops = useMemo(() => new Map(payload.scenario.stops.map((s) => [s.stop_id, s])), [payload.scenario.stops]);
  const fleet = payload.scenario.fleet;
  const solver = payload.solver;

  const [lanes, setLanes] = useState<Lanes>(() => emptyLanes(payload));
  const [picked, setPicked] = useState<string | null>(null);
  const [evaluation, setEvaluation] = useState<ChallengeEvaluation | null>(null);
  const [evalMs, setEvalMs] = useState<number | null>(null);
  const [status, setStatus] = useState<ValidatorStatus>({ state: "idle" });
  const [revealed, setRevealed] = useState(false);
  const [showSolver, setShowSolver] = useState(false);
  const [selection, setSelection] = useState<Selection>({ vehicle: null, trip: null });
  const validatorRef = useRef<Validator | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const dragTrip = useRef<string | null>(null);

  // Start the in-browser validator when the challenge comes near the viewport.
  useEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting) && !validatorRef.current) {
          validatorRef.current = startValidator(setStatus);
          observer.disconnect();
        }
      },
      { rootMargin: "600px" },
    );
    observer.observe(el);
    return () => {
      observer.disconnect();
      validatorRef.current?.dispose();
      validatorRef.current = null;
    };
  }, []);

  // Re-validate on every change.
  useEffect(() => {
    if (status.state !== "ready" || !validatorRef.current) return;
    let cancelled = false;
    validatorRef.current.evaluate(lanes).then(
      ({ result, ms }) => {
        if (cancelled) return;
        setEvaluation(result);
        setEvalMs(ms);
      },
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [lanes, status.state]);

  const assigned = new Set(Object.values(lanes).flat());
  const tray = req.trips.filter((t) => !assigned.has(t.id));
  const flagged = useMemo(() => new Set((evaluation?.violations ?? []).map((v) => v.trip).filter(Boolean) as string[]), [evaluation]);
  const pickupOf = new Map((evaluation?.assignments ?? []).map((a) => [a.trip, a]));

  const userView = useMemo(() => buildView(payload.scenario, planSource(payload, evaluation), geometry), [payload, evaluation, geometry]);
  const solverView = useMemo(() => buildView(payload.scenario, solver, geometry), [payload.scenario, solver, geometry]);
  const view = showSolver ? solverView : userView;

  function place(tripId: string, vehicle: string, before?: string) {
    setLanes((current) => {
      const next: Lanes = Object.fromEntries(Object.entries(current).map(([v, ids]) => [v, ids.filter((id) => id !== tripId)]));
      const lane = [...(next[vehicle] ?? [])];
      const index = before ? lane.indexOf(before) : -1;
      if (index >= 0) lane.splice(index, 0, tripId);
      else lane.push(tripId);
      next[vehicle] = lane;
      return next;
    });
    setPicked(null);
    setShowSolver(false);
  }

  function unassign(tripId: string) {
    setLanes((current) => Object.fromEntries(Object.entries(current).map(([v, ids]) => [v, ids.filter((id) => id !== tripId)])));
  }

  function move(vehicle: string, tripId: string, delta: -1 | 1) {
    setLanes((current) => {
      const lane = [...(current[vehicle] ?? [])];
      const i = lane.indexOf(tripId);
      const j = i + delta;
      if (i < 0 || j < 0 || j >= lane.length) return current;
      [lane[i], lane[j]] = [lane[j]!, lane[i]!];
      return { ...current, [vehicle]: lane };
    });
  }

  function reset() {
    setLanes(emptyLanes(payload));
    setPicked(null);
    setRevealed(false);
    setShowSolver(false);
    setSelection({ vehicle: null, trip: null });
  }

  const userMetrics: ChallengeMetrics | null = evaluation?.metrics ?? null;
  const userValid = evaluation?.valid ?? true;
  const placedCount = assigned.size;
  const best = solver.solver.phase_a.value ?? 0;

  function chipMeta(tripId: string) {
    const t = tripById.get(tripId)!;
    const dest = stops.get(t.dropoff)!.label.split(" · ")[1] ?? "";
    return { t, dest, from: stops.get(t.pickup)!.area };
  }

  const groupedViolations = useMemo(() => {
    const map = new Map<string, ChallengeEvaluation["violations"]>();
    for (const v of evaluation?.violations ?? []) {
      const key = v.trip ?? "schedule";
      map.set(key, [...(map.get(key) ?? []), v]);
    }
    return [...map.entries()];
  }, [evaluation]);

  return (
    <div className={styles.frame} ref={rootRef}>
      <div className={styles.goal}>
        <div>
          <p className={styles.goalTitle}>Schedule as many trips as you can without breaking a rule.</p>
          <p className={styles.goalText}>
            Ties go to fewer late arrivals. That is the engine&apos;s own objective: maximize trips (SO1), then minimize
            lateness (SO2). WC trips need Van 1, the only wheelchair-accessible van. Each van serves its trips in the order you
            set and arrives as early as its route allows.
          </p>
        </div>
        <div className={styles.score} aria-live="polite">
          <div>
            <span className={styles.scoreLabel}>You</span>
            <span className={styles.scoreValue}>
              {placedCount}
              <span className={styles.scoreOf}>/{req.trips.length}</span>
            </span>
            <span className={placedCount === 0 ? styles.scoreMuted : userValid ? styles.scoreOk : styles.scoreBad}>
              {placedCount === 0 ? "nothing placed" : userValid ? "valid" : `${evaluation?.violations.length ?? 0} violation${(evaluation?.violations.length ?? 0) === 1 ? "" : "s"}`}
            </span>
          </div>
          <div>
            <span className={styles.scoreLabel}>CP-SAT</span>
            <span className={styles.scoreValue}>{revealed ? best : "?"}</span>
            <span className={styles.scoreMuted}>{revealed ? "proven maximum" : "hidden"}</span>
          </div>
        </div>
      </div>

      <div className={styles.grid}>
        <div className={styles.board}>
          <div className={styles.trayHead}>
            <span>Trips to assign · {tray.length}</span>
            <span className={styles.validator}>
              {status.state === "ready" ? (
                <>
                  Validator: Python {status.python} in your browser{evalMs !== null ? ` · ${evalMs < 1 ? "<1" : Math.round(evalMs)} ms` : ""}
                </>
              ) : status.state === "error" ? (
                <span className={styles.bad}>Validator failed to load: {status.message}</span>
              ) : status.state === "loading" ? (
                <>{status.message}…</>
              ) : (
                "Validator loads when you scroll here"
              )}
            </span>
          </div>
          <div className={styles.tray} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); if (dragTrip.current) unassign(dragTrip.current); }}>
            {tray.map((t) => {
              const { dest, from } = chipMeta(t.id);
              return (
                <button
                  key={t.id}
                  draggable
                  onDragStart={() => (dragTrip.current = t.id)}
                  onDragEnd={() => (dragTrip.current = null)}
                  className={picked === t.id ? styles.chipPicked : styles.chip}
                  onClick={() => setPicked(picked === t.id ? null : t.id)}
                  onMouseEnter={() => setSelection({ vehicle: null, trip: t.id })}
                  onMouseLeave={() => setSelection({ vehicle: null, trip: null })}
                  aria-pressed={picked === t.id}
                >
                  <span className={styles.chipId}>{t.id}</span>
                  {t.wheelchair ? <span className={styles.wc}>WC</span> : null}
                  <span className={styles.chipWindow}>{windowLabel(t.pickup_window)}</span>
                  <span className={styles.chipRoute}>
                    {from} → {dest}
                  </span>
                </button>
              );
            })}
            {tray.length === 0 ? <span className={styles.trayEmpty}>Every trip is assigned.</span> : null}
          </div>

          {fleet.map((unit, i) => {
            const ids = lanes[unit.vehicle] ?? [];
            const lane = view.vehicles[i];
            const shift = req.vehicles.find((v) => v.id === unit.vehicle)!.availability;
            return (
              <div
                key={unit.vehicle}
                className={styles.lane}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragTrip.current) place(dragTrip.current, unit.vehicle);
                }}
              >
                <div className={styles.laneHead}>
                  <span className={styles.swatch} style={{ background: lane?.color }} />
                  <span className={styles.laneName}>{unit.label}</span>
                  <span className={styles.laneMeta}>
                    {unit.type === "wheelchair" ? `${unit.wheelchair_positions} wheelchair position` : `${unit.seats} seats, no wheelchair`} ·{" "}
                    {windowLabel(shift)}
                  </span>
                </div>
                <div className={styles.slots}>
                  {ids.map((id, index) => {
                    const { t, dest } = chipMeta(id);
                    const a = pickupOf.get(id);
                    const bad = flagged.has(id);
                    return (
                      <div
                        key={id}
                        className={bad ? styles.slotBad : styles.slot}
                        draggable
                        onDragStart={() => (dragTrip.current = id)}
                        onDragEnd={() => (dragTrip.current = null)}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          if (dragTrip.current && dragTrip.current !== id) place(dragTrip.current, unit.vehicle, id);
                        }}
                        onMouseEnter={() => setSelection({ vehicle: unit.vehicle, trip: id })}
                        onMouseLeave={() => setSelection({ vehicle: null, trip: null })}
                      >
                        <span className={styles.slotOrder}>{index + 1}</span>
                        <span className={styles.chipId}>{id}</span>
                        {t.wheelchair ? <span className={styles.wc}>WC</span> : null}
                        <span className={styles.slotTime}>{a ? `pick ${hhmm(a.pickup)}` : "…"}</span>
                        <span className={styles.slotDest}>{dest}</span>
                        <span className={styles.slotMark}>{bad ? "✕" : a ? "✓" : ""}</span>
                        <span className={styles.slotActions}>
                          <button aria-label={`Move ${id} earlier`} onClick={() => move(unit.vehicle, id, -1)} disabled={index === 0}>
                            ‹
                          </button>
                          <button aria-label={`Move ${id} later`} onClick={() => move(unit.vehicle, id, 1)} disabled={index === ids.length - 1}>
                            ›
                          </button>
                          <button aria-label={`Unassign ${id}`} onClick={() => unassign(id)}>
                            ×
                          </button>
                        </span>
                      </div>
                    );
                  })}
                  <button
                    className={picked ? styles.assignHere : styles.assignIdle}
                    onClick={() => picked && place(picked, unit.vehicle)}
                    disabled={!picked}
                  >
                    {picked ? `Assign ${picked} here` : ids.length ? "Drag or pick a trip to add" : "Drag a trip here, or pick one above"}
                  </button>
                </div>
              </div>
            );
          })}
          <div className={styles.actions}>
            <button className={styles.secondary} onClick={reset}>
              Reset
            </button>
            <button
              className={styles.primary}
              onClick={() => {
                setRevealed(true);
                setShowSolver(true);
              }}
            >
              {revealed ? "Show CP-SAT's plan" : "Reveal CP-SAT's plan"}
            </button>
            {revealed ? (
              <div className={styles.segmented} role="group" aria-label="Plan to show">
                <button aria-pressed={!showSolver} onClick={() => setShowSolver(false)}>
                  Yours
                </button>
                <button aria-pressed={showSolver} onClick={() => setShowSolver(true)}>
                  CP-SAT
                </button>
              </div>
            ) : null}
          </div>
        </div>

        <div className={styles.side}>
          <RouteMap
            view={view}
            selection={selection}
            onSelect={setSelection}
            time={null}
            className={styles.map}
            ariaLabel="Map of the challenge: pickups as dots, drop-offs as rings, your vans' routes in their colours"
            unassignedTone={showSolver ? "critical" : "neutral"}
            flaggedTrips={showSolver ? undefined : flagged}
            fitKey={showSolver ? "solver" : "user"}
            followSelection={false}
          />
          <div className={styles.verdict}>
            {showSolver ? (
              <p className={styles.verdictOk}>
                CP-SAT&apos;s plan: {solver.metrics.scheduled_count} of {req.trips.length} trips, 0 violations. Phase A proved no
                legal plan places more than {solver.solver.phase_a.bound} ({solver.solver.phase_a.status}, {seconds(solver.solver.phase_a.seconds)}).
              </p>
            ) : evaluation && evaluation.violations.length ? (
              <ul className={styles.violations}>
                {groupedViolations.map(([trip, list]) => (
                  <li key={trip}>
                    <span className={styles.chipId}>{trip}</span>
                    <div>
                      {list.map((v, i) => {
                        const hc = v.constraint ? CONSTRAINT_BY_VIOLATION[v.constraint]?.hc : undefined;
                        return (
                          <p key={i}>
                            {VALIDATOR_CODE_LABELS[v.constraint ?? v.code] ?? VALIDATOR_CODE_LABELS[v.code] ?? v.code}{" "}
                            <span className={styles.code}>
                              {hc ? `${hc} · ` : ""}
                              {v.constraint ?? v.code}
                            </span>
                          </p>
                        );
                      })}
                    </div>
                  </li>
                ))}
              </ul>
            ) : placedCount > 0 && evaluation ? (
              <p className={styles.verdictOk}>
                ✓ Valid. {evaluation.metrics.scheduled_count} trips placed, {evaluation.metrics.late_trip_count} late. All 13 rules hold.
              </p>
            ) : (
              <p className={styles.verdictIdle}>Assign a trip to a van to see the validator&apos;s verdict.</p>
            )}
          </div>
        </div>
      </div>

      <div className={styles.timeline}>
        <Timeline
          view={view}
          selection={selection}
          onSelect={setSelection}
          time={null}
          flaggedTrips={showSolver ? undefined : flagged}
          unscheduledLabel={showSolver ? "Not scheduled" : "Unassigned"}
          laneHeight={34}
        />
      </div>

      {revealed ? (
        <Reveal user={userMetrics} userValid={userValid && placedCount > 0} solver={solver.challenge_metrics} best={best} bound={solver.solver.phase_a.bound ?? best} solveSeconds={solver.solver.phase_a.seconds + solver.solver.phase_b.seconds} reachable={payload.optimum_reachable_by_hand} />
      ) : null}
    </div>
  );
}

function Reveal({
  user,
  userValid,
  solver,
  best,
  bound,
  solveSeconds,
  reachable,
}: {
  user: ChallengeMetrics | null;
  userValid: boolean;
  solver: ChallengeMetrics;
  best: number;
  bound: number;
  solveSeconds: number;
  reachable: boolean;
}) {
  const rows: [string, (m: ChallengeMetrics) => string, string?][] = [
    ["Trips scheduled (SO1)", (m) => String(m.scheduled_count)],
    ["Total appointment lateness (SO2)", (m) => duration(m.total_appointment_lateness_seconds)],
    ["Late arrivals", (m) => String(m.late_trip_count)],
    ["Vans used", (m) => String(m.vehicles_used_count)],
    ["Driving empty", (m) => `${duration(m.empty_travel_seconds)} · ${km(m.empty_travel_meters)}`, "reported, not optimized by the engine"],
    ["Rider aboard", (m) => duration(m.rider_aboard_seconds)],
  ];
  const userCount = user && userValid ? user.scheduled_count : 0;
  const verdict = !userValid
    ? "Your plan still breaks a rule, so it scores nothing yet. Fix the flagged trips, or compare with the plan below."
    : userCount === best
      ? (user?.total_appointment_lateness_seconds ?? 0) <= solver.total_appointment_lateness_seconds
        ? "You matched the proven maximum. Nobody can beat it: the bound shows no legal plan places more."
        : "You placed as many trips as CP-SAT. It still wins the tie on lateness (SO2)."
      : `CP-SAT placed ${best - userCount} more trip${best - userCount === 1 ? "" : "s"}, and proved that ${best} is the most any legal plan can place.`;
  return (
    <div className={styles.reveal}>
      <div className={styles.revealHead}>
        <p className={styles.revealVerdict}>{verdict}</p>
        <p className={styles.revealProof}>
          CP-SAT solved this exact scenario in {seconds(solveSeconds)}: objective {best} = bound {bound}, status OPTIMAL. Both columns
          are scored by the same Python function.{reachable ? " The optimal plan can be built by hand on this board." : ""}
        </p>
      </div>
      <table className={styles.revealTable}>
        <thead>
          <tr>
            <th />
            <th className="num">You</th>
            <th className="num">CP-SAT</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Rule violations</td>
            <td className="num mono">{userValid ? "0" : "≥1"}</td>
            <td className="num mono">0</td>
          </tr>
          {rows.map(([label, fmt, note]) => (
            <tr key={label}>
              <td>
                {label}
                {note ? <span className={styles.note}> · {note}</span> : null}
              </td>
              <td className="num mono">{user && userValid ? fmt(user) : "–"}</td>
              <td className="num mono">{fmt(solver)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
