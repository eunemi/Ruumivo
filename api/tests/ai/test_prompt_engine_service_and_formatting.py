"""Tests InteriorPromptService orchestration, formatting, compaction, reproducibility, and worker compat."""

from __future__ import annotations

import asyncio
import unittest

from app.ai.capabilities import CapabilityRegistry, ModelCapabilitySpec
from app.ai.errors import (
    AIConfigurationInvalidError,
    AIInvalidInputError,
    AIModelUnsupportedError,
)
from app.ai.prompt_engine.service import (
    InteriorPromptService,
    PromptGenerationOptions,
)
from app.core.config import get_settings
from app.core.errors import ImageStateConflictError
from tests.ai.prompt_engine_fixtures import get_fifteen_synthetic_prompt_scenarios


class PromptEngineServiceAndFormattingTests(unittest.TestCase):
    """Covers service build, formatting modes, compaction, source mismatch, and determinism."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_max_output_images=2,
        )
        self.scenarios = get_fifteen_synthetic_prompt_scenarios()

    def test_deterministic_reproducibility_hash_and_all_non_blocking_fixtures(self) -> None:
        service = InteriorPromptService(settings=self.settings)
        blocking_scenarios = {
            "conflicting_user_instructions",
            "unsuitable_room_photograph_analysis",
        }
        for name, (analysis, prefs) in self.scenarios.items():
            if name in blocking_scenarios:
                continue
            with self.subTest(scenario=name):
                pkg_a = service.build_prompt_package(
                    room_analysis=analysis,
                    preferences=prefs,
                )
                pkg_b = service.build_prompt_package(
                    room_analysis=analysis,
                    preferences=prefs,
                )
                self.assertEqual(pkg_a.generation_instructions, pkg_b.generation_instructions)
                self.assertEqual(
                    pkg_a.provenance.reproducibility_sha256,
                    pkg_b.provenance.reproducibility_sha256,
                )
                self.assertIn("1. TASK OBJECTIVE:", pkg_a.generation_instructions)
                self.assertIn(
                    "10. MANDATORY ARCHITECTURAL PRESERVATION:",
                    pkg_a.generation_instructions,
                )
                # Ensure all mandatory preservation rules remain physically intact in output
                for rule in pkg_a.design_plan.mandatory_preservation_constraints:
                    self.assertIn(rule.instruction, pkg_a.generation_instructions)

    def test_provider_formatting_handles_negative_prompt_support_and_rejects_unsupported_args(self) -> None:
        no_neg_cap = ModelCapabilitySpec(
            provider="stub_no_neg",
            model_id="stub-editor-v1",
            operation="image_generation",
            approval_state="approved",
            requires_api_key=False,
            allow_in_production=True,
            supports_reference_image_edit=True,
            supports_negative_prompt=False,
            supports_strength=False,
            supports_multiple_outputs=False,
            max_outputs_per_request=1,
            supported_aspect_ratios=("4:3",),
            supported_resolutions=("1024x768",),
            documentation_source="Test capability spec",
        )
        reg = CapabilityRegistry(specs=(no_neg_cap,))
        service = InteriorPromptService(settings=self.settings, capability_registry=reg)
        analysis, prefs = self.scenarios["modern_indian_living_room"]

        pkg = service.build_prompt_package(
            room_analysis=analysis,
            preferences=prefs,
            target_provider="stub_no_neg",
            target_model="stub-editor-v1",
            options=PromptGenerationOptions(aspect_ratio="4:3", target_resolution="1024x768"),
        )
        # Negative-prompt unsupported -> negative_prompt MUST remain None & avoidances inline!
        self.assertIsNone(pkg.negative_prompt)
        self.assertIn("Avoid:", pkg.generation_instructions)
        self.assertFalse(pkg.supported_generation_options.supports_negative_prompt)

        # Unsupported option flags raise AIModelUnsupportedError rather than being silently ignored
        with self.assertRaises(AIModelUnsupportedError):
            service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
                target_provider="stub_no_neg",
                target_model="stub-editor-v1",
                options=PromptGenerationOptions(requested_strength=0.6),
            )

        with self.assertRaises(AIModelUnsupportedError):
            service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
                target_provider="stub_no_neg",
                target_model="stub-editor-v1",
                options=PromptGenerationOptions(aspect_ratio="21:9"),
            )

        # Pending unapproved provider fails cleanly without fallback
        pending_service = InteriorPromptService(settings=self.settings)
        with self.assertRaises(AIConfigurationInvalidError):
            pending_service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
                target_provider="vertex_ai",
                target_model="gemini-3.1-flash-image",
            )

    def test_prompt_compaction_retains_mandatory_rules_and_rejects_impossible_budgets(self) -> None:
        analysis, prefs = self.scenarios["small_apartment_interior"]
        # Force deterministic compaction cleanly without losing any mandatory rule
        tight_service = InteriorPromptService(
            settings=self.settings,
            max_prompt_chars=2800,
        )
        pkg = tight_service.build_prompt_package(
            room_analysis=analysis,
            preferences=prefs,
        )
        self.assertTrue(pkg.provenance.compacted_optional_context)
        self.assertLessEqual(len(pkg.generation_instructions), 2800)
        for rule in pkg.design_plan.mandatory_preservation_constraints:
            self.assertIn(rule.instruction, pkg.generation_instructions)

        # Impossibly small character ceiling raises error rather than silently dropping mandatory rules
        impossible_service = InteriorPromptService(settings=self.settings, max_prompt_chars=400)
        with self.assertRaises(AIInvalidInputError):
            impossible_service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
            )

    def test_source_sha256_mismatch_unsuitable_and_worker_execution(self) -> None:
        service = InteriorPromptService(settings=self.settings)
        analysis, prefs = self.scenarios["modern_indian_living_room"]

        with self.assertRaises(ImageStateConflictError):
            service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
                expected_source_sha256="b" * 64,
            )

        bad_analysis, bad_prefs = self.scenarios["unsuitable_room_photograph_analysis"]
        with self.assertRaises(AIInvalidInputError):
            service.build_prompt_package(
                room_analysis=bad_analysis,
                preferences=bad_prefs,
            )

        # Synchronous worker asyncio.Runner invocation works cleanly with zero HTTP/auth session
        async def _worker_prepare() -> str:
            return service.build_prompt_package(
                room_analysis=analysis,
                preferences=prefs,
            ).provenance.reproducibility_sha256

        with asyncio.Runner() as runner:
            fp = runner.run(_worker_prepare())
        self.assertEqual(len(fp), 64)
