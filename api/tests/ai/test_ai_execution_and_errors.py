"""Tests for deterministic AI execution, error classification, retries, logging, worker compat, and health isolation."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import unittest

import httpx
from PIL import Image

from app.ai.contracts import ImageGenerationRequest, VisionAnalysisRequest
from app.ai.errors import (
    AIAuthenticationFailedError,
    AIContentRejectedError,
    AIInvalidInputError,
    AIInvalidResponseError,
    AIOutcomeUnknownError,
    AIProviderUnavailableError,
    AIRateLimitedError,
    AIRequestTimeoutError,
    classify_http_status_error,
    classify_http_transport_error,
)
from app.ai.media import validate_trusted_input_image
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.main import create_application
from tests.asgi_helpers import invoke_asgi


def _make_room_jpeg(width: int = 400, height: int = 300) -> bytes:
    img = Image.new("RGB", (width, height), color=(238, 232, 222))
    try:
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        return buf.getvalue()
    finally:
        img.close()


class AIExecutionAndErrorTests(unittest.IsolatedAsyncioTestCase):
    """Covers normalized responses, missing usage, retries, uncertain outcomes, logging, and health isolation."""

    def setUp(self) -> None:
        self.base_kwargs: dict[str, object] = {
            "env_file": None,
            "app_env": "testing",
            "ai_enabled": True,
            "ai_test_adapters_enabled": True,
            "ai_vision_provider": "deterministic_test",
            "ai_vision_model": "ruumivo-test-vision-v1",
            "ai_image_provider": "deterministic_test",
            "ai_image_model": "ruumivo-test-image-v1",
            "ai_max_output_images": 2,
        }
        self.settings = get_settings(**self.base_kwargs)
        self.room_image = validate_trusted_input_image(_make_room_jpeg(), settings=self.settings)

    def tearDown(self) -> None:
        configure_logging(level=logging.INFO, app_env="testing")

    def _build_vision_req(self, *, request_id: str = "req-vis-001", timeout: float = 5.0) -> VisionAnalysisRequest:
        return VisionAnalysisRequest(
            request_id=request_id,
            image=self.room_image,
            instructions="Identify room category and immovable structural constraints.",
            response_json_schema={
                "type": "object",
                "properties": {"detected_room_type": {"type": "string"}},
            },
            model_id="ruumivo-test-vision-v1",
            timeout_seconds=timeout,
        )

    def _build_image_req(
        self,
        *,
        request_id: str = "req-img-001",
        output_count: int = 1,
        timeout: float = 5.0,
    ) -> ImageGenerationRequest:
        return ImageGenerationRequest(
            request_id=request_id,
            reference_image=self.room_image,
            instructions="Transform upholstery to Modern Indian warm cane and linen.",
            model_id="ruumivo-test-image-v1",
            output_count=output_count,
            aspect_ratio="4:3",
            timeout_seconds=timeout,
        )

    async def test_valid_vision_and_image_normalization_and_missing_usage_handling(self) -> None:
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")
        vision_provider = registry.get_vision_provider()
        image_provider = registry.get_image_generation_provider()

        vis_res = await vision_provider.analyze_room(self._build_vision_req())
        self.assertTrue(vis_res.is_simulated)
        self.assertEqual(vis_res.provider, "deterministic_test")
        self.assertEqual(vis_res.model_id, "ruumivo-test-vision-v1")
        self.assertEqual(vis_res.structured_output["detected_room_type"], "living_room")
        self.assertEqual(vis_res.usage.usage_status, "reported")
        self.assertEqual(vis_res.usage.input_tokens, 1500)
        self.assertEqual(vis_res.usage.output_tokens, 220)

        img_res = await image_provider.generate_design(self._build_image_req(output_count=2))
        self.assertTrue(img_res.is_simulated)
        self.assertEqual(len(img_res.images), 2)
        self.assertEqual((img_res.images[0].width, img_res.images[0].height), (512, 384))
        self.assertEqual(img_res.usage.image_count, 2)
        self.assertEqual(img_res.usage.usage_status, "reported")
        durable = img_res.usage.to_durable_record()
        self.assertTrue(durable["is_cost_estimate"])
        self.assertTrue(durable["is_simulated"])

        # Missing usage telemetry must stay None/unknown (never fabricated zeroes)
        missing_reg = AIProviderRegistry(self.settings, test_simulation_mode="missing_usage")
        vis_missing = await missing_reg.get_vision_provider().analyze_room(self._build_vision_req())
        img_missing = await missing_reg.get_image_generation_provider().generate_design(
            self._build_image_req()
        )
        self.assertEqual(vis_missing.usage.usage_status, "unknown")
        self.assertIsNone(vis_missing.usage.input_tokens)
        self.assertIsNone(vis_missing.usage.output_tokens)
        self.assertIsNone(vis_missing.usage.estimated_cost_usd)
        self.assertEqual(img_missing.usage.usage_status, "unknown")
        self.assertIsNone(img_missing.usage.image_count)

    async def test_simulated_faults_and_uncertain_billable_retry_prevention(self) -> None:
        # Even when ai_max_retries=3, uncertain timeout/5xx/unknown errors MUST NOT double-call!
        retry_settings = get_settings(**(self.base_kwargs | {"ai_max_retries": 3}))

        fault_expectations: list[tuple[str, type[Exception], str]] = [
            ("malformed_json", AIInvalidResponseError, "AI_INVALID_RESPONSE"),
            ("schema_mismatch", AIInvalidResponseError, "AI_INVALID_RESPONSE"),
            ("auth_failed", AIAuthenticationFailedError, "AI_AUTHENTICATION_FAILED"),
            ("rate_limited", AIRateLimitedError, "AI_RATE_LIMITED"),
            ("content_rejected", AIContentRejectedError, "AI_CONTENT_REJECTED"),
            ("outcome_unknown", AIOutcomeUnknownError, "AI_OUTCOME_UNKNOWN"),
            ("provider_unavailable_uncertain", AIProviderUnavailableError, "AI_PROVIDER_UNAVAILABLE"),
        ]
        for mode, exc_cls, code in fault_expectations:
            with self.subTest(mode=mode):
                reg = AIProviderRegistry(retry_settings, test_simulation_mode=mode)  # type: ignore[arg-type]
                provider = reg.get_vision_provider()
                with self.assertRaises(exc_cls) as ctx:
                    await provider.analyze_room(self._build_vision_req())
                self.assertEqual(ctx.exception.error_code.value, code)  # type: ignore[attr-defined]
                if mode in ("outcome_unknown", "provider_unavailable_uncertain"):
                    # Critical: uncertain billable errors invoke provider ONCE (no blind duplicate charge)
                    self.assertEqual(provider.invocation_count, 1)  # type: ignore[attr-defined]
                    self.assertTrue(ctx.exception.outcome_uncertain)  # type: ignore[attr-defined]

        # Timeout classification is uncertain and does not retry cleanly even with ai_max_retries=3
        timeout_reg = AIProviderRegistry(retry_settings, test_simulation_mode="timeout_uncertain")
        timeout_img_provider = timeout_reg.get_image_generation_provider()
        with self.assertRaises(AIRequestTimeoutError) as t_ctx:
            await timeout_img_provider.generate_design(self._build_image_req(timeout=0.05))
        self.assertEqual(t_ctx.exception.error_code.value, "AI_REQUEST_TIMEOUT")
        self.assertTrue(t_ctx.exception.outcome_uncertain)
        self.assertFalse(t_ctx.exception.safe_to_auto_retry)
        self.assertEqual(timeout_img_provider.invocation_count, 1)  # type: ignore[attr-defined]

        # Safe pre-execution 429 retry works cleanly ONLY when ai_max_retries > 0
        rate_ok_reg = AIProviderRegistry(
            get_settings(**(self.base_kwargs | {"ai_max_retries": 1})),
            test_simulation_mode="rate_limited_then_succeed",
        )
        rate_img_provider = rate_ok_reg.get_image_generation_provider()
        retried_res = await rate_img_provider.generate_design(self._build_image_req())
        self.assertEqual(retried_res.status, "succeeded")
        self.assertEqual(rate_img_provider.invocation_count, 2)  # type: ignore[attr-defined]

        # Corrupt / oversized generated bytes raise AIInvalidResponseError
        for bad_img_mode in ("corrupt_output", "oversized_output"):
            with self.subTest(bad_img_mode=bad_img_mode):
                bad_img_reg = AIProviderRegistry(self.settings, test_simulation_mode=bad_img_mode)  # type: ignore[arg-type]
                with self.assertRaises(AIInvalidResponseError):
                    await bad_img_reg.get_image_generation_provider().generate_design(
                        self._build_image_req()
                    )

    def test_http_transport_and_status_error_classifiers(self) -> None:
        conn_err = classify_http_transport_error(
            httpx.ConnectError("refused"),
            provider="stub",
            model_id="stub-1",
            request_dispatched=False,
        )
        self.assertIsInstance(conn_err, AIProviderUnavailableError)
        self.assertTrue(conn_err.safe_to_auto_retry)

        read_timeout = classify_http_transport_error(
            httpx.ReadTimeout("timed out"),
            provider="stub",
            model_id="stub-1",
            request_dispatched=True,
        )
        self.assertIsInstance(read_timeout, AIRequestTimeoutError)
        self.assertTrue(read_timeout.outcome_uncertain)
        self.assertFalse(read_timeout.safe_to_auto_retry)

        self.assertIsInstance(
            classify_http_status_error(401, provider="stub", model_id="m1"),
            AIAuthenticationFailedError,
        )
        self.assertIsInstance(
            classify_http_status_error(429, provider="stub", model_id="m1", retry_after_seconds=12.0),
            AIRateLimitedError,
        )
        self.assertIsInstance(
            classify_http_status_error(422, provider="stub", model_id="m1"),
            AIInvalidInputError,
        )

    async def test_observability_logs_never_leak_secrets_prompts_or_images(self) -> None:
        secret_key = "sk-never-appear-in-logs-999"
        secret_prompt_marker = "CONFIDENTIAL_USER_SOFA_NOTE_DO_NOT_LOG"
        log_settings = get_settings(
            **(
                self.base_kwargs
                | {
                    "ai_vision_api_key": secret_key,
                    "ai_image_api_key": secret_key,
                }
            )
        )
        stream = io.StringIO()
        configure_logging(level=logging.INFO, app_env="testing", stream=stream)

        reg = AIProviderRegistry(log_settings, test_simulation_mode="succeed")
        req = VisionAnalysisRequest(
            request_id="req-audit-log-1",
            image=self.room_image,
            instructions=f"Design brief with {secret_prompt_marker}",
            response_json_schema={"type": "object", "properties": {"a": {"type": "string"}}},
            model_id="ruumivo-test-vision-v1",
            timeout_seconds=5.0,
        )
        await reg.get_vision_provider().analyze_room(req)
        log_text = stream.getvalue()

        self.assertIn("ai_operation operation=vision_analysis", log_text)
        self.assertIn("provider=deterministic_test", log_text)
        self.assertIn("model=ruumivo-test-vision-v1", log_text)
        self.assertIn("ai_request_id=req-audit-log-1", log_text)
        self.assertIn("status=succeeded", log_text)
        self.assertNotIn(secret_key, log_text)
        self.assertNotIn(secret_prompt_marker, log_text)
        self.assertNotIn("simulated://", log_text)

    def test_worker_runner_compatibility_without_http_session_or_jwt(self) -> None:
        # Simulates isolated RQ worker execution via synchronous asyncio.Runner (as in app.jobs.worker).
        registry = AIProviderRegistry(self.settings, test_simulation_mode="succeed")

        async def _worker_step() -> tuple[str, int]:
            try:
                vis = await registry.get_vision_provider().analyze_room(self._build_vision_req())
                img = await registry.get_image_generation_provider().generate_design(
                    self._build_image_req()
                )
                return vis.provider_request_id or "", len(img.images)
            finally:
                await registry.aclose()

        with asyncio.Runner() as runner:
            req_id, count = runner.run(_worker_step())

        self.assertTrue(req_id.startswith("sim-vis-"))
        self.assertEqual(count, 1)

    def test_existing_fastapi_health_works_normally_when_ai_disabled(self) -> None:
        disabled_settings = get_settings(env_file=None, app_env="testing", ai_enabled=False)
        app = create_application(disabled_settings)
        status_code, _, body = asyncio.run(invoke_asgi(app, "GET", "/api/v1/health"))
        self.assertEqual(status_code, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
