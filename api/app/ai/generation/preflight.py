"""Pre-flight authorization, feature-flag, consent, prompt, and budget validation."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.capabilities import CapabilityRegistry, ModelCapabilitySpec
from app.ai.contracts import validate_request_has_no_remote_urls
from app.ai.errors import (
    AIBudgetExceededError,
    AIConfigurationInvalidError,
    AIDisabledError,
    AIInvalidInputError,
    AIModelUnsupportedError,
)
from app.ai.generation.schemas import GenerationPipelineRequest
from app.ai.prompt_engine.schemas import PROMPT_PACKAGE_SCHEMA_VERSION
from app.ai.room_understanding.schemas import ROOM_ANALYSIS_SCHEMA_VERSION
from app.core.config import Settings
from app.core.errors import (
    AuthorizationForbiddenError,
    ImageStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from app.integrations.storage import is_valid_owned_room_image_path


@dataclass(frozen=True)
class GenerationPreflightContext:
    """Verified immutable execution inputs produced before reading bytes or invoking models."""

    capability: ModelCapabilitySpec
    object_path: str
    expected_source_sha256: str
    effective_timeout_seconds: float


def validate_generation_preflight(
    request: GenerationPipelineRequest,
    *,
    settings: Settings,
    capability_registry: CapabilityRegistry,
) -> GenerationPreflightContext:
    """Enforces all feature flags, ownership, consent, prompt consistency, and spending gates."""
    if not settings.ai_enabled:
        raise AIDisabledError()

    if not settings.ai_generation_enabled:
        raise AIDisabledError(
            message="AI image generation is currently disabled (AI_GENERATION_ENABLED=false)."
        )

    provider_name = settings.ai_image_provider
    model_id = settings.ai_image_model
    if not provider_name or not model_id:
        raise AIConfigurationInvalidError(
            message="AI_IMAGE_PROVIDER and AI_IMAGE_MODEL must be configured for image generation."
        )

    capability = capability_registry.require(
        operation="image_generation",
        provider=provider_name,
        model_id=model_id,
    )

    if settings.is_production and (
        capability.approval_state == "approved_test_only" or not capability.allow_in_production
    ):
        raise AIModelUnsupportedError(
            message="Test-only or non-production image generation models cannot run in production.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if (
        capability.approval_state == "approved_test_only"
        and not settings.ai_test_adapters_enabled
    ):
        raise AIConfigurationInvalidError(
            message="AI_TEST_ADAPTERS_ENABLED must be true to execute deterministic test image generation.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if capability.requires_api_key and not settings.ai_image_api_key:
        raise AIConfigurationInvalidError(
            message="Missing required backend credential AI_IMAGE_API_KEY for image generation.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if not capability.supports_reference_image_edit:
        raise AIModelUnsupportedError(
            message="Selected model does not support reference-image interior transformation.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if request.project.user_id != request.user_id:
        raise ProjectNotFoundError()

    if request.room.project_id != request.project.id:
        raise RoomNotFoundError()

    if request.project.status == "archived":
        raise ProjectStateConflictError(
            message="Archived projects are read-only and cannot initiate AI image generation."
        )

    object_path = request.room.original_image_path
    if not object_path or not is_valid_owned_room_image_path(
        object_path,
        user_id=request.user_id,
        project_id=request.project.id,
        room_id=request.room.id,
    ):
        raise RoomImageNotFoundError(
            message="Room must have an active verified photograph before AI image generation."
        )

    if not request.has_verified_ai_consent:
        raise AuthorizationForbiddenError(
            code="ai_consent_required",
            message="Explicit AI photograph processing consent is required before AI image generation.",
        )

    if request.room_analysis.schema_version != ROOM_ANALYSIS_SCHEMA_VERSION:
        raise AIInvalidInputError(
            message=f"Unsupported room analysis version '{request.room_analysis.schema_version}'."
        )

    if request.room_analysis.analysis.image_quality.suitability == "unsuitable":
        raise AIInvalidInputError(
            message="Room photograph was assessed as unsuitable for AI interior transformation."
        )

    if request.room_analysis.provenance.source_image_path != object_path:
        raise ImageStateConflictError(
            message="Room analysis provenance path does not match active room photograph."
        )

    if request.prompt_package.schema_version != PROMPT_PACKAGE_SCHEMA_VERSION:
        raise AIInvalidInputError(
            message=f"Unsupported prompt package version '{request.prompt_package.schema_version}'."
        )

    if request.prompt_package.room_analysis_version != request.room_analysis.schema_version:
        raise AIInvalidInputError(
            message="Prompt package room_analysis_version mismatches analyzed room schema."
        )

    analysis_sha = request.room_analysis.provenance.source_image_sha256.lower()
    prompt_sha = request.prompt_package.source_image_identity.lower()
    if analysis_sha != prompt_sha:
        raise ImageStateConflictError(
            message="Prompt package source SHA-256 does not match room analysis provenance."
        )

    if (
        request.expected_source_sha256 is not None
        and request.expected_source_sha256.lower() != analysis_sha
    ):
        raise ImageStateConflictError(
            message="Requested expected_source_sha256 does not match current room analysis provenance."
        )

    blocking_conflicts = [
        c
        for c in request.prompt_package.design_plan.unresolved_conflicts
        if c.severity == "blocking"
    ]
    if blocking_conflicts:
        raise AIInvalidInputError(
            message=(
                f"Generation blocked by unresolved design conflict ({blocking_conflicts[0].conflict_id}): "
                f"{blocking_conflicts[0].summary}"
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if (
        request.prompt_package.provider.lower() != capability.provider.lower()
        or request.prompt_package.model.lower() != capability.model_id.lower()
    ):
        raise AIInvalidInputError(
            message=(
                "Prompt package target provider/model does not match configured AI image generation model."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )

    validate_request_has_no_remote_urls(request.prompt_package.generation_instructions)

    opts = request.prompt_package.supported_generation_options
    max_outputs = min(
        settings.resolved_generation_max_output_images,
        capability.max_outputs_per_request,
    )
    if opts.output_count > max_outputs:
        raise AIInvalidInputError(
            message=f"Requested output_count={opts.output_count} exceeds configured limit ({max_outputs}).",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if opts.output_count > 1 and not capability.supports_multiple_outputs:
        raise AIModelUnsupportedError(
            message="Selected model does not support generating multiple outputs per request.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if opts.output_format not in capability.supported_output_formats:
        raise AIModelUnsupportedError(
            message=f"Output format '{opts.output_format}' is not supported by selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.seed is not None and not capability.supports_seed:
        raise AIModelUnsupportedError(
            message="Deterministic seed control is not supported by selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    auth = request.spending_authorization
    if not auth.authorized:
        raise AIBudgetExceededError(
            message="Explicit spending authorization is required before AI image generation.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if capability.approval_state != "approved_test_only" and (
        not auth.authorized_by or not auth.authorization_reference
    ):
        raise AIBudgetExceededError(
            message="Live AI generation requires named approver and authorization reference.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if opts.output_count > auth.max_outputs_authorized:
        raise AIBudgetExceededError(
            message=(
                f"Requested output_count={opts.output_count} exceeds authorized spending limit "
                f"({auth.max_outputs_authorized})."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )

    if (
        request.expected_estimated_cost_usd is not None
        and auth.max_estimated_cost_usd is not None
        and request.expected_estimated_cost_usd > auth.max_estimated_cost_usd
    ):
        raise AIBudgetExceededError(
            message="Estimated generation cost exceeds authorized spending limit.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    effective_timeout = min(
        request.timeout_seconds or settings.resolved_generation_timeout_seconds,
        settings.resolved_generation_timeout_seconds,
        float(settings.job_default_timeout_seconds),
    )
    if effective_timeout <= 0:
        raise AIInvalidInputError(
            message="Effective generation timeout must be positive.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    return GenerationPreflightContext(
        capability=capability,
        object_path=object_path,
        expected_source_sha256=analysis_sha,
        effective_timeout_seconds=effective_timeout,
    )
