import type { components } from "./types";

import { apiFetch } from "./client";
import { ApiError, NetworkUnavailableError } from "./errors";

export type ExportRequestDTO = components["schemas"]["ExportRequestDTO"];
export type ErrorResponseDTO = components["schemas"]["ErrorResponseDTO"];

export interface ExportBundle {
  blob: Blob;
  filename: string;
}

const DEFAULT_FILENAME_PREFIX = "dispatch-schedule-";

function filenameFromContentDisposition(header: string | null, proposalId: string): string {
  if (header) {
    const match = /filename="?([^"]+)"?/i.exec(header);
    if (match?.[1]) {
      return match[1];
    }
  }
  return `${DEFAULT_FILENAME_PREFIX}${proposalId}.zip`;
}

/** POST /v1/schedules/{proposalId}/exports (docs/specs/exports.md). Cannot reuse apiRequest --
 * that helper always calls response.json(), which would try (and fail) to parse a ZIP body as
 * JSON. A failure response here is still parsed through the SAME typed ApiError path apiRequest
 * uses -- an error is never mistaken for a blob, and a blob is never mistaken for JSON. */
export async function exportSchedule(
  proposalId: string,
  request: ExportRequestDTO,
  idempotencyKey: string,
): Promise<ExportBundle> {
  const response = await apiFetch(`/v1/schedules/${proposalId}/exports`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    let errorBody: ErrorResponseDTO | undefined;
    try {
      errorBody = (await response.json()) as ErrorResponseDTO;
    } catch {
      throw new NetworkUnavailableError();
    }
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

  const blob = await response.blob();
  const filename = filenameFromContentDisposition(
    response.headers.get("Content-Disposition"),
    proposalId,
  );
  return { blob, filename };
}

/** Triggers a browser download for an already-fetched export bundle -- never writes blob
 * contents to localStorage/sessionStorage (docs/specs/exports.md section 21). */
export function downloadExportBundle(bundle: ExportBundle): void {
  const url = URL.createObjectURL(bundle.blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = bundle.filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
