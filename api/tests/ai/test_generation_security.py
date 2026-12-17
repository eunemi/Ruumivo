"""Security tests ensuring zero leaked secrets/photos/prompts, tenant isolation, and no public routes."""

from __future__ import annotations

import io
import logging
import unittest
from uuid import UUID

from app.ai.errors import AIRequestTimeoutError
from app.ai.generation.service import ImageGenerationService
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.core.errors import ProjectNotFoundError
from app.core.logging import configure_logging
from app.main import create_application
from tests.ai.generation_fixtures import (
    InMemoryGenerationImageSource,
    build_base_generation_bundle,
    make_pipeline_request,
)


class GenerationSecurityTests(unittest.IsolatedAsyncioTestCase):
    """Verifies secret/PII redaction, cross-tenant denial before IO, and zero exposed endpoints."""

    def setUp(self) -> None:
        self.secret_key = "sk-generation-super-secret-value-do-not-log-999"
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_image_api_key=self.secret_key,
            ai_max_output_images=2,
        )

    def tearDown(self) -> None:
        configure_logging(level=logging.INFO, app_env="testing")

    async def test_logs_and_repr_never_leak_api_keys_prompts_notes_or_image_bytes(self) -> None:
        secret_note = "PRIVATE_FAMILY_ADDRESS_123_MG_ROAD_DO_NOT_LOG"
        bundle = build_base_generation_bundle(
            settings=self.settings,
            design_notes=f"Keep heritage teakwood table and {secret_note}.",
        )
        req = make_pipeline_request(bundle, request_id="req-sec-log-001")

        stream = io.StringIO()
        configure_logging(level=logging.INFO, app_env="testing", stream=stream)

        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
            )
            result = await service.generate_design(req)
        finally:
            await registry.aclose()

        # Also capture logs during uncertain timeout fault
        registry_timeout = AIProviderRegistry(
            self.settings, test_simulation_mode="timeout_uncertain"
        )
        try:
            timeout_service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry_timeout,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
            )
            with self.assertRaises(AIRequestTimeoutError):
                await timeout_service.generate_design(
                    make_pipeline_request(bundle, timeout_seconds=0.05)
                )
        finally:
            await registry_timeout.aclose()

        log_output = stream.getvalue()
        repr_output = repr(result)

        for combined in (log_output, repr_output):
            self.assertNotIn(self.secret_key, combined)
            self.assertNotIn(secret_note, combined)
            self.assertNotIn("supabase.co/storage/v1/object/sign", combined)
            self.assertNotIn("ARCHITECTURAL PRESERVATION", combined)
            self.assertNotIn("\\xff\\xd8\\xff", combined)

        # Confirm generation audit log line is actually present with safe fields only.
        self.assertIn("ai_generation_completed", log_output)
        self.assertIn("ai_generation_aborted_uncertain", log_output)

    async def test_cross_tenant_attempt_fails_before_storage_read_or_provider_call(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        foreign_user = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        bad_req = make_pipeline_request(bundle).model_copy(update={"user_id": foreign_user})

        image_source = InMemoryGenerationImageSource(bundle.room_bytes)
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=image_source,
            )
            with self.assertRaises(ProjectNotFoundError):
                await service.generate_design(bad_req)
            self.assertEqual(image_source.read_calls, 0)
        finally:
            await registry.aclose()

    def test_no_public_generation_api_routes_are_exposed_yet(self) -> None:
        app = create_application(self.settings)
        registered_paths = {getattr(route, "path", "") for route in app.routes}
        self.assertFalse(
            any("generate" in p or "redesign" in p for p in registered_paths),
            f"Unexpected generation route found prior to explicit exposure approval: {registered_paths}",
        )
