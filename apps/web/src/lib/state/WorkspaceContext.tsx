"use client";

import { createContext, useReducer, type Dispatch, type ReactNode } from "react";

import { INITIAL_WORKSPACE_STATE, type ApiErrorInfo, type RequestStatus, type WorkspaceState } from "@/types/workspace";
import type { ApprovalResponseDTO } from "@/lib/api/approval";
import type { CsvImportResponseDTO } from "@/lib/api/imports";
import type { ManualOverrideResponseDTO } from "@/lib/api/overrides";
import type { ProposalComparisonResponseDTO, ScheduleProposalResponseDTO } from "@/lib/api/schedules";

export type WorkspaceAction =
  | { type: "IMPORT_START" }
  | { type: "IMPORT_SUCCESS"; result: CsvImportResponseDTO }
  | { type: "IMPORT_ERROR"; error: ApiErrorInfo }
  | { type: "GENERATE_START" }
  | { type: "GENERATE_SUCCESS"; proposal: ScheduleProposalResponseDTO }
  | { type: "GENERATE_ERROR"; error: ApiErrorInfo }
  | { type: "SIMULATE_START" }
  | { type: "SIMULATE_SUCCESS"; proposal: ScheduleProposalResponseDTO }
  | { type: "SIMULATE_ERROR"; error: ApiErrorInfo }
  | { type: "COMPARE_START" }
  | { type: "COMPARE_SUCCESS"; comparison: ProposalComparisonResponseDTO }
  | { type: "COMPARE_ERROR"; error: ApiErrorInfo }
  | { type: "OVERRIDE_START" }
  | { type: "OVERRIDE_SUCCESS"; result: ManualOverrideResponseDTO }
  | { type: "OVERRIDE_ERROR"; error: ApiErrorInfo }
  | { type: "APPROVE_START" }
  | { type: "APPROVE_SUCCESS"; approval: ApprovalResponseDTO }
  | { type: "APPROVE_ERROR"; error: ApiErrorInfo }
  | { type: "EXPORT_START" }
  | { type: "EXPORT_SUCCESS" }
  | { type: "EXPORT_ERROR"; error: ApiErrorInfo }
  | { type: "SELECT_INSPECTED"; proposalId: string }
  | { type: "SELECT_BASELINE"; proposalId: string | null }
  | { type: "SELECT_CANDIDATE"; proposalId: string | null };

function setStatus(
  state: WorkspaceState,
  key: keyof WorkspaceState["requestStatus"],
  status: RequestStatus,
): WorkspaceState {
  return { ...state, requestStatus: { ...state.requestStatus, [key]: status } };
}

export function workspaceReducer(state: WorkspaceState, action: WorkspaceAction): WorkspaceState {
  switch (action.type) {
    case "IMPORT_START":
      return setStatus(state, "import", "loading");
    case "IMPORT_SUCCESS":
      return {
        ...setStatus(state, "import", "success"),
        importResult: action.result,
        currentSchedulingRequest: action.result.success ? action.result.scheduling_request : null,
      };
    case "IMPORT_ERROR":
      return { ...setStatus(state, "import", "error"), lastError: action.error };

    case "GENERATE_START":
      return setStatus(state, "generate", "loading");
    case "GENERATE_SUCCESS":
      return {
        ...setStatus(state, "generate", "success"),
        proposals: [...state.proposals, action.proposal],
        inspectedProposalId: action.proposal.proposal_id,
      };
    case "GENERATE_ERROR":
      return { ...setStatus(state, "generate", "error"), lastError: action.error };

    case "SIMULATE_START":
      return setStatus(state, "simulate", "loading");
    case "SIMULATE_SUCCESS":
      return {
        ...setStatus(state, "simulate", "success"),
        proposals: [...state.proposals, action.proposal],
        inspectedProposalId: action.proposal.proposal_id,
      };
    case "SIMULATE_ERROR":
      return { ...setStatus(state, "simulate", "error"), lastError: action.error };

    case "COMPARE_START":
      return setStatus(state, "compare", "loading");
    case "COMPARE_SUCCESS":
      return { ...setStatus(state, "compare", "success"), comparison: action.comparison };
    case "COMPARE_ERROR":
      return { ...setStatus(state, "compare", "error"), lastError: action.error };

    case "OVERRIDE_START":
      return setStatus(state, "override", "loading");
    case "OVERRIDE_SUCCESS":
      return {
        ...setStatus(state, "override", "success"),
        proposals: [...state.proposals, action.result.simulation_proposal],
        inspectedProposalId: action.result.simulation_proposal.proposal_id,
        baselineProposalId: action.result.baseline_proposal_id,
        candidateProposalId: action.result.simulation_proposal.proposal_id,
        lastOverrideResult: action.result,
      };
    case "OVERRIDE_ERROR":
      return { ...setStatus(state, "override", "error"), lastError: action.error };

    case "APPROVE_START":
      return setStatus(state, "approve", "loading");
    case "APPROVE_SUCCESS":
      return {
        ...setStatus(state, "approve", "success"),
        approvals: { ...state.approvals, [action.approval.proposal_id]: action.approval },
      };
    case "APPROVE_ERROR":
      return { ...setStatus(state, "approve", "error"), lastError: action.error };

    case "EXPORT_START":
      return setStatus(state, "export", "loading");
    case "EXPORT_SUCCESS":
      return setStatus(state, "export", "success");
    case "EXPORT_ERROR":
      return { ...setStatus(state, "export", "error"), lastError: action.error };

    case "SELECT_INSPECTED":
      return { ...state, inspectedProposalId: action.proposalId };
    case "SELECT_BASELINE":
      return { ...state, baselineProposalId: action.proposalId };
    case "SELECT_CANDIDATE":
      return { ...state, candidateProposalId: action.proposalId };

    default:
      return state;
  }
}

export const WorkspaceStateContext = createContext<WorkspaceState | null>(null);
export const WorkspaceDispatchContext = createContext<Dispatch<WorkspaceAction> | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(workspaceReducer, INITIAL_WORKSPACE_STATE);
  return (
    <WorkspaceStateContext.Provider value={state}>
      <WorkspaceDispatchContext.Provider value={dispatch}>{children}</WorkspaceDispatchContext.Provider>
    </WorkspaceStateContext.Provider>
  );
}
