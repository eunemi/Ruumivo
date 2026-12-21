"""Authenticated FastAPI endpoints for the Intelligent Room Budget Planner (PART 14.7).

All endpoints require JWT authentication, return `Cache-Control: private, no-store`,
fail closed (`503 BUDGET_BACKEND_UNAVAILABLE`) when live DB wiring is absent, and
make ZERO paid AI requests.
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.budget import (
    ArchiveBudgetPlanRequest,
    BudgetAllocationResponse,
    BudgetItemResponse,
    BudgetPlanResponse,
    BudgetSummaryResponse,
    CreateBudgetItemRequest,
    CreateBudgetPlanRequest,
    PaginatedBudgetItemsResponse,
    PriceRefreshRequest,
    PriceRefreshResponse,
    ReplaceBudgetAllocationsRequest,
    UpdateBudgetItemRequest,
    UpdateBudgetPlanRequest,
)
from app.schemas.budget_alternatives import (
    DEFAULT_ALTERNATIVES_LIMIT,
    MAX_ALTERNATIVES_LIMIT,
    AlternativeApplyRequest,
    AlternativeApplyResponse,
    AlternativePreviewRequest,
    AlternativePreviewResponse,
    AlternativeQueryFilters,
    BudgetAlternativesResponse,
    OptimizationApplyRequest,
    OptimizationApplyResponse,
    OptimizationPreviewRequest,
    OptimizationPreviewResponse,
    RecommendationMode,
)

router = APIRouter(tags=["room-budget"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class RoomBudgetBackend(Protocol):
    async def create_plan(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID, payload: CreateBudgetPlanRequest
    ) -> BudgetPlanResponse: ...
    async def list_room_plans(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> list[BudgetPlanResponse]: ...
    async def get_plan(self, *, user_id: UUID, budget_id: UUID) -> BudgetPlanResponse: ...
    async def update_plan(
        self, *, user_id: UUID, budget_id: UUID, payload: UpdateBudgetPlanRequest
    ) -> BudgetPlanResponse: ...
    async def archive_plan(
        self, *, user_id: UUID, budget_id: UUID, expected_version: int
    ) -> BudgetPlanResponse: ...
    async def get_summary(self, *, user_id: UUID, budget_id: UUID) -> BudgetSummaryResponse: ...
    async def get_allocations(
        self, *, user_id: UUID, budget_id: UUID
    ) -> list[BudgetAllocationResponse]: ...
    async def replace_allocations(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: ReplaceBudgetAllocationsRequest,
    ) -> list[BudgetAllocationResponse]: ...
    async def list_items(
        self, *, user_id: UUID, budget_id: UUID, offset: int, limit: int
    ) -> PaginatedBudgetItemsResponse: ...
    async def add_item(
        self, *, user_id: UUID, budget_id: UUID, payload: CreateBudgetItemRequest
    ) -> BudgetItemResponse: ...
    async def update_item(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        payload: UpdateBudgetItemRequest,
    ) -> BudgetItemResponse: ...
    async def delete_item(
        self, *, user_id: UUID, budget_id: UUID, item_id: UUID, expected_version: int
    ) -> None: ...
    async def refresh_prices(
        self, *, user_id: UUID, budget_id: UUID, payload: PriceRefreshRequest
    ) -> PriceRefreshResponse: ...


class BudgetAlternativeBackend(Protocol):
    async def get_item_alternatives(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        filters: AlternativeQueryFilters,
    ) -> BudgetAlternativesResponse: ...
    async def preview_alternative(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: AlternativePreviewRequest,
    ) -> AlternativePreviewResponse: ...
    async def apply_alternative(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: AlternativeApplyRequest,
    ) -> AlternativeApplyResponse: ...
    async def preview_optimization(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: OptimizationPreviewRequest,
    ) -> OptimizationPreviewResponse: ...
    async def apply_optimization(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: OptimizationApplyRequest,
    ) -> OptimizationApplyResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_budget_alternative_backend(request: Request) -> BudgetAlternativeBackend:
    injected = getattr(request.app.state, "budget_alternative_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="BUDGET_ALTERNATIVES_UNAVAILABLE",
        message="Budget alternatives and optimization backend is unavailable pending live database and catalogue wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


async def get_budget_backend(request: Request) -> RoomBudgetBackend:
    injected = getattr(request.app.state, "room_budget_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="BUDGET_BACKEND_UNAVAILABLE",
        message="Room budget planner backend is unavailable pending live database migration execution.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/projects/{project_id}/rooms/{room_id}/budget-plans",
    response_model=BudgetPlanResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def create_room_budget_plan(
    project_id: Annotated[UUID, Path()],
    room_id: Annotated[UUID, Path()],
    payload: CreateBudgetPlanRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetPlanResponse:
    _no_store(response)
    return await backend.create_plan(
        user_id=user.user_id, project_id=project_id, room_id=room_id, payload=payload
    )


@router.get(
    "/projects/{project_id}/rooms/{room_id}/budget-plans",
    response_model=list[BudgetPlanResponse],
    responses=_ERRORS,
)
async def list_room_budget_plans(
    project_id: Annotated[UUID, Path()],
    room_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> list[BudgetPlanResponse]:
    _no_store(response)
    return await backend.list_room_plans(
        user_id=user.user_id, project_id=project_id, room_id=room_id
    )


@router.get("/budget-plans/{budget_id}", response_model=BudgetPlanResponse, responses=_ERRORS)
async def get_budget_plan(
    budget_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetPlanResponse:
    _no_store(response)
    return await backend.get_plan(user_id=user.user_id, budget_id=budget_id)


@router.patch("/budget-plans/{budget_id}", response_model=BudgetPlanResponse, responses=_ERRORS)
async def update_budget_plan(
    budget_id: Annotated[UUID, Path()],
    payload: UpdateBudgetPlanRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetPlanResponse:
    _no_store(response)
    return await backend.update_plan(user_id=user.user_id, budget_id=budget_id, payload=payload)


@router.post("/budget-plans/{budget_id}/archive", response_model=BudgetPlanResponse, responses=_ERRORS)
async def archive_budget_plan(
    budget_id: Annotated[UUID, Path()],
    payload: ArchiveBudgetPlanRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetPlanResponse:
    _no_store(response)
    return await backend.archive_plan(
        user_id=user.user_id, budget_id=budget_id, expected_version=payload.expected_version
    )


@router.get("/budget-plans/{budget_id}/summary", response_model=BudgetSummaryResponse, responses=_ERRORS)
async def get_budget_summary(
    budget_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetSummaryResponse:
    _no_store(response)
    return await backend.get_summary(user_id=user.user_id, budget_id=budget_id)


@router.get(
    "/budget-plans/{budget_id}/allocations",
    response_model=list[BudgetAllocationResponse],
    responses=_ERRORS,
)
async def get_budget_allocations(
    budget_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> list[BudgetAllocationResponse]:
    _no_store(response)
    return await backend.get_allocations(user_id=user.user_id, budget_id=budget_id)


@router.put(
    "/budget-plans/{budget_id}/allocations",
    response_model=list[BudgetAllocationResponse],
    responses=_ERRORS,
)
async def replace_budget_allocations(
    budget_id: Annotated[UUID, Path()],
    payload: ReplaceBudgetAllocationsRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> list[BudgetAllocationResponse]:
    _no_store(response)
    return await backend.replace_allocations(
        user_id=user.user_id, budget_id=budget_id, payload=payload
    )


@router.get(
    "/budget-plans/{budget_id}/items",
    response_model=PaginatedBudgetItemsResponse,
    responses=_ERRORS,
)
async def list_budget_items(
    budget_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
) -> PaginatedBudgetItemsResponse:
    _no_store(response)
    return await backend.list_items(
        user_id=user.user_id, budget_id=budget_id, offset=offset, limit=limit
    )


@router.post(
    "/budget-plans/{budget_id}/items",
    response_model=BudgetItemResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def add_budget_item(
    budget_id: Annotated[UUID, Path()],
    payload: CreateBudgetItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetItemResponse:
    _no_store(response)
    return await backend.add_item(user_id=user.user_id, budget_id=budget_id, payload=payload)


@router.patch(
    "/budget-plans/{budget_id}/items/{item_id}",
    response_model=BudgetItemResponse,
    responses=_ERRORS,
)
async def update_budget_item(
    budget_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    payload: UpdateBudgetItemRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> BudgetItemResponse:
    _no_store(response)
    return await backend.update_item(
        user_id=user.user_id, budget_id=budget_id, item_id=item_id, payload=payload
    )


@router.delete(
    "/budget-plans/{budget_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
)
async def delete_budget_item(
    budget_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
    expected_version: Annotated[int, Query(ge=1)],
) -> Response:
    _no_store(response)
    await backend.delete_item(
        user_id=user.user_id,
        budget_id=budget_id,
        item_id=item_id,
        expected_version=expected_version,
    )
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"Cache-Control": "private, no-store", "Pragma": "no-cache"},
    )


@router.post(
    "/budget-plans/{budget_id}/price-refresh",
    response_model=PriceRefreshResponse,
    responses=_ERRORS,
)
async def refresh_budget_prices(
    budget_id: Annotated[UUID, Path()],
    payload: PriceRefreshRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomBudgetBackend, Depends(get_budget_backend)],
) -> PriceRefreshResponse:
    _no_store(response)
    return await backend.refresh_prices(user_id=user.user_id, budget_id=budget_id, payload=payload)


# ---------------------------------------------------------------------------
# PART 14.8 — Budget-Based Furniture Alternatives & Optimization Endpoints
# ---------------------------------------------------------------------------
@router.get(
    "/budget-plans/{budget_id}/items/{item_id}/alternatives",
    response_model=BudgetAlternativesResponse,
    responses=_ERRORS,
)
async def list_budget_item_alternatives(
    budget_id: Annotated[UUID, Path()],
    item_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[BudgetAlternativeBackend, Depends(get_budget_alternative_backend)],
    mode: Annotated[RecommendationMode, Query()] = "best_overall",
    max_item_price: Annotated[str | None, Query()] = None,
    desired_savings: Annotated[str | None, Query()] = None,
    max_spending_limit: Annotated[str | None, Query()] = None,
    only_lower_price: Annotated[bool, Query()] = False,
    include_same_product_variants: Annotated[bool, Query()] = True,
    preferred_style: Annotated[list[str] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_ALTERNATIVES_LIMIT)] = DEFAULT_ALTERNATIVES_LIMIT,
) -> BudgetAlternativesResponse:
    _no_store(response)
    try:
        filters = AlternativeQueryFilters(
            mode=mode,
            max_item_price=max_item_price,  # type: ignore[arg-type]
            desired_savings=desired_savings,  # type: ignore[arg-type]
            max_spending_limit=max_spending_limit,  # type: ignore[arg-type]
            only_lower_price=only_lower_price,
            include_same_product_variants=include_same_product_variants,
            preferred_style_slugs=list(preferred_style or [])[:8],
            offset=offset,
            limit=limit,
        )
    except Exception as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_ALTERNATIVE_FILTERS",
            message="One or more alternative filter parameters are invalid.",
            headers={"Cache-Control": "private, no-store"},
        ) from exc
    return await backend.get_item_alternatives(
        user_id=user.user_id,
        budget_id=budget_id,
        item_id=item_id,
        filters=filters,
    )


@router.post(
    "/budget-plans/{budget_id}/alternatives/preview",
    response_model=AlternativePreviewResponse,
    responses=_ERRORS,
)
async def preview_budget_alternative(
    budget_id: Annotated[UUID, Path()],
    payload: AlternativePreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[BudgetAlternativeBackend, Depends(get_budget_alternative_backend)],
) -> AlternativePreviewResponse:
    _no_store(response)
    return await backend.preview_alternative(
        user_id=user.user_id, budget_id=budget_id, payload=payload
    )


@router.post(
    "/budget-plans/{budget_id}/alternatives/apply",
    response_model=AlternativeApplyResponse,
    responses=_ERRORS,
)
async def apply_budget_alternative(
    budget_id: Annotated[UUID, Path()],
    payload: AlternativeApplyRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[BudgetAlternativeBackend, Depends(get_budget_alternative_backend)],
) -> AlternativeApplyResponse:
    _no_store(response)
    return await backend.apply_alternative(
        user_id=user.user_id, budget_id=budget_id, payload=payload
    )


@router.post(
    "/budget-plans/{budget_id}/optimization/preview",
    response_model=OptimizationPreviewResponse,
    responses=_ERRORS,
)
async def preview_room_budget_optimization(
    budget_id: Annotated[UUID, Path()],
    payload: OptimizationPreviewRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[BudgetAlternativeBackend, Depends(get_budget_alternative_backend)],
) -> OptimizationPreviewResponse:
    _no_store(response)
    return await backend.preview_optimization(
        user_id=user.user_id, budget_id=budget_id, payload=payload
    )


@router.post(
    "/budget-plans/{budget_id}/optimization/apply",
    response_model=OptimizationApplyResponse,
    responses=_ERRORS,
)
async def apply_room_budget_optimization(
    budget_id: Annotated[UUID, Path()],
    payload: OptimizationApplyRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[BudgetAlternativeBackend, Depends(get_budget_alternative_backend)],
) -> OptimizationApplyResponse:
    _no_store(response)
    return await backend.apply_optimization(
        user_id=user.user_id, budget_id=budget_id, payload=payload
    )
