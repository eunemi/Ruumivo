"""Tests idempotency conflict/replay guards, uncertain locking, cancellation, timeout guard, and EXIF transpose."""

from __future__ import annotations

import asyncio
import hashlib
import io
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from app.ai.capabilities import create_default_capability_registry
from app.ai.contracts import (
    GeneratedImageArtifact,
    ImageGenerationRequest,
    ImageGenerationResponse,
)
from app.ai.errors import (
    AIInvalidResponseError,
    AIOutcomeUnknownError,
    AIRequestTimeoutError,
)
from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.idempotency import InMemoryGenerationIdempotencyStore
from app.ai.generation.service import ImageGenerationService
from app.ai.media import validate_generated_image_output
from app.ai.providers.base import BaseImageGenerationProvider
from app.ai.registry import AIProviderRegistry
from app.ai.usage import build_usage_metadata
from app.core.config import get_settings
from app.core.errors import IdempotencyConflictError
from app.jobs.lifecycle import TaskCancelledError
from tests.ai.generation_fixtures import (
    FixtureResponseImageProvider,
    InMemoryGenerationImageSource,
    build_base_generation_bundle,
    make_pipeline_request,
    make_textured_room_bytes,
)


class _SlowHangingImageProvider(BaseImageGenerationProvider):
    """Fake provider sleeping past timeout without using execute_bounded_ai_operation."""

    def __init__(self, *, capability) -> None:
        self.capabilities = capability
        self.invocation_count = 0

    async def generate_design(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        del request
        self.invocation_count += 1
        await asyncio.sleep(2.0)
        raise AssertionError("Should have timed out before returning.")


class _PausedInFlightImageProvider(BaseImageGenerationProvider):
    """Provider pausing on an asyncio Event to test concurrent duplicate submissions."""

    def __init__(self, *, capability) -> None:
        self.capabilities = capability
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.invocation_count = 0

    async def generate_design(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        self.invocation_count += 1
        self.entered.set()
        await self.release.wait()
        img_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        return ImageGenerationResponse(
            provider=request.model_id,
            model_id=request.model_id,
            provider_request_id="paused-req-001",
            images=(
                GeneratedImageArtifact(
                    data=img_bytes,
                    content_type="image/jpeg",
                    width=400,
                    height=300,
                    size_bytes=len(img_bytes),
                    sha256=hashlib.sha256(img_bytes).hexdigest(),
                ),
            ),
            usage=build_usage_metadata(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                operation_type="image_generation",
                request_duration_ms=5,
                image_count=1,
                is_simulated=True,
            ),
            duration_ms=5,
            is_simulated=True,
        )


class GenerationIdempotencyAndCancellationTests(unittest.IsolatedAsyncioTestCase):
    """Covers idempotent replay, payload conflict, concurrent lock, cancel, deadline, and orientation."""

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

    async def test_idempotent_replay_and_conflicting_key_reuse(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        source = InMemoryGenerationImageSource(bundle.room_bytes)
        store = InMemoryGenerationIdempotencyStore()

        img_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        fake_provider = FixtureResponseImageProvider(
            capability=self.capability,
            payload_factory=lambda req: ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="idem-prov-req-1",
                images=(
                    GeneratedImageArtifact(
                        data=img_bytes,
                        content_type="image/jpeg",
                        width=400,
                        height=300,
                        size_bytes=len(img_bytes),
                        sha256=hashlib.sha256(img_bytes).hexdigest(),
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
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=source,
                idempotency_store=store,
            )
            req_1 = make_pipeline_request(
                bundle, request_id="req-idem-1", idempotency_key="op-key-001", seed=42
            )
            first = await service.generate_design(req_1)
            self.assertEqual(fake_provider.invocation_count, 1)
            self.assertEqual(source.read_calls, 1)

            # Exact same idempotency_key + operation inputs returns cached result with 0 extra spend.
            req_replay = make_pipeline_request(
                bundle, request_id="req-idem-replay", idempotency_key="op-key-001", seed=42
            )
            replayed = await service.generate_design(req_replay)
            self.assertEqual(replayed.outputs[0].sha256, first.outputs[0].sha256)
            self.assertEqual(fake_provider.invocation_count, 1)
            self.assertEqual(source.read_calls, 1)

            # Different parameters under the same idempotency key fail cleanly with 409 conflict.
            req_conflict = make_pipeline_request(
                bundle, request_id="req-idem-conflict", idempotency_key="op-key-001", seed=99
            )
            with self.assertRaises(IdempotencyConflictError):
                await service.generate_design(req_conflict)
            self.assertEqual(fake_provider.invocation_count, 1)
        finally:
            await registry.aclose()

    async def test_concurrent_duplicate_submission_and_uncertain_outcome_lock(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        paused_provider = _PausedInFlightImageProvider(capability=self.capability)
        store = InMemoryGenerationIdempotencyStore()
        registry = AIProviderRegistry(
            self.settings,
            image_factories={"deterministic_test": lambda cfg, c: paused_provider},
        )
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                idempotency_store=store,
            )
            req = make_pipeline_request(bundle, request_id="req-conc-1", idempotency_key="conc-key-1")
            first_task = asyncio.create_task(service.generate_design(req))
            await paused_provider.entered.wait()

            dup_req = make_pipeline_request(bundle, request_id="req-conc-2", idempotency_key="conc-key-1")
            with self.assertRaises(IdempotencyConflictError):
                await service.generate_design(dup_req)

            paused_provider.release.set()
            res = await first_task
            self.assertEqual(res.status, "succeeded")
            self.assertEqual(paused_provider.invocation_count, 1)
        finally:
            await registry.aclose()

        # Uncertain provider timeout locks idempotency key against blind re-billing.
        slow_provider = _SlowHangingImageProvider(capability=self.capability)
        uncertain_store = InMemoryGenerationIdempotencyStore()
        slow_registry = AIProviderRegistry(
            self.settings,
            image_factories={"deterministic_test": lambda cfg, c: slow_provider},
        )
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=slow_registry,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                idempotency_store=uncertain_store,
            )
            req = make_pipeline_request(
                bundle,
                request_id="req-hang-1",
                idempotency_key="hang-key-1",
                timeout_seconds=0.05,
            )
            with self.assertRaises(AIRequestTimeoutError):
                await service.generate_design(req)
            self.assertEqual(slow_provider.invocation_count, 1)

            rec = uncertain_store.get_record(user_id=bundle.user_id, idempotency_key="hang-key-1")
            self.assertIsNotNone(rec)
            assert rec is not None
            self.assertEqual(rec.state, "uncertain")

            # Replaying the locked key raises AIOutcomeUnknownError instead of firing another call.
            with self.assertRaises(AIOutcomeUnknownError):
                await service.generate_design(req)
            self.assertEqual(slow_provider.invocation_count, 1)
        finally:
            await slow_registry.aclose()

    async def test_post_response_validation_failure_does_not_allow_duplicate_purchase(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        store = InMemoryGenerationIdempotencyStore()
        bad_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")

        # Return uniform white image after provider call -> fails quality validation cleanly.
        blank_img = Image.new("RGB", (400, 300), color=(250, 250, 250))
        try:
            buf = io.BytesIO()
            blank_img.save(buf, format="JPEG")
            blank_bytes = buf.getvalue()
        finally:
            blank_img.close()
        del bad_bytes

        bad_provider = FixtureResponseImageProvider(
            capability=self.capability,
            payload_factory=lambda req: ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="post-fail-req-99",
                images=(
                    GeneratedImageArtifact(
                        data=blank_bytes,
                        content_type="image/jpeg",
                        width=400,
                        height=300,
                        size_bytes=len(blank_bytes),
                        sha256=hashlib.sha256(blank_bytes).hexdigest(),
                    ),
                ),
                usage=build_usage_metadata(
                    provider="deterministic_test",
                    model_id="ruumivo-test-image-v1",
                    operation_type="image_generation",
                    request_duration_ms=8,
                    image_count=1,
                    is_simulated=True,
                ),
                duration_ms=8,
                is_simulated=True,
            ),
        )
        registry = AIProviderRegistry(
            self.settings,
            image_factories={"deterministic_test": lambda cfg, c: bad_provider},
        )
        try:
            service = ImageGenerationService(
                settings=self.settings,
                provider_registry=registry,
                image_source=InMemoryGenerationImageSource(bundle.room_bytes),
                idempotency_store=store,
            )
            req = make_pipeline_request(
                bundle, request_id="req-post-val-fail", idempotency_key="post-fail-key"
            )
            with self.assertRaises(AIInvalidResponseError):
                await service.generate_design(req)
            self.assertEqual(bad_provider.invocation_count, 1)

            with self.assertRaises(AIOutcomeUnknownError):
                await service.generate_design(req)
            self.assertEqual(bad_provider.invocation_count, 1)
        finally:
            await registry.aclose()

    async def test_cooperative_cancellation_saves_spend_and_cleans_temp_files(self) -> None:
        bundle = build_base_generation_bundle(settings=self.settings)
        store = InMemoryGenerationIdempotencyStore()
        source = InMemoryGenerationImageSource(bundle.room_bytes)
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                temp_root = Path(tmp_dir) / "cancel_stage"
                temp_store = ManagedTempArtifactStore(temp_root=temp_root)
                service = ImageGenerationService(
                    settings=self.settings,
                    provider_registry=registry,
                    image_source=source,
                    temp_artifact_store=temp_store,
                    idempotency_store=store,
                )

                # Pre-dispatch cancellation releases idempotency lock cleanly with 0 storage/provider calls.
                req = make_pipeline_request(
                    bundle, request_id="req-cancel-1", idempotency_key="cancel-key-1"
                )
                with self.assertRaises(TaskCancelledError):
                    await service.generate_design(req, is_cancelled=lambda: True)
                self.assertEqual(source.read_calls, 0)
                self.assertIsNone(
                    store.get_record(user_id=bundle.user_id, idempotency_key="cancel-key-1")
                )

                # Subsequent non-cancelled run with the same key succeeds cleanly.
                ok_res = await service.generate_design(req, is_cancelled=lambda: False)
                self.assertEqual(ok_res.status, "succeeded")
                self.assertEqual(source.read_calls, 1)

                # Cancellation triggered during staging still leaves zero orphaned files.
                calls = 0

                def _cancel_on_third_check() -> bool:
                    nonlocal calls
                    calls += 1
                    return calls >= 3

                req2 = make_pipeline_request(
                    bundle, request_id="req-cancel-2", idempotency_key="cancel-key-2"
                )
                with self.assertRaises(TaskCancelledError):
                    await service.generate_design(req2, is_cancelled=_cancel_on_third_check)
                self.assertEqual(list(temp_root.iterdir()), [])
        finally:
            await registry.aclose()

    def test_generated_output_exif_orientation_transposed_and_clean_bytes_preserved(self) -> None:
        # Build 400x300 JPEG with EXIF Orientation=6 (90 CW rotation -> upright 300x400)
        img = Image.new("RGB", (400, 300), color=(220, 200, 180))
        try:
            exif = Image.Exif()
            exif[0x0112] = 6  # Orientation tag
            exif[0x010F] = "TestCamera"
            buf = io.BytesIO()
            img.save(buf, format="JPEG", exif=exif.tobytes())
            exif_oriented_bytes = buf.getvalue()
        finally:
            img.close()

        normalized = validate_generated_image_output(
            exif_oriented_bytes,
            settings=self.settings,
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        self.assertEqual((normalized.width, normalized.height), (300, 400))

        # Clean bytes without EXIF preserve exact byte identity without unnecessary recompression.
        clean_bytes = make_textured_room_bytes(400, 300, fmt="JPEG", include_exif=False)
        clean_out = validate_generated_image_output(
            clean_bytes,
            settings=self.settings,
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        self.assertEqual(clean_out.data, clean_bytes)
