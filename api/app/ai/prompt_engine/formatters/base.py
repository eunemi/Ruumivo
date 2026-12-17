"""Capability-aware provider formatting without unsupported flags or external SDK calls."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import AllowedImageMime
from app.ai.errors import AIInvalidInputError, AIModelUnsupportedError
from app.ai.prompt_engine.schemas import DesignPlan, PromptSupportedOptions
from app.ai.prompt_engine.templates.interior_v1 import DEFAULT_VISUAL_AVOIDANCES
from app.core.config import Settings

PROVIDER_FORMATTER_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class FormattedProviderPrompt:
    """Validated provider-specific instructions, optional negative prompt, and capabilities."""

    generation_instructions: str
    negative_prompt: str | None
    supported_options: PromptSupportedOptions
    used_inline_avoidances: bool


def format_prompt_for_capability(
    *,
    rendered_instructions: str,
    plan: DesignPlan,
    capability: ModelCapabilitySpec,
    settings: Settings,
    output_count: int = 1,
    output_format: AllowedImageMime = "image/jpeg",
    aspect_ratio: str | None = None,
    target_resolution: str | None = None,
    requested_strength: float | None = None,
    use_negative_prompt_field: bool = True,
) -> FormattedProviderPrompt:
    """Validates generation parameters cleanly against ModelCapabilitySpec without silent drops."""
    if not capability.supports_reference_image_edit:
        raise AIModelUnsupportedError(
            message="Selected model capability does not support image-to-image reference editing.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    max_allowed_outputs = min(settings.ai_max_output_images, capability.max_outputs_per_request)
    if output_count < 1 or output_count > max_allowed_outputs:
        raise AIInvalidInputError(
            message=f"Requested output_count={output_count} exceeds configured limit ({max_allowed_outputs}).",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if output_count > 1 and not capability.supports_multiple_outputs:
        raise AIModelUnsupportedError(
            message="Selected model does not support generating multiple outputs.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if output_format not in capability.supported_output_formats:
        raise AIModelUnsupportedError(
            message=f"Output format '{output_format}' is not supported by selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if aspect_ratio is not None:
        if (
            not capability.supported_aspect_ratios
            or aspect_ratio not in capability.supported_aspect_ratios
        ):
            raise AIModelUnsupportedError(
                message=f"Aspect ratio '{aspect_ratio}' is not supported by selected model.",
                provider=capability.provider,
                model_id=capability.model_id,
            )

    if target_resolution is not None:
        if (
            not capability.supported_resolutions
            or target_resolution not in capability.supported_resolutions
        ):
            raise AIModelUnsupportedError(
                message=f"Resolution '{target_resolution}' is not supported by selected model.",
                provider=capability.provider,
                model_id=capability.model_id,
            )

    if requested_strength is not None and not capability.supports_strength:
        raise AIModelUnsupportedError(
            message="Strength conditioning is not supported by selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    negative_text: str | None = None
    used_inline = True
    if use_negative_prompt_field and capability.supports_negative_prompt:
        neg_items = list(DEFAULT_VISUAL_AVOIDANCES) + list(plan.selected_style.visual_avoidances)
        negative_text = "; ".join(neg_items)[:1500]
        used_inline = False

    options = PromptSupportedOptions(
        output_count=output_count,
        output_format=output_format,
        aspect_ratio=aspect_ratio,
        target_resolution=target_resolution,
        conditioning_strength=requested_strength,
        supports_negative_prompt=capability.supports_negative_prompt,
        supports_seed=capability.supports_seed,
        supports_mask_editing=capability.supports_mask_editing,
    )
    return FormattedProviderPrompt(
        generation_instructions=rendered_instructions,
        negative_prompt=negative_text,
        supported_options=options,
        used_inline_avoidances=used_inline,
    )
