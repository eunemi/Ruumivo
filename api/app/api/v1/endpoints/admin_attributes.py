"""Protected FastAPI endpoints for Furniture Attributes Management (PART 13.7)."""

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
from app.schemas.attributes_offers import (
    AttributeDefinitionCreateRequest,
    AttributeDefinitionListResponse,
    AttributeDefinitionResponse,
    AttributeDefinitionUpdateRequest,
    AttributeValueResponse,
    AttributeValuesReplaceRequest,
    CategoryAttributesReplaceRequest,
    EffectiveCategoryAttributeResponse,
)
from app.schemas.catalogue import AttributeDataType
from app.services.attributes_offers import (
    AttributesOffersBackend,
    SupabaseAttributesOffersRepository,
)

router = APIRouter(prefix="/admin", tags=["admin-attributes"])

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


async def get_attr_offer_backend(request: Request) -> AttributesOffersBackend:
    injected = getattr(request.app.state, "attributes_offers_backend", None)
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
    return SupabaseAttributesOffersRepository(client)


@router.get("/attributes", response_model=AttributeDefinitionListResponse, responses=_ERRORS)
async def list_attributes(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=120)] = None,
    data_type: Annotated[AttributeDataType | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> AttributeDefinitionListResponse:
    _no_store(response)
    return await backend.list_attributes(
        page=page, limit=limit, search=search, data_type=data_type, is_active=is_active
    )


@router.post("/attributes", response_model=AttributeDefinitionResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def create_attribute(
    payload: AttributeDefinitionCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.attributes.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> AttributeDefinitionResponse:
    _no_store(response)
    return await backend.create_attribute(
        actor_user_id=admin.user.user_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/attributes/{attribute_id}", response_model=AttributeDefinitionResponse, responses=_ERRORS)
async def get_attribute(
    attribute_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> AttributeDefinitionResponse:
    _no_store(response)
    return await backend.get_attribute(attribute_id)


@router.patch("/attributes/{attribute_id}", response_model=AttributeDefinitionResponse, responses=_ERRORS)
async def update_attribute(
    attribute_id: Annotated[UUID, Path()],
    payload: AttributeDefinitionUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.attributes.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> AttributeDefinitionResponse:
    _no_store(response)
    return await backend.update_attribute(
        actor_user_id=admin.user.user_id,
        attribute_id=attribute_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/categories/{category_id}/attributes", response_model=list[EffectiveCategoryAttributeResponse], responses=_ERRORS)
async def get_category_attributes(
    category_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[EffectiveCategoryAttributeResponse]:
    _no_store(response)
    return await backend.get_category_attributes(category_id)


@router.put("/categories/{category_id}/attributes", response_model=list[EffectiveCategoryAttributeResponse], responses=_ERRORS)
async def replace_category_attributes(
    category_id: Annotated[UUID, Path()],
    payload: CategoryAttributesReplaceRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.attributes.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[EffectiveCategoryAttributeResponse]:
    _no_store(response)
    return await backend.replace_category_attributes(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/products/{product_id}/attributes", response_model=list[AttributeValueResponse], responses=_ERRORS)
async def get_product_attributes(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[AttributeValueResponse]:
    _no_store(response)
    return await backend.get_product_attributes(product_id)


@router.put("/products/{product_id}/attributes", response_model=list[AttributeValueResponse], responses=_ERRORS)
async def replace_product_attributes(
    product_id: Annotated[UUID, Path()],
    payload: AttributeValuesReplaceRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.attributes.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[AttributeValueResponse]:
    _no_store(response)
    return await backend.replace_product_attributes(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/products/{product_id}/variants/{variant_id}/attributes", response_model=list[AttributeValueResponse], responses=_ERRORS)
async def get_variant_attributes(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[AttributeValueResponse]:
    _no_store(response)
    return await backend.get_variant_attributes(product_id, variant_id)


@router.put("/products/{product_id}/variants/{variant_id}/attributes", response_model=list[AttributeValueResponse], responses=_ERRORS)
async def replace_variant_attributes(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    payload: AttributeValuesReplaceRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.attributes.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[AttributeValueResponse]:
    _no_store(response)
    return await backend.replace_variant_attributes(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        variant_id=variant_id,
        payload=payload,
        request_id=get_current_request_id(),
    )
