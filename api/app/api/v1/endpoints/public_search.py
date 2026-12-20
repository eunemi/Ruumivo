"""Read-only Public Product Detail, Search, Suggestions & Facets FastAPI routes (PART 13.10).

Reuses `AIRateLimitService` for bounded public search & suggestion traffic protection.
All responses carrying signed Storage URLs send `Cache-Control: private, no-store`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.v1.endpoints.public_catalogue import get_public_catalogue_backend
from app.core.errors import AIRateLimitedHttpError, AppError, ErrorResponse
from app.schemas.attributes_offers import AvailabilityStatus, SupportedCurrency
from app.schemas.public_catalogue import PublicCatalogueSort
from app.schemas.public_search import (
    PublicProductDetailResponse,
    PublicProductOffersResponse,
    PublicProductVariantsResponse,
    PublicRelatedProductsResponse,
    PublicSearchFacetsResponse,
    PublicSearchResponse,
    PublicSearchSuggestionsResponse,
)
from app.schemas.rooms import RoomType
from app.services.ai_cost_controls import AIRateLimitService
from app.services.public_catalogue import (
    PublicCatalogueBackend,
    SupabasePublicCatalogueRepository,
)
from app.services.public_search import (
    MAX_FILTER_VALUES_PER_FACET,
    MAX_SEARCH_QUERY_LEN,
    PublicSearchBackend,
    SearchFilterInput,
    SupabasePublicSearchRepository,
    parse_attr_filter_pairs,
    parse_numeric_attr_pairs,
)

router = APIRouter(prefix="/catalogue", tags=["public-catalogue-search"])

_search_rate_limiter = AIRateLimitService()
_PUBLIC_SEARCH_LIMIT_PER_MIN = 60
_PUBLIC_SUGGEST_LIMIT_PER_MIN = 90
_SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _apply_rate_limit(request: Request, *, bucket: str, limit: int) -> None:
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    try:
        _search_rate_limiter.check_and_record(
            scope_key=f"pubcat:{bucket}:{client_ip}",
            limit=limit,
            window_seconds=60,
        )
    except AIRateLimitedHttpError as exc:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="CATALOGUE_RATE_LIMITED",
            message="Too many catalogue search requests. Please wait and retry.",
            headers={
                "Cache-Control": "private, no-store",
                "Retry-After": exc.headers.get("Retry-After", "60") if exc.headers else "60",
            },
        ) from exc


async def get_public_search_backend(
    request: Request,
    cat_backend: Annotated[PublicCatalogueBackend, Depends(get_public_catalogue_backend)],
) -> PublicSearchBackend:
    injected = getattr(request.app.state, "public_search_backend", None)
    if injected is not None:
        return injected
    if isinstance(cat_backend, SupabasePublicCatalogueRepository):
        return SupabasePublicSearchRepository(cat_backend)
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="CATALOGUE_SERVICE_UNAVAILABLE",
        message="Public catalogue search backend is unavailable.",
        headers={"Cache-Control": "private, no-store"},
    )


def _split_csv(values: list[str] | None, *, max_items: int = MAX_FILTER_VALUES_PER_FACET) -> tuple[str, ...]:
    out: list[str] = []
    for raw in values or ():
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in out:
                out.append(cleaned)
    return tuple(out[:max_items])


@router.get("/search", response_model=PublicSearchResponse, responses=_ERRORS)
async def search_public_catalogue(
    request: Request,
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
    q: Annotated[str | None, Query(max_length=MAX_SEARCH_QUERY_LEN)] = None,
    category: Annotated[list[str] | None, Query()] = None,
    brand: Annotated[list[str] | None, Query()] = None,
    style: Annotated[list[str] | None, Query()] = None,
    room_type: Annotated[list[RoomType] | None, Query()] = None,
    retailer: Annotated[list[str] | None, Query()] = None,
    availability: Annotated[list[AvailabilityStatus] | None, Query()] = None,
    color: Annotated[list[str] | None, Query()] = None,
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    min_width_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_width_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    min_depth_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_depth_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    min_height_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_height_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    attr: Annotated[list[str] | None, Query()] = None,
    min_attr: Annotated[list[str] | None, Query()] = None,
    max_attr: Annotated[list[str] | None, Query()] = None,
    sort_by: Annotated[PublicCatalogueSort | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 24,
) -> PublicSearchResponse:
    _no_store(response)
    _apply_rate_limit(request, bucket="search", limit=_PUBLIC_SEARCH_LIMIT_PER_MIN)
    filters = SearchFilterInput(
        raw_query=q,
        categories=_split_csv(category),
        brands=_split_csv(brand),
        styles=_split_csv(style),
        room_types=tuple(dict.fromkeys(room_type or ()))[:MAX_FILTER_VALUES_PER_FACET],
        retailers=_split_csv(retailer),
        availabilities=tuple(dict.fromkeys(availability or ()))[:MAX_FILTER_VALUES_PER_FACET],
        colors=_split_csv(color),
        currency=currency,
        min_price=min_price,
        max_price=max_price,
        min_width_mm=min_width_mm,
        max_width_mm=max_width_mm,
        min_depth_mm=min_depth_mm,
        max_depth_mm=max_depth_mm,
        min_height_mm=min_height_mm,
        max_height_mm=max_height_mm,
        attrs=parse_attr_filter_pairs(attr),
        min_attrs=parse_numeric_attr_pairs(min_attr, label="min_attr"),
        max_attrs=parse_numeric_attr_pairs(max_attr, label="max_attr"),
        sort_by=sort_by,
        page=page,
        limit=limit,
    )
    return await backend.search_products(filters)


@router.get("/search/suggestions", response_model=PublicSearchSuggestionsResponse, responses=_ERRORS)
async def get_search_suggestions(
    request: Request,
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
    q: Annotated[str, Query(max_length=MAX_SEARCH_QUERY_LEN)] = "",
) -> PublicSearchSuggestionsResponse:
    _no_store(response)
    _apply_rate_limit(request, bucket="suggest", limit=_PUBLIC_SUGGEST_LIMIT_PER_MIN)
    return await backend.get_suggestions(q)


@router.get("/search/facets", response_model=PublicSearchFacetsResponse, responses=_ERRORS)
async def get_search_facets(
    request: Request,
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
    q: Annotated[str | None, Query(max_length=MAX_SEARCH_QUERY_LEN)] = None,
    category: Annotated[list[str] | None, Query()] = None,
    brand: Annotated[list[str] | None, Query()] = None,
    style: Annotated[list[str] | None, Query()] = None,
    room_type: Annotated[list[RoomType] | None, Query()] = None,
    retailer: Annotated[list[str] | None, Query()] = None,
    availability: Annotated[list[AvailabilityStatus] | None, Query()] = None,
    color: Annotated[list[str] | None, Query()] = None,
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    min_width_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_width_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    min_depth_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_depth_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    min_height_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    max_height_mm: Annotated[int | None, Query(ge=1, le=50000)] = None,
    attr: Annotated[list[str] | None, Query()] = None,
    min_attr: Annotated[list[str] | None, Query()] = None,
    max_attr: Annotated[list[str] | None, Query()] = None,
) -> PublicSearchFacetsResponse:
    _no_store(response)
    _apply_rate_limit(request, bucket="facets", limit=_PUBLIC_SEARCH_LIMIT_PER_MIN)
    filters = SearchFilterInput(
        raw_query=q,
        categories=_split_csv(category),
        brands=_split_csv(brand),
        styles=_split_csv(style),
        room_types=tuple(dict.fromkeys(room_type or ()))[:MAX_FILTER_VALUES_PER_FACET],
        retailers=_split_csv(retailer),
        availabilities=tuple(dict.fromkeys(availability or ()))[:MAX_FILTER_VALUES_PER_FACET],
        colors=_split_csv(color),
        currency=currency,
        min_price=min_price,
        max_price=max_price,
        min_width_mm=min_width_mm,
        max_width_mm=max_width_mm,
        min_depth_mm=min_depth_mm,
        max_depth_mm=max_depth_mm,
        min_height_mm=min_height_mm,
        max_height_mm=max_height_mm,
        attrs=parse_attr_filter_pairs(attr),
        min_attrs=parse_numeric_attr_pairs(min_attr, label="min_attr"),
        max_attrs=parse_numeric_attr_pairs(max_attr, label="max_attr"),
    )
    return await backend.get_facets(filters)


@router.get("/products/{slug}", response_model=PublicProductDetailResponse, responses=_ERRORS)
async def get_public_product_detail(
    slug: Annotated[str, Path(min_length=2, max_length=120, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
) -> PublicProductDetailResponse:
    _no_store(response)
    return await backend.get_product_detail(slug)


@router.get("/products/{slug}/variants", response_model=PublicProductVariantsResponse, responses=_ERRORS)
async def get_public_product_variants(
    slug: Annotated[str, Path(min_length=2, max_length=120, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
) -> PublicProductVariantsResponse:
    _no_store(response)
    return await backend.get_product_variants(slug)


@router.get("/products/{slug}/offers", response_model=PublicProductOffersResponse, responses=_ERRORS)
async def get_public_product_offers(
    slug: Annotated[str, Path(min_length=2, max_length=120, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
    variant_id: Annotated[UUID | None, Query()] = None,
    currency: Annotated[SupportedCurrency | None, Query()] = None,
) -> PublicProductOffersResponse:
    _no_store(response)
    return await backend.get_product_offers(slug, variant_id=variant_id, currency=currency)


@router.get("/products/{slug}/related", response_model=PublicRelatedProductsResponse, responses=_ERRORS)
async def get_public_related_products(
    slug: Annotated[str, Path(min_length=2, max_length=120, pattern=_SLUG_PATTERN)],
    response: Response,
    backend: Annotated[PublicSearchBackend, Depends(get_public_search_backend)],
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    limit: Annotated[int, Query(ge=1, le=12)] = 4,
) -> PublicRelatedProductsResponse:
    _no_store(response)
    return await backend.get_related_products(slug, currency=currency, limit=limit)
