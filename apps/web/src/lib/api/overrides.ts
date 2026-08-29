import { apiRequest, jsonInit } from "./client";
import type { components } from "./types";

export type ManualOverrideRequestDTO = components["schemas"]["ManualOverrideRequestDTO"];
export type ManualOverrideResponseDTO = components["schemas"]["ManualOverrideResponseDTO"];
export type OverrideChangeDTO = ManualOverrideRequestDTO["changes"][number];
export type OverrideChangeFactDTO = components["schemas"]["OverrideChangeFactDTO"];

/** POST /v1/schedules/{proposalId}/overrides/simulate (docs/specs/manual-overrides.md). The
 * Idempotency-Key header is required by this endpoint -- the caller supplies one generated
 * client-side per distinct operator submission (docs/specs/manual-overrides.md's Idempotency-Key
 * decision), reused verbatim for a retry of that exact submission. */
export function simulateManualOverride(
  proposalId: string,
  request: ManualOverrideRequestDTO,
  idempotencyKey: string,
): Promise<ManualOverrideResponseDTO> {
  return apiRequest<ManualOverrideResponseDTO>(
    `/v1/schedules/${proposalId}/overrides/simulate`,
    jsonInit(request, { "Idempotency-Key": idempotencyKey }),
  );
}
