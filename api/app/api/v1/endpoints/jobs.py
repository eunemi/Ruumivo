"""Authenticated background job status retrieval and cancellation endpoints (/api/v1/jobs)."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status
from supabase import AsyncClient

from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.jobs.dispatcher import RedisJobDispatcher
from app.repositories.jobs import BackgroundJobRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.jobs import BackgroundJobResponse
from app.services.jobs import BackgroundJobService

router = APIRouter(prefix="/jobs", tags=["jobs"])

_JOB_READ_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Authentication credentials missing, expired, or invalid.",
    },
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Verified token does not hold an authenticated user role.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Background job was not found or belongs to another user.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid background job UUID.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Authentication or database service is temporarily unavailable.",
    },
}

_JOB_CANCEL_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_JOB_READ_RESPONSES,
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "Background job is already in a terminal state that cannot be cancelled.",
    },
}


def _apply_private_cache_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _get_job_service(
    request: Request,
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> BackgroundJobService:
    app_settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    dispatcher = getattr(request.app.state, "job_dispatcher", None)
    if dispatcher is None and app_settings.is_redis_configured:
        dispatcher = RedisJobDispatcher(settings=app_settings)
    return BackgroundJobService(
        settings=app_settings,
        job_repository=BackgroundJobRepository(
            settings=app_settings,
            user_client=db_client,
            http_client=http_client,
        ),
        dispatcher=dispatcher,
    )


@router.get(
    "/{job_id}",
    response_model=BackgroundJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve background job status",
    description=(
        "Returns durable status, sanitized progress percentage, attempt count, and lifecycle "
        "timestamps for a caller-owned background job. Returns 404 when missing or inaccessible."
    ),
    responses=_JOB_READ_RESPONSES,
)
async def get_background_job_status(
    job_id: Annotated[UUID, Path(description="Target background job UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[BackgroundJobService, Depends(_get_job_service)],
) -> BackgroundJobResponse:
    """Retrieves durable caller-owned background job status under RLS."""
    _apply_private_cache_headers(response)
    return await service.get_job(user_id=current_user.user_id, job_id=job_id)


@router.post(
    "/{job_id}/cancel",
    response_model=BackgroundJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a queued job or request cooperative cancellation",
    description=(
        "Immediately cancels `queued` or `retrying` jobs to prevent execution. For `running` jobs, "
        "records `cancel_requested=true` while preserving `status='running'` until the worker "
        "acknowledges safe cancellation. Rejects terminal `succeeded` or `failed` jobs with HTTP 409."
    ),
    responses=_JOB_CANCEL_RESPONSES,
)
async def cancel_background_job(
    job_id: Annotated[UUID, Path(description="Target background job UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[BackgroundJobService, Depends(_get_job_service)],
) -> BackgroundJobResponse:
    """Cancels or flags cooperative cancellation for an owned background job."""
    _apply_private_cache_headers(response)
    return await service.cancel_job(user_id=current_user.user_id, job_id=job_id)
