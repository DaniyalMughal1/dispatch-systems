"""FastAPI app factory (docs/specs/scheduling-api.md).

Wires the four routes, the stable error envelope (section 4), the 5MB payload-size guard
(section 18/D6, enforced before any route/service/DB work runs), and the Correlation-ID
propagation. No custom documentation site -- FastAPI's own generated OpenAPI is used as-is
(section 16).
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from dispatch_api.services.errors import ApplicationServiceError

from .correlation import CORRELATION_ID_HEADER
from .errors import (
    ApiError,
    ErrorDetailDTO,
    ErrorResponseDTO,
    internal_error,
    map_application_service_error,
)
from .routers import approval, exports, health, imports, overrides, proposal_history, schedules

logger = logging.getLogger("dispatch_api.api")

MAX_REQUEST_BODY_BYTES = 5 * 1024 * 1024  # 5MB, docs/specs/scheduling-api.md D6 -- unchanged,
# still applies to every route except the one named below.

# docs/specs/frontend.md section 8: the CSV connector independently permits up to 5 MiB per file
# across up to 6 files (docs/specs/csv-import.md section 14) -- 6 x 5 MiB = 30 MiB is the
# connector-valid worst case. 32 MiB leaves ~2 MiB of headroom for multipart framing overhead
# (boundary delimiters + per-part headers). This does not reduce the connector's own per-file
# limit, and does not widen MAX_REQUEST_BODY_BYTES for any other route.
MAX_IMPORT_REQUEST_BODY_BYTES = 32 * 1024 * 1024
IMPORT_CSV_PATH = "/v1/imports/csv"


class PayloadSizeLimitMiddleware:
    """Rejects an over-limit request before any route handler, service call, or DB work runs
    (per D6's explicit "enforced before expensive scheduling/database work begins").

    Path-aware (docs/specs/frontend.md section 8): every route keeps the original 5MB limit
    except IMPORT_CSV_PATH, which uses the larger MAX_IMPORT_REQUEST_BODY_BYTES instead --
    global request-size protection is never removed, only widened for the one route whose
    connector-approved input shape can legitimately exceed 5MB.

    Plain ASGI middleware, not starlette.middleware.base.BaseHTTPMiddleware -- the latter's
    call_next() re-raises exceptions from the wrapped app in a way that bypasses
    ExceptionMiddleware's own registered handlers (a known Starlette limitation), which broke
    the generic Exception -> INTERNAL_ERROR mapping below. Plain ASGI middleware has no such
    interference since it never wraps/re-dispatches the response itself.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = (
            MAX_IMPORT_REQUEST_BODY_BYTES
            if scope["path"] == IMPORT_CSV_PATH
            else MAX_REQUEST_BODY_BYTES
        )
        headers = dict(scope.get("headers") or [])
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                size = int(content_length)
            except ValueError:
                size = 0
            if size > limit:
                correlation_id = headers.get(CORRELATION_ID_HEADER.lower().encode(), b"").decode()
                await self._reject_too_large(scope, receive, send, correlation_id, limit)
                return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject_too_large(
        scope: Scope, receive: Receive, send: Send, correlation_id: str, limit: int
    ) -> None:
        limit_mb = limit // (1024 * 1024)
        body = ErrorResponseDTO(
            error=ErrorDetailDTO(
                code="REQUEST_TOO_LARGE",
                message=f"request body exceeds the {limit_mb}MB limit",
                correlation_id=correlation_id,
            )
        )
        response = JSONResponse(
            status_code=413,
            content=body.model_dump(mode="json"),
            headers={CORRELATION_ID_HEADER: correlation_id},
        )
        await response(scope, receive, send)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    correlation_id: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    body = ErrorResponseDTO(
        error=ErrorDetailDTO(
            code=code, message=message, correlation_id=correlation_id, details=details
        )
    )
    headers = {CORRELATION_ID_HEADER: correlation_id}
    if status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers=headers,
    )


def create_app() -> FastAPI:
    app = FastAPI(title="Dispatch Systems Scheduling API")
    app.add_middleware(PayloadSizeLimitMiddleware)
    app.include_router(schedules.router)
    app.include_router(overrides.router)
    app.include_router(approval.router)
    app.include_router(exports.router)
    app.include_router(imports.router)
    app.include_router(proposal_history.router)
    app.include_router(health.router)

    @app.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(
            exc.status_code, exc.code, exc.message, exc.correlation_id, exc.details
        )

    @app.exception_handler(ApplicationServiceError)
    async def _handle_application_service_error(
        request: Request, exc: ApplicationServiceError
    ) -> JSONResponse:
        mapped = map_application_service_error(exc, correlation_id=str(exc.correlation_id))
        return _error_response(
            mapped.status_code, mapped.code, mapped.message, mapped.correlation_id
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        correlation_id = request.headers.get(CORRELATION_ID_HEADER) or ""
        # Manual-overrides' OverrideChangeDTO is the only Pydantic discriminated union in this
        # API today (docs/specs/manual-overrides.md section 16) -- an unrecognized change_type
        # tag surfaces here as a "union_tag_invalid"/"union_tag_not_found" Pydantic error type,
        # mapped to the more specific OVERRIDE_UNSUPPORTED rather than the generic
        # REQUEST_SCHEMA_INVALID every other malformed-body case still gets.
        if any(
            err.get("type") in {"union_tag_invalid", "union_tag_not_found"} for err in exc.errors()
        ):
            return _error_response(
                422,
                "OVERRIDE_UNSUPPORTED",
                "the requested override type is not supported",
                correlation_id,
            )
        return _error_response(
            422, "REQUEST_SCHEMA_INVALID", "the request body is malformed", correlation_id
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = request.headers.get(CORRELATION_ID_HEADER) or ""
        logger.exception("unhandled exception (correlation_id=%s)", correlation_id)
        mapped = internal_error(correlation_id=correlation_id)
        return _error_response(
            mapped.status_code, mapped.code, mapped.message, mapped.correlation_id
        )

    return app


app = create_app()
