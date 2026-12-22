"""JSON logging and per-request correlation IDs."""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

# Keys that must never appear in log payloads, even if a caller attaches them.
_REDACTED_KEYS = frozenset(
    {
        "api_key",
        "llm_api_key",
        "embedding_api_key",
        "authorization",
        "content",
        "body",
        "text",
        "prompt",
    }
)


def get_request_id() -> str:
    return request_id_ctx.get()


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log line for local grep-friendly debugging."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            "request_id": getattr(record, "request_id", get_request_id()),
            "message": record.getMessage(),
        }

        for key in ("item_id", "duration_ms", "method", "path", "status_code"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value

        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            for key, value in extra_fields.items():
                if key.lower() in _REDACTED_KEYS:
                    continue
                payload[key] = value

        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            payload["traceback"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    # Uvicorn's access logger is plain text and would duplicate the JSON
    # request log emitted by RequestLoggingMiddleware.
    logging.getLogger("uvicorn.access").disabled = True
    for logger_name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    item_id: str | None = None,
    duration_ms: float | None = None,
    exc_info: bool = False,
    **fields: Any,
) -> None:
    extra: dict[str, Any] = {
        "event": event,
        "request_id": get_request_id(),
        "extra_fields": fields,
    }
    if item_id is not None:
        extra["item_id"] = item_id
    if duration_ms is not None:
        extra["duration_ms"] = duration_ms
    logger.log(level, event, extra=extra, exc_info=exc_info)


class RequestLoggingMiddleware:
    """Assign X-Request-ID and log method, path, status, and duration.

    Implemented as raw ASGI middleware so the request_id ContextVar stays set
    while exception handlers run. BaseHTTPMiddleware can reset context too early.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._logger = logging.getLogger("app.request")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid.uuid4())
        token = request_id_ctx.set(request_id)
        # Keep the id on the ASGI scope so outer ServerErrorMiddleware can still
        # read it after this middleware resets the ContextVar.
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state["request_id"] = request_id
        else:
            setattr(state, "request_id", request_id)

        request = Request(scope, receive=receive)
        started = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            log_event(
                self._logger,
                "http_request_failed",
                level=logging.ERROR,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                method=request.method,
                path=request.url.path,
                status_code=500,
                exc_info=True,
            )
            raise
        finally:
            log_event(
                self._logger,
                "http_request",
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                method=request.method,
                path=request.url.path,
                status_code=status_code,
            )
            request_id_ctx.reset(token)
