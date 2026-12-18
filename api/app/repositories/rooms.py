"""User-scoped PostgreSQL repository for public.rooms via Supabase PostgREST."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal, NoReturn
from uuid import UUID

import httpx
from postgrest import CountMethod
from postgrest.exceptions import APIError as PostgrestAPIError
from supabase import AsyncClient

from app.core.errors import (
    AuthenticationError,
    DatabaseServiceUnavailableError,
    InvalidBudgetRangeError,
    InvalidInteriorStyleError,
    InvalidRoomTypeError,
    ProjectNotFoundError,
    ProjectStateConflictError,
)
from app.core.logging import get_logger
from app.schemas.projects import SortOrder
from app.schemas.rooms import RoomResponse, RoomSortField, RoomType, SupportedCurrency

_logger = get_logger("ruumivo.api.repositories.rooms")

_ROOM_COLUMNS = (
    "id, project_id, name, room_type, original_image_path, preferred_style_id, "
    "budget_min, budget_max, currency, design_notes, created_at, updated_at"
)
_WRITABLE_ROOM_COLUMNS = frozenset(
    {
        "name",
        "room_type",
        "preferred_style_id",
        "budget_min",
        "budget_max",
        "currency",
        "design_notes",
    }
)
_SORT_COLUMN_MAP: dict[RoomSortField, str] = {
    "updated_at": "updated_at",
    "created_at": "created_at",
    "name": "name",
}
_BUDGET_QUANTIZER = Decimal("0.01")

DeleteRoomOutcome = Literal[
    "deleted",
    "has_dependencies",
    "project_archived",
    "not_found",
]


def _normalize_row_budget(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value.quantize(_BUDGET_QUANTIZER)
    return Decimal(str(value)).quantize(_BUDGET_QUANTIZER)


def _map_room_row(row: dict[str, Any]) -> RoomResponse:
    normalized = dict(row)
    normalized["budget_min"] = _normalize_row_budget(row.get("budget_min"))
    normalized["budget_max"] = _normalize_row_budget(row.get("budget_max"))
    return RoomResponse.model_validate(normalized)


def _serialize_room_fields(fields: dict[str, Any]) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    for key, value in fields.items():
        if key not in _WRITABLE_ROOM_COLUMNS:
            raise ValueError(f"Attempted to write non-writable room column '{key}'.")
        if isinstance(value, Decimal):
            serialized[key] = str(value)
        elif isinstance(value, UUID):
            serialized[key] = str(value)
        else:
            serialized[key] = value
    return serialized


def _raise_for_postgrest_error(exc: PostgrestAPIError, *, operation: str) -> NoReturn:
    code = str(exc.code or "")
    message = str(exc.message or "").lower()

    if code in {"PGRST301", "PGRST302"}:
        raise AuthenticationError(
            message="Authentication token could not be accepted by the database."
        ) from exc
    if code == "PGRST202":
        _logger.error(
            "Required room SQL RPC missing or not exposed in PostgREST (operation=%s)",
            operation,
        )
        raise DatabaseServiceUnavailableError() from exc
    if code == "55000":
        raise ProjectStateConflictError(
            message="Archived projects are read-only. Restore the project before modifying rooms."
        ) from exc
    if code == "23503":
        if "preferred_style_id" in message or "interior_styles" in message:
            raise InvalidInteriorStyleError() from exc
        if "project_id" in message or "projects" in message:
            raise ProjectNotFoundError() from exc
        raise ProjectStateConflictError(
            message="Room references an invalid or unavailable resource."
        ) from exc
    if code == "23514":
        if "budget" in message:
            raise InvalidBudgetRangeError() from exc
        if "room_type" in message:
            raise InvalidRoomTypeError() from exc
        raise ProjectStateConflictError(
            message="Submitted room changes violate room integrity constraints."
        ) from exc
    if code in {"22001", "22P02"}:
        raise ProjectStateConflictError(
            message="Room fields exceed database bounds or contain invalid formatting."
        ) from exc

    _logger.error(
        "Room database operation failed (operation=%s, code=%s)",
        operation,
        code or "unknown",
    )
    raise DatabaseServiceUnavailableError() from exc


def _apply_room_filters(
    query: Any,
    *,
    project_id: UUID,
    room_type: RoomType | None,
) -> Any:
    filtered = query.eq("project_id", str(project_id))
    if room_type is not None:
        filtered = filtered.eq("room_type", room_type)
    return filtered


class RoomRepository:
    """Executes user-scoped queries against public.rooms and public.interior_styles."""

    def __init__(self, client: AsyncClient) -> None:
        self._client = client

    async def _run_db(self, *, operation: str, fn: Any) -> Any:
        try:
            return await fn()
        except PostgrestAPIError as exc:
            _raise_for_postgrest_error(exc, operation=operation)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Room database transport error (operation=%s, error=%s)",
                operation,
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

    async def is_interior_style_active(self, *, style_id: UUID) -> bool:
        """Checks whether style_id matches an active catalog row in public.interior_styles."""
        response = await self._run_db(
            operation="check_interior_style",
            fn=lambda: (
                self._client.table("interior_styles")
                .select("id")
                .eq("id", str(style_id))
                .eq("is_active", True)
                .maybe_single()
                .execute()
            ),
        )
        row = response.data if response is not None else None
        return isinstance(row, dict)

    async def get_interior_style_by_id(self, *, style_id: UUID) -> dict[str, Any] | None:
        """Fetches catalog row metadata for style_id without mutating style state."""
        response = await self._run_db(
            operation="get_interior_style",
            fn=lambda: (
                self._client.table("interior_styles")
                .select("id, slug, name, description, category, is_active")
                .eq("id", str(style_id))
                .maybe_single()
                .execute()
            ),
        )
        row = response.data if response is not None else None
        return row if isinstance(row, dict) else None

    async def create_room(
        self,
        *,
        project_id: UUID,
        name: str,
        room_type: RoomType,
        preferred_style_id: UUID | None,
        budget_min: Decimal | None,
        budget_max: Decimal | None,
        currency: SupportedCurrency,
        design_notes: str | None,
    ) -> RoomResponse:
        """Inserts a room row under the specified owned project using caller RLS."""
        payload: dict[str, Any] = {
            "project_id": str(project_id),
            "name": name,
            "room_type": room_type,
            "preferred_style_id": str(preferred_style_id) if preferred_style_id is not None else None,
            "budget_min": str(budget_min) if budget_min is not None else None,
            "budget_max": str(budget_max) if budget_max is not None else None,
            "currency": currency,
            "design_notes": design_notes,
        }
        response = await self._run_db(
            operation="create_room",
            fn=lambda: self._client.table("rooms").insert(payload).execute(),
        )
        rows = response.data if response is not None else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            _logger.error("Unexpected response payload on room creation")
            raise DatabaseServiceUnavailableError()
        return _map_room_row(rows[0])

    async def get_room_by_id(
        self,
        *,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomResponse | None:
        """Retrieves one room strictly scoped to project_id and RLS ownership."""
        response = await self._run_db(
            operation="get_room",
            fn=lambda: (
                self._client.table("rooms")
                .select(_ROOM_COLUMNS)
                .eq("id", str(room_id))
                .eq("project_id", str(project_id))
                .maybe_single()
                .execute()
            ),
        )
        row = response.data if response is not None else None
        return _map_room_row(row) if isinstance(row, dict) else None

    async def list_rooms(
        self,
        *,
        project_id: UUID,
        page: int,
        limit: int,
        room_type: RoomType | None,
        sort_by: RoomSortField,
        sort_order: SortOrder,
    ) -> tuple[list[RoomResponse], int]:
        """Lists filtered, sorted, paginated rooms belonging to project_id."""
        sort_col = _SORT_COLUMN_MAP[sort_by]
        is_desc = sort_order == "desc"
        offset = (page - 1) * limit
        range_end = offset + limit - 1

        data_query = _apply_room_filters(
            self._client.table("rooms").select(_ROOM_COLUMNS, count=CountMethod.exact),
            project_id=project_id,
            room_type=room_type,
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
                count_query = _apply_room_filters(
                    self._client.table("rooms").select("id", count=CountMethod.exact, head=True),
                    project_id=project_id,
                    room_type=room_type,
                )
                count_resp = await self._run_db(
                    operation="count_rooms",
                    fn=lambda: count_query.execute(),
                )
                total_count = int(count_resp.count or 0) if count_resp is not None else 0
                return [], total_count
            _raise_for_postgrest_error(exc, operation="list_rooms")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Room database transport error (operation=list_rooms, error=%s)",
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

        raw_rows = response.data if response is not None and isinstance(response.data, list) else []
        items = [_map_room_row(row) for row in raw_rows if isinstance(row, dict)]
        total = int(response.count) if response is not None and response.count is not None else len(items)
        return items, total

    async def update_room_fields(
        self,
        *,
        project_id: UUID,
        room_id: UUID,
        fields: dict[str, Any],
    ) -> RoomResponse | None:
        """Applies partial column updates scoped to project_id and room_id."""
        serialized = _serialize_room_fields(fields)
        response = await self._run_db(
            operation="update_room",
            fn=lambda: (
                self._client.table("rooms")
                .update(serialized)
                .eq("id", str(room_id))
                .eq("project_id", str(project_id))
                .execute()
            ),
        )
        rows = response.data if response is not None else None
        if not isinstance(rows, list) or not rows:
            return None
        if not isinstance(rows[0], dict):
            raise DatabaseServiceUnavailableError()
        return _map_room_row(rows[0])

    async def delete_eligible_room(
        self,
        *,
        project_id: UUID,
        room_id: UUID,
    ) -> DeleteRoomOutcome:
        """Invokes atomic SQL RPC deleting a room only when eligible."""
        response = await self._run_db(
            operation="delete_eligible_room",
            fn=lambda: self._client.rpc(
                "delete_eligible_room",
                {
                    "p_project_id": str(project_id),
                    "p_room_id": str(room_id),
                },
            ).execute(),
        )
        outcome = response.data if response is not None else None
        if outcome in {"deleted", "has_dependencies", "project_archived", "not_found"}:
            return outcome
        _logger.error("Unexpected outcome from delete_eligible_room RPC")
        raise DatabaseServiceUnavailableError()
