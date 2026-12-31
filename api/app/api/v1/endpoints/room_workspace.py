"""Read-only aggregated endpoint for the Unified Room Workspace (PART 14.13).

Endpoint:
  - GET /api/v1/projects/{project_id}/rooms/{room_id}/workspace-summary

Requires verified JWT authentication, returns `Cache-Control: private, no-store`,
fails closed (`503 WORKSPACE_BACKEND_UNAVAILABLE`) when backend wiring is absent,
and NEVER triggers paid AI operations.
"""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status

from app.core.errors import AppError, ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.room_workspace import RoomWorkspaceSummaryResponse

router = APIRouter(
    prefix="/projects/{project_id}/rooms/{room_id}",
    tags=["room-workspace"],
)

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


class RoomWorkspaceBackend(Protocol):
    async def get_workspace_summary(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomWorkspaceSummaryResponse: ...


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_room_workspace_backend(request: Request) -> RoomWorkspaceBackend:
    injected = getattr(request.app.state, "room_workspace_backend", None)
    if injected is not None:
        return injected
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="WORKSPACE_BACKEND_UNAVAILABLE",
        message="Unified room workspace summary backend is unavailable pending live database wiring.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(
    "/workspace-summary",
    response_model=RoomWorkspaceSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Read aggregated design-to-shop workspace summary for an owned room",
    responses=_ERRORS,
)
async def get_room_workspace_summary(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    backend: Annotated[RoomWorkspaceBackend, Depends(get_room_workspace_backend)],
) -> RoomWorkspaceSummaryResponse:
    _no_store(response)
    return await backend.get_workspace_summary(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )
