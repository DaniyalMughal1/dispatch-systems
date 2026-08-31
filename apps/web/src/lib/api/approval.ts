import { apiRequest, jsonInit } from "./client";
import type { components } from "./types";

export type ApproveProposalRequestDTO = components["schemas"]["ApproveProposalRequestDTO"];
export type ApprovalResponseDTO = components["schemas"]["ApprovalResponseDTO"];

/** POST /v1/schedules/{proposalId}/approve (docs/specs/approval-workflow.md). Proves only that a
 * human explicitly approved this exact, already-computed proposal -- never that it is currently
 * safe/authorized to execute. The Idempotency-Key header is required by this endpoint -- the
 * caller supplies one generated client-side per distinct operator confirmation, reused verbatim
 * for a retry of that exact confirmation. */
export function approveProposal(
  proposalId: string,
  request: ApproveProposalRequestDTO,
  idempotencyKey: string,
): Promise<ApprovalResponseDTO> {
  return apiRequest<ApprovalResponseDTO>(
    `/v1/schedules/${proposalId}/approve`,
    jsonInit(request, { "Idempotency-Key": idempotencyKey }),
  );
}
