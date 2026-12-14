"""Consistent, sanitized JSON error models and FastAPI exception handlers."""

from http import HTTPStatus
import uuid

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings
from app.core.logging import get_logger
from app.middleware.request_id import (
    DEFAULT_REQUEST_ID,
    bind_request_id,
    get_current_request_id,
    reset_request_id,
)

_HTTP_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limit_exceeded",
}

_GENERIC_INTERNAL_ERROR_MESSAGE = "An unexpected internal error occurred."


class ValidationIssue(BaseModel):
    """Safe validation error item omitting submitted raw input values."""

    model_config = ConfigDict(frozen=True)

    field: str
    message: str
    type: str


class ErrorBody(BaseModel):
    """Consistent error envelope payload returned across API failures."""

    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    request_id: str
    details: list[ValidationIssue] | None = None


class ErrorResponse(BaseModel):
    """Top-level JSON response wrapper for API errors."""

    model_config = ConfigDict(frozen=True)

    error: ErrorBody


def _resolve_request_id(request: Request) -> str:
    """Retrieves the request correlation ID from request state, context, or fresh fallback."""
    state_id = getattr(request.state, "request_id", None)
    if isinstance(state_id, str) and state_id and state_id != DEFAULT_REQUEST_ID:
        return state_id

    ctx_id = get_current_request_id()
    if ctx_id and ctx_id != DEFAULT_REQUEST_ID:
        return ctx_id

    return uuid.uuid4().hex


def _resolve_error_code(status_code: int) -> str:
    if status_code in _HTTP_STATUS_CODES:
        return _HTTP_STATUS_CODES[status_code]
    if status_code >= 500:
        return "internal_server_error"
    return "client_error"


def _resolve_http_message(exc: StarletteHTTPException) -> str:
    if exc.status_code >= 500:
        return _GENERIC_INTERNAL_ERROR_MESSAGE
    if isinstance(exc.detail, str) and exc.detail.strip():
        return exc.detail.strip()
    try:
        return HTTPStatus(exc.status_code).phrase
    except ValueError:
        return "Request could not be completed."


def _build_error_payload(
    *,
    code: str,
    message: str,
    request_id: str,
    details: list[ValidationIssue] | None = None,
) -> dict[str, object]:
    model = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=request_id,
            details=details,
        )
    )
    return model.model_dump(exclude_none=True)


def register_exception_handlers(app: FastAPI, settings: Settings) -> None:
    """Registers unified, secret-safe exception handlers for HTTP, validation, and 500 errors."""
    logger = get_logger()

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        code = _resolve_error_code(exc.status_code)
        message = _resolve_http_message(exc)
        if exc.status_code >= 500:
            logger.error(
                "HTTP %s raised for %s %s",
                exc.status_code,
                request.method,
                request.url.path,
            )
        else:
            logger.info(
                "HTTP %s (%s) on %s %s",
                exc.status_code,
                code,
                request.method,
                request.url.path,
            )

        headers = dict(exc.headers) if exc.headers else {}
        headers.setdefault("X-Request-ID", request_id)
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(
                code=code,
                message=message,
                request_id=request_id,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        issues = [
            ValidationIssue(
                field=".".join(str(part) for part in err.get("loc", ())) or "request",
                message=str(err.get("msg", "Invalid request input.")),
                type=str(err.get("type", "value_error")),
            )
            for err in exc.errors()
        ]
        logger.info(
            "Validation error (%d issue(s)) on %s %s",
            len(issues),
            request.method,
            request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_build_error_payload(
                code="validation_error",
                message="Request validation failed.",
                request_id=request_id,
                details=issues,
            ),
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        token = bind_request_id(request_id)
        try:
            # Never log raw request bodies, auth headers, or unvalidated exception strings.
            logger.error(
                "Unhandled exception (%s) on %s %s",
                type(exc).__name__,
                request.method,
                request.url.path,
            )
        finally:
            reset_request_id(token)

        headers: dict[str, str] = {"X-Request-ID": request_id}
        origin = request.headers.get("origin")
        if origin and origin in settings.cors_allowed_origins:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Vary"] = "Origin"

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_build_error_payload(
                code="internal_server_error",
                message=_GENERIC_INTERNAL_ERROR_MESSAGE,
                request_id=request_id,
            ),
            headers=headers,
        )
