import { REPO_URL } from "@/lib/config";

import styles from "./Site.module.css";

const NAV = [
  ["#dispatch-a-day", "Dispatch a Day"],
  ["#challenge", "You vs. CP-SAT"],
  ["#envelope", "The Envelope"],
  ["#architecture", "Architecture"],
] as const;

export function SiteHeader() {
  return (
    <header className={styles.header}>
      <div className={styles.headerInner}>
        <a href="#top" className={styles.brand} aria-label="Dispatch Systems, back to top">
          <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
            <circle cx="4" cy="4" r="2.6" fill="currentColor" />
            <circle cx="14" cy="14" r="2.6" fill="none" stroke="currentColor" strokeWidth="1.6" />
            <path d="M5.6 5.6 L12.2 12.2" stroke="currentColor" strokeWidth="1.6" strokeDasharray="2 2" />
          </svg>
          <span>Dispatch Systems</span>
        </a>
        <nav className={styles.nav} aria-label="Sections">
          {NAV.map(([href, label]) => (
            <a key={href} href={href}>
              {label}
            </a>
          ))}
        </nav>
        <a className={styles.repo} href={REPO_URL} target="_blank" rel="noreferrer">
          GitHub <span aria-hidden="true">↗</span>
        </a>
      </div>
    </header>
  );
}
