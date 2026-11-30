import type { ProposalJson } from "@/lib/contract";
import { duration, seconds, shortHash, windowLabel } from "@/lib/format";
import { profileLabel, REASON_SHORT } from "@/lib/labels";
import type { ProposalView } from "@/lib/model";

import type { Selection } from "../map/RouteMap";
import styles from "./Day.module.css";

interface Props {
  view: ProposalView;
  onSelect: (s: Selection) => void;
}

export function SolveSummary({ proposal }: { proposal: ProposalJson }) {
  const s = proposal.solver;
  const m = s.model;
  return (
    <section className={styles.block}>
      <h4 className={styles.blockTitle}>How the engine solved it</h4>
      <ol className={styles.phases}>
        <li>
          <span className={styles.phaseTag}>Phase A · SO1</span>
          <span>
            Maximize scheduled trips: <strong className="mono">{s.phase_a.value}</strong>, upper bound{" "}
            <strong className="mono">{s.phase_a.bound}</strong>
          </span>
          <span className={styles.phaseStatus}>
            {s.phase_a.status} · {seconds(s.phase_a.seconds)}
          </span>
        </li>
        <li>
          <span className={styles.phaseTag}>Phase B · SO2</span>
          <span>
            Holding {s.phase_a.value} trips fixed, minimize total lateness:{" "}
            <strong className="mono">{duration(s.phase_b.value ?? 0)}</strong>
          </span>
          <span className={styles.phaseStatus}>
            {s.phase_b.status} · {seconds(s.phase_b.seconds)}
          </span>
        </li>
      </ol>
      <p className={styles.blockNote}>
        The objective value equals its proven bound, so no legal schedule places more trips. Each phase must prove
        optimality within a {s.guard_seconds_per_phase} s guard, or the engine returns nothing. It runs on{" "}
        {s.workers} worker with seed {s.seed}, so the same input gives the same answer.
      </p>
      <dl className={styles.modelGrid}>
        <div>
          <dt>Trip × vehicle pairs</dt>
          <dd className="mono">{m.candidate_pairs}</dd>
        </div>
        <div>
          <dt>Pass HC1–5, HC13</dt>
          <dd className="mono">{m.eligible_pairs}</dd>
        </div>
        <div>
          <dt>Sequence arcs kept</dt>
          <dd className="mono">
            {m.between_arcs_kept}
            <span className={styles.muted}>/{m.between_arcs_considered}</span>
          </dd>
        </div>
        <div>
          <dt>CP-SAT model</dt>
          <dd className="mono">
            {m.cp_variables} vars · {m.cp_constraints} cons
          </dd>
        </div>
        <div>
          <dt>Profile</dt>
          <dd className="mono">
            {profileLabel(s.profile)}
            <span className={styles.muted}> · ratio {s.mutual_pair_ratio.toFixed(3)}</span>
          </dd>
        </div>
        <div>
          <dt>Full pipeline</dt>
          <dd className="mono">{seconds(s.pipeline_seconds)}</dd>
        </div>
      </dl>
    </section>
  );
}

export function Overview({ view, onSelect }: Props) {
  const p = view.proposal;
  return (
    <div className={styles.detail}>
      <p className={styles.hint}>Select a vehicle lane, a route or a stop to inspect it. Drag the clock above the lanes to move the planned vehicle positions.</p>

      {view.unscheduled.length ? (
        <section className={styles.block}>
          <h4 className={styles.blockTitle}>Not scheduled ({view.unscheduled.length})</h4>
          <ul className={styles.unscheduledList}>
            {view.unscheduled.map((t) => {
              const codes = [...new Set(t.reasons.map((r) => r.code))];
              return (
                <li key={t.id}>
                  <button onClick={() => onSelect({ vehicle: null, trip: t.id })}>
                    <span className={styles.tripIdSmall}>{t.id}</span>
                    <span className={styles.unscheduledWhy}>{codes.map((c) => REASON_SHORT[c] ?? c).join(" · ")}</span>
                    <span className={`${styles.muted} mono`}>{windowLabel(t.request.pickup_window)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      <SolveSummary proposal={p} />

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Reproducible record</h4>
        <dl className={styles.kvList}>
          <div className={styles.kv}>
            <dt>Input</dt>
            <dd className="mono" title={p.input_fingerprint}>
              {shortHash(p.input_fingerprint)}
            </dd>
          </div>
          <div className={styles.kv}>
            <dt>Proposal</dt>
            <dd className="mono" title={p.proposal_fingerprint}>
              {shortHash(p.proposal_fingerprint)}
            </dd>
          </div>
          <div className={styles.kv}>
            <dt>Travel times</dt>
            <dd className="mono">
              {p.travel.provider_name} · {p.travel.routing_mode}
            </dd>
          </div>
        </dl>
        <p className={styles.blockNote}>
          SHA-256 fingerprints of the exact input and output. Solving the same input again reproduces them; the site
          build asserts it.
        </p>
      </section>
    </div>
  );
}
