"""Public & private endpoints for Smart Retailer Price Comparison (PART 14.11).

Public read-only endpoints (eligible catalogue data only, zero private user data):
  - GET /api/v1/catalogue/products/{slug}/variants/{variant_id}/price-comparison
  - GET /api/v1/catalogue/offers/{offer_id}/price-history

Authenticated private endpoints (`Cache-Control: private, no-store`, fail-closed 503):
  - POST /api/v1/shopping-lists/{list_id}/items/{item_id}/offer-change/preview
  - POST /api/v1/shopping-lists/{list_id}/items/{item_id}/offer-change/confirm
  - POST /api/v1/budget-plans/{budget_id}/items/{item_id}/offer-change/preview
  - POST /api/v1/budget-plans/{budget_id}/items/{item_id}/offer-change/confirm
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.retailer_comparison import (
    BudgetOfferChangeConfirmResponse,
    OfferChangeConfirmRequest,
    OfferChangePreviewRequest,
    OfferChangePreviewResponse,
    OfferPriceHistoryResponse,
    RetailerComparisonSort,
    ShoppingOfferChangeConfirmResponse,
    VariantPriceComparisonResponse,
)
from app.schemas.rooms import SupportedCurrency

router = APIRouter(tags=["retailer-price-comparison"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class RetailerComparisonBackend(Protocol):
    async def compare_variant_offers(
        self,
        *,
        slug: str,
        variant_id: UUID,
        currency: SupportedCurrency,
        requested_quantity: int,
        baseline_offer_id: UUID | None,
        sort_by: RetailerComparisonSort,
        limit: int,
    ) -> VariantPriceComparisonResponse: ...
    async def get_offer_price_history(
        self, *, offer_id: UUID, limit: int
    ) -> OfferPriceHistoryResponse: ...


class OfferSelectionBackend(Protocol):
    async def preview_shopping_list_offer_change(
        self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: OfferChangePreviewRequest
    ) -> OfferChangePreviewResponse: ...
    async def confirm_shopping_list_offer_change(
        self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: OfferChangeConfirmRequest
    ) -> ShoppingOfferChangeConfirmResponse: ...
    async def preview_budget_offer_change(
        self, *, user_id: UUID, budget_id: UUID, item_id: UUID, payload: OfferChangePreviewRequest
    ) -> OfferChangePreviewResponse: ...
    async def confirm_budget_offer_change(
        self, *, user_id: UUID, budget_id: UUID, item_id: UUID, payload: OfferChangeConfirmRequest
    ) -> BudgetOfferChangeConfirmResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_comparison_backend(request: Request) -> RetailerComparisonBackend:
    injected = getattr(request.app.state, "retailer_comparison_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="PRICE_COMPARISON_UNAVAILABLE",
        message="Retailer price comparison backend is unavailable pending live database wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


async def get_offer_selection_backend(request: Request) -> OfferSelectionBackend:
    injected = getattr(request.app.state, "offer_selection_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="OFFER_SELECTION_UNAVAILABLE",
        message="Offer switching backend is unavailable pending live database wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(
    "/catalogue/products/{slug}/variants/{variant_id}/price-comparison",
    response_model=VariantPriceComparisonResponse,
    responses=_ERRORS,
)
async def get_variant_price_comparison(
    slug: Annotated[str, Path(min_length=1, max_length=140)],
    variant_id: Annotated[UUID, Path()],
    response: Response,
    backend: Annotated[RetailerComparisonBackend, Depends(get_comparison_backend)],
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    quantity: Annotated[int, Query(ge=1, le=999)] = 1,
    baseline_offer_id: Annotated[UUID | None, Query()] = None,
    sort_by: Annotated[RetailerComparisonSort, Query()] = "lowest_recorded_price",
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> VariantPriceComparisonResponse:
    _no_store(response)
    return await backend.compare_variant_offers(
        slug=slug,
        variant_id=variant_id,
        currency=currency,
        requested_quantity=quantity,
        baseline_offer_id=baseline_offer_id,
        sort_by=sort_by,
        limit=limit,
    )


@router.get(
    "/catalogue/offers/{offer_id}/price-history",
    response_model=OfferPriceHistoryResponse,
    responses=_ERRORS,
)
async def get_offer_price_history(
    offer_id: Annotated[UUID, Path()],
    response: Response,
    backend: Annotated[RetailerComparisonBackend, Depends(get_comparison_backend)],
    limit: Annotated[int, Query(ge=1, le=365)] = 90,
) -> OfferPriceHistoryResponse:
    _no_store(response)
    return await backend.get_offer_price_history(offer_id=offer_id, limit=limit)


@router.post(
    "/shopping-lists/{list_id}/items/{item_id}/offer-change/preview",
    response_model=OfferChangePreviewResponse,
    responses=_ERRORS,
)
async def preview_shopping_list_offer_change(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: OfferChangePreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[OfferSelectionBackend, Depends(get_offer_selection_backend)],
) -> OfferChangePreviewResponse:
    _no_store(response)
    return await backend.preview_shopping_list_offer_change(
        user_id=user.user_id, list_id=list_id, item_id=item_id, payload=payload
    )


@router.post(
    "/shopping-lists/{list_id}/items/{item_id}/offer-change/confirm",
    response_model=ShoppingOfferChangeConfirmResponse,
    responses=_ERRORS,
)
async def confirm_shopping_list_offer_change(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: OfferChangeConfirmRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[OfferSelectionBackend, Depends(get_offer_selection_backend)],
) -> ShoppingOfferChangeConfirmResponse:
    _no_store(response)
    return await backend.confirm_shopping_list_offer_change(
        user_id=user.user_id, list_id=list_id, item_id=item_id, payload=payload
    )


@router.post(
    "/budget-plans/{budget_id}/items/{item_id}/offer-change/preview",
    response_model=OfferChangePreviewResponse,
    responses=_ERRORS,
)
async def preview_budget_offer_change(
    budget_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: OfferChangePreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[OfferSelectionBackend, Depends(get_offer_selection_backend)],
) -> OfferChangePreviewResponse:
    _no_store(response)
    return await backend.preview_budget_offer_change(
        user_id=user.user_id, budget_id=budget_id, item_id=item_id, payload=payload
    )


@router.post(
    "/budget-plans/{budget_id}/items/{item_id}/offer-change/confirm",
    response_model=BudgetOfferChangeConfirmResponse,
    responses=_ERRORS,
)
async def confirm_budget_offer_change(
    budget_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: OfferChangeConfirmRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[OfferSelectionBackend, Depends(get_offer_selection_backend)],
) -> BudgetOfferChangeConfirmResponse:
    _no_store(response)
    return await backend.confirm_budget_offer_change(
        user_id=user.user_id, budget_id=budget_id, item_id=item_id, payload=payload
    )
