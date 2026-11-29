import type { ChangeJson, ProposalJson } from "./contract";
import { DEMO_API_URL } from "./config";

export async function loadRecorded(id: string, signal?: AbortSignal): Promise<ProposalJson> {
  const response = await fetch(`/data/what-if/${encodeURIComponent(id)}.json`, { signal });
  if (!response.ok) throw new Error(`Recorded result ${id} could not be loaded (${response.status}).`);
  return (await response.json()) as ProposalJson;
}

export interface LiveStatus {
  available: boolean;
  detail: string;
}

export async function liveStatus(signal?: AbortSignal): Promise<LiveStatus> {
  if (!DEMO_API_URL) return { available: false, detail: "No live solver is configured for this deployment." };
  try {
    const response = await fetch(`${DEMO_API_URL}/healthz`, { signal, cache: "no-store" });
    if (!response.ok) return { available: false, detail: `The live solver answered ${response.status}.` };
    return { available: true, detail: "Connected to the live demo solver." };
  } catch {
    return { available: false, detail: "The live solver is unreachable right now." };
  }
}

export class LiveSolveError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly retryAfter: number | null = null,
  ) {
    super(message);
  }
}

export async function solveLive(
  changes: ChangeJson[],
  newTrip: string | null,
  signal?: AbortSignal,
): Promise<ProposalJson> {
  let response: Response;
  try {
    response = await fetch(`${DEMO_API_URL}/v1/demo/solve`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ scenario: "toronto-day", changes, new_trip: newTrip }),
      signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new LiveSolveError("The live solver could not be reached.", "UNREACHABLE");
  }
  if (!response.ok) {
    let code = "ERROR";
    let message = `The live solver answered ${response.status}.`;
    try {
      const body = (await response.json()) as { error?: { code?: string; message?: string } };
      code = body.error?.code ?? code;
      message = body.error?.message ?? message;
    } catch {
      /* keep the status message */
    }
    const retry = Number(response.headers.get("retry-after"));
    throw new LiveSolveError(message, code, Number.isFinite(retry) && retry > 0 ? retry : null);
  }
  return (await response.json()) as ProposalJson;
}
