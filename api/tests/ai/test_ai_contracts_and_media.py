"""Tests for AI image boundary validation, SSRF protection, and strict capability enforcement."""

from __future__ import annotations

import io
import socket
import unittest
from unittest.mock import patch

import httpx
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import (
    ImageGenerationRequest,
    TrustedImageInput,
    VisionAnalysisRequest,
    parse_untrusted_structured_json,
)
from app.ai.errors import (
    AIInvalidInputError,
    AIInvalidResponseError,
    AIModelUnsupportedError,
)
from app.ai.media import (
    fetch_verified_remote_image,
    validate_generated_image_output,
    validate_remote_output_url,
    validate_trusted_input_image,
)
from app.ai.providers.base import (
    validate_image_request_capabilities,
    validate_vision_request_capabilities,
)
from app.core.config import get_settings


def _make_clean_jpeg_bytes(width: int = 512, height: int = 384, *, with_exif: bool = False) -> bytes:
    img = Image.new("RGB", (width, height), color=(240, 236, 228))
    try:
        draw = ImageDraw.Draw(img)
        draw.rectangle([20, 20, width - 20, height - 20], outline=(80, 90, 75), width=2)
        buf = io.BytesIO()
        if with_exif:
            exif = img.getexif()
            exif[0x010F] = "TestPhone"
            img.save(buf, format="JPEG", exif=exif.tobytes())
        else:
            img.save(buf, format="JPEG")
        return buf.getvalue()
    finally:
        img.close()


class _SampleRoomSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_type: str
    window_count: int


