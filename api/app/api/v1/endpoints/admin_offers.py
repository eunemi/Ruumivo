"""Protected FastAPI endpoints for Retailer Offers, Pricing & Availability (PART 13.7)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api.v1.endpoints.admin_attributes import get_attr_offer_backend
from app.core.errors import ErrorResponse
from app.dependencies.admin import require_permission
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.attributes_offers import (
    CurrencyPriceSummary,
    FreshnessState,
    OfferLifecycleRequest,
    OfferObservationResponse,
    ProductPriceSummaryService,
    RetailerOfferCreateRequest,
    RetailerOfferListResponse,
    RetailerOfferResponse,
    RetailerOfferUpdateRequest,
    SupportedCurrency,
)
from app.schemas.catalogue import AvailabilityStatus, OfferStatus
from app.services.attributes_offers import AttributesOffersBackend

router = APIRouter(prefix="/admin", tags=["admin-offers"])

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


@router.get(
    "/products/{product_id}/variants/{variant_id}/offers",
    response_model=list[RetailerOfferResponse],
    responses=_ERRORS,
)
async def list_variant_offers(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[RetailerOfferResponse]:
    _no_store(response)
    return await backend.list_variant_offers(product_id, variant_id)


@router.post(
    "/products/{product_id}/variants/{variant_id}/offers",
    response_model=RetailerOfferResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def create_variant_offer(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    payload: RetailerOfferCreateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.offers.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> RetailerOfferResponse:
    _no_store(response)
    return await backend.create_offer(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        variant_id=variant_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.get("/products/{product_id}/variants/{variant_id}/price-summary", response_model=list[CurrencyPriceSummary], responses=_ERRORS)
async def get_variant_price_summary(
    product_id: Annotated[UUID, Path()],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[CurrencyPriceSummary]:
    _no_store(response)
    offers = await backend.list_variant_offers(product_id, variant_id)
    return ProductPriceSummaryService.summarize(offers)


@router.get("/offers", response_model=RetailerOfferListResponse, responses=_ERRORS)
async def list_offers(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=120)] = None,
    retailer_id: Annotated[UUID | None, Query()] = None,
    currency: Annotated[SupportedCurrency | None, Query()] = None,
    availability_status: Annotated[AvailabilityStatus | None, Query()] = None,
    offer_status: Annotated[OfferStatus | None, Query()] = None,
    freshness: Annotated[FreshnessState | None, Query()] = None,
) -> RetailerOfferListResponse:
    _no_store(response)
    return await backend.list_offers(
        page=page,
        limit=limit,
        search=search,
        retailer_id=retailer_id,
        currency=currency,
        availability_status=availability_status,
        offer_status=offer_status,
        freshness=freshness,
    )


@router.get("/offers/{offer_id}", response_model=RetailerOfferResponse, responses=_ERRORS)
async def get_offer(
    offer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> RetailerOfferResponse:
    _no_store(response)
    return await backend.get_offer(offer_id)


@router.get("/offers/{offer_id}/observations", response_model=list[OfferObservationResponse], responses=_ERRORS)
async def get_offer_observations(
    offer_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> list[OfferObservationResponse]:
    _no_store(response)
    return await backend.get_offer_observations(offer_id)


@router.patch("/offers/{offer_id}", response_model=RetailerOfferResponse, responses=_ERRORS)
async def update_offer(
    offer_id: Annotated[UUID, Path()],
    payload: RetailerOfferUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.offers.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> RetailerOfferResponse:
    _no_store(response)
    return await backend.update_offer(
        actor_user_id=admin.user.user_id,
        offer_id=offer_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/offers/{offer_id}/deactivate", response_model=RetailerOfferResponse, responses=_ERRORS)
async def deactivate_offer(
    offer_id: Annotated[UUID, Path()],
    payload: OfferLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.offers.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> RetailerOfferResponse:
    _no_store(response)
    return await backend.transition_offer_status(
        actor_user_id=admin.user.user_id,
        offer_id=offer_id,
        target_status="inactive",
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/offers/{offer_id}/reactivate", response_model=RetailerOfferResponse, responses=_ERRORS)
async def reactivate_offer(
    offer_id: Annotated[UUID, Path()],
    payload: OfferLifecycleRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.offers.manage"))],
    backend: Annotated[AttributesOffersBackend, Depends(get_attr_offer_backend)],
) -> RetailerOfferResponse:
    _no_store(response)
    return await backend.transition_offer_status(
        actor_user_id=admin.user.user_id,
        offer_id=offer_id,
        target_status="active",
        payload=payload,
        request_id=get_current_request_id(),
    )
