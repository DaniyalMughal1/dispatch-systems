import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";

/** Only rendered once more than one held proposal exists (docs/specs/frontend.md section 5). */
export function ProposalTabs({
  proposals,
  inspectedProposalId,
  onSelect,
}: {
  proposals: ScheduleProposalResponseDTO[];
  inspectedProposalId: string;
  onSelect: (proposalId: string) => void;
}) {
  return (
    <Tabs value={inspectedProposalId} onValueChange={onSelect}>
      <TabsList>
        {proposals.map((proposal, index) => (
          <TabsTrigger key={proposal.proposal_id} value={proposal.proposal_id}>
            {proposal.kind === "generated" ? "Generated" : `Simulation ${index}`}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  );
}
