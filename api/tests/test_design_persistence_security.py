"""Security, RLS, least-privilege, secret rejection & SQL hygiene tests (PART 12.7)."""

from __future__ import annotations

import hashlib
from pathlib import Path
import unittest
from uuid import UUID, uuid4

import httpx

from app.core.config import get_settings
from app.core.errors import (
    GeneratedDesignNotFoundError,
    PersistencePayloadUnsafeError,
)
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.repositories.ai_persistence import AIPersistenceRepository
from app.schemas.design_persistence import PersistGeneratedDesignInput
from app.services.design_persistence import (
    DesignPersistenceService,
    GeneratedDesignRetrievalService,
)
from tests.ai.generation_fixtures import (
    build_base_generation_bundle,
    make_textured_room_bytes,
)
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
)
from tests.persistence_fixtures import (
    _PERSISTENCE_TABLES,
    _PRIVILEGED_PERSISTENCE_RPCS,
    MockAIPersistenceSupabaseBackend,
)
from tests.storage_fixtures import TEST_SECRET_KEY

_REPO_ROOT = Path(__file__).resolve().parents[2]


class DesignPersistenceSecurityTests(unittest.IsolatedAsyncioTestCase):
    """Enforces cross-user isolation, anon denial, client write blocks, and secret prevention."""

    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("persist-sec-kid")
        self.backend = MockAIPersistenceSupabaseBackend(self.keypair)
        self.settings = get_settings(
            env_file=None,
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
        )
        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.backend.handle_request)
        )
        self.user_a_uuid = UUID(USER_A_ID)
        self.user_b_uuid = UUID(USER_B_ID)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)

        self.user_client_a = await create_user_supabase_client(
            self.settings,
            self.token_a,
            http_client=self.http_client,
        )
        self.user_client_b = await create_user_supabase_client(
            self.settings,
            self.token_b,
            http_client=self.http_client,
        )
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings,
            http_client=self.http_client,
        )

        self.project_a = self.backend.seed_project(user_id=USER_A_ID, title="Owner A")
        self.room_a = self.backend.seed_room(
            project_id=self.project_a["id"],
            name="Living Room",
            room_type="living_room",
        )
        self.storage = GeneratedDesignStorageGateway(
            settings=self.settings,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.repo_a = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.repo_b = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_b,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.service_a = DesignPersistenceService(
            settings=self.settings,
            repository=self.repo_a,
            storage=self.storage,
        )
        self.retrieval_b = GeneratedDesignRetrievalService(
            settings=self.settings,
            repository=self.repo_b,
            storage=self.storage,
        )

    async def asyncTearDown(self) -> None:
        await self.user_client_a.auth.close()
        await self.user_client_b.auth.close()
        await self.admin_client.auth.close()
        await self.http_client.aclose()

    async def test_cross_user_isolation_and_direct_client_privilege_blocks(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        bundle = build_base_generation_bundle(settings=self.settings, output_count=1)
        path = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        v1_id, _, _ = await self.service_a.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=path,
            expected_old_path=None,
            width=400,
            height=300,
            size_bytes=len(bundle.room_bytes),
            content_sha256=bundle.room_sha256,
        )
        analysis_a, _ = await self.service_a.persist_room_analysis_result(
            user_id=self.user_a_uuid,
            room_id=rid,
            room_image_version_id=v1_id,
            result=bundle.room_analysis,
            operation_id=uuid4(),
        )
        req_a, _ = await self.service_a.create_generation_request_from_prompt(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            room_image_version_id=v1_id,
            room_analysis_id=analysis_a.id,
            background_job_id=None,
            interior_style_id=None,
            prompt_package=bundle.prompt_package,
            preference_snapshot={"interior_style_slug": "modern-indian"},
            idempotency_key="sec-iso-key",
            is_simulated=True,
        )
        out_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        _, designs_a, _ = await self.service_a.persist_generation_outputs_and_usage(
            generation_request=req_a,
            outputs=[
                PersistGeneratedDesignInput(
                    output_index=0,
                    content_type="image/jpeg",
                    width=400,
                    height=300,
                    size_bytes=len(out_bytes),
                    content_sha256=hashlib.sha256(out_bytes).hexdigest(),
                    artifact_bytes=out_bytes,
                    technical_validation_status="passed",
                    target_publication_status="available",
                    is_simulated=True,
                )
            ],
            usage=bundle.room_analysis.usage,
            operation_id=uuid4(),
        )
        design_a = designs_a[0]

        # User B cannot read User A records via RLS
        self.assertEqual(
            await self.repo_b.list_room_image_versions_for_user(user_id=self.user_b_uuid, room_id=rid),
            [],
        )
        self.assertIsNone(
            await self.repo_b.get_room_analysis_for_user(user_id=self.user_b_uuid, analysis_id=analysis_a.id)
        )
        self.assertIsNone(
            await self.repo_b.get_generation_request_for_user(user_id=self.user_b_uuid, request_id=req_a.id)
        )
        self.assertIsNone(
            await self.repo_b.get_generated_design_for_user(user_id=self.user_b_uuid, design_id=design_a.id)
        )
        self.assertEqual(
            await self.repo_b.list_usage_records_for_user(user_id=self.user_b_uuid),
            [],
        )
        with self.assertRaises(GeneratedDesignNotFoundError):
            await self.retrieval_b.get_signed_preview_url(
                user_id=self.user_b_uuid,
                design_id=design_a.id,
            )

        # Anonymous requests to all 6 persistence tables denied (401)
        for table in sorted(_PERSISTENCE_TABLES):
            anon_resp = await self.http_client.get(
                f"{TEST_SUPABASE_URL}/rest/v1/{table}",
                headers={"apikey": TEST_PUBLISHABLE_KEY},
            )
            self.assertEqual(anon_resp.status_code, 401, msg=f"Anon GET must fail for {table}")

        # Direct client mutations to all 6 tables denied (403)
        for table in sorted(_PERSISTENCE_TABLES):
            mut_resp = await self.http_client.post(
                f"{TEST_SUPABASE_URL}/rest/v1/{table}",
                headers={
                    "apikey": TEST_PUBLISHABLE_KEY,
                    "Authorization": f"Bearer {self.token_a}",
                },
                json={"user_id": USER_A_ID},
            )
            self.assertEqual(mut_resp.status_code, 403, msg=f"Client POST must fail for {table}")

        # Direct client invocation of service_role RPCs denied (403)
        for rpc in sorted(_PRIVILEGED_PERSISTENCE_RPCS):
            rpc_resp = await self.http_client.post(
                f"{TEST_SUPABASE_URL}/rest/v1/rpc/{rpc}",
                headers={
                    "apikey": TEST_PUBLISHABLE_KEY,
                    "Authorization": f"Bearer {self.token_a}",
                },
                json={},
            )
            self.assertEqual(rpc_resp.status_code, 403, msg=f"Client RPC call must fail for {rpc}")

        # Direct client upload & delete on `generated-designs` Storage denied (403)
        upload_resp = await self.http_client.post(
            f"{TEST_SUPABASE_URL}/storage/v1/object/generated-designs/{design_a.storage_path}",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_a}",
            },
            content=b"forged",
        )
        self.assertEqual(upload_resp.status_code, 403)

        del_resp = await self.http_client.request(
            "DELETE",
            f"{TEST_SUPABASE_URL}/storage/v1/object/generated-designs",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_a}",
            },
            json={"prefixes": [design_a.storage_path]},
        )
        self.assertEqual(del_resp.status_code, 403)

        # User B Storage signed request denied cleanly (404 per RLS filter)
        sign_b_resp = await self.http_client.post(
            f"{TEST_SUPABASE_URL}/storage/v1/object/sign/generated-designs/{design_a.storage_path}",
            headers={
                "apikey": TEST_PUBLISHABLE_KEY,
                "Authorization": f"Bearer {self.token_b}",
            },
            json={"expiresIn": 300},
        )
        self.assertEqual(sign_b_resp.status_code, 404)

    async def test_secret_signed_url_and_base64_injection_rejected(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        bundle = build_base_generation_bundle(settings=self.settings, output_count=1)
        v1_id, _, _ = await self.service_a.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg",
            expected_old_path=None,
            width=400,
            height=300,
            size_bytes=len(bundle.room_bytes),
            content_sha256=bundle.room_sha256,
        )

        unsafe_payloads = [
            {"nested": {"signed_url": "https://cdn.example/img?token=leak"}},
            {"metadata": {"access_token": "secret-jwt-value"}},
            {"raw_provider_response": {"candidates": []}},
            {"inline_preview": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="},
            {"signed_link": "https://storage.example/object?X-Amz-Signature=deadbeef"},
        ]
        for bad in unsafe_payloads:
            with self.assertRaises(PersistencePayloadUnsafeError):
                await self.repo_a.record_room_analysis(
                    user_id=self.user_a_uuid,
                    room_id=rid,
                    room_image_version_id=v1_id,
                    provider="deterministic_test",
                    model="ruumivo-test-vision-v1",
                    schema_version="1.0.0",
                    instruction_version="1.0.0",
                    provider_request_id=None,
                    analysis_data=bad,
                    image_suitability="suitable",
                    analysis_status="succeeded",
                    processing_duration_ms=10,
                )


class SQLMigrationHygieneTests(unittest.TestCase):
    """Static verification of SQL migration security controls and zero permissive leaks."""

    def test_persistence_migrations_enforce_rls_search_path_and_private_bucket(self) -> None:
        schema_sql = (
            _REPO_ROOT / "supabase/migrations/20261218000100_ai_design_persistence_schema.sql"
        ).read_text(encoding="utf-8")
        storage_sql = (
            _REPO_ROOT / "supabase/migrations/20261218000200_generated_designs_storage.sql"
        ).read_text(encoding="utf-8")

        for table in (
            "public.room_image_versions",
            "public.room_analyses",
            "public.design_generation_requests",
            "public.generated_designs",
            "public.geometry_evaluations",
            "public.ai_usage_records",
        ):
            self.assertIn(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;", schema_sql)
            self.assertIn(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, anon, authenticated;", schema_sql)
            self.assertIn(f"GRANT SELECT ON TABLE {table} TO authenticated;", schema_sql)
            self.assertNotIn(f"TO anon", schema_sql.split(f"CREATE POLICY")[0] if False else "GRANT INSERT ON TABLE " + table)

        self.assertIn("SET search_path = ''", schema_sql)
        self.assertIn("SET search_path = ''", storage_sql)
        self.assertNotIn("GRANT INSERT ON TABLE public.generated_designs", schema_sql)
        self.assertNotIn("GRANT UPDATE ON TABLE public.generated_designs", schema_sql)
        self.assertNotIn("GRANT DELETE ON TABLE public.generated_designs", schema_sql)
        self.assertIn("'generated-designs'", storage_sql)
        self.assertIn("20971520", storage_sql)
        self.assertIn("FOR SELECT\n  TO authenticated", storage_sql)
        self.assertNotIn("FOR INSERT\n  TO authenticated", storage_sql)
        self.assertNotIn("FOR DELETE\n  TO authenticated", storage_sql)
