"""Mask-editing capability validation and optional paired multimodal comparison interfaces."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.ai.capabilities import CapabilityRegistry, ModelCapabilitySpec
from app.ai.contracts import TrustedImageInput, validate_request_has_no_remote_urls
from app.ai.errors import (
    AIBudgetExceededError,
    AIConfigurationInvalidError,
    AIDisabledError,
    AIInvalidInputError,
    AIModelUnsupportedError,
    AIOutcomeUnknownError,
    AIRequestTimeoutError,
)
from app.ai.generation.schemas import GenerationSpendingAuthorization
from app.ai.geometry_preservation.schemas import GeneratedImageObservations
from app.ai.room_understanding.schemas import VisionRoomAnalysisOutput
from app.ai.room_understanding.validation import _INJECTION_OR_CODE_RE
from app.ai.usage import AIUsageMetadata
from app.core.config import Settings
from app.core.errors import AuthorizationForbiddenError

MaskPolaritySemantics = Literal[
    "white_editable_black_protected",
    "transparent_alpha_editable_opaque_protected",
    "explicit_provider_spec_required",
]


class MaskSpecificationContract(BaseModel):
    """Typed mask-editing metadata requiring explicit provider polarity and dimension match."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width: int = Field(ge=1)
    height: int = Field(ge=1)
    semantics: MaskPolaritySemantics = "explicit_provider_spec_required"
    protected_regions: tuple[str, ...] = ()
    editable_regions: tuple[str, ...] = ()
    source_orientation_verified: bool = True


@dataclass(frozen=True)
class MaskCapabilityReport:
    """Compatibility outcome verifying mask editing support for a selected model."""

    supported: bool
    reason: str
    fallback_strategy: str


