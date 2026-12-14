"""Structured standard-library logging with environment context and request correlation."""

from datetime import UTC, datetime
import json
import logging
import sys
from typing import TextIO

from app.core.config import AppEnvironment
from app.middleware.request_id import get_current_request_id

APP_LOGGER_NAME = "ruumivo.api"
_TEXT_LOG_FORMAT = (
    "%(asctime)s | %(levelname)s | %(name)s | env=%(app_env)s "
    "| request_id=%(request_id)s | %(message)s"
)


def _sanitize_log_text(text: str) -> str:
    """Escapes line breaks and NUL bytes to prevent forged multi-line log injection."""
    return text.replace("\r", "\\r").replace("\n", "\\n").replace("\x00", "\\x00")


class _RequestContextFilter(logging.Filter):
    """Attaches active environment and request correlation metadata to log records."""

    def __init__(self, app_env: AppEnvironment) -> None:
        super().__init__()
        self._app_env = app_env

    def filter(self, record: logging.LogRecord) -> bool:
        record.app_env = self._app_env
        record.request_id = get_current_request_id()
        return True


class _SafeTextFormatter(logging.Formatter):
    """Readable single-line formatter for development and testing environments."""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return _sanitize_log_text(formatted)


class _StructuredJsonFormatter(logging.Formatter):
    """Single-line JSON formatter for production log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "env": getattr(record, "app_env", "unknown"),
            "request_id": getattr(record, "request_id", "-"),
            "message": _sanitize_log_text(record.getMessage()),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))


def configure_logging(
    level: int = logging.INFO,
    app_env: AppEnvironment = "development",
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configures the application logger idempotently without duplicating handlers.

    Loggers intentionally never emit request headers, cookies, Authorization values,
    environment secrets, or raw request payloads.
    """
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    # Clear prior handlers cleanly so repeated app/lifespan init never duplicates lines.
    for existing in list(logger.handlers):
        logger.removeHandler(existing)
        existing.close()

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setLevel(level)
    handler.addFilter(_RequestContextFilter(app_env))
    formatter: logging.Formatter = (
        _StructuredJsonFormatter()
        if app_env == "production"
        else _SafeTextFormatter(_TEXT_LOG_FORMAT)
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    # Keep underlying HTTP transport loggers quiet so bearer tokens and headers never surface.
    for quiet_logger_name in ("httpx", "httpcore"):
        logging.getLogger(quiet_logger_name).setLevel(max(level, logging.WARNING))

    return logger


def get_logger(name: str = APP_LOGGER_NAME) -> logging.Logger:
    """Returns a namespaced logger anchored under APP_LOGGER_NAME."""
    return logging.getLogger(name)
