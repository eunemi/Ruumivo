"""Project Management domain service enforcing lifecycle invariants and privacy-safe logging."""

import math
from typing import Any
from uuid import UUID

from app.core.errors import (
    ProjectHasDependenciesError,
    ProjectNotFoundError,
    ProjectStateConflictError,
)
from app.core.logging import get_logger
from app.repositories.projects import ProjectRepository
from app.schemas.projects import (
    ProjectCreate,
    ProjectListResponse,
    ProjectPagination,
    ProjectResponse,
    ProjectSortField,
    ProjectStatus,
    ProjectUpdate,
    SortOrder,
)

_logger = get_logger()

_ALLOWED_PATCH_TRANSITIONS: dict[ProjectStatus, frozenset[ProjectStatus]] = {
    "draft": frozenset({"draft", "active", "archived"}),
    "active": frozenset({"active", "archived"}),
    "archived": frozenset(),
}


class ProjectService:
    """Coordinates project CRUD, lifecycle transitions, pagination, and safe deletion."""

    def __init__(self, repository: ProjectRepository) -> None:
        self._repo = repository

    async def create_project(
        self,
        *,
        user_id: UUID,
        payload: ProjectCreate,
    ) -> ProjectResponse:
        """Creates a draft project owned exclusively by verified user_id."""
        created = await self._repo.create_project(
            user_id=user_id,
            title=payload.title,
            description=payload.description,
        )
        _logger.info(
            "Project creation succeeded (project_id=%s, status=%s)",
            created.id,
            created.status,
        )
        return created

    async def list_projects(
        self,
        *,
        user_id: UUID,
        page: int,
        limit: int,
        status: ProjectStatus | None,
        search: str | None,
        sort_by: ProjectSortField,
        sort_order: SortOrder,
    ) -> ProjectListResponse:
        """Lists caller projects with accurate database pagination counts."""
        cleaned_search = search.strip() if isinstance(search, str) else None
        normalized_search = cleaned_search if cleaned_search else None

        items, total = await self._repo.list_projects(
            user_id=user_id,
            page=page,
            limit=limit,
            status=status,
            search=normalized_search,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        total_pages = math.ceil(total / limit) if total > 0 else 0
        pagination = ProjectPagination(
            page=page,
            limit=limit,
            total=total,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_previous=page > 1 and total > 0,
        )
        return ProjectListResponse(items=items, pagination=pagination)

    async def get_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse:
        """Retrieves one user-owned project or fails identically with 404."""
        project = await self._repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if project is None:
            raise ProjectNotFoundError()
        return project

    async def update_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        payload: ProjectUpdate,
    ) -> ProjectResponse:
        """Applies validated partial updates with lifecycle and concurrency guards."""
        existing = await self._repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if existing is None:
            raise ProjectNotFoundError()

        if existing.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before editing."
            )

        if "status" in payload.model_fields_set and payload.status is not None:
            allowed_targets = _ALLOWED_PATCH_TRANSITIONS[existing.status]
            if payload.status not in allowed_targets:
                raise ProjectStateConflictError(
                    message=f"Project status transition from '{existing.status}' to '{payload.status}' is not allowed."
                )

        fields: dict[str, Any] = {}
        if "title" in payload.model_fields_set and payload.title is not None:
            fields["title"] = payload.title
        if "description" in payload.model_fields_set:
            fields["description"] = payload.description
        if "status" in payload.model_fields_set and payload.status is not None:
            fields["status"] = payload.status

        updated = await self._repo.update_project_fields(
            user_id=user_id,
            project_id=project_id,
            fields=fields,
            expected_statuses=(existing.status,),
        )
        if updated is None:
            refetched = await self._repo.get_project_by_id(
                user_id=user_id,
                project_id=project_id,
            )
            if refetched is None:
                raise ProjectNotFoundError()
            raise ProjectStateConflictError(
                message="Project status changed concurrently; retry with the updated state."
            )

        _logger.info(
            "Project update succeeded (project_id=%s, status=%s)",
            updated.id,
            updated.status,
        )
        return updated

    async def archive_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse:
        """Idempotently archives a draft or active project while preserving all rooms."""
        updated = await self._repo.update_project_fields(
            user_id=user_id,
            project_id=project_id,
            fields={"status": "archived"},
            expected_statuses=("draft", "active"),
        )
        if updated is not None:
            _logger.info("Project archive succeeded (project_id=%s)", updated.id)
            return updated

        existing = await self._repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if existing is None:
            raise ProjectNotFoundError()
        if existing.status == "archived":
            return existing

        raise ProjectStateConflictError(
            message="Project state changed concurrently during archive; retry request."
        )

    async def restore_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse:
        """Restores an archived project strictly to active status."""
        updated = await self._repo.update_project_fields(
            user_id=user_id,
            project_id=project_id,
            fields={"status": "active"},
            expected_statuses=("archived",),
        )
        if updated is not None:
            _logger.info("Project restore succeeded (project_id=%s)", updated.id)
            return updated

        existing = await self._repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if existing is None:
            raise ProjectNotFoundError()

        raise ProjectStateConflictError(
            message="Only archived projects can be restored."
        )

    async def delete_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> None:
        """Permanently deletes an empty user-owned project; blocks when rooms exist."""
        _ = user_id  # Verified user identity ensures RPC runs inside caller RLS context.
        outcome = await self._repo.delete_empty_project(project_id=project_id)
        if outcome == "deleted":
            _logger.info("Project deletion succeeded (project_id=%s)", project_id)
            return None
        if outcome == "has_dependencies":
            raise ProjectHasDependenciesError()
        raise ProjectNotFoundError()
