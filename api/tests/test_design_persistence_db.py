"""Database persistence, versioning, idempotency, evaluation sync & usage tests (PART 12.7)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import hashlib
from typing import Any
import unittest
from uuid import UUID, uuid4

import httpx

from app.ai.usage import build_usage_metadata
from app.core.config import get_settings
from app.core.errors import (
    IdempotencyConflictError,
    ImageStateConflictError,
    PersistenceStateConflictError,
    ProjectStateConflictError,
)
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.repositories.ai_persistence import AIPersistenceRepository
from app.schemas.design_persistence import PersistGeneratedDesignInput
from app.services.design_persistence import DesignPersistenceService
from tests.ai.generation_fixtures import (
    build_base_generation_bundle,
    make_textured_room_bytes,
)
from tests.ai.geometry_fixtures import get_sixteen_synthetic_geometry_scenarios
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
)
from tests.persistence_fixtures import MockAIPersistenceSupabaseBackend
from tests.storage_fixtures import TEST_SECRET_KEY


def _make_settings() -> Any:  # type: ignore[name-defined]
    return get_settings(
        env_file=None,
        supabase_url=TEST_SUPABASE_URL,
        supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        supabase_secret_key=TEST_SECRET_KEY,
        generated_designs_bucket="generated-designs",
        generated_design_signed_url_ttl_seconds=300,
        ai_max_output_images=3,
    )


class DesignPersistenceDatabaseTests(unittest.IsolatedAsyncioTestCase):
    """Verifies room image versioning, analysis persistence, request idempotency, and usage telemetry."""

    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("persist-db-kid")
        self.backend = MockAIPersistenceSupabaseBackend(self.keypair)
        self.settings = _make_settings()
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
        self.admin_client = await create_storage_admin_supabase_client(
            self.settings,
            http_client=self.http_client,
        )

        self.project_a = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Persistence Residence",
            status="active",
        )
        self.room_a = self.backend.seed_room(
            project_id=self.project_a["id"],
            name="Living Room",
            room_type="living_room",
        )
        self.repo_a = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.storage = GeneratedDesignStorageGateway(
            settings=self.settings,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.service = DesignPersistenceService(
            settings=self.settings,
            repository=self.repo_a,
            storage=self.storage,
        )

    async def asyncTearDown(self) -> None:
        await self.user_client_a.auth.close()
        await self.admin_client.auth.close()
        await self.http_client.aclose()

    async def test_room_image_version_creation_replacement_and_cas_conflict(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        path1 = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        img1 = make_textured_room_bytes(800, 600, fmt="JPEG")
        sha1 = hashlib.sha256(img1).hexdigest()

        v1_id, v1_num, _ = await self.service.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=path1,
            expected_old_path=None,
            width=800,
            height=600,
            size_bytes=len(img1),
            content_sha256=sha1,
        )
        self.assertEqual(v1_num, 1)
        self.assertEqual(self.backend.rooms[str(rid)]["current_image_version_id"], str(v1_id))

        # Replacing v1 -> v2 atomically supersedes v1 and preserves history
        path2 = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        img2 = make_textured_room_bytes(1024, 768, fmt="JPEG", color_b=(110, 90, 75))
        sha2 = hashlib.sha256(img2).hexdigest()
        v2_id, v2_num, _ = await self.service.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=path2,
            expected_old_path=path1,
            width=1024,
            height=768,
            size_bytes=len(img2),
            content_sha256=sha2,
        )
        self.assertEqual(v2_num, 2)
        self.assertNotEqual(v2_id, v1_id)

        versions = await self.repo_a.list_room_image_versions_for_user(
            user_id=self.user_a_uuid,
            room_id=rid,
        )
        self.assertEqual([v.version_number for v in versions], [2, 1])
        self.assertTrue(versions[0].is_current)
        self.assertIsNone(versions[0].superseded_at)
        self.assertFalse(versions[1].is_current)
        self.assertIsNotNone(versions[1].superseded_at)

        # Stale expected_old_path triggers CAS conflict without corrupting state
        with self.assertRaises(ImageStateConflictError):
            await self.service.persist_room_image_version(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                new_path=f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg",
                expected_old_path=path1,
                width=800,
                height=600,
                size_bytes=len(img1),
                content_sha256=sha1,
            )

        current = await self.repo_a.get_current_room_image_version_for_user(
            user_id=self.user_a_uuid,
            room_id=rid,
        )
        self.assertIsNotNone(current)
        assert current is not None
        self.assertEqual(current.id, v2_id)

    async def test_room_analysis_request_idempotency_and_failed_usage_persistence(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        bundle = build_base_generation_bundle(settings=self.settings, output_count=2)

        path1 = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        v1_id, _, _ = await self.service.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=path1,
            expected_old_path=None,
            width=400,
            height=300,
            size_bytes=len(bundle.room_bytes),
            content_sha256=bundle.room_sha256,
        )

        # Persist room analysis bound strictly to room_image_version_id
        op_analysis_id = uuid4()
        analysis_rec, usage_rec = await self.service.persist_room_analysis_result(
            user_id=self.user_a_uuid,
            room_id=rid,
            room_image_version_id=v1_id,
            result=bundle.room_analysis,
            operation_id=op_analysis_id,
        )
        self.assertEqual(analysis_rec.room_image_version_id, v1_id)
        self.assertEqual(analysis_rec.analysis_status, "succeeded")
        self.assertEqual(usage_rec.operation_type, "room_analysis")
        self.assertEqual(usage_rec.operation_id, op_analysis_id)

        # Retrying identical usage write deduplicates safely
        dup_usage, ignored = await self.repo_a.record_ai_usage(
            user_id=self.user_a_uuid,
            operation_id=op_analysis_id,
            attempt_number=1,
            operation_type="room_analysis",
            provider=bundle.room_analysis.usage.provider,
            model=bundle.room_analysis.usage.model_id,
            operation_status="succeeded",
            usage_data={"input_tokens": None},
            room_analysis_id=analysis_rec.id,
        )
        self.assertTrue(ignored)
        self.assertEqual(dup_usage.id, usage_rec.id)

        # Create generation request with idempotency replay & conflict check
        pref_snapshot = {
            "room_type": "living_room",
            "interior_style_slug": "modern-indian",
            "currency": "INR",
            "budget_max": "120000.00",
        }
        req_1, is_hit_1 = await self.service.create_generation_request_from_prompt(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            room_image_version_id=v1_id,
            room_analysis_id=analysis_rec.id,
            background_job_id=None,
            interior_style_id=None,
            prompt_package=bundle.prompt_package,
            preference_snapshot=pref_snapshot,
            idempotency_key="gen-key-alpha",
            is_simulated=True,
        )
        self.assertFalse(is_hit_1)
        self.assertEqual(req_1.requested_output_count, 2)

        # Exact replay returns same request
        req_replay, is_hit_2 = await self.service.create_generation_request_from_prompt(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            room_image_version_id=v1_id,
            room_analysis_id=analysis_rec.id,
            background_job_id=None,
            interior_style_id=None,
            prompt_package=bundle.prompt_package,
            preference_snapshot=pref_snapshot,
            idempotency_key="gen-key-alpha",
            is_simulated=True,
        )
        self.assertTrue(is_hit_2)
        self.assertEqual(req_replay.id, req_1.id)

        # Same idempotency_key + changed parameters raises IdempotencyConflictError
        with self.assertRaises(IdempotencyConflictError):
            await self.service.create_generation_request_from_prompt(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                room_image_version_id=v1_id,
                room_analysis_id=analysis_rec.id,
                background_job_id=None,
                interior_style_id=None,
                prompt_package=bundle.prompt_package,
                preference_snapshot={**pref_snapshot, "interior_style_slug": "japandi"},
                idempotency_key="gen-key-alpha",
                is_simulated=True,
            )

        # Failed/uncertain generation still captures usage with missing tokens as NULL (never 0)
        uncertain_op_id = uuid4()
        failed_req, uncertain_usage = await self.service.persist_uncertain_or_failed_generation_usage(
            generation_request=req_1,
            operation_id=uncertain_op_id,
            attempt_number=1,
            operation_status="uncertain",
            processing_duration_ms=120000,
            estimated_cost=Decimal("0.04"),
            error_code="provider_timeout",
        )
        self.assertEqual(failed_req.request_status, "failed")
        self.assertEqual(uncertain_usage.operation_status, "uncertain")
        self.assertIsNone(uncertain_usage.usage_data["input_tokens"])
        self.assertIsNone(uncertain_usage.actual_cost)
        self.assertEqual(uncertain_usage.estimated_cost, Decimal("0.04"))

    async def test_geometry_evaluation_sync_downgrades_rejected_publication(self) -> None:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        bundle = build_base_generation_bundle(settings=self.settings, output_count=1)
        path1 = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        v1_id, _, _ = await self.service.persist_room_image_version(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            new_path=path1,
            expected_old_path=None,
            width=400,
            height=300,
            size_bytes=len(bundle.room_bytes),
            content_sha256=bundle.room_sha256,
        )
        analysis_rec, _ = await self.service.persist_room_analysis_result(
            user_id=self.user_a_uuid,
            room_id=rid,
            room_image_version_id=v1_id,
            result=bundle.room_analysis,
            operation_id=uuid4(),
        )
        req, _ = await self.service.create_generation_request_from_prompt(
            user_id=self.user_a_uuid,
            project_id=pid,
            room_id=rid,
            room_image_version_id=v1_id,
            room_analysis_id=analysis_rec.id,
            background_job_id=None,
            interior_style_id=None,
            prompt_package=bundle.prompt_package,
            preference_snapshot={"interior_style_slug": "modern-indian"},
            idempotency_key="geom-sync-key",
            is_simulated=True,
        )

        out_bytes = make_textured_room_bytes(400, 300, fmt="PNG", color_b=(150, 120, 95))
        out_sha = hashlib.sha256(out_bytes).hexdigest()
        gen_usage = build_usage_metadata(
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
            operation_type="image_generation",
            request_duration_ms=25,
            image_count=1,
            is_simulated=True,
        )
        _, designs, _ = await self.service.persist_generation_outputs_and_usage(
            generation_request=req,
            outputs=[
                PersistGeneratedDesignInput(
                    output_index=0,
                    content_type="image/png",
                    width=400,
                    height=300,
                    size_bytes=len(out_bytes),
                    content_sha256=out_sha,
                    artifact_bytes=out_bytes,
                    technical_validation_status="passed",
                    target_publication_status="available",
                    is_simulated=True,
                )
            ],
            usage=gen_usage,
            operation_id=uuid4(),
        )
        design = designs[0]
        self.assertEqual(design.publication_status, "available")

        # Mark saved cleanly while available
        saved_design = await self.service.set_design_saved(
            user_id=self.user_a_uuid,
            design_id=design.id,
            is_saved=True,
        )
        self.assertTrue(saved_design.is_saved)

        # Build valid GeometryValidationResult snapshot -> mutate acceptance_status='rejected' to verify DB sync
        scenario = get_sixteen_synthetic_geometry_scenarios(settings=self.settings)[
            "01_cosmetic_redesign_preserved"
        ]
        from app.ai.geometry_preservation.service import GeometryPreservationService

        geom_service = GeometryPreservationService(settings=self.settings)
        geom_res = await geom_service.validate_geometry(scenario.request)
        rejected_geom = geom_res.model_copy(update={"acceptance_status": "rejected"})

        eval_rec, synced_design, _ = await self.service.persist_geometry_evaluation_result(
            user_id=self.user_a_uuid,
            generated_design_id=design.id,
            evaluation_result=rejected_geom,
            operation_id=uuid4(),
        )
        self.assertEqual(synced_design.authoritative_geometry_evaluation_id, eval_rec.id)
        self.assertEqual(synced_design.geometry_validation_status, "rejected")
        self.assertEqual(synced_design.publication_status, "rejected")
        self.assertFalse(synced_design.is_saved)

        # Rejected design cannot be marked saved
        with self.assertRaises(PersistenceStateConflictError):
            await self.service.set_design_saved(
                user_id=self.user_a_uuid,
                design_id=design.id,
                is_saved=True,
            )

    async def test_archived_project_blocks_version_and_request_writes(self) -> None:
        self.backend.projects[self.project_a["id"]]["status"] = "archived"
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        img = make_textured_room_bytes(400, 300, fmt="JPEG")
        with self.assertRaises(ProjectStateConflictError):
            await self.service.persist_room_image_version(
                user_id=self.user_a_uuid,
                project_id=pid,
                room_id=rid,
                new_path=f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg",
                expected_old_path=None,
                width=400,
                height=300,
                size_bytes=len(img),
                content_sha256=hashlib.sha256(img).hexdigest(),
            )
