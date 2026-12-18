"""Deterministic tests for the Multiple AI Design Variations Engine (PART 12.11)."""

from __future__ import annotations

import asyncio
from decimal import Decimal
import hashlib
from pathlib import Path
import unittest
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from app.ai.errors import AIOutcomeUnknownError, AIProviderUnavailableError
from app.ai.generation.service import ImageGenerationService
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.ai.orchestration.service import (
    GenerationQueryService,
    GenerationSubmissionService,
    GenerationWorkflowOrchestrator,
)
from app.ai.orchestration.workflow import AIWorkflowRepository
from app.ai.prompt_engine.service import InteriorPromptService
from app.ai.prompt_engine.variations import get_same_style_directive
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.core.errors import (
    AIBudgetExceededError,
    DesignPreferenceConflictError,
    GenerationIdempotencyConflictError,
    GenerationNotFoundError,
    InvalidInteriorStyleError,
    ProjectNotFoundError,
)
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.storage import RoomImageStorageGateway
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.jobs.lifecycle import TaskCancelledError
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.generations import GenerationSubmitRequest
from app.services.design_persistence import DesignPersistenceService
from tests.ai.generation_fixtures import make_textured_room_bytes
from tests.job_fixtures import LocalSupabaseHttpBridge
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
)
from tests.room_fixtures import (
    DEFAULT_ACTIVE_STYLE_ALT_ID,
    DEFAULT_ACTIVE_STYLE_ID,
    DEFAULT_INACTIVE_STYLE_ID,
)
from tests.storage_fixtures import TEST_SECRET_KEY
from tests.workflow_fixtures import MockWorkflowSupabaseBackend

_REPO_ROOT = Path(__file__).resolve().parents[2]


