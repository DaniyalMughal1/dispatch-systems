import type { CsvImportResponseDTO } from "@/lib/api/imports";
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

  requestStatus: {
    import: RequestStatus;
    generate: RequestStatus;
    simulate: RequestStatus;
    compare: RequestStatus;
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
  requestStatus: { import: "idle", generate: "idle", simulate: "idle", compare: "idle" },
  lastError: null,
};
