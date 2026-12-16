"""Tests stale lease reclamation, outbox crash recovery, duplicate delivery, and Redis retry recovery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import uuid

import unittest

from app.core.config import get_settings
from app.core.errors import QueueServiceUnavailableError
from app.integrations.supabase import create_storage_admin_supabase_client
from app.jobs.worker import recover_and_requeue_jobs, run_job_attempt
from app.repositories.jobs import BackgroundJobRepository
from tests.job_fixtures import FakeJobDispatcher, MockJobsSupabaseBackend
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.storage_fixtures import TEST_SECRET_KEY


class JobRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("jobs-recovery-kid")
        self.backend = MockJobsSupabaseBackend(self.keypair)
        self.user_id = USER_A_ID
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="redis://127.0.0.1:6379/0",
            job_max_retries=2,
        )
        self.http_client = make_jwks_async_client(self.backend.handle_request)
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.repo = BackgroundJobRepository(
            settings=self.settings,
            admin_client=self.admin_client,
        )
        self.dispatcher = FakeJobDispatcher(queue_name=self.settings.resolved_job_queue_name)

    async def asyncTearDown(self) -> None:
        await self.http_client.aclose()

    def test_recover_reclaims_expired_leases_by_retry_budget_and_cancel_flag(self) -> None:
        requeue_row = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            max_retries=2,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) - timedelta(seconds=60),
        )
        exhausted_row = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=3,
            max_retries=2,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) - timedelta(seconds=60),
        )
        cancelled_row = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            max_retries=2,
            cancel_requested=True,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) - timedelta(seconds=60),
        )
        active_row = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            max_retries=2,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) + timedelta(minutes=5),
        )

        result = recover_and_requeue_jobs(
            settings=self.settings,
            repository=self.repo,
            dispatcher=self.dispatcher,  # type: ignore[arg-type]
        )
        self.assertEqual([str(x) for x in result["requeue_ids"]], [requeue_row["id"]])
        self.assertEqual([str(x) for x in result["failed_ids"]], [exhausted_row["id"]])
        self.assertEqual([str(x) for x in result["cancelled_ids"]], [cancelled_row["id"]])

        self.assertEqual(self.backend.background_jobs[requeue_row["id"]]["status"], "retrying")
        self.assertEqual(
            self.backend.background_jobs[requeue_row["id"]]["error_code"],
            "worker_lease_expired",
        )
        self.assertEqual(self.backend.background_jobs[exhausted_row["id"]]["status"], "failed")
        self.assertEqual(self.backend.background_jobs[cancelled_row["id"]]["status"], "cancelled")
        self.assertEqual(self.backend.background_jobs[active_row["id"]]["status"], "running")
        self.assertEqual(len(self.dispatcher.enqueued), 1)
        self.assertEqual(self.dispatcher.enqueued[0]["args"], (requeue_row["id"],))

    def test_recover_reconciles_orphaned_pending_enqueue_outbox_after_grace_window(self) -> None:
        orphan = self.backend.seed_job(
            user_id=self.user_id,
            status="queued",
            enqueue_state="pending_enqueue",
            attempt_count=0,
        )
        self.backend.age_created_at(orphan["id"], seconds_ago=120)

        fresh = self.backend.seed_job(
            user_id=self.user_id,
            status="queued",
            enqueue_state="pending_enqueue",
            attempt_count=0,
        )

        result = recover_and_requeue_jobs(
            settings=self.settings,
            repository=self.repo,
            dispatcher=self.dispatcher,  # type: ignore[arg-type]
        )
        self.assertEqual([str(x) for x in result["requeue_ids"]], [orphan["id"]])
        self.assertEqual(self.backend.background_jobs[orphan["id"]]["enqueue_state"], "enqueued")
        self.assertEqual(self.backend.background_jobs[fresh["id"]]["enqueue_state"], "pending_enqueue")

    def test_duplicate_redis_delivery_skipped_without_double_execution(self) -> None:
        running = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) + timedelta(minutes=5),
        )
        succeeded = self.backend.seed_job(
            user_id=self.user_id,
            status="succeeded",
            attempt_count=1,
            progress=100,
        )

        out_running = run_job_attempt(running["id"], settings=self.settings, repository=self.repo)
        out_succeeded = run_job_attempt(succeeded["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(out_running["outcome"], "skipped_already_running")
        self.assertEqual(out_succeeded["outcome"], "skipped_terminal")

    def test_redis_recovery_handles_temporary_broker_outage_then_succeeds(self) -> None:
        requeue_row = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            max_retries=2,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) - timedelta(seconds=60),
        )
        self.dispatcher.fail_enqueue = True
        with self.assertRaises(QueueServiceUnavailableError):
            recover_and_requeue_jobs(
                settings=self.settings,
                repository=self.repo,
                dispatcher=self.dispatcher,  # type: ignore[arg-type]
            )
        self.assertEqual(self.backend.background_jobs[requeue_row["id"]]["status"], "retrying")
        self.dispatcher.fail_enqueue = False
        self.dispatcher.enqueue_job(job_id=uuid.UUID(requeue_row["id"]), max_retries=2)
        self.assertIn(requeue_row["id"], self.dispatcher.active_ids)
