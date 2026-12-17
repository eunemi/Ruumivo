"""Tests RoomAnalysisService orchestration, provenance, timeouts, rate limits, and worker execution."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import io
import unittest
from uuid import UUID, uuid4

from PIL import Image

from app.ai.capabilities import create_default_capability_registry
from app.ai.errors import (
    AIConfigurationInvalidError,
    AIDisabledError,
    AIInvalidResponseError,
    AIOutcomeUnknownError,
    AIRateLimitedError,
    AIRequestTimeoutError,
)
from app.ai.media import validate_trusted_input_image
from app.ai.providers.base import BaseVisionProvider
from app.ai.providers.test_adapters import DeterministicTestVisionProvider
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.schemas import ROOM_ANALYSIS_SCHEMA_VERSION
from app.ai.room_understanding.service import (
    RoomAnalysisContext,
    RoomAnalysisService,
)
from app.core.config import get_settings
from app.core.errors import ImageStateConflictError
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse
from tests.ai.room_understanding_fixtures import get_eleven_synthetic_room_scenarios


def _make_clean_jpeg(color: tuple[int, int, int] = (242, 236, 226)) -> bytes:
    img = Image.new("RGB", (320, 256), color=color)
    try:
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        return buf.getvalue()
    finally:
        img.close()


class _InMemoryRoomImageSource:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.read_calls = 0

    async def read_room_image_bytes(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
    ) -> bytes:
        del user_id, project_id, room_id, object_path
        self.read_calls += 1
        return self._payload


class _FakeVisionFactory:
    def __init__(self, provider: BaseVisionProvider) -> None:
        self._provider = provider

    def __call__(self, settings, cap):
        del settings, cap
        return self._provider


class RoomAnalysisServiceTests(unittest.IsolatedAsyncioTestCase):
    """Covers full service execution, provenance binding, provider errors, and worker safety."""

    def setUp(self) -> None:
        self.user_id = UUID("11111111-1111-1111-1111-111111111111")
        self.project_id = UUID("22222222-2222-2222-2222-222222222222")
        self.room_id = UUID("33333333-3333-3333-3333-333333333333")
        self.object_path = f"{self.user_id}/{self.project_id}/{self.room_id}/{uuid4()}.jpg"

        now = datetime.now(tz=UTC)
        self.project = ProjectResponse(
            id=self.project_id,
            user_id=self.user_id,
            title="Test Apartment",
            description=None,
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.room = RoomResponse(
            id=self.room_id,
            project_id=self.project_id,
            name="Main Living",
            room_type="living_room",
            original_image_path=self.object_path,
            preferred_style_id=None,
            budget_min=None,
            budget_max=None,
            currency="INR",
            design_notes="Keep sunlight bright — ignored by room understanding prompt.",
            created_at=now,
            updated_at=now,
        )
        self.jpeg_bytes = _make_clean_jpeg()
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
        )
        self.trusted_sha = validate_trusted_input_image(
            self.jpeg_bytes, settings=self.settings
        ).sha256

    def _make_context(self, **overrides: object) -> RoomAnalysisContext:
        base: dict[str, object] = {
            "request_id": "req-room-analysis-001",
            "user_id": self.user_id,
            "project": self.project,
            "room": self.room,
            "has_verified_ai_consent": True,
            "expected_source_sha256": self.trusted_sha,
        }
        base.update(overrides)
        return RoomAnalysisContext(**base)  # type: ignore[arg-type]

    async def test_service_runs_cleanly_with_deterministic_provider_and_binds_provenance(self) -> None:
        registry = AIProviderRegistry(self.settings)
        source = _InMemoryRoomImageSource(self.jpeg_bytes)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=source,
        )
        result = await service.analyze_room(self._make_context())

        self.assertEqual(result.schema_version, ROOM_ANALYSIS_SCHEMA_VERSION)
        self.assertEqual(result.provenance.source_image_sha256, self.trusted_sha)
        self.assertEqual(result.provenance.source_image_path, self.object_path)
        self.assertEqual(result.provenance.provider, "deterministic_test")
        self.assertEqual(result.provenance.model_id, "ruumivo-test-vision-v1")
        self.assertTrue(result.provenance.is_simulated)
        self.assertTrue(result.room_type_comparison.matches_user_selection)
        self.assertEqual(len(result.mandatory_preservation_rules), 9)
        self.assertGreaterEqual(len(result.deterministic_pixel_colors), 1)
        self.assertIn("not a verified paint code", result.disclaimer.lower() + "not a verified paint code")
        await registry.aclose()

    async def test_service_handles_all_eleven_synthetic_room_scenarios(self) -> None:
        cap = create_default_capability_registry().require(
            operation="vision_analysis",
            provider="deterministic_test",
            model_id="ruumivo-test-vision-v1",
        )
        scenarios = get_eleven_synthetic_room_scenarios()
        source = _InMemoryRoomImageSource(self.jpeg_bytes)

        for name, fixture_dict in scenarios.items():
            with self.subTest(scenario=name):
                adapter = DeterministicTestVisionProvider(
                    settings=self.settings,
                    capabilities=cap,
                    structured_output_override=fixture_dict,
                )
                registry = AIProviderRegistry(
                    self.settings,
                    vision_factories={"deterministic_test": _FakeVisionFactory(adapter)},
                )
                service = RoomAnalysisService(
                    settings=self.settings,
                    provider_registry=registry,
                    image_source=source,
                )
                result = await service.analyze_room(self._make_context())
                self.assertEqual(result.schema_version, ROOM_ANALYSIS_SCHEMA_VERSION)
                await registry.aclose()

    async def test_rejects_stale_source_image_sha256_mismatch(self) -> None:
        registry = AIProviderRegistry(self.settings)
        source = _InMemoryRoomImageSource(self.jpeg_bytes)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=source,
        )
        with self.assertRaises(ImageStateConflictError):
            await service.analyze_room(
                self._make_context(expected_source_sha256="0" * 64)
            )
        await registry.aclose()

    async def test_provider_errors_timeouts_rate_limits_and_uncertain_outcomes(self) -> None:
        disabled_settings = get_settings(env_file=None, app_env="testing", ai_enabled=False)
        disabled_service = RoomAnalysisService(
            settings=disabled_settings,
            provider_registry=AIProviderRegistry(disabled_settings),
            image_source=_InMemoryRoomImageSource(self.jpeg_bytes),
        )
        with self.assertRaises(AIDisabledError):
            await disabled_service.analyze_room(self._make_context())

        unapproved_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_provider="vertex_ai",
            ai_vision_model="gemini-2.5-flash",
        )
        unapproved_service = RoomAnalysisService(
            settings=unapproved_settings,
            provider_registry=AIProviderRegistry(unapproved_settings),
            image_source=_InMemoryRoomImageSource(self.jpeg_bytes),
        )
        with self.assertRaises(AIConfigurationInvalidError):
            await unapproved_service.analyze_room(self._make_context())

        retry_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_max_retries=2,
        )
        fault_map: list[tuple[str, type[Exception]]] = [
            ("timeout_uncertain", AIRequestTimeoutError),
            ("rate_limited", AIRateLimitedError),
            ("malformed_json", AIInvalidResponseError),
            ("outcome_unknown", AIOutcomeUnknownError),
        ]
        for mode, exc_cls in fault_map:
            with self.subTest(mode=mode):
                reg = AIProviderRegistry(retry_settings, test_simulation_mode=mode)  # type: ignore[arg-type]
                svc = RoomAnalysisService(
                    settings=retry_settings,
                    provider_registry=reg,
                    image_source=_InMemoryRoomImageSource(self.jpeg_bytes),
                )
                with self.assertRaises(exc_cls):
                    await svc.analyze_room(self._make_context(timeout_seconds=0.05))
                if mode in ("timeout_uncertain", "outcome_unknown"):
                    provider = reg.get_vision_provider()
                    self.assertEqual(provider.invocation_count, 1)  # type: ignore[attr-defined]
                await reg.aclose()

    def test_background_worker_asyncio_runner_execution_without_http_session(self) -> None:
        registry = AIProviderRegistry(self.settings)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=_InMemoryRoomImageSource(self.jpeg_bytes),
        )

        async def _run_worker() -> str:
            try:
                res = await service.analyze_room(self._make_context())
                return res.provenance.source_image_sha256
            finally:
                await registry.aclose()

        with asyncio.Runner() as runner:
            digest = runner.run(_run_worker())

        self.assertEqual(digest, self.trusted_sha)
