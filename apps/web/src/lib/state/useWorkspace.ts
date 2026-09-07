"use client";

import { useMutation } from "@tanstack/react-query";
import { useContext, useMemo } from "react";

import { approveProposal, type ApproveProposalRequestDTO } from "@/lib/api/approval";
import { ApiError, NetworkUnavailableError } from "@/lib/api/errors";
import { downloadExportBundle, exportSchedule, type ExportRequestDTO } from "@/lib/api/exports";
import { compareSchedules, generateSchedule, simulateSchedule } from "@/lib/api/schedules";
import { importCsvBundle, type CsvFileSelection } from "@/lib/api/imports";
import { simulateManualOverride, type ManualOverrideRequestDTO } from "@/lib/api/overrides";
import { getProposal, listProposals } from "@/lib/api/proposals";
import type { ApiErrorInfo } from "@/types/workspace";

import { WorkspaceDispatchContext, WorkspaceStateContext } from "./WorkspaceContext";

function toErrorInfo(error: unknown): ApiErrorInfo {
  if (error instanceof ApiError) {
    return { code: error.code, message: error.message, correlationId: error.correlationId, details: error.details };
  }
  if (error instanceof NetworkUnavailableError) {
    return { code: "NETWORK_UNAVAILABLE", message: error.message, correlationId: "", details: null };
  }
  return { code: "UNKNOWN", message: "An unexpected error occurred.", correlationId: "", details: null };
}

/** The one hook components use to read/mutate workspace state (docs/specs/frontend.md section
 * 5/6). Wires TanStack Query's mutation lifecycle to the WorkspaceContext reducer -- the moment a
 * mutation succeeds, its result is copied into WorkspaceState; TanStack Query's own cache is
 * never separately consulted for rendering. */
