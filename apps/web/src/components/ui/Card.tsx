import type { ReactNode } from "react";

export function Card({ title, children, className }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-ink-300 bg-white p-4 ${className ?? ""}`}>
      {title ? <h2 className="mb-3 text-sm font-semibold text-ink-900">{title}</h2> : null}
      {children}
    </section>
  );
}
