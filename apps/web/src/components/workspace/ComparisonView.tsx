"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import {
  ASSIGNMENT_CHANGE_LABELS,
  EXCEPTION_CHANGE_LABELS,
  comparabilityReasonLabel,
} from "@/lib/labels/comparabilityReasons";
import type { ProposalComparisonResponseDTO } from "@/lib/api/schedules";

const METRIC_ROWS: { key: keyof ProposalComparisonResponseDTO["metrics"]["baseline"]; label: string }[] = [
  { key: "scheduled_count", label: "Scheduled trips" },
  { key: "unscheduled_count", label: "Unscheduled trips" },
  { key: "coverage_percent", label: "Coverage %" },
  { key: "total_appointment_lateness_seconds", label: "Total lateness (s)" },
  { key: "max_appointment_lateness_seconds", label: "Max lateness (s)" },
  { key: "late_trip_count", label: "Late trips" },
  { key: "vehicles_used_count", label: "Vehicles used" },
  { key: "drivers_used_count", label: "Drivers used" },
];

function trendGlyph(delta: number | null): string {
  if (delta === null || delta === 0) return "=";
  return delta > 0 ? "↑" : "↓";
}

/** Renders ProposalComparisonResponseDTO verbatim -- never re-derived, never a frontend
 * tie-breaker, never "better"/"worse" language beyond the backend's own preference field
 * (docs/specs/frontend.md section 12). */
export function ComparisonView({ comparison }: { comparison: ProposalComparisonResponseDTO }) {
  const [showUnchanged, setShowUnchanged] = useState(false);
  const { compatibility, metrics, preference, assignment_changes, exception_changes } = comparison;

  const visibleAssignmentChanges = showUnchanged
    ? assignment_changes
    : assignment_changes.filter((change) => !change.codes.every((code) => code === "unchanged"));

  return (
    <div className="flex flex-col gap-4">
      {!compatibility.comparable_for_objective_preference ? (
        <Alert tone="warning" title="Not directly comparable">
          <p>These two proposals are not objectively comparable:</p>
          <ul className="mt-1 list-disc pl-4">
            {compatibility.reasons.map((reason) => (
              <li key={reason}>{comparabilityReasonLabel(reason)}</li>
            ))}
          </ul>
          <p className="mt-1">Factual metric deltas are still shown below.</p>
        </Alert>
      ) : (
        <Alert tone="success" title="Objective preference">
          {preference.preference === "objective_tie"
            ? "The two proposals tie on the approved scheduling objectives."
            : `${preference.preference === "candidate_preferred" ? "The candidate" : "The baseline"} is preferred (decided by ${preference.decided_by ?? "—"}).`}
        </Alert>
      )}

      <Table caption="Metric deltas between baseline and candidate">
        <Thead>
          <Tr>
            <Th>Metric</Th>
            <Th>Baseline</Th>
            <Th>Candidate</Th>
            <Th>Delta</Th>
          </Tr>
        </Thead>
        <Tbody>
          {METRIC_ROWS.map(({ key, label }) => {
            const deltaKey = `${key}_delta` as keyof typeof metrics;
            const delta = metrics[deltaKey] as number | null;
            return (
              <Tr key={key}>
                <Td>{label}</Td>
                <Td>{metrics.baseline[key] ?? "—"}</Td>
                <Td>{metrics.candidate[key] ?? "—"}</Td>
                <Td>
                  <span aria-hidden="true">{trendGlyph(delta)}</span> {delta ?? "—"}
                </Td>
              </Tr>
            );
          })}
        </Tbody>
      </Table>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-ink-900">Assignment changes</h3>
          <label className="flex items-center gap-1.5 text-xs text-ink-500">
            <input type="checkbox" checked={showUnchanged} onChange={(e) => setShowUnchanged(e.target.checked)} />
            Show unchanged trips
          </label>
        </div>
        <Table caption="Assignment changes between baseline and candidate">
          <Thead>
            <Tr>
              <Th>Trip</Th>
              <Th>Change</Th>
            </Tr>
          </Thead>
          <Tbody>
            {visibleAssignmentChanges.map((change) => (
              <Tr key={change.trip_id}>
                <Td className="font-mono text-xs">{change.trip_id}</Td>
                <Td>{change.codes.map((code) => ASSIGNMENT_CHANGE_LABELS[code] ?? code).join(", ")}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>

      {exception_changes.length > 0 ? (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-ink-900">Exception changes</h3>
          <Table caption="Exception changes between baseline and candidate">
            <Thead>
              <Tr>
                <Th>Trip</Th>
                <Th>Change</Th>
              </Tr>
            </Thead>
            <Tbody>
              {exception_changes.map((change) => (
                <Tr key={change.trip_id}>
                  <Td className="font-mono text-xs">{change.trip_id}</Td>
                  <Td>{EXCEPTION_CHANGE_LABELS[change.code] ?? change.code}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </div>
      ) : null}
    </div>
  );
}
