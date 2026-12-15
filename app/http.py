"""Shared HTTP error contracts and request logging without private input."""

import logging

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


INTERNAL_ERROR_CODE = "internal_error"
logger = logging.getLogger("uvicorn.error")
_HTTP_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"})


class _SQLLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # hide_parameters protects INFO binds, but DEBUG also dumps result rows.
        return record.levelno >= logging.INFO


_SQL_LOG_FILTER = _SQLLogFilter()


def coded_error_content(code: str, *other_codes: str) -> dict[str, object]:
    code_schema: dict[str, object] = {"type": "string"}
    if other_codes:
        code_schema["enum"] = [code, *other_codes]
    else:
        code_schema["const"] = code
    return {
        "application/json": {
            "schema": {
                "type": "object",
                "required": ["detail"],
                "properties": {
                    "detail": {
                        "type": "object",
                        "required": ["code"],
                        "properties": {"code": code_schema},
                    },
                },
            },
        },
    }


INTERNAL_ERROR_RESPONSE = {
    "description": "An unexpected request failure occurred.",
    "content": coded_error_content(INTERNAL_ERROR_CODE),
}


def configure_http_logging() -> None:
    # Uvicorn's default access record contains the raw path and query string.
    # The middleware emits the method, trusted route template and status instead.
    logging.getLogger("uvicorn.access").disabled = True
    engine_logger = logging.getLogger("sqlalchemy.engine.Engine")
    if _SQL_LOG_FILTER not in engine_logger.filters:
        engine_logger.addFilter(_SQL_LOG_FILTER)


class ConfidentialityMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        configure_http_logging()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False
        status = 500

        async def record_status(message: Message) -> None:
            nonlocal response_started, status
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record_status)
        except Exception:
            # Driver errors and exception chains can include credentials or bodies.
            logger.error("Request processing failed")
            if not response_started:
                response = JSONResponse(status_code=500, content={"detail": {"code": INTERNAL_ERROR_CODE}})
                await response(scope, receive, record_status)
        finally:
            method = scope.get("method", "")
            if method not in _HTTP_METHODS:
                method = "OTHER"
            route = getattr(scope.get("route"), "path", "<unmatched>")
            logger.info("HTTP %s %s %d", method, route, status)
