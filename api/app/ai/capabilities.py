"""Internal AI model capability registry and pre-flight parameter validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ai.errors import AIConfigurationInvalidError, AIModelUnsupportedError
from app.ai.usage import AIOperationType

ApprovalState = Literal["approved_test_only", "approved", "pending_approval"]

# Candidate external providers from PART 12.1 remaining gated pending explicit approval & SDK installs.
PENDING_APPROVAL_PROVIDER_HINTS: dict[str, str] = {
    "vertex_ai": "Google Cloud Vertex AI is pending PART 12.1 stakeholder/legal approval and SDK installation.",
    "google_gemini": "Gemini API integration is pending PART 12.1 stakeholder/legal approval and SDK installation.",
    "gemini": "Gemini API integration is pending PART 12.1 stakeholder/legal approval and SDK installation.",
    "openai": "OpenAI integration is pending PART 12.1 stakeholder/Org verification and SDK installation.",
    "bfl": "Black Forest Labs API is excluded/pending due to non-enterprise ZDR limits.",
    "stability": "Stability AI integration is pending Phase B structural fallback approval.",
    "anthropic": "Anthropic integration is not selected/approved for the active stack.",
}


class ModelCapabilitySpec(BaseModel):
    """Verified capability matrix entry for one approved or test-only AI model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=2, max_length=80)
    model_id: str = Field(min_length=2, max_length=80)
    operation: AIOperationType
    approval_state: ApprovalState
    requires_api_key: bool = True
    allow_in_production: bool = False
    supports_vision_input: bool = False
    supports_multi_image_comparison: bool = False
    supports_structured_output: bool = False
    supports_reference_image_edit: bool = False
    supports_mask_editing: bool = False
    supports_region_instructions: bool = False
    supports_object_addition: bool = False
    supports_object_removal: bool = False
    supports_inpainting: bool = False
    supports_aspect_ratio_preservation: bool = False
    supports_localized_appearance_edit: bool = False
    supports_color_conditioning: bool = False
    supports_material_reference_conditioning: bool = False
    supports_texture_editing: bool = False
    supports_finish_editing: bool = False
    supports_multiple_outputs: bool = False
    max_outputs_per_request: int = Field(default=1, ge=1, le=3)
    supported_input_formats: tuple[str, ...] = ("image/jpeg", "image/png", "image/webp")
    supported_output_formats: tuple[str, ...] = ("image/jpeg", "image/png")
    supported_aspect_ratios: tuple[str, ...] = ()
    supported_resolutions: tuple[str, ...] = ()
    supports_negative_prompt: bool = False
    supports_seed: bool = False
    supports_depth_or_edge_conditioning: bool = False
    supports_strength: bool = False
    supports_usage_reporting: bool = True
    supports_provider_idempotency: bool = False
    supports_async_operations: bool = False
    supports_provider_cancellation: bool = False
    max_input_image_bytes: int = Field(default=15 * 1024 * 1024, ge=1024)
    documentation_source: str = Field(min_length=3, max_length=240)
    notes: str = Field(default="", max_length=500)


class CapabilityRegistry:
    """In-memory registry rejecting unapproved providers, unknown models, and unsupported options."""

    def __init__(self, specs: tuple[ModelCapabilitySpec, ...] = ()) -> None:
        self._specs: dict[tuple[AIOperationType, str, str], ModelCapabilitySpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: ModelCapabilitySpec) -> None:
        """Registers or replaces a capability specification cleanly by (operation, provider, model)."""
        key = (spec.operation, spec.provider.lower(), spec.model_id.lower())
        self._specs[key] = spec

    def get(
        self,
        *,
        operation: AIOperationType,
        provider: str,
        model_id: str,
    ) -> ModelCapabilitySpec | None:
        """Looks up a registered capability descriptor or returns None."""
        return self._specs.get((operation, provider.lower(), model_id.lower()))

    def require(
        self,
        *,
        operation: AIOperationType,
        provider: str,
        model_id: str,
    ) -> ModelCapabilitySpec:
        """Returns an approved capability spec or raises a clear configuration/model error."""
        normalized_provider = provider.lower()
        normalized_model = model_id.lower()
        spec = self._specs.get((operation, normalized_provider, normalized_model))
        if spec is None:
            if normalized_provider in PENDING_APPROVAL_PROVIDER_HINTS:
                raise AIConfigurationInvalidError(
                    message=PENDING_APPROVAL_PROVIDER_HINTS[normalized_provider],
                    provider=normalized_provider,
                    model_id=normalized_model,
                )
            raise AIModelUnsupportedError(
                message=(
                    f"AI provider '{normalized_provider}' and model '{normalized_model}' "
                    f"are not registered for '{operation}'."
                ),
                provider=normalized_provider,
                model_id=normalized_model,
            )

        if spec.approval_state == "pending_approval":
            raise AIConfigurationInvalidError(
                message=(
                    f"AI model '{spec.provider}/{spec.model_id}' is pending explicit approval "
                    "and cannot be invoked."
                ),
                provider=spec.provider,
                model_id=spec.model_id,
            )
        return spec

    def list_specs(self) -> tuple[ModelCapabilitySpec, ...]:
        """Returns all registered capability specs in deterministic order."""
        return tuple(self._specs[key] for key in sorted(self._specs))


def create_default_capability_registry() -> CapabilityRegistry:
    """Creates the default backend registry containing only safe test-only adapters.

    No external third-party models are active until PART 12.1 stakeholder approval
    and PART 11.9 live PostgreSQL verification are explicitly completed.
    """
    return CapabilityRegistry(
        specs=(
            ModelCapabilitySpec(
                provider="deterministic_test",
                model_id="ruumivo-test-vision-v1",
                operation="vision_analysis",
                approval_state="approved_test_only",
                requires_api_key=False,
                allow_in_production=False,
                supports_vision_input=True,
                supports_structured_output=True,
                supports_usage_reporting=True,
                max_input_image_bytes=15 * 1024 * 1024,
                documentation_source="Internal deterministic test fixture specification",
                notes="Non-network offline test fixture; strictly blocked in production.",
            ),
            ModelCapabilitySpec(
                provider="deterministic_test",
                model_id="ruumivo-test-image-v1",
                operation="image_generation",
                approval_state="approved_test_only",
                requires_api_key=False,
                allow_in_production=False,
                supports_reference_image_edit=True,
                supports_mask_editing=True,
                supports_region_instructions=True,
                supports_object_addition=True,
                supports_object_removal=True,
                supports_inpainting=True,
                supports_aspect_ratio_preservation=True,
                supports_localized_appearance_edit=True,
                supports_color_conditioning=True,
                supports_material_reference_conditioning=True,
                supports_texture_editing=True,
                supports_finish_editing=True,
                supports_multiple_outputs=True,
                max_outputs_per_request=3,
                supported_aspect_ratios=("4:3", "3:2", "1:1", "16:9", "3:4"),
                supported_resolutions=("1024x768", "1024x1024", "1536x1024"),
                supports_negative_prompt=True,
                supports_seed=True,
                supports_strength=True,
                supports_usage_reporting=True,
                max_input_image_bytes=15 * 1024 * 1024,
                documentation_source="Internal deterministic test fixture specification",
                notes="Non-network offline test fixture; strictly blocked in production.",
            ),
        )
    )
