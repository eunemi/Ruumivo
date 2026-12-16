"""Domain service layer enforcing room ownership, project lifecycle, style, and budget rules."""

from __future__ import annotations

import math
from typing import Any
from uuid import UUID

from app.core.errors import (
    InvalidBudgetRangeError,
    InvalidInteriorStyleError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomHasDependenciesError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.projects import ProjectPagination, ProjectResponse, SortOrder
from app.schemas.rooms import (
    RoomCreate,
    RoomListResponse,
    RoomResponse,
    RoomSortField,
    RoomType,
    RoomUpdate,
)

_logger = get_logger("ruumivo.api.services.rooms")


class RoomService:
    """Coordinates room business logic between API handlers and RLS-scoped repositories."""

    def __init__(
        self,
        room_repository: RoomRepository,
        project_repository: ProjectRepository,
    ) -> None:
        self._room_repo = room_repository
        self._project_repo = project_repository

    async def _require_owned_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse:
        project = await self._project_repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if project is None:
            raise ProjectNotFoundError()
        return project

    async def create_room(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        payload: RoomCreate,
    ) -> RoomResponse:
        """Creates a room inside an owned draft/active project."""
        project = await self._require_owned_project(user_id=user_id, project_id=project_id)
        if project.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before adding rooms."
            )

        if payload.preferred_style_id is not None:
            is_active = await self._room_repo.is_interior_style_active(
                style_id=payload.preferred_style_id
            )
            if not is_active:
                raise InvalidInteriorStyleError()

        room = await self._room_repo.create_room(
            project_id=project_id,
            name=payload.name,
            room_type=payload.room_type,
            preferred_style_id=payload.preferred_style_id,
            budget_min=payload.budget_min,
            budget_max=payload.budget_max,
            currency=payload.currency,
            design_notes=payload.design_notes,
        )
        _logger.info(
            "Room creation succeeded (project_id=%s, room_id=%s, room_type=%s)",
            room.project_id,
            room.id,
            room.room_type,
        )
        return room

    async def list_rooms(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        page: int,
        limit: int,
        room_type: RoomType | None,
        sort_by: RoomSortField,
        sort_order: SortOrder,
    ) -> RoomListResponse:
        """Returns paginated rooms belonging to an owned project (including archived read access)."""
        await self._require_owned_project(user_id=user_id, project_id=project_id)

        items, total = await self._room_repo.list_rooms(
            project_id=project_id,
            page=page,
            limit=limit,
            room_type=room_type,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        total_pages = math.ceil(total / limit) if total > 0 else 0
        has_next = page < total_pages
        has_previous = page > 1 and total_pages > 0

        return RoomListResponse(
            items=items,
            pagination=ProjectPagination(
                page=page,
                limit=limit,
                total=total,
                total_pages=total_pages,
                has_next=has_next,
                has_previous=has_previous,
            ),
        )

    async def get_room(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomResponse:
        """Retrieves one room within an owned project (returns 404 for foreign or missing IDs)."""
        await self._require_owned_project(user_id=user_id, project_id=project_id)
        room = await self._room_repo.get_room_by_id(
            project_id=project_id,
            room_id=room_id,
        )
        if room is None:
            raise RoomNotFoundError()
        return room

    async def update_room(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        payload: RoomUpdate,
    ) -> RoomResponse:
        """Partially updates editable fields on a room inside a draft/active owned project."""
        project = await self._require_owned_project(user_id=user_id, project_id=project_id)
        if project.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before editing rooms."
            )

        existing = await self._room_repo.get_room_by_id(
            project_id=project_id,
            room_id=room_id,
        )
        if existing is None:
            raise RoomNotFoundError()

        fields_set = payload.model_fields_set
        effective_min = (
            payload.budget_min if "budget_min" in fields_set else existing.budget_min
        )
        effective_max = (
            payload.budget_max if "budget_max" in fields_set else existing.budget_max
        )
        if (
            effective_min is not None
            and effective_max is not None
            and effective_max < effective_min
        ):
            raise InvalidBudgetRangeError()

        if "preferred_style_id" in fields_set and payload.preferred_style_id is not None:
            if payload.preferred_style_id != existing.preferred_style_id:
                is_active = await self._room_repo.is_interior_style_active(
                    style_id=payload.preferred_style_id
                )
                if not is_active:
                    raise InvalidInteriorStyleError()

        fields: dict[str, Any] = {}
        if "name" in fields_set and payload.name is not None:
            fields["name"] = payload.name
        if "room_type" in fields_set and payload.room_type is not None:
            fields["room_type"] = payload.room_type
        if "preferred_style_id" in fields_set:
            fields["preferred_style_id"] = payload.preferred_style_id
        if "budget_min" in fields_set:
            fields["budget_min"] = payload.budget_min
        if "budget_max" in fields_set:
            fields["budget_max"] = payload.budget_max
        if "currency" in fields_set and payload.currency is not None:
            fields["currency"] = payload.currency
        if "design_notes" in fields_set:
            fields["design_notes"] = payload.design_notes

        updated = await self._room_repo.update_room_fields(
            project_id=project_id,
            room_id=room_id,
            fields=fields,
        )
        if updated is None:
            refetched = await self._room_repo.get_room_by_id(
                project_id=project_id,
                room_id=room_id,
            )
            if refetched is None:
                raise RoomNotFoundError()
            raise ProjectStateConflictError(
                message="Room could not be updated due to a concurrent state change."
            )

        _logger.info(
            "Room update succeeded (project_id=%s, room_id=%s, room_type=%s)",
            updated.project_id,
            updated.id,
            updated.room_type,
        )
        return updated

    async def delete_room(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> None:
        """Atomically deletes an eligible room or raises conflict/not-found errors."""
        outcome = await self._room_repo.delete_eligible_room(
            project_id=project_id,
            room_id=room_id,
        )
        if outcome == "deleted":
            _logger.info(
                "Room deletion succeeded (project_id=%s, room_id=%s)",
                project_id,
                room_id,
            )
            return None
        if outcome == "has_dependencies":
            raise RoomHasDependenciesError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before deleting rooms."
            )

        project = await self._project_repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if project is None:
            raise ProjectNotFoundError()
        raise RoomNotFoundError()
