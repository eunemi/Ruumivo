"""Authenticated FastAPI endpoints for Room-Based Shopping Lists (PART 14.10).

All 17 endpoints require JWT authentication, emit `Cache-Control: private, no-store`,
fail closed (`503 SHOPPING_LIST_BACKEND_UNAVAILABLE`) without live DB wiring, and
initiate ZERO paid AI requests.
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.shopping_lists import (
    ArchiveShoppingListRequest,
    BudgetSyncConfirmRequest,
    BudgetSyncConfirmResponse,
    BudgetSyncPreviewRequest,
    BudgetSyncPreviewResponse,
    CorrectPurchaseRequest,
    CreateShoppingListItemRequest,
    CreateShoppingListRequest,
    PaginatedShoppingListItemsResponse,
    PurchaseStatus,
    RecordPurchaseRequest,
    ShoppingListImportConfirmRequest,
    ShoppingListImportConfirmResponse,
    ShoppingListImportPreviewRequest,
    ShoppingListImportPreviewResponse,
    ShoppingListItemResponse,
    ShoppingListResponse,
    ShoppingListSummaryResponse,
    ShoppingPriceRefreshRequest,
    ShoppingPriceRefreshResponse,
    ShoppingPriority,
    UpdateShoppingListItemRequest,
    UpdateShoppingListRequest,
)

router = APIRouter(tags=["shopping-lists"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class ShoppingListBackend(Protocol):
    async def list_room_shopping_lists(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> list[ShoppingListResponse]: ...
    async def create_shopping_list(self, *, user_id: UUID, project_id: UUID, room_id: UUID, payload: CreateShoppingListRequest) -> ShoppingListResponse: ...
    async def get_shopping_list(self, *, user_id: UUID, list_id: UUID) -> ShoppingListResponse: ...
    async def update_shopping_list(self, *, user_id: UUID, list_id: UUID, payload: UpdateShoppingListRequest) -> ShoppingListResponse: ...
    async def archive_shopping_list(self, *, user_id: UUID, list_id: UUID, expected_version: int) -> ShoppingListResponse: ...
    async def get_summary(self, *, user_id: UUID, list_id: UUID) -> ShoppingListSummaryResponse: ...
    async def list_items(self, **kwargs: Any) -> PaginatedShoppingListItemsResponse: ...
    async def add_item(self, *, user_id: UUID, list_id: UUID, payload: CreateShoppingListItemRequest) -> ShoppingListItemResponse: ...
    async def update_item(self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: UpdateShoppingListItemRequest) -> ShoppingListItemResponse: ...
    async def delete_item(self, *, user_id: UUID, list_id: UUID, item_id: UUID, expected_version: int) -> None: ...
    async def record_purchase(self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: RecordPurchaseRequest) -> ShoppingListItemResponse: ...
    async def correct_purchase(self, *, user_id: UUID, list_id: UUID, item_id: UUID, purchase_id: UUID, payload: CorrectPurchaseRequest) -> ShoppingListItemResponse: ...
    async def import_preview(self, *, user_id: UUID, list_id: UUID, payload: ShoppingListImportPreviewRequest) -> ShoppingListImportPreviewResponse: ...
    async def import_confirm(self, *, user_id: UUID, list_id: UUID, payload: ShoppingListImportConfirmRequest) -> ShoppingListImportConfirmResponse: ...
    async def refresh_prices(self, *, user_id: UUID, list_id: UUID, payload: ShoppingPriceRefreshRequest) -> ShoppingPriceRefreshResponse: ...
    async def budget_sync_preview(self, *, user_id: UUID, list_id: UUID, payload: BudgetSyncPreviewRequest) -> BudgetSyncPreviewResponse: ...
    async def budget_sync_confirm(self, *, user_id: UUID, list_id: UUID, payload: BudgetSyncConfirmRequest) -> BudgetSyncConfirmResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_shopping_list_backend(request: Request) -> ShoppingListBackend:
    injected = getattr(request.app.state, "shopping_list_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="SHOPPING_LIST_BACKEND_UNAVAILABLE",
        message="Shopping list backend is unavailable pending live database migration execution.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/projects/{project_id}/rooms/{room_id}/shopping-lists", response_model=list[ShoppingListResponse], responses=_ERRORS)
async def list_room_shopping_lists(
    project_id: Annotated[UUID, Path()],
    room_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> list[ShoppingListResponse]:
    _no_store(response)
    return await backend.list_room_shopping_lists(user_id=user.user_id, project_id=project_id, room_id=room_id)


@router.post("/projects/{project_id}/rooms/{room_id}/shopping-lists", response_model=ShoppingListResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def create_room_shopping_list(
    project_id: Annotated[UUID, Path()],
    room_id: Annotated[UUID, Path()],
    payload: CreateShoppingListRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListResponse:
    _no_store(response)
    return await backend.create_shopping_list(user_id=user.user_id, project_id=project_id, room_id=room_id, payload=payload)


@router.get("/shopping-lists/{list_id}", response_model=ShoppingListResponse, responses=_ERRORS)
async def get_shopping_list(
    list_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListResponse:
    _no_store(response)
    return await backend.get_shopping_list(user_id=user.user_id, list_id=list_id)


@router.patch("/shopping-lists/{list_id}", response_model=ShoppingListResponse, responses=_ERRORS)
async def update_shopping_list(
    list_id: Annotated[UUID, Path()],
    payload: UpdateShoppingListRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListResponse:
    _no_store(response)
    return await backend.update_shopping_list(user_id=user.user_id, list_id=list_id, payload=payload)


@router.post("/shopping-lists/{list_id}/archive", response_model=ShoppingListResponse, responses=_ERRORS)
async def archive_shopping_list(
    list_id: Annotated[UUID, Path()],
    payload: ArchiveShoppingListRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListResponse:
    _no_store(response)
    return await backend.archive_shopping_list(user_id=user.user_id, list_id=list_id, expected_version=payload.expected_version)


@router.get("/shopping-lists/{list_id}/summary", response_model=ShoppingListSummaryResponse, responses=_ERRORS)
async def get_shopping_list_summary(
    list_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListSummaryResponse:
    _no_store(response)
    return await backend.get_summary(user_id=user.user_id, list_id=list_id)


@router.get("/shopping-lists/{list_id}/items", response_model=PaginatedShoppingListItemsResponse, responses=_ERRORS)
async def list_shopping_list_items(
    list_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
    category_id: Annotated[UUID | None, Query()] = None,
    retailer: Annotated[str | None, Query(max_length=120)] = None,
    priority: Annotated[ShoppingPriority | None, Query()] = None,
    purchase_status: Annotated[PurchaseStatus | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
) -> PaginatedShoppingListItemsResponse:
    _no_store(response)
    return await backend.list_items(
        user_id=user.user_id, list_id=list_id, category_id=category_id,
        retailer=retailer, priority=priority, purchase_status=purchase_status,
        offset=offset, limit=limit,
    )


@router.post("/shopping-lists/{list_id}/items", response_model=ShoppingListItemResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def add_shopping_list_item(
    list_id: Annotated[UUID, Path()],
    payload: CreateShoppingListItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListItemResponse:
    _no_store(response)
    return await backend.add_item(user_id=user.user_id, list_id=list_id, payload=payload)


@router.patch("/shopping-lists/{list_id}/items/{item_id}", response_model=ShoppingListItemResponse, responses=_ERRORS)
async def update_shopping_list_item(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: UpdateShoppingListItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListItemResponse:
    _no_store(response)
    return await backend.update_item(user_id=user.user_id, list_id=list_id, item_id=item_id, payload=payload)


@router.delete("/shopping-lists/{list_id}/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def delete_shopping_list_item(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
    expected_version: Annotated[int, Query(ge=1)],
) -> Response:
    _no_store(response)
    await backend.delete_item(user_id=user.user_id, list_id=list_id, item_id=item_id, expected_version=expected_version)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "private, no-store", "Pragma": "no-cache"})


@router.post("/shopping-lists/{list_id}/items/{item_id}/purchases", response_model=ShoppingListItemResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def record_shopping_list_purchase(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: RecordPurchaseRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListItemResponse:
    _no_store(response)
    return await backend.record_purchase(user_id=user.user_id, list_id=list_id, item_id=item_id, payload=payload)


@router.patch("/shopping-lists/{list_id}/items/{item_id}/purchases/{purchase_id}", response_model=ShoppingListItemResponse, responses=_ERRORS)
async def correct_shopping_list_purchase(
    list_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    purchase_id: Annotated[UUID, Path()],
    payload: CorrectPurchaseRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListItemResponse:
    _no_store(response)
    return await backend.correct_purchase(user_id=user.user_id, list_id=list_id, item_id=item_id, purchase_id=purchase_id, payload=payload)


@router.post("/shopping-lists/{list_id}/import/preview", response_model=ShoppingListImportPreviewResponse, responses=_ERRORS)
async def preview_shopping_list_import(
    list_id: Annotated[UUID, Path()],
    payload: ShoppingListImportPreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListImportPreviewResponse:
    _no_store(response)
    return await backend.import_preview(user_id=user.user_id, list_id=list_id, payload=payload)


@router.post("/shopping-lists/{list_id}/import/confirm", response_model=ShoppingListImportConfirmResponse, responses=_ERRORS)
async def confirm_shopping_list_import(
    list_id: Annotated[UUID, Path()],
    payload: ShoppingListImportConfirmRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingListImportConfirmResponse:
    _no_store(response)
    return await backend.import_confirm(user_id=user.user_id, list_id=list_id, payload=payload)


@router.post("/shopping-lists/{list_id}/price-refresh", response_model=ShoppingPriceRefreshResponse, responses=_ERRORS)
async def refresh_shopping_list_prices(
    list_id: Annotated[UUID, Path()],
    payload: ShoppingPriceRefreshRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> ShoppingPriceRefreshResponse:
    _no_store(response)
    return await backend.refresh_prices(user_id=user.user_id, list_id=list_id, payload=payload)


@router.post("/shopping-lists/{list_id}/budget-sync/preview", response_model=BudgetSyncPreviewResponse, responses=_ERRORS)
async def preview_shopping_list_budget_sync(
    list_id: Annotated[UUID, Path()],
    payload: BudgetSyncPreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> BudgetSyncPreviewResponse:
    _no_store(response)
    return await backend.budget_sync_preview(user_id=user.user_id, list_id=list_id, payload=payload)


@router.post("/shopping-lists/{list_id}/budget-sync/confirm", response_model=BudgetSyncConfirmResponse, responses=_ERRORS)
async def confirm_shopping_list_budget_sync(
    list_id: Annotated[UUID, Path()],
    payload: BudgetSyncConfirmRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[ShoppingListBackend, Depends(get_shopping_list_backend)],
) -> BudgetSyncConfirmResponse:
    _no_store(response)
    return await backend.budget_sync_confirm(user_id=user.user_id, list_id=list_id, payload=payload)
