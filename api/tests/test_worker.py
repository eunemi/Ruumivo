"""Tests worker retries, permanent/timeout failures, JSONSerializer safety, and live Redis/RQ execution."""

from __future__ import annotations

import asyncio
import json
import os
import select
import signal
import subprocess
import sys
import time
import unittest
from unittest.mock import MagicMock, patch
import uuid
import zlib

import redis as sync_redis
from rq import SimpleWorker
from rq.serializers import JSONSerializer
from rq.timeouts import BaseTimeoutException

from app.core.config import get_settings
from app.integrations.redis import (
    check_async_redis_readiness,
    create_async_redis_client,
    create_rq_queue,
)
from app.integrations.supabase import create_storage_admin_supabase_client
from app.jobs import worker as worker_module
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.lifecycle import RetryableTaskError
from app.jobs.worker import run_job_attempt
from app.main import create_application
from app.repositories.jobs import BackgroundJobRepository
from tests.asgi_helpers import invoke_asgi
from tests.job_fixtures import (
    EphemeralLocalRedis,
    LocalSupabaseHttpBridge,
    MockJobsSupabaseBackend,
)
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.storage_fixtures import TEST_SECRET_KEY


class WorkerAttemptUnitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("jobs-worker-kid")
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
            job_retry_backoff_base_seconds=0.5,
            enable_diagnostic_jobs=True,
        )
        self.http_client = make_jwks_async_client(self.backend.handle_request)
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.repo = BackgroundJobRepository(
            settings=self.settings,
            admin_client=self.admin_client,
        )

    async def asyncTearDown(self) -> None:
        await self.http_client.aclose()

    def test_diagnostic_task_runs_and_records_progress(self) -> None:
        row = self.backend.seed_job(
            user_id=self.user_id,
            payload={"message": "unit-echo", "iterations": 3},
        )
        result = run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(result["outcome"], "succeeded")
        stored = self.backend.background_jobs[row["id"]]
        self.assertEqual(stored["status"], "succeeded")
        self.assertEqual(stored["progress"], 100)
        self.assertEqual(stored["attempt_count"], 1)
        self.assertIsNotNone(stored["completed_at"])

    def test_retryable_failure_enforces_retry_limit_then_fails(self) -> None:
        row = self.backend.seed_job(
            user_id=self.user_id,
            max_retries=2,
            payload={"message": "flaky", "iterations": 1, "simulate_transient_failures": 5},
        )
        with self.assertRaises(RetryableTaskError):
            run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(self.backend.background_jobs[row["id"]]["status"], "retrying")
        self.assertEqual(self.backend.background_jobs[row["id"]]["attempt_count"], 1)

        with self.assertRaises(RetryableTaskError):
            run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(self.backend.background_jobs[row["id"]]["status"], "retrying")
        self.assertEqual(self.backend.background_jobs[row["id"]]["attempt_count"], 2)

        final_res = run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(final_res["outcome"], "failed")
        self.assertEqual(self.backend.background_jobs[row["id"]]["status"], "failed")
        self.assertEqual(self.backend.background_jobs[row["id"]]["attempt_count"], 3)

    def test_permanent_failure_does_not_retry(self) -> None:
        row = self.backend.seed_job(
            user_id=self.user_id,
            max_retries=3,
            payload={"message": "perm", "iterations": 1, "simulate_permanent_failure": True},
        )
        result = run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(result["outcome"], "failed")
        self.assertEqual(result["error_code"], "simulated_permanent_failure")
        stored = self.backend.background_jobs[row["id"]]
        self.assertEqual(stored["status"], "failed")
        self.assertEqual(stored["attempt_count"], 1)

    def test_cooperative_cancellation_stops_running_attempt_cleanly(self) -> None:
        row = self.backend.seed_job(
            user_id=self.user_id,
            payload={"message": "cancel-mid-run", "iterations": 5},
        )
        orig_update = self.repo.update_progress

        async def _cancel_on_first_progress(**kwargs: object) -> tuple[str, bool]:
            self.backend.background_jobs[row["id"]]["cancel_requested"] = True
            return await orig_update(**kwargs)  # type: ignore[arg-type]

        self.repo.update_progress = _cancel_on_first_progress  # type: ignore[method-assign]
        res = run_job_attempt(row["id"], settings=self.settings, repository=self.repo)
        self.assertEqual(res["outcome"], "cancelled")
        self.assertEqual(self.backend.background_jobs[row["id"]]["status"], "cancelled")
        self.assertIsNotNone(self.backend.background_jobs[row["id"]]["completed_at"])

    def test_timeout_marks_failed_and_prevents_stale_completion(self) -> None:
        row = self.backend.seed_job(
            user_id=self.user_id,
            payload={"message": "timeout", "iterations": 2},
        )
        fake_spec = MagicMock()
        fake_spec.auto_retry_allowed = False
        fake_spec.handler.side_effect = BaseTimeoutException("exceeded timeout")
        with patch.object(worker_module, "resolve_registered_task", return_value=fake_spec):
            with self.assertRaises(BaseTimeoutException):
                run_job_attempt(row["id"], settings=self.settings, repository=self.repo)

        stored = self.backend.background_jobs[row["id"]]
        self.assertEqual(stored["status"], "failed")
        self.assertEqual(stored["error_code"], "job_execution_timeout")
        self.assertIsNone(stored["lease_token"])

    def test_worker_sigterm_graceful_shutdown_returns_zero(self) -> None:
        with EphemeralLocalRedis() as live_redis:
            env = dict(os.environ)
            env.update(
                {
                    "APP_ENV": "testing",
                    "PYTHONUNBUFFERED": "1",
                    "REDIS_URL": live_redis.url,
                }
            )
            api_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            proc = subprocess.Popen(
                [sys.executable, "-m", "app.jobs.worker"],
                cwd=api_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            try:
                assert proc.stdout is not None
                collected = bytearray()
                deadline = time.monotonic() + 10.0
                started = False
                fd = proc.stdout.fileno()
                while time.monotonic() < deadline:
                    remaining = max(0.0, deadline - time.monotonic())
                    ready, _, _ = select.select([fd], [], [], min(0.2, remaining))
                    if ready:
                        chunk = os.read(fd, 4096)
                        if not chunk:
                            break
                        collected.extend(chunk)
                        if b"Worker started" in collected:
                            started = True
                            break
                    elif proc.poll() is not None:
                        break
                self.assertTrue(
                    started,
                    f"Worker did not log startup before timeout; output={collected.decode('utf-8', errors='replace')!r}",
                )
                # Allow worker.work(...) immediately after the startup log to register SIGTERM.
                time.sleep(0.2)
                proc.send_signal(signal.SIGTERM)
                trailing, _ = proc.communicate(timeout=5)
                if trailing:
                    collected.extend(trailing)
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"Expected graceful exit 0; output={collected.decode('utf-8', errors='replace')!r}",
                )
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)
                if proc.stdout:
                    proc.stdout.close()


