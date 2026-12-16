"""Domain service for reliable job submission, deduplication, status retrieval, and cancellation."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from app.core.config import Settings
from app.core.errors import (
    IdempotencyConflictError,
    InvalidJobPayloadError,
    JobNotFoundError,
    JobQueueLimitError,
    JobStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    QueueServiceUnavailableError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.lifecycle import sanitize_and_fingerprint_payload
from app.jobs.registry import resolve_registered_task, validate_registered_payload
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.jobs import BackgroundJobResponse

_logger = get_logger("ruumivo.api.services.jobs")


class BackgroundJobService:
    """Orchestrates validated background job submission, status lookups, and safe cancellation."""

    def __init__(
        self,
        *,
        settings: Settings,
        job_repository: BackgroundJobRepository,
        dispatcher: RedisJobDispatcher | None = None,
        project_repository: ProjectRepository | None = None,
        room_repository: RoomRepository | None = None,
    ) -> None:
        self._settings = settings
        self._job_repo = job_repository
        self._dispatcher = dispatcher
        self._project_repo = project_repository
        self._room_repo = room_repository

    def _require_dispatcher(self) -> RedisJobDispatcher:
        if self._dispatcher is None:
            raise QueueServiceUnavailableError()
        return self._dispatcher

    async def submit_job(
        self,
        *,
        user_id: UUID,
        job_type: str,
        project_id: UUID | None = None,
        room_id: UUID | None = None,
        payload: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[BackgroundJobResponse, bool]:
        """Validates ownership/inputs, creates durable job, and dispatches cleanly to RQ."""
        spec = resolve_registered_task(job_type, settings=self._settings)
        raw_payload = dict(payload or {})
        validated_payload = validate_registered_payload(
            spec.job_type,
            raw_payload,
            settings=self._settings,
        )
        safe_payload, fingerprint = sanitize_and_fingerprint_payload(
            job_type=spec.job_type,
            project_id=project_id,
            room_id=room_id,
            payload=validated_payload,
            max_bytes=self._settings.job_max_payload_bytes,
        )

        cleaned_idempotency: str | None = None
        if idempotency_key is not None:
            cleaned = idempotency_key.strip()
            if not cleaned or len(cleaned) > 128 or "\n" in cleaned or "\r" in cleaned:
                raise InvalidJobPayloadError(
                    message="Idempotency key must be 1-128 non-control characters."
                )
            cleaned_idempotency = cleaned

        if room_id is not None and project_id is None:
            raise InvalidJobPayloadError(
                message="room_id cannot be specified without project_id."
            )

        if project_id is not None and self._project_repo is not None:
            project = await self._project_repo.get_project_by_id(
                user_id=user_id,
                project_id=project_id,
            )
            if project is None:
                raise ProjectNotFoundError()
            if project.status == "archived":
                raise ProjectStateConflictError(
                    message="Archived projects are read-only; restore project before scheduling jobs."
                )
            if room_id is not None and self._room_repo is not None:
                room = await self._room_repo.get_room_by_id(
                    project_id=project_id,
                    room_id=room_id,
                )
                if room is None:
                    raise RoomNotFoundError()

        dispatcher = self._require_dispatcher()
        await asyncio.to_thread(dispatcher.ping)

        max_retries = self._settings.job_max_retries if spec.auto_retry_allowed else 0
        outcome, job, enqueue_state = await self._job_repo.create_or_get_job(
            user_id=user_id,
            job_type=spec.job_type,
            project_id=project_id,
            room_id=room_id,
            max_retries=max_retries,
            idempotency_key=cleaned_idempotency,
            request_fingerprint=fingerprint,
            payload=safe_payload,
            max_pending_per_user=self._settings.job_max_pending_per_user,
        )

        if outcome == "idempotency_conflict":
            raise IdempotencyConflictError()
        if outcome == "limit_exceeded":
            raise JobQueueLimitError()
        if outcome == "project_not_found":
            raise ProjectNotFoundError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only; restore project before scheduling jobs."
            )
        if outcome == "room_not_found":
            raise RoomNotFoundError()
        if outcome == "invalid_argument" or job is None:
            raise InvalidJobPayloadError()

        created = outcome == "created"
        if created:
            _logger.info("Job created (job_id=%s, job_type=%s)", job.id, job.job_type)
        elif enqueue_state != "pending_enqueue":
            # Existing idempotent job was already dispatched cleanly.
            return job, False

        # Dispatch newly created jobs (or idempotent retries of an interrupted pending_enqueue record).
        try:
            await asyncio.to_thread(
                dispatcher.enqueue_job,
                job_id=job.id,
                max_retries=job.max_retries,
            )
        except Exception:
            await self._job_repo.mark_dispatch_failed(job_id=job.id)
            _logger.error(
                "Job queue dispatch failed cleanly (job_id=%s, job_type=%s)",
                job.id,
                job.job_type,
            )
            raise

        try:
            await self._job_repo.mark_dispatched(job_id=job.id)
        except Exception as exc:
            _logger.warning(
                "Job enqueued cleanly to Redis but outbox mark_dispatched failed (job_id=%s, error=%s)",
                job.id,
                type(exc).__name__,
            )

        _logger.info(
            "Job submitted (job_id=%s, job_type=%s, queue=%s)",
            job.id,
            job.job_type,
            self._settings.resolved_job_queue_name,
        )
        return job, created

    async def get_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
    ) -> BackgroundJobResponse:
        """Retrieves durable job status strictly scoped to caller ownership via RLS."""
        job = await self._job_repo.get_job_for_user(user_id=user_id, job_id=job_id)
        if job is None:
            raise JobNotFoundError()
        return job

    async def cancel_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
    ) -> BackgroundJobResponse:
        """Cancels queued/retrying jobs immediately or records cancel request for running jobs."""
        outcome, job = await self._job_repo.request_cancel(user_id=user_id, job_id=job_id)
        if outcome == "not_found" or job is None:
            raise JobNotFoundError()
        if outcome == "terminal_conflict":
            raise JobStateConflictError(
                message="Completed or permanently failed background jobs cannot be cancelled."
            )

        if outcome in {"cancelled", "already_cancelled"}:
            if self._dispatcher is not None:
                await asyncio.to_thread(self._dispatcher.cancel_queued_job, job_id=job.id)
            _logger.info("Job cancellation confirmed (job_id=%s)", job.id)
            return job

        _logger.info("Job cancellation requested (job_id=%s)", job.id)
        return job
