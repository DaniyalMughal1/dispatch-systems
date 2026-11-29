import type { Provenance } from "@/lib/contract";
import { REPO_URL, repoBlob } from "@/lib/config";

import styles from "./Site.module.css";

export function SiteFooter({ provenance, liveConfigured }: { provenance: Provenance; liveConfigured: boolean }) {
  return (
    <footer className={styles.footer}>
      <div>
        <h3>Data</h3>
        <p>
          Every rider, trip, appointment, driver and vehicle is synthetic. No real patient data or private address is
          used. Stops are points on public roads.
        </p>
        <p>
          Travel times and route geometry: {provenance.travel.router}, {provenance.travel.osm_extract}.{" "}
          {provenance.travel.osm_license}.
        </p>
      </div>
      <div>
        <h3>Engine</h3>
        <p>
          Results recorded {provenance.generated_at.slice(0, 10)} at commit <span className="mono">{provenance.engine_commit}</span>{" "}
          on {provenance.machine}, Python {provenance.engine.python}, OR-Tools {provenance.engine.ortools}.
        </p>
        <p>
          {liveConfigured
            ? "Custom what-if changes are solved live by the demo API; everything else is recorded engine output."
            : "This deployment shows recorded engine output only; no live solver is configured."}
        </p>
      </div>
      <div>
        <h3>Source</h3>
        <p>
          <a href={REPO_URL} target="_blank" rel="noreferrer">
            Repository
          </a>{" "}
          ·{" "}
          <a href={repoBlob("apps/api/demo_site")} target="_blank" rel="noreferrer">
            Demo pipeline
          </a>{" "}
          ·{" "}
          <a href={repoBlob("docs/STRESS_TEST_MATRIX.md")} target="_blank" rel="noreferrer">
            Benchmarks
          </a>
        </p>
        <p>Map data © OpenStreetMap contributors · tiles by OpenFreeMap / OpenMapTiles.</p>
      </div>
    </footer>
  );
}