def validate_mask_contract_for_capability(
    *,
    mask: MaskSpecificationContract,
    reference_width: int,
    reference_height: int,
    capability: ModelCapabilitySpec,
) -> MaskCapabilityReport:
    """Validates mask dimensions and provider polarity without making cross-vendor assumptions."""
    if not capability.supports_mask_editing:
        return MaskCapabilityReport(
            supported=False,
            reason=(
                f"Model '{capability.provider}/{capability.model_id}' does not expose verified binary mask editing."
            ),
            fallback_strategy="Use reference-image editing with explicit architectural preservation directives.",
        )

    if (mask.width, mask.height) != (reference_width, reference_height):
        raise AIInvalidInputError(
            message=(
                f"Mask dimensions ({mask.width}x{mask.height}) must match reference image "
                f"({reference_width}x{reference_height})."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if not mask.source_orientation_verified:
        raise AIInvalidInputError(
            message="Mask orientation must be verified relative to the transposed reference photo.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if mask.semantics == "explicit_provider_spec_required":
        raise AIInvalidInputError(
            message="Provider-specific mask region polarity must be declared explicitly before invocation.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    return MaskCapabilityReport(
        supported=True,
        reason="Mask dimensions, orientation, and provider polarity validated.",
        fallback_strategy="Direct reference-image editing remains active alongside verified mask.",
    )


class PairedComparisonInput(BaseModel):
    """Restricted payload passed to an explicitly authorized paired-image vision adapter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(min_length=4, max_length=128)
    original_image: TrustedImageInput
    generated_image: TrustedImageInput
    instructions: str = Field(min_length=16, max_length=6000)
    model_id: str = Field(min_length=2, max_length=80)
    timeout_seconds: float = Field(gt=0.0, le=600.0)


class PairedComparisonResponse(BaseModel):
    """Normalized untrusted observations returned by a paired-image comparison adapter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    provider_request_id: str | None = Field(default=None, max_length=160)
    observations: GeneratedImageObservations
    usage: AIUsageMetadata
    duration_ms: int = Field(ge=0)
    is_simulated: bool = False


class PairedComparisonAdapter(Protocol):
    """Optional multi-image Vision adapter protocol preserving provider independence."""

    capabilities: ModelCapabilitySpec

    async def compare_rooms(self, request: PairedComparisonInput) -> PairedComparisonResponse: ...


def sanitize_untrusted_observations(
    observations: GeneratedImageObservations,
) -> GeneratedImageObservations:
    """Rejects prompt-injection strings or malicious URLs inside untrusted model observations."""
    texts: list[str] = list(observations.limitations) + list(observations.preserved_user_items_observed)
    if observations.perspective_notes:
        texts.append(observations.perspective_notes)
    if observations.room_analysis is not None:
        texts.append(observations.room_analysis.room_description)
        texts.extend(observations.room_analysis.uncertainties)
        texts.extend(observations.room_analysis.analysis_limitations)
        for feat in observations.room_analysis.architectural_features:
            texts.append(feat.description)
        # Re-validate structured schema strictly via Pydantic
        VisionRoomAnalysisOutput.model_validate(observations.room_analysis.model_dump())

    for text in texts:
        if _INJECTION_OR_CODE_RE.search(text):
            raise AIInvalidInputError(
                message="Untrusted geometry observation payload contained forbidden script or instruction override text."
            )
    return observations


def validate_paired_comparison_prereqs(
    *,
    settings: Settings,
    capability_registry: CapabilityRegistry,
    allow_multimodal_comparison: bool,
    has_verified_ai_consent: bool,
    spending_authorization: GenerationSpendingAuthorization | None,
) -> ModelCapabilitySpec:
    """Enforces enablement, multi-image support, DPDP consent, and explicit spend approval."""
    if not allow_multimodal_comparison:
        raise AIConfigurationInvalidError(
            message="Paired multimodal geometry comparison was not explicitly enabled for this request."
        )
    if not settings.ai_enabled:
        raise AIDisabledError(
            message="External multimodal geometry comparison requires AI_ENABLED=true."
        )

    provider = settings.ai_vision_provider
    model_id = settings.ai_vision_model
    if not provider or not model_id:
        raise AIConfigurationInvalidError(
            message="AI_VISION_PROVIDER and AI_VISION_MODEL must be configured for paired comparison."
        )

    capability = capability_registry.require(
        operation="vision_analysis",
        provider=provider,
        model_id=model_id,
    )
    if settings.is_production and (
        capability.approval_state == "approved_test_only" or not capability.allow_in_production
    ):
        raise AIModelUnsupportedError(
            message="Test-only comparison adapters are disabled in production environments.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if capability.requires_api_key and not settings.ai_vision_api_key:
        raise AIConfigurationInvalidError(
            message="Missing required AI_VISION_API_KEY for multimodal room comparison.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if not capability.supports_vision_input or not capability.supports_multi_image_comparison:
        raise AIModelUnsupportedError(
            message="Selected vision model lacks verified multi-image comparison capability.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if not has_verified_ai_consent:
        raise AuthorizationForbiddenError(
            code="ai_consent_required",
            message="Explicit AI photograph processing consent is required before multimodal comparison.",
        )
    if spending_authorization is None or not spending_authorization.authorized:
        raise AIBudgetExceededError(
            message="Explicit spending authorization is required before invoking paid multimodal comparison.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    return capability


async def execute_paired_comparison(
    *,
    adapter: PairedComparisonAdapter,
    payload: PairedComparisonInput,
    timeout_seconds: float,
) -> PairedComparisonResponse:
    """Executes one bounded paired comparison call with zero automatic billable retries."""
    validate_request_has_no_remote_urls(payload.instructions)
    try:
        response = await asyncio.wait_for(
            adapter.compare_rooms(payload),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        raise AIRequestTimeoutError(
            message="Paired multimodal geometry comparison timed out before completion.",
            outcome_uncertain=True,
            safe_to_auto_retry=False,
            provider=adapter.capabilities.provider,
            model_id=adapter.capabilities.model_id,
        ) from exc
    except Exception as exc:
        if hasattr(exc, "error_code"):
            raise
        raise AIOutcomeUnknownError(
            message="Unexpected multimodal geometry comparison error after provider dispatch.",
            provider=adapter.capabilities.provider,
            model_id=adapter.capabilities.model_id,
        ) from exc

    sanitize_untrusted_observations(response.observations)
    return response
