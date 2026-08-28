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
from .routers import health, schedules

logger = logging.getLogger("dispatch_api.api")

MAX_REQUEST_BODY_BYTES = 5 * 1024 * 1024  # 5MB, docs/specs/scheduling-api.md D6


class PayloadSizeLimitMiddleware:
    """Rejects an over-limit request before any route handler, service call, or DB work runs
    (per D6's explicit "enforced before expensive scheduling/database work begins").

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

        headers = dict(scope.get("headers") or [])
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                size = int(content_length)
            except ValueError:
                size = 0
            if size > MAX_REQUEST_BODY_BYTES:
                correlation_id = headers.get(CORRELATION_ID_HEADER.lower().encode(), b"").decode()
                await self._reject_too_large(scope, receive, send, correlation_id)
                return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject_too_large(
        scope: Scope, receive: Receive, send: Send, correlation_id: str
    ) -> None:
        body = ErrorResponseDTO(
            error=ErrorDetailDTO(
                code="REQUEST_TOO_LARGE",
                message="request body exceeds the 5MB limit",
                correlation_id=correlation_id,
            )
        )
        response = JSONResponse(
            status_code=413,
            content=body.model_dump(mode="json"),
            headers={CORRELATION_ID_HEADER: correlation_id},
        )
        await response(scope, receive, send)


def _error_response(status_code: int, code: str, message: str, correlation_id: str) -> JSONResponse:
    body = ErrorResponseDTO(
        error=ErrorDetailDTO(code=code, message=message, correlation_id=correlation_id)
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers={CORRELATION_ID_HEADER: correlation_id},
    )


def create_app() -> FastAPI:
    app = FastAPI(title="Dispatch Systems Scheduling API")
    app.add_middleware(PayloadSizeLimitMiddleware)
    app.include_router(schedules.router)
    app.include_router(health.router)

    @app.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.correlation_id)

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
