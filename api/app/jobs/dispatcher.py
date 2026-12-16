"""RQ queue dispatcher submitting only validated job IDs via JSON serialization."""

from __future__ import annotations

from uuid import UUID

import redis
from redis.exceptions import RedisError
from rq import Retry
from rq.exceptions import NoSuchJobError
from rq.job import Job

from app.core.config import Settings, redact_redis_url
from app.core.errors import JobQueueLimitError, QueueServiceUnavailableError
from app.core.logging import get_logger
from app.integrations.redis import create_rq_queue, create_sync_redis_client
from app.jobs.lifecycle import compute_retry_schedule

_logger = get_logger("ruumivo.api.jobs.dispatcher")

WORKER_ENTRYPOINT = "app.jobs.worker.execute_background_job"


class RedisJobDispatcher:
    """Safely submits approved job references onto environment-isolated RQ queues."""

    def __init__(
        self,
        *,
        settings: Settings,
        sync_redis: redis.Redis | None = None,
        is_async: bool = True,
    ) -> None:
        self._settings = settings
        self._injected_redis = sync_redis
        self._is_async = is_async

    def _get_redis(self) -> redis.Redis:
        if self._injected_redis is not None:
            return self._injected_redis
        return create_sync_redis_client(self._settings)

    def _rq_job_id(self, job_id: UUID) -> str:
        return f"{self._settings.resolved_job_queue_name}__{job_id}"

    def ping(self) -> None:
        """Verifies Redis connectivity before creating durable submission work."""
        try:
            conn = self._get_redis()
            if not conn.ping():
                raise QueueServiceUnavailableError()
        except QueueServiceUnavailableError:
            raise
        except (RedisError, OSError, ValueError) as exc:
            _logger.error(
                "Redis ping failed during dispatch precheck (target=%s, error=%s)",
                redact_redis_url(self._settings.redis_url),
                type(exc).__name__,
            )
            raise QueueServiceUnavailableError() from exc

    def enqueue_job(
        self,
        *,
        job_id: UUID,
        max_retries: int,
    ) -> str:
        """Enqueues ONLY the durable job UUID to RQ using JSONSerializer and retry schedule."""
        try:
            conn = self._get_redis()
            queue = create_rq_queue(conn, self._settings, is_async=self._is_async)
            if queue.count >= self._settings.job_queue_max_depth:
                raise JobQueueLimitError(
                    message="Background job queue is at capacity; please try again shortly."
                )

            rq_job_id = self._rq_job_id(job_id)
            try:
                existing = Job.fetch(rq_job_id, connection=conn, serializer=queue.serializer)
            except NoSuchJobError:
                existing = None

            if existing is not None:
                existing_status = existing.get_status(refresh=False)
                if existing_status in {"queued", "started", "deferred", "scheduled"}:
                    return rq_job_id
                # Clean stale finished/failed/canceled RQ handle so controlled recovery can re-enqueue.
                existing.delete()

            retry_policy = None
            if max_retries > 0:
                intervals = compute_retry_schedule(
                    max_retries=max_retries,
                    base_seconds=self._settings.job_retry_backoff_base_seconds,
                )
                retry_policy = Retry(max=max_retries, interval=intervals)

            queue.enqueue(
                WORKER_ENTRYPOINT,
                args=(str(job_id),),
                job_id=rq_job_id,
                job_timeout=self._settings.job_default_timeout_seconds,
                result_ttl=self._settings.job_result_ttl_seconds,
                failure_ttl=self._settings.job_result_ttl_seconds,
                retry=retry_policy,
            )
            return rq_job_id
        except (JobQueueLimitError, QueueServiceUnavailableError):
            raise
        except (RedisError, OSError, ValueError) as exc:
            _logger.error(
                "Redis job enqueue failed (job_id=%s, queue=%s, error=%s)",
                job_id,
                self._settings.resolved_job_queue_name,
                type(exc).__name__,
            )
            raise QueueServiceUnavailableError() from exc

    def cancel_queued_job(self, *, job_id: UUID) -> bool:
        """Cancels a queued/scheduled RQ job if not already executing."""
        try:
            conn = self._get_redis()
            queue = create_rq_queue(conn, self._settings, is_async=self._is_async)
            rq_job_id = self._rq_job_id(job_id)
            existing = Job.fetch(rq_job_id, connection=conn, serializer=queue.serializer)
            status_val = existing.get_status(refresh=False)
            if status_val in {"queued", "scheduled", "deferred"}:
                existing.cancel()
                return True
            return False
        except NoSuchJobError:
            return False
        except (RedisError, OSError, ValueError) as exc:
            _logger.warning(
                "Redis cancel cleanup failed safely (job_id=%s, error=%s)",
                job_id,
                type(exc).__name__,
            )
            return False
