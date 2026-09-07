import { apiRequest } from "./client";
import type { components } from "./types";

export type ProposalDetailResponseDTO = components["schemas"]["ProposalDetailResponseDTO"];
export type ProposalListResponseDTO = components["schemas"]["ProposalListResponseDTO"];
export type ProposalSummaryDTO = components["schemas"]["ProposalSummaryDTO"];
export type RoutingSnapshotSummaryDTO = components["schemas"]["RoutingSnapshotSummaryDTO"];

export const DEFAULT_HISTORY_LIMIT = 50;

/** GET /v1/schedules (docs/specs/proposal-history.md section 7.2). Read-only: the backend
 * performs no optimization, calls no travel provider, and writes nothing for this request.
 * Bounded by `limit`; the response's `truncated` flag says whether older rows exist. */
export function listProposals(
  params: { operatingDay?: string; limit?: number } = {},
): Promise<ProposalListResponseDTO> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? DEFAULT_HISTORY_LIMIT));
  if (params.operatingDay) {
    query.set("operating_day", params.operatingDay);
  }
  return apiRequest<ProposalListResponseDTO>(`/v1/schedules?${query.toString()}`);
}

/** GET /v1/schedules/{proposalId} (docs/specs/proposal-history.md section 7.1). Returns the
 * persisted proposal exactly as stored -- never regenerated, resimulated, or reconstructed from
 * current input state. A reopened proposal is historical persisted truth. */
export function getProposal(proposalId: string): Promise<ProposalDetailResponseDTO> {
  return apiRequest<ProposalDetailResponseDTO>(`/v1/schedules/${encodeURIComponent(proposalId)}`);
}
