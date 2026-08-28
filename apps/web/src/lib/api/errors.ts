/** Typed mirror of the backend's error envelope: { error: { code, message, correlation_id,
 * details } } (docs/specs/frontend.md section 7). Never collapsed into a generic string. */
export class ApiError extends Error {
  readonly code: string;
  readonly correlationId: string;
  readonly details: Record<string, unknown> | null;

  constructor(code: string, message: string, correlationId: string, details: Record<string, unknown> | null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.correlationId = correlationId;
    this.details = details;
  }
}

/** Thrown for a network failure or a response with no structured envelope at all -- the one
 * place a non-typed fallback is used, since there is truthfully no structured error to show. */
export class NetworkUnavailableError extends Error {
  constructor(message = "Can't reach the server") {
    super(message);
    this.name = "NetworkUnavailableError";
  }
}
