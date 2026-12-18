"""Deterministic end-to-end orchestration, failure, cancel, recovery & SQL hygiene tests (PART 12.8)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import hashlib
import logging
from pathlib import Path
import tempfile
import unittest
from uuid import UUID, uuid4

import httpx
from rq import SimpleWorker
from rq.serializers import JSONSerializer

import redis as sync_redis

from app.ai.errors import AIOutcomeUnknownError
from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.service import ImageGenerationService
from app.ai.orchestration.recovery import GenerationRecoveryService
from app.ai.orchestration.service import (
    DesignRetrievalApiService,
    GenerationQueryService,
    GenerationSubmissionService,
    GenerationWorkflowOrchestrator,
)
from app.ai.orchestration.workflow import AIWorkflowRepository
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.redis import create_rq_queue
from app.integrations.storage import RoomImageStorageGateway
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.registry import resolve_registered_task
from app.jobs.worker import run_job_attempt
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.generations import GenerationSubmitRequest
from app.services.design_persistence import (
    DesignPersistenceReconciliationService,
    DesignPersistenceService,
    GeneratedDesignRetrievalService,
)
from tests.ai.generation_fixtures import make_textured_room_bytes
from tests.job_fixtures import EphemeralLocalRedis, LocalSupabaseHttpBridge
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
)
from tests.room_fixtures import DEFAULT_ACTIVE_STYLE_ID
from tests.storage_fixtures import TEST_SECRET_KEY
from tests.workflow_fixtures import MockWorkflowSupabaseBackend

_REPO_ROOT = Path(__file__).resolve().parents[2]


class AIWorkflowOrchestrationTests(unittest.IsolatedAsyncioTestCase):
    """Covers full 14-step async workflow, real local Redis dispatch, fault safety, and recovery."""

    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("wf-orch-kid")
        self.backend = MockWorkflowSupabaseBackend(self.keypair)
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_workflow_enabled=True,
            ai_generation_emergency_disable=False,
            ai_test_adapters_enabled=True,
            ai_allow_simulated_workflows=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_generation_max_concurrent_per_user=2,
            ai_consent_policy_version="dpdp-v1",
        )
        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.backend.handle_request)
        )
        self.user_a_uuid = UUID(USER_A_ID)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.user_client_a = await create_user_supabase_client(
            self.settings, self.token_a, http_client=self.http_client
        )
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.project_a = self.backend.seed_project(
            user_id=USER_A_ID, title="E2E Studio", status="active"
        )
        self.room_a = self.backend.seed_room(
            project_id=self.project_a["id"],
            name="Living Room",
            room_type="living_room",
            preferred_style_id=DEFAULT_ACTIVE_STYLE_ID,
            budget_min="50000.00",
            budget_max="150000.00",
            currency="INR",
        )
        self.room_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        self.room_sha = hashlib.sha256(self.room_bytes).hexdigest()
        obj_path = f"{USER_A_ID}/{self.project_a['id']}/{self.room_a['id']}/{uuid4()}.jpg"
        self.ver_id = str(uuid4())
        now = self.backend._utcnow()
        self.backend.storage_objects[obj_path] = {
            "bytes": self.room_bytes,
            "content_type": "image/jpeg",
        }
        self.backend.rooms[self.room_a["id"]]["original_image_path"] = obj_path
        self.backend.rooms[self.room_a["id"]]["current_image_version_id"] = self.ver_id
        self.backend.room_image_versions[self.ver_id] = {
            "id": self.ver_id,
            "room_id": self.room_a["id"],
            "project_id": self.project_a["id"],
            "user_id": USER_A_ID,
            "version_number": 1,
            "storage_path": obj_path,
            "content_type": "image/jpeg",
            "width": 400,
            "height": 300,
            "size_bytes": len(self.room_bytes),
            "content_sha256": self.room_sha,
            "is_legacy_backfill": False,
            "is_current": True,
            "superseded_at": None,
            "deleted_at": None,
            "created_at": now,
            "updated_at": now,
        }

        self.project_repo = ProjectRepository(self.user_client_a)
        self.room_repo = RoomRepository(self.user_client_a)
        self.persistence_repo = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.wf_repo = AIWorkflowRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.job_repo = BackgroundJobRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.design_storage = GeneratedDesignStorageGateway(
            settings=self.settings,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.room_storage = RoomImageStorageGateway(
            settings=self.settings,
            http_client=self.http_client,
        )
        self.persistence_service = DesignPersistenceService(
            settings=self.settings,
            repository=self.persistence_repo,
            storage=self.design_storage,
        )
        self.retrieval_service = GeneratedDesignRetrievalService(
            settings=self.settings,
            repository=self.persistence_repo,
            storage=self.design_storage,
            project_repository=self.project_repo,
        )
        self.submit_service = GenerationSubmissionService(
            settings=self.settings,
            project_repository=self.project_repo,
            room_repository=self.room_repo,
            persistence_repository=self.persistence_repo,
            workflow_repository=self.wf_repo,
            job_repository=self.job_repo,
            dispatcher=None,
        )
        self.query_service = GenerationQueryService(
            project_repository=self.project_repo,
            room_repository=self.room_repo,
            workflow_repository=self.wf_repo,
            job_repository=self.job_repo,
            dispatcher=None,
        )

    async def asyncTearDown(self) -> None:
        await self.user_client_a.auth.close()
        await self.admin_client.auth.close()
        await self.http_client.aclose()

    def _submit_req(self) -> GenerationSubmitRequest:
        return GenerationSubmitRequest(
            consent_confirmed=True,
            consent_policy_version="dpdp-v1",
            redesign_intensity="balanced_makeover",
            items_to_preserve=["teak sofa"],
        )

    async def test_end_to_end_workflow_with_real_redis_and_analysis_reuse(self) -> None:
        """Executes submit -> real Redis enqueue -> worker -> analysis -> prompt -> image -> geometry -> persist."""
        with EphemeralLocalRedis() as local_redis, LocalSupabaseHttpBridge(self.backend) as bridge:
            sync_conn = sync_redis.Redis(host="127.0.0.1", port=local_redis.port)
            worker_settings = self.settings.model_copy(
                update={"supabase_url": bridge.base_url}
            )
            dispatcher = RedisJobDispatcher(settings=worker_settings, sync_redis=sync_conn)
            self.submit_service._dispatcher = dispatcher
            pid = UUID(self.project_a["id"])
            rid = UUID(self.room_a["id"])

            try:
                sub_res, created = await self.submit_service.submit_generation(
                    user_id=self.user_a_uuid,
                    project_id=pid,
                    room_id=rid,
                    request_body=self._submit_req(),
                    idempotency_key_header="e2e-orch-001",
                )
                self.assertTrue(created)
                self.assertEqual(sub_res.dispatch_state, "enqueued")

                # Verify ONLY UUID identifiers entered the Redis queue payload (zero secrets/photos/prompts!)
                queue = create_rq_queue(sync_conn, worker_settings)
                self.assertEqual(queue.count, 1)
                rq_job = queue.jobs[0]
                self.assertEqual(list(rq_job.args), [str(sub_res.job_id)])

                # Execute REAL worker path via LocalSupabaseHttpBridge (isolated asyncio.Runner loop)
                with self.assertLogs("ruumivo.api.jobs.worker", level=logging.INFO) as log_cap:
                    outcome = await asyncio.to_thread(
                        run_job_attempt,
                        str(sub_res.job_id),
                        settings=worker_settings,
                    )
                self.assertEqual(outcome["outcome"], "succeeded", msg=str(outcome))
                for line in log_cap.output:
                    self.assertNotIn("token=", line)
                    self.assertNotIn(self.token_a, line)

                # Duplicate worker delivery is skipped cleanly!
                dup = await asyncio.to_thread(
                    run_job_attempt,
                    str(sub_res.job_id),
                    settings=worker_settings,
                )
                self.assertEqual(dup["outcome"], "terminal")

                # Check durable status, analysis creation, usage telemetry, and design persistence
                status_resp = await self.query_service.get_generation_status(
                    user_id=self.user_a_uuid,
                    project_id=pid,
                    room_id=rid,
                    generation_id=sub_res.generation_id,
                )
                self.assertEqual(status_resp.status, "succeeded")
                self.assertEqual(status_resp.current_stage, "completed")
                self.assertEqual(status_resp.progress, 100)
                self.assertEqual(len(self.backend.room_analyses), 1)
                self.assertEqual(len(self.backend.generated_designs), 1)
                self.assertEqual(len(self.backend.generated_design_objects), 1)
                self.assertEqual(len(self.backend.ai_usage_records), 2)

                # Verify stale worker lease cannot overwrite completed workflow state
                stale_outcome = await self.wf_repo.finalize_workflow(
                    job_id=sub_res.job_id,
                    lease_token=uuid4(),
                    generation_id=sub_res.generation_id,
                    current_stage="finalizing",
                    design_availability="unavailable",
                )
                self.assertEqual(stale_outcome, "stale_lease")

                # Second generation on SAME image revision MUST reuse compatible room_analysis (zero extra vision call!)
                sub_res_2, _ = await self.submit_service.submit_generation(
                    user_id=self.user_a_uuid,
                    project_id=pid,
                    room_id=rid,
                    request_body=self._submit_req(),
                    idempotency_key_header="e2e-orch-002",
                )
                outcome_2 = await asyncio.to_thread(
                    run_job_attempt,
                    str(sub_res_2.job_id),
                    settings=worker_settings,
                )
                self.assertEqual(outcome_2["outcome"], "succeeded", msg=str(outcome_2))
                # Still ONLY 1 room_analyses record in DB!
                self.assertEqual(len(self.backend.room_analyses), 1)
            finally:
                sync_conn.close()

    async def test_running_cancellation_stops_between_stages_cleanly(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        sub_res, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=self._submit_req(),
            idempotency_key_header="cancel-running-001",
        )
        claim = await self.job_repo.claim_attempt(
            job_id=sub_res.job_id,
            lease_seconds=self.settings.job_lease_ttl_seconds,
        )
        lease_token = UUID(str(claim["lease_token"]))
        # Flag cooperative cancellation while running before first stage finishes
        cancel_resp = await self.query_service.cancel_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            generation_id=sub_res.generation_id,
        )
        self.assertEqual(cancel_resp.status, "running")
        self.assertTrue(cancel_resp.cancellation_requested)

        with LocalSupabaseHttpBridge(self.backend) as bridge:
            w_settings = self.settings.model_copy(update={"supabase_url": bridge.base_url})
            registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
            try:
                async with httpx.AsyncClient() as w_http:
                    w_wf = AIWorkflowRepository(settings=w_settings, http_client=w_http)
                    w_pr = AIPersistenceRepository(settings=w_settings, http_client=w_http)
                    w_ds = GeneratedDesignStorageGateway(settings=w_settings, http_client=w_http)
                    w_rs = RoomImageStorageGateway(settings=w_settings, http_client=w_http)
                    w_ps = DesignPersistenceService(settings=w_settings, repository=w_pr, storage=w_ds)
                    orchestrator = GenerationWorkflowOrchestrator(
                        settings=w_settings,
                        workflow_repository=w_wf,
                        persistence_repository=w_pr,
                        persistence_service=w_ps,
                        image_source=w_rs,
                        provider_registry=registry,
                    )
                    from app.jobs.lifecycle import TaskCancelledError

                    with self.assertRaises(TaskCancelledError):
                        await orchestrator.execute_workflow(
                            job_id=sub_res.job_id,
                            lease_token=lease_token,
                            user_id=self.user_a_uuid,
                            generation_id=sub_res.generation_id,
                            attempt_count=1,
                        )
                    ack = await self.job_repo.acknowledge_cancelled(
                        job_id=sub_res.job_id,
                        lease_token=lease_token,
                    )
                    self.assertEqual(ack, "cancelled")
            finally:
                await registry.aclose()

        # Zero provider operations submitted & zero designs persisted!
        self.assertEqual(len(self.backend.ai_provider_operations), 0)
        self.assertEqual(len(self.backend.generated_designs), 0)

    async def test_uncertain_outcome_locks_spending_and_blocks_duplicate_billing(self) -> None:
        """Simulates AIOutcomeUnknownError during image generation -> outcome_uncertain + no retry + locked ceiling."""
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        self.backend.seed_spending_ceiling(
            user_id=USER_A_ID,
            max_operations=4,
            max_concurrent_jobs=2,
            max_total_cost_usd=Decimal("0.200000"),
        )
        # Turn off simulated mode so spending ceiling is strictly enforced
        non_sim_settings = self.settings.model_copy(
            update={"ai_allow_simulated_workflows": False}
        )
        self.submit_service._settings = non_sim_settings
        sub_res, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=self._submit_req(),
            idempotency_key_header="uncertain-bill-001",
        )

        class _TimeoutGenService:
            async def generate_design(self, _req: object) -> object:
                raise AIOutcomeUnknownError(message="Simulated post-dispatch timeout.")

        with LocalSupabaseHttpBridge(self.backend) as bridge:
            non_sim_bridge = non_sim_settings.model_copy(update={"supabase_url": bridge.base_url})
            registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
            try:
                async with httpx.AsyncClient() as w_http:
                    w_wf = AIWorkflowRepository(settings=non_sim_bridge, http_client=w_http)
                    w_pr = AIPersistenceRepository(settings=non_sim_bridge, http_client=w_http)
                    w_ds = GeneratedDesignStorageGateway(settings=non_sim_bridge, http_client=w_http)
                    w_rs = RoomImageStorageGateway(settings=non_sim_bridge, http_client=w_http)
                    w_ps = DesignPersistenceService(settings=non_sim_bridge, repository=w_pr, storage=w_ds)
                    orchestrator = GenerationWorkflowOrchestrator(
                        settings=non_sim_bridge,
                        workflow_repository=w_wf,
                        persistence_repository=w_pr,
                        persistence_service=w_ps,
                        image_source=w_rs,
                        provider_registry=registry,
                        image_generation_service=_TimeoutGenService(),  # type: ignore[arg-type]
                    )
                    claim = await self.job_repo.claim_attempt(
                        job_id=sub_res.job_id,
                        lease_seconds=non_sim_bridge.job_lease_ttl_seconds,
                    )
                    lease_token = UUID(str(claim["lease_token"]))
                    with self.assertRaises(Exception) as exc_ctx:
                        await orchestrator.execute_workflow(
                            job_id=sub_res.job_id,
                            lease_token=lease_token,
                            user_id=self.user_a_uuid,
                            generation_id=sub_res.generation_id,
                            attempt_count=1,
                        )
                    self.assertEqual(getattr(exc_ctx.exception, "code", None), "AI_OUTCOME_UNKNOWN")
                    await self.job_repo.fail_or_retry(
                        job_id=sub_res.job_id,
                        lease_token=lease_token,
                        retryable=False,
                        error_code="AI_OUTCOME_UNKNOWN",
                        next_retry_at=None,
                    )
            finally:
                await registry.aclose()

            status_resp = await self.query_service.get_generation_status(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                generation_id=sub_res.generation_id,
            )
            self.assertTrue(status_resp.outcome_uncertain)
            self.assertEqual(status_resp.design_availability, "unavailable")

            ceiling = self.backend.ai_spending_ceilings[f"user:{USER_A_ID}"]
            self.assertGreater(Decimal(ceiling["reserved_cost_usd"]), Decimal("0"))

            dup_res = await self.wf_repo.reserve_provider_operation(
                user_id=self.user_a_uuid,
                generation_request_id=sub_res.generation_id,
                operation_id=uuid4(),
                attempt_number=2,
                operation_type="image_generation",
                provider="deterministic_test",
                model="ruumivo-test-image-v1",
                authorized_max_cost_usd=Decimal("0.04"),
                enforce_ceiling=True,
                is_simulated=False,
            )
            self.assertEqual(dup_res["outcome"], "duplicate_blocked")

    async def test_source_image_deleted_mid_queue_and_outbox_recovery(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])

        # 1. Submit without dispatcher -> stays pending_enqueue -> recovery enqueues cleanly!
        with EphemeralLocalRedis() as local_redis, LocalSupabaseHttpBridge(self.backend) as bridge:
            sync_conn = sync_redis.Redis(host="127.0.0.1", port=local_redis.port)
            worker_settings = self.settings.model_copy(update={"supabase_url": bridge.base_url})
            dispatcher = RedisJobDispatcher(settings=worker_settings, sync_redis=sync_conn)
            try:
                sub_res, _ = await self.submit_service.submit_generation(
                    user_id=self.user_a_uuid,
                    project_id=pid,
                    room_id=rid,
                    request_body=self._submit_req(),
                    idempotency_key_header="recover-outbox-001",
                )
                self.assertEqual(sub_res.dispatch_state, "pending_enqueue")
                self.backend.background_jobs[str(sub_res.job_id)]["created_at"] = (
                    datetime.now(UTC) - timedelta(minutes=5)
                ).isoformat()

                recovery = GenerationRecoveryService(
                    workflow_repository=self.wf_repo,
                    job_repository=self.job_repo,
                    dispatcher=dispatcher,
                    design_reconciler=DesignPersistenceReconciliationService(
                        repository=self.persistence_repo,
                        storage=self.design_storage,
                    ),
                )
                dry_rep = await recovery.recover_undispatched(dry_run=True, older_than_seconds=30)
                self.assertEqual(dry_rep.undispatched_found, 1)
                self.assertEqual(dry_rep.requeued_job_ids, ())

                rep = await recovery.recover_undispatched(dry_run=False, older_than_seconds=30)
                self.assertEqual(rep.requeued_job_ids, (sub_res.job_id,))
                self.assertEqual(
                    self.backend.background_jobs[str(sub_res.job_id)]["enqueue_state"],
                    "enqueued",
                )

                # Delete source room_image_version before worker runs -> SOURCE_IMAGE_CHANGED
                self.backend.room_image_versions[self.ver_id]["deleted_at"] = self.backend._utcnow()
                res = await asyncio.to_thread(
                    run_job_attempt,
                    str(sub_res.job_id),
                    settings=worker_settings,
                )
                self.assertEqual(res["outcome"], "failed")
                self.assertEqual(res["error_code"], "SOURCE_IMAGE_CHANGED")
            finally:
                sync_conn.close()

    def test_production_registry_blocks_generation_and_sql_hygiene(self) -> None:
        prod_settings = get_settings(
            env_file=None,
            app_env="production",
            app_debug=False,
            api_docs_enabled=False,
            cors_allowed_origins=["https://ruumivo.example"],
            supabase_url="https://ruumivo.supabase.co",
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            redis_url="rediss://redis.ruumivo.example:6379/0",
        )
        with self.assertRaises(Exception):
            resolve_registered_task("generate_room_design", settings=prod_settings)

        # Static hygiene check on migration 20261219000100
        mig_sql = (
            _REPO_ROOT / "supabase/migrations/20261219000100_ai_workflow_orchestration.sql"
        ).read_text(encoding="utf-8")
        for tbl in (
            "public.design_generation_workflows",
            "public.ai_spending_ceilings",
            "public.ai_provider_operations",
        ):
            self.assertIn(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;", mig_sql)
            self.assertIn(f"REVOKE ALL ON TABLE {tbl} FROM PUBLIC, anon, authenticated;", mig_sql)
        self.assertNotIn("GRANT SELECT ON TABLE public.ai_spending_ceilings", mig_sql)
        self.assertIn("SET search_path = ''", mig_sql)
