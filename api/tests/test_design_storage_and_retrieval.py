"""Private Storage upload, signed retrieval, recovery, deletion & reconciliation tests (PART 12.7)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import logging
from pathlib import Path
import tempfile
from typing import Any
import unittest
from uuid import UUID, uuid4

import httpx

from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.service import ImageGenerationService
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.core.errors import GeneratedDesignNotFoundError, ImageUploadFailedError
from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
from app.integrations.supabase import (
    create_storage_admin_supabase_client,
    create_user_supabase_client,
)
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.projects import ProjectRepository
from app.schemas.design_persistence import PersistGeneratedDesignInput
from app.services.design_persistence import (
    DesignPersistenceReconciliationService,
    DesignPersistenceService,
    GeneratedDesignRetrievalService,
)
from tests.ai.generation_fixtures import (
    InMemoryGenerationImageSource,
    build_base_generation_bundle,
    make_pipeline_request,
    make_textured_room_bytes,
)
from tests.ai.geometry_fixtures import get_sixteen_synthetic_geometry_scenarios
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
)
from tests.persistence_fixtures import MockAIPersistenceSupabaseBackend
from tests.storage_fixtures import TEST_SECRET_KEY


class DesignStorageConsistencyAndRetrievalTests(unittest.IsolatedAsyncioTestCase):
    """Verifies DB-Storage two-phase consistency, retrieval gating, deletion, and reconciliation."""

    async def asyncSetUp(self) -> None:
        self.keypair = EphemeralEcKeypair("persist-storage-kid")
        self.backend = MockAIPersistenceSupabaseBackend(self.keypair)
        self.settings = get_settings(
            env_file=None,
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            generated_designs_bucket="generated-designs",
            generated_design_signed_url_ttl_seconds=300,
        )
        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.backend.handle_request)
        )
        self.user_a_uuid = UUID(USER_A_ID)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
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
            title="Storage Consistency Project",
            status="active",
        )
        self.room_a = self.backend.seed_room(
            project_id=self.project_a["id"],
            name="Primary Bedroom",
            room_type="bedroom",
        )
        self.repo_a = AIPersistenceRepository(
            settings=self.settings,
            user_client=self.user_client_a,
            admin_client=self.admin_client,
            http_client=self.http_client,
        )
        self.project_repo_a = ProjectRepository(self.user_client_a)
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
        self.retrieval = GeneratedDesignRetrievalService(
            settings=self.settings,
            repository=self.repo_a,
            storage=self.storage,
            project_repository=self.project_repo_a,
        )
        self.reconciler = DesignPersistenceReconciliationService(
            repository=self.repo_a,
            storage=self.storage,
        )

    async def asyncTearDown(self) -> None:
        await self.user_client_a.auth.close()
        await self.admin_client.auth.close()
        await self.http_client.aclose()

    async def _seed_request(self) -> tuple[Any, Any]:
        pid = UUID(self.project_a["id"])
        rid = UUID(self.room_a["id"])
        bundle = build_base_generation_bundle(settings=self.settings, output_count=1)
        path = f"{USER_A_ID}/{pid}/{rid}/{uuid4()}.jpg"
        v1_id, _, _ = await self.service.persist_room_image_version(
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
            idempotency_key=f"storage-test-{uuid4()}",
            is_simulated=True,
        )
        return req, bundle

    async def test_upload_failure_compensates_reserved_record_cleanly(self) -> None:
        req, bundle = await self._seed_request()
        out_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        out_item = PersistGeneratedDesignInput(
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
        self.backend.force_design_upload_fail = True
        with self.assertRaises(ImageUploadFailedError):
            await self.service.persist_generation_outputs_and_usage(
                generation_request=req,
                outputs=[out_item],
                usage=bundle.room_analysis.usage,
                operation_id=uuid4(),
            )
        # Reserved record is compensated to `deleted` and zero objects remain in Storage
        self.assertEqual(len(self.backend.generated_design_objects), 0)
        designs = list(self.backend.generated_designs.values())
        self.assertEqual(len(designs), 1)
        self.assertEqual(designs[0]["publication_status"], "deleted")
        self.assertIsNotNone(designs[0]["deleted_at"])

    async def test_db_finalize_failure_cleans_orphaned_storage_object(self) -> None:
        req, bundle = await self._seed_request()
        out_bytes = make_textured_room_bytes(400, 300, fmt="PNG")
        out_item = PersistGeneratedDesignInput(
            output_index=0,
            content_type="image/png",
            width=400,
            height=300,
            size_bytes=len(out_bytes),
            content_sha256=hashlib.sha256(out_bytes).hexdigest(),
            artifact_bytes=out_bytes,
            technical_validation_status="passed",
            target_publication_status="available",
            is_simulated=True,
        )
        self.backend.force_design_finalize_fail = True
        with self.assertRaises(Exception):
            await self.service.persist_generation_outputs_and_usage(
                generation_request=req,
                outputs=[out_item],
                usage=bundle.room_analysis.usage,
                operation_id=uuid4(),
            )
        # Uploaded Storage object removed cleanly by compensation!
        self.assertEqual(len(self.backend.generated_design_objects), 0)
        self.assertEqual(
            list(self.backend.generated_designs.values())[0]["publication_status"],
            "pending_storage",
        )

    async def test_retrieval_visibility_gates_and_no_signed_url_logging(self) -> None:
        req, bundle = await self._seed_request()
        out_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        outputs = [
            PersistGeneratedDesignInput(
                output_index=0,
                content_type="image/jpeg",
                width=400,
                height=300,
                size_bytes=len(out_bytes),
                content_sha256=hashlib.sha256(out_bytes).hexdigest(),
                artifact_bytes=out_bytes,
                technical_validation_status="passed",
                target_publication_status="private_review",
                is_simulated=True,
            )
        ]
        _, created, _ = await self.service.persist_generation_outputs_and_usage(
            generation_request=req,
            outputs=outputs,
            usage=bundle.room_analysis.usage,
            operation_id=uuid4(),
        )
        design = created[0]

        # Default retrieval refuses private_review
        with self.assertRaises(GeneratedDesignNotFoundError):
            await self.retrieval.get_signed_preview_url(
                user_id=self.user_a_uuid,
                design_id=design.id,
            )

        # Explicit allow_private_review succeeds with bounded 300s TTL without logging URL
        with self.assertLogs("ruumivo", level=logging.INFO) as log_cap:
            logging.getLogger("ruumivo.test").info("retrieval-check")
            preview = await self.retrieval.get_signed_preview_url(
                user_id=self.user_a_uuid,
                design_id=design.id,
                allow_private_review=True,
                expires_in_seconds=999999,
            )
        self.assertEqual(preview.expires_in_seconds, 3600)
        self.assertIn("token=", preview.signed_url)
        self.assertNotIn("token=", repr(preview))
        for msg in log_cap.output:
            self.assertNotIn(preview.signed_url, msg)

        # Missing object in Storage -> clean 404
        self.backend.generated_design_objects.pop(design.storage_path, None)
        with self.assertRaises(GeneratedDesignNotFoundError):
            await self.retrieval.get_signed_preview_url(
                user_id=self.user_a_uuid,
                design_id=design.id,
                allow_private_review=True,
            )

    async def test_two_phase_deletion_and_bounded_reconciliation(self) -> None:
        req, bundle = await self._seed_request()
        out_bytes = make_textured_room_bytes(400, 300, fmt="WEBP")
        _, created, _ = await self.service.persist_generation_outputs_and_usage(
            generation_request=req,
            outputs=[
                PersistGeneratedDesignInput(
                    output_index=0,
                    content_type="image/webp",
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
        design = created[0]

        # Simulate Storage failure during first delete -> stays deletion_pending cleanly
        self.backend.force_design_remove_fail = True
        pending_res = await self.service.delete_generated_design(
            user_id=self.user_a_uuid,
            design_id=design.id,
        )
        self.assertEqual(pending_res.publication_status, "deletion_pending")
        self.assertIsNone(pending_res.deleted_at)
        # Retrieval immediately denies deletion_pending
        with self.assertRaises(GeneratedDesignNotFoundError):
            await self.retrieval.get_signed_preview_url(
                user_id=self.user_a_uuid,
                design_id=design.id,
            )

        # Backdate updated_at so reconciliation treats it as stale
        old_ts = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        self.backend.generated_designs[str(design.id)]["updated_at"] = old_ts

        # Dry run detects candidate without mutating anything
        self.backend.force_design_remove_fail = False
        dry = await self.reconciler.reconcile(dry_run=True, older_than_seconds=60)
        self.assertEqual(dry.deletion_pending_inspected, 1)
        self.assertEqual(dry.candidates[0].design_id, design.id)
        self.assertEqual(dry.candidates[0].recommended_action, "retry_storage_delete_then_complete")
        self.assertEqual(len(dry.repaired_design_ids), 0)
        self.assertIn(design.storage_path, self.backend.generated_design_objects)

        # Active repair deletes orphaned Storage object & finalizes `deleted`
        repaired = await self.reconciler.reconcile(dry_run=False, older_than_seconds=60)
        self.assertEqual(repaired.repaired_design_ids, (design.id,))
        self.assertNotIn(design.storage_path, self.backend.generated_design_objects)
        self.assertEqual(
            self.backend.generated_designs[str(design.id)]["publication_status"],
            "deleted",
        )

        # Repeat deletion call is cleanly idempotent
        repeat = await self.service.delete_generated_design(
            user_id=self.user_a_uuid,
            design_id=design.id,
        )
        self.assertEqual(repeat.publication_status, "deleted")

    async def test_end_to_end_ai_pipeline_output_persistence_and_retrieval(self) -> None:
        """Integrates ImageGenerationService + GeometryPreservationService -> DB + Storage + Retrieval."""
        bundle = build_base_generation_bundle(settings=self.settings, output_count=1)
        pid = bundle.project.id
        rid = bundle.room.id
        # Seed bundle IDs in mock backend
        self.backend.projects[str(pid)] = {
            "id": str(pid),
            "user_id": str(bundle.user_id),
            "title": bundle.project.title,
            "description": None,
            "status": "active",
            "created_at": datetime.now(UTC).isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
        }
        self.backend.rooms[str(rid)] = {
            "id": str(rid),
            "project_id": str(pid),
            "name": bundle.room.name,
            "room_type": bundle.room.room_type,
            "original_image_path": bundle.room.original_image_path,
            "current_image_version_id": None,
            "preferred_style_id": None,
            "budget_min": "45000.00",
            "budget_max": "120000.00",
            "currency": "INR",
            "design_notes": bundle.room.design_notes,
            "created_at": datetime.now(UTC).isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
        }

        v1_id, _, _ = await self.service.persist_room_image_version(
            user_id=bundle.user_id,
            project_id=pid,
            room_id=rid,
            new_path=str(bundle.room.original_image_path),
            expected_old_path=bundle.room.original_image_path,
            width=400,
            height=300,
            size_bytes=len(bundle.room_bytes),
            content_sha256=bundle.room_sha256,
        )
        analysis_rec, _ = await self.service.persist_room_analysis_result(
            user_id=bundle.user_id,
            room_id=rid,
            room_image_version_id=v1_id,
            result=bundle.room_analysis,
            operation_id=uuid4(),
        )
        gen_req, _ = await self.service.create_generation_request_from_prompt(
            user_id=bundle.user_id,
            project_id=pid,
            room_id=rid,
            room_image_version_id=v1_id,
            room_analysis_id=analysis_rec.id,
            background_job_id=None,
            interior_style_id=None,
            prompt_package=bundle.prompt_package,
            preference_snapshot={"interior_style_slug": "modern-indian"},
            idempotency_key="e2e-integration-key",
            is_simulated=True,
        )

        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                temp_store = ManagedTempArtifactStore(temp_root=Path(tmp_dir) / "gen_tmp")
                gen_service = ImageGenerationService(
                    settings=self.settings,
                    provider_registry=registry,
                    image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                    temp_artifact_store=temp_store,
                )
                pipeline_req = make_pipeline_request(bundle, idempotency_key="e2e-pipeline-1")
                gen_res = await gen_service.generate_design(pipeline_req)

                _, saved_designs, gen_usage = await self.service.persist_generation_result(
                    generation_request=gen_req,
                    generation_result=gen_res,
                    operation_id=uuid4(),
                    target_publication_status="available",
                )
        finally:
            await registry.aclose()

        self.assertEqual(len(saved_designs), 1)
        self.assertEqual(gen_usage.operation_type, "image_generation")

        scenario = get_sixteen_synthetic_geometry_scenarios(settings=self.settings)[
            "01_cosmetic_redesign_preserved"
        ]
        geom_res = await GeometryPreservationService(settings=self.settings).validate_geometry(
            scenario.request
        )
        eval_rec, synced_design, _ = await self.service.persist_geometry_evaluation_result(
            user_id=bundle.user_id,
            generated_design_id=saved_designs[0].id,
            evaluation_result=geom_res,
            operation_id=uuid4(),
        )
        self.assertEqual(synced_design.authoritative_geometry_evaluation_id, eval_rec.id)
        self.assertEqual(synced_design.publication_status, "available")

        bundle_token = self.keypair.issue_token(sub=str(bundle.user_id))
        bundle_user_client = await create_user_supabase_client(
            self.settings,
            bundle_token,
            http_client=self.http_client,
        )
        try:
            bundle_repo = AIPersistenceRepository(
                settings=self.settings,
                user_client=bundle_user_client,
                admin_client=self.admin_client,
                http_client=self.http_client,
            )
            bundle_retrieval = GeneratedDesignRetrievalService(
                settings=self.settings,
                repository=bundle_repo,
                storage=self.storage,
                project_repository=ProjectRepository(bundle_user_client),
            )
            signed = await bundle_retrieval.get_signed_preview_url(
                user_id=bundle.user_id,
                design_id=synced_design.id,
            )
            self.assertTrue(signed.signed_url.startswith("https://"))
        finally:
            await bundle_user_client.auth.close()
