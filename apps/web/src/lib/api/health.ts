import { apiRequest } from "./client";
import type { components } from "./types";

export type HealthResponseDTO = components["schemas"]["HealthResponseDTO"];

export function checkHealth(): Promise<HealthResponseDTO> {
  return apiRequest<HealthResponseDTO>("/healthz");
}
