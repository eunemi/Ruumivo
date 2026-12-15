"""Authenticated, RLS-scoped Room Management API endpoints (/api/v1/projects/{project_id}/rooms)."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from supabase import AsyncClient

from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.projects import SortOrder
from app.schemas.rooms import (
    RoomCreate,
    RoomListResponse,
    RoomResponse,
    RoomSortField,
    RoomType,
    RoomUpdate,
)
from app.services.rooms import RoomService

router = APIRouter(prefix="/projects/{project_id}/rooms", tags=["rooms"])

_AUTH_AND_COMMON_RESPONSES: dict[int | str, dict[str, Any]] = {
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
        "description": "Parent project or target room was not found or is inaccessible.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid path, query, style, budget, or request body parameters.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Authentication or database service is temporarily unavailable.",
    },
}

_MUTATION_WITH_CONFLICT_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_AUTH_AND_COMMON_RESPONSES,
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "Parent project lifecycle conflict or room dependency conflict.",
    },
}


def _apply_private_cache_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _get_room_service(
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> RoomService:
    return RoomService(RoomRepository(db_client), ProjectRepository(db_client))


@router.post(
    "",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a room in a project",
    description=(
        "Creates a room inside an owned non-archived (`draft` or `active`) project under RLS. "
        "Validates supported `room_type`, non-negative `budget_min`/`budget_max` bounds, currency, "
        "and active `preferred_style_id` selection while rejecting client-controlled fields."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def create_room(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    payload: RoomCreate,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomService, Depends(_get_room_service)],
) -> RoomResponse:
    """Creates a room inside an authenticated user's project."""
    _apply_private_cache_headers(response)
    return await service.create_room(
        user_id=current_user.user_id,
        project_id=project_id,
        payload=payload,
    )


@router.get(
    "",
    response_model=RoomListResponse,
    status_code=status.HTTP_200_OK,
    summary="List rooms for a project",
    description=(
        "Returns paginated, filtered, and sorted rooms belonging to an owned project "
        "(read access permitted across draft, active, and archived projects)."
    ),
    responses=_AUTH_AND_COMMON_RESPONSES,
)
async def list_rooms(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomService, Depends(_get_room_service)],
    page: Annotated[
        int,
        Query(ge=1, le=10000, description="1-based page number (default 1)."),
    ] = 1,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Items per page (default 20, max 100)."),
    ] = 20,
    room_type: Annotated[
        RoomType | None,
        Query(description="Optional room category filter."),
    ] = None,
    sort_by: Annotated[
        RoomSortField,
        Query(description="Sortable column: updated_at, created_at, or name."),
    ] = "updated_at",
    sort_order: Annotated[
        SortOrder,
        Query(description="Sort direction: asc or desc."),
    ] = "desc",
) -> RoomListResponse:
    """Lists rooms within a single caller-owned project."""
    _apply_private_cache_headers(response)
    return await service.list_rooms(
        user_id=current_user.user_id,
        project_id=project_id,
        page=page,
        limit=limit,
        room_type=room_type,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{room_id}",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Get room details",
    description=(
        "Retrieves a single room within an owned project. Returns 404 when either resource is "
        "missing, belongs to another user, or does not match the specified parent project."
    ),
    responses=_AUTH_AND_COMMON_RESPONSES,
)
async def get_room(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomService, Depends(_get_room_service)],
) -> RoomResponse:
    """Retrieves permitted fields for one room belonging to an owned project."""
    _apply_private_cache_headers(response)
    return await service.get_room(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )


@router.patch(
    "/{room_id}",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Partially update a room",
    description=(
        "Updates `name`, `room_type`, `preferred_style_id`, `budget_min`, `budget_max`, "
        "`currency`, or `design_notes` inside an owned non-archived project. Preserves historical "
        "inactive styles unless reassigned and enforces combined `budget_max >= budget_min`."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def update_room(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    payload: RoomUpdate,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomService, Depends(_get_room_service)],
) -> RoomResponse:
    """Applies partial updates under parent project ownership, lifecycle, and budget rules."""
    _apply_private_cache_headers(response)
    return await service.update_room(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        payload=payload,
    )


@router.delete(
    "/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an eligible room",
    description=(
        "Atomically deletes a room belonging to an owned non-archived project only when no uploaded "
        "image (`original_image_path IS NULL`) or dependent asset blocks removal."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def delete_room(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomService, Depends(_get_room_service)],
) -> Response:
    """Atomically deletes an eligible room and returns 204 No Content."""
    await service.delete_room(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
        },
    )
