"""Application errors and handlers that always return the public error shape."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_request_id, log_event, request_id_ctx

logger = logging.getLogger("app.errors")


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class AppError(Exception):
    """Expected failure with a stable code, user-facing message, and HTTP status."""

    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _request_id_from(request: Request) -> str:
    state_id = getattr(request.state, "request_id", None)
    if isinstance(state_id, str) and state_id:
        # ServerErrorMiddleware runs after request middleware may have reset
        # the ContextVar, so restore it before writing logs or the JSON body.
        request_id_ctx.set(state_id)
        return state_id
    return get_request_id()


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, request_id=request_id)
    )
    response = JSONResponse(status_code=status_code, content=body.model_dump())
    response.headers["X-Request-ID"] = request_id
    return response


def _validation_message(exc: RequestValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        location = ".".join(str(item) for item in error.get("loc", ()))
        detail = error.get("msg", "invalid value")
        parts.append(f"{location}: {detail}" if location else detail)
    joined = "; ".join(parts) if parts else "one or more fields are invalid"
    return f"Request validation failed ({joined}). Fix the listed fields and retry."


def _http_error_code(status_code: int) -> str:
    mapping = {
        400: "bad_request",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        422: "validation_error",
        429: "rate_limited",
        502: "bad_provider_response",
        503: "provider_unreachable",
        504: "provider_timeout",
    }
    return mapping.get(status_code, "http_error")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = _request_id_from(request)
        log_event(
            logger,
            "app_error",
            level=logging.WARNING,
            error_code=exc.code,
            status_code=exc.status_code,
        )
        return error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request_id=request_id,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = _request_id_from(request)
        log_event(
            logger,
            "validation_error",
            level=logging.WARNING,
            status_code=422,
            error_count=len(exc.errors()),
        )
        return error_response(
            status_code=422,
            code="validation_error",
            message=_validation_message(exc),
            request_id=request_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        request_id = _request_id_from(request)
        detail = exc.detail
        if isinstance(detail, str):
            message = detail
        else:
            message = "The request could not be completed. Check the path, method, and payload."
        if exc.status_code == 404:
            message = (
                f"No route matches {request.method} {request.url.path}. "
                "Check the URL and HTTP method."
            )
        elif exc.status_code == 405:
            allowed = "the documented method"
            if exc.headers:
                allowed = exc.headers.get("allow") or exc.headers.get("Allow") or allowed
            message = (
                f"{request.method} is not allowed on {request.url.path}. "
                f"Retry with {allowed}."
            )
        log_event(
            logger,
            "http_error",
            level=logging.WARNING,
            status_code=exc.status_code,
        )
        headers: dict[str, Any] = dict(exc.headers) if exc.headers else {}
        response = error_response(
            status_code=exc.status_code,
            code=_http_error_code(exc.status_code),
            message=message,
            request_id=request_id,
        )
        for key, value in headers.items():
            response.headers[key] = value
        return response

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = _request_id_from(request)
        # Log the stack for operators; never put it in the HTTP body.
        log_event(
            logger,
            "unhandled_exception",
            level=logging.ERROR,
            status_code=500,
            exc_info=True,
        )
        return error_response(
            status_code=500,
            code="internal_error",
            message=(
                "The server failed while handling this request. "
                "Retry, and if it continues share the request_id from this response."
            ),
            request_id=request_id,
        )
