import { apiRequest, jsonInit } from "./client";
import type { components } from "./types";

export type SchedulingRequestDTO = components["schemas"]["SchedulingRequestDTO"];
export type ScheduleProposalResponseDTO = components["schemas"]["ScheduleProposalResponseDTO"];
export type ProposalComparisonResponseDTO = components["schemas"]["ProposalComparisonResponseDTO"];

export function generateSchedule(request: SchedulingRequestDTO): Promise<ScheduleProposalResponseDTO> {
  return apiRequest<ScheduleProposalResponseDTO>("/v1/schedules/generate", jsonInit(request));
}

export function simulateSchedule(request: SchedulingRequestDTO): Promise<ScheduleProposalResponseDTO> {
  return apiRequest<ScheduleProposalResponseDTO>("/v1/schedules/simulate", jsonInit(request));
}

export function compareSchedules(
  baselineProposalId: string,
  candidateProposalId: string,
): Promise<ProposalComparisonResponseDTO> {
  return apiRequest<ProposalComparisonResponseDTO>(
    "/v1/schedules/compare",
    jsonInit({
      baseline_proposal_id: baselineProposalId,
      candidate_proposal_id: candidateProposalId,
    }),
  );
}
