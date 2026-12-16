"""PostgreSQL repository for RLS user job reads and trusted service_role job RPCs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from supabase import AsyncClient

from app.core.config import Settings
from app.core.errors import AuthenticationError, DatabaseServiceUnavailableError
from app.core.logging import get_logger
from app.integrations.supabase import create_storage_admin_supabase_client
from app.schemas.jobs import BackgroundJobResponse

_logger = get_logger("ruumivo.api.repositories.jobs")

_USER_JOB_COLUMNS = (
    "id, project_id, room_id, job_type, status, progress, attempt_count, max_retries, "
    "cancel_requested, error_code, created_at, updated_at, started_at, completed_at"
)


def _map_job_row(row: dict[str, Any]) -> BackgroundJobResponse:
    return BackgroundJobResponse.model_validate(row)


class BackgroundJobRepository:
    """Coordinates user-scoped RLS job reads and atomic server-only CAS/lease RPCs."""

    def __init__(
        self,
        *,
        settings: Settings,
        user_client: AsyncClient | None = None,
        admin_client: AsyncClient | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._user_client = user_client
        self._admin_client = admin_client
        self._http_client = http_client

    async def _get_admin_client(self) -> AsyncClient:
        if self._admin_client is None:
            self._admin_client = await create_storage_admin_supabase_client(
                self._settings,
                http_client=self._http_client,
            )
        return self._admin_client

    async def _run_rpc(self, *, rpc_name: str, params: dict[str, Any]) -> dict[str, Any]:
        client = await self._get_admin_client()
        try:
            response = await client.rpc(rpc_name, params).execute()
        except PostgrestAPIError as exc:
            _logger.error(
                "Background job RPC failed (rpc=%s, code=%s)",
                rpc_name,
                exc.code or "unknown",
            )
            raise DatabaseServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Background job RPC transport error (rpc=%s, error=%s)",
                rpc_name,
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

        data = response.data if response is not None else None
        if not isinstance(data, dict):
            _logger.error("Unexpected payload returned by RPC %s", rpc_name)
            raise DatabaseServiceUnavailableError()
        return data

    async def get_job_for_user(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
    ) -> BackgroundJobResponse | None:
        """Retrieves one background job using the caller's RLS-scoped Supabase client."""
        if self._user_client is None:
            raise DatabaseServiceUnavailableError()
        try:
            response = await (
                self._user_client.table("background_jobs")
                .select(_USER_JOB_COLUMNS)
                .eq("id", str(job_id))
                .eq("user_id", str(user_id))
                .maybe_single()
                .execute()
            )
        except PostgrestAPIError as exc:
            if str(exc.code or "") in {"PGRST301", "PGRST302"}:
                raise AuthenticationError(
                    message="Authentication token could not be accepted by the database."
                ) from exc
            _logger.error("User job read failed cleanly (code=%s)", exc.code or "unknown")
            raise DatabaseServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error("User job read transport error (%s)", type(exc).__name__)
            raise DatabaseServiceUnavailableError() from exc

        row = response.data if response is not None else None
        return _map_job_row(row) if isinstance(row, dict) else None

    async def create_or_get_job(
        self,
        *,
        user_id: UUID,
        job_type: str,
        project_id: UUID | None,
        room_id: UUID | None,
        max_retries: int,
        idempotency_key: str | None,
        request_fingerprint: str,
        payload: dict[str, Any],
        max_pending_per_user: int,
    ) -> tuple[str, BackgroundJobResponse | None, str | None]:
        """Atomically validates quota/idempotency/ownership and inserts queued record."""
        data = await self._run_rpc(
            rpc_name="create_or_get_background_job",
            params={
                "p_user_id": str(user_id),
                "p_job_type": job_type,
                "p_project_id": str(project_id) if project_id is not None else None,
                "p_room_id": str(room_id) if room_id is not None else None,
                "p_max_retries": max_retries,
                "p_idempotency_key": idempotency_key,
                "p_request_fingerprint": request_fingerprint,
                "p_payload": payload,
                "p_max_pending_per_user": max_pending_per_user,
            },
        )
        outcome = str(data.get("outcome") or "error")
        raw_job = data.get("job")
        enqueue_state = (
            str(raw_job.get("enqueue_state"))
            if isinstance(raw_job, dict) and raw_job.get("enqueue_state") is not None
            else None
        )
        job = _map_job_row(raw_job) if isinstance(raw_job, dict) else None
        return outcome, job, enqueue_state

    async def mark_dispatched(self, *, job_id: UUID) -> None:
        await self._run_rpc(
            rpc_name="mark_background_job_dispatched",
            params={"p_job_id": str(job_id)},
        )

    async def mark_dispatch_failed(
        self,
        *,
        job_id: UUID,
        error_code: str = "queue_dispatch_failed",
    ) -> None:
        await self._run_rpc(
            rpc_name="mark_background_job_dispatch_failed",
            params={"p_job_id": str(job_id), "p_error_code": error_code},
        )

    async def request_cancel(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
    ) -> tuple[str, BackgroundJobResponse | None]:
        data = await self._run_rpc(
            rpc_name="request_cancel_background_job",
            params={"p_user_id": str(user_id), "p_job_id": str(job_id)},
        )
        outcome = str(data.get("outcome") or "error")
        raw_job = data.get("job")
        job = _map_job_row(raw_job) if isinstance(raw_job, dict) else None
        return outcome, job

    async def claim_attempt(
        self,
        *,
        job_id: UUID,
        lease_seconds: int,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="claim_background_job_attempt",
            params={"p_job_id": str(job_id), "p_lease_seconds": lease_seconds},
        )

    async def update_progress(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        progress: int | None,
        extend_lease_seconds: int,
    ) -> tuple[str, bool]:
        data = await self._run_rpc(
            rpc_name="update_background_job_progress",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_progress": progress,
                "p_extend_lease_seconds": extend_lease_seconds,
            },
        )
        return str(data.get("outcome") or "stale_lease"), bool(data.get("cancel_requested", False))

    async def complete_attempt(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        result_summary: dict[str, Any],
    ) -> str:
        data = await self._run_rpc(
            rpc_name="complete_background_job_attempt",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_result_summary": result_summary,
            },
        )
        return str(data.get("outcome") or "stale_lease")

    async def acknowledge_cancelled(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
    ) -> str:
        data = await self._run_rpc(
            rpc_name="acknowledge_background_job_cancelled",
            params={"p_job_id": str(job_id), "p_lease_token": str(lease_token)},
        )
        return str(data.get("outcome") or "stale_lease")

    async def fail_or_retry(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        retryable: bool,
        error_code: str,
        next_retry_at: datetime | None,
    ) -> tuple[str, BackgroundJobResponse | None]:
        data = await self._run_rpc(
            rpc_name="fail_or_retry_background_job",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_retryable": retryable,
                "p_error_code": error_code[:80],
                "p_next_retry_at": next_retry_at.isoformat() if next_retry_at is not None else None,
            },
        )
        raw_job = data.get("job")
        job = _map_job_row(raw_job) if isinstance(raw_job, dict) else None
        return str(data.get("outcome") or "stale_lease"), job

    async def recover_stale_jobs(
        self,
        *,
        limit: int = 50,
        dispatch_grace_seconds: int = 30,
    ) -> dict[str, list[UUID]]:
        data = await self._run_rpc(
            rpc_name="recover_stale_background_jobs",
            params={
                "p_limit": limit,
                "p_dispatch_grace_seconds": dispatch_grace_seconds,
            },
        )
        return {
            "requeue_ids": [UUID(str(x)) for x in (data.get("requeue_ids") or [])],
            "failed_ids": [UUID(str(x)) for x in (data.get("failed_ids") or [])],
            "cancelled_ids": [UUID(str(x)) for x in (data.get("cancelled_ids") or [])],
        }
