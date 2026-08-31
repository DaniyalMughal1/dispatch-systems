import type { components } from "./types";

import { ApiError, NetworkUnavailableError } from "./errors";

type ErrorResponseDTO = components["schemas"]["ErrorResponseDTO"];

/** The one place every `fetch` call in this app is made (docs/specs/frontend.md section 7/18,
 * test-list item 23; docs/specs/exports.md section 21). Every call goes through same-origin
 * /api/..., proxied by next.config.ts's rewrites() to the real backend -- the browser never sees
 * the backend's real URL. apiRequest() (below) is for JSON responses; apiFetch() is the shared
 * primitive underneath it, also used directly by lib/api/exports.ts for a binary (ZIP) response
 * apiRequest's own response.json() call cannot handle -- both funnel through this one fetch()
 * call so the static "one HTTP boundary" tripwire (tests/static-checks.test.ts) still holds. */
export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`/api${path}`, init);
  } catch {
    throw new NetworkUnavailableError();
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init);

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
