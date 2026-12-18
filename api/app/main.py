"""FastAPI application entry point and initialization factory for Ruumivo API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.security import SupabaseJwtVerifier
from app.integrations.redis import create_async_redis_client
from app.integrations.supabase import create_supabase_http_client
from app.middleware.request_id import RequestIdMiddleware

APP_TITLE = "Ruumivo API"
APP_DESCRIPTION = (
    "Backend API for Ruumivo, an AI-powered interior design and furniture discovery platform."
)
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Logs sanitized startup and shutdown events without connecting external services."""
    app_settings: Settings = getattr(application.state, "settings", None) or get_settings()
    logger = configure_logging(
        level=app_settings.numeric_log_level,
        app_env=app_settings.app_env,
    )
    logger.info(
        "Starting %s (version=%s, env=%s, docs_enabled=%s, cors_origins=%d, supabase_configured=%s, redis_configured=%s, ai_enabled=%s)",
        app_settings.app_name,
        app_settings.app_version,
        app_settings.app_env,
        app_settings.api_docs_enabled,
        len(app_settings.cors_allowed_origins),
        app_settings.is_supabase_configured,
        app_settings.is_redis_configured,
        app_settings.ai_enabled,
    )
    try:
        yield
    finally:
        ai_registry = getattr(application.state, "ai_registry", None)
        if ai_registry is not None:
            await ai_registry.aclose()
        http_client = getattr(application.state, "supabase_http_client", None)
        if http_client is not None:
            await http_client.aclose()
        redis_client = getattr(application.state, "redis_client", None)
        if redis_client is not None:
            await redis_client.aclose(close_connection_pool=True)
        logger.info("Shutting down %s cleanly", app_settings.app_name)


def create_application(settings: Settings | None = None) -> FastAPI:
    """Builds and configures the FastAPI application from validated Settings."""
    resolved_settings = settings or get_settings()
    configure_logging(
        level=resolved_settings.numeric_log_level,
        app_env=resolved_settings.app_env,
    )

    application = FastAPI(
        title=resolved_settings.app_name,
        description=APP_DESCRIPTION,
        version=resolved_settings.app_version,
        debug=resolved_settings.app_debug,
        docs_url=resolved_settings.docs_url,
        redoc_url=resolved_settings.redoc_url,
        openapi_url=resolved_settings.openapi_url,
        lifespan=lifespan,
    )
    http_client = create_supabase_http_client(resolved_settings)
    redis_client = create_async_redis_client(resolved_settings)
    application.state.settings = resolved_settings
    application.state.supabase_http_client = http_client
    application.state.redis_client = redis_client
    application.state.jwt_verifier = SupabaseJwtVerifier(
        resolved_settings,
        http_client=http_client,
    )

    # Register RequestIdMiddleware last so it executes outermost around CORS and routes.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    application.add_middleware(RequestIdMiddleware)

    register_exception_handlers(application, resolved_settings)
    application.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)
    return application


app = create_application()
