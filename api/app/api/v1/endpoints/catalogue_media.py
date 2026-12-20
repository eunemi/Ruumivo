"""Restricted public catalogue media delivery boundary (PART 13.6).

Serves short-lived signed URLs solely for published products in effectively active
categories, active variants, ready media, and explicitly approved image rights.
Never exposes `storage_path`, `rights_status`, `source_reference`, or `uploaded_by`.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api.v1.endpoints.admin_media import get_catalogue_media_backend
from app.core.errors import ErrorResponse
from app.schemas.media import (
    PublicCategoryImageDeliveryResponse,
    PublicProductImagesDeliveryResponse,
)
from app.services.catalogue_images import CatalogueMediaBackend

router = APIRouter(prefix="/catalogue", tags=["catalogue-media-delivery"])

_PUBLIC_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


def _no_store(response: Response) -> None:
    # Signed URLs are short-lived bearer links; do not share via intermediary or Next.js image caches.
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


@router.get(
    "/products/{product_id}/images",
    response_model=PublicProductImagesDeliveryResponse,
    responses=_PUBLIC_ERRORS,
)
async def get_public_product_images(
    product_id: Annotated[UUID, Path()],
    response: Response,
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
    variant_id: Annotated[UUID | None, Query()] = None,
) -> PublicProductImagesDeliveryResponse:
    _no_store(response)
    return await backend.get_public_product_images(product_id, variant_id=variant_id)


@router.get(
    "/categories/{category_id}/image",
    response_model=PublicCategoryImageDeliveryResponse,
    responses=_PUBLIC_ERRORS,
)
async def get_public_category_image(
    category_id: Annotated[UUID, Path()],
    response: Response,
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> PublicCategoryImageDeliveryResponse:
    _no_store(response)
    return await backend.get_public_category_image(category_id)
