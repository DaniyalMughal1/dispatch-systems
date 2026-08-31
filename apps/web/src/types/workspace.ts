import type { ApprovalResponseDTO } from "@/lib/api/approval";
import type { CsvImportResponseDTO } from "@/lib/api/imports";
import type { ManualOverrideResponseDTO } from "@/lib/api/overrides";
import type {
  ProposalComparisonResponseDTO,
  ScheduleProposalResponseDTO,
  SchedulingRequestDTO,
} from "@/lib/api/schedules";

export type RequestStatus = "idle" | "loading" | "success" | "error";

export interface ApiErrorInfo {
  code: string;
  message: string;
  correlationId: string;
  details: Record<string, unknown> | null;
}

/** In-memory only -- no localStorage/sessionStorage mirror of any kind
 * (docs/specs/frontend.md section 17, Q7). Lost on refresh by design. */
export interface WorkspaceState {
  importResult: CsvImportResponseDTO | null;
  currentSchedulingRequest: SchedulingRequestDTO | null;

  proposals: ScheduleProposalResponseDTO[];
  inspectedProposalId: string | null;

  baselineProposalId: string | null;
  candidateProposalId: string | null;
  comparison: ProposalComparisonResponseDTO | null;

  /** Result of the most recent manual override submission (docs/specs/manual-overrides.md's
   * frontend UX decision) -- change_facts render alongside the automatically-triggered
   * comparison. In-memory only, like the rest of this workspace's state. */
  lastOverrideResult: ManualOverrideResponseDTO | null;

  /** Every proposal this session has approved, keyed by proposal_id (docs/specs/
   * approval-workflow.md section 13). Approval never replaces a proposal's kind badge -- a
   * simulated-and-approved proposal renders both "Approved" and "Simulation — not executed." */
  approvals: Record<string, ApprovalResponseDTO>;

  requestStatus: {
    import: RequestStatus;
    generate: RequestStatus;
    simulate: RequestStatus;
    compare: RequestStatus;
    override: RequestStatus;
    approve: RequestStatus;
    export: RequestStatus;
  };
  lastError: ApiErrorInfo | null;
}

export const INITIAL_WORKSPACE_STATE: WorkspaceState = {
  importResult: null,
  currentSchedulingRequest: null,
  proposals: [],
  inspectedProposalId: null,
  baselineProposalId: null,
  candidateProposalId: null,
  comparison: null,
  lastOverrideResult: null,
  approvals: {},
  requestStatus: {
    import: "idle",
    generate: "idle",
    simulate: "idle",
    compare: "idle",
    override: "idle",
    approve: "idle",
    export: "idle",
  },
  lastError: null,
};
