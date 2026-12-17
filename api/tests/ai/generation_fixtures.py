"""Synthetic offline AI image generation fixtures and test doubles (zero external calls)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
import hashlib
import io
from typing import Any
from uuid import UUID, uuid4

from PIL import Image

from app.ai.contracts import (
    AllowedImageMime,
    GeneratedImageArtifact,
    ImageGenerationRequest,
    ImageGenerationResponse,
)
from app.ai.generation.schemas import (
    GenerationPipelineRequest,
    GenerationSpendingAuthorization,
)
from app.ai.providers.base import BaseImageGenerationProvider
from app.ai.prompt_engine.schemas import DesignPreferences, GenerationPromptPackage
from app.ai.prompt_engine.service import InteriorPromptService, PromptGenerationOptions
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.usage import AIUsageMetadata, build_usage_metadata
from app.core.config import Settings
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse
from tests.ai.prompt_engine_fixtures import wrap_synthetic_room_analysis
from tests.ai.room_understanding_fixtures import build_base_synthetic_analysis


def make_textured_room_bytes(
    width: int = 400,
    height: int = 300,
    *,
    fmt: str = "JPEG",
    color_a: tuple[int, int, int] = (238, 232, 222),
    color_b: tuple[int, int, int] = (70, 84, 66),
    include_exif: bool = False,
) -> bytes:
    """Generates a deterministic synthetic interior test image with non-uniform stripes."""
    img = Image.new("RGB", (width, height), color=color_a)
    try:
        px = img.load()
        assert px is not None
        for y in range(height):
            for x in range(width):
                if ((x // 24) + (y // 24)) % 2 == 1:
                    px[x, y] = color_b
        buf = io.BytesIO()
        save_kwargs: dict[str, Any] = {}
        if include_exif and fmt.upper() in ("JPEG", "PNG", "WEBP"):
            exif = Image.Exif()
            exif[271] = "SyntheticTestCamera"
            exif[305] = "GPS-Sensitive-Fixture"
            save_kwargs["exif"] = exif.tobytes()
        img.save(buf, format=fmt, **save_kwargs)
        return buf.getvalue()
    finally:
        img.close()


def make_uniform_blank_bytes(
    width: int = 400,
    height: int = 300,
    *,
    fmt: str = "PNG",
    color: tuple[int, int, int] = (255, 255, 255),
) -> bytes:
    """Generates a completely uniform solid-color image to test blank-output rejection."""
    img = Image.new("RGB", (width, height), color=color)
    try:
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        return buf.getvalue()
    finally:
        img.close()


class InMemoryGenerationImageSource:
    """Offline RoomImageByteSource stub tracking exact storage read count."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.read_calls = 0

    def swap_bytes(self, new_payload: bytes) -> None:
        self._payload = new_payload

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


class FixtureResponseImageProvider(BaseImageGenerationProvider):
    """Test double returning pre-built synthetic bytes while tracking exact invocations."""

    def __init__(
        self,
        *,
        capability: Any,
        payload_factory: Any,
    ) -> None:
        self.capabilities = capability
        self._payload_factory = payload_factory
        self.invocation_count = 0
        self.last_request: ImageGenerationRequest | None = None

    async def generate_design(
        self,
        request: ImageGenerationRequest,
    ) -> ImageGenerationResponse:
        self.invocation_count += 1
        self.last_request = request
        return self._payload_factory(request)


@dataclass(frozen=True)
class SyntheticGenerationBundle:
    """Complete deterministic test bundle for ImageGenerationService & preflight checks."""

    user_id: UUID
    project: ProjectResponse
    room: RoomResponse
    room_bytes: bytes
    room_sha256: str
    room_analysis: RoomAnalysisResult
    prompt_package: GenerationPromptPackage
    spending_auth: GenerationSpendingAuthorization