class LiveLocalRedisAndWorkerTests(unittest.TestCase):
    def test_rq_uses_strict_json_serializer_without_pickle_or_secrets(self) -> None:
        with EphemeralLocalRedis() as live_redis:
            settings = get_settings(
                env_file=None,
                app_env="testing",
                redis_url=live_redis.url,
                job_queue_name="ruumivo-default",
            )
            client = sync_redis.Redis.from_url(live_redis.url, decode_responses=False)
            try:
                dispatcher = RedisJobDispatcher(settings=settings, sync_redis=client)
                job_id = uuid.uuid4()
                rq_job_id = dispatcher.enqueue_job(job_id=job_id, max_retries=2)

                queue = create_rq_queue(client, settings)
                self.assertIs(queue.serializer, JSONSerializer)

                raw_hash = client.hgetall(f"rq:job:{rq_job_id}")
                raw_data = raw_hash[b"data"]
                # RQ zlib-compresses serialized bytes (0x78 0x9c); decompress then parse strict JSON.
                decompressed = zlib.decompress(raw_data)
                self.assertFalse(decompressed.startswith(b"\x80"))
                decoded_text = decompressed.decode("utf-8")
                parsed_json = json.loads(decoded_text)
                self.assertIsInstance(parsed_json, list)
                self.assertIn(str(job_id), decoded_text)
                self.assertIn("app.jobs.worker.execute_background_job", decoded_text)
                self.assertNotIn("secret", decoded_text.lower())
                self.assertNotIn("token", decoded_text.lower())
            finally:
                client.close()

    def test_live_redis_readiness_and_real_worker_subprocess_execution(self) -> None:
        keypair = EphemeralEcKeypair("jobs-live-redis-kid")
        backend = MockJobsSupabaseBackend(keypair)
        user_id = USER_A_ID
        row_ok = backend.seed_job(
            user_id=user_id,
            payload={"message": "live-worker-success", "iterations": 2},
        )
        row_retry = backend.seed_job(
            user_id=user_id,
            max_retries=2,
            payload={
                "message": "live-worker-retry",
                "iterations": 1,
                "simulate_transient_failures": 1,
            },
        )

        with EphemeralLocalRedis() as live_redis, LocalSupabaseHttpBridge(backend) as bridge:
            settings = get_settings(
                env_file=None,
                app_env="testing",
                supabase_url=bridge.base_url,
                supabase_publishable_key=TEST_PUBLISHABLE_KEY,
                supabase_secret_key=TEST_SECRET_KEY,
                redis_url=live_redis.url,
                job_max_retries=2,
                job_retry_backoff_base_seconds=0.5,
                enable_diagnostic_jobs=True,
            )

            app = create_application(settings)
            mock_http = make_jwks_async_client(backend.handle_request)
            asyncio.run(app.state.supabase_http_client.aclose())
            if app.state.redis_client is not None:
                asyncio.run(app.state.redis_client.aclose(close_connection_pool=True))
            app.state.supabase_http_client = mock_http
            app.state.redis_client = create_async_redis_client(settings)
            try:
                async def _check_ready() -> tuple[int, bytes]:
                    s, _, b = await invoke_asgi(app, "GET", "/api/v1/health/ready")
                    await app.state.redis_client.aclose(close_connection_pool=True)
                    return s, b

                r_status, r_body = asyncio.run(_check_ready())
                self.assertEqual(r_status, 200)
                self.assertEqual(
                    json.loads(r_body),
                    {
                        "status": "ready",
                        "process": "ok",
                        "database": "ok",
                        "redis": "ok",
                        "worker_active": False,
                    },
                )
            finally:
                asyncio.run(mock_http.aclose())

            sync_conn = sync_redis.Redis.from_url(live_redis.url, decode_responses=False)
            try:
                dispatcher = RedisJobDispatcher(settings=settings, sync_redis=sync_conn)
                dispatcher.enqueue_job(job_id=uuid.UUID(row_ok["id"]), max_retries=2)
                dispatcher.enqueue_job(job_id=uuid.UUID(row_retry["id"]), max_retries=2)

                queue = create_rq_queue(sync_conn, settings)
                temp_worker = SimpleWorker(
                    [queue],
                    connection=sync_conn,
                    serializer=JSONSerializer,
                    log_job_description=False,
                )
                temp_worker.register_birth()
                try:
                    async def _check_active() -> tuple[str, bool]:
                        aredis = create_async_redis_client(settings)
                        assert aredis is not None
                        try:
                            return await check_async_redis_readiness(aredis, settings=settings)
                        finally:
                            await aredis.aclose(close_connection_pool=True)

                    status_val, worker_active = asyncio.run(_check_active())
                    self.assertEqual(status_val, "ok")
                    self.assertTrue(worker_active)
                finally:
                    temp_worker.register_death()
            finally:
                sync_conn.close()

            env = dict(os.environ)
            env.update(
                {
                    "APP_ENV": "testing",
                    "SUPABASE_URL": bridge.base_url,
                    "SUPABASE_PUBLISHABLE_KEY": TEST_PUBLISHABLE_KEY,
                    "SUPABASE_SECRET_KEY": TEST_SECRET_KEY,
                    "REDIS_URL": live_redis.url,
                    "JOB_MAX_RETRIES": "2",
                    "JOB_RETRY_BACKOFF_BASE_SECONDS": "0.5",
                    "ENABLE_DIAGNOSTIC_JOBS": "true",
                }
            )
            api_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            proc1 = subprocess.run(
                [sys.executable, "-m", "app.jobs.worker", "--burst"],
                cwd=api_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc1.returncode, 0, msg=proc1.stderr)
            self.assertEqual(backend.background_jobs[row_ok["id"]]["status"], "succeeded")
            self.assertEqual(backend.background_jobs[row_ok["id"]]["progress"], 100)
            self.assertEqual(backend.background_jobs[row_ok["id"]]["attempt_count"], 1)

            self.assertEqual(backend.background_jobs[row_retry["id"]]["status"], "retrying")
            self.assertEqual(backend.background_jobs[row_retry["id"]]["attempt_count"], 1)

            time.sleep(0.8)
            proc2 = subprocess.run(
                [sys.executable, "-m", "app.jobs.worker", "--burst"],
                cwd=api_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, msg=proc2.stderr)
            self.assertEqual(backend.background_jobs[row_retry["id"]]["status"], "succeeded")
            self.assertEqual(backend.background_jobs[row_retry["id"]]["attempt_count"], 2)

            proc_rec = subprocess.run(
                [sys.executable, "-m", "app.jobs.worker", "--recover-only"],
                cwd=api_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc_rec.returncode, 0, msg=proc_rec.stderr)

            # 6. Verify dev diagnostic CLI submits cleanly and blocks production runs
            proc_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "app.jobs.demo_cli",
                    "--user-id",
                    user_id,
                    "--message",
                    "cli-smoke",
                    "--iterations",
                    "1",
                    "--idempotency-key",
                    "cli-smoke-1",
                ],
                cwd=api_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc_cli.returncode, 0, msg=proc_cli.stderr)
            cli_data = json.loads(proc_cli.stdout)
            cli_job_id = cli_data["job"]["id"]
            self.assertTrue(cli_data["created"])

            proc_burst = subprocess.run(
                [sys.executable, "-m", "app.jobs.worker", "--burst"],
                cwd=api_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc_burst.returncode, 0, msg=proc_burst.stderr)
            self.assertEqual(backend.background_jobs[cli_job_id]["status"], "succeeded")

            prod_env = dict(env)
            prod_env.update(
                {
                    "APP_ENV": "production",
                    "CORS_ALLOWED_ORIGINS": '["https://app.ruumivo.example"]',
                    "SUPABASE_URL": "https://example.supabase.co",
                    "REDIS_URL": "rediss://redis.ruumivo.example:6380/0",
                    "ENABLE_DIAGNOSTIC_JOBS": "false",
                }
            )
            proc_prod_cli = subprocess.run(
                [sys.executable, "-m", "app.jobs.demo_cli", "--user-id", user_id],
                cwd=api_dir,
                env=prod_env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc_prod_cli.returncode, 1)
