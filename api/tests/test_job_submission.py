"""Tests Redis config validation, readiness endpoints, job submission, outbox, and idempotency."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch
import uuid

from pydantic import ValidationError
import unittest

from app.core.config import get_settings, redact_redis_url
from app.core.errors import (
    IdempotencyConflictError,
    InvalidJobPayloadError,
    JobQueueLimitError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    QueueServiceUnavailableError,
    RoomNotFoundError,
    UnsupportedJobTypeError,
)
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.jobs.lifecycle import sanitize_and_fingerprint_payload
from app.main import create_application
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.services.jobs import BackgroundJobService
from tests.asgi_helpers import invoke_asgi
from tests.job_fixtures import FakeAsyncRedis, FakeJobDispatcher, MockJobsSupabaseBackend
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.storage_fixtures import TEST_SECRET_KEY


class JobConfigAndHealthTests(unittest.TestCase):
    def test_redis_url_validation_and_redaction(self) -> None:
        self.assertEqual(
            redact_redis_url("redis://default:SuperSecretPass99@redis.example.com:6379/2"),
            "redis://redis.example.com:6379/2",
        )
        dev = get_settings(
            env_file=None,
            app_env="development",
            redis_url="redis://:localpass@127.0.0.1:6379/0",
        )
        self.assertTrue(dev.is_redis_configured)
        self.assertEqual(dev.resolved_job_queue_name, "development-ruumivo-default")
        self.assertNotIn("localpass", repr(dev))
        self.assertNotIn("localpass", str(dev.safe_summary()))

        # Invalid Redis DB index and scheme rejected across all environments
        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="development",
                redis_url="redis://127.0.0.1:6379/99",
            )

        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="development",
                redis_url="http://127.0.0.1:6379/0",
            )

        # Production rejects plain redis://, loopback Redis hosts, and enable_diagnostic_jobs=True
        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="production",
                cors_allowed_origins=("https://app.ruumivo.example",),
                redis_url="redis://redis.ruumivo.example:6379/0",
            )

        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="production",
                cors_allowed_origins=("https://app.ruumivo.example",),
                redis_url="rediss://127.0.0.1:6380/0",
            )

        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="production",
                cors_allowed_origins=("https://app.ruumivo.example",),
                redis_url="rediss://:ProdSecret!@redis.ruumivo.example:6380/0",
                enable_diagnostic_jobs=True,
            )

        prod = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
            redis_url="rediss://:ProdSecret!@redis.ruumivo.example:6380/0",
        )
        self.assertFalse(prod.enable_diagnostic_jobs)
        self.assertEqual(prod.resolved_job_queue_name, "production-ruumivo-default")
        self.assertNotIn("ProdSecret!", str(prod.safe_summary()))

    def test_lease_ttl_must_exceed_job_timeout(self) -> None:
        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="testing",
                job_default_timeout_seconds=300,
                job_lease_ttl_seconds=300,
            )

    def test_liveness_stays_ok_while_readiness_reflects_dependencies(self) -> None:
        keypair = EphemeralEcKeypair("jobs-health-kid")
        backend = MockJobsSupabaseBackend(keypair)
        settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="redis://127.0.0.1:6379/0",
        )
        app = create_application(settings)

        async def _check() -> None:
            mock_http = make_jwks_async_client(backend.handle_request)
            await app.state.supabase_http_client.aclose()
            if app.state.redis_client is not None:
                await app.state.redis_client.aclose(close_connection_pool=True)
            app.state.supabase_http_client = mock_http
            try:
                backend.force_db_unavailable = True
                app.state.redis_client = FakeAsyncRedis(fail_ping=True)

                live_status, _, live_body = await invoke_asgi(app, "GET", "/api/v1/health")
                self.assertEqual(live_status, 200)
                self.assertEqual(json.loads(live_body)["status"], "ok")

                deg_status, deg_headers, deg_body = await invoke_asgi(
                    app, "GET", "/api/v1/health/ready"
                )
                self.assertEqual(deg_status, 503)
                self.assertEqual(
                    json.loads(deg_body),
                    {
                        "status": "degraded",
                        "process": "ok",
                        "database": "unavailable",
                        "redis": "unavailable",
                        "worker_active": False,
                    },
                )
                self.assertEqual(deg_headers.get("cache-control"), "private, no-store")

                backend.force_db_unavailable = False
                app.state.redis_client = FakeAsyncRedis(
                    ping_ok=True,
                    worker_queues=[settings.resolved_job_queue_name],
                )
                ok_status, _, ok_body = await invoke_asgi(app, "GET", "/api/v1/health/ready")
                self.assertEqual(ok_status, 200)
                self.assertEqual(
                    json.loads(ok_body),
                    {
                        "status": "ready",
                        "process": "ok",
                        "database": "ok",
                        "redis": "ok",
                        "worker_active": True,
                    },
                )
            finally:
                await mock_http.aclose()

        asyncio.run(_check())


class JobSubmissionServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("jobs-submit-kid")
        self.backend = MockJobsSupabaseBackend(self.keypair)
        self.user_id = USER_A_ID
        self.token = self.keypair.issue_token(sub=self.user_id)
        self.project = self.backend.seed_project(
            user_id=self.user_id,
            title="Living Makeover",
            status="active",
        )
        self.room = self.backend.seed_room(
            project_id=self.project["id"],
            name="Lounge",
            room_type="living_room",
        )
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="redis://127.0.0.1:6379/0",
            job_max_pending_per_user=3,
            job_queue_max_depth=10,
            enable_diagnostic_jobs=True,
        )
        self.http_client = make_jwks_async_client(self.backend.handle_request)
        self.user_client = await create_user_supabase_client(
            self.settings, access_token=self.token, http_client=self.http_client
        )
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.dispatcher = FakeJobDispatcher(
            queue_name=self.settings.resolved_job_queue_name,
            max_depth=4,
        )
        self.job_repo = BackgroundJobRepository(
            settings=self.settings,
            user_client=self.user_client,
            admin_client=self.admin_client,
        )
        self.service = BackgroundJobService(
            settings=self.settings,
            job_repository=self.job_repo,
            dispatcher=self.dispatcher,  # type: ignore[arg-type]
            project_repository=ProjectRepository(self.user_client),
            room_repository=RoomRepository(self.user_client),
        )

    async def asyncTearDown(self) -> None:
        await self.http_client.aclose()

    async def test_valid_submission_dispatches_only_job_uuid(self) -> None:
        job, created = await self.service.submit_job(
            user_id=uuid.UUID(self.user_id),
            job_type="diagnostic_echo",
            project_id=uuid.UUID(self.project["id"]),
            room_id=uuid.UUID(self.room["id"]),
            payload={"message": "hello-ruumivo", "iterations": 2},
            idempotency_key="req-001",
        )
        self.assertTrue(created)
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.attempt_count, 0)
        self.assertEqual(len(self.dispatcher.enqueued), 1)
        self.assertEqual(self.dispatcher.enqueued[0]["args"], (str(job.id),))
        stored = self.backend.background_jobs[str(job.id)]
        self.assertEqual(stored["enqueue_state"], "enqueued")

    async def test_unregistered_and_production_blocked_jobs_rejected(self) -> None:
        with self.assertRaises(UnsupportedJobTypeError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="arbitrary_shell_exec",
            )

        prod_settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="rediss://redis.ruumivo.example:6380/0",
        )
        prod_service = BackgroundJobService(
            settings=prod_settings,
            job_repository=self.job_repo,
            dispatcher=self.dispatcher,  # type: ignore[arg-type]
        )
        with self.assertRaises(UnsupportedJobTypeError):
            await prod_service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
            )

    async def test_forbidden_payload_keys_and_oversized_payload_rejected(self) -> None:
        with self.assertRaises(InvalidJobPayloadError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                payload={"message": "ok", "unexpected": "x"},
            )
        with self.assertRaises(InvalidJobPayloadError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                payload={"access_token": "leak"},
            )
        with self.assertRaises(InvalidJobPayloadError):
            sanitize_and_fingerprint_payload(
                job_type="diagnostic_echo",
                project_id=None,
                room_id=None,
                payload={"message": "x" * 300},
                max_bytes=256,
            )

    async def test_ownership_archived_and_room_project_checks(self) -> None:
        archived = self.backend.seed_project(
            user_id=self.user_id, title="Archived", status="archived"
        )
        with self.assertRaises(ProjectStateConflictError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                project_id=uuid.UUID(archived["id"]),
            )
        with self.assertRaises(ProjectNotFoundError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                project_id=uuid.uuid4(),
            )
        with self.assertRaises(RoomNotFoundError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                project_id=uuid.UUID(self.project["id"]),
                room_id=uuid.uuid4(),
            )

    async def test_idempotency_dedup_conflict_and_concurrent_submission(self) -> None:
        uid = uuid.UUID(self.user_id)
        j1, j2 = await asyncio.gather(
            self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": "same"},
                idempotency_key="idem-race",
            ),
            self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": "same"},
                idempotency_key="idem-race",
            ),
        )
        self.assertEqual(j1[0].id, j2[0].id)
        self.assertEqual(sum(1 for flag in (j1[1], j2[1]) if flag), 1)
        self.assertEqual(len(self.dispatcher.enqueued), 1)

        with self.assertRaises(IdempotencyConflictError):
            await self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": "different"},
                idempotency_key="idem-race",
            )

    async def test_pending_quota_and_queue_capacity_limits(self) -> None:
        uid = uuid.UUID(self.user_id)
        for idx in range(3):
            await self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": f"job-{idx}"},
            )
        with self.assertRaises(JobQueueLimitError):
            await self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": "overflow"},
            )

        user2_id = uuid.UUID(USER_B_ID)
        user2_token = self.keypair.issue_token(sub=USER_B_ID)
        user2_client = await create_user_supabase_client(
            self.settings, access_token=user2_token, http_client=self.http_client
        )
        service2 = BackgroundJobService(
            settings=self.settings,
            job_repository=BackgroundJobRepository(
                settings=self.settings, user_client=user2_client, admin_client=self.admin_client
            ),
            dispatcher=self.dispatcher,  # type: ignore[arg-type]
        )
        await service2.submit_job(user_id=user2_id, job_type="diagnostic_echo")
        with self.assertRaises(JobQueueLimitError):
            await service2.submit_job(user_id=user2_id, job_type="diagnostic_echo")

    async def test_outbox_marks_dispatch_failed_when_redis_enqueue_fails(self) -> None:
        self.dispatcher.fail_enqueue = True
        with self.assertRaises(QueueServiceUnavailableError):
            await self.service.submit_job(
                user_id=uuid.UUID(self.user_id),
                job_type="diagnostic_echo",
                payload={"message": "redis-crash"},
            )
        self.assertEqual(len(self.backend.background_jobs), 1)
        row = next(iter(self.backend.background_jobs.values()))
        self.assertEqual(row["enqueue_state"], "dispatch_failed")
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error_code"], "queue_dispatch_failed")

    async def test_outbox_crash_leaving_pending_enqueue_remains_retryable_by_idempotency(self) -> None:
        uid = uuid.UUID(self.user_id)
        with patch.object(self.job_repo, "mark_dispatched", side_effect=RuntimeError("db blip")):
            first, first_created = await self.service.submit_job(
                user_id=uid,
                job_type="diagnostic_echo",
                payload={"message": "blip"},
                idempotency_key="outbox-blip",
            )
        self.assertTrue(first_created)
        row = self.backend.background_jobs[str(first.id)]
        self.assertEqual(row["enqueue_state"], "pending_enqueue")
        replayed, created = await self.service.submit_job(
            user_id=uid,
            job_type="diagnostic_echo",
            payload={"message": "blip"},
            idempotency_key="outbox-blip",
        )
        self.assertFalse(created)
        self.assertEqual(replayed.id, first.id)
        self.assertEqual(row["enqueue_state"], "enqueued")