def build_base_generation_bundle(
    *,
    settings: Settings,
    output_count: int = 1,
    output_format: AllowedImageMime = "image/jpeg",
    suitability: str = "suitable",
    room_bytes: bytes | None = None,
    design_notes: str | None = "Keep morning sunlight unobstructed.",
    project_status: str = "active",
    authorized: bool = True,
) -> SyntheticGenerationBundle:
    """Builds an internally consistent owner/project/room/analysis/prompt/auth test bundle."""
    user_id = UUID("11111111-1111-1111-1111-111111111111")
    project_id = UUID("22222222-2222-2222-2222-222222222222")
    room_id = UUID("33333333-3333-3333-3333-333333333333")
    object_path = f"{user_id}/{project_id}/{room_id}/{uuid4()}.jpg"
    now = datetime.now(tz=UTC)

    img_bytes = room_bytes or make_textured_room_bytes(400, 300, fmt="JPEG")
    source_sha = hashlib.sha256(img_bytes).hexdigest()

    project = ProjectResponse(
        id=project_id,
        user_id=user_id,
        title="Synthetic Test Home",
        description=None,
        status=project_status,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )
    room = RoomResponse(
        id=room_id,
        project_id=project_id,
        name="Sunlit Living Room",
        room_type="living_room",
        original_image_path=object_path,
        preferred_style_id=None,
        budget_min=Decimal("45000.00"),
        budget_max=Decimal("120000.00"),
        currency="INR",
        design_notes=design_notes,
        created_at=now,
        updated_at=now,
    )

    raw_analysis = build_base_synthetic_analysis(
        detected_room_type="living_room",
        suitability=suitability,
    )
    room_analysis = wrap_synthetic_room_analysis(
        raw_analysis,
        user_selected_room_type="living_room",
        source_sha256=source_sha,
    )
    # Sync source_image_path strictly to canonical owned room object_path.
    room_analysis = room_analysis.model_copy(
        update={
            "provenance": room_analysis.provenance.model_copy(
                update={
                    "source_image_path": object_path,
                    "source_image_width": 400,
                    "source_image_height": 300,
                }
            )
        }
    )

    prefs = DesignPreferences(
        room_type="living_room",
        interior_style_slug="modern-indian",
        design_notes=design_notes,
        budget_min=room.budget_min,
        budget_max=room.budget_max,
        currency="INR",
    )
    prompt_service = InteriorPromptService(settings=settings)
    prompt_package = prompt_service.build_prompt_package(
        room_analysis=room_analysis,
        preferences=prefs,
        target_provider=settings.ai_image_provider or "deterministic_test",
        target_model=settings.ai_image_model or "ruumivo-test-image-v1",
        options=PromptGenerationOptions(
            output_count=output_count,
            output_format=output_format,
            aspect_ratio="4:3",
        ),
        fail_on_blocking_conflict=(suitability != "unsuitable"),
    )

    spending_auth = GenerationSpendingAuthorization(
        authorized=authorized,
        authorized_by="qa-harness" if authorized else None,
        authorization_reference="POC-GENERATION-TEST-001" if authorized else None,
        max_outputs_authorized=max(1, output_count),
        max_estimated_cost_usd=Decimal("0.25"),
    )

    return SyntheticGenerationBundle(
        user_id=user_id,
        project=project,
        room=room,
        room_bytes=img_bytes,
        room_sha256=source_sha,
        room_analysis=room_analysis,
        prompt_package=prompt_package,
        spending_auth=spending_auth,
    )


def make_pipeline_request(
    bundle: SyntheticGenerationBundle,
    *,
    request_id: str = "req-gen-test-001",
    idempotency_key: str | None = "idem-gen-test-001",
    has_verified_ai_consent: bool = True,
    expected_source_sha256: str | None = None,
    seed: int | None = 42,
    timeout_seconds: float | None = 30.0,
    expected_estimated_cost_usd: Decimal | None = Decimal("0.04"),
    max_reference_edge: int | None = None,
) -> GenerationPipelineRequest:
    """Assembles a typed GenerationPipelineRequest from a synthetic bundle."""
    return GenerationPipelineRequest(
        request_id=request_id,
        idempotency_key=idempotency_key,
        user_id=bundle.user_id,
        project=bundle.project,
        room=bundle.room,
        has_verified_ai_consent=has_verified_ai_consent,
        consent_policy_version="dpdp-v1" if has_verified_ai_consent else None,
        expected_source_sha256=expected_source_sha256 or bundle.room_sha256,
        room_analysis=bundle.room_analysis,
        prompt_package=bundle.prompt_package,
        spending_authorization=bundle.spending_auth,
        seed=seed,
        timeout_seconds=timeout_seconds,
        expected_estimated_cost_usd=expected_estimated_cost_usd,
        max_reference_edge=max_reference_edge,
    )


def _artifact_from_bytes(raw_bytes: bytes, *, mime: AllowedImageMime, w: int, h: int) -> GeneratedImageArtifact:
    return GeneratedImageArtifact(
        data=raw_bytes,
        content_type=mime,
        width=w,
        height=h,
        size_bytes=len(raw_bytes),
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
    )


def _usage_fixture(*, image_count: int | None) -> AIUsageMetadata:
    return build_usage_metadata(
        provider="deterministic_test",
        model_id="ruumivo-test-image-v1",
        operation_type="image_generation",
        request_duration_ms=15,
        provider_request_id="sim-fixture-req",
        image_count=image_count,
        is_simulated=True,
    )


