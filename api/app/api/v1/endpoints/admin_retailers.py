"""Protected FastAPI endpoints for Retailer & Domain Management (PART 13.8)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.v1.endpoints.admin_brands import get_brand_retailer_backend
from app.api.v1.endpoints.admin_media import _parse_bounded_multipart
from app.core.errors import AppError, ErrorResponse, InvalidImageContentError
from app.dependencies.admin import require_permission
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.brands_retailers import (
    LifecycleBody,
    RetailerCreateRequest,
    RetailerDomainCreateRequest,
    RetailerDomainResponse,
    RetailerDomainUpdateRequest,
    RetailerListResponse,
    RetailerResponse,
    RetailerUpdateRequest,
)
from app.services.brands_retailers import BrandRetailerBackend

router = APIRouter(prefix="/admin/retailers", tags=["admin-retailers"])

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


@router.get("", response_model=RetailerListResponse, responses=_ERRORS)
async def list_retailers(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=120)] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> RetailerListResponse:
    _no_store(response)
    return await backend.list_retailers(page=page, limit=limit, search=search, is_active=is_active)


@router.post("", response_model=RetailerResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def create_retailer(
    payload: RetailerCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerResponse:
    _no_store(response)
    return await backend.create_retailer(actor_user_id=admin.user.user_id, payload=payload, request_id=get_current_request_id())


@router.get("/{retailer_id}", response_model=RetailerResponse, responses=_ERRORS)
async def get_retailer(
    retailer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerResponse:
    _no_store(response)
    return await backend.get_retailer(retailer_id)


@router.patch("/{retailer_id}", response_model=RetailerResponse, responses=_ERRORS)
async def update_retailer(
    retailer_id: Annotated[UUID, Path()],
    payload: RetailerUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerResponse:
    _no_store(response)
    return await backend.update_retailer(actor_user_id=admin.user.user_id, retailer_id=retailer_id, payload=payload, request_id=get_current_request_id())


@router.post("/{retailer_id}/archive", response_model=RetailerResponse, responses=_ERRORS)
async def archive_retailer(
    retailer_id: Annotated[UUID, Path()],
    payload: LifecycleBody,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerResponse:
    _no_store(response)
    return await backend.set_retailer_active(
        actor_user_id=admin.user.user_id, retailer_id=retailer_id, is_active=False,
        expected_updated_at=payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
        request_id=get_current_request_id(),
    )


@router.post("/{retailer_id}/restore", response_model=RetailerResponse, responses=_ERRORS)
async def restore_retailer(
    retailer_id: Annotated[UUID, Path()],
    payload: LifecycleBody,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerResponse:
    _no_store(response)
    return await backend.set_retailer_active(
        actor_user_id=admin.user.user_id, retailer_id=retailer_id, is_active=True,
        expected_updated_at=payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
        request_id=get_current_request_id(),
    )


@router.get("/{retailer_id}/offers", responses=_ERRORS)
async def list_retailer_offers(
    retailer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> list[dict[str, Any]]:
    _no_store(response)
    return await backend.list_retailer_offers(retailer_id)


@router.get("/{retailer_id}/domains", response_model=list[RetailerDomainResponse], responses=_ERRORS)
async def list_retailer_domains(
    retailer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> list[RetailerDomainResponse]:
    _no_store(response)
    return await backend.list_retailer_domains(retailer_id)


@router.post("/{retailer_id}/domains", response_model=RetailerDomainResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def add_retailer_domain(
    retailer_id: Annotated[UUID, Path()],
    payload: RetailerDomainCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerDomainResponse:
    _no_store(response)
    return await backend.add_retailer_domain(actor_user_id=admin.user.user_id, retailer_id=retailer_id, payload=payload, request_id=get_current_request_id())


@router.patch("/{retailer_id}/domains/{domain_id}", response_model=RetailerDomainResponse, responses=_ERRORS)
async def update_retailer_domain(
    retailer_id: Annotated[UUID, Path()],
    domain_id: Annotated[UUID, Path()],
    payload: RetailerDomainUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> RetailerDomainResponse:
    _no_store(response)
    if payload.action == "approve":
        # Fail closed until separately approved `catalogue.retailers.approve_domains` exists.
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="DOMAIN_APPROVAL_DISABLED",
            message="Domain approval is disabled until catalogue.retailers.approve_domains permission is approved.",
            headers={"Cache-Control": "private, no-store"},
        )
    return await backend.revoke_retailer_domain(actor_user_id=admin.user.user_id, retailer_id=retailer_id, domain_id=domain_id, request_id=get_current_request_id())


@router.post("/{retailer_id}/logo", responses=_ERRORS)
async def upload_retailer_logo(
    retailer_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> dict[str, Any]:
    _no_store(response)
    if not admin.has_permission("catalogue.media.manage"):
        raise AppError(status_code=status.HTTP_403_FORBIDDEN, code="ADMIN_PERMISSION_DENIED", message="catalogue.media.manage permission is required for logo uploads.", headers={"Cache-Control": "private, no-store"})
    files, fields = await _parse_bounded_multipart(request, max_files=1, max_fields=4)
    if not files:
        raise InvalidImageContentError(message="Provide a logo image in form field 'file'.")
    alt = fields.get("alt_text") or "Retailer logo"
    return await backend.upload_logo(entity_type="retailer", entity_id=retailer_id, actor_user_id=admin.user.user_id, raw_bytes=files[0][1], alt_text=alt, request_id=get_current_request_id())


@router.delete("/{retailer_id}/logo", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def delete_retailer_logo(
    retailer_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.retailers.manage"))],
    backend: Annotated[BrandRetailerBackend, Depends(get_brand_retailer_backend)],
) -> None:
    _no_store(response)
    if not admin.has_permission("catalogue.media.manage"):
        raise AppError(status_code=status.HTTP_403_FORBIDDEN, code="ADMIN_PERMISSION_DENIED", message="catalogue.media.manage permission is required.", headers={"Cache-Control": "private, no-store"})
    await backend.clear_logo(entity_type="retailer", entity_id=retailer_id, actor_user_id=admin.user.user_id, request_id=get_current_request_id())


@router.delete("/{retailer_id}", status_code=status.HTTP_403_FORBIDDEN, responses=_ERRORS)
async def delete_retailer_disabled(
    retailer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
) -> None:
    _no_store(response)
    _ = retailer_id
    raise AppError(
        status_code=status.HTTP_403_FORBIDDEN,
        code="RETAILER_DELETE_DISABLED",
        message="Permanent retailer deletion is disabled. Use archive instead.",
        headers={"Cache-Control": "private, no-store"},
    )
