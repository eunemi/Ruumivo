"""User-scoped PostgreSQL repository for public.projects using Supabase PostgREST."""

from collections.abc import Callable
from typing import Any, Literal, NoReturn
from uuid import UUID

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from postgrest.types import CountMethod
from supabase import AsyncClient

from app.core.errors import (
    AppError,
    AuthenticationError,
    DatabaseServiceUnavailableError,
    ProjectStateConflictError,
)
from app.core.logging import get_logger
from app.schemas.projects import (
    ProjectResponse,
    ProjectSortField,
    ProjectStatus,
    SortOrder,
)

_logger = get_logger()

_PROJECT_COLUMNS = "id, user_id, title, description, status, created_at, updated_at"
_SORT_COLUMN_MAP: dict[ProjectSortField, str] = {
    "updated_at": "updated_at",
    "created_at": "created_at",
    "title": "title",
}

DeleteProjectOutcome = Literal["deleted", "has_dependencies", "not_found"]


def escape_ilike_pattern(raw: str) -> str:
    """Escapes PostgreSQL ILIKE metacharacters so user searches stay literal substrings."""
    return (
        raw.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _map_project_row(raw: dict[str, Any]) -> ProjectResponse:
    """Validates and converts a PostgREST row dictionary into ProjectResponse."""
    return ProjectResponse.model_validate(raw)


def _raise_for_postgrest_error(exc: PostgrestAPIError, *, operation: str) -> NoReturn:
    """Translates PostgREST errors safely without revealing raw SQL or database details."""
    code = str(exc.code or "")
    if code in {"PGRST301", "PGRST302"}:
        raise AuthenticationError(
            code="invalid_access_token",
            message="Database authorization could not verify the user token.",
        ) from exc
    if code in {"23514", "22001", "22P02"}:
        raise AppError(
            status_code=422,
            code="project_validation_error",
            message="Submitted project values violate database validation constraints.",
            headers={"Cache-Control": "private, no-store"},
        ) from exc
    if code == "PGRST202" and operation == "delete_empty_project":
        _logger.error("Safe project deletion RPC is missing from database schema (%s)", operation)
        raise ProjectStateConflictError(
            message=(
                "Safe permanent deletion function is not active in the database yet. "
                "Archive the project instead."
            )
        ) from exc
    _logger.error("Project database operation failed cleanly (operation=%s, code=%s)", operation, code or "unknown")
    raise DatabaseServiceUnavailableError() from exc


def _apply_project_filters(
    query: Any,
    *,
    user_id: UUID,
    status: ProjectStatus | None,
    search: str | None,
) -> Any:
    """Applies identical owner, optional status, and escaped search filters cleanly."""
    filtered = query.eq("user_id", str(user_id))
    if status is not None:
        filtered = filtered.eq("status", status)
    if search:
        filtered = filtered.ilike("title", f"%{escape_ilike_pattern(search)}%")
    return filtered


class ProjectRepository:
    """User-scoped repository forwarding caller JWT through AsyncClient under RLS."""

    def __init__(self, client: AsyncClient) -> None:
        self._client = client

    async def _run_db(self, *, operation: str, fn: Callable[[], Any]) -> Any:
        try:
            return await fn()
        except PostgrestAPIError as exc:
            _raise_for_postgrest_error(exc, operation=operation)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Project database transport error (operation=%s, error=%s)",
                operation,
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

    async def create_project(
        self,
        *,
        user_id: UUID,
        title: str,
        description: str | None,
    ) -> ProjectResponse:
        """Inserts a new draft project scoped strictly to the verified user_id."""
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "title": title,
            "description": description,
            "status": "draft",
        }
        response = await self._run_db(
            operation="create_project",
            fn=lambda: self._client.table("projects").insert(payload).execute(),
        )
        rows = response.data if response is not None else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            _logger.error("Unexpected response payload on project creation")
            raise DatabaseServiceUnavailableError()
        return _map_project_row(rows[0])

    async def get_project_by_id(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse | None:
        """Retrieves one user-owned project without revealing inaccessible foreign IDs."""
        response = await self._run_db(
            operation="get_project",
            fn=lambda: (
                self._client.table("projects")
                .select(_PROJECT_COLUMNS)
                .eq("id", str(project_id))
                .eq("user_id", str(user_id))
                .maybe_single()
                .execute()
            ),
        )
        row = response.data if response is not None else None
        return _map_project_row(row) if isinstance(row, dict) else None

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
    ) -> tuple[list[ProjectResponse], int]:
        """Lists filtered, sorted, paginated caller-owned projects with deterministic ordering."""
        sort_col = _SORT_COLUMN_MAP[sort_by]
        is_desc = sort_order == "desc"
        offset = (page - 1) * limit
        range_end = offset + limit - 1

        data_query = _apply_project_filters(
            self._client.table("projects").select(_PROJECT_COLUMNS, count=CountMethod.exact),
            user_id=user_id,
            status=status,
            search=search,
        )
        data_query = (
            data_query.order(sort_col, desc=is_desc)
            .order("id", desc=is_desc)
            .range(offset, range_end)
        )

        try:
            response = await data_query.execute()
        except PostgrestAPIError as exc:
            # PostgREST returns PGRST103 (416 Range Not Satisfiable) when offset >= total rows.
            if str(exc.code or "") == "PGRST103":
                count_query = _apply_project_filters(
                    self._client.table("projects").select("id", count=CountMethod.exact, head=True),
                    user_id=user_id,
                    status=status,
                    search=search,
                )
                count_resp = await self._run_db(
                    operation="count_projects",
                    fn=lambda: count_query.execute(),
                )
                total_count = int(count_resp.count or 0) if count_resp is not None else 0
                return [], total_count
            _raise_for_postgrest_error(exc, operation="list_projects")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Project database transport error (operation=list_projects, error=%s)",
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

        raw_rows = response.data if response is not None and isinstance(response.data, list) else []
        items = [_map_project_row(row) for row in raw_rows if isinstance(row, dict)]
        total = int(response.count) if response is not None and response.count is not None else len(items)
        return items, total

    async def update_project_fields(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        fields: dict[str, Any],
        expected_statuses: tuple[ProjectStatus, ...],
    ) -> ProjectResponse | None:
        """Performs an atomic conditional UPDATE returning the updated row or None if unmatched."""
        def _build_query():
            query = (
                self._client.table("projects")
                .update(fields)
                .eq("id", str(project_id))
                .eq("user_id", str(user_id))
            )
            if len(expected_statuses) == 1:
                query = query.eq("status", expected_statuses[0])
            else:
                query = query.in_("status", list(expected_statuses))
            return query.execute()

        response = await self._run_db(operation="update_project", fn=_build_query)
        rows = response.data if response is not None else None
        if not isinstance(rows, list) or not rows:
            return None
        if not isinstance(rows[0], dict):
            raise DatabaseServiceUnavailableError()
        return _map_project_row(rows[0])

    async def delete_empty_project(self, *, project_id: UUID) -> DeleteProjectOutcome:
        """Invokes atomic SQL RPC deleting project only when zero dependent rooms exist."""
        response = await self._run_db(
            operation="delete_empty_project",
            fn=lambda: self._client.rpc(
                "delete_empty_project",
                {"p_project_id": str(project_id)},
            ).execute(),
        )
        outcome = response.data if response is not None else None
        if outcome in {"deleted", "has_dependencies", "not_found"}:
            return outcome
        _logger.error("Unexpected outcome from delete_empty_project RPC")
        raise DatabaseServiceUnavailableError()
