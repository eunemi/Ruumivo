"""Tests for generation config settings, preflight gates, and reference image preparation."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import unittest
from uuid import UUID

from pydantic import ValidationError

from app.ai.capabilities import create_default_capability_registry
from app.ai.errors import (
    AIBudgetExceededError,
    AIConfigurationInvalidError,
    AIDisabledError,
    AIInvalidInputError,
    AIModelUnsupportedError,
)
from app.ai.generation.image_preparation import prepare_reference_image
from app.ai.generation.preflight import validate_generation_preflight
from app.ai.generation.schemas import GenerationSpendingAuthorization
from app.core.config import get_settings
from app.core.errors import (
    AuthorizationForbiddenError,
    ImageStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from tests.ai.generation_fixtures import (
    build_base_generation_bundle,
    make_pipeline_request,
    make_textured_room_bytes,
)


class GenerationConfigAndPreflightTests(unittest.TestCase):
    """Verifies configuration invariants, fail-closed preflight checks, and image prep."""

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
        self.capabilities = create_default_capability_registry()
        self.bundle = build_base_generation_bundle(settings=self.settings)

    def test_generation_config_validation_and_safe_summary(self) -> None:
        summary = self.settings.safe_summary()
        self.assertTrue(summary["ai_generation_enabled"])
        self.assertEqual(summary["ai_generation_max_output_images"], 3)
        self.assertEqual(summary["ai_generation_max_retries"], 0)
        self.assertFalse(summary["ai_generation_live_tests_enabled"])

        # Cannot enable generation while master AI_ENABLED is False.
        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="testing",
                ai_enabled=False,
                ai_generation_enabled=True,
                ai_image_provider="deterministic_test",
                ai_image_model="ruumivo-test-image-v1",
                ai_test_adapters_enabled=True,
            )

        # Cannot exceed job_default_timeout_seconds.
        with self.assertRaises(ValidationError):
            get_settings(
                **{
                    **self.base_kwargs,
                    "job_default_timeout_seconds": 30,
                    "job_lease_ttl_seconds": 60,
                    "ai_request_timeout_seconds": 45.0,
                }
            )

        # Production rejects AI_GENERATION_ENABLED and live test flag cleanly.
        with self.assertRaises(ValidationError):
            get_settings(
                env_file=None,
                app_env="production",
                cors_allowed_origins=("https://app.ruumivo.example",),
                ai_enabled=True,
                ai_generation_enabled=True,
                ai_image_provider="vertex_ai",
                ai_image_model="imagen-3.0-capability-001",
            )

    def test_preflight_blocks_disabled_flags_and_unapproved_providers(self) -> None:
        req = make_pipeline_request(self.bundle)

        ai_off = get_settings(env_file=None, app_env="testing", ai_enabled=False)
        with self.assertRaises(AIDisabledError):
            validate_generation_preflight(
                req, settings=ai_off, capability_registry=self.capabilities
            )

        gen_off = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=False,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
        )
        with self.assertRaises(AIDisabledError):
            validate_generation_preflight(
                req, settings=gen_off, capability_registry=self.capabilities
            )

        unapproved = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_image_provider="vertex_ai",
            ai_image_model="imagen-3.0-capability-001",
        )
        with self.assertRaises(AIConfigurationInvalidError):
            validate_generation_preflight(
                req, settings=unapproved, capability_registry=self.capabilities
            )

    def test_preflight_enforces_ownership_archived_consent_and_canonical_photo(self) -> None:
        # Wrong user (non-owner) -> ProjectNotFoundError
        other_user = make_pipeline_request(self.bundle).model_copy(
            update={"user_id": UUID("99999999-9999-9999-9999-999999999999")}
        )
        with self.assertRaises(ProjectNotFoundError):
            validate_generation_preflight(
                other_user, settings=self.settings, capability_registry=self.capabilities
            )

        # Room belongs to different project -> RoomNotFoundError
        bad_room_link = make_pipeline_request(self.bundle).model_copy(
            update={
                "room": self.bundle.room.model_copy(
                    update={"project_id": UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")}
                )
            }
        )
        with self.assertRaises(RoomNotFoundError):
            validate_generation_preflight(
                bad_room_link, settings=self.settings, capability_registry=self.capabilities
            )

        # Archived project -> ProjectStateConflictError
        archived_bundle = build_base_generation_bundle(
            settings=self.settings, project_status="archived"
        )
        with self.assertRaises(ProjectStateConflictError):
            validate_generation_preflight(
                make_pipeline_request(archived_bundle),
                settings=self.settings,
                capability_registry=self.capabilities,
            )

        # Missing or traversed original_image_path -> RoomImageNotFoundError
        no_photo = make_pipeline_request(self.bundle).model_copy(
            update={"room": self.bundle.room.model_copy(update={"original_image_path": None})}
        )
        with self.assertRaises(RoomImageNotFoundError):
            validate_generation_preflight(
                no_photo, settings=self.settings, capability_registry=self.capabilities
            )

        # Missing explicit AI consent -> AuthorizationForbiddenError(code="ai_consent_required")
        no_consent = make_pipeline_request(self.bundle, has_verified_ai_consent=False)
        with self.assertRaises(AuthorizationForbiddenError) as ctx:
            validate_generation_preflight(
                no_consent, settings=self.settings, capability_registry=self.capabilities
            )
        self.assertEqual(ctx.exception.code, "ai_consent_required")

    def test_preflight_enforces_analysis_suitability_hashes_and_spending_gates(self) -> None:
        unsuitable = build_base_generation_bundle(
            settings=self.settings, suitability="unsuitable"
        )
        with self.assertRaises(AIInvalidInputError):
            validate_generation_preflight(
                make_pipeline_request(unsuitable),
                settings=self.settings,
                capability_registry=self.capabilities,
            )

        stale_hash = make_pipeline_request(self.bundle, expected_source_sha256="b" * 64)
        with self.assertRaises(ImageStateConflictError):
            validate_generation_preflight(
                stale_hash, settings=self.settings, capability_registry=self.capabilities
            )

        # Missing spending authorization -> AIBudgetExceededError
        unauth_bundle = build_base_generation_bundle(
            settings=self.settings, authorized=False
        )
        with self.assertRaises(AIBudgetExceededError):
            validate_generation_preflight(
                make_pipeline_request(unauth_bundle),
                settings=self.settings,
                capability_registry=self.capabilities,
            )

        # Cost over cap -> AIBudgetExceededError
        over_cost = make_pipeline_request(
            self.bundle,
            expected_estimated_cost_usd=Decimal("0.99"),
        )
        with self.assertRaises(AIBudgetExceededError):
            validate_generation_preflight(
                over_cost, settings=self.settings, capability_registry=self.capabilities
            )

        # Output count over spending cap -> AIBudgetExceededError
        over_count_req = make_pipeline_request(
            build_base_generation_bundle(settings=self.settings, output_count=2)
        ).model_copy(
            update={
                "spending_authorization": GenerationSpendingAuthorization(
                    authorized=True,
                    authorized_by="qa",
                    authorization_reference="POC-1",
                    max_outputs_authorized=1,
                )
            }
        )
        with self.assertRaises(AIBudgetExceededError):
            validate_generation_preflight(
                over_count_req, settings=self.settings, capability_registry=self.capabilities
            )

        # Exceeding settings output limit -> AIInvalidInputError
        capped_settings = get_settings(**{**self.base_kwargs, "ai_max_output_images": 1})
        two_bundle = build_base_generation_bundle(settings=self.settings, output_count=2)
        with self.assertRaises(AIInvalidInputError):
            validate_generation_preflight(
                make_pipeline_request(two_bundle),
                settings=capped_settings,
                capability_registry=self.capabilities,
            )

        # Unsupported seed capability -> AIModelUnsupportedError
        no_seed_spec = self.capabilities.require(
            operation="image_generation",
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        ).model_copy(update={"supports_seed": False})
        custom_caps = create_default_capability_registry()
        custom_caps.register(no_seed_spec)
        with self.assertRaises(AIModelUnsupportedError):
            validate_generation_preflight(
                make_pipeline_request(self.bundle, seed=123),
                settings=self.settings,
                capability_registry=custom_caps,
            )

    def test_reference_image_preparation_rejects_exif_and_preserves_aspect_without_crop(self) -> None:
        cap = self.capabilities.require(
            operation="image_generation",
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        # Reject unstripped EXIF source bytes
        exif_bytes = make_textured_room_bytes(400, 300, fmt="JPEG", include_exif=True)
        with self.assertRaises(AIInvalidInputError):
            prepare_reference_image(
                exif_bytes,
                settings=self.settings,
                capability=cap,
                expected_source_sha256="a" * 64,
            )

        # Reject stale bytes whose hash mismatches expected_source_sha256
        with self.assertRaises(ImageStateConflictError):
            prepare_reference_image(
                self.bundle.room_bytes,
                settings=self.settings,
                capability=cap,
                expected_source_sha256="0" * 64,
            )

        # Proportional non-cropped resize retains aspect and strips metadata
        hires_bytes = make_textured_room_bytes(640, 480, fmt="JPEG")
        hires_sha = hashlib.sha256(hires_bytes).hexdigest()
        prepared, meta = prepare_reference_image(
            hires_bytes,
            settings=self.settings,
            capability=cap,
            expected_source_sha256=hires_sha,
            requested_aspect_ratio="4:3",
            max_reference_edge=512,
        )
        self.assertTrue(meta.was_resized)
        self.assertFalse(meta.crop_applied)
        self.assertFalse(meta.padding_applied)
        self.assertEqual(prepared.width, 512)
        self.assertEqual(prepared.height, 384)
        self.assertEqual(meta.aspect_ratio_label, "4:3")
