"""FastAPI application entry point and initialization factory for Ruumivo API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_v1_router
from app.logging import configure_logging

APP_TITLE = "Ruumivo API"
APP_DESCRIPTION = (
    "Backend API for Ruumivo, an AI-powered interior design and furniture discovery platform."
)
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Logs minimal startup and shutdown lifecycle events without connecting external services."""
    logger = configure_logging()
    logger.info("Starting %s (version=%s)", APP_TITLE, APP_VERSION)
    try:
        yield
    finally:
        logger.info("Shutting down %s cleanly", APP_TITLE)


def create_application() -> FastAPI:
    """Builds and configures the FastAPI application with versioned v1 routes."""
    application = FastAPI(
        title=APP_TITLE,
        description=APP_DESCRIPTION,
        version=APP_VERSION,
        debug=False,
        lifespan=lifespan,
    )
    application.include_router(api_v1_router)
    return application


app = create_application()
