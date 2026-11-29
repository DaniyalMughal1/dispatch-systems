"use client";

import { useMemo, useState } from "react";

import type { EnvelopePayload, EnvelopeRun } from "@/lib/contract";
import { repoBlob } from "@/lib/config";

import styles from "./Envelope.module.css";

const FAMILY_ORDER = ["spread", "sample", "cordeau", "dense", "manhattan"] as const;
const W = 640;
const H = 360;
const M = { left: 54, right: 16, top: 18, bottom: 40 };
const Y_MAX = 0.6;
const X_MAX = 100;
const THRESHOLD = 0.09;

const x = (trips: number) => M.left + (trips / X_MAX) * (W - M.left - M.right);
// Square-root scale: most spread-out days sit near zero density.
const y = (ratio: number) => H - M.bottom - (Math.sqrt(Math.max(0, ratio)) / Math.sqrt(Y_MAX)) * (H - M.top - M.bottom);

function Mark({ family, cx, cy, size, className }: { family: string; cx: number; cy: number; size: number; className: string }) {
  const s = size;
  switch (family) {
    case "sample":
      return <path className={className} d={`M${cx} ${cy - s} L${cx + s} ${cy} L${cx} ${cy + s} L${cx - s} ${cy} Z`} />;
    case "cordeau":
      return <rect className={className} x={cx - s * 0.82} y={cy - s * 0.82} width={s * 1.64} height={s * 1.64} />;
    case "dense":
      return <path className={className} d={`M${cx} ${cy - s} L${cx + s} ${cy + s * 0.85} L${cx - s} ${cy + s * 0.85} Z`} />;
    case "manhattan":
      return <path className={className} d={`M${cx} ${cy + s} L${cx + s} ${cy - s * 0.85} L${cx - s} ${cy - s * 0.85} Z`} />;
    default:
      return <circle className={className} cx={cx} cy={cy} r={s * 0.9} />;
  }
}

function provenUnder(run: EnvelopeRun, selector: boolean): boolean {
  if (selector || !run.before_selector) return run.proven_optimal;
  return run.before_selector.startsWith("proven");
}

