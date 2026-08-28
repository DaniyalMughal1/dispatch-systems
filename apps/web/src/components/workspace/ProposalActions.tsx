import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { RequestStatus } from "@/types/workspace";

/** Truthful action labels only: "Generate"/"Simulate" -- never "Approve"/"Dispatch"/"Execute"/
 * "Publish live", since none of those workflows exist (docs/specs/frontend.md, "Approval/
 * execution language"). */
export function ProposalActions({
  disabled,
  generateStatus,
  simulateStatus,
  onGenerate,
  onSimulate,
}: {
  disabled: boolean;
  generateStatus: RequestStatus;
  simulateStatus: RequestStatus;
  onGenerate: () => void;
  onSimulate: () => void;
}) {
  return (
    <div className="flex gap-2">
      <Button type="button" disabled={disabled || generateStatus === "loading"} onClick={onGenerate}>
        {generateStatus === "loading" ? <Spinner /> : null}
        Generate Schedule
      </Button>
      <Button
        type="button"
        variant="secondary"
        disabled={disabled || simulateStatus === "loading"}
        onClick={onSimulate}
      >
        {simulateStatus === "loading" ? <Spinner /> : null}
        Simulate Schedule
      </Button>
    </div>
  );
}
