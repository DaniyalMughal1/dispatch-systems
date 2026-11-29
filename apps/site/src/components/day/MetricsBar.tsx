import type { ProposalJson } from "@/lib/contract";
import { percent, seconds, signed } from "@/lib/format";

import styles from "./Day.module.css";

interface Props {
  proposal: ProposalJson;
  baseline?: ProposalJson | null;
  vehiclesAvailable: number;
}

function Delta({ value, goodWhen }: { value: number; goodWhen: "up" | "down" }) {
  if (value === 0) return null;
  const good = goodWhen === "up" ? value > 0 : value < 0;
  return <span className={good ? styles.deltaGood : styles.deltaBad}>{signed(value)}</span>;
}

export function MetricsBar({ proposal, baseline, vehiclesAvailable }: Props) {
  const m = proposal.metrics;
  const b = baseline?.metrics;
  const solve = proposal.solver.phase_a.seconds + proposal.solver.phase_b.seconds;
  const optimal = proposal.solver.status === "OPTIMAL";
  return (
    <dl className={styles.metrics} aria-label="Proposal metrics">
      <div className={styles.metric}>
        <dt>Scheduled</dt>
        <dd className="num">
          {m.scheduled_count}
          <span className={styles.metricOf}>/{m.total_trip_count}</span>
          {b ? <Delta value={m.scheduled_count - b.scheduled_count} goodWhen="up" /> : null}
        </dd>
      </div>
      <div className={styles.metric}>
        <dt>Unscheduled</dt>
        <dd className={`num ${m.unscheduled_count ? styles.metricCritical : ""}`}>
          {m.unscheduled_count}
          {b ? <Delta value={m.unscheduled_count - b.unscheduled_count} goodWhen="down" /> : null}
        </dd>
      </div>
      <div className={styles.metric}>
        <dt>Vehicles</dt>
        <dd className="num">
          {m.vehicles_used_count}
          <span className={styles.metricOf}>/{vehiclesAvailable} used</span>
        </dd>
      </div>
      <div className={styles.metric}>
        <dt>Success rate</dt>
        <dd className="num">{percent(m.coverage_percent)}</dd>
      </div>
      <div className={styles.metric}>
        <dt>Late arrivals</dt>
        <dd className="num">
          {m.late_trip_count}
          {m.total_appointment_lateness_seconds > 0 ? (
            <span className={styles.metricOf}> · {Math.round(m.total_appointment_lateness_seconds / 60)} min</span>
          ) : null}
        </dd>
      </div>
      <div className={styles.metric}>
        <dt>Validation</dt>
        <dd>
          {proposal.validation.valid ? (
            <span className={styles.ok}>✓ 0 violations</span>
          ) : (
            <span className={styles.metricCritical}>✕ {proposal.validation.violations.length}</span>
          )}
        </dd>
      </div>
      <div className={styles.metric}>
        <dt>Solve time</dt>
        <dd className="num">{seconds(solve)}</dd>
      </div>
      <div className={styles.metric}>
        <dt>Optimality</dt>
        <dd>{optimal ? <span className={styles.ok}>Proven optimal</span> : <span className={styles.metricCritical}>Not proven</span>}</dd>
      </div>
    </dl>
  );
}
