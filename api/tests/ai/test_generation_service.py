"""Tests ImageGenerationService end-to-end orchestration, retries, temp lifecycle, and worker compat."""

from __future__ import annotations

import asyncio
from pathlib import Path
import stat
import tempfile
import unittest

from app.ai.capabilities import create_default_capability_registry
from app.ai.errors import (
    AIAuthenticationFailedError,
    AIConfigurationInvalidError,
    AIContentRejectedError,
    AIInvalidResponseError,
    AIOutcomeUnknownError,
    AIProviderUnavailableError,
    AIRateLimitedError,
    AIRequestTimeoutError,
)
from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.schemas import GENERATION_DISCLAIMER, GENERATION_PIPELINE_SCHEMA_VERSION
from app.ai.generation.service import ImageGenerationService
from app.ai.providers.test_adapters import SimulationMode
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.core.errors import ImageStateConflictError
from app.main import create_application
from tests.ai.generation_fixtures import (
    FixtureResponseImageProvider,
    InMemoryGenerationImageSource,
    build_base_generation_bundle,
    get_sixteen_synthetic_generation_fixtures,
    make_pipeline_request,
    make_textured_room_bytes,
)
from tests.asgi_helpers import invoke_asgi


class ImageGenerationServiceTests(unittest.IsolatedAsyncioTestCase):
    """Covers deterministic generation, fault non-retry, artifact cleanup, workers, and health."""

    def setUp(self) -> None:
        self.base_kwargs: dict[str, object] = {
            "env_file": None,
            "app_env": "testing",
            "ai_enabled": True,
            "ai_generation_enabled": True,
            "ai_test_adapters_enabled": True,
            "ai_image_provider": "deterministic_test",
            "ai_image_model": "ruumivo-test-image-v1",
            "ai_max_output_images": 3,
        }
        self.settings = get_settings(**self.base_kwargs)
        self.fixtures = get_sixteen_synthetic_generation_fixtures()

    async def test_end_to_end_single_and_multi_output_generation_with_provenance(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings, output_count=3)
        req = make_pipeline_request(bundle, seed=108, idempotency_key="idem-multi-001")
        image_source = InMemoryGenerationImageSource(bundle.room_bytes)
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                temp_root = Path(tmp_dir) / "gen_tmp"
                store = ManagedTempArtifactStore(temp_root=temp_root)
                service = ImageGenerationService(
                    settings=self.settings,
                    provider_registry=registry,
                    image_source=image_source,
                    temp_artifact_store=store,
                )
                result = await service.generate_design(req)

                self.assertEqual(result.schema_version, GENERATION_PIPELINE_SCHEMA_VERSION)
                self.assertEqual(result.status, "succeeded")
                self.assertEqual(result.geometry_validation_status, "not_evaluated")
                self.assertEqual(result.disclaimer, GENERATION_DISCLAIMER)
                self.assertEqual(len(result.outputs), 3)
                self.assertEqual(image_source.read_calls, 1)

                # Provenance binds prompt/analysis/photo hashes & simulated disclosure cleanly.
                self.assertTrue(result.provenance.is_simulated)
                self.assertTrue(result.provenance.is_ephemeral_only)
                self.assertEqual(result.provenance.source_image_sha256, bundle.room_sha256)
                self.assertEqual(
                    result.provenance.prompt_reproducibility_sha256,
                    bundle.prompt_package.provenance.reproducibility_sha256,
                )
                self.assertEqual(result.provenance.idempotency_key, "idem-multi-001")
                self.assertEqual(result.provenance.output_count_requested, 3)
                self.assertEqual(result.provenance.output_count_returned, 3)
                self.assertEqual(result.usage.image_count, 3)

                # Temporary run directory was cleaned up completely after completion.
                self.assertEqual(list(temp_root.iterdir()), [])
        finally:
            await registry.aclose()

    async def test_detects_stale_photo_replacement_midflight_before_provider_call(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        mutated_bytes = make_textured_room_bytes(400, 300, fmt="JPEG", color_b=(120, 45, 45))
        image_source = InMemoryGenerationImageSource(mutated_bytes)

        cap = create_default_capability_registry().require(
            operation="image_generation",
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        fake_provider = FixtureResponseImageProvider(
            capability=cap,
            payload_factory=lambda req: self.fixtures["01_single_jpeg_ok"]["response"],
        )
        registry = AIProviderRegistry(
            self.settings,
            image_factories={"deterministic_test": lambda cfg, c: fake_provider},
        )
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=image_source,
            )
            with self.assertRaises(ImageStateConflictError):
                await service.generate_design(make_pipeline_request(bundle))
            self.assertEqual(fake_provider.invocation_count, 0)
        finally:
            await registry.aclose()

    async def test_uncertain_failures_never_auto_retry_and_missing_usage_honestly_reported(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        retry_settings = get_settings(**{**self.base_kwargs, "ai_max_retries": 2})

        fault_expectations: list[tuple[SimulationMode, type[Exception], bool]] = [
            ("timeout_uncertain", AIRequestTimeoutError, True),
            ("outcome_unknown", AIOutcomeUnknownError, True),
            ("provider_unavailable_uncertain", AIProviderUnavailableError, True),
            ("content_rejected", AIContentRejectedError, False),
            ("auth_failed", AIAuthenticationFailedError, False),
            ("rate_limited", AIRateLimitedError, False),
            ("oversized_output", AIInvalidResponseError, False),
            ("corrupt_output", AIInvalidResponseError, False),
        ]

        for mode, exc_cls, assert_single_attempt in fault_expectations:
            with self.subTest(mode=mode):
                reg = AIProviderRegistry(retry_settings, test_simulation_mode=mode)
                try:
                    service = ImageGenerationService(
                        settings=retry_settings,
                        provider_registry=reg,
                        image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                    )
                    with self.assertRaises(exc_cls):
                        await service.generate_design(
                            make_pipeline_request(
                                bundle,
                                timeout_seconds=0.5 if mode == "rate_limited" else 0.05,
                            )
                        )
                    if assert_single_attempt:
                        provider = reg.get_image_generation_provider()
                        self.assertEqual(provider.invocation_count, 1)  # type: ignore[attr-defined]
                finally:
                    await reg.aclose()

        # Missing usage metadata succeeds and keeps usage_status="unknown"
        reg_missing = AIProviderRegistry(self.settings, test_simulation_mode="missing_usage")
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=reg_missing,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
            )
            res = await service.generate_design(make_pipeline_request(bundle))
            self.assertEqual(res.usage.usage_status, "unknown")
            self.assertIsNone(res.usage.image_count)
        finally:
            await reg_missing.aclose()

    async def test_temp_artifact_store_permissions_path_guards_and_failure_cleanup(self) -> None:
        # Reject static web/repo directories cleanly
        repo_web_path = Path(__file__).resolve().parents[3] / "tmp_forbidden"
        with self.assertRaises(AIConfigurationInvalidError):
            ManagedTempArtifactStore(temp_root=repo_web_path)

        bundle = build_base_generation_bundle(settings=self.settings)
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir) / "secure_stage"
            store = ManagedTempArtifactStore(temp_root=temp_root)

            # Permission check inside active run & explicit cleanup after exception
            with store.open_run(run_token="secret-ignore-path") as run_handle:
                written = run_handle.write_artifact(
                    output_index=0,
                    content_type="image/jpeg",
                    data=b"abc123",
                )
                self.assertEqual(stat.S_IMODE(temp_root.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(run_handle.run_dir.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(written.path.stat().st_mode), 0o600)
            self.assertEqual(list(temp_root.iterdir()), [])

            # Cleanup guaranteed when output validation raises mid-pipeline
            cap = create_default_capability_registry().require(
                operation="image_generation",
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
            )
            bad_provider = FixtureResponseImageProvider(
                capability=cap,
                payload_factory=lambda req: self.fixtures["10_blank_uniform_invalid"]["response"],
            )
            reg = AIProviderRegistry(
                self.settings,
                image_factories={"deterministic_test": lambda cfg, c: bad_provider},
            )
            try:
                service = ImageGenerationService(
                    settings=self.settings,
                    provider_registry=reg,
                    image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                    temp_artifact_store=store,
                )
                with self.assertRaises(AIInvalidResponseError):
                    await service.generate_design(make_pipeline_request(bundle))
                self.assertEqual(list(temp_root.iterdir()), [])
            finally:
                await reg.aclose()

    def test_worker_asyncio_runner_execution_and_health_isolation_when_disabled(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        registry = AIProviderRegistry(self.settings)
        service = ImageGenerationService(
            settings=self.settings,
            provider_registry=registry,
            image_source=InMemoryGenerationImageSource(bundle.room_bytes),
        )

        async def _worker_task() -> str:
            try:
                out = await service.generate_design(make_pipeline_request(bundle))
                return out.provenance.source_image_sha256
            finally:
                await registry.aclose()

        with asyncio.Runner() as runner:
            sha = runner.run(_worker_task())
        self.assertEqual(sha, bundle.room_sha256)

        # Verify unrelated health endpoint stays unaffected while AI_GENERATION_ENABLED=false
        disabled_settings = get_settings(env_file=None, app_env="testing")
        app = create_application(disabled_settings)
        status_code, _headers, body = asyncio.run(
            invoke_asgi(app, method="GET", path="/api/v1/health")
        )
        self.assertEqual(status_code, 200)
        self.assertIn(b"ok", body)
