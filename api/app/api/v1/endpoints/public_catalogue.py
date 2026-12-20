"""Read-only Public Furniture Catalogue API endpoints (PART 13.9).

No authentication required. Returns exclusively public-safe Pydantic contracts
enforcing publication eligibility, effective category visibility, rights-gated
media signing, verified-domain outbound links, and per-currency price summaries.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse
from app.integrations.supabase import create_storage_admin_supabase_client
from app.schemas.attributes_offers import SupportedCurrency
from app.schemas.public_catalogue import (
    PublicBrandListResponse,
    PublicBudgetRangeKey,
    PublicCatalogueCollectionsResponse,
    PublicCatalogueSort,
    PublicCategoryDetailResponse,
    PublicCategoryListResponse,
    PublicProductListResponse,
    PublicProductSummaryResponse,
    PublicStyleListResponse,
)
from app.schemas.rooms import RoomType
from app.services.public_catalogue import (
    PublicCatalogueBackend,
    SupabasePublicCatalogueRepository,
)

router = APIRouter(prefix="/catalogue", tags=["public-catalogue"])

_PUBLIC_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}

_SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"


def _no_store_signed(response: Response) -> None:
    """Short-lived signed Storage URLs must never enter shared CDN or optimizer caches."""
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _public_cache(response: Response) -> None:
    """Explicitly public-safe responses containing ZERO signed URLs or private fields."""
    response.headers["Cache-Control"] = "public, max-age=60, s-maxage=120"


async def get_public_catalogue_backend(request: Request) -> PublicCatalogueBackend:
    injected = getattr(request.app.state, "public_catalogue_backend", None)
    if injected is not None:
        return injected
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CATALOGUE_SERVICE_UNAVAILABLE",
            message="Public furniture catalogue service is not configured.",
            headers={"Cache-Control": "private, no-store"},
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabasePublicCatalogueRepository(client)


@router.get("/categories", response_model=PublicCategoryListResponse, responses=_PUBLIC_ERRORS)
async def list_public_categories(
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicCategoryListResponse:
    _no_store_signed(response)
    return await backend.list_categories()


@router.get("/categories/{slug}", response_model=PublicCategoryDetailResponse, responses=_PUBLIC_ERRORS)
async def get_public_category(
    slug: Annotated[str, Path(min_length=2, max_length=80, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicCategoryDetailResponse:
    _no_store_signed(response)
    return await backend.get_category(slug)


@router.get("/products", response_model=PublicProductListResponse, responses=_PUBLIC_ERRORS)
async def list_public_products(
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
    category: Annotated[str | None, Query(min_length=2, max_length=80, pattern=_SLUG_PATTERN)] = None,
    brand: Annotated[str | None, Query(min_length=2, max_length=80, pattern=_SLUG_PATTERN)] = None,
    style: Annotated[str | None, Query(min_length=2, max_length=80, pattern=_SLUG_PATTERN)] = None,
    room_type: Annotated[RoomType | None, Query()] = None,
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    budget_range: Annotated[PublicBudgetRangeKey | None, Query()] = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price_exclusive: Annotated[bool, Query()] = False,
    sort_by: Annotated[PublicCatalogueSort, Query()] = "newest",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 24,
) -> PublicProductListResponse:
    _no_store_signed(response)
    return await backend.list_products(
        category=category,
        brand=brand,
        style=style,
        room_type=room_type,
        currency=currency,
        budget_range=budget_range,
        min_price=min_price,
        max_price=max_price,
        max_price_exclusive=max_price_exclusive,
        sort_by=sort_by,
        page=page,
        limit=limit,
    )


@router.get(
    "/products/{slug}/summary",
    response_model=PublicProductSummaryResponse,
    responses=_PUBLIC_ERRORS,
)
async def get_public_product_summary(
    slug: Annotated[str, Path(min_length=2, max_length=120, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicProductSummaryResponse:
    _no_store_signed(response)
    return await backend.get_product_summary(slug)


@router.get("/brands", response_model=PublicBrandListResponse, responses=_PUBLIC_ERRORS)
async def list_public_brands(
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicBrandListResponse:
    _no_store_signed(response)
    return await backend.list_brands()


@router.get("/styles", response_model=PublicStyleListResponse, responses=_PUBLIC_ERRORS)
async def list_public_styles(
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicStyleListResponse:
    _public_cache(response)
    return await backend.list_styles()


@router.get(
    "/collections",
    response_model=PublicCatalogueCollectionsResponse,
    responses=_PUBLIC_ERRORS,
)
async def get_public_collections(
    response: Response,
    backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
    currency: Annotated[SupportedCurrency, Query()] = "INR",
) -> PublicCatalogueCollectionsResponse:
    _no_store_signed(response)
    return await backend.get_collections(currency=currency)
