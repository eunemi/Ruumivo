"""Tests background job state transitions, lease fencing, progress validation, and cancellation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import uuid

import unittest

from app.core.config import get_settings
from app.core.errors import JobStateConflictError
from app.core.security import SupabaseJwtVerifier
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.jobs.lifecycle import (
    JOB_STATUSES,
    PERMITTED_JOB_TRANSITIONS,
    TERMINAL_JOB_STATUSES,
    validate_job_transition,
    validate_progress,
)
from app.main import create_application
from app.repositories.jobs import BackgroundJobRepository
from tests.asgi_helpers import invoke_asgi
from tests.job_fixtures import FakeJobDispatcher, MockJobsSupabaseBackend
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.storage_fixtures import TEST_SECRET_KEY


class JobLifecycleValidationTests(unittest.TestCase):
    def test_state_transition_matrix_and_terminal_immutability(self) -> None:
        for source in JOB_STATUSES:
            for target in JOB_STATUSES:
                if target in PERMITTED_JOB_TRANSITIONS[source]:
                    validate_job_transition(source, target)
                else:
                    with self.assertRaises(JobStateConflictError):
                        validate_job_transition(source, target)

        for terminal in TERMINAL_JOB_STATUSES:
            for target in JOB_STATUSES:
                with self.assertRaises(JobStateConflictError):
                    validate_job_transition(terminal, target)

    def test_progress_boundaries(self) -> None:
        self.assertIsNone(validate_progress(None))
        self.assertEqual(validate_progress(0), 0)
        self.assertEqual(validate_progress(50), 50)
        self.assertEqual(validate_progress(100), 100)
        for bad in (-1, 101, True, False, "50"):
            with self.assertRaises(ValueError):
                validate_progress(bad)  # type: ignore[arg-type]


class JobLeaseFencingAndCancelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("jobs-lifecycle-kid")
        self.backend = MockJobsSupabaseBackend(self.keypair)
        self.user_id = USER_A_ID
        self.token = self.keypair.issue_token(sub=self.user_id)
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="redis://127.0.0.1:6379/0",
        )
        self.http_client = make_jwks_async_client(self.backend.handle_request)
        self.user_client = await create_user_supabase_client(
            self.settings, access_token=self.token, http_client=self.http_client
        )
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.repo = BackgroundJobRepository(
            settings=self.settings,
            user_client=self.user_client,
            admin_client=self.admin_client,
        )

    async def asyncTearDown(self) -> None:
        await self.http_client.aclose()

    async def test_stale_lease_token_cannot_update_or_overwrite_terminal_job(self) -> None:
        row = self.backend.seed_job(user_id=self.user_id, status="queued")
        job_id = uuid.UUID(row["id"])

        claim1 = await self.repo.claim_attempt(job_id=job_id, lease_seconds=60)
        self.assertEqual(claim1["outcome"], "claimed")
        lease1 = uuid.UUID(claim1["lease_token"])

        self.backend.force_expire_lease(row["id"], seconds_ago=120)
        claim2 = await self.repo.claim_attempt(job_id=job_id, lease_seconds=60)
        self.assertEqual(claim2["outcome"], "claimed")
        lease2 = uuid.UUID(claim2["lease_token"])
        self.assertNotEqual(lease1, lease2)

        outcome_prog, _ = await self.repo.update_progress(
            job_id=job_id, lease_token=lease1, progress=90, extend_lease_seconds=60
        )
        self.assertEqual(outcome_prog, "stale_lease")
        self.assertEqual(
            await self.repo.complete_attempt(job_id=job_id, lease_token=lease1, result_summary={}),
            "stale_lease",
        )
        fail_outcome, _ = await self.repo.fail_or_retry(
            job_id=job_id,
            lease_token=lease1,
            retryable=False,
            error_code="late_failure",
            next_retry_at=None,
        )
        self.assertEqual(fail_outcome, "stale_lease")

        self.assertEqual(
            await self.repo.complete_attempt(
                job_id=job_id, lease_token=lease2, result_summary={"ok": True}
            ),
            "succeeded",
        )
        late_fail, _ = await self.repo.fail_or_retry(
            job_id=job_id,
            lease_token=lease2,
            retryable=False,
            error_code="late_failure",
            next_retry_at=None,
        )
        self.assertEqual(late_fail, "stale_lease")
        self.assertEqual(self.backend.background_jobs[row["id"]]["status"], "succeeded")

    async def test_cancel_endpoints_for_queued_retrying_running_and_terminal_jobs(self) -> None:
        queued = self.backend.seed_job(user_id=self.user_id, status="queued")
        retrying = self.backend.seed_job(user_id=self.user_id, status="retrying", attempt_count=1)
        running = self.backend.seed_job(
            user_id=self.user_id,
            status="running",
            attempt_count=1,
            lease_token=str(uuid.uuid4()),
            lease_expires_at=datetime.now(tz=UTC) + timedelta(minutes=5),
        )
        succeeded = self.backend.seed_job(user_id=self.user_id, status="succeeded", progress=100)

        dispatcher = FakeJobDispatcher(queue_name=self.settings.resolved_job_queue_name)
        dispatcher.active_ids.add(queued["id"])
        dispatcher.active_ids.add(retrying["id"])

        app = create_application(self.settings)
        await app.state.supabase_http_client.aclose()
        app.state.supabase_http_client = self.http_client
        app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.http_client)
        app.state.job_dispatcher = dispatcher
        headers = [("authorization", f"Bearer {self.token}")]

        s_q, _, b_q = await invoke_asgi(app, "POST", f"/api/v1/jobs/{queued['id']}/cancel", headers=headers)
        self.assertEqual(s_q, 200)
        q_json = json.loads(b_q)
        self.assertEqual(q_json["status"], "cancelled")
        self.assertTrue(q_json["cancel_requested"])
        self.assertIsNotNone(q_json["completed_at"])
        self.assertIn(queued["id"], dispatcher.cancelled_ids)

        s_q2, _, b_q2 = await invoke_asgi(app, "POST", f"/api/v1/jobs/{queued['id']}/cancel", headers=headers)
        self.assertEqual(s_q2, 200)
        self.assertEqual(json.loads(b_q2)["status"], "cancelled")

        s_ret, _, b_ret = await invoke_asgi(app, "POST", f"/api/v1/jobs/{retrying['id']}/cancel", headers=headers)
        self.assertEqual(s_ret, 200)
        self.assertEqual(json.loads(b_ret)["status"], "cancelled")

        s_run, _, b_run = await invoke_asgi(app, "POST", f"/api/v1/jobs/{running['id']}/cancel", headers=headers)
        self.assertEqual(s_run, 200)
        run_json = json.loads(b_run)
        self.assertEqual(run_json["status"], "running")
        self.assertTrue(run_json["cancel_requested"])
        self.assertIsNone(run_json["completed_at"])

        s_term, _, b_term = await invoke_asgi(app, "POST", f"/api/v1/jobs/{succeeded['id']}/cancel", headers=headers)
        self.assertEqual(s_term, 409)
        self.assertEqual(json.loads(b_term)["error"]["code"], "job_state_conflict")
