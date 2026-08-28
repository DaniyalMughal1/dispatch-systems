import type { components } from "./types";

import { ApiError, NetworkUnavailableError } from "./errors";

type ErrorResponseDTO = components["schemas"]["ErrorResponseDTO"];

/** The one place every `fetch` call in this app is made (docs/specs/frontend.md section 7/18,
 * test-list item 23). Every call goes through same-origin /api/..., proxied by next.config.ts's
 * rewrites() to the real backend -- the browser never sees the backend's real URL. */
export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new NetworkUnavailableError();
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    if (!response.ok) {
      throw new NetworkUnavailableError();
    }
    throw new NetworkUnavailableError("The server returned an unexpected response.");
  }

  if (!response.ok) {
    const errorBody = body as ErrorResponseDTO | undefined;
    if (errorBody?.error) {
      throw new ApiError(
        errorBody.error.code,
        errorBody.error.message,
        errorBody.error.correlation_id,
        errorBody.error.details ?? null,
      );
    }
    throw new NetworkUnavailableError();
  }

  return body as T;
}

export function jsonInit(body: unknown, extraHeaders?: Record<string, string>): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json", ...extraHeaders },
    body: JSON.stringify(body),
  };
}