def get_sixteen_synthetic_generation_fixtures() -> dict[str, dict[str, Any]]:
    """Returns all 16 deterministic Section 27 offline test fixtures."""
    jpg_ok_a = make_textured_room_bytes(400, 300, fmt="JPEG", color_b=(197, 139, 112))
    jpg_ok_b = make_textured_room_bytes(400, 300, fmt="JPEG", color_b=(85, 110, 92))
    jpg_ok_c = make_textured_room_bytes(400, 300, fmt="JPEG", color_b=(132, 108, 88))
    png_ok = make_textured_room_bytes(400, 300, fmt="PNG", color_b=(160, 110, 82))
    webp_ok = make_textured_room_bytes(400, 300, fmt="WEBP", color_b=(90, 120, 105))
    low_res = make_textured_room_bytes(120, 90, fmt="JPEG", color_b=(180, 120, 90))
    mod_aspect = make_textured_room_bytes(460, 300, fmt="JPEG", color_b=(150, 110, 80))
    bad_aspect = make_textured_room_bytes(700, 200, fmt="JPEG", color_b=(150, 110, 80))
    blank_png = make_uniform_blank_bytes(400, 300, fmt="PNG")
    exif_jpg = make_textured_room_bytes(400, 300, fmt="JPEG", include_exif=True)
    oversized_png = make_textured_room_bytes(3200, 2400, fmt="JPEG", color_b=(95, 125, 115))

    return {
        "01_single_jpeg_ok": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-01",
                images=(_artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=15,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "02_multi_three_variants_ok": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-02",
                images=(
                    _artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),
                    _artifact_from_bytes(jpg_ok_b, mime="image/jpeg", w=400, h=300),
                    _artifact_from_bytes(jpg_ok_c, mime="image/jpeg", w=400, h=300),
                ),
                usage=_usage_fixture(image_count=3),
                duration_ms=25,
                is_simulated=True,
            ),
            "expected_output_count": 3,
            "expected_output_format": "image/jpeg",
        },
        "03_png_output_ok": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-03",
                images=(_artifact_from_bytes(png_ok, mime="image/png", w=400, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=14,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/png",
        },
        "04_webp_unsupported_by_capability": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-04",
                images=(_artifact_from_bytes(webp_ok, mime="image/webp", w=400, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=14,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "05_partial_multi_output_warning": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-05",
                images=(
                    _artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),
                    _artifact_from_bytes(jpg_ok_b, mime="image/jpeg", w=400, h=300),
                ),
                usage=_usage_fixture(image_count=2),
                duration_ms=18,
                is_simulated=True,
            ),
            "expected_output_count": 3,
            "expected_output_format": "image/jpeg",
        },
        "06_duplicate_multi_output_warning": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-06",
                images=(
                    _artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),
                    _artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),
                ),
                usage=_usage_fixture(image_count=2),
                duration_ms=18,
                is_simulated=True,
            ),
            "expected_output_count": 2,
            "expected_output_format": "image/jpeg",
        },
        "07_low_resolution_warning": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-07",
                images=(_artifact_from_bytes(low_res, mime="image/jpeg", w=120, h=90),),
                usage=_usage_fixture(image_count=1),
                duration_ms=12,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "08_moderate_aspect_shift_warning": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-08",
                images=(_artifact_from_bytes(mod_aspect, mime="image/jpeg", w=460, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=12,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "09_corrupt_bytes_invalid": {
            "raw_bytes": b"NOT-A-VALID-IMAGE-STREAM",
        },
        "10_blank_uniform_invalid": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-10",
                images=(_artifact_from_bytes(blank_png, mime="image/png", w=400, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=10,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/png",
        },
        "11_extreme_aspect_distortion_invalid": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-11",
                images=(_artifact_from_bytes(bad_aspect, mime="image/jpeg", w=700, h=200),),
                usage=_usage_fixture(image_count=1),
                duration_ms=10,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "12_oversized_bytes_invalid": {
            "raw_bytes": oversized_png,
        },
        "13_oversized_pixels_invalid": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-13",
                images=(_artifact_from_bytes(oversized_png, mime="image/jpeg", w=3200, h=2400),),
                usage=_usage_fixture(image_count=1),
                duration_ms=10,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "14_exif_stripped_and_normalized": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-14",
                images=(_artifact_from_bytes(exif_jpg, mime="image/jpeg", w=400, h=300),),
                usage=_usage_fixture(image_count=1),
                duration_ms=10,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
        "15_base64_valid_and_malformed": {
            "valid_b64": base64.b64encode(jpg_ok_a).decode("ascii"),
            "malformed_b64": "%%%not-valid-base64%%%",
        },
        "16_missing_usage_metadata": {
            "response": ImageGenerationResponse(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                provider_request_id="fix-16",
                images=(_artifact_from_bytes(jpg_ok_a, mime="image/jpeg", w=400, h=300),),
                usage=_usage_fixture(image_count=None),
                duration_ms=12,
                is_simulated=True,
            ),
            "expected_output_count": 1,
            "expected_output_format": "image/jpeg",
        },
    }
