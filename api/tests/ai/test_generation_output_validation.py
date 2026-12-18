"""Tests for generated output validation, quality checks, base64 safety, and SSRF controls."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import httpx

from app.ai.capabilities import create_default_capability_registry
from app.ai.contracts import ImageGenerationResponse
from app.ai.errors import AIInvalidResponseError
from app.ai.generation.output_validation import (
    _verify_metadata_absent,
    decode_base64_image_output,
    normalize_remote_image_output,
    validate_generation_outputs,
)
from app.core.config import get_settings
from tests.ai.generation_fixtures import (
    get_sixteen_synthetic_generation_fixtures,
    make_textured_room_bytes,
)


class GenerationOutputValidationTests(unittest.IsolatedAsyncioTestCase):
    """Covers output size/pixel limits, quality assessment, EXIF stripping, base64, and SSRF."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_max_output_images=3,
        )
        self.capability = create_default_capability_registry().require(
            operation="image_generation",
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        self.fixtures = get_sixteen_synthetic_generation_fixtures()

    def test_valid_single_multi_png_partial_duplicate_and_warnings(self) -> None:
        for key in ("01_single_jpeg_ok", "02_multi_three_variants_ok", "03_png_output_ok"):
            with self.subTest(fixture=key):
                fx = self.fixtures[key]
                items, status, warnings = validate_generation_outputs(
                    fx["response"],
                    settings=self.settings,
                    capability=self.capability,
                    expected_output_count=fx["expected_output_count"],
                    expected_output_format=fx["expected_output_format"],
                    reference_width=400,
                    reference_height=300,
                )
                self.assertEqual(status, "passed")
                self.assertEqual(warnings, ())
                self.assertEqual(len(items), fx["expected_output_count"])
                self.assertTrue(all(it.quality.geometry_validation_status == "not_evaluated" for it in items))
                self.assertTrue(all(it.quality.structural_review_status == "not_evaluated" for it in items))
                self.assertTrue(all(it.quality.aspect_ratio_compatibility == "compatible" for it in items))
                self.assertTrue(all(it.quality.visual_review_status == "not_evaluated" for it in items))

        # Partial output, duplicates, low resolution, and moderate aspect warnings
        for key in (
            "05_partial_multi_output_warning",
            "06_duplicate_multi_output_warning",
            "07_low_resolution_warning",
            "08_moderate_aspect_shift_warning",
        ):
            with self.subTest(fixture=key):
                fx = self.fixtures[key]
                items, status, warnings = validate_generation_outputs(
                    fx["response"],
                    settings=self.settings,
                    capability=self.capability,
                    expected_output_count=fx["expected_output_count"],
                    expected_output_format=fx["expected_output_format"],
                    reference_width=400,
                    reference_height=300,
                )
                self.assertEqual(status, "passed_with_warnings")
                self.assertGreater(len(warnings), 0)
                if key == "08_moderate_aspect_shift_warning":
                    self.assertEqual(items[0].quality.aspect_ratio_compatibility, "minor_shift")
                    self.assertEqual(items[0].quality.visual_review_status, "requires_review")
                if key == "06_duplicate_multi_output_warning":
                    self.assertFalse(items[0].is_duplicate_of_previous)
                    self.assertTrue(items[1].is_duplicate_of_previous)

    def test_rejects_blank_distorted_unsupported_format_oversized_bytes_and_pixels(self) -> None:
        # Unsupported output container (webp not in capability.supported_output_formats)
        fx_webp = self.fixtures["04_webp_unsupported_by_capability"]
        with self.assertRaises(AIInvalidResponseError):
            validate_generation_outputs(
                fx_webp["response"],
                settings=self.settings,
                capability=self.capability,
                expected_output_count=1,
                expected_output_format="image/jpeg",
                reference_width=400,
                reference_height=300,
            )

        # Blank uniform image & extreme aspect distortion
        for key in ("10_blank_uniform_invalid", "11_extreme_aspect_distortion_invalid"):
            with self.subTest(fixture=key):
                fx = self.fixtures[key]
                with self.assertRaises(AIInvalidResponseError):
                    validate_generation_outputs(
                        fx["response"],
                        settings=self.settings,
                        capability=self.capability,
                        expected_output_count=1,
                        expected_output_format=fx["expected_output_format"],
                        reference_width=400,
                        reference_height=300,
                    )

        # Output exceeds configured AI_GENERATION_MAX_OUTPUT_PIXELS
        tight_pixel_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_generation_max_output_pixels=2_000_000,
        )
        fx_big_px = self.fixtures["13_oversized_pixels_invalid"]
        with self.assertRaises(AIInvalidResponseError):
            validate_generation_outputs(
                fx_big_px["response"],
                settings=tight_pixel_settings,
                capability=self.capability,
                expected_output_count=1,
                expected_output_format="image/jpeg",
                reference_width=400,
                reference_height=300,
            )

        # Output count exceeding cap even inside ImageGenerationResponse
        fx_three = self.fixtures["02_multi_three_variants_ok"]["response"]
        assert isinstance(fx_three, ImageGenerationResponse)
        with self.assertRaises(AIInvalidResponseError):
            validate_generation_outputs(
                fx_three,
                settings=self.settings,
                capability=self.capability,
                expected_output_count=1,
                expected_output_format="image/jpeg",
                reference_width=400,
                reference_height=300,
            )

    def test_strips_exif_metadata_and_validates_base64_safely(self) -> None:
        fx_exif = self.fixtures["14_exif_stripped_and_normalized"]
        items, status, _ = validate_generation_outputs(
            fx_exif["response"],
            settings=self.settings,
            capability=self.capability,
            expected_output_count=1,
            expected_output_format="image/jpeg",
            reference_width=400,
            reference_height=300,
        )
        self.assertEqual(status, "passed")
        _verify_metadata_absent(
            items[0].artifact_data,
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )

        # Base64 decoding valid & malformed & over-cap strings
        fx_b64 = self.fixtures["15_base64_valid_and_malformed"]
        decoded = decode_base64_image_output(
            fx_b64["valid_b64"],
            settings=self.settings,
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
        )
        self.assertEqual(decoded.width, 400)
        self.assertEqual(decoded.content_type, "image/jpeg")

        with self.assertRaises(AIInvalidResponseError):
            decode_base64_image_output(
                fx_b64["malformed_b64"],
                settings=self.settings,
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
            )

        with self.assertRaises(AIInvalidResponseError):
            decode_base64_image_output(
                "A" * 5000,
                settings=get_settings(
                    env_file=None,
                    app_env="testing",
                    ai_enabled=True,
                    ai_generation_enabled=True,
                    ai_test_adapters_enabled=True,
                    ai_image_provider="deterministic_test",
                    ai_image_model="ruumivo-test-image-v1",
                    ai_generation_max_output_bytes=1024,
                ),
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
            )

        # Corrupt raw bytes fail decoding
        with self.assertRaises(AIInvalidResponseError):
            decode_base64_image_output(
                "Tk9ULUEtVkFMSUQtSU1BR0U=",  # "NOT-A-VALID-IMAGE"
                settings=self.settings,
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
            )

    async def test_ssrf_controls_block_private_urls_and_redirects_for_remote_outputs(self) -> None:
        valid_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")

        for unsafe_url in (
            "http://storage.googleapis.com/bucket/out.jpg",
            "https://127.0.0.1/out.jpg",
            "https://169.254.169.254/latest/meta-data",
            "https://evil.example/out.jpg",
            "https://storage.googleapis.com:8443/out.jpg",
        ):
            with self.subTest(url=unsafe_url):
                with self.assertRaises(AIInvalidResponseError):
                    await normalize_remote_image_output(
                        unsafe_url,
                        settings=self.settings,
                        allowed_hosts=("storage.googleapis.com",),
                        provider="deterministic_test",
                        model_id="ruumivo-test-image-v1",
                    )

        # Redirect blocked (follow_redirects=False)
        async def _redirect_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"Location": "https://127.0.0.1/secret"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(_redirect_handler)) as client:
            with patch(
                "app.ai.media._resolve_and_verify_public_ips", return_value=None
            ):
                with self.assertRaises(AIInvalidResponseError):
                    await normalize_remote_image_output(
                        "https://storage.googleapis.com/bucket/out.jpg",
                        settings=self.settings,
                        allowed_hosts=("storage.googleapis.com",),
                        provider="deterministic_test",
                        model_id="ruumivo-test-image-v1",
                        http_client=client,
                    )

        # Allowlisted HTTPS URL returning clean JPEG bytes succeeds offline via MockTransport
        async def _ok_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "image/jpeg"},
                content=valid_bytes,
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as client:
            with patch(
                "app.ai.media._resolve_and_verify_public_ips", return_value=None
            ):
                artifact = await normalize_remote_image_output(
                    "https://storage.googleapis.com/bucket/out.jpg",
                    settings=self.settings,
                    allowed_hosts=("storage.googleapis.com",),
                    provider="deterministic_test",
                    model_id="ruumivo-test-image-v1",
                    http_client=client,
                )
        self.assertEqual(artifact.width, 400)
        self.assertEqual(artifact.content_type, "image/jpeg")
