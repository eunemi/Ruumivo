"""Authenticated generated interior design retrieval and signed image URL endpoints."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from supabase import AsyncClient

from app.ai.orchestration.service import DesignRetrievalApiService
from app.ai.orchestration.workflow import AIWorkflowRepository
from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.storage import RoomImageStorageGateway
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.designs import (
    DesignComparisonResponse,
    DesignSourceImageUrlResponse,
    GeneratedDesignDetailResponse,
    GeneratedDesignImageUrlResponse,
    GeneratedDesignListResponse,
)
from app.services.design_persistence import GeneratedDesignRetrievalService

router = APIRouter(
    prefix="/projects/{project_id}/rooms/{room_id}/designs",
    tags=["generated-designs"],
)

_DESIGN_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Authentication required."},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Forbidden."},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Project, room, or publishable design not found."},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse, "description": "Invalid UUID or query parameters."},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "Database or storage unavailable."},
}


def _apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _get_design_service(
    request: Request,
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> DesignRetrievalApiService:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    project_repo = ProjectRepository(db_client)
    room_repo = RoomRepository(db_client)
    persistence_repo = AIPersistenceRepository(
        settings=settings,
        user_client=db_client,
        http_client=http_client,
    )
    wf_repo = AIWorkflowRepository(
        settings=settings,
        user_client=db_client,
        http_client=http_client,
    )
    storage = GeneratedDesignStorageGateway(
        settings=settings,
        http_client=http_client,
    )
    retrieval = GeneratedDesignRetrievalService(
        settings=settings,
        repository=persistence_repo,
        storage=storage,
        project_repository=project_repo,
    )
    room_image_storage = RoomImageStorageGateway(
        settings=settings,
        http_client=http_client,
    )
    return DesignRetrievalApiService(
        project_repository=project_repo,
        room_repository=room_repo,
        workflow_repository=wf_repo,
        retrieval_service=retrieval,
        room_image_storage=room_image_storage,
        room_image_signed_url_ttl_seconds=settings.room_image_signed_url_ttl_seconds,
    )


@router.get(
    "",
    response_model=GeneratedDesignListResponse,
    status_code=status.HTTP_200_OK,
    summary="List available generated designs for a room",
    responses=_DESIGN_ERRORS,
)
async def list_room_designs(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[DesignRetrievalApiService, Depends(_get_design_service)],
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> GeneratedDesignListResponse:
    _apply_no_store(response)
    return await service.list_designs(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        page=page,
        limit=limit,
    )


@router.get(
    "/{design_id}",
    response_model=GeneratedDesignDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve metadata for an available generated design",
    responses=_DESIGN_ERRORS,
)
async def get_room_design_detail(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    design_id: Annotated[UUID, Path(description="Target generated design UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[DesignRetrievalApiService, Depends(_get_design_service)],
) -> GeneratedDesignDetailResponse:
    _apply_no_store(response)
    return await service.get_design_detail(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        design_id=design_id,
    )


@router.get(
    "/{design_id}/image",
    response_model=GeneratedDesignImageUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a short-lived signed URL for an available generated design image",
    responses=_DESIGN_ERRORS,
)
async def get_room_design_image(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    design_id: Annotated[UUID, Path(description="Target generated design UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[DesignRetrievalApiService, Depends(_get_design_service)],
) -> GeneratedDesignImageUrlResponse:
    _apply_no_store(response)
    return await service.get_design_image_url(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        design_id=design_id,
    )


@router.get(
    "/{design_id}/comparison",
    response_model=DesignComparisonResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve comparison metadata and exact historical source revision for a generated design",
    description=(
        "Verifies caller ownership, room membership, and publishable design state, then returns "
        "design metadata, safe geometry evaluation categories, and the exact immutable "
        "`source_image_version_id` photograph metadata / short-TTL signed URL (never substituting "
        "the room's latest photograph if historical media is deleted or missing)."
    ),
    responses=_DESIGN_ERRORS,
)
async def get_room_design_comparison(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    design_id: Annotated[UUID, Path(description="Target generated design UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[DesignRetrievalApiService, Depends(_get_design_service)],
) -> DesignComparisonResponse:
    _apply_no_store(response)
    return await service.get_design_comparison(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        design_id=design_id,
    )


@router.get(
    "/{design_id}/source-image",
    response_model=DesignSourceImageUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh short-lived signed URL for a design's exact historical source photograph revision",
    responses=_DESIGN_ERRORS,
)
async def get_room_design_source_image(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    design_id: Annotated[UUID, Path(description="Target generated design UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[DesignRetrievalApiService, Depends(_get_design_service)],
) -> DesignSourceImageUrlResponse:
    _apply_no_store(response)
    return await service.get_design_source_image_url(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        design_id=design_id,
    )
