"use client";

import { useState } from "react";

import type { CsvImportResponseDTO } from "@/lib/api/imports";

/** Compact provenance summary -- never a giant hash/raw object dump by default
 * (docs/specs/frontend.md "CSV provenance UX"). */
export function ImportSummary({ result }: { result: CsvImportResponseDTO }) {
  const [showFingerprint, setShowFingerprint] = useState(false);
  const provenance = result.provenance;
  if (!provenance) {
    return null;
  }

  return (
    <div className="rounded-md bg-ok-100 p-3 text-sm text-ok-700">
      <p className="font-semibold">Import successful.</p>
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
        <div>
          <dt className="font-medium">Import ID</dt>
          <dd className="font-mono">{provenance.import_id.slice(0, 8)}…</dd>
        </div>
        <div>
          <dt className="font-medium">Files</dt>
          <dd>{Object.keys(provenance.file_hashes).length}</dd>
        </div>
        <div>
          <dt className="font-medium">Accepted rows</dt>
          <dd>{Object.values(provenance.accepted_counts).reduce((sum, n) => sum + n, 0)}</dd>
        </div>
      </dl>
      <button
        type="button"
        onClick={() => setShowFingerprint((prev) => !prev)}
        className="mt-2 text-xs underline"
        aria-expanded={showFingerprint}
      >
        {showFingerprint ? "Hide" : "Show"} bundle fingerprint
      </button>
      {showFingerprint ? (
        <p className="mt-1 break-all font-mono text-xs">{provenance.bundle_fingerprint}</p>
      ) : null}
    </div>
  );
}