export function Envelope({ payload }: { payload: EnvelopePayload }) {
  const [selected, setSelected] = useState<string>("cordeau-a8-96");
  const [hovered, setHovered] = useState<string | null>(null);
  const [selector, setSelector] = useState(true);
  const [families, setFamilies] = useState<Set<string>>(() => new Set(FAMILY_ORDER));
  const runs = payload.runs.filter((r) => families.has(r.family));
  const focus = payload.runs.find((r) => r.run_id === (hovered ?? selected))!;
  const verification = payload.verification?.runs.find((v) => v.run_id === focus.run_id);
  const byTime = useMemo(
    () => [...payload.runs].sort((a, b) => (a.seconds ?? 999) - (b.seconds ?? 999) || a.trips - b.trips),
    [payload.runs],
  );
  const ticksY = [0, 0.01, 0.05, 0.1, 0.2, 0.4, 0.6];
  const ticksX = [0, 20, 40, 60, 80, 100];
  const verifyA = payload.verification?.runs.find((v) => v.run_id === "cordeau-a8-96");
  const verifyD = payload.verification?.runs.find((v) => v.run_id === "dense-40");

  return (
    <div className={styles.frame}>
      <div className={styles.findings}>
        <div className={styles.finding}>
          <span className={styles.findingValue}>96</span>
          <div>
            <p className={styles.findingTitle}>full-day requests, proven optimal</p>
            <p className={styles.findingText}>
              Cordeau a8-96: 96 requests on 8 vehicles with day-long windows. Each phase proved its optimum inside its own 30 s guard
              {verifyA ? ` (re-run ${payload.verification!.verified_at}: phase A ${verifyA.phase_a.seconds} s, phase B ${verifyA.phase_b.seconds} s)` : ""}.
            </p>
          </div>
        </div>
        <div className={styles.finding}>
          <span className={`${styles.findingValue} ${styles.findingBad}`}>40</span>
          <div>
            <p className={styles.findingTitle}>requests in one 15-minute window, not proven</p>
            <p className={styles.findingText}>
              Synthetic and Manhattan 40/8: the solver holds a 20-trip plan at the guard but cannot rule out more
              {verifyD ? ` (re-run ${payload.verification!.verified_at}: found ${verifyD.phase_a.objective}, bound ${verifyD.phase_a.bound} after ${verifyD.phase_a.seconds} s)` : ""}. The engine returns no schedule
              rather than an unproven one.
            </p>
          </div>
        </div>
      </div>

      <div className={styles.controls}>
        <div className={styles.filters} role="group" aria-label="Benchmark families">
          {FAMILY_ORDER.map((f) => {
            const on = families.has(f);
            return (
              <button
                key={f}
                aria-pressed={on}
                className={on ? styles.filterOn : styles.filter}
                onClick={() =>
                  setFamilies((cur) => {
                    const next = new Set(cur);
                    if (next.has(f) && next.size > 1) next.delete(f);
                    else next.add(f);
                    return next;
                  })
                }
              >
                <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                  <Mark family={f} cx={6} cy={6} size={4.5} className={styles.legendMark ?? ""} />
                </svg>
                {payload.families[f]?.label}
              </button>
            );
          })}
        </div>
        <div className={styles.segmented} role="group" aria-label="Solver configuration">
          <button aria-pressed={!selector} onClick={() => setSelector(false)}>
            Before profile selector
          </button>
          <button aria-pressed={selector} onClick={() => setSelector(true)}>
            Shipped selector
          </button>
        </div>
      </div>

      <div className={styles.grid}>
        <figure className={styles.chartBox}>
          <figcaption className={styles.chartTitle}>Demand density against size</figcaption>
          <svg viewBox={`0 0 ${W} ${H}`} className={styles.chart} role="img" aria-label="Scatter of recorded runs: trips on the x axis, demand density on a square-root y axis; filled marks were proven optimal, open marks were not proven within the guard">
            {ticksY.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className={styles.gridLine} />
                <text x={M.left - 8} y={y(t) + 3.5} textAnchor="end" className={styles.tick}>
                  {t}
                </text>
              </g>
            ))}
            {ticksX.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={M.top} y2={H - M.bottom} className={styles.gridLine} />
                <text x={x(t)} y={H - M.bottom + 16} textAnchor="middle" className={styles.tick}>
                  {t}
                </text>
              </g>
            ))}
            <text x={(M.left + W - M.right) / 2} y={H - 6} textAnchor="middle" className={styles.axisLabel}>
              Trips in the day
            </text>
            <text transform={`translate(14 ${(M.top + H - M.bottom) / 2}) rotate(-90)`} textAnchor="middle" className={styles.axisLabel}>
              Demand density (√ scale)
            </text>
            <line x1={M.left} x2={W - M.right} y1={y(THRESHOLD)} y2={y(THRESHOLD)} className={selector ? styles.threshold : styles.thresholdOff} />
            <text x={W - M.right} y={y(THRESHOLD) - 6} textAnchor="end" className={selector ? styles.thresholdLabel : styles.tick}>
              {selector ? "0.09 · dense-exact profile above, standard below" : "one profile for every day (before the selector)"}
            </text>
            {runs.map((run) => {
              const proven = provenUnder(run, selector);
              const active = run.run_id === (hovered ?? selected);
              const ratio = run.mutual_pair_ratio;
              if (ratio === null) return null;
              return (
                <g
                  key={run.run_id}
                  className={styles.point}
                  onMouseEnter={() => setHovered(run.run_id)}
                  onMouseLeave={() => setHovered(null)}
                  onClick={() => setSelected(run.run_id)}
                  role="button"
                  tabIndex={0}
                  aria-label={`${run.label}: ${proven ? "proven optimal" : "not proven within the guard"}`}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") setSelected(run.run_id);
                  }}
                  onFocus={() => setHovered(run.run_id)}
                  onBlur={() => setHovered(null)}
                >
                  <circle cx={x(run.trips)} cy={y(ratio)} r={14} fill="transparent" />
                  {active ? <circle cx={x(run.trips)} cy={y(ratio)} r={11} className={styles.focusRing} /> : null}
                  <Mark family={run.family} cx={x(run.trips)} cy={y(ratio)} size={5.5} className={(proven ? styles.proven : styles.unproven) ?? ""} />
                </g>
              );
            })}
          </svg>
          <p className={styles.chartNote}>
            Density is the share of trip pairs on one vehicle that could be served in either order (the engine&apos;s
            mutual-pair ratio). Dense 24/6 has no recorded ratio and appears only in the timing chart.
          </p>
        </figure>

        <figure className={styles.chartBox}>
          <figcaption className={styles.chartTitle}>Solve time, all phases</figcaption>
          <div className={styles.bars} role="list">
            {byTime.map((run) => {
              const proven = provenUnder(run, selector);
              const value = selector ? run.seconds : null;
              const active = run.run_id === (hovered ?? selected);
              const width = proven && value !== null ? Math.min(100, (value / 32) * 100) : 100;
              return (
                <button
                  key={run.run_id}
                  role="listitem"
                  className={active ? styles.barRowActive : styles.barRow}
                  onMouseEnter={() => setHovered(run.run_id)}
                  onMouseLeave={() => setHovered(null)}
                  onClick={() => setSelected(run.run_id)}
                  hidden={!families.has(run.family)}
                >
                  <span className={styles.barLabel}>{run.label}</span>
                  <span className={styles.barTrack}>
                    <span className={proven ? styles.barFill : styles.barGuard} style={{ width: `${width}%` }} />
                    <span className={styles.guardLine} style={{ left: `${(30 / 32) * 100}%` }} />
                  </span>
                  <span className={styles.barValue}>
                    {proven ? (value !== null ? `${value} s` : "proven") : "guard"}
                  </span>
                </button>
              );
            })}
          </div>
          <p className={styles.chartNote}>
            Build plus phase A plus phase B. The 30 s guard (line) applies to each phase separately, which is why a8-96 can total
            31.3 s and still be proven. {selector ? "" : "Before-selector timings are not shown; the toggle changes proof status only."}
          </p>
        </figure>

        <aside className={styles.detail} aria-live="polite">
          <p className={styles.detailFamily}>{payload.families[focus.family]?.label}</p>
          <h3 className={styles.detailTitle}>{focus.label}</h3>
          <p className={provenUnder(focus, selector) ? styles.statusOk : styles.statusBad}>
            {provenUnder(focus, selector) ? "Proven optimal" : "Not proven within the 30 s guard · no schedule returned"}
          </p>
          <dl className={styles.kv}>
            <div>
              <dt>Trips / vehicles</dt>
              <dd>
                {focus.trips} / {focus.pairings}
              </dd>
            </div>
            <div>
              <dt>Density</dt>
              <dd>{focus.mutual_pair_ratio === null ? "not recorded" : focus.mutual_pair_ratio.toFixed(3)}</dd>
            </div>
            <div>
              <dt>Profile</dt>
              <dd>{focus.profile === "DENSE_EXACT" ? "Dense exact" : "Standard exact"}</dd>
            </div>
            <div>
              <dt>{focus.proven_optimal ? "Scheduled" : "Best found / bound"}</dt>
              <dd>
                {focus.proven_optimal ? `${focus.scheduled} of ${focus.trips}` : `${focus.scheduled} / ${focus.bound}`}
              </dd>
            </div>
            <div>
              <dt>Time</dt>
              <dd>{focus.seconds !== null ? `${focus.seconds} s` : "30 s guard reached"}</dd>
            </div>
            {focus.before_selector ? (
              <div>
                <dt>Before selector</dt>
                <dd>{focus.before_selector}</dd>
              </div>
            ) : null}
          </dl>
          <p className={styles.detailText}>{payload.families[focus.family]?.detail}</p>
          {verification ? (
            <p className={styles.verified}>
              Re-run {payload.verification!.verified_at} on {payload.verification!.machine}: {verification.outcome}; phase A{" "}
              {verification.phase_a.status} {verification.phase_a.objective}/{verification.phase_a.bound} in {verification.phase_a.seconds} s
              {verification.phase_b.status ? `, phase B ${verification.phase_b.status} in ${verification.phase_b.seconds} s` : ""}.
            </p>
          ) : null}
          <p className={styles.source}>
            Source: <a href={repoBlob("docs/STRESS_TEST_MATRIX.md")} target="_blank" rel="noreferrer">STRESS_TEST_MATRIX.md</a> §11.10 and
            §11.6, recorded {payload.recorded.split(",")[0]}, single worker, fixed seed, one development machine.
          </p>
        </aside>
      </div>

      <div className={styles.why}>
        <h3 className={styles.whyTitle}>Why concentrated demand is harder than more demand</h3>
        <div className={styles.whyGrid}>
          <p>
            The engine builds one circuit per vehicle over the trips it could serve, with a timed arc between every ordered
            pair. When pickup windows are spread through the day, they impose a near-total order: most arcs are impossible in
            one direction, pruning removes them, and the search space stays small.
          </p>
          <p>
            When every pickup falls inside the same 15 minutes, almost every pair fits in either order, so a vehicle has close
            to <em>n!</em> plausible sequences. The relaxation cannot tighten the upper bound on how many trips fit. Before the
            profile selector, Manhattan 16/4, a 1,060-variable model, stalled at found 11, bound 18, while Cordeau a6-60 closed
            with 20,622 variables. Size alone does not predict difficulty.
          </p>
          <p>
            The shipped fix is structural, not a longer timeout. When the share of either-order pairs reaches 0.09, the solver
            switches to a full LP relaxation with cuts, which closed Manhattan 16/4 and 20/4 and dense 25/5. It is chosen from the
            problem&apos;s shape alone, so it stays deterministic. Past 40 trips in one window, no exact single-worker
            configuration measured here proves optimality in 30 s.
          </p>
        </div>
      </div>
    </div>
  );
}
