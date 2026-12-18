"""Deterministic InteriorPromptService converting analysis and preferences into prompt packages."""

from __future__ import annotations

from datetime import UTC, datetime
import time

from pydantic import BaseModel, ConfigDict, Field

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.contracts import AllowedImageMime
from app.ai.errors import AIConfigurationInvalidError, AIInvalidInputError
from app.ai.prompt_engine.budget_rules import BudgetGuidancePolicy
from app.ai.prompt_engine.design_plan import build_deterministic_design_plan
from app.ai.prompt_engine.formatters.base import (
    PROVIDER_FORMATTER_VERSION,
    format_prompt_for_capability,
)
from app.ai.prompt_engine.schemas import (
    PROMPT_PACKAGE_SCHEMA_VERSION,
    DesignPreferences,
    GenerationPromptPackage,
    PromptPackageProvenance,
)
from app.ai.prompt_engine.style_definitions import (
    InteriorStyleCatalogSource,
    SeededInteriorStyleCatalog,
    resolve_approved_style_profile,
)
from app.ai.prompt_engine.templates.interior_v1 import (
    PROMPT_TEMPLATE_VERSION,
    render_interior_prompt_v1,
)
from app.ai.prompt_engine.validation import (
    DEFAULT_MAX_PROMPT_CHARS,
    compute_reproducibility_sha256,
    strip_untrusted_notes_block,
    validate_rendered_prompt_invariants,
)
from app.ai.prompt_engine.variations import (
    SameStyleVariationDirective,
    get_same_style_directive,
)
from app.ai.room_understanding.schemas import ROOM_ANALYSIS_SCHEMA_VERSION
from app.ai.room_understanding.service import RoomAnalysisResult
from app.core.config import Settings
from app.core.errors import ImageStateConflictError
from app.core.logging import get_logger

_logger = get_logger("ruumivo.api.ai.prompt_engine")


