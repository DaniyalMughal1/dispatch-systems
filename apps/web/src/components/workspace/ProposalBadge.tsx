import { Badge } from "@/components/ui/Badge";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";

/** Renders alongside, never replacing, ProposalBadge -- approval is a separate fact layered on
 * top of a proposal's kind (docs/specs/approval-workflow.md section 7). A simulated-and-approved
 * proposal shows both "Simulation — not executed" and "Approved" at once. Approval != execution,
 * so this never says "Executed"/"Dispatched"/"Live"/"Sent". */
export function ApprovedBadge() {
  return <Badge tone="ok">Approved</Badge>;
}

/** Truthful labels only -- never "Approved"/"Live"/"Dispatched"/"Executed", since those
 * workflows do not exist (docs/specs/frontend.md, "Proposal model in UI"). */
export function ProposalBadge({ proposal }: { proposal: ScheduleProposalResponseDTO }) {
  if (proposal.kind === "generated") {
    return <Badge tone="accent">Generated</Badge>;
  }
  return (
    <span className="inline-flex flex-col items-start gap-0.5">
      <Badge tone="accentOutline">Simulation</Badge>
      <span className="text-xs text-ink-500">Not executed — for comparison only</span>
    </span>
  );
}

export function ProposalIdentity({ proposal }: { proposal: ScheduleProposalResponseDTO }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-ink-500 sm:grid-cols-4">
      <div>
        <dt className="font-medium text-ink-700">Proposal ID</dt>
        <dd className="font-mono">{proposal.proposal_id.slice(0, 8)}…</dd>
      </div>
      <div>
        <dt className="font-medium text-ink-700">Version</dt>
        <dd>{proposal.proposal_version}</dd>
      </div>
      <div>
        <dt className="font-medium text-ink-700">Generated at</dt>
        <dd>{new Date(proposal.metadata.generated_at).toLocaleString()}</dd>
      </div>
      <div>
        <dt className="font-medium text-ink-700">Proposal fingerprint</dt>
        <dd className="font-mono">{proposal.metadata.proposal_fingerprint.slice(0, 12)}…</dd>
      </div>
    </dl>
  );
}