class AIContractsAndMediaTests(unittest.IsolatedAsyncioTestCase):
    """Covers image inputs, metadata hygiene, SSRF download safety, JSON parsing, and capability gates."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
            ai_max_input_image_bytes=200_000,
            ai_max_output_images=2,
        )
        self.clean_jpeg = _make_clean_jpeg_bytes()

    def test_valid_input_image_and_safe_repr(self) -> None:
        trusted = validate_trusted_input_image(self.clean_jpeg, settings=self.settings)
        self.assertIsInstance(trusted, TrustedImageInput)
        self.assertEqual(trusted.content_type, "image/jpeg")
        self.assertEqual((trusted.width, trusted.height), (512, 384))
        self.assertNotIn("\\xff", repr(trusted))

    def test_rejects_invalid_empty_svg_small_oversized_and_unstripped_exif_inputs(self) -> None:
        # Empty / corrupt / SVG masquerade / undersized / oversized / EXIF GPS metadata
        with self.assertRaises(AIInvalidInputError):
            validate_trusted_input_image(b"", settings=self.settings)

        with self.assertRaises(AIInvalidInputError):
            validate_trusted_input_image(b"not-an-image", settings=self.settings)

        with self.assertRaises(AIInvalidInputError):
            validate_trusted_input_image(b"<svg><script>alert(1)</script></svg>", settings=self.settings)

        small_jpeg = _make_clean_jpeg_bytes(width=128, height=128)
        with self.assertRaises(AIInvalidInputError):
            validate_trusted_input_image(small_jpeg, settings=self.settings)

        oversized_settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_max_input_image_bytes=1024,
        )
        with self.assertRaises(AIInvalidInputError):
            validate_trusted_input_image(self.clean_jpeg, settings=oversized_settings)

        exif_jpeg = _make_clean_jpeg_bytes(with_exif=True)
        with self.assertRaises(AIInvalidInputError) as exif_ctx:
            validate_trusted_input_image(exif_jpeg, settings=self.settings, require_stripped_metadata=True)
        self.assertIn("EXIF", exif_ctx.exception.message)

    def test_validates_and_strips_exif_from_generated_image_output(self) -> None:
        exif_out = _make_clean_jpeg_bytes(width=640, height=480, with_exif=True)
        artifact = validate_generated_image_output(
            exif_out,
            settings=self.settings,
            provider="deterministic_test",
            model_id="ruumivo-test-image-v1",
            provider_request_id="req-clean-1",
        )
        self.assertEqual((artifact.width, artifact.height), (640, 480))
        with Image.open(io.BytesIO(artifact.data)) as reopened:
            self.assertEqual(len(reopened.getexif()), 0)

        with self.assertRaises(AIInvalidResponseError):
            validate_generated_image_output(
                b"broken-output",
                settings=self.settings,
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
            )

    def test_capability_validation_rejects_unsupported_options_instead_of_ignoring(self) -> None:
        trusted = validate_trusted_input_image(self.clean_jpeg, settings=self.settings)
        restrictive_image_cap = ModelCapabilitySpec(
            provider="restricted_model",
            model_id="restricted-img-v1",
            operation="image_generation",
            approval_state="approved",
            supports_reference_image_edit=True,
            supports_mask_editing=False,
            supports_multiple_outputs=False,
            max_outputs_per_request=1,
            supported_input_formats=("image/jpeg",),
            supported_output_formats=("image/jpeg",),
            supported_aspect_ratios=("4:3",),
            supported_resolutions=("1024x768",),
            supports_negative_prompt=False,
            supports_seed=False,
            supports_depth_or_edge_conditioning=False,
            supports_strength=False,
            documentation_source="Unit test capability matrix",
        )

        # Unsupported output_count > 1 when capability restricts to 1
        req_multi = ImageGenerationRequest(
            request_id="req-multi-1",
            reference_image=trusted,
            instructions="Modern Indian living room",
            model_id="restricted-img-v1",
            timeout_seconds=30.0,
            output_count=2,
        )
        with self.assertRaises(AIInvalidInputError):
            validate_image_request_capabilities(
                req_multi, capability=restrictive_image_cap, settings=self.settings
            )

        # Unsupported optional options must raise AIModelUnsupportedError rather than silently dropping
        unsupported_cases = [
            ImageGenerationRequest(
                request_id="req-mask-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                mask_image=trusted,
            ),
            ImageGenerationRequest(
                request_id="req-neg-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                negative_prompt="no dark walls",
            ),
            ImageGenerationRequest(
                request_id="req-seed-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                seed=42,
            ),
            ImageGenerationRequest(
                request_id="req-ratio-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                aspect_ratio="21:9",
            ),
            ImageGenerationRequest(
                request_id="req-res-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                target_resolution="4096x4096",
            ),
            ImageGenerationRequest(
                request_id="req-fmt-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                output_format="image/png",
            ),
            ImageGenerationRequest(
                request_id="req-depth-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                depth_map_image=trusted,
            ),
            ImageGenerationRequest(
                request_id="req-strength-1",
                reference_image=trusted,
                instructions="Redesign sofa",
                model_id="restricted-img-v1",
                timeout_seconds=30.0,
                conditioning_strength=0.65,
            ),
        ]
        for req in unsupported_cases:
            with self.subTest(request_id=req.request_id), self.assertRaises(AIModelUnsupportedError):
                validate_image_request_capabilities(
                    req, capability=restrictive_image_cap, settings=self.settings
                )

        # Prompt containing Supabase signed URL leakage must be blocked before adapter execution
        vision_cap = ModelCapabilitySpec(
            provider="restricted_model",
            model_id="restricted-vis-v1",
            operation="vision_analysis",
            approval_state="approved",
            supports_vision_input=True,
            supports_structured_output=True,
            documentation_source="Unit test capability matrix",
        )
        signed_url_req = VisionAnalysisRequest(
            request_id="req-signed-leak-1",
            image=trusted,
            instructions="Inspect https://proj.supabase.co/storage/v1/object/sign/room-originals/x?token=secret",
            response_json_schema=_SampleRoomSchema.model_json_schema(),
            model_id="restricted-vis-v1",
            timeout_seconds=30.0,
        )
        with self.assertRaises(AIInvalidInputError):
            validate_vision_request_capabilities(
                signed_url_req, capability=vision_cap, settings=self.settings
            )

    def test_structured_output_validation_rejects_malformed_or_extra_fields(self) -> None:
        valid = parse_untrusted_structured_json(
            '{"room_type": "bedroom", "window_count": 2}',
            schema_model=_SampleRoomSchema,
            provider="deterministic_test",
            model_id="ruumivo-test-vision-v1",
        )
        self.assertEqual(valid.room_type, "bedroom")
        self.assertEqual(valid.window_count, 2)

        for bad_payload in (
            "",
            "{bad json",
            '["not-an-object"]',
            {"room_type": "bedroom", "window_count": "not_an_int"},
            {"room_type": "bedroom", "window_count": 1, "tool_call": "rm -rf"},
        ):
            with self.subTest(bad_payload=bad_payload), self.assertRaises(AIInvalidResponseError):
                parse_untrusted_structured_json(
                    bad_payload,
                    schema_model=_SampleRoomSchema,
                    provider="deterministic_test",
                    model_id="ruumivo-test-vision-v1",
                )

    def test_remote_url_validation_blocks_ssrf_schemes_ips_and_unapproved_hosts(self) -> None:
        for bad_url in (
            "http://cdn.approved-ai.example/img.jpg",
            "file:///etc/passwd",
            "https://169.254.169.254/latest/meta-data",
            "https://127.0.0.1/img.jpg",
            "https://user:pass@cdn.approved-ai.example/img.jpg",
            "https://cdn.approved-ai.example:8443/img.jpg",
            "https://evil.attacker.example/img.jpg",
        ):
            with self.subTest(bad_url=bad_url), self.assertRaises(AIInvalidResponseError):
                validate_remote_output_url(
                    bad_url,
                    allowed_hosts=("cdn.approved-ai.example",),
                    provider="stub_cloud",
                    model_id="stub-image-v1",
                )

        ok = validate_remote_output_url(
            "https://cdn.approved-ai.example/outputs/123.jpg",
            allowed_hosts=("cdn.approved-ai.example",),
            provider="stub_cloud",
            model_id="stub-image-v1",
        )
        self.assertEqual(ok, "https://cdn.approved-ai.example/outputs/123.jpg")

    async def test_ssrf_remote_image_fetcher_blocks_private_dns_redirects_and_oversized_streams(self) -> None:
        # Private DNS resolution (e.g., DNS rebinding to 10.0.0.5) must be rejected before HTTP request.
        with patch(
            "app.ai.media.socket.getaddrinfo",
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))],
        ):
            with self.assertRaises(AIInvalidResponseError) as priv_ctx:
                await fetch_verified_remote_image(
                    "https://cdn.approved-ai.example/output.jpg",
                    settings=self.settings,
                    allowed_hosts=("cdn.approved-ai.example",),
                    provider="stub_cloud",
                    model_id="stub-image-v1",
                )
            self.assertIn("non-public", priv_ctx.exception.message.lower())

        # Redirects must fail closed (never follow 302 onto internal network)
        def _redirect_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"})

        public_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        async with httpx.AsyncClient(transport=httpx.MockTransport(_redirect_handler)) as client:
            with patch("app.ai.media.socket.getaddrinfo", return_value=public_addr):
                with self.assertRaises(AIInvalidResponseError):
                    await fetch_verified_remote_image(
                        "https://cdn.approved-ai.example/output.jpg",
                        settings=self.settings,
                        allowed_hosts=("cdn.approved-ai.example",),
                        provider="stub_cloud",
                        model_id="stub-image-v1",
                        http_client=client,
                    )

        # Oversized stream must abort via byte cap
        def _huge_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "image/jpeg"},
                content=self.clean_jpeg * 100,
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(_huge_handler)) as client:
            with patch("app.ai.media.socket.getaddrinfo", return_value=public_addr):
                with self.assertRaises(AIInvalidResponseError) as size_ctx:
                    await fetch_verified_remote_image(
                        "https://cdn.approved-ai.example/output.jpg",
                        settings=self.settings,
                        allowed_hosts=("cdn.approved-ai.example",),
                        provider="stub_cloud",
                        model_id="stub-image-v1",
                        http_client=client,
                        max_output_bytes=4096,
                    )
                self.assertIn("exceeded", size_ctx.exception.message.lower())

        # Valid allowlisted public HTTPS JPEG stream returns clean validated GeneratedImageArtifact
        def _valid_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "image/jpeg"},
                content=self.clean_jpeg,
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(_valid_handler)) as client:
            with patch("app.ai.media.socket.getaddrinfo", return_value=public_addr):
                artifact = await fetch_verified_remote_image(
                    "https://cdn.approved-ai.example/output.jpg",
                    settings=self.settings,
                    allowed_hosts=("cdn.approved-ai.example",),
                    provider="stub_cloud",
                    model_id="stub-image-v1",
                    http_client=client,
                )
        self.assertEqual((artifact.width, artifact.height), (512, 384))
        self.assertEqual(artifact.content_type, "image/jpeg")
