"""Independent RQ background worker entrypoint, lease-fenced executor, and recovery tool."""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
import logging
import sys
from typing import Any
from uuid import UUID

from rq import Worker
from rq.serializers import JSONSerializer
from rq.timeouts import BaseTimeoutException

from app.core.config import Settings, get_settings, redact_redis_url
from app.core.errors import UnsupportedJobTypeError
from app.core.logging import configure_logging, get_logger
from app.integrations.redis import create_rq_queue, create_sync_redis_client
from app.integrations.supabase import create_supabase_http_client
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.lifecycle import (
    PermanentTaskError,
    RetryableTaskError,
    TaskCancelledError,
    compute_retry_schedule,
)
from app.jobs.registry import resolve_registered_task
from app.repositories.jobs import BackgroundJobRepository

_logger = get_logger("ruumivo.api.jobs.worker")


class _WorkerExecutionContext:
    """Thread-safe / single-runner execution bridge between sync handlers and async CAS RPCs."""

    def __init__(
        self,
        *,
        runner: asyncio.Runner,
        repo: BackgroundJobRepository,
        job_id: UUID,
        user_id: UUID,
        project_id: UUID | None,
        room_id: UUID | None,
        attempt_count: int,
        lease_token: UUID,
        lease_ttl_seconds: int,
        initial_cancel_requested: bool,
        settings: Settings | None = None,
        orchestrator_override: Any | None = None,
    ) -> None:
        self._runner = runner
        self._repo = repo
        self._job_id = job_id
        self._user_id = user_id
        self._project_id = project_id
        self._room_id = room_id
        self._attempt_count = attempt_count
        self._lease_token = lease_token
        self._lease_ttl_seconds = lease_ttl_seconds
        self._cancel_requested = initial_cancel_requested
        self._last_reported_progress: int | None = None
        self._settings = settings
        self._orchestrator_override = orchestrator_override

    @property
    def job_id(self) -> UUID:
        return self._job_id

    @property
    def user_id(self) -> UUID:
        return self._user_id

    @property
    def project_id(self) -> UUID | None:
        return self._project_id

    @property
    def room_id(self) -> UUID | None:
        return self._room_id

    @property
    def attempt_count(self) -> int:
        return self._attempt_count

    def report_progress(self, percent: int) -> None:
        clamped = max(0, min(100, int(percent)))
        if self._last_reported_progress is not None and clamped <= self._last_reported_progress:
            return
        outcome, cancel_flag = self._runner.run(
            self._repo.update_progress(
                job_id=self._job_id,
                lease_token=self._lease_token,
                progress=clamped,
                extend_lease_seconds=self._lease_ttl_seconds,
            )
        )
        self._last_reported_progress = clamped
        if cancel_flag:
            self._cancel_requested = True
        if outcome == "stale_lease":
            raise PermanentTaskError(
                code="stale_worker_lease",
                message="Worker lease is no longer active.",
            )

    def is_cancellation_requested(self) -> bool:
        return self._cancel_requested

    @property
    def lease_token(self) -> UUID:
        return self._lease_token

    @property
    def settings(self) -> Settings | None:
        return self._settings

    @property
    def orchestrator_override(self) -> Any | None:
        return self._orchestrator_override

    def run_coroutine(self, coro: Any) -> Any:
        return self._runner.run(coro)


