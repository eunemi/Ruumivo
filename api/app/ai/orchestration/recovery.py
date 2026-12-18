"""Bounded outbox dispatch recovery and DB-Storage consistency coordinator for AI workflows."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from uuid import UUID

from app.ai.orchestration.workflow import AIWorkflowRepository
from app.core.logging import get_logger
from app.jobs.dispatcher import RedisJobDispatcher
from app.repositories.jobs import BackgroundJobRepository
from app.services.design_persistence import DesignPersistenceReconciliationService

_logger = get_logger("ruumivo.api.ai.orchestration.recovery")


@dataclass(frozen=True)
class GenerationRecoveryReport:
    """Summary of bounded queue-outbox and DB-Storage recovery inspection/actions."""

    dry_run: bool
    undispatched_found: int
    requeued_job_ids: tuple[UUID, ...]
    stale_design_pending_count: int
    stale_design_deletion_count: int


class GenerationRecoveryService:
    """Reconciles undispatched `generate_room_design` outbox rows without duplicating billable runs."""

    def __init__(
        self,
        *,
        workflow_repository: AIWorkflowRepository,
        job_repository: BackgroundJobRepository,
        dispatcher: RedisJobDispatcher | None = None,
        design_reconciler: DesignPersistenceReconciliationService | None = None,
    ) -> None:
        self._wf_repo = workflow_repository
        self._job_repo = job_repository
        self._dispatcher = dispatcher
        self._design_reconciler = design_reconciler

    async def recover_undispatched(
        self,
        *,
        dry_run: bool = True,
        older_than_seconds: int = 30,
        limit: int = 50,
    ) -> GenerationRecoveryReport:
        """Finds queued `attempt_count = 0` generation jobs that never reached Redis and dispatches safely."""
        rows = await self._wf_repo.find_undispatched_generation_jobs(
            older_than_seconds=older_than_seconds,
            limit=limit,
        )
        requeued: list[UUID] = []

        if not dry_run and self._dispatcher is not None:
            for item in rows:
                raw_id = item.get("job_id")
                if not raw_id:
                    continue
                job_id = UUID(str(raw_id))
                try:
                    # max_retries=0 strictly preserves non-retry safety for billable AI tasks.
                    await asyncio.to_thread(
                        self._dispatcher.enqueue_job,
                        job_id=job_id,
                        max_retries=0,
                    )
                    await self._job_repo.mark_dispatched(job_id=job_id)
                    requeued.append(job_id)
                except Exception as exc:
                    _logger.warning(
                        "Generation outbox recovery enqueue failed (job_id=%s, err=%s)",
                        job_id,
                        type(exc).__name__,
                    )

        pending_cnt = 0
        deleting_cnt = 0
        if self._design_reconciler is not None:
            design_rep = await self._design_reconciler.reconcile(
                dry_run=dry_run,
                older_than_seconds=max(older_than_seconds, 60),
                limit=limit,
            )
            pending_cnt = design_rep.pending_storage_inspected
            deleting_cnt = design_rep.deletion_pending_inspected

        return GenerationRecoveryReport(
            dry_run=dry_run,
            undispatched_found=len(rows),
            requeued_job_ids=tuple(requeued),
            stale_design_pending_count=pending_cnt,
            stale_design_deletion_count=deleting_cnt,
        )
