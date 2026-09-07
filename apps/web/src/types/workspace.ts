import type { ApprovalResponseDTO } from "@/lib/api/approval";
import type { CsvImportResponseDTO } from "@/lib/api/imports";
import type { ManualOverrideResponseDTO } from "@/lib/api/overrides";
import type { ProposalDetailResponseDTO, ProposalSummaryDTO } from "@/lib/api/proposals";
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
 * (docs/specs/frontend.md section 17, Q7). Lost on refresh by design; a persisted proposal is
 * recovered after refresh by re-fetching it from the backend by the `?proposal=` id in the URL
 * (docs/specs/proposal-history.md section 12), never from browser storage. */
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
   * approval-workflow.md section 13), plus the persisted approval of any reopened proposal.
   * Approval never replaces a proposal's kind badge -- a simulated-and-approved proposal renders
   * both "Approved" and "Simulation — not executed." */
  approvals: Record<string, ApprovalResponseDTO>;

  /** Bounded, newest-first summaries from GET /v1/schedules (docs/specs/proposal-history.md
   * section 7.2). `null` until the first load completes. Persisted facts only. */
  history: ProposalSummaryDTO[] | null;
  historyTruncated: boolean;
  historyError: ApiErrorInfo | null;

  /** The full persisted record of every proposal reopened this session, keyed by proposal_id
   * (GET /v1/schedules/{proposal_id}). The `proposals` entry for a reopened proposal is the
   * exact projection of this record -- never regenerated, resimulated, or inferred. */
  proposalDetails: Record<string, ProposalDetailResponseDTO>;
  /** The proposal id most recently asked to reopen, so a failed reopen (unknown id, bad link)
   * can be reported without touching the rest of the workspace. */
  reopenTargetId: string | null;
  reopenError: ApiErrorInfo | null;

  requestStatus: {
    import: RequestStatus;
    generate: RequestStatus;
    simulate: RequestStatus;
    compare: RequestStatus;
    override: RequestStatus;
    approve: RequestStatus;
    export: RequestStatus;
    history: RequestStatus;
    reopen: RequestStatus;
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
  history: null,
  historyTruncated: false,
  historyError: null,
  proposalDetails: {},
  reopenTargetId: null,
  reopenError: null,
  requestStatus: {
    import: "idle",
    generate: "idle",
    simulate: "idle",
    compare: "idle",
    override: "idle",
    approve: "idle",
    export: "idle",
    history: "idle",
    reopen: "idle",
  },
  lastError: null,
};
