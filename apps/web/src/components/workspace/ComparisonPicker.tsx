import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";
import type { RequestStatus } from "@/types/workspace";

function proposalLabel(proposal: ScheduleProposalResponseDTO, index: number): string {
  const kind = proposal.kind === "generated" ? "Generated" : `Simulation ${index}`;
  return `${kind} (${proposal.proposal_id.slice(0, 8)}…)`;
}

/** Comparison is only ever offered against a proposal already held this session -- never a
 * proposal id the frontend doesn't already have (docs/specs/frontend.md section 12). */
export function ComparisonPicker({
  proposals,
  baselineProposalId,
  candidateProposalId,
  compareStatus,
  onSelectBaseline,
  onSelectCandidate,
  onCompare,
}: {
  proposals: ScheduleProposalResponseDTO[];
  baselineProposalId: string | null;
  candidateProposalId: string | null;
  compareStatus: RequestStatus;
  onSelectBaseline: (id: string | null) => void;
  onSelectCandidate: (id: string | null) => void;
  onCompare: () => void;
}) {
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">Baseline</span>
        <select
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={baselineProposalId ?? ""}
          onChange={(event) => onSelectBaseline(event.target.value || null)}
        >
          <option value="">Choose a proposal…</option>
          {proposals.map((proposal, index) => (
            <option key={proposal.proposal_id} value={proposal.proposal_id}>
              {proposalLabel(proposal, index)}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">Candidate</span>
        <select
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={candidateProposalId ?? ""}
          onChange={(event) => onSelectCandidate(event.target.value || null)}
        >
          <option value="">Choose a proposal…</option>
          {proposals.map((proposal, index) => (
            <option key={proposal.proposal_id} value={proposal.proposal_id}>
              {proposalLabel(proposal, index)}
            </option>
          ))}
        </select>
      </label>
      <Button
        type="button"
        disabled={!baselineProposalId || !candidateProposalId || compareStatus === "loading"}
        onClick={onCompare}
      >
        {compareStatus === "loading" ? <Spinner /> : null}
        Compare
      </Button>
    </div>
  );
}
