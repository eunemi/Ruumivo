"""Protected FastAPI endpoints for Furniture Category & Subcategory Management (PART 13.4).

Static routes (`/tree`, `/reorder`) are strictly declared BEFORE `/{category_id}`.
Permanent deletion remains intentionally disabled until a dedicated permission exists.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse
from app.dependencies.admin import require_permission
from app.integrations.supabase import create_storage_admin_supabase_client
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.categories import (
    CategoryCreateRequest,
    CategoryLifecycleRequest,
    CategoryLifecycleResponse,
    CategoryListResponse,
    CategoryReorderRequest,
    CategoryReorderResponse,
    CategoryResponse,
    CategorySortField,
    CategoryTreeResponse,
    CategoryUpdateRequest,
    SortOrder,
)
from app.services.categories import CategoryBackend, SupabaseCategoryRepository

router = APIRouter(prefix="/admin/categories", tags=["admin-categories"])

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse, "description": "Invalid hierarchy or input."},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Authentication required."},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Insufficient permission."},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Category not found."},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Duplicate slug or edit conflict."},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "Service unavailable."},
}


def _apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_category_backend(request: Request) -> CategoryBackend:
    injected = getattr(request.app.state, "category_backend", None)
    if injected is not None:
        return injected
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CATALOGUE_SERVICE_UNAVAILABLE",
            message="Category database connection is not configured.",
            headers={"Cache-Control": "private, no-store"},
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabaseCategoryRepository(client)


@router.get(
    "",
    response_model=CategoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List furniture categories with search, filters, pagination, and actual stats",
    responses=_COMMON_ERRORS,
)
async def list_admin_categories(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=120)] = None,
    is_active: Annotated[bool | None, Query()] = None,
    parent_id: Annotated[UUID | None, Query()] = None,
    root_only: Annotated[bool, Query()] = False,
    sort_by: Annotated[CategorySortField, Query()] = "sort_order",
    sort_order: Annotated[SortOrder, Query()] = "asc",
) -> CategoryListResponse:
    _apply_no_store(response)
    return await backend.list_categories(
        page=page,
        limit=limit,
        search=search,
        is_active=is_active,
        parent_id=parent_id,
        root_only=root_only,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/tree",
    response_model=CategoryTreeResponse,
    status_code=status.HTTP_200_OK,
    summary="Get hierarchical category tree (depth <= 3) preserving matching ancestors",
    responses=_COMMON_ERRORS,
)
async def get_admin_category_tree(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> CategoryTreeResponse:
    _apply_no_store(response)
    return await backend.get_tree(search=search, is_active=is_active)


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a root category or subcategory",
    responses=_COMMON_ERRORS,
)
async def create_admin_category(
    payload: CategoryCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.create"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryResponse:
    _apply_no_store(response)
    return await backend.create_category(
        actor_user_id=admin.user.user_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post(
    "/reorder",
    response_model=CategoryReorderResponse,
    status_code=status.HTTP_200_OK,
    summary="Atomically reorder sibling categories within a parent scope",
    responses=_COMMON_ERRORS,
)
async def reorder_admin_categories(
    payload: CategoryReorderRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.update"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryReorderResponse:
    _apply_no_store(response)
    return await backend.reorder_categories(
        actor_user_id=admin.user.user_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get(
    "/{category_id}",
    response_model=CategoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch single furniture category with direct and subtree product counts",
    responses=_COMMON_ERRORS,
)
async def get_admin_category(
    category_id: Annotated[UUID, Path(description="Category UUID.")],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryResponse:
    _apply_no_store(response)
    return await backend.get_category(category_id)


@router.patch(
    "/{category_id}",
    response_model=CategoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Update category metadata, explicit slug, parent move, or sort order",
    responses=_COMMON_ERRORS,
)
async def update_admin_category(
    category_id: Annotated[UUID, Path(description="Category UUID.")],
    payload: CategoryUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.update"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryResponse:
    _apply_no_store(response)
    if "is_active" in payload.model_fields_set and payload.is_active is False:
        if not admin.has_permission("catalogue.categories.archive"):
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="ADMIN_PERMISSION_DENIED",
                message="Archiving categories requires catalogue.categories.archive permission.",
                headers={"Cache-Control": "private, no-store"},
            )
    return await backend.update_category(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post(
    "/{category_id}/archive",
    response_model=CategoryLifecycleResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive a category (preserves products and descendants' stored active flags)",
    responses=_COMMON_ERRORS,
)
async def archive_admin_category(
    category_id: Annotated[UUID, Path(description="Category UUID.")],
    payload: CategoryLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.archive"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryLifecycleResponse:
    _apply_no_store(response)
    return await backend.set_category_active(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        is_active=False,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post(
    "/{category_id}/restore",
    response_model=CategoryLifecycleResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore an archived category without reactivating independently inactive descendants",
    responses=_COMMON_ERRORS,
)
async def restore_admin_category(
    category_id: Annotated[UUID, Path(description="Category UUID.")],
    payload: CategoryLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.update"))],
    backend: Annotated[CategoryBackend, Depends(get_category_backend)],
) -> CategoryLifecycleResponse:
    _apply_no_store(response)
    return await backend.set_category_active(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        is_active=True,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_403_FORBIDDEN,
    summary="Disabled fail-closed: permanent category deletion awaits approved permission & policy",
    responses=_COMMON_ERRORS,
)
async def delete_admin_category(
    category_id: Annotated[UUID, Path(description="Category UUID.")],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
) -> None:
    _apply_no_store(response)
    _ = category_id
    raise AppError(
        status_code=status.HTTP_403_FORBIDDEN,
        code="CATEGORY_DELETE_DISABLED",
        message="Permanent category deletion is disabled. Use archive instead.",
        headers={"Cache-Control": "private, no-store"},
    )
