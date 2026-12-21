"""Authenticated FastAPI endpoints for AI Furniture Recognition & Catalogue Matching (PART 13.12).

Private owner-scoped endpoints returning `Cache-Control: private, no-store`.
Paid recognition fails closed with `503` while `AI_FURNITURE_RECOGNITION_ENABLED=false`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.ai.furniture_recognition.contracts import (
    DetectedFurnitureObject,
    FurnitureMatchesRefreshRequest,
    FurnitureObjectMatchesResponse,
    FurnitureRecognitionRequest,
    FurnitureRecognitionRunResponse,
)
from app.ai.furniture_recognition.recommendations import (
    DesignFurnishingSummaryRequest,
    DesignFurnishingSummaryResponse,
    DesignFurnitureRecommendationsResponse,
    FurnitureObjectRecommendationItem,
    RecommendationView,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.attributes_offers import SupportedCurrency
from app.schemas.auth import AuthenticatedUser

router = APIRouter(prefix="/designs/{design_id}", tags=["furniture-recognition"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class FurnitureRecognitionBackend(Protocol):
    async def request_recognition(
        self, *, user_id: UUID, design_id: UUID, payload: FurnitureRecognitionRequest
    ) -> FurnitureRecognitionRunResponse: ...
    async def get_recognition(self, *, user_id: UUID, design_id: UUID) -> FurnitureRecognitionRunResponse: ...
    async def list_objects(self, *, user_id: UUID, design_id: UUID) -> list[DetectedFurnitureObject]: ...
    async def get_object_matches(
        self, *, user_id: UUID, design_id: UUID, object_id: str
    ) -> FurnitureObjectMatchesResponse: ...
    async def refresh_matches(
        self, *, user_id: UUID, design_id: UUID, payload: FurnitureMatchesRefreshRequest
    ) -> list[FurnitureObjectMatchesResponse]: ...


class FurnitureRecommendationsBackend(Protocol):
    async def get_recommendations(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        currency: SupportedCurrency,
        max_budget: Decimal | None,
        view: RecommendationView,
        preferred_style_slugs: list[str],
    ) -> DesignFurnitureRecommendationsResponse: ...
    async def get_object_recommendations(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        object_id: str,
        currency: SupportedCurrency,
        max_budget: Decimal | None,
        view: RecommendationView,
        preferred_style_slugs: list[str],
    ) -> FurnitureObjectRecommendationItem: ...
    async def estimate_summary(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        payload: DesignFurnishingSummaryRequest,
    ) -> DesignFurnishingSummaryResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_recommendations_backend(request: Request) -> FurnitureRecommendationsBackend:
    injected = getattr(request.app.state, "furniture_recommendations_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="FURNITURE_RECOMMENDATIONS_DISABLED",
        message=(
            "Interactive furniture recommendations are disabled pending recognition "
            "provider approval, live catalogue database wiring, and security verification."
        ),
        headers={"Cache-Control": "private, no-store"},
    )


async def get_recognition_backend(request: Request) -> FurnitureRecognitionBackend:
    injected = getattr(request.app.state, "furniture_recognition_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="FURNITURE_RECOGNITION_DISABLED",
        message=(
            "AI furniture recognition is disabled pending provider approval, "
            "spending authorization, and live database wiring."
        ),
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/furniture-recognition",
    response_model=FurnitureRecognitionRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
)
async def trigger_furniture_recognition(
    design_id: Annotated[UUID, Path()],
    payload: FurnitureRecognitionRequest,
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecognitionBackend, Depends(get_recognition_backend)],
) -> FurnitureRecognitionRunResponse:
    _no_store(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.ai_furniture_recognition_enabled:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_FURNITURE_RECOGNITION_DISABLED",
            message="AI furniture recognition is currently disabled by configuration.",
            headers={"Cache-Control": "private, no-store"},
        )
    if not payload.consent_accepted:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CONSENT_REQUIRED",
            message="Explicit user consent is required before analyzing a design image.",
            headers={"Cache-Control": "private, no-store"},
        )
    return await backend.request_recognition(user_id=user.user_id, design_id=design_id, payload=payload)


@router.get(
    "/furniture-recognition",
    response_model=FurnitureRecognitionRunResponse,
    responses=_ERRORS,
)
async def get_furniture_recognition(
    design_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecognitionBackend, Depends(get_recognition_backend)],
) -> FurnitureRecognitionRunResponse:
    _no_store(response)
    return await backend.get_recognition(user_id=user.user_id, design_id=design_id)


@router.get(
    "/furniture-objects",
    response_model=list[DetectedFurnitureObject],
    responses=_ERRORS,
)
async def list_furniture_objects(
    design_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecognitionBackend, Depends(get_recognition_backend)],
) -> list[DetectedFurnitureObject]:
    _no_store(response)
    return await backend.list_objects(user_id=user.user_id, design_id=design_id)


@router.get(
    "/furniture-objects/{object_id}/matches",
    response_model=FurnitureObjectMatchesResponse,
    responses=_ERRORS,
)
async def get_furniture_object_matches(
    design_id: Annotated[UUID, Path()],
    object_id: Annotated[str, Path(min_length=1, max_length=64)],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecognitionBackend, Depends(get_recognition_backend)],
) -> FurnitureObjectMatchesResponse:
    _no_store(response)
    return await backend.get_object_matches(
        user_id=user.user_id, design_id=design_id, object_id=object_id
    )


@router.post(
    "/furniture-matches/refresh",
    response_model=list[FurnitureObjectMatchesResponse],
    responses=_ERRORS,
)
async def refresh_furniture_matches(
    design_id: Annotated[UUID, Path()],
    payload: FurnitureMatchesRefreshRequest,
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecognitionBackend, Depends(get_recognition_backend)],
) -> list[FurnitureObjectMatchesResponse]:
    """Catalogue-only matching refresh — NEVER triggers another paid vision request."""
    _no_store(response)
    _require_matching_enabled(request)
    return await backend.refresh_matches(
        user_id=user.user_id, design_id=design_id, payload=payload
    )


def _require_matching_enabled(request: Request) -> None:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.ai_furniture_matching_enabled:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_FURNITURE_MATCHING_DISABLED",
            message="Catalogue furniture matching is currently disabled by configuration.",
            headers={"Cache-Control": "private, no-store"},
        )


@router.get(
    "/furniture-recommendations",
    response_model=DesignFurnitureRecommendationsResponse,
    responses=_ERRORS,
)
async def get_design_furniture_recommendations(
    design_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecommendationsBackend, Depends(get_recommendations_backend)],
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    max_budget: Annotated[Decimal | None, Query(ge=Decimal("0"))] = None,
    view: Annotated[RecommendationView, Query()] = "best_match",
    preferred_style_slugs: Annotated[list[str] | None, Query(max_length=8)] = None,
) -> DesignFurnitureRecommendationsResponse:
    """Revalidated catalogue-only recommendations & hotspot anchors (zero paid AI calls)."""
    _no_store(response)
    _require_matching_enabled(request)
    return await backend.get_recommendations(
        user_id=user.user_id,
        design_id=design_id,
        currency=currency,
        max_budget=max_budget,
        view=view,
        preferred_style_slugs=list(preferred_style_slugs or ()),
    )


@router.get(
    "/furniture-objects/{object_id}/recommendations",
    response_model=FurnitureObjectRecommendationItem,
    responses=_ERRORS,
)
async def get_object_furniture_recommendations(
    design_id: Annotated[UUID, Path()],
    object_id: Annotated[str, Path(min_length=1, max_length=64)],
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecommendationsBackend, Depends(get_recommendations_backend)],
    currency: Annotated[SupportedCurrency, Query()] = "INR",
    max_budget: Annotated[Decimal | None, Query(ge=Decimal("0"))] = None,
    view: Annotated[RecommendationView, Query()] = "best_match",
    preferred_style_slugs: Annotated[list[str] | None, Query(max_length=8)] = None,
) -> FurnitureObjectRecommendationItem:
    """Revalidated multi-view recommendations for one recognized object (zero paid AI calls)."""
    _no_store(response)
    _require_matching_enabled(request)
    return await backend.get_object_recommendations(
        user_id=user.user_id,
        design_id=design_id,
        object_id=object_id,
        currency=currency,
        max_budget=max_budget,
        view=view,
        preferred_style_slugs=list(preferred_style_slugs or ()),
    )


@router.post(
    "/furniture-summary/estimate",
    response_model=DesignFurnishingSummaryResponse,
    responses=_ERRORS,
)
async def estimate_design_furnishing_summary(
    design_id: Annotated[UUID, Path()],
    payload: DesignFurnishingSummaryRequest,
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[FurnitureRecommendationsBackend, Depends(get_recommendations_backend)],
) -> DesignFurnishingSummaryResponse:
    """Server-side Decimal subtotal estimate over selected eligible offers (never trusts client prices)."""
    _no_store(response)
    _require_matching_enabled(request)
    return await backend.estimate_summary(
        user_id=user.user_id,
        design_id=design_id,
        payload=payload,
    )
