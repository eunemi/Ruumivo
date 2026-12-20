"""Protected FastAPI endpoints for Brand Management (PART 13.8)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.v1.endpoints.admin_media import _parse_bounded_multipart
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse, InvalidImageContentError
from app.dependencies.admin import require_permission
from app.integrations.supabase import create_storage_admin_supabase_client
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.brands_retailers import (
    BrandCreateRequest,
    BrandListResponse,
    BrandResponse,
    BrandUpdateRequest,
    LifecycleBody,
)
from app.services.brands_retailers import BrandRetailerBackend, SupabaseBrandRetailerRepository

router = APIRouter(prefix="/admin/brands", tags=["admin-brands"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_brand_retailer_backend(request: Request) -> BrandRetailerBackend:
    injected = getattr(request.app.state, "brand_retailer_backend", None)
    if injected is not None:
        return injected
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CATALOGUE_SERVICE_UNAVAILABLE",
            message="Catalogue database connection is not configured.",
            headers={"Cache-Control": "private, no-store"},
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabaseBrandRetailerRepository(client)


@router.get("", response_model=BrandListResponse, responses=_ERRORS)
async def list_brands(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=120)] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> BrandListResponse:
    _no_store(response)
    return await backend.list_brands(page=page, limit=limit, search=search, is_active=is_active)


@router.post("", response_model=BrandResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def create_brand(
    payload: BrandCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> BrandResponse:
    _no_store(response)
    return await backend.create_brand(actor_user_id=admin.user.user_id, payload=payload, request_id=get_current_request_id())


@router.get("/{brand_id}", response_model=BrandResponse, responses=_ERRORS)
async def get_brand(
    brand_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> BrandResponse:
    _no_store(response)
    return await backend.get_brand(brand_id)


@router.patch("/{brand_id}", response_model=BrandResponse, responses=_ERRORS)
async def update_brand(
    brand_id: Annotated[UUID, Path()],
    payload: BrandUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> BrandResponse:
    _no_store(response)
    return await backend.update_brand(actor_user_id=admin.user.user_id, brand_id=brand_id, payload=payload, request_id=get_current_request_id())


@router.post("/{brand_id}/archive", response_model=BrandResponse, responses=_ERRORS)
async def archive_brand(
    brand_id: Annotated[UUID, Path()],
    payload: LifecycleBody,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> BrandResponse:
    _no_store(response)
    return await backend.set_brand_active(
        actor_user_id=admin.user.user_id, brand_id=brand_id, is_active=False,
        expected_updated_at=payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
        request_id=get_current_request_id(),
    )


@router.post("/{brand_id}/restore", response_model=BrandResponse, responses=_ERRORS)
async def restore_brand(
    brand_id: Annotated[UUID, Path()],
    payload: LifecycleBody,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> BrandResponse:
    _no_store(response)
    return await backend.set_brand_active(
        actor_user_id=admin.user.user_id, brand_id=brand_id, is_active=True,
        expected_updated_at=payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
        request_id=get_current_request_id(),
    )


@router.get("/{brand_id}/products", responses=_ERRORS)
async def list_brand_products(
    brand_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> list[dict[str, Any]]:
    _no_store(response)
    return await backend.list_brand_products(brand_id)


@router.post("/{brand_id}/logo", responses=_ERRORS)
async def upload_brand_logo(
    brand_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> dict[str, Any]:
    _no_store(response)
    if not admin.has_permission("catalogue.media.manage"):
        raise AppError(status_code=status.HTTP_403_FORBIDDEN, code="ADMIN_PERMISSION_DENIED", message="catalogue.media.manage permission is required for logo uploads.", headers={"Cache-Control": "private, no-store"})
    files, fields = await _parse_bounded_multipart(request, max_files=1, max_fields=4)
    if not files:
        raise InvalidImageContentError(message="Provide a logo image in form field 'file'.")
    alt = fields.get("alt_text") or "Brand logo"
    return await backend.upload_logo(entity_type="brand", entity_id=brand_id, actor_user_id=admin.user.user_id, raw_bytes=files[0][1], alt_text=alt, request_id=get_current_request_id())


@router.delete("/{brand_id}/logo", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def delete_brand_logo(
    brand_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.brands.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> None:
    _no_store(response)
    if not admin.has_permission("catalogue.media.manage"):
        raise AppError(status_code=status.HTTP_403_FORBIDDEN, code="ADMIN_PERMISSION_DENIED", message="catalogue.media.manage permission is required.", headers={"Cache-Control": "private, no-store"})
    await backend.clear_logo(entity_type="brand", entity_id=brand_id, actor_user_id=admin.user.user_id, request_id=get_current_request_id())


@router.delete("/{brand_id}", status_code=status.HTTP_403_FORBIDDEN, responses=_ERRORS)
async def delete_brand_disabled(
    brand_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
) -> None:
    _no_store(response)
    _ = brand_id
    raise AppError(
        status_code=status.HTTP_403_FORBIDDEN,
        code="BRAND_DELETE_DISABLED",
        message="Permanent brand deletion is disabled. Use archive instead.",
        headers={"Cache-Control": "private, no-store"},
    )