class DesignVariationsEngineTests(unittest.IsolatedAsyncioTestCase):
    """Covers modes, limits, shared analysis, partial success, spending, cancel, recovery & RLS."""

    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("var-test-kid")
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
            ai_generation_max_variations=4,
            ai_consent_policy_version="dpdp-v1",
        )
        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.backend.handle_request)
        )
        self.user_a_uuid = UUID(USER_A_ID)
        self.user_b_uuid = UUID(USER_B_ID)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
        self.user_client_a = await create_user_supabase_client(
            self.settings, self.token_a, http_client=self.http_client
        )
        self.user_client_b = await create_user_supabase_client(
            self.settings, self.token_b, http_client=self.http_client
        )
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings, http_client=self.http_client
        )
        self.project_a = self.backend.seed_project(
            user_id=USER_A_ID, title="Variations Studio", status="active"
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

        self.project_repo_a = ProjectRepository(self.user_client_a)
        self.room_repo_a = RoomRepository(self.user_client_a)
        self.persistence_repo_a = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.wf_repo_a = AIWorkflowRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.job_repo_a = BackgroundJobRepository(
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
            repository=self.persistence_repo_a,
            storage=self.design_storage,
        )
        self.submit_service = GenerationSubmissionService(
            settings=self.settings,
            project_repository=self.project_repo_a,
            room_repository=self.room_repo_a,
            persistence_repository=self.persistence_repo_a,
            workflow_repository=self.wf_repo_a,
            job_repository=self.job_repo_a,
            dispatcher=None,
        )
        self.query_service_a = GenerationQueryService(
            project_repository=self.project_repo_a,
            room_repository=self.room_repo_a,
            workflow_repository=self.wf_repo_a,
            job_repository=self.job_repo_a,
            dispatcher=None,
        )
        self.query_service_b = GenerationQueryService(
            project_repository=ProjectRepository(self.user_client_b),
            room_repository=RoomRepository(self.user_client_b),
            workflow_repository=AIWorkflowRepository(
                settings=self.settings,
                user_client=self.user_client_b,
                admin_client=self.admin_client,
                http_client=self.http_client,
            ),
            job_repository=BackgroundJobRepository(
                settings=self.settings,
                user_client=self.user_client_b,
                admin_client=self.admin_client,
                http_client=self.http_client,
            ),
            dispatcher=None,
        )

    async def asyncTearDown(self) -> None:
        await self.user_client_a.auth.close()
        await self.user_client_b.auth.close()
        await self.admin_client.auth.close()
        await self.http_client.aclose()

    def _make_accepted_geometry_stub(self) -> object:
        real_geom = GeometryPreservationService(settings=self.settings)

        class _AcceptedGeometryStub:
            async def validate_geometry(self, req: object, *, original_raw_bytes: bytes | None = None) -> object:
                res = await real_geom.validate_geometry(req, original_raw_bytes=original_raw_bytes)  # type: ignore[arg-type]
                return res.model_copy(update={"acceptance_status": "accepted"})

        return _AcceptedGeometryStub()

    def test_request_schema_validation_guards(self) -> None:
        with self.assertRaises(ValidationError):
            GenerationSubmitRequest(
                consent_confirmed=True,
                consent_policy_version="dpdp-v1",
                variation_mode="single",
                variation_count=2,
            )
        with self.assertRaises(ValidationError):
            GenerationSubmitRequest(
                consent_confirmed=True,
                consent_policy_version="dpdp-v1",
                variation_mode="same_style",
                variation_count=5,
            )
        with self.assertRaises(ValidationError):
            GenerationSubmitRequest(
                consent_confirmed=True,
                consent_policy_version="dpdp-v1",
                variation_mode="different_styles",
                variation_count=2,
                interior_style_ids=[UUID(DEFAULT_ACTIVE_STYLE_ID), UUID(DEFAULT_ACTIVE_STYLE_ID)],
            )
        with self.assertRaises(ValidationError):
            GenerationSubmitRequest(
                consent_confirmed=True,
                consent_policy_version="dpdp-v1",
                variation_mode="different_styles",
                variation_count=3,
                interior_style_ids=[UUID(DEFAULT_ACTIVE_STYLE_ID), UUID(DEFAULT_ACTIVE_STYLE_ALT_ID)],
            )
        # Ensure directives cover all 4 indices deterministically
        keys = [get_same_style_directive(i).key for i in range(4)]
        self.assertEqual(len(set(keys)), 4)

    async def test_same_style_three_variations_reuses_analysis_and_isolates_user_access(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        req = GenerationSubmitRequest(
            consent_confirmed=True,
            consent_policy_version="dpdp-v1",
            variation_mode="same_style",
            variation_count=3,
            interior_style_id=UUID(DEFAULT_ACTIVE_STYLE_ID),
        )
        sub_res, created = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=req,
            idempotency_key_header="same-style-3-001",
        )
        self.assertTrue(created)
        self.assertEqual(sub_res.variation_mode, "same_style")
        self.assertEqual(sub_res.requested_count, 3)

        # Idempotent replay returns same group; modified count triggers 409 conflict
        replay, replay_created = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=req,
            idempotency_key_header="same-style-3-001",
        )
        self.assertFalse(replay_created)
        self.assertEqual(replay.generation_id, sub_res.generation_id)

        with self.assertRaises(GenerationIdempotencyConflictError):
            await self.submit_service.submit_generation(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                request_body=req.model_copy(update={"variation_count": 2}),
                idempotency_key_header="same-style-3-001",
            )

        # Run orchestrator sequentially
        claim = await self.job_repo_a.claim_attempt(
            job_id=sub_res.job_id,
            lease_seconds=self.settings.job_lease_ttl_seconds,
        )
        lease_token = UUID(str(claim["lease_token"]))
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            orchestrator = GenerationWorkflowOrchestrator(
                settings=self.settings,
                workflow_repository=self.wf_repo_a,
                persistence_repository=self.persistence_repo_a,
                persistence_service=self.persistence_service,
                image_source=self.room_storage,
                provider_registry=registry,
            )
            result = await orchestrator.execute_workflow(
                job_id=sub_res.job_id,
                lease_token=lease_token,
                user_id=self.user_a_uuid,
                generation_id=sub_res.generation_id,
                attempt_count=1,
            )
            await self.job_repo_a.complete_attempt(
                job_id=sub_res.job_id,
                lease_token=lease_token,
                result_summary=result,
            )
        finally:
            await registry.aclose()

        # Exactly 1 shared room analysis, 3 distinct generated designs & 3 geometry evaluations!
        self.assertEqual(len(self.backend.room_analyses), 1)
        self.assertEqual(len(self.backend.generated_designs), 3)
        self.assertEqual(len(self.backend.geometry_evaluations), 3)
        indices = sorted(int(d["output_index"]) for d in self.backend.generated_designs.values())
        self.assertEqual(indices, [0, 1, 2])
        prompt_fps = {
            v["prompt_fingerprint"]
            for v in self.backend.design_generation_variations.values()
        }
        self.assertEqual(len(prompt_fps), 3)

        status_a = await self.query_service_a.get_generation_status(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            generation_id=sub_res.generation_id,
        )
        # Default allow_multimodal_comparison=False returns not_evaluated -> private_review (never auto-published!)
        self.assertEqual(status_a.group_status, "partially_completed")
        self.assertEqual(status_a.design_availability, "review_required")
        self.assertEqual(status_a.available_design_count, 0)
        self.assertEqual(status_a.unresolved_count, 0)
        assert status_a.counts is not None
        self.assertEqual(status_a.counts.terminal_count, 3)
        self.assertEqual(status_a.counts.queued_count, 0)
        self.assertTrue(all(v.design_availability == "review_required" for v in status_a.variations))
        raw_dump = status_a.model_dump_json()
        self.assertNotIn("storage_path", raw_dump)
        self.assertNotIn("room-originals", raw_dump)
        self.assertNotIn("generated-designs", raw_dump)

        # Cross-user access strictly rejected (404)
        with self.assertRaises((GenerationNotFoundError, ProjectNotFoundError)):
            await self.query_service_b.get_generation_status(
                user_id=self.user_b_uuid,
                project_id=pid,
                room_id=rid,
                generation_id=sub_res.generation_id,
            )

    async def test_different_styles_and_server_cap_and_inactive_style_guard(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])

        # Inactive style rejected with 422
        with self.assertRaises(InvalidInteriorStyleError):
            await self.submit_service.submit_generation(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                request_body=GenerationSubmitRequest(
                    consent_confirmed=True,
                    consent_policy_version="dpdp-v1",
                    variation_mode="different_styles",
                    variation_count=2,
                    interior_style_ids=[
                        UUID(DEFAULT_ACTIVE_STYLE_ID),
                        UUID(DEFAULT_INACTIVE_STYLE_ID),
                    ],
                ),
                idempotency_key_header="diff-inactive-001",
            )

        # Server cap enforced (configured max = 2 blocks request for 3)
        capped = self.settings.model_copy(update={"ai_generation_max_variations": 2})
        self.submit_service._settings = capped
        with self.assertRaises(DesignPreferenceConflictError):
            await self.submit_service.submit_generation(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                request_body=GenerationSubmitRequest(
                    consent_confirmed=True,
                    consent_policy_version="dpdp-v1",
                    variation_mode="same_style",
                    variation_count=3,
                    interior_style_id=UUID(DEFAULT_ACTIVE_STYLE_ID),
                ),
                idempotency_key_header="cap-block-001",
            )

        # Valid 2-style variation request succeeds end-to-end
        self.submit_service._settings = self.settings
        sub_res, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=GenerationSubmitRequest(
                consent_confirmed=True,
                consent_policy_version="dpdp-v1",
                variation_mode="different_styles",
                variation_count=2,
                interior_style_ids=[
                    UUID(DEFAULT_ACTIVE_STYLE_ID),
                    UUID(DEFAULT_ACTIVE_STYLE_ALT_ID),
                ],
            ),
            idempotency_key_header="diff-valid-2-001",
        )
        claim = await self.job_repo_a.claim_attempt(
            job_id=sub_res.job_id,
            lease_seconds=self.settings.job_lease_ttl_seconds,
        )
        lease_token = UUID(str(claim["lease_token"]))
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            orchestrator = GenerationWorkflowOrchestrator(
                settings=self.settings,
                workflow_repository=self.wf_repo_a,
                persistence_repository=self.persistence_repo_a,
                persistence_service=self.persistence_service,
                image_source=self.room_storage,
                provider_registry=registry,
            )
            await orchestrator.execute_workflow(
                job_id=sub_res.job_id,
                lease_token=lease_token,
                user_id=self.user_a_uuid,
                generation_id=sub_res.generation_id,
                attempt_count=1,
            )
        finally:
            await registry.aclose()

        status = await self.query_service_a.get_generation_status(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            generation_id=sub_res.generation_id,
        )
        self.assertEqual(status.variation_mode, "different_styles")
        styles = [v.interior_style for v in status.variations]
        self.assertEqual(len(set(styles)), 2)

    async def test_partial_success_uncertain_outcome_ceiling_and_recovery_checkpoint(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        non_sim = self.settings.model_copy(update={"ai_allow_simulated_workflows": False})
        self.submit_service._settings = non_sim

        # Ceiling covering only 1 design (0.06) MUST reject a 3-variation group upfront!
        self.backend.seed_spending_ceiling(
            user_id=USER_A_ID,
            max_operations=10,
            max_concurrent_jobs=2,
            max_total_cost_usd=Decimal("0.060000"),
        )
        req3 = GenerationSubmitRequest(
            consent_confirmed=True,
            consent_policy_version="dpdp-v1",
            variation_mode="same_style",
            variation_count=3,
            interior_style_id=UUID(DEFAULT_ACTIVE_STYLE_ID),
        )
        with self.assertRaises(AIBudgetExceededError):
            await self.submit_service.submit_generation(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                request_body=req3,
                idempotency_key_header="budget-short-001",
            )

        # Grant ceiling sufficient for 3 variations (analysis 0.01 + 3*(0.04+0.01) = 0.16)
        self.backend.seed_spending_ceiling(
            user_id=USER_A_ID,
            max_operations=10,
            max_concurrent_jobs=2,
            max_total_cost_usd=Decimal("0.500000"),
        )
        sub_res, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=req3,
            idempotency_key_header="partial-3-001",
        )
        claim = await self.job_repo_a.claim_attempt(
            job_id=sub_res.job_id,
            lease_seconds=non_sim.job_lease_ttl_seconds,
        )
        lease_token = UUID(str(claim["lease_token"]))

        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            real_gen = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=self.room_storage,
            )
            calls: list[str] = []

            class _FlakyGenService:
                async def generate_design(self, pipe_req: object) -> object:
                    idx = len(calls)
                    calls.append(str(getattr(pipe_req, "idempotency_key", idx)))
                    if idx == 0:
                        return await real_gen.generate_design(pipe_req)  # type: ignore[arg-type]
                    if idx == 1:
                        raise AIProviderUnavailableError(message="Upstream 503")
                    raise AIOutcomeUnknownError(message="Post-dispatch timeout")

            orchestrator = GenerationWorkflowOrchestrator(
                settings=non_sim,
                workflow_repository=self.wf_repo_a,
                persistence_repository=self.persistence_repo_a,
                persistence_service=self.persistence_service,
                image_source=self.room_storage,
                provider_registry=registry,
                image_generation_service=_FlakyGenService(),  # type: ignore[arg-type]
                geometry_service=self._make_accepted_geometry_stub(),  # type: ignore[arg-type]
            )
            result = await orchestrator.execute_workflow(
                job_id=sub_res.job_id,
                lease_token=lease_token,
                user_id=self.user_a_uuid,
                generation_id=sub_res.generation_id,
                attempt_count=1,
            )
            self.assertEqual(result["group_status"], "reconciliation_required")
            self.assertEqual(result["available_design_count"], 1)
            await self.job_repo_a.complete_attempt(
                job_id=sub_res.job_id,
                lease_token=lease_token,
                result_summary=result,
            )
        finally:
            await registry.aclose()

        status = await self.query_service_a.get_generation_status(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            generation_id=sub_res.generation_id,
        )
        self.assertEqual(status.group_status, "reconciliation_required")
        self.assertEqual(status.available_design_count, 1)
        self.assertEqual(status.unresolved_count, 1)
        self.assertTrue(status.outcome_uncertain)
        assert status.counts is not None
        self.assertEqual(status.counts.failed_count, 2)
        # Uncertain call reservation remains locked!
        ceiling = self.backend.ai_spending_ceilings[f"user:{USER_A_ID}"]
        self.assertEqual(Decimal(ceiling["reserved_cost_usd"]), Decimal("0.040000"))

    async def test_cancel_queued_and_recovery_skips_completed_variation_and_sql_hygiene(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        req2 = GenerationSubmitRequest(
            consent_confirmed=True,
            consent_policy_version="dpdp-v1",
            variation_mode="same_style",
            variation_count=2,
            interior_style_id=UUID(DEFAULT_ACTIVE_STYLE_ID),
        )
        # 1. Queued cancel syncs both variations to cancelled
        sub_c, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=req2,
            idempotency_key_header="cancel-q-var-001",
        )
        c_status = await self.query_service_a.cancel_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            generation_id=sub_c.generation_id,
        )
        self.assertEqual(c_status.group_status, "cancelled")
        self.assertTrue(all(v.execution_status == "cancelled" for v in c_status.variations))

        # 2. Recovery checkpoint skips already-succeeded variation 0
        sub_r, _ = await self.submit_service.submit_generation(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            request_body=req2,
            idempotency_key_header="recover-var-001",
        )
        claim = await self.job_repo_a.claim_attempt(
            job_id=sub_r.job_id,
            lease_seconds=self.settings.job_lease_ttl_seconds,
        )
        lease_token = UUID(str(claim["lease_token"]))
        var_rows = sorted(
            [v for v in self.backend.design_generation_variations.values() if v["generation_request_id"] == str(sub_r.generation_id)],
            key=lambda x: int(x["variation_index"]),
        )
        # Mark variation 0 pre-completed as if persisted before a worker crash
        fake_design_id = str(uuid4())
        var_rows[0]["execution_status"] = "succeeded"
        var_rows[0]["design_availability"] = "available"
        var_rows[0]["design_id"] = fake_design_id

        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            real_gen = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=self.room_storage,
            )
            invoked_keys: list[str] = []

            class _SpyGen:
                async def generate_design(self, pipe_req: object) -> object:
                    invoked_keys.append(str(getattr(pipe_req, "idempotency_key", "")))
                    return await real_gen.generate_design(pipe_req)  # type: ignore[arg-type]

            orchestrator = GenerationWorkflowOrchestrator(
                settings=self.settings,
                workflow_repository=self.wf_repo_a,
                persistence_repository=self.persistence_repo_a,
                persistence_service=self.persistence_service,
                image_source=self.room_storage,
                provider_registry=registry,
                image_generation_service=_SpyGen(),  # type: ignore[arg-type]
                geometry_service=self._make_accepted_geometry_stub(),  # type: ignore[arg-type]
            )
            result = await orchestrator.execute_workflow(
                job_id=sub_r.job_id,
                lease_token=lease_token,
                user_id=self.user_a_uuid,
                generation_id=sub_r.generation_id,
                attempt_count=2,
            )
            self.assertEqual(result["group_status"], "completed")
            # Variation 0 was NOT re-invoked; only :v1 ran!
            self.assertEqual(len(invoked_keys), 1)
            self.assertTrue(invoked_keys[0].endswith(":v1"))
        finally:
            await registry.aclose()

        # 3. Static SQL RLS & uniqueness hygiene check on migration 20261219000200
        mig_sql = (
            _REPO_ROOT / "supabase/migrations/20261219000200_ai_design_variations.sql"
        ).read_text(encoding="utf-8")
        self.assertIn("ALTER TABLE public.design_generation_variations ENABLE ROW LEVEL SECURITY;", mig_sql)
        self.assertIn("REVOKE ALL ON TABLE public.design_generation_variations FROM PUBLIC, anon, authenticated;", mig_sql)
        self.assertIn("uq_design_gen_variations_req_index", mig_sql)
        self.assertIn("uq_design_gen_variations_design", mig_sql)
        self.assertIn("uq_ai_provider_ops_one_active_per_request_type_var", mig_sql)
        self.assertIn("SET search_path = ''", mig_sql)
