"""Protected FastAPI endpoints for Furniture Product & Variant Management (PART 13.5).

Static routes (`/options`) precede `/{product_id}`. Permanent product `DELETE`
stays disabled fail-closed pending approved `catalogue.products.delete` policy.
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
from app.schemas.catalogue import PublicationStatus
from app.schemas.products import (
    ProductClassificationsRequest,
    ProductCreateRequest,
    ProductDetailResponse,
    ProductLifecycleRequest,
    ProductListResponse,
    ProductLookupOptionsResponse,
    ProductSortField,
    ProductUpdateRequest,
    PublicationReadinessResponse,
    SortOrder,
    VariantCreateRequest,
    VariantResponse,
    VariantUpdateRequest,
)
from app.schemas.rooms import RoomType
from app.services.products import ProductBackend, SupabaseProductRepository

router = APIRouter(prefix="/admin/products", tags=["admin-products"])

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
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


async def get_product_backend(request: Request) -> ProductBackend:
    injected = getattr(request.app.state, "product_backend", None)
    if injected is not None:
        return injected
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CATALOGUE_SERVICE_UNAVAILABLE",
            message="Product database connection is not configured.",
            headers={"Cache-Control": "private, no-store"},
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabaseProductRepository(client)


@router.get("", response_model=ProductListResponse, responses=_COMMON_ERRORS)
async def list_admin_products(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=160)] = None,
    publication_status: Annotated[PublicationStatus | None, Query()] = None,
    category_id: Annotated[UUID | None, Query()] = None,
    brand_id: Annotated[UUID | None, Query()] = None,
    style_id: Annotated[UUID | None, Query()] = None,
    room_type: Annotated[RoomType | None, Query()] = None,
    has_active_variant: Annotated[bool | None, Query()] = None,
    sort_by: Annotated[ProductSortField, Query()] = "updated_at",
    sort_order: Annotated[SortOrder, Query()] = "desc",
) -> ProductListResponse:
    _no_store(response)
    return await backend.list_products(
        page=page,
        limit=limit,
        search=search,
        publication_status=publication_status,
        category_id=category_id,
        brand_id=brand_id,
        style_id=style_id,
        room_type=room_type,
        has_active_variant=has_active_variant,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/options", response_model=ProductLookupOptionsResponse, responses=_COMMON_ERRORS)
async def get_product_lookup_options(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductLookupOptionsResponse:
    _no_store(response)
    return await backend.get_lookup_options()


@router.post("", response_model=ProductDetailResponse, status_code=status.HTTP_201_CREATED, responses=_COMMON_ERRORS)
async def create_admin_product(
    payload: ProductCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.products.create"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.create_product(
        actor_user_id=admin.user.user_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/{product_id}", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def get_admin_product(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.get_product(product_id)


@router.patch("/{product_id}", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def update_admin_product(
    product_id: Annotated[UUID, Path()],
    payload: ProductUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.update_product(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.put("/{product_id}/classifications", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def update_product_classifications(
    product_id: Annotated[UUID, Path()],
    payload: ProductClassificationsRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.replace_classifications(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/{product_id}/publication-readiness", response_model=PublicationReadinessResponse, responses=_COMMON_ERRORS)
async def get_product_publication_readiness(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> PublicationReadinessResponse:
    _no_store(response)
    return await backend.get_readiness(product_id)


@router.post("/{product_id}/publish", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def publish_admin_product(
    product_id: Annotated[UUID, Path()],
    payload: ProductLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.products.publish"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.transition_status(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        target_status="published",
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/{product_id}/unpublish", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def unpublish_admin_product(
    product_id: Annotated[UUID, Path()],
    payload: ProductLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.products.publish"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.transition_status(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        target_status="draft",
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/{product_id}/archive", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def archive_admin_product(
    product_id: Annotated[UUID, Path()],
    payload: ProductLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.products.archive"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.transition_status(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        target_status="archived",
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/{product_id}/restore", response_model=ProductDetailResponse, responses=_COMMON_ERRORS)
async def restore_admin_product(
    product_id: Annotated[UUID, Path()],
    payload: ProductLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.products.archive"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> ProductDetailResponse:
    _no_store(response)
    return await backend.transition_status(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        target_status="draft",
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.delete("/{product_id}", status_code=status.HTTP_403_FORBIDDEN, responses=_COMMON_ERRORS)
async def delete_admin_product(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
) -> None:
    _no_store(response)
    _ = product_id
    raise AppError(
        status_code=status.HTTP_403_FORBIDDEN,
        code="PRODUCT_DELETE_DISABLED",
        message="Permanent product deletion is disabled. Use archive instead.",
        headers={"Cache-Control": "private, no-store"},
    )


# ---------------------------------------------------------------------------
# Nested Variant Management Endpoints
# ---------------------------------------------------------------------------
@router.get("/{product_id}/variants", response_model=list[VariantResponse], responses=_COMMON_ERRORS)
async def list_product_variants(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> list[VariantResponse]:
    _no_store(response)
    return await backend.list_variants(product_id)


@router.post("/{product_id}/variants", response_model=VariantResponse, status_code=status.HTTP_201_CREATED, responses=_COMMON_ERRORS)
async def create_product_variant(
    product_id: Annotated[UUID, Path()],
    payload: VariantCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.variants.manage"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> VariantResponse:
    _no_store(response)
    return await backend.create_variant(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/{product_id}/variants/{variant_id}", response_model=VariantResponse, responses=_COMMON_ERRORS)
async def get_product_variant(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> VariantResponse:
    _no_store(response)
    return await backend.get_variant(product_id, variant_id)


@router.patch("/{product_id}/variants/{variant_id}", response_model=VariantResponse, responses=_COMMON_ERRORS)
async def update_product_variant(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    payload: VariantUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.variants.manage"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> VariantResponse:
    _no_store(response)
    return await backend.update_variant(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        variant_id=variant_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.delete("/{product_id}/variants/{variant_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_COMMON_ERRORS)
async def delete_product_variant(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.variants.manage"))],
    backend: Annotated[ProductBackend, Depends(get_product_backend)],
) -> None:
    _no_store(response)
    await backend.delete_variant(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        variant_id=variant_id,
        request_id=get_current_request_id(),
    )
