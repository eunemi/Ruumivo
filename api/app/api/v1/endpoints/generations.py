"""Authenticated asynchronous AI room design generation endpoints."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status
from supabase import AsyncClient

from app.ai.orchestration.service import (
    GenerationQueryService,
    GenerationSubmissionService,
)
from app.ai.orchestration.workflow import AIWorkflowRepository
from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.lifecycle import JobStatus
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.generations import (
    GenerationListResponse,
    GenerationStatusResponse,
    GenerationSubmitRequest,
    GenerationSubmitResponse,
)
from app.schemas.projects import SortOrder
from app.services.ai_cost_controls import AIRateLimitService

_rate_limiter = AIRateLimitService()

router = APIRouter(
    prefix="/projects/{project_id}/rooms/{room_id}/generations",
    tags=["ai-generations"],
)

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Authentication required."},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not permitted or consent required."},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Project, room, or generation not found."},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse, "description": "Validation or preference error."},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "AI disabled or dependency unavailable."},
}


def _apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _resolve_dispatcher(request: Request, settings: Settings) -> RedisJobDispatcher | None:
    disp = getattr(request.app.state, "job_dispatcher", None)
    if disp is not None:
        return disp
    if settings.is_redis_configured:
        return RedisJobDispatcher(settings=settings)
    return None


def _get_submission_service(
    request: Request,
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> GenerationSubmissionService:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    return GenerationSubmissionService(
        settings=settings,
        project_repository=ProjectRepository(db_client),
        room_repository=RoomRepository(db_client),
        persistence_repository=AIPersistenceRepository(
            settings=settings,
            user_client=db_client,
            http_client=http_client,
        ),
        workflow_repository=AIWorkflowRepository(
            settings=settings,
            user_client=db_client,
            http_client=http_client,
        ),
        job_repository=BackgroundJobRepository(
            settings=settings,
            user_client=db_client,
            http_client=http_client,
        ),
        dispatcher=_resolve_dispatcher(request, settings),
    )


def _get_query_service(
    request: Request,
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> GenerationQueryService:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    return GenerationQueryService(
        project_repository=ProjectRepository(db_client),
        room_repository=RoomRepository(db_client),
        workflow_repository=AIWorkflowRepository(
            settings=settings,
            user_client=db_client,
            http_client=http_client,
        ),
        job_repository=BackgroundJobRepository(
            settings=settings,
            user_client=db_client,
            http_client=http_client,
        ),
        dispatcher=_resolve_dispatcher(request, settings),
    )


@router.post(
    "",
    response_model=GenerationSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit an asynchronous AI room design generation request",
    description=(
        "Validates authorization, room photo revision, consent, interior style, spending ceilings, "
        "and idempotency before durably persisting the generation request, background job, and "
        "workflow record. Returns HTTP 202 Accepted without blocking on AI execution."
    ),
    responses={
        **_COMMON_ERRORS,
        status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Idempotency or source image conflict."},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse, "description": "Concurrency limit or spending ceiling reached."},
    },
)
async def submit_room_generation(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    payload: GenerationSubmitRequest,
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[GenerationSubmissionService, Depends(_get_submission_service)],
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key", description="Owner-scoped idempotency key (4-128 chars)."),
    ] = None,
) -> GenerationSubmitResponse:
    _apply_no_store(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    _rate_limiter.check_and_record(
        scope_key=f"submit:{current_user.user_id}",
        limit=settings.ai_rate_limit_submit_per_min,
        window_seconds=60,
    )
    result, _ = await service.submit_generation(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        request_body=payload,
        idempotency_key_header=idempotency_key,
    )
    return result


@router.get(
    "",
    response_model=GenerationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List room generation history",
    responses=_COMMON_ERRORS,
)
async def list_room_generations(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[GenerationQueryService, Depends(_get_query_service)],
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    sort_order: Annotated[SortOrder, Query()] = "desc",
) -> GenerationListResponse:
    _apply_no_store(response)
    return await service.list_generations(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        page=page,
        limit=limit,
        status_filter=status_filter,
        sort_order=sort_order,
    )


@router.get(
    "/{generation_id}",
    response_model=GenerationStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve generation workflow status",
    responses=_COMMON_ERRORS,
)
async def get_room_generation_status(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    generation_id: Annotated[UUID, Path(description="Target generation UUID.")],
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[GenerationQueryService, Depends(_get_query_service)],
) -> GenerationStatusResponse:
    _apply_no_store(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    _rate_limiter.check_and_record(
        scope_key=f"poll:{current_user.user_id}",
        limit=settings.ai_rate_limit_poll_per_min,
        window_seconds=60,
    )
    return await service.get_generation_status(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        generation_id=generation_id,
    )


@router.post(
    "/{generation_id}/cancel",
    response_model=GenerationStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a queued generation or request cooperative cancellation",
    responses={
        **_COMMON_ERRORS,
        status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Generation already completed or failed."},
    },
)
async def cancel_room_generation(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    generation_id: Annotated[UUID, Path(description="Target generation UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[GenerationQueryService, Depends(_get_query_service)],
) -> GenerationStatusResponse:
    _apply_no_store(response)
    return await service.cancel_generation(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        generation_id=generation_id,
    )
