"""Authenticated, RLS-scoped Project Management API endpoints (/api/v1/projects)."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from supabase import AsyncClient

from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.repositories.projects import ProjectRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.projects import (
    ProjectCreate,
    ProjectListResponse,
    ProjectResponse,
    ProjectSortField,
    ProjectStatus,
    ProjectUpdate,
    SortOrder,
)
from app.services.projects import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])

_AUTH_AND_COMMON_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Authentication credentials missing, expired, or invalid.",
    },
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Verified token does not hold an authenticated user role.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid path, query, or request body parameters.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Authentication or database service is temporarily unavailable.",
    },
}

_SINGLE_RESOURCE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_AUTH_AND_COMMON_RESPONSES,
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Project was not found or is inaccessible to the caller.",
    },
}

_MUTATION_WITH_CONFLICT_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_SINGLE_RESOURCE_RESPONSES,
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "Project lifecycle state or dependent-resource conflict.",
    },
}


def _apply_private_cache_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _get_project_service(
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> ProjectService:
    return ProjectService(ProjectRepository(db_client))


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project",
    description=(
        "Creates a project owned strictly by the authenticated user in `draft` status. "
        "Rejects client-supplied `user_id`, `id`, `status`, timestamps, or unknown fields."
    ),
    responses=_AUTH_AND_COMMON_RESPONSES,
)
async def create_project(
    payload: ProjectCreate,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> ProjectResponse:
    """Creates an authenticated user project under PostgreSQL RLS."""
    _apply_private_cache_headers(response)
    return await service.create_project(user_id=current_user.user_id, payload=payload)


@router.get(
    "",
    response_model=ProjectListResponse,
    status_code=status.HTTP_200_OK,
    summary="List authenticated user projects",
    description=(
        "Returns paginated, filtered, and sorted projects owned by the authenticated user. "
        "Supports `status`, safe literal substring `search` on `title`, and offset pagination "
        "(default `updated_at desc`, tie-broken deterministically by `id`)."
    ),
    responses=_AUTH_AND_COMMON_RESPONSES,
)
async def list_projects(
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
    page: Annotated[
        int,
        Query(ge=1, le=10000, description="1-based page number (default 1)."),
    ] = 1,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Items per page (default 20, max 100)."),
    ] = 20,
    project_status: Annotated[
        ProjectStatus | None,
        Query(alias="status", description="Optional status filter: draft, active, or archived."),
    ] = None,
    search: Annotated[
        str | None,
        Query(
            max_length=120,
            description="Case-insensitive literal title substring filter (wildcards escaped).",
        ),
    ] = None,
    sort_by: Annotated[
        ProjectSortField,
        Query(description="Sortable column: updated_at, created_at, or title."),
    ] = "updated_at",
    sort_order: Annotated[
        SortOrder,
        Query(description="Sort direction: asc or desc."),
    ] = "desc",
) -> ProjectListResponse:
    """Lists caller-owned projects with database-level filtering and pagination."""
    _apply_private_cache_headers(response)
    return await service.list_projects(
        user_id=current_user.user_id,
        page=page,
        limit=limit,
        status=project_status,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Get project details",
    description="Retrieves a single project owned by the caller. Returns 404 if missing or inaccessible.",
    responses=_SINGLE_RESOURCE_RESPONSES,
)
async def get_project(
    project_id: Annotated[UUID, Path(description="Target project UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> ProjectResponse:
    """Retrieves permitted fields for one caller-owned project."""
    _apply_private_cache_headers(response)
    return await service.get_project(user_id=current_user.user_id, project_id=project_id)


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Partially update a project",
    description=(
        "Updates `title`, `description` (explicit `null` clears), or valid lifecycle `status` "
        "(`draft -> active|archived`, `active -> archived`). Archived projects are read-only and must "
        "use `POST /restore`. Rejects empty payloads, unknown fields, and unsupported transitions."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def update_project(
    project_id: Annotated[UUID, Path(description="Target project UUID.")],
    payload: ProjectUpdate,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> ProjectResponse:
    """Applies partial updates under ownership and lifecycle concurrency checks."""
    _apply_private_cache_headers(response)
    return await service.update_project(
        user_id=current_user.user_id,
        project_id=project_id,
        payload=payload,
    )


@router.post(
    "/{project_id}/archive",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive a project",
    description=(
        "Transitions a `draft` or `active` project to `archived` without removing rooms or "
        "image references. Repeated archive calls on already archived projects are safe and idempotent."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def archive_project(
    project_id: Annotated[UUID, Path(description="Target project UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> ProjectResponse:
    """Archives an owned project while retaining all associated records."""
    _apply_private_cache_headers(response)
    return await service.archive_project(user_id=current_user.user_id, project_id=project_id)


@router.post(
    "/{project_id}/restore",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore an archived project",
    description=(
        "Restores an `archived` project strictly to `active` status (prior status is not tracked "
        "in the initial schema). Returns 409 conflict when the project is not archived."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def restore_project(
    project_id: Annotated[UUID, Path(description="Target project UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> ProjectResponse:
    """Restores an archived owned project to active status."""
    _apply_private_cache_headers(response)
    return await service.restore_project(user_id=current_user.user_id, project_id=project_id)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Permanently delete an empty project",
    description=(
        "Atomically deletes an owned project only when it contains zero dependent rooms via "
        "`public.delete_empty_project`. Returns HTTP 409 when rooms exist and recommends archiving."
    ),
    responses=_MUTATION_WITH_CONFLICT_RESPONSES,
)
async def delete_project(
    project_id: Annotated[UUID, Path(description="Target project UUID.")],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ProjectService, Depends(_get_project_service)],
) -> Response:
    """Atomically deletes an eligible empty project and returns 204 No Content."""
    await service.delete_project(user_id=current_user.user_id, project_id=project_id)
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
        },
    )
