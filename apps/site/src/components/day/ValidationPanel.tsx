import { CONSTRAINT_BY_VIOLATION, HARD_CONSTRAINTS } from "@/lib/labels";
import type { ProposalView } from "@/lib/model";

import styles from "./Day.module.css";

export function ValidationPanel({ view }: { view: ProposalView }) {
  const p = view.proposal;
  const scheduled = p.assignments;
  const counts = new Map<string, number>();
  for (const a of scheduled) for (const f of a.facts ?? []) counts.set(f, (counts.get(f) ?? 0) + 1);
  const blocking = new Map<string, Set<string>>();
  for (const u of p.unscheduled) {
    for (const r of u.reasons) {
      if (!r.violation) continue;
      const hc = CONSTRAINT_BY_VIOLATION[r.violation.type]?.hc ?? r.violation.type;
      const set = blocking.get(hc) ?? new Set<string>();
      set.add(u.trip);
      blocking.set(hc, set);
    }
  }
  const contention = p.unscheduled.filter((u) => u.reasons.some((r) => r.code === "global_scheduling_contention"));

  return (
    <div className={styles.detail}>
      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Feasible and optimal are different claims</h4>
        <div className={styles.claimGrid}>
          <div className={styles.claim}>
            <span className={p.validation.valid ? styles.ok : styles.critical}>{p.validation.valid ? "✓ Feasible" : "✕ Not feasible"}</span>
            <p>
              Every assignment satisfies all 13 hard constraints. Checked by <span className="mono">independent_validator.py</span>,
              which rebuilds each route itself and never imports the optimizer or OR-Tools. It checked{" "}
              {p.validation.assignments_checked} assignments on {p.validation.pairings_checked} vehicles and found{" "}
              {p.validation.violations.length} violations.
            </p>
          </div>
          <div className={styles.claim}>
            <span className={p.solver.status === "OPTIMAL" ? styles.ok : styles.critical}>
              {p.solver.status === "OPTIMAL" ? "✓ Proven optimal" : "Not proven"}
            </span>
            <p>
              CP-SAT proved no feasible schedule places more than {p.solver.phase_a.bound} trips (SO1). For that count, none
              has less total lateness (SO2). Optimal means optimal for these objectives and constraints, nothing broader.
            </p>
          </div>
        </div>
      </section>

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Hard constraints on the {scheduled.length} scheduled trips</h4>
        <table className={styles.hcTable}>
          <thead>
            <tr>
              <th>Rule</th>
              <th className="num">Satisfied</th>
              <th className="num">Blocked</th>
            </tr>
          </thead>
          <tbody>
            {HARD_CONSTRAINTS.map((c) => {
              const n = counts.get(c.fact) ?? 0;
              const blocked = blocking.get(c.hc);
              return (
                <tr key={c.hc}>
                  <td>
                    <span className={styles.checkHc}>{c.hc}</span> {c.name}
                    <div className={styles.hcRule}>{c.rule}</div>
                  </td>
                  <td className="num mono">
                    {n}
                    {c.conditional && n < scheduled.length ? <span className={styles.muted}> of {scheduled.length}*</span> : null}
                  </td>
                  <td className="num mono">{blocked ? <span className={styles.critical}>{[...blocked].join(", ")}</span> : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className={styles.blockNote}>
          * Conditional rules count only trips where they apply: a drop-off window, a first or later stop in the day, a
          return location, or a maximum ride time. &ldquo;Blocked&rdquo; lists unscheduled trips whose recorded reason
          is that rule.
          {contention.length
            ? ` ${contention.map((u) => u.trip).join(", ")} ${contention.length > 1 ? "are" : "is"} blocked by no single rule: feasible alone, but not alongside the other trips.`
            : ""}
        </p>
      </section>
    </div>
  );
}
