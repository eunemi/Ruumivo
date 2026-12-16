"""Health-check endpoint for verifying FastAPI process liveness without external dependencies."""

from typing import Literal

import httpx
from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings
from app.integrations.redis import check_async_redis_readiness
from app.schemas.jobs import ComponentHealthStatus, ReadinessResponse

SERVICE_NAME = "ruumivo-api"
API_VERSION = "0.1.0"

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Typed liveness response contract for GET /api/v1/health."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"] = Field(
        default="ok",
        description="Process liveness indicator ('ok' when FastAPI responds normally).",
    )
    service: str = Field(
        default=SERVICE_NAME,
        description="Ruumivo backend service identifier.",
    )
    version: str = Field(
        default=API_VERSION,
        description="Current API version.",
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Service liveness check",
    description=(
        "Returns HTTP 200 when the FastAPI application process is responsive. "
        "Does not check Supabase, Redis, or external AI providers."
    ),
)
async def get_health(request: Request) -> HealthResponse:
    """Returns minimal unauthenticated process liveness metadata without network or DB calls."""
    app_settings = getattr(request.app.state, "settings", None)
    resolved_version = getattr(app_settings, "app_version", API_VERSION)
    return HealthResponse(version=resolved_version)


async def _check_database_readiness(request: Request, settings: Settings) -> ComponentHealthStatus:
    if not settings.is_supabase_configured or not settings.supabase_url or not settings.supabase_publishable_key:
        return "unconfigured"
    http_client: httpx.AsyncClient | None = getattr(request.app.state, "supabase_http_client", None)
    if http_client is None:
        return "unavailable"
    try:
        resp = await http_client.get(
            f"{settings.supabase_url}/rest/v1/interior_styles?select=id&limit=1",
            headers={
                "apikey": settings.supabase_publishable_key,
                "Authorization": f"Bearer {settings.supabase_publishable_key}",
            },
            timeout=settings.supabase_http_timeout_seconds,
        )
        return "ok" if resp.status_code < 500 else "unavailable"
    except (httpx.TimeoutException, httpx.RequestError):
        return "unavailable"


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    summary="Background processing and dependency readiness check",
    description=(
        "Reports sanitized readiness across PostgreSQL/Supabase, Redis, and active RQ workers "
        "without exposing hosts, credentials, or internal URLs. Returns HTTP 503 when degraded."
    ),
)
async def get_readiness(request: Request, response: Response) -> ReadinessResponse:
    """Checks non-blocking database and Redis readiness without blocking API liveness."""
    response.headers["Cache-Control"] = "private, no-store"
    app_settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    redis_client = getattr(request.app.state, "redis_client", None)
    db_status = await _check_database_readiness(request, app_settings)
    redis_status, worker_active = await check_async_redis_readiness(
        redis_client,
        settings=app_settings,
    )
    overall: Literal["ready", "degraded"] = (
        "ready" if db_status == "ok" and redis_status == "ok" else "degraded"
    )
    if overall != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status=overall,
        process="ok",
        database=db_status,
        redis=redis_status,
        worker_active=worker_active,
    )