export function useWorkspace() {
  const state = useContext(WorkspaceStateContext);
  const dispatch = useContext(WorkspaceDispatchContext);
  if (state === null || dispatch === null) {
    throw new Error("useWorkspace must be used within a WorkspaceProvider");
  }

  // Read-only history (docs/specs/proposal-history.md section 12): GET /v1/schedules only.
  // Refreshed after every operation that creates or approves a proposal so the list reflects
  // persisted facts; never consulted for anything but display.
  const historyMutation = useMutation({
    mutationFn: () => listProposals(),
    onMutate: () => dispatch({ type: "HISTORY_START" }),
    onSuccess: (result) => dispatch({ type: "HISTORY_SUCCESS", result }),
    onError: (error) => dispatch({ type: "HISTORY_ERROR", error: toErrorInfo(error) }),
  });

  // Reopen = GET /v1/schedules/{id} and nothing else: no generate, no simulate, no compare, no
  // reconstruction from current input state. The response is historical persisted truth.
  const reopenMutation = useMutation({
    mutationFn: (proposalId: string) => getProposal(proposalId),
    onMutate: (proposalId) => dispatch({ type: "REOPEN_START", proposalId }),
    onSuccess: (detail) => dispatch({ type: "REOPEN_SUCCESS", detail }),
    onError: (error, proposalId) =>
      dispatch({ type: "REOPEN_ERROR", proposalId, error: toErrorInfo(error) }),
  });

  // Silent re-read of an already-reopened proposal's persisted record (after an approval or
  // export changed it server-side) so the displayed approval/export facts stay persisted truth.
  const refreshDetailMutation = useMutation({
    mutationFn: (proposalId: string) => getProposal(proposalId),
    onSuccess: (detail) => dispatch({ type: "DETAIL_REFRESHED", detail }),
  });

  const importMutation = useMutation({
    mutationFn: (files: CsvFileSelection) => importCsvBundle(files),
    onMutate: () => dispatch({ type: "IMPORT_START" }),
    onSuccess: (result) => dispatch({ type: "IMPORT_SUCCESS", result }),
    onError: (error) => dispatch({ type: "IMPORT_ERROR", error: toErrorInfo(error) }),
  });

  const generateMutation = useMutation({
    mutationFn: () => {
      if (!state.currentSchedulingRequest) {
        throw new Error("No imported data to generate from");
      }
      return generateSchedule(state.currentSchedulingRequest);
    },
    onMutate: () => dispatch({ type: "GENERATE_START" }),
    onSuccess: (proposal) => {
      dispatch({ type: "GENERATE_SUCCESS", proposal });
      historyMutation.mutate();
    },
    onError: (error) => dispatch({ type: "GENERATE_ERROR", error: toErrorInfo(error) }),
  });

  const simulateMutation = useMutation({
    mutationFn: () => {
      if (!state.currentSchedulingRequest) {
        throw new Error("No imported data to simulate from");
      }
      return simulateSchedule(state.currentSchedulingRequest);
    },
    onMutate: () => dispatch({ type: "SIMULATE_START" }),
    onSuccess: (proposal) => {
      dispatch({ type: "SIMULATE_SUCCESS", proposal });
      historyMutation.mutate();
    },
    onError: (error) => dispatch({ type: "SIMULATE_ERROR", error: toErrorInfo(error) }),
  });

  const compareMutation = useMutation({
    mutationFn: (args?: { baselineProposalId: string; candidateProposalId: string }) => {
      const baselineProposalId = args?.baselineProposalId ?? state.baselineProposalId;
      const candidateProposalId = args?.candidateProposalId ?? state.candidateProposalId;
      if (!baselineProposalId || !candidateProposalId) {
        throw new Error("Pick a baseline and a candidate first");
      }
      return compareSchedules(baselineProposalId, candidateProposalId);
    },
    onMutate: () => dispatch({ type: "COMPARE_START" }),
    onSuccess: (comparison) => dispatch({ type: "COMPARE_SUCCESS", comparison }),
    onError: (error) => dispatch({ type: "COMPARE_ERROR", error: toErrorInfo(error) }),
  });

  const overrideMutation = useMutation({
    mutationFn: (args: {
      proposalId: string;
      request: ManualOverrideRequestDTO;
      idempotencyKey: string;
    }) => simulateManualOverride(args.proposalId, args.request, args.idempotencyKey),
    onMutate: () => dispatch({ type: "OVERRIDE_START" }),
    onSuccess: (result) => {
      dispatch({ type: "OVERRIDE_SUCCESS", result });
      // docs/specs/manual-overrides.md's frontend UX decision: automatically invoke the
      // existing /compare call against (baseline, new simulation) -- no new comparison logic.
      compareMutation.mutate({
        baselineProposalId: result.baseline_proposal_id,
        candidateProposalId: result.simulation_proposal.proposal_id,
      });
      historyMutation.mutate();
    },
    onError: (error) => dispatch({ type: "OVERRIDE_ERROR", error: toErrorInfo(error) }),
  });

  const approveMutation = useMutation({
    mutationFn: (args: {
      proposalId: string;
      request: ApproveProposalRequestDTO;
      idempotencyKey: string;
    }) => approveProposal(args.proposalId, args.request, args.idempotencyKey),
    onMutate: () => dispatch({ type: "APPROVE_START" }),
    onSuccess: (approval) => {
      dispatch({ type: "APPROVE_SUCCESS", approval });
      historyMutation.mutate();
      if (state.proposalDetails[approval.proposal_id]) {
        refreshDetailMutation.mutate(approval.proposal_id);
      }
    },
    onError: (error) => dispatch({ type: "APPROVE_ERROR", error: toErrorInfo(error) }),
  });

  const exportMutation = useMutation({
    mutationFn: async (args: {
      proposalId: string;
      request: ExportRequestDTO;
      idempotencyKey: string;
    }) => {
      const bundle = await exportSchedule(args.proposalId, args.request, args.idempotencyKey);
      downloadExportBundle(bundle);
    },
    onMutate: () => dispatch({ type: "EXPORT_START" }),
    onSuccess: (_result, args) => {
      dispatch({ type: "EXPORT_SUCCESS" });
      if (state.proposalDetails[args.proposalId]) {
        refreshDetailMutation.mutate(args.proposalId);
      }
    },
    onError: (error) => dispatch({ type: "EXPORT_ERROR", error: toErrorInfo(error) }),
  });

  return useMemo(
    () => ({
      state,
      importFiles: (files: CsvFileSelection) => importMutation.mutate(files),
      generate: () => generateMutation.mutate(),
      simulate: () => simulateMutation.mutate(),
      compare: () => compareMutation.mutate(undefined),
      submitOverride: (proposalId: string, request: ManualOverrideRequestDTO, idempotencyKey: string) =>
        overrideMutation.mutate({ proposalId, request, idempotencyKey }),
      submitApproval: (proposalId: string, request: ApproveProposalRequestDTO, idempotencyKey: string) =>
        approveMutation.mutate({ proposalId, request, idempotencyKey }),
      submitExport: (proposalId: string, request: ExportRequestDTO, idempotencyKey: string) =>
        exportMutation.mutate({ proposalId, request, idempotencyKey }),
      selectInspected: (proposalId: string) => dispatch({ type: "SELECT_INSPECTED", proposalId }),
      selectBaseline: (proposalId: string | null) => dispatch({ type: "SELECT_BASELINE", proposalId }),
      selectCandidate: (proposalId: string | null) => dispatch({ type: "SELECT_CANDIDATE", proposalId }),
      loadHistory: () => historyMutation.mutate(),
      reopenProposal: (proposalId: string) => reopenMutation.mutate(proposalId),
      dismissReopenError: () => dispatch({ type: "REOPEN_DISMISS" }),
    }),
    [
      state,
      historyMutation,
      reopenMutation,
      importMutation,
      generateMutation,
      simulateMutation,
      compareMutation,
      overrideMutation,
      approveMutation,
      exportMutation,
      dispatch,
    ],
  );
}
