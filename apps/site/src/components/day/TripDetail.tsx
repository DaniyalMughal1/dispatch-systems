import type { ComparisonJson } from "@/lib/contract";
import { duration, hhmm, km, windowLabel } from "@/lib/format";
import { CHANGE_LABELS, CONSTRAINT_BY_VIOLATION, HARD_CONSTRAINTS, REASON_SHORT, UNSCHEDULED_REASON_LABELS } from "@/lib/labels";
import type { ProposalView, TripView } from "@/lib/model";

import type { Selection } from "../map/RouteMap";
import styles from "./Day.module.css";

interface Props {
  trip: TripView;
  view: ProposalView;
  comparison?: ComparisonJson | null;
  onSelect: (s: Selection) => void;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className={styles.kv}>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export function TripDetail({ trip, view, comparison, onSelect }: Props) {
  const a = trip.assignment;
  const r = trip.request;
  const vehicle = a ? view.vehicles.find((v) => v.id === a.vehicle) : undefined;
  const facts = new Set(a?.facts ?? []);
  const change = comparison?.changes.find((c) => c.trip === trip.id);
  const returnOf = [...view.trips.values()].find((t) => t.request.return_trip_id === trip.id);

  // Group static reasons by code; list the vehicles each one applies to.
  const grouped = new Map<string, { vehicles: string[]; message: string | null; type: string | null }>();
  for (const reason of trip.reasons) {
    const entry = grouped.get(reason.code) ?? { vehicles: [], message: reason.violation?.message ?? null, type: reason.violation?.type ?? null };
    if (reason.vehicle) entry.vehicles.push(reason.vehicle);
    grouped.set(reason.code, entry);
  }

  return (
    <div className={styles.detail}>
      <div className={styles.detailHead}>
        <span className={styles.tripId}>{trip.id}</span>
        {a && vehicle ? (
          <button className={styles.statusPill} onClick={() => onSelect({ vehicle: vehicle.id, trip: null })}>
            <span className={styles.swatch} style={{ background: vehicle.color }} />
            Scheduled on {vehicle.id}
          </button>
        ) : (
          <span className={`${styles.statusPill} ${styles.statusCritical}`}>Not scheduled</span>
        )}
      </div>
      <p className={styles.route}>
        {trip.pickup.label}
        <span className={styles.arrow}>→</span>
        {trip.dropoff.label}
      </p>
      <p className={styles.muted}>
        {trip.wheelchair ? `${r.wheelchair} wheelchair rider${r.wheelchair > 1 ? "s" : ""}` : "Ambulatory"}
        {r.passengers > 1 ? ` · ${r.passengers} passengers` : ""}
        {returnOf ? ` · return of ${returnOf.id}` : ""}
        {r.return_trip_id ? ` · returns as ${r.return_trip_id}` : ""}
      </p>

      {change ? (
        <div className={styles.changeNote}>
          <strong>Changed by this what-if:</strong> {change.codes.map((c) => CHANGE_LABELS[c] ?? c).join(", ")}
          {change.baseline && change.candidate ? (
            <div className="mono">
              {change.baseline.vehicle} {hhmm(change.baseline.pickup)} → {change.candidate.vehicle} {hhmm(change.candidate.pickup)}
            </div>
          ) : null}
        </div>
      ) : null}

      <dl className={styles.kvList}>
        <Row label="Pickup window">
          <span className="mono">{windowLabel(r.pickup_window)}</span>
        </Row>
        {a ? (
          <>
            <Row label="Pickup">
              <span className="mono">{hhmm(a.pickup)}</span>
            </Row>
            <Row label="Drop-off">
              <span className="mono">{hhmm(a.dropoff)}</span>
            </Row>
          </>
        ) : null}
        {r.dropoff_window ? (
          <Row label="Drop-off window">
            <span className="mono">{windowLabel(r.dropoff_window)}</span> <span className={styles.muted}>hard</span>
          </Row>
        ) : null}
        {r.appointment ? (
          <Row label="Appointment">
            <span className="mono">{hhmm(r.appointment)}</span>
            {a ? (
              (a.lateness_seconds ?? 0) > 0 ? (
                <span className={styles.late}> · {duration(a.lateness_seconds!)} late</span>
              ) : (
                <span className={styles.ok}> · on time</span>
              )
            ) : null}
          </Row>
        ) : null}
        <Row label="Road travel">
          <span className="mono">
            {duration(trip.rideSeconds)} · {km(trip.rideMeters)}
          </span>
          <span className={styles.muted}> + {r.dwell_minutes ?? 0} min boarding</span>
        </Row>
        {r.max_ride_minutes ? (
          <Row label="Max ride">
            <span className="mono">{r.max_ride_minutes} min</span>
          </Row>
        ) : null}
      </dl>

      {a ? (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>Why this assignment is legal</h4>
          <p className={styles.blockNote}>Facts the engine attached to this assignment. The independent validator re-checks each one.</p>
          <ul className={styles.checks}>
            {HARD_CONSTRAINTS.map((c) => {
              const ok = facts.has(c.fact);
              return (
                <li key={c.hc} className={ok ? styles.checkOk : styles.checkNa} title={c.rule}>
                  <span className={styles.checkMark}>{ok ? "✓" : "–"}</span>
                  <span className={styles.checkHc}>{c.hc}</span>
                  <span>{c.name}</span>
                  {!ok ? <span className={styles.checkWhy}>not applicable</span> : null}
                </li>
              );
            })}
          </ul>
          <p className={styles.blockNote}>
            {facts.has("assignment_in_max_coverage_schedule") ? "Part of a schedule proven to place the maximum number of trips (SO1). " : ""}
            {facts.has("appointment_lateness")
              ? `Appointment lateness ${duration(a.lateness_seconds ?? 0)}, part of the proven minimum total for that coverage (SO2).`
              : "No appointment, so no lateness term (SO2)."}
          </p>
        </section>
      ) : (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>Why it was not scheduled</h4>
          {[...grouped.entries()].map(([code, entry]) => {
            const constraint = entry.type ? CONSTRAINT_BY_VIOLATION[entry.type] : undefined;
            return (
              <div key={code} className={styles.reason}>
                <div className={styles.reasonHead}>
                  <span className={styles.reasonCode}>{code}</span>
                  {constraint ? <span className={styles.checkHc}>{constraint.hc}</span> : null}
                </div>
                <p>{UNSCHEDULED_REASON_LABELS[code] ?? REASON_SHORT[code] ?? code}</p>
                {code === "global_scheduling_contention" ? (
                  <p className={styles.blockNote}>
                    The engine re-solved this trip on its own and it fit, so no single rule blocks it. It loses only
                    because the proven-maximum schedule cannot also include it.
                  </p>
                ) : null}
                {entry.vehicles.length ? (
                  <p className={styles.blockNote}>
                    Applies to {entry.vehicles.join(", ")}
                    {entry.message ? (
                      <>
                        {" "}
                        · <span className="mono">{entry.message}</span>
                      </>
                    ) : null}
                  </p>
                ) : null}
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}
