"""Standard library logging configuration for the Ruumivo backend API."""

import logging
import sys

APP_LOGGER_NAME = "ruumivo.api"
_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configures a minimal structured stream handler without leaking secrets or duplicating root logs."""
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(level)
        handler.setFormatter(logging.Formatter(_LOG_FORMAT))
        logger.addHandler(handler)

    return logger


def get_logger(name: str = APP_LOGGER_NAME) -> logging.Logger:
    """Returns a namespaced child logger anchored cleanly under the application logger."""
    return logging.getLogger(name)