def run_job_attempt(
    job_id_str: str,
    *,
    settings: Settings | None = None,
    repository: BackgroundJobRepository | None = None,
    orchestrator_override: Any | None = None,
) -> dict[str, Any]:
    """Executes one lease-fenced attempt of an approved background job."""
    resolved_settings = settings or get_settings()
    if not logging.getLogger("ruumivo.api").handlers:
        configure_logging(
            level=resolved_settings.numeric_log_level,
            app_env=resolved_settings.app_env,
        )

    try:
        job_id = UUID(str(job_id_str))
    except ValueError as exc:
        _logger.error("Worker received malformed job UUID")
        raise PermanentTaskError(code="invalid_job_id", message="Invalid job identifier.") from exc

    http_client = None
    repo = repository
    with asyncio.Runner() as runner:
        if repo is None:
            http_client = create_supabase_http_client(resolved_settings)
            repo = BackgroundJobRepository(
                settings=resolved_settings,
                http_client=http_client,
            )
        try:
            claim = runner.run(
                repo.claim_attempt(
                    job_id=job_id,
                    lease_seconds=resolved_settings.job_lease_ttl_seconds,
                )
            )
            outcome = str(claim.get("outcome") or "not_found")
            if outcome != "claimed":
                _logger.info(
                    "Worker skipped duplicate or ineligible delivery (job_id=%s, outcome=%s)",
                    job_id,
                    outcome,
                )
                return {"job_id": str(job_id), "outcome": outcome}

            job_dict = claim.get("job") or {}
            payload = claim.get("payload") or {}
            lease_token = UUID(str(claim["lease_token"]))
            job_type = str(job_dict["job_type"])
            attempt_count = int(job_dict["attempt_count"])
            max_retries = int(job_dict["max_retries"])
            user_id = UUID(str(job_dict["user_id"]))
            project_id = UUID(str(job_dict["project_id"])) if job_dict.get("project_id") else None
            room_id = UUID(str(job_dict["room_id"])) if job_dict.get("room_id") else None

            _logger.info(
                "Job execution started (job_id=%s, job_type=%s, attempt=%d)",
                job_id,
                job_type,
                attempt_count,
            )

            try:
                spec = resolve_registered_task(job_type, settings=resolved_settings)
            except UnsupportedJobTypeError as exc:
                runner.run(
                    repo.fail_or_retry(
                        job_id=job_id,
                        lease_token=lease_token,
                        retryable=False,
                        error_code="unsupported_job_type",
                        next_retry_at=None,
                    )
                )
                _logger.error(
                    "Job execution failed permanently (job_id=%s, code=unsupported_job_type)",
                    job_id,
                )
                return {"job_id": str(job_id), "outcome": "failed", "error_code": exc.code}

            ctx = _WorkerExecutionContext(
                runner=runner,
                repo=repo,
                job_id=job_id,
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                attempt_count=attempt_count,
                lease_token=lease_token,
                lease_ttl_seconds=resolved_settings.job_lease_ttl_seconds,
                initial_cancel_requested=bool(job_dict.get("cancel_requested", False)),
                settings=resolved_settings,
                orchestrator_override=orchestrator_override,
            )

            try:
                result_summary = spec.handler(payload if isinstance(payload, dict) else {}, ctx)
                if ctx.is_cancellation_requested():
                    raise TaskCancelledError()
                complete_outcome = runner.run(
                    repo.complete_attempt(
                        job_id=job_id,
                        lease_token=lease_token,
                        result_summary=result_summary,
                    )
                )
                if complete_outcome == "stale_lease":
                    _logger.warning(
                        "Worker rejected completion due to stale lease (job_id=%s, attempt=%d)",
                        job_id,
                        attempt_count,
                    )
                    return {"job_id": str(job_id), "outcome": "stale_lease"}

                _logger.info(
                    "Job execution completed (job_id=%s, job_type=%s, attempt=%d)",
                    job_id,
                    job_type,
                    attempt_count,
                )
                return {"job_id": str(job_id), "outcome": "succeeded"}

            except TaskCancelledError:
                ack_outcome = runner.run(
                    repo.acknowledge_cancelled(job_id=job_id, lease_token=lease_token)
                )
                _logger.info(
                    "Job cancellation confirmed (job_id=%s, outcome=%s)",
                    job_id,
                    ack_outcome,
                )
                return {"job_id": str(job_id), "outcome": ack_outcome}

            except RetryableTaskError as exc:
                delay_secs = compute_retry_schedule(
                    max_retries=max(1, max_retries),
                    base_seconds=resolved_settings.job_retry_backoff_base_seconds,
                )[min(attempt_count - 1, max(0, max_retries - 1))]
                next_retry_at = datetime.now(tz=UTC) + timedelta(seconds=delay_secs)
                fail_outcome, _ = runner.run(
                    repo.fail_or_retry(
                        job_id=job_id,
                        lease_token=lease_token,
                        retryable=spec.auto_retry_allowed,
                        error_code=exc.code,
                        next_retry_at=next_retry_at,
                    )
                )
                if fail_outcome == "retrying":
                    _logger.warning(
                        "Job retry scheduled (job_id=%s, attempt=%d, error_code=%s)",
                        job_id,
                        attempt_count,
                        exc.code,
                    )
                    # Raise to inform RQ Retry mechanism only when durable DB scheduled retry.
                    raise
                _logger.error(
                    "Job execution failed permanently (job_id=%s, attempt=%d, error_code=%s, outcome=%s)",
                    job_id,
                    attempt_count,
                    exc.code,
                    fail_outcome,
                )
                return {"job_id": str(job_id), "outcome": fail_outcome, "error_code": exc.code}

            except BaseTimeoutException:
                runner.run(
                    repo.fail_or_retry(
                        job_id=job_id,
                        lease_token=lease_token,
                        retryable=False,
                        error_code="job_execution_timeout",
                        next_retry_at=None,
                    )
                )
                _logger.error(
                    "Job execution timed out safely (job_id=%s, attempt=%d)",
                    job_id,
                    attempt_count,
                )
                raise

            except PermanentTaskError as exc:
                if exc.code == "stale_worker_lease":
                    _logger.warning(
                        "Worker stopped mid-execution on stale lease (job_id=%s, attempt=%d)",
                        job_id,
                        attempt_count,
                    )
                    return {"job_id": str(job_id), "outcome": "stale_lease"}
                runner.run(
                    repo.fail_or_retry(
                        job_id=job_id,
                        lease_token=lease_token,
                        retryable=False,
                        error_code=exc.code,
                        next_retry_at=None,
                    )
                )
                _logger.error(
                    "Job execution failed permanently (job_id=%s, attempt=%d, error_code=%s)",
                    job_id,
                    attempt_count,
                    exc.code,
                )
                return {"job_id": str(job_id), "outcome": "failed", "error_code": exc.code}

            except Exception as exc:
                runner.run(
                    repo.fail_or_retry(
                        job_id=job_id,
                        lease_token=lease_token,
                        retryable=False,
                        error_code="unexpected_worker_error",
                        next_retry_at=None,
                    )
                )
                _logger.error(
                    "Job execution crashed cleanly (job_id=%s, attempt=%d, error_type=%s)",
                    job_id,
                    attempt_count,
                    type(exc).__name__,
                )
                return {"job_id": str(job_id), "outcome": "failed", "error_code": "unexpected_worker_error"}
        finally:
            if http_client is not None:
                runner.run(http_client.aclose())


