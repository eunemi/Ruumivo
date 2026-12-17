"""Deterministic offline test adapters for CI/unit testing without credentials or network access.

Test results emitted here ALWAYS set is_simulated=True and are strictly rejected in production.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
import io
from typing import Any, Literal

from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import (
    ImageGenerationRequest,
    ImageGenerationResponse,
    VisionAnalysisRequest,
    VisionAnalysisResponse,
    parse_untrusted_structured_json,
)
from app.ai.errors import (
    AIAuthenticationFailedError,
    AIConfigurationInvalidError,
    AIContentRejectedError,
    AIModelUnsupportedError,
    AIOutcomeUnknownError,
    AIProviderUnavailableError,
    AIRateLimitedError,
)
from app.ai.media import validate_generated_image_output
from app.ai.providers.base import (
    BaseImageGenerationProvider,
    BaseVisionProvider,
    execute_bounded_ai_operation,
    validate_image_request_capabilities,
    validate_vision_request_capabilities,
)
from app.ai.usage import build_usage_metadata
from app.core.config import Settings

SimulationMode = Literal[
    "succeed",
    "missing_usage",
    "malformed_json",
    "schema_mismatch",
    "auth_failed",
    "rate_limited",
    "rate_limited_then_succeed",
    "timeout_uncertain",
    "provider_unavailable_uncertain",
    "content_rejected",
    "outcome_unknown",
    "oversized_output",
    "corrupt_output",
]


class _DefaultFixtureVisionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected_room_type: str
    is_usable_interior: bool
    is_simulated_fixture: Literal[True] = True
    notes: str


def _ensure_test_adapter_permitted(
    settings: Settings,
    *,
    capability: ModelCapabilitySpec,
) -> None:
    if settings.is_production:
        raise AIModelUnsupportedError(
            message="Deterministic test AI adapters are blocked in production.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if not settings.ai_test_adapters_enabled:
        raise AIConfigurationInvalidError(
            message="AI_TEST_ADAPTERS_ENABLED must be true to execute deterministic test adapters.",
            provider=capability.provider,
            model_id=capability.model_id,
        )


def _render_fixture_image_bytes(
    *,
    width: int = 512,
    height: int = 384,
    content_type: str = "image/jpeg",
    variation_index: int = 1,
) -> bytes:
    """Renders a clearly marked offline placeholder image cleanly without auxiliary EXIF metadata."""
    base_rgb = (248, 246, 240) if variation_index == 1 else (239, 233, 223)
    img = Image.new("RGB", (width, height), color=base_rgb)
    try:
        draw = ImageDraw.Draw(img)
        draw.rectangle([24, 24, width - 24, height - 24], outline=(70, 84, 66), width=3)
        buf = io.BytesIO()
        fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}.get(
            content_type, "JPEG"
        )
        img.save(buf, format=fmt)
        return buf.getvalue()
    finally:
        img.close()


def _raise_simulated_fault(
    mode: SimulationMode,
    *,
    provider: str,
    model_id: str,
    attempt_number: int,
) -> None:
    if mode == "auth_failed":
        raise AIAuthenticationFailedError(
            provider=provider,
            model_id=model_id,
            provider_request_id=f"sim-req-auth-{attempt_number}",
        )
    if mode == "rate_limited" or (mode == "rate_limited_then_succeed" and attempt_number == 1):
        raise AIRateLimitedError(
            safe_to_auto_retry=True,
            retry_after_seconds=0.05,
            provider=provider,
            model_id=model_id,
            provider_request_id=f"sim-req-429-{attempt_number}",
        )
    if mode == "provider_unavailable_uncertain":
        raise AIProviderUnavailableError(
            message="Simulated upstream 503 after billable dispatch.",
            safe_to_auto_retry=False,
            outcome_uncertain=True,
            provider=provider,
            model_id=model_id,
            provider_request_id=f"sim-req-503-{attempt_number}",
        )
    if mode == "content_rejected":
        raise AIContentRejectedError(
            provider=provider,
            model_id=model_id,
            provider_request_id=f"sim-req-safety-{attempt_number}",
        )
    if mode == "outcome_unknown":
        raise AIOutcomeUnknownError(
            provider=provider,
            model_id=model_id,
            provider_request_id=f"sim-req-unknown-{attempt_number}",
        )


def _build_default_room_understanding_fixture() -> dict[str, Any]:
    """Builds a minimal synthetic 1.0.0 room analysis payload without circular imports."""
    return {
        "schema_version": "1.0.0",
        "room_type": {
            "detected_room_type": "living_room",
            "supporting_observations": ["Synthetic fixture sofa and window frame visible."],
            "is_multi_purpose": False,
            "secondary_room_type": None,
            "uncertainty_note": "Simulated offline fixture — not generated by a live model.",
        },
        "room_description": "Synthetic offline test living room photograph containing basic seating and daylight window.",
        "image_quality": {
            "suitability": "suitable",
            "issues": [],
            "assessment_summary": "Synthetic room frame appears sufficiently clear for fixture testing.",
            "guidance_for_user": None,
        },
        "architectural_features": [
            {
                "feature_type": "wall",
                "description": "Primary rear wall plane visible behind seating.",
                "location": "background",
                "visibility": "clearly_visible",
                "preservation_recommendation": "Preserve wall geometry and room corner proportions.",
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
        "openings": [
            {
                "opening_type": "window",
                "location": "left_of_frame",
                "frame_characteristics": "Rectangular framed window opening.",
                "visibility": "clearly_visible",
                "wall_relationship": "Set along left exterior wall.",
                "preservation_constraint": "Keep window position and daylight source intact.",
                "count_is_uncertain": False,
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
        "ceiling": {
            "ceiling_type": "flat_ceiling",
            "additional_features": [],
            "apparent_color": "Off-White",
            "visible_condition_note": "Plain ceiling plane in upper frame.",
            "uncertainty_note": None,
        },
        "flooring": {
            "material_appearance": "tile",
            "apparent_color": "Warm Ivory",
            "pattern_description": "Even ceramic-like tile grid.",
            "visible_condition_note": "Floor partially covered by seating area.",
            "uncertainty_note": "True material composition cannot be verified visually.",
        },
        "existing_furniture": [
            {
                "category": "sofa",
                "description": "Neutral upholstered three-seater sofa in center frame.",
                "location": "center_frame",
                "apparent_color": "Warm Gray",
                "apparent_material": "fabric",
                "visibility": "clearly_visible",
                "fixity": "movable",
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
        "decorative_elements": [
            {
                "category": "curtains",
                "description": "Light fabric drapery framing the left window.",
                "location": "left_of_frame",
                "apparent_color": "Soft Beige",
                "apparent_material": "fabric",
                "visibility": "partially_occluded",
                "fixity": "movable",
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
        "lighting": {
            "lighting_condition": "natural_daylight",
            "overall_description": "Balanced indirect daylight entering from the left side.",
            "visible_light_sources": ["Left window daylight"],
            "brightness_category": "moderate",
            "color_temperature_appearance": "neutral",
            "apparent_shadow_direction": "Toward right foreground",
            "lighting_opportunities": ["Add a warm ambient floor lamp near the corner."],
            "uncertainties": [],
        },
        "dominant_colors": [
            {
                "color_name": "Warm Ivory",
                "approximate_hex": "#F8F6F0",
                "associated_surface_or_object": "Primary walls",
                "source": "vision_model_estimate",
                "uncertainty_note": "Visual tone varies with camera exposure.",
            }
        ],
        "visible_materials": [
            {
                "material_category": "painted_surface",
                "associated_surface_or_object": "Interior walls",
                "description": "Matte-like light neutral wall finish.",
                "uncertainty_note": "Exact finish sheen cannot be verified from a compressed photo.",
            }
        ],
        "spatial_observations": [
            {
                "subject": "Sofa",
                "relation": "near_window",
                "reference_feature": "Left window",
                "description": "Sofa rests near the left window in center midground.",
                "is_uncertain": False,
            }
        ],
        "preservation_constraints": [
            {
                "category": "window_locations",
                "instruction": "Maintain left window aperture size and frame position.",
                "related_feature": "Left window",
                "is_uncertain": False,
            }
        ],
        "design_opportunities": [
            {
                "category": "complementary_textiles",
                "suggestion": "Introduce textured woven cushions and a grounded area rug.",
                "rationale": "Adds warmth without altering walls or layout.",
            }
        ],
        "uncertainties": ["Right rear corner outside camera field of view is unobservable."],
        "analysis_limitations": [
            "Synthetic test fixture response; not produced by live visual inspection."
        ],
    }


class DeterministicTestVisionProvider(BaseVisionProvider):
    """Offline test adapter implementing BaseVisionProvider with configurable fault modes."""

    def __init__(
        self,
        *,
        settings: Settings,
        capabilities: ModelCapabilitySpec,
        simulation_mode: SimulationMode = "succeed",
        simulated_delay_seconds: float = 0.0,
        structured_output_override: dict[str, Any] | None = None,
    ) -> None:
        _ensure_test_adapter_permitted(settings, capability=capabilities)
        self._settings = settings
        self.capabilities = capabilities
        self.simulation_mode = simulation_mode
        self.simulated_delay_seconds = simulated_delay_seconds
        self.structured_output_override = structured_output_override
        self.invocation_count = 0

    async def analyze_room(
        self,
        request: VisionAnalysisRequest,
    ) -> VisionAnalysisResponse:
        _ensure_test_adapter_permitted(self._settings, capability=self.capabilities)
        validate_vision_request_capabilities(
            request,
            capability=self.capabilities,
            settings=self._settings,
        )

        async def _invoke() -> VisionAnalysisResponse:
            self.invocation_count += 1
            if self.simulated_delay_seconds > 0:
                await asyncio.sleep(self.simulated_delay_seconds)
            if self.simulation_mode == "timeout_uncertain":
                await asyncio.sleep(request.timeout_seconds + 0.5)

            _raise_simulated_fault(
                self.simulation_mode,
                provider=self.capabilities.provider,
                model_id=self.capabilities.model_id,
                attempt_number=self.invocation_count,
            )

            provider_req_id = f"sim-vis-{request.request_id}-{self.invocation_count}"
            if self.simulation_mode == "malformed_json":
                parse_untrusted_structured_json(
                    "{not valid json",
                    schema_model=_DefaultFixtureVisionSchema,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                )
            elif self.simulation_mode == "schema_mismatch":
                parse_untrusted_structured_json(
                    {"unexpected_key": 123},
                    schema_model=_DefaultFixtureVisionSchema,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                )

            schema_props = request.response_json_schema.get("properties", {})
            expects_full_room_schema = (
                isinstance(schema_props, dict)
                and "schema_version" in schema_props
                and "architectural_features" in schema_props
            )

            if self.structured_output_override is not None:
                structured_payload = dict(self.structured_output_override)
            elif expects_full_room_schema:
                structured_payload = _build_default_room_understanding_fixture()
            else:
                raw_output: dict[str, Any] = {
                    "detected_room_type": "living_room",
                    "is_usable_interior": True,
                    "is_simulated_fixture": True,
                    "notes": "Deterministic offline vision fixture — not generated by a live AI model.",
                }
                validated = parse_untrusted_structured_json(
                    raw_output,
                    schema_model=_DefaultFixtureVisionSchema,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                )
                structured_payload = validated.model_dump()

            if self.simulation_mode == "missing_usage":
                usage = build_usage_metadata(
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    operation_type="vision_analysis",
                    request_duration_ms=12,
                    provider_request_id=provider_req_id,
                    is_simulated=True,
                )
            else:
                usage = build_usage_metadata(
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    operation_type="vision_analysis",
                    request_duration_ms=12,
                    provider_request_id=provider_req_id,
                    input_tokens=1500,
                    output_tokens=220,
                    provider_billing_unit="simulated_tokens",
                    provider_billing_amount=Decimal("0"),
                    estimated_cost_usd=Decimal("0.0000"),
                    pricing_reference_version="simulated-test-only",
                    is_simulated=True,
                )

            return VisionAnalysisResponse(
                provider=self.capabilities.provider,
                model_id=self.capabilities.model_id,
                provider_request_id=provider_req_id,
                structured_output=structured_payload,
                usage=usage,
                duration_ms=12,
                is_simulated=True,
            )

        return await execute_bounded_ai_operation(
            settings=self._settings,
            operation="vision_analysis",
            capability=self.capabilities,
            request_id=request.request_id,
            timeout_seconds=request.timeout_seconds,
            invoke=_invoke,
        )


class DeterministicTestImageProvider(BaseImageGenerationProvider):
    """Offline test adapter implementing BaseImageGenerationProvider with fault injection."""

    def __init__(
        self,
        *,
        settings: Settings,
        capabilities: ModelCapabilitySpec,
        simulation_mode: SimulationMode = "succeed",
        simulated_delay_seconds: float = 0.0,
    ) -> None:
        _ensure_test_adapter_permitted(settings, capability=capabilities)
        self._settings = settings
        self.capabilities = capabilities
        self.simulation_mode = simulation_mode
        self.simulated_delay_seconds = simulated_delay_seconds
        self.invocation_count = 0

    async def generate_design(
        self,
        request: ImageGenerationRequest,
    ) -> ImageGenerationResponse:
        _ensure_test_adapter_permitted(self._settings, capability=self.capabilities)
        validate_image_request_capabilities(
            request,
            capability=self.capabilities,
            settings=self._settings,
        )

        async def _invoke() -> ImageGenerationResponse:
            self.invocation_count += 1
            if self.simulated_delay_seconds > 0:
                await asyncio.sleep(self.simulated_delay_seconds)
            if self.simulation_mode == "timeout_uncertain":
                await asyncio.sleep(request.timeout_seconds + 0.5)

            _raise_simulated_fault(
                self.simulation_mode,
                provider=self.capabilities.provider,
                model_id=self.capabilities.model_id,
                attempt_number=self.invocation_count,
            )

            provider_req_id = f"sim-img-{request.request_id}-{self.invocation_count}"
            if self.simulation_mode == "corrupt_output":
                validate_generated_image_output(
                    b"not-a-valid-image",
                    settings=self._settings,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                )
            elif self.simulation_mode == "oversized_output":
                validate_generated_image_output(
                    b"\xff\xd8\xff\xe0" + b"0" * (self._settings.ai_max_input_image_bytes + 64),
                    settings=self._settings,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                )

            artifacts = tuple(
                validate_generated_image_output(
                    _render_fixture_image_bytes(
                        content_type=request.output_format,
                        variation_index=idx + 1,
                    ),
                    settings=self._settings,
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    provider_request_id=provider_req_id,
                    source_reference=f"simulated://{request.request_id}/variation-{idx + 1}",
                )
                for idx in range(request.output_count)
            )

            if self.simulation_mode == "missing_usage":
                usage = build_usage_metadata(
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    operation_type="image_generation",
                    request_duration_ms=25,
                    provider_request_id=provider_req_id,
                    is_simulated=True,
                )
            else:
                usage = build_usage_metadata(
                    provider=self.capabilities.provider,
                    model_id=self.capabilities.model_id,
                    operation_type="image_generation",
                    request_duration_ms=25,
                    provider_request_id=provider_req_id,
                    image_count=len(artifacts),
                    provider_billing_unit="simulated_images",
                    provider_billing_amount=Decimal("0"),
                    estimated_cost_usd=Decimal("0.0000"),
                    pricing_reference_version="simulated-test-only",
                    is_simulated=True,
                )

            return ImageGenerationResponse(
                provider=self.capabilities.provider,
                model_id=self.capabilities.model_id,
                provider_request_id=provider_req_id,
                images=artifacts,
                usage=usage,
                duration_ms=25,
                is_simulated=True,
            )

        return await execute_bounded_ai_operation(
            settings=self._settings,
            operation="image_generation",
            capability=self.capabilities,
            request_id=request.request_id,
            timeout_seconds=request.timeout_seconds,
            invoke=_invoke,
        )