class PromptGenerationOptions(BaseModel):
    """Validated generation formatting controls independent of external execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_count: int = Field(default=1, ge=1, le=3)
    output_format: AllowedImageMime = "image/jpeg"
    aspect_ratio: str | None = Field(default=None, max_length=16)
    target_resolution: str | None = Field(default=None, max_length=32)
    requested_strength: float | None = Field(default=None, gt=0.0, le=1.0)
    use_negative_prompt_field: bool = True


class InteriorPromptService:
    """Stateless, worker-compatible deterministic prompt engine requiring zero paid LLM calls."""

    def __init__(
        self,
        *,
        settings: Settings,
        style_catalog: InteriorStyleCatalogSource | None = None,
        capability_registry: CapabilityRegistry | None = None,
        budget_policy: BudgetGuidancePolicy | None = None,
        max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS,
    ) -> None:
        self._settings = settings
        self._catalog = style_catalog or SeededInteriorStyleCatalog()
        self._capabilities = capability_registry or create_default_capability_registry()
        self._budget_policy = budget_policy
        self._max_prompt_chars = max_prompt_chars

    def build_prompt_package(
        self,
        *,
        room_analysis: RoomAnalysisResult,
        preferences: DesignPreferences,
        target_provider: str | None = None,
        target_model: str | None = None,
        options: PromptGenerationOptions | None = None,
        expected_source_sha256: str | None = None,
        fail_on_blocking_conflict: bool = True,
        variation_index: int = 0,
        variation_directive: SameStyleVariationDirective | None = None,
    ) -> GenerationPromptPackage:
        """Builds and validates a complete provider-aware GenerationPromptPackage deterministically."""
        started_ns = time.monotonic_ns()
        resolved_options = options or PromptGenerationOptions()

        # 1. Verify analysis schema and immutable source photograph consistency.
        if room_analysis.schema_version != ROOM_ANALYSIS_SCHEMA_VERSION:
            raise AIInvalidInputError(
                message=f"Unsupported room analysis version '{room_analysis.schema_version}'."
            )
        source_sha = room_analysis.provenance.source_image_sha256
        if expected_source_sha256 is not None and source_sha != expected_source_sha256.lower():
            raise ImageStateConflictError(
                message="Room photograph changed after analysis; source SHA-256 mismatch."
            )

        # 2. Resolve approved target image generation capability (blocks unapproved / test-in-prod).
        provider = (target_provider or self._settings.ai_image_provider or "").strip().lower()
        model_id = (target_model or self._settings.ai_image_model or "").strip().lower()
        if not provider or not model_id:
            raise AIConfigurationInvalidError(
                message="AI_IMAGE_PROVIDER and AI_IMAGE_MODEL must be specified to format prompt package."
            )
        capability = self._capabilities.require(
            operation="image_generation",
            provider=provider,
            model_id=model_id,
        )
        if self._settings.is_production and (
            capability.approval_state == "approved_test_only" or not capability.allow_in_production
        ):
            raise AIConfigurationInvalidError(
                message="Test-only AI providers cannot be formatted in production environment.",
                provider=provider,
                model_id=model_id,
            )

        # 3. Resolve approved interior style from catalog (inactive/unknown raises 422 InvalidInteriorStyleError).
        style = resolve_approved_style_profile(
            style_id=preferences.interior_style_id,
            style_slug=preferences.interior_style_slug,
            catalog=self._catalog,
        )

        # 4. Construct deterministic DesignPlan & evaluate 7-tier conflicts cleanly.
        design_plan = build_deterministic_design_plan(
            preferences=preferences,
            style=style,
            room_analysis=room_analysis,
            budget_policy=self._budget_policy,
        )

        blocking_conflicts = [c for c in design_plan.unresolved_conflicts if c.severity == "blocking"]
        if blocking_conflicts and fail_on_blocking_conflict:
            raise AIInvalidInputError(
                message=(
                    f"Prompt build blocked by conflict ({blocking_conflicts[0].conflict_id}): "
                    f"{blocking_conflicts[0].summary}"
                ),
                provider=provider,
                model_id=model_id,
            )

        # 5. Render canonical instructions respecting capability negative_prompt & char bounds.
        use_inline_avoid = not (
            resolved_options.use_negative_prompt_field and capability.supports_negative_prompt
        )
        warnings: list[str] = [
            c.summary for c in design_plan.unresolved_conflicts if c.severity in ("warning", "resolved_by_priority")
        ]
        compacted = False
        rendered_text = render_interior_prompt_v1(
            plan=design_plan,
            room_analysis=room_analysis,
            include_inline_avoidances=use_inline_avoid,
            compact_optional_details=False,
        )
        if variation_directive is not None:
            rendered_text = f"{rendered_text}\n\n{variation_directive.render_prompt_block(variation_index)}"
        if len(rendered_text) > self._max_prompt_chars:
            compacted = True
            rendered_text = render_interior_prompt_v1(
                plan=design_plan,
                room_analysis=room_analysis,
                include_inline_avoidances=use_inline_avoid,
                compact_optional_details=True,
            )
            if variation_directive is not None:
                rendered_text = (
                    f"{rendered_text}\n\n"
                    f"13. VARIATION CREATIVE DIRECTION (Concept {variation_index + 1} — {variation_directive.label}):\n"
                    f"- {variation_directive.furniture_arrangement_cue}"
                )
            if len(rendered_text) > self._max_prompt_chars:
                rendered_text, stripped = strip_untrusted_notes_block(rendered_text)
                if stripped:
                    warnings.append(
                        "Optional user notes omitted cleanly to preserve mandatory constraints within character limit."
                    )

        # 6. Format for validated capability & validate strict output invariants.
        formatted = format_prompt_for_capability(
            rendered_instructions=rendered_text,
            plan=design_plan,
            capability=capability,
            settings=self._settings,
            output_count=resolved_options.output_count,
            output_format=resolved_options.output_format,
            aspect_ratio=resolved_options.aspect_ratio,
            target_resolution=resolved_options.target_resolution,
            requested_strength=resolved_options.requested_strength,
            use_negative_prompt_field=resolved_options.use_negative_prompt_field,
        )

        validate_rendered_prompt_invariants(
            generation_instructions=formatted.generation_instructions,
            negative_prompt=formatted.negative_prompt,
            plan=design_plan,
            max_prompt_chars=self._max_prompt_chars,
        )

        duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)
        reproducibility_sha = compute_reproducibility_sha256(
            prompt_package_schema_version=PROMPT_PACKAGE_SCHEMA_VERSION,
            prompt_template_version=PROMPT_TEMPLATE_VERSION,
            style_definition_version=style.style_definition_version,
            provider_formatter_version=PROVIDER_FORMATTER_VERSION,
            provider=capability.provider,
            model_id=capability.model_id,
            source_image_identity=source_sha,
            room_analysis_version=room_analysis.schema_version,
            design_plan=design_plan,
            generation_instructions=formatted.generation_instructions,
            negative_prompt=formatted.negative_prompt,
            supported_options=formatted.supported_options.model_dump(mode="json"),
        )

        provenance = PromptPackageProvenance(
            prompt_package_schema_version=PROMPT_PACKAGE_SCHEMA_VERSION,
            design_preferences_schema_version=preferences.schema_version,
            design_plan_schema_version=design_plan.schema_version,
            room_analysis_schema_version=room_analysis.schema_version,
            prompt_template_version=PROMPT_TEMPLATE_VERSION,
            style_definition_version=style.style_definition_version,
            provider_formatter_version=PROVIDER_FORMATTER_VERSION,
            reproducibility_sha256=reproducibility_sha,
            built_at=datetime.now(tz=UTC),
            processing_duration_ms=duration_ms,
            compacted_optional_context=compacted,
        )

        _logger.info(
            "Prompt package constructed (template=%s, style=%s, provider=%s, model=%s, "
            "conflicts=%d, prompt_chars=%d, compacted=%s, duration_ms=%d)",
            PROMPT_TEMPLATE_VERSION,
            style.slug,
            capability.provider,
            capability.model_id,
            len(design_plan.unresolved_conflicts),
            len(formatted.generation_instructions),
            compacted,
            duration_ms,
        )

        return GenerationPromptPackage(
            prompt_template_version=PROMPT_TEMPLATE_VERSION,
            style_definition_version=style.style_definition_version,
            provider=capability.provider,
            model=capability.model_id,
            source_image_identity=source_sha,
            room_analysis_version=room_analysis.schema_version,
            design_plan=design_plan,
            generation_instructions=formatted.generation_instructions,
            negative_prompt=formatted.negative_prompt,
            supported_generation_options=formatted.supported_options,
            mandatory_constraints=tuple(
                rule.category for rule in design_plan.mandatory_preservation_constraints
            ),
            warnings=tuple(warnings),
            provenance=provenance,
        )

    def build_variation_prompt_package(
        self,
        *,
        room_analysis: RoomAnalysisResult,
        preferences: DesignPreferences,
        variation_index: int,
        apply_same_style_directive: bool,
        target_provider: str | None = None,
        target_model: str | None = None,
        expected_source_sha256: str | None = None,
        fail_on_blocking_conflict: bool = True,
    ) -> tuple[GenerationPromptPackage, str | None]:
        """Builds a single-output validated prompt package for one variation slot.

        Applies deterministic creative variation cues strictly for `same_style` runs;
        never invents provider creativity/seed parameters or alters preservation rules.
        """
        directive = get_same_style_directive(variation_index) if apply_same_style_directive else None
        pkg = self.build_prompt_package(
            room_analysis=room_analysis,
            preferences=preferences,
            target_provider=target_provider,
            target_model=target_model,
            options=PromptGenerationOptions(output_count=1, output_format="image/jpeg"),
            expected_source_sha256=expected_source_sha256,
            fail_on_blocking_conflict=fail_on_blocking_conflict,
            variation_index=variation_index,
            variation_directive=directive,
        )
        return pkg, (directive.key if directive is not None else None)
