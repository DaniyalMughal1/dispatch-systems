import type { ComparisonJson, ProposalJson } from "@/lib/contract";
import { hhmm, signedMinutes } from "@/lib/format";
import { CHANGE_LABELS, COMPARABILITY_LABELS, REASON_SHORT } from "@/lib/labels";

import type { Selection } from "../map/RouteMap";
import styles from "./Day.module.css";

interface Props {
  proposal: ProposalJson;
  comparison: ComparisonJson;
  onSelect: (s: Selection) => void;
}

type Change = ComparisonJson["changes"][number];

const ROWS: [keyof ComparisonJson["baseline_metrics"], string, "up" | "down" | null][] = [
  ["scheduled_count", "Scheduled", "up"],
  ["unscheduled_count", "Unscheduled", "down"],
  ["late_trip_count", "Late arrivals", "down"],
  ["total_appointment_lateness_seconds", "Total lateness", "down"],
  ["vehicles_used_count", "Vehicles used", null],
  ["total_assignment_elapsed_seconds", "Time with riders aboard", null],
];

function ChangeRow({ c, reasons, onSelect }: { c: Change; reasons: string[]; onSelect: Props["onSelect"] }) {
  return (
    <li>
      <button onClick={() => onSelect({ vehicle: c.candidate?.vehicle ?? null, trip: c.trip })}>
        <span className={styles.tripIdSmall}>{c.trip}</span>
        <span className={styles.changeCodes}>
          {c.codes
            .filter((code) => code !== "driver_changed" && code !== "dropoff_time_changed")
            .map((code) => CHANGE_LABELS[code] ?? code)
            .join(" · ")}
        </span>
        <span className={`${styles.changeDetail} mono`}>
          {c.baseline && c.candidate
            ? `${c.baseline.vehicle}${c.baseline.vehicle !== c.candidate.vehicle ? ` → ${c.candidate.vehicle}` : ""} · pickup ${hhmm(c.candidate.pickup)} (${signedMinutes(c.candidate.pickup - c.baseline.pickup)})`
            : c.candidate
              ? `now on ${c.candidate.vehicle} at ${hhmm(c.candidate.pickup)}`
              : reasons.map((r) => REASON_SHORT[r] ?? r).join(", ") || "no longer in the plan"}
        </span>
      </button>
    </li>
  );
}

export function ComparisonPanel({ proposal, comparison, onSelect }: Props) {
  const facts = proposal.what_if?.change_facts ?? [];
  const reasonsFor = (trip: string) => comparison.exception_changes.find((e) => e.trip === trip)?.candidate_reasons ?? [];
  const edited = new Set(
    (proposal.what_if?.changes ?? [])
      .flatMap((c) => [c.trip_id, c.vehicle_id, c.driver_id ? String(c.driver_id).replace("D-", "") : undefined])
      .filter(Boolean) as string[],
  );
  if (proposal.what_if?.new_trip) edited.add(proposal.what_if.new_trip.id);
  const changes = comparison.changes.filter((c) => !c.codes.includes("still_unscheduled"));
  const coverage = changes.filter((c) => c.codes.includes("scheduled_to_unscheduled") || c.codes.includes("unscheduled_to_scheduled"));
  const direct = changes.filter(
    (c) => !coverage.includes(c) && (edited.has(c.trip) || edited.has(c.baseline?.vehicle ?? "") || edited.has(c.candidate?.vehicle ?? "")),
  );
  const rest = changes.filter((c) => !coverage.includes(c) && !direct.includes(c));
  const moved = rest.filter((c) => c.codes.includes("vehicle_changed"));
  const retimed = rest.filter((c) => !c.codes.includes("vehicle_changed"));

  return (
    <div className={styles.compare}>
      {facts.length ? (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>The edit, as the engine applied it</h4>
          <ul className={styles.factList}>
            {facts.map((f, i) => (
              <li key={i} className="mono">
                {f.entity_type} {f.entity_id}: {f.change_code.toLowerCase()} {f.old_value} → {f.new_value ?? "removed"}
              </li>
            ))}
          </ul>
        </section>
      ) : proposal.what_if?.new_trip ? (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>The edit</h4>
          <p className={styles.blockNote}>
            One new request, <span className="mono">{proposal.what_if.new_trip.id}</span>, added to the original day. The
            engine&apos;s typed overrides cannot create trips, so the whole day was solved again as a new input.
          </p>
        </section>
      ) : null}

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Before and after</h4>
        <table className={styles.compareTable}>
          <thead>
            <tr>
              <th />
              <th className="num">Original</th>
              <th className="num">What-if</th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map(([key, label, better]) => {
              const before = comparison.baseline_metrics[key] as number;
              const after = comparison.candidate_metrics[key] as number;
              const secondsMetric = key.endsWith("seconds");
              const diff = after - before;
              const cls = diff === 0 || !better ? "" : (better === "up" ? diff > 0 : diff < 0) ? styles.deltaGood : styles.deltaBad;
              return (
                <tr key={key}>
                  <td>{label}</td>
                  <td className="num mono">{secondsMetric ? `${Math.round(before / 60)} min` : before}</td>
                  <td className={`num mono ${cls}`}>{secondsMetric ? `${Math.round(after / 60)} min` : after}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className={styles.blockNote}>
          {comparison.comparable_for_objective_preference
            ? `Objective preference: ${comparison.preference}.`
            : `No winner is declared: ${comparison.compatibility_reasons.map((r) => COMPARABILITY_LABELS[r] ?? r).join(" ")} Each plan is proven optimal for its own input.`}
        </p>
      </section>

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Coverage changes ({coverage.length})</h4>
        {coverage.length ? (
          <ul className={styles.changeList}>
            {coverage.map((c) => (
              <ChangeRow key={c.trip} c={c} reasons={reasonsFor(c.trip)} onSelect={onSelect} />
            ))}
          </ul>
        ) : (
          <p className={styles.blockNote}>The same number of trips is scheduled.</p>
        )}
      </section>

      {direct.length ? (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>Trips the edit touched ({direct.length})</h4>
          <ul className={styles.changeList}>
            {direct.map((c) => (
              <ChangeRow key={c.trip} c={c} reasons={reasonsFor(c.trip)} onSelect={onSelect} />
            ))}
          </ul>
        </section>
      ) : null}

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Everything else that moved</h4>
        <p className={styles.blockNote}>
          {moved.length} trips changed vehicle and {retimed.length} were re-timed on the same vehicle, although the edit did
          not touch them. The objectives (most trips, then least lateness) have many equally optimal answers. The engine
          re-solves the whole day and does not yet prefer the plan closest to the original, so it may return a different
          optimum. Both plans are proven optimal. Plan stability would need a third objective, which is not implemented.
        </p>
        {moved.length ? (
          <details className={styles.more}>
            <summary>Changed vehicle ({moved.length})</summary>
            <ul className={styles.changeList}>
              {moved.map((c) => (
                <ChangeRow key={c.trip} c={c} reasons={[]} onSelect={onSelect} />
              ))}
            </ul>
          </details>
        ) : null}
        {retimed.length ? (
          <details className={styles.more}>
            <summary>Re-timed on the same vehicle ({retimed.length})</summary>
            <ul className={styles.changeList}>
              {retimed.map((c) => (
                <ChangeRow key={c.trip} c={c} reasons={[]} onSelect={onSelect} />
              ))}
            </ul>
          </details>
        ) : null}
        <p className={styles.blockNote}>
          Computed by the engine&apos;s <span className="mono">compare_proposals</span>.
        </p>
      </section>
    </div>
  );
}