def execute_background_job(job_id_str: str) -> dict[str, Any]:
    """RQ worker callable wrapper receiving strictly the durable job UUID string."""
    return run_job_attempt(job_id_str)


def recover_and_requeue_jobs(
    *,
    settings: Settings,
    repository: BackgroundJobRepository | None = None,
    dispatcher: RedisJobDispatcher | None = None,
) -> dict[str, list[UUID]]:
    """Reconciles expired running leases and orphaned pending_enqueue records with RQ."""
    http_client = None
    repo = repository
    with asyncio.Runner() as runner:
        if repo is None:
            http_client = create_supabase_http_client(settings)
            repo = BackgroundJobRepository(settings=settings, http_client=http_client)
        try:
            recovered = runner.run(repo.recover_stale_jobs())
            disp = dispatcher or RedisJobDispatcher(settings=settings)
            for jid in recovered.get("requeue_ids", []):
                disp.enqueue_job(job_id=jid, max_retries=settings.job_max_retries)
                runner.run(repo.mark_dispatched(job_id=jid))
            _logger.info(
                "Job reconciliation performed (requeued=%d, failed=%d, cancelled=%d)",
                len(recovered.get("requeue_ids", [])),
                len(recovered.get("failed_ids", [])),
                len(recovered.get("cancelled_ids", [])),
            )
            return recovered
        finally:
            if http_client is not None:
                runner.run(http_client.aclose())


def main(argv: list[str] | None = None) -> int:
    """CLI entry point starting an independent RQ worker on the environment queue."""
    parser = argparse.ArgumentParser(description="Ruumivo background job worker")
    parser.add_argument("--burst", action="store_true", help="Process queued jobs and exit cleanly.")
    parser.add_argument(
        "--with-scheduler",
        action="store_true",
        default=True,
        help="Enable RQ scheduler for retry backoff intervals.",
    )
    parser.add_argument(
        "--recover-only",
        action="store_true",
        help="Reconcile stale DB leases / outbox entries and exit.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(level=settings.numeric_log_level, app_env=settings.app_env)
    safe_redis = redact_redis_url(settings.redis_url)

    try:
        conn = create_sync_redis_client(settings)
        if not conn.ping():
            raise RuntimeError("Redis ping returned False")
    except Exception as exc:
        _logger.error(
            "Redis connectivity failure on worker startup (target=%s, error=%s)",
            safe_redis or "unconfigured",
            type(exc).__name__,
        )
        return 1

    if args.recover_only:
        if settings.is_storage_admin_configured:
            recover_and_requeue_jobs(settings=settings)
        else:
            _logger.warning("Skipping DB lease reconciliation: Supabase admin config absent.")
        return 0

    if settings.is_storage_admin_configured:
        try:
            recover_and_requeue_jobs(settings=settings)
        except Exception as exc:
            _logger.warning(
                "Startup reconciliation skipped safely (error=%s)",
                type(exc).__name__,
            )

    queue = create_rq_queue(conn, settings)
    worker = Worker(
        queues=[queue],
        connection=conn,
        default_result_ttl=settings.job_result_ttl_seconds,
        serializer=JSONSerializer,
        log_job_description=False,
    )

    _logger.info(
        "Worker started (env=%s, queue=%s, redis=%s, burst=%s)",
        settings.app_env,
        settings.resolved_job_queue_name,
        safe_redis,
        args.burst,
    )
    try:
        worker.work(
            burst=args.burst,
            with_scheduler=args.with_scheduler,
            logging_level="WARNING",
        )
    except SystemExit:
        pass
    finally:
        _logger.info(
            "Worker stopped (env=%s, queue=%s)",
            settings.app_env,
            settings.resolved_job_queue_name,
        )
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
