"""Tests for centralized AI configuration, credential redaction, and AIProviderRegistry gates."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.ai.capabilities import CapabilityRegistry, ModelCapabilitySpec
from app.ai.errors import (
    AIConfigurationInvalidError,
    AIDisabledError,
    AIModelUnsupportedError,
    sanitize_ai_error_detail,
)
from app.ai.providers.base import BaseImageGenerationProvider, BaseVisionProvider
from app.ai.registry import AIProviderRegistry
from app.core.config import get_settings


class _StubCredentialedVisionProvider(BaseVisionProvider):
    def __init__(self, settings, capabilities: ModelCapabilitySpec) -> None:
        del settings
        self.capabilities = capabilities
        self.closed = False

    async def analyze_room(self, request):  # pragma: no cover - factory resolution test only
        raise NotImplementedError

    async def aclose(self) -> None:
        self.closed = True


class _StubCredentialedImageProvider(BaseImageGenerationProvider):
    def __init__(self, settings, capabilities: ModelCapabilitySpec) -> None:
        del settings
        self.capabilities = capabilities
        self.closed = False

    async def generate_design(self, request):  # pragma: no cover - factory resolution test only
        raise NotImplementedError

    async def aclose(self) -> None:
        self.closed = True


class AIConfigAndRegistryTests(unittest.IsolatedAsyncioTestCase):
    """Verifies safe defaults, credential guards, production locks, and factory selection."""

    def test_ai_disabled_by_default_and_kill_switch_enforced(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            settings = get_settings(env_file=None)

        self.assertFalse(settings.ai_enabled)
        self.assertIsNone(settings.ai_vision_provider)
        self.assertIsNone(settings.ai_vision_model)
        self.assertIsNone(settings.ai_image_provider)
        self.assertIsNone(settings.ai_image_model)
        self.assertEqual(settings.ai_request_timeout_seconds, 120.0)
        self.assertEqual(settings.ai_max_retries, 0)
        self.assertEqual(settings.ai_max_input_image_bytes, 15728640)
        self.assertEqual(settings.ai_max_output_images, 1)
        self.assertFalse(settings.ai_live_tests_enabled)
        self.assertFalse(settings.ai_test_adapters_enabled)

        registry = AIProviderRegistry(settings)
        with self.assertRaises(AIDisabledError) as vis_ctx:
            registry.get_vision_provider()
        self.assertEqual(vis_ctx.exception.error_code.value, "AI_DISABLED")

        with self.assertRaises(AIDisabledError) as img_ctx:
            registry.get_image_generation_provider()
        self.assertEqual(img_ctx.exception.error_code.value, "AI_DISABLED")

    async def test_valid_test_adapter_configuration_and_client_reuse_lifecycle(self) -> None:
        settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
        )
        registry = AIProviderRegistry(settings)
        vision_a = registry.get_vision_provider()
        vision_b = registry.get_vision_provider()
        image_a = registry.get_image_generation_provider()
        image_b = registry.get_image_generation_provider()

        self.assertIs(vision_a, vision_b)
        self.assertIs(image_a, image_b)
        await registry.aclose()

    async def test_client_caching_and_aclose_invocation(self) -> None:
        closed_flags: list[str] = []
        cap = ModelCapabilitySpec(
            provider="stub_cloud",
            model_id="stub-vision-v1",
            operation="vision_analysis",
            approval_state="approved",
            requires_api_key=True,
            allow_in_production=True,
            supports_vision_input=True,
            supports_structured_output=True,
            documentation_source="Unit test mock specification",
        )
        img_cap = ModelCapabilitySpec(
            provider="stub_cloud",
            model_id="stub-image-v1",
            operation="image_generation",
            approval_state="approved",
            requires_api_key=True,
            allow_in_production=True,
            supports_reference_image_edit=True,
            documentation_source="Unit test mock specification",
        )
        cap_reg = CapabilityRegistry(specs=(cap, img_cap))
        settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_provider="stub_cloud",
            ai_vision_model="stub-vision-v1",
            ai_vision_api_key="sk-test-vision-secret-123456",
            ai_image_provider="stub_cloud",
            ai_image_model="stub-image-v1",
            ai_image_api_key="AIzaSyTestImageSecret123456",
        )

        def _make_vis(cfg, c):
            inst = _StubCredentialedVisionProvider(cfg, c)
            closed_flags.append("vis_created")
            return inst

        def _make_img(cfg, c):
            inst = _StubCredentialedImageProvider(cfg, c)
            closed_flags.append("img_created")
            return inst

        registry = AIProviderRegistry(
            settings,
            capability_registry=cap_reg,
            vision_factories={"stub_cloud": _make_vis},
            image_factories={"stub_cloud": _make_img},
        )
        v1 = registry.get_vision_provider()
        v2 = registry.get_vision_provider()
        i1 = registry.get_image_generation_provider()
        i2 = registry.get_image_generation_provider()
        self.assertIs(v1, v2)
        self.assertIs(i1, i2)
        self.assertEqual(closed_flags, ["vis_created", "img_created"])

        await registry.aclose()
        self.assertTrue(v1.closed)  # type: ignore[attr-defined]
        self.assertTrue(i1.closed)  # type: ignore[attr-defined]

    def test_missing_credentials_rejected_when_provider_requires_api_key(self) -> None:
        cap = ModelCapabilitySpec(
            provider="stub_cloud",
            model_id="stub-vision-v1",
            operation="vision_analysis",
            approval_state="approved",
            requires_api_key=True,
            allow_in_production=True,
            supports_vision_input=True,
            supports_structured_output=True,
            documentation_source="Unit test mock specification",
        )
        cap_reg = CapabilityRegistry(specs=(cap,))
        settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_provider="stub_cloud",
            ai_vision_model="stub-vision-v1",
        )
        registry = AIProviderRegistry(settings, capability_registry=cap_reg)

        with self.assertRaises(AIConfigurationInvalidError) as ctx:
            registry.get_vision_provider()
        self.assertEqual(ctx.exception.error_code.value, "AI_CONFIGURATION_INVALID")
        self.assertIn("AI_VISION_API_KEY", ctx.exception.message)

    def test_pending_and_unsupported_providers_or_models_fail_without_fallback(self) -> None:
        # Pending external provider from PART 12.1 cannot activate until approved & SDK installed.
        pending_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_provider="vertex_ai",
            ai_vision_model="gemini-2.5-flash",
            ai_image_provider="openai",
            ai_image_model="gpt-image-2.5-flare",
        )
        registry = AIProviderRegistry(pending_settings)
        with self.assertRaises(AIConfigurationInvalidError) as p_ctx:
            registry.get_vision_provider()
        self.assertIn("pending", p_ctx.exception.message.lower())

        with self.assertRaises(AIConfigurationInvalidError) as img_p_ctx:
            registry.get_image_generation_provider()
        self.assertIn("pending", img_p_ctx.exception.message.lower())

        # Completely unknown provider/model fails with AI_MODEL_UNSUPPORTED and no fallback.
        unknown_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_provider="unknown_vendor",
            ai_vision_model="unknown-model-9",
        )
        unknown_registry = AIProviderRegistry(unknown_settings)
        with self.assertRaises(AIModelUnsupportedError) as u_ctx:
            unknown_registry.get_vision_provider()
        self.assertEqual(u_ctx.exception.error_code.value, "AI_MODEL_UNSUPPORTED")

        bad_model_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="nonexistent-model",
        )
        bad_model_registry = AIProviderRegistry(bad_model_settings)
        with self.assertRaises(AIModelUnsupportedError):
            bad_model_registry.get_vision_provider()

    def test_invalid_timeouts_outputs_partial_pairs_and_credential_rules(self) -> None:
        invalid_cases: list[dict[str, object]] = [
            {"ai_request_timeout_seconds": 0},
            {"ai_request_timeout_seconds": -5},
            {"ai_request_timeout_seconds": 601},
            {"ai_max_retries": -1},
            {"ai_max_retries": 4},
            {"ai_max_output_images": 0},
            {"ai_max_output_images": 4},
            {"ai_max_input_image_bytes": 512},
            {"ai_enabled": True},  # enabled without any configured provider/model
            {"ai_vision_provider": "deterministic_test"},  # missing model
            {"ai_image_model": "ruumivo-test-image-v1"},  # missing provider
            {"ai_live_tests_enabled": True, "ai_enabled": False},
            {"ai_vision_provider": "deterministic_test", "ai_vision_model": "ruumivo-test-vision-v1", "ai_test_adapters_enabled": False},
            {"ai_vision_api_key": "bad secret with space"},
            {"ai_image_api_key": "sb_secret_wrong_placement"},
        ]
        for kwargs in invalid_cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                get_settings(env_file=None, **kwargs)

    def test_production_blocks_test_adapters_and_live_test_flag(self) -> None:
        prod_invalid_cases: list[dict[str, object]] = [
            {
                "app_env": "production",
                "cors_allowed_origins": ("https://app.ruumivo.example",),
                "ai_test_adapters_enabled": True,
            },
            {
                "app_env": "production",
                "cors_allowed_origins": ("https://app.ruumivo.example",),
                "ai_enabled": True,
                "ai_live_tests_enabled": True,
                "ai_vision_provider": "stub",
                "ai_vision_model": "stub-1",
            },
            {
                "app_env": "production",
                "cors_allowed_origins": ("https://app.ruumivo.example",),
                "ai_vision_provider": "deterministic_test",
                "ai_vision_model": "ruumivo-test-vision-v1",
            },
        ]
        for kwargs in prod_invalid_cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                get_settings(env_file=None, **kwargs)

        # Even if a registry receives production settings & manually queries test capability, block it.
        prod_settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
            ai_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
        ) if False else None
        del prod_settings

        # Simulate mis-injected test spec under production Settings.
        bypassed_spec = ModelCapabilitySpec(
            provider="stub_test",
            model_id="stub-model-1",
            operation="vision_analysis",
            approval_state="approved_test_only",
            requires_api_key=False,
            allow_in_production=False,
            supports_vision_input=True,
            supports_structured_output=True,
            documentation_source="Test bypass prevention check",
        )
        prod_runtime_settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
            ai_enabled=True,
            ai_vision_provider="stub_test",
            ai_vision_model="stub-model-1",
        )
        prod_registry = AIProviderRegistry(
            prod_runtime_settings,
            capability_registry=CapabilityRegistry(specs=(bypassed_spec,)),
        )
        with self.assertRaises(AIModelUnsupportedError):
            prod_registry.get_vision_provider()

    def test_credential_redaction_in_settings_summary_repr_and_errors(self) -> None:
        vis_secret = "sk-test-secret-vision-99999999"
        img_secret = "AIzaTestSuperSecretKey99999999"
        settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_vision_api_key=vis_secret,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_image_api_key=img_secret,
        )
        summary = settings.safe_summary()
        self.assertTrue(summary["ai_vision_credentials_configured"])
        self.assertTrue(summary["ai_image_credentials_configured"])
        self.assertNotIn(vis_secret, str(summary))
        self.assertNotIn(img_secret, str(summary))
        self.assertNotIn(vis_secret, repr(settings))
        self.assertNotIn(img_secret, repr(settings))

        redacted = sanitize_ai_error_detail(
            f"Upstream failed using Bearer header-token-123 and {vis_secret} / {img_secret}"
        )
        self.assertNotIn(vis_secret, redacted)
        self.assertNotIn(img_secret, redacted)
        self.assertNotIn("header-token-123", redacted)
        self.assertIn("[REDACTED]", redacted)
