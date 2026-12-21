"""Authenticated FastAPI endpoints for Room Customization sessions, revisions & edits (PART 14.1–14.5).

Session/revision management and estimates NEVER trigger paid AI calls. Mutating edit
endpoints (`replace_furniture`, `add_furniture`, `remove_furniture`, `change_color`,
`change_material`, `change_texture`, `change_finish`) remain fail-closed by default
pending approved editing providers, verified AI processing rights, and live DB wiring.
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.ai.customization.contracts import (
    ArchiveCustomizationSessionRequest,
    CustomizationSessionListResponse,
    CustomizationSessionResponse,
    DesignRevisionListResponse,
    DesignRevisionResponse,
    FurnitureSelectionValidationRequest,
    FurnitureSelectionValidationResponse,
    SelectCurrentRevisionRequest,
)
from app.ai.customization.appearance import (
    AppearanceEditEstimateResponse,
    ColorAppearanceEditRequest,
    FinishAppearanceEditRequest,
    FurnitureAppearanceEditRequest,
    FurnitureAppearanceEditResponse,
    MaterialAppearanceEditRequest,
    TextureAppearanceEditRequest,
)
from app.ai.customization.edits import (
    FurnitureAdditionRequest,
    FurnitureEditEstimateResponse,
    FurnitureEditResponse,
    FurnitureRemovalRequest,
)
from app.ai.customization.history import (
    PaginatedRevisionHistoryResponse,
    RedoRevisionRequest,
    RevisionNavigationResult,
    RevisionNavigationStateResponse,
    RevisionTreeResponse,
    UndoRevisionRequest,
)
from app.ai.customization.replacement import (
    FurnitureReplacementEditResponse,
    FurnitureReplacementEstimateResponse,
    FurnitureReplacementRequest,
)

AppearanceRequestTypes = (
    ColorAppearanceEditRequest,
    MaterialAppearanceEditRequest,
    TextureAppearanceEditRequest,
    FinishAppearanceEditRequest,
)
EditEstimateRequestUnion = (
    ColorAppearanceEditRequest
    | MaterialAppearanceEditRequest
    | TextureAppearanceEditRequest
    | FinishAppearanceEditRequest
    | FurnitureAdditionRequest
    | FurnitureRemovalRequest
    | FurnitureReplacementRequest
)
EditEstimateResponseUnion = (
    AppearanceEditEstimateResponse
    | FurnitureEditEstimateResponse
    | FurnitureReplacementEstimateResponse
)
EditResponseUnion = (
    FurnitureAppearanceEditResponse
    | FurnitureEditResponse
    | FurnitureReplacementEditResponse
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser

router = APIRouter(tags=["room-customization"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class CustomizationBackend(Protocol):
    async def create_session(
        self, *, user_id: UUID, design_id: UUID
    ) -> CustomizationSessionResponse: ...
    async def list_sessions(
        self, *, user_id: UUID
    ) -> CustomizationSessionListResponse: ...
    async def get_session(
        self, *, user_id: UUID, session_id: UUID
    ) -> CustomizationSessionResponse: ...
    async def list_revisions(
        self, *, user_id: UUID, session_id: UUID
    ) -> DesignRevisionListResponse: ...
    async def get_revision(
        self, *, user_id: UUID, session_id: UUID, revision_id: UUID
    ) -> DesignRevisionResponse: ...
    async def select_current_revision(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: SelectCurrentRevisionRequest,
    ) -> CustomizationSessionResponse: ...
    async def archive_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: ArchiveCustomizationSessionRequest,
    ) -> CustomizationSessionResponse: ...


class SelectionValidationBackend(Protocol):
    async def validate_selection(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: FurnitureSelectionValidationRequest,
    ) -> FurnitureSelectionValidationResponse: ...


class FurnitureReplacementBackend(Protocol):
    async def estimate_replacement(
        self, *, user_id: UUID, session_id: UUID, payload: FurnitureReplacementRequest
    ) -> FurnitureReplacementEstimateResponse: ...
    async def submit_replacement(
        self, *, user_id: UUID, session_id: UUID, payload: FurnitureReplacementRequest
    ) -> FurnitureReplacementEditResponse: ...
    async def list_edits(
        self, *, user_id: UUID, session_id: UUID
    ) -> list[FurnitureReplacementEditResponse]: ...
    async def get_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureReplacementEditResponse: ...
    async def cancel_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureReplacementEditResponse: ...


class FurnitureEditBackend(Protocol):
    async def estimate_edit(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: FurnitureAdditionRequest | FurnitureRemovalRequest,
    ) -> FurnitureEditEstimateResponse: ...
    async def submit_edit(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: FurnitureAdditionRequest | FurnitureRemovalRequest,
    ) -> FurnitureEditResponse: ...
    async def list_edits(
        self, *, user_id: UUID, session_id: UUID
    ) -> list[FurnitureEditResponse]: ...
    async def get_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureEditResponse: ...
    async def cancel_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureEditResponse: ...


class FurnitureAppearanceBackend(Protocol):
    async def estimate_appearance(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: FurnitureAppearanceEditRequest,
    ) -> AppearanceEditEstimateResponse: ...
    async def submit_appearance(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        payload: FurnitureAppearanceEditRequest,
    ) -> FurnitureAppearanceEditResponse: ...
    async def list_edits(
        self, *, user_id: UUID, session_id: UUID
    ) -> list[FurnitureAppearanceEditResponse]: ...
    async def get_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureAppearanceEditResponse: ...
    async def cancel_edit(
        self, *, user_id: UUID, session_id: UUID, edit_id: UUID
    ) -> FurnitureAppearanceEditResponse: ...


class RevisionHistoryBackend(Protocol):
    async def list_history(
        self, *, user_id: UUID, session_id: UUID, offset: int, limit: int
    ) -> PaginatedRevisionHistoryResponse: ...
    async def get_revision_tree(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        root_revision_id: UUID | None,
        max_depth: int,
        max_nodes: int,
    ) -> RevisionTreeResponse: ...
    async def get_navigation_state(
        self, *, user_id: UUID, session_id: UUID
    ) -> RevisionNavigationStateResponse: ...
    async def undo(
        self, *, user_id: UUID, session_id: UUID, payload: UndoRevisionRequest
    ) -> RevisionNavigationResult: ...
    async def redo(
        self, *, user_id: UUID, session_id: UUID, payload: RedoRevisionRequest
    ) -> RevisionNavigationResult: ...


async def get_revision_history_backend(request: Request) -> RevisionHistoryBackend:
    injected = getattr(request.app.state, "revision_history_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="REVISION_HISTORY_UNAVAILABLE",
        message="Revision navigation backend is unavailable pending live database wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


def _require_edit_enabled(request: Request, operation_type: str) -> None:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if settings.ai_generation_emergency_disable:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_EMERGENCY_DISABLED",
            message="AI editing is temporarily disabled.",
            headers={"Cache-Control": "private, no-store"},
        )
    if not settings.ai_room_customization_enabled:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_ROOM_CUSTOMIZATION_DISABLED",
            message="AI room customization is disabled pending approved provider verification.",
            headers={"Cache-Control": "private, no-store"},
        )
    flag_map = {
        "replace_furniture": settings.ai_furniture_replacement_enabled,
        "add_furniture": settings.ai_furniture_addition_enabled,
        "remove_furniture": settings.ai_furniture_removal_enabled,
        "change_color": settings.ai_furniture_color_enabled,
        "change_material": settings.ai_furniture_material_enabled,
        "change_texture": settings.ai_furniture_texture_enabled,
        "change_finish": settings.ai_furniture_finish_enabled,
    }
    if not flag_map.get(operation_type, False):
        code_map = {
            "replace_furniture": "AI_FURNITURE_REPLACEMENT_DISABLED",
            "change_color": "AI_APPEARANCE_EDIT_DISABLED",
            "change_material": "AI_APPEARANCE_EDIT_DISABLED",
            "change_texture": "AI_APPEARANCE_EDIT_DISABLED",
            "change_finish": "AI_APPEARANCE_EDIT_DISABLED",
        }
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code_map.get(operation_type, "AI_FURNITURE_EDIT_DISABLED"),
            message=f"AI {operation_type.replace('_', ' ')} is disabled pending approved provider verification.",
            headers={"Cache-Control": "private, no-store"},
        )


async def get_appearance_backend(request: Request) -> FurnitureAppearanceBackend:
    injected = getattr(request.app.state, "furniture_appearance_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="APPEARANCE_EDIT_UNAVAILABLE",
        message="Furniture appearance customization backend is disabled pending approved editing provider and live DB wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


def _require_replacement_enabled(request: Request) -> None:
    _require_edit_enabled(request, "replace_furniture")


async def get_furniture_edit_backend(request: Request) -> FurnitureEditBackend:
    injected = getattr(request.app.state, "furniture_edit_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="FURNITURE_EDIT_UNAVAILABLE",
        message="Furniture addition/removal backend is disabled pending approved editing provider and live DB wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


async def get_replacement_backend(request: Request) -> FurnitureReplacementBackend:
    injected = getattr(request.app.state, "furniture_replacement_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="FURNITURE_REPLACEMENT_UNAVAILABLE",
        message="Furniture replacement backend is disabled pending approved editing provider and live DB wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_selection_validation_backend(request: Request) -> SelectionValidationBackend:
    injected = getattr(request.app.state, "selection_validation_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="SELECTION_VALIDATION_UNAVAILABLE",
        message=(
            "Selection validation is unavailable pending live database, "
            "recognition, and catalogue wiring."
        ),
        headers={"Cache-Control": "private, no-store"},
    )


async def get_customization_backend(request: Request) -> CustomizationBackend:
    injected = getattr(request.app.state, "customization_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="CUSTOMIZATION_BACKEND_UNAVAILABLE",
        message=(
            "Room customization sessions are unavailable pending live database "
            "migration execution and backend wiring."
        ),
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/designs/{design_id}/customization-sessions",
    response_model=CustomizationSessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def create_customization_session(
    design_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> CustomizationSessionResponse:
    """Creates or reuses an active customization session for an owned available design."""
    _no_store(response)
    return await backend.create_session(user_id=user.user_id, design_id=design_id)


@router.get(
    "/customization-sessions",
    response_model=CustomizationSessionListResponse,
    responses=_ERRORS,
)
async def list_customization_sessions(
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> CustomizationSessionListResponse:
    _no_store(response)
    return await backend.list_sessions(user_id=user.user_id)


@router.get(
    "/customization-sessions/{session_id}",
    response_model=CustomizationSessionResponse,
    responses=_ERRORS,
)
async def get_customization_session(
    session_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> CustomizationSessionResponse:
    _no_store(response)
    return await backend.get_session(user_id=user.user_id, session_id=session_id)


@router.get(
    "/customization-sessions/{session_id}/revisions",
    response_model=DesignRevisionListResponse,
    responses=_ERRORS,
)
async def list_customization_revisions(
    session_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> DesignRevisionListResponse:
    _no_store(response)
    return await backend.list_revisions(user_id=user.user_id, session_id=session_id)


@router.get(
    "/customization-sessions/{session_id}/revisions/{revision_id}",
    response_model=DesignRevisionResponse,
    responses=_ERRORS,
)
async def get_customization_revision(
    session_id: Annotated[UUID, Path()],
    revision_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> DesignRevisionResponse:
    _no_store(response)
    return await backend.get_revision(
        user_id=user.user_id, session_id=session_id, revision_id=revision_id
    )


@router.patch(
    "/customization-sessions/{session_id}/current-revision",
    response_model=CustomizationSessionResponse,
    responses=_ERRORS,
)
async def select_customization_current_revision(
    session_id: Annotated[UUID, Path()],
    payload: SelectCurrentRevisionRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> CustomizationSessionResponse:
    """Switches current revision using optimistic concurrency (never deletes historical images)."""
    _no_store(response)
    return await backend.select_current_revision(
        user_id=user.user_id, session_id=session_id, payload=payload
    )


@router.post(
    "/customization-sessions/{session_id}/archive",
    response_model=CustomizationSessionResponse,
    responses=_ERRORS,
)
async def archive_customization_session(
    session_id: Annotated[UUID, Path()],
    payload: ArchiveCustomizationSessionRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[CustomizationBackend, Depends(get_customization_backend)],
) -> CustomizationSessionResponse:
    """Archives a customization session without deleting revisions or generated designs."""
    _no_store(response)
    return await backend.archive_session(
        user_id=user.user_id, session_id=session_id, payload=payload
    )


@router.get(
    "/customization-sessions/{session_id}/revision-tree",
    response_model=RevisionTreeResponse,
    responses=_ERRORS,
)
async def get_customization_revision_tree(
    session_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RevisionHistoryBackend, Depends(get_revision_history_backend)],
    root_revision_id: Annotated[UUID | None, Query()] = None,
    max_depth: Annotated[int, Query(ge=1, le=20)] = 8,
    max_nodes: Annotated[int, Query(ge=1, le=200)] = 100,
) -> RevisionTreeResponse:
    """Bounded DAG retrieval for branching revision trees (zero paid AI calls)."""
    _no_store(response)
    return await backend.get_revision_tree(
        user_id=user.user_id,
        session_id=session_id,
        root_revision_id=root_revision_id,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


@router.get(
    "/customization-sessions/{session_id}/navigation-state",
    response_model=RevisionNavigationStateResponse,
    responses=_ERRORS,
)
async def get_customization_navigation_state(
    session_id: Annotated[UUID, Path()],
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RevisionHistoryBackend, Depends(get_revision_history_backend)],
) -> RevisionNavigationStateResponse:
    """Returns server-authoritative Undo/Redo availability and active branch children."""
    _no_store(response)
    return await backend.get_navigation_state(user_id=user.user_id, session_id=session_id)


@router.post(
    "/customization-sessions/{session_id}/undo",
    response_model=RevisionNavigationResult,
    responses=_ERRORS,
)
async def undo_customization_revision(
    session_id: Annotated[UUID, Path()],
    payload: UndoRevisionRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RevisionHistoryBackend, Depends(get_revision_history_backend)],
) -> RevisionNavigationResult:
    """OCC-guarded Undo updating current_revision_id to eligible parent (zero AI calls/refunds)."""
    _no_store(response)
    return await backend.undo(user_id=user.user_id, session_id=session_id, payload=payload)


@router.post(
    "/customization-sessions/{session_id}/redo",
    response_model=RevisionNavigationResult,
    responses=_ERRORS,
)
async def redo_customization_revision(
    session_id: Annotated[UUID, Path()],
    payload: RedoRevisionRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RevisionHistoryBackend, Depends(get_revision_history_backend)],
) -> RevisionNavigationResult:
    """OCC-guarded Redo along active branch path or explicit target child (zero AI calls)."""
    _no_store(response)
    return await backend.redo(user_id=user.user_id, session_id=session_id, payload=payload)


@router.post(
    "/customization-sessions/{session_id}/selection/validate",
    response_model=FurnitureSelectionValidationResponse,
    responses=_ERRORS,
)
async def validate_furniture_selection(
    session_id: Annotated[UUID, Path()],
    payload: FurnitureSelectionValidationRequest,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[SelectionValidationBackend, Depends(get_selection_validation_backend)],
) -> FurnitureSelectionValidationResponse:
    """Validates temporary selection context against exact revision & catalogue (zero paid AI calls)."""
    _no_store(response)
    return await backend.validate_selection(
        user_id=user.user_id, session_id=session_id, payload=payload
    )


@router.post(
    "/customization-sessions/{session_id}/edits/estimate",
    response_model=EditEstimateResponseUnion,
    responses=_ERRORS,
)
async def estimate_furniture_replacement(
    session_id: Annotated[UUID, Path()],
    payload: EditEstimateRequestUnion,
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EditEstimateResponseUnion:
    """Honest pre-flight estimate without inventing prices or starting any AI job."""
    _no_store(response)
    if isinstance(payload, FurnitureReplacementRequest):
        repl_backend = await get_replacement_backend(request)
        return await repl_backend.estimate_replacement(
            user_id=user.user_id, session_id=session_id, payload=payload
        )
    if isinstance(payload, AppearanceRequestTypes):
        app_backend = await get_appearance_backend(request)
        return await app_backend.estimate_appearance(
            user_id=user.user_id, session_id=session_id, payload=payload
        )
    edit_backend = await get_furniture_edit_backend(request)
    return await edit_backend.estimate_edit(
        user_id=user.user_id, session_id=session_id, payload=payload
    )


@router.post(
    "/customization-sessions/{session_id}/edits",
    response_model=EditResponseUnion,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
)
async def submit_furniture_replacement(
    session_id: Annotated[UUID, Path()],
    payload: EditEstimateRequestUnion,
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EditResponseUnion:
    """Returns HTTP 202 strictly after durable validation & job acceptance (fail-closed by default)."""
    _no_store(response)
    op = (
        "replace_furniture"
        if isinstance(payload, FurnitureReplacementRequest)
        else payload.operation_type
    )
    _require_edit_enabled(request, op)
    if not payload.consent_accepted:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CONSENT_REQUIRED",
            message="Explicit user consent is required before submitting an AI edit request.",
            headers={"Cache-Control": "private, no-store"},
        )
    if payload.customization_session_id != session_id:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="SESSION_ID_MISMATCH",
            message="Payload customization_session_id must match the URL session_id.",
            headers={"Cache-Control": "private, no-store"},
        )
    if isinstance(payload, FurnitureReplacementRequest):
        repl_backend = await get_replacement_backend(request)
        return await repl_backend.submit_replacement(
            user_id=user.user_id, session_id=session_id, payload=payload
        )
    if isinstance(payload, AppearanceRequestTypes):
        app_backend = await get_appearance_backend(request)
        return await app_backend.submit_appearance(
            user_id=user.user_id, session_id=session_id, payload=payload
        )
    edit_backend = await get_furniture_edit_backend(request)
    return await edit_backend.submit_edit(
        user_id=user.user_id, session_id=session_id, payload=payload
    )


def _configured_edit_backends(request: Request) -> list[Any]:
    out: list[Any] = []
    for attr in (
        "furniture_replacement_backend",
        "furniture_edit_backend",
        "furniture_appearance_backend",
    ):
        b = getattr(request.app.state, attr, None)
        if b is not None:
            out.append(b)
    if not out:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FURNITURE_EDIT_UNAVAILABLE",
            message="Furniture edit backends are unavailable pending live DB wiring.",
            headers={"Cache-Control": "private, no-store"},
        )
    return out


@router.get(
    "/customization-sessions/{session_id}/edits",
    response_model=list[EditResponseUnion],
    responses=_ERRORS,
)
async def list_customization_edits(
    session_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[EditResponseUnion]:
    _no_store(response)
    combined: list[EditResponseUnion] = []
    for b in _configured_edit_backends(request):
        combined.extend(await b.list_edits(user_id=user.user_id, session_id=session_id))
    combined.sort(key=lambda item: item.created_at, reverse=True)
    return combined


@router.get(
    "/customization-sessions/{session_id}/edits/{edit_id}",
    response_model=EditResponseUnion,
    responses=_ERRORS,
)
async def get_customization_edit(
    session_id: Annotated[UUID, Path()],
    edit_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EditResponseUnion:
    _no_store(response)
    backends = _configured_edit_backends(request)
    last_exc: AppError | None = None
    for b in backends:
        try:
            return await b.get_edit(user_id=user.user_id, session_id=session_id, edit_id=edit_id)
        except AppError as exc:
            if exc.status_code != status.HTTP_404_NOT_FOUND:
                raise
            last_exc = exc
    assert last_exc is not None
    raise last_exc


@router.post(
    "/customization-sessions/{session_id}/edits/{edit_id}/cancel",
    response_model=EditResponseUnion,
    responses=_ERRORS,
)
async def cancel_customization_edit(
    session_id: Annotated[UUID, Path()],
    edit_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EditResponseUnion:
    _no_store(response)
    backends = _configured_edit_backends(request)
    last_exc: AppError | None = None
    for b in backends:
        try:
            return await b.cancel_edit(user_id=user.user_id, session_id=session_id, edit_id=edit_id)
        except AppError as exc:
            if exc.status_code != status.HTTP_404_NOT_FOUND:
                raise
            last_exc = exc
    assert last_exc is not None
    raise last_exc
