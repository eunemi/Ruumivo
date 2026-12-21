"""Authenticated FastAPI endpoints for Furniture Wishlist & Favorites (PART 14.9).

All 14 endpoints require JWT authentication, return `Cache-Control: private, no-store`,
fail closed (`503 WISHLIST_BACKEND_UNAVAILABLE`) when live DB wiring is absent, and
initiate ZERO paid AI requests.

Note: `/wishlists/membership` is registered BEFORE `/wishlists/{wishlist_id}` so literal
path matching precedes UUID path parsing.
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.attributes_offers import AvailabilityStatus
from app.schemas.auth import AuthenticatedUser
from app.schemas.rooms import SupportedCurrency
from app.schemas.wishlists import (
    CreateWishlistRequest,
    MoveOrCopyWishlistItemRequest,
    PaginatedWishlistItemsResponse,
    SaveWishlistItemRequest,
    UpdateWishlistItemRequest,
    UpdateWishlistRequest,
    WishlistAddToBudgetRequest,
    WishlistAddToBudgetResponse,
    WishlistBudgetPreviewRequest,
    WishlistBudgetPreviewResponse,
    WishlistItemPriority,
    WishlistItemResponse,
    WishlistMembershipBatchRequest,
    WishlistMembershipBatchResponse,
    WishlistMembershipKey,
    WishlistPriceStatus,
    WishlistResponse,
    WishlistSort,
)

router = APIRouter(tags=["wishlists"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class WishlistBackend(Protocol):
    async def list_collections(self, *, user_id: UUID) -> list[WishlistResponse]: ...
    async def create_collection(self, *, user_id: UUID, payload: CreateWishlistRequest) -> WishlistResponse: ...
    async def get_collection(self, *, user_id: UUID, wishlist_id: UUID) -> WishlistResponse: ...
    async def update_collection(self, *, user_id: UUID, wishlist_id: UUID, payload: UpdateWishlistRequest) -> WishlistResponse: ...
    async def delete_collection(self, *, user_id: UUID, wishlist_id: UUID) -> None: ...
    async def list_items(self, **kwargs: Any) -> PaginatedWishlistItemsResponse: ...
    async def save_item(self, *, user_id: UUID, wishlist_id: UUID, payload: SaveWishlistItemRequest) -> WishlistItemResponse: ...
    async def update_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: UpdateWishlistItemRequest) -> WishlistItemResponse: ...
    async def remove_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID) -> None: ...
    async def move_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: MoveOrCopyWishlistItemRequest) -> WishlistItemResponse: ...
    async def copy_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: MoveOrCopyWishlistItemRequest) -> WishlistItemResponse: ...
    async def batch_membership(self, *, user_id: UUID, keys: list[WishlistMembershipKey]) -> WishlistMembershipBatchResponse: ...
    async def preview_add_to_budget(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: WishlistBudgetPreviewRequest) -> WishlistBudgetPreviewResponse: ...
    async def add_to_budget(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: WishlistAddToBudgetRequest) -> WishlistAddToBudgetResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_wishlist_backend(request: Request) -> WishlistBackend:
    injected = getattr(request.app.state, "wishlist_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="WISHLIST_BACKEND_UNAVAILABLE",
        message="Wishlist backend is unavailable pending live database migration execution.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/wishlists", response_model=list[WishlistResponse], responses=_ERRORS)
async def list_wishlists(
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> list[WishlistResponse]:
    _no_store(response)
    return await backend.list_collections(user_id=user.user_id)


@router.post(
    "/wishlists",
    response_model=WishlistResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def create_wishlist(
    payload: CreateWishlistRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistResponse:
    _no_store(response)
    return await backend.create_collection(user_id=user.user_id, payload=payload)


# Literal path registered BEFORE /{wishlist_id} UUID path!
@router.post(
    "/wishlists/membership",
    response_model=WishlistMembershipBatchResponse,
    responses=_ERRORS,
)
async def get_wishlist_membership_batch(
    payload: WishlistMembershipBatchRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistMembershipBatchResponse:
    _no_store(response)
    return await backend.batch_membership(user_id=user.user_id, keys=payload.items)


@router.get("/wishlists/{wishlist_id}", response_model=WishlistResponse, responses=_ERRORS)
async def get_wishlist(
    wishlist_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistResponse:
    _no_store(response)
    return await backend.get_collection(user_id=user.user_id, wishlist_id=wishlist_id)


@router.patch("/wishlists/{wishlist_id}", response_model=WishlistResponse, responses=_ERRORS)
async def update_wishlist(
    wishlist_id: Annotated[UUID, Path()],
    payload: UpdateWishlistRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistResponse:
    _no_store(response)
    return await backend.update_collection(
        user_id=user.user_id, wishlist_id=wishlist_id, payload=payload
    )


@router.delete(
    "/wishlists/{wishlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
)
async def delete_wishlist(
    wishlist_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> Response:
    _no_store(response)
    await backend.delete_collection(user_id=user.user_id, wishlist_id=wishlist_id)
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"Cache-Control": "private, no-store", "Pragma": "no-cache"},
    )


@router.get(
    "/wishlists/{wishlist_id}/items",
    response_model=PaginatedWishlistItemsResponse,
    responses=_ERRORS,
)
async def list_wishlist_items(
    wishlist_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    category_id: Annotated[UUID | None, Query()] = None,
    room_id: Annotated[UUID | None, Query()] = None,
    availability: Annotated[AvailabilityStatus | None, Query()] = None,
    priority: Annotated[WishlistItemPriority | None, Query()] = None,
    price_status: Annotated[WishlistPriceStatus | None, Query()] = None,
    currency: Annotated[SupportedCurrency | None, Query()] = None,
    sort: Annotated[WishlistSort, Query()] = "recently_saved",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 24,
) -> PaginatedWishlistItemsResponse:
    _no_store(response)
    return await backend.list_items(
        user_id=user.user_id,
        wishlist_id=wishlist_id,
        q=q,
        category_id=category_id,
        room_id=room_id,
        availability=availability,
        priority=priority,
        price_status=price_status,
        currency=currency,
        sort=sort,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/wishlists/{wishlist_id}/items",
    response_model=WishlistItemResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def save_wishlist_item(
    wishlist_id: Annotated[UUID, Path()],
    payload: SaveWishlistItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistItemResponse:
    _no_store(response)
    return await backend.save_item(user_id=user.user_id, wishlist_id=wishlist_id, payload=payload)


@router.patch(
    "/wishlists/{wishlist_id}/items/{item_id}",
    response_model=WishlistItemResponse,
    responses=_ERRORS,
)
async def update_wishlist_item(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: UpdateWishlistItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistItemResponse:
    _no_store(response)
    return await backend.update_item(
        user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload
    )


@router.delete(
    "/wishlists/{wishlist_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
)
async def remove_wishlist_item(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> Response:
    _no_store(response)
    await backend.remove_item(user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id)
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"Cache-Control": "private, no-store", "Pragma": "no-cache"},
    )


@router.post(
    "/wishlists/{wishlist_id}/items/{item_id}/move",
    response_model=WishlistItemResponse,
    responses=_ERRORS,
)
async def move_wishlist_item(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: MoveOrCopyWishlistItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistItemResponse:
    _no_store(response)
    return await backend.move_item(
        user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload
    )


@router.post(
    "/wishlists/{wishlist_id}/items/{item_id}/copy",
    response_model=WishlistItemResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def copy_wishlist_item(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: MoveOrCopyWishlistItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistItemResponse:
    _no_store(response)
    return await backend.copy_item(
        user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload
    )


@router.post(
    "/wishlists/{wishlist_id}/items/{item_id}/budget-preview",
    response_model=WishlistBudgetPreviewResponse,
    responses=_ERRORS,
)
async def preview_wishlist_item_budget(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: WishlistBudgetPreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistBudgetPreviewResponse:
    _no_store(response)
    return await backend.preview_add_to_budget(
        user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload
    )


@router.post(
    "/wishlists/{wishlist_id}/items/{item_id}/add-to-budget",
    response_model=WishlistAddToBudgetResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def add_wishlist_item_to_budget(
    wishlist_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: WishlistAddToBudgetRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[WishlistBackend, Depends(get_wishlist_backend)],
) -> WishlistAddToBudgetResponse:
    _no_store(response)
    return await backend.add_to_budget(
        user_id=user.user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload
    )
