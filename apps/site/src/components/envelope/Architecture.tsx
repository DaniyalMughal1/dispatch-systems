import type { DayPayload } from "@/lib/contract";
import { repoBlob } from "@/lib/config";

import styles from "./Architecture.module.css";

const STAGES: { name: string; detail: string; file: string; path: string; solver?: boolean; check?: boolean }[] = [
  { name: "Typed request", detail: "Trips, vehicles, drivers, pairings and rules as frozen dataclasses", file: "models.py", path: "apps/api/src/dispatch_api/models.py" },
  { name: "IV1–IV9", detail: "Input validation; malformed or ambiguous input is rejected", file: "validation.py", path: "apps/api/src/dispatch_api/validation.py" },
  { name: "HC1–HC5, HC13", detail: "Static filters run in Python before the solver sees a candidate", file: "optimizer.py", path: "apps/api/src/dispatch_api/optimizer.py" },
  { name: "Sequence arcs", detail: "A timed arc per ordered trip pair, pruned by provably safe rules R0–R4", file: "optimizer.py", path: "apps/api/src/dispatch_api/optimizer.py" },
  { name: "Phase A · SO1", detail: "CP-SAT maximizes scheduled trips and must prove it", file: "optimizer.py", path: "apps/api/src/dispatch_api/optimizer.py", solver: true },
  { name: "Phase B · SO2", detail: "With SO1 fixed, CP-SAT minimizes appointment lateness", file: "optimizer.py", path: "apps/api/src/dispatch_api/optimizer.py", solver: true },
  { name: "Route re-check", detail: "Every solved route is re-evaluated by the real HC1–HC12 functions", file: "constraints.py", path: "apps/api/src/dispatch_api/constraints.py" },
  { name: "Independent validator", detail: "Rebuilds routes itself and never imports the optimizer or OR-Tools", file: "independent_validator.py", path: "apps/api/src/dispatch_api/independent_validator.py", check: true },
  { name: "Explanations", detail: "Typed facts for every assignment and reasons for every unscheduled trip", file: "explanations.py", path: "apps/api/src/dispatch_api/explanations.py" },
  { name: "Fingerprints", detail: "SHA-256 of the exact input and proposal; same input, same answer", file: "services/fingerprint.py", path: "apps/api/src/dispatch_api/services/fingerprint.py" },
];

export function Architecture({ day }: { day: DayPayload }) {
  const p = day.provenance;
  return (
    <div className={styles.wrap}>
      <header className={styles.head}>
        <p className={styles.eyebrow}>Architecture</p>
        <h2 className={styles.h2}>A deterministic core with every result checked twice</h2>
        <p className={styles.note}>
          The same typed services back the operator workspace, the HTTP API and this site. No language model is involved in
          scheduling, validation or explanations.
        </p>
      </header>

      <div className={styles.grid}>
        <ol className={styles.pipeline}>
          {STAGES.map((s, i) => (
            <li key={s.name} className={s.solver ? styles.stageSolver : s.check ? styles.stageCheck : styles.stage}>
              <span className={styles.index}>{String(i + 1).padStart(2, "0")}</span>
              <div>
                <p className={styles.stageName}>{s.name}</p>
                <p className={styles.stageDetail}>{s.detail}</p>
              </div>
              <a className={styles.file} href={repoBlob(s.path)} target="_blank" rel="noreferrer">
                {s.file}
              </a>
            </li>
          ))}
        </ol>

        <div className={styles.facts}>
          <section>
            <h3>CP-SAT, used exactly</h3>
            <p>
              Two lexicographic solves: SO1 maximizes scheduled trips, then SO2 minimizes total lateness with SO1 held fixed, so
              coverage is never traded for punctuality. One worker and seed 0 keep it deterministic. Either phase must prove
              optimality inside a 30 s guard, or generation fails instead of returning a partial plan. A solver profile is chosen
              from the problem&apos;s shape, never from elapsed time.
            </p>
          </section>
          <section>
            <h3>Thirteen hard constraints, two checks</h3>
            <p>
              Seats, wheelchair positions, vehicle type, driver qualifications, pickup and drop-off windows, reachability at the
              start, between trips and at the end of the day, shifts, travel time and maximum ride time. Each is a pure function
              returning a structured violation. The optimizer transcribes them into CP-SAT. The validator re-applies them to the
              output without trusting the solver.
            </p>
          </section>
          <section>
            <h3>What-ifs are typed, simulated and compared</h3>
            <p>
              Nine override types derive a new request without mutating the original. The day is simulated again with no side
              effects, and the engine&apos;s comparison reports coverage, lateness and per-trip changes. It declares no winner
              when the inputs differ. Proposals are fingerprinted and replayable from their stored travel legs.
            </p>
          </section>
          <section>
            <h3>How this site runs</h3>
            <p>
              Every plan here was produced by <a href={repoBlob("apps/api/demo_site/build.py")} target="_blank" rel="noreferrer">demo_site/build.py</a>{" "}
              calling the real services on {p.machine} ({p.generated_at.slice(0, 10)}, commit{" "}
              <span className="mono">{p.engine_commit}</span>). Travel times and road geometry come from a self-hosted OSRM router
              over an OpenStreetMap extract, recorded once into a matrix. The challenge&apos;s validator is the repository&apos;s
              Python code, run in your browser with Pyodide.
            </p>
          </section>
          <section className={styles.limits}>
            <h3>Not built, on purpose or not yet</h3>
            <ul>
              <li>No shared rides: each trip uses its vehicle exclusively from pickup to drop-off.</li>
              <li>Driver–vehicle pairings are fixed. Mileage and plan stability are not objectives.</li>
              <li>No live tracking: vehicle positions on the map are planned positions from the proposal.</li>
              <li>No dispatching, notifications or write-back. Approval and export exist in the operator workspace.</li>
              <li>Synthetic data only; no operator has run it on a real day yet.</li>
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
