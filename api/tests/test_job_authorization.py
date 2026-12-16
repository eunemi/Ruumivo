"""Tests job authorization, RLS enforcement, non-enumeration, privacy, and OpenAPI schema."""

from __future__ import annotations

import json
import logging
import uuid

import unittest

from app.core.config import get_settings
from app.core.security import SupabaseJwtVerifier
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.main import create_application
from app.repositories.jobs import BackgroundJobRepository
from app.services.jobs import BackgroundJobService
from tests.asgi_helpers import invoke_asgi
from tests.job_fixtures import FakeJobDispatcher, MockJobsSupabaseBackend
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.storage_fixtures import TEST_SECRET_KEY


class JobAuthorizationAndPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("jobs-auth-kid")
        self.backend = MockJobsSupabaseBackend(self.keypair)
        self.user_a = USER_A_ID
        self.user_b = USER_B_ID
        self.token_a = self.keypair.issue_token(sub=self.user_a)
        self.token_b = self.keypair.issue_token(sub=self.user_b)
        self.job_a = self.backend.seed_job(
            user_id=self.user_a,
            status="queued",
            payload={"message": "private-room-note-should-not-leak"},
        )
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="redis://default:SuperRedisSecret99!@127.0.0.1:6379/0",
        )
        self.http_client = make_jwks_async_client(self.backend.handle_request)

    async def asyncTearDown(self) -> None:
        await self.http_client.aclose()

    async def test_anonymous_cross_user_and_validation_access_controls(self) -> None:
        app = create_application(self.settings)
        await app.state.supabase_http_client.aclose()
        app.state.supabase_http_client = self.http_client
        app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.http_client)
        app.state.job_dispatcher = FakeJobDispatcher(
            queue_name=self.settings.resolved_job_queue_name
        )

        s_anon_get, _, _ = await invoke_asgi(app, "GET", f"/api/v1/jobs/{self.job_a['id']}")
        self.assertEqual(s_anon_get, 401)
        s_anon_post, _, _ = await invoke_asgi(app, "POST", f"/api/v1/jobs/{self.job_a['id']}/cancel")
        self.assertEqual(s_anon_post, 401)

        s_bad_uuid, _, _ = await invoke_asgi(
            app,
            "GET",
            "/api/v1/jobs/not-a-uuid",
            headers=[("authorization", f"Bearer {self.token_a}")],
        )
        self.assertEqual(s_bad_uuid, 422)

        s_b_read, _, b_b_read = await invoke_asgi(
            app,
            "GET",
            f"/api/v1/jobs/{self.job_a['id']}",
            headers=[("authorization", f"Bearer {self.token_b}")],
        )
        self.assertEqual(s_b_read, 404)
        self.assertEqual(json.loads(b_b_read)["error"]["code"], "job_not_found")

        s_b_cancel, _, b_b_cancel = await invoke_asgi(
            app,
            "POST",
            f"/api/v1/jobs/{self.job_a['id']}/cancel",
            headers=[("authorization", f"Bearer {self.token_b}")],
        )
        self.assertEqual(s_b_cancel, 404)
        self.assertEqual(json.loads(b_b_cancel)["error"]["code"], "job_not_found")

        s_a_read, h_a_read, b_a_read = await invoke_asgi(
            app,
            "GET",
            f"/api/v1/jobs/{self.job_a['id']}",
            headers=[("authorization", f"Bearer {self.token_a}")],
        )
        self.assertEqual(s_a_read, 200)
        self.assertEqual(h_a_read.get("cache-control"), "private, no-store")
        body = json.loads(b_a_read)
        self.assertEqual(body["id"], self.job_a["id"])
        self.assertNotIn("payload", body)
        self.assertNotIn("lease_token", body)
        self.assertNotIn("SuperRedisSecret99!", b_a_read.decode("utf-8"))

    async def test_rls_blocks_direct_client_writes_and_anon_rpc_calls(self) -> None:
        resp_post = await self.http_client.post(
            f"{TEST_SUPABASE_URL}/rest/v1/background_jobs",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_a}",
            },
            json={"user_id": self.user_a, "job_type": "diagnostic_echo"},
        )
        self.assertEqual(resp_post.status_code, 403)

        resp_patch = await self.http_client.patch(
            f"{TEST_SUPABASE_URL}/rest/v1/background_jobs?id=eq.{self.job_a['id']}",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_a}",
            },
            json={"status": "succeeded"},
        )
        self.assertEqual(resp_patch.status_code, 403)

        resp_rpc = await self.http_client.post(
            f"{TEST_SUPABASE_URL}/rest/v1/rpc/claim_background_job_attempt",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_a}",
            },
            json={"p_job_id": self.job_a["id"]},
        )
        self.assertEqual(resp_rpc.status_code, 403)

    async def test_logs_never_leak_secrets_tokens_or_redis_passwords(self) -> None:
        admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        user_client = await create_user_supabase_client(
            self.settings, access_token=self.token_a, http_client=self.http_client
        )
        dispatcher = FakeJobDispatcher(queue_name=self.settings.resolved_job_queue_name)
        service = BackgroundJobService(
            settings=self.settings,
            job_repository=BackgroundJobRepository(
                settings=self.settings, user_client=user_client, admin_client=admin_client
            ),
            dispatcher=dispatcher,  # type: ignore[arg-type]
        )

        with self.assertLogs("ruumivo.api", level=logging.INFO) as captured:
            await service.submit_job(
                user_id=uuid.UUID(self.user_a),
                job_type="diagnostic_echo",
                payload={"message": "audit-log-check"},
            )
            dispatcher.fail_ping = True
            with self.assertRaises(Exception):
                await service.submit_job(
                    user_id=uuid.UUID(self.user_a),
                    job_type="diagnostic_echo",
                    payload={"message": "ping-fail"},
                )

        joined = "\n".join(captured.output)
        self.assertNotIn("SuperRedisSecret99!", joined)
        self.assertNotIn(self.token_a, joined)
        self.assertNotIn(TEST_SECRET_KEY, joined)

    def test_openapi_documents_readiness_and_job_endpoints(self) -> None:
        app = create_application(self.settings)
        schema = app.openapi()
        paths = schema["paths"]
        self.assertIn("/api/v1/health", paths)
        self.assertIn("/api/v1/health/ready", paths)
        self.assertIn("/api/v1/jobs/{job_id}", paths)
        self.assertIn("/api/v1/jobs/{job_id}/cancel", paths)
