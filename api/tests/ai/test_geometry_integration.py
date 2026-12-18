"""Integration tests wiring GeometryPreservationService with ImageGenerationService and workers."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import unittest

from app.ai.capabilities import create_default_capability_registry
from app.ai.contracts import GeneratedImageArtifact, ImageGenerationResponse
from app.ai.generation.service import ImageGenerationService
from app.ai.geometry_preservation.schemas import GeneratedImageObservations
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.schemas import VisionRoomAnalysisOutput
from app.ai.usage import build_usage_metadata
from app.core.config import get_settings
from tests.ai.generation_fixtures import (
    FixtureResponseImageProvider,
    InMemoryGenerationImageSource,
    make_pipeline_request,
    make_textured_room_bytes,
)
from tests.ai.geometry_fixtures import get_sixteen_synthetic_geometry_scenarios


class GeometryPipelineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Verifies end-to-end ImageGenerationService + GeometryPreservationService integration."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_max_output_images=1,
        )
        self.capability = create_default_capability_registry().require(
            operation="image_generation",
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        self.scenarios = get_sixteen_synthetic_geometry_scenarios(self.settings)

    def _build_matching_generation_service(
        self,
        *,
        out_bytes: bytes,
        width: int,
        height: int,
        bundle,
    ):
        fake_provider = FixtureResponseImageProvider(
            capability=self.capability,
            payload_factory=lambda req: ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="geom-int-req-001",
                images=(
                    GeneratedImageArtifact(
                        data=out_bytes,
                        content_type="image/jpeg",
                        width=width,
                        height=height,
                        size_bytes=len(out_bytes),
                        sha256=hashlib.sha256(out_bytes).hexdigest(),
                    ),
                ),
                usage=build_usage_metadata(
                    provider="deterministic_test",
                    model_id="ruumivo-test-image-v1",
                    operation_type="image_generation",
                    request_duration_ms=10,
                    image_count=1,
                    is_simulated=True,
                ),
                duration_ms=10,
                is_simulated=True,
            ),
        )
        registry = AIProviderRegistry(
            self.settings,
            image_factories={"deterministic_test": lambda cfg, c: fake_provider},
        )
        geom_service = GeometryPreservationService(settings=self.settings)
        gen_service = ImageGenerationService(
            settings=self.settings,
            provider_registry=registry,
            image_source=InMemoryGenerationImageSource(bundle.room_bytes),
            geometry_service=geom_service,
        )
        return registry, fake_provider, gen_service

    async def test_generation_integration_preserves_billable_result_across_accepted_rejected_and_not_evaluated(self) -> None:
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        gen_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        gen_sha = hashlib.sha256(gen_bytes).hexdigest()

        # 1. Accepted cosmetic redesign attaches geometry_validation_status="accepted"
        assert s01.observations is not None
        ok_obs = s01.observations.model_copy(update={"generated_output_identity": gen_sha})
        registry, provider, gen_service = self._build_matching_generation_service(
            out_bytes=gen_bytes, width=400, height=300, bundle=s01.bundle
        )
        try:
            ok_res = await gen_service.generate_design(
                make_pipeline_request(s01.bundle, request_id="req-int-ok"),
                generated_observations=ok_obs,
            )
            self.assertEqual(ok_res.status, "succeeded")
            self.assertEqual(ok_res.geometry_validation_status, "accepted")
            self.assertEqual(ok_res.structural_review_status, "accepted")
            assert ok_res.geometry_validation is not None
            self.assertEqual(ok_res.geometry_validation.acceptance_status, "accepted")

            # 2. Structural rejection retains generated result (no auto-retry/discard) and marks "rejected"
            bad_analysis_raw = copy.deepcopy(s01.observations.room_analysis.model_dump())  # type: ignore[union-attr]
            bad_analysis_raw["openings"] = []  # removed window + door!
            bad_obs = GeneratedImageObservations(
                generated_output_identity=gen_sha,
                observation_method="synthetic_fixture",
                is_simulated=True,
                room_analysis=VisionRoomAnalysisOutput.model_validate(bad_analysis_raw),
                image_width=400,
                image_height=300,
            )
            rej_res = await gen_service.generate_design(
                make_pipeline_request(s01.bundle, request_id="req-int-rej"),
                generated_observations=bad_obs,
            )
            self.assertEqual(rej_res.status, "succeeded")
            self.assertEqual(rej_res.geometry_validation_status, "rejected")
            self.assertEqual(rej_res.structural_review_status, "rejected")
            self.assertEqual(len(rej_res.outputs), 1)
            assert rej_res.geometry_validation is not None
            self.assertTrue(rej_res.geometry_validation.refinement_recommended)
            # Total provider invocations stayed 2 (zero automatic regeneration on geometry rejection)
            self.assertEqual(provider.invocation_count, 2)

            # 3. Running validation without observations yields not_evaluated cleanly
            uneval_res = await gen_service.generate_design(
                make_pipeline_request(s01.bundle, request_id="req-int-uneval"),
                run_geometry_validation=True,
            )
            self.assertEqual(uneval_res.status, "succeeded")
            self.assertEqual(uneval_res.geometry_validation_status, "not_evaluated")
        finally:
            await registry.aclose()

    def test_worker_asyncio_runner_execution_without_http_session(self) -> None:
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        geom_service = GeometryPreservationService(settings=self.settings)

        async def _worker_job() -> str:
            res = await geom_service.validate_geometry(s01.request)
            return res.acceptance_status

        with asyncio.Runner() as runner:
            status = runner.run(_worker_job())
        self.assertEqual(status, "accepted")
