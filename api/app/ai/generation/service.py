"""Internal ImageGenerationService orchestrating the full image-to-image generation pipeline."""

from __future__ import annotations

from datetime import UTC, datetime
import time

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.contracts import ImageGenerationRequest
from app.ai.errors import AIOutcomeUnknownError, AIRequestTimeoutError
from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.image_preparation import prepare_reference_image
from app.ai.generation.output_validation import validate_generation_outputs
from app.ai.generation.preflight import validate_generation_preflight
from app.ai.generation.provenance import GenerationProvenance
from app.ai.generation.schemas import (
    GENERATION_DISCLAIMER,
    GENERATION_PIPELINE_SCHEMA_VERSION,
    GenerationPipelineRequest,
    GenerationResult,
    TechnicalValidationStatus,
)
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.service import RoomImageByteSource
from app.core.config import Settings
from app.core.logging import get_logger

_logger = get_logger("ruumivo.api.ai.generation")

# Documented idempotency safeguard for future durable worker integration:
# Workers dispatching AI generation must deduplicate by idempotency_key BEFORE
# invoking billable provider calls and must NEVER automatically retry
# AIRequestTimeoutError or AIOutcomeUnknownError with outcome_uncertain=True.
IDEMPOTENCY_POLICY_NOTE = (
    "Future worker integration requires an explicit idempotency_key check before provider "
    "dispatch and forbids automatic retries when provider billing outcome is uncertain."
)


class ImageGenerationService:
    """Stateless, worker-compatible internal image generation pipeline without public routes."""

    def __init__(
        self,
        *,
        settings: Settings,
        provider_registry: AIProviderRegistry,
        image_source: RoomImageByteSource,
        capability_registry: CapabilityRegistry | None = None,
        temp_artifact_store: ManagedTempArtifactStore | None = None,
    ) -> None:
        self._settings = settings
        self._registry = provider_registry
        self._image_source = image_source
        self._capabilities = capability_registry or create_default_capability_registry()
        self._temp_store = temp_artifact_store or ManagedTempArtifactStore(
            max_artifact_bytes=settings.ai_generation_max_output_bytes
        )

    async def generate_design(
        self,
        request: GenerationPipelineRequest,
    ) -> GenerationResult:
        """Executes end-to-end preflight, image prep, provider execution, quality checks, and cleanup."""
        started_ns = time.monotonic_ns()

        # 1. Pre-flight authorization, feature-flag, consent, prompt, and budget checks BEFORE IO/billing.
        preflight = validate_generation_preflight(
            request,
            settings=self._settings,
            capability_registry=self._capabilities,
        )

        # 2. Resolve configured ImageGenerationProvider before fetching storage objects.
        provider = self._registry.get_image_generation_provider()

        # 3. Read canonical private room photograph and verify SHA-256 against analysis/prompt.
        raw_bytes = await self._image_source.read_room_image_bytes(
            user_id=request.user_id,
            project_id=request.project.id,
            room_id=request.room.id,
            object_path=preflight.object_path,
        )
        prompt_opts = request.prompt_package.supported_generation_options
        prepared_image, prep_meta = prepare_reference_image(
            raw_bytes,
            settings=self._settings,
            capability=preflight.capability,
            expected_source_sha256=preflight.expected_source_sha256,
            requested_aspect_ratio=prompt_opts.aspect_ratio,
            max_reference_edge=request.max_reference_edge,
        )

        # 4. Assemble provider-independent request bounded by verified capabilities.
        provider_request = ImageGenerationRequest(
            request_id=request.request_id,
            reference_image=prepared_image,
            instructions=request.prompt_package.generation_instructions,
            model_id=preflight.capability.model_id,
            timeout_seconds=preflight.effective_timeout_seconds,
            output_count=prompt_opts.output_count,
            output_format=prompt_opts.output_format,
            aspect_ratio=prompt_opts.aspect_ratio,
            target_resolution=prompt_opts.target_resolution,
            negative_prompt=(
                request.prompt_package.negative_prompt
                if preflight.capability.supports_negative_prompt
                else None
            ),
            seed=request.seed if preflight.capability.supports_seed else None,
            conditioning_strength=(
                prompt_opts.conditioning_strength
                if preflight.capability.supports_strength
                else None
            ),
        )

        # 5. Invoke adapter ONCE; never retry uncertain timeout/outcome errors.
        try:
            provider_response = await provider.generate_design(provider_request)
        except (AIRequestTimeoutError, AIOutcomeUnknownError) as exc:
            _logger.warning(
                "ai_generation_aborted_uncertain request_id=%s idempotency_key=%s provider=%s "
                "model=%s error_code=%s outcome_uncertain=%s",
                request.request_id,
                request.idempotency_key or "-",
                preflight.capability.provider,
                preflight.capability.model_id,
                exc.error_code.value,
                exc.outcome_uncertain,
            )
            raise

        # 6. Validate decoded artifacts, pixel/byte limits, metadata hygiene, and quality metrics,
        # exercising private temporary artifact staging & deterministic cleanup.
        with self._temp_store.open_run(run_token=request.request_id) as run_handle:
            validated_items, output_status, output_warnings = validate_generation_outputs(
                provider_response,
                settings=self._settings,
                capability=preflight.capability,
                expected_output_count=prompt_opts.output_count,
                expected_output_format=prompt_opts.output_format,
                reference_width=prepared_image.width,
                reference_height=prepared_image.height,
            )
            staged_items = []
            for item in validated_items:
                written = run_handle.write_artifact(
                    output_index=item.output_index,
                    content_type=item.content_type,
                    data=item.artifact_data,
                )
                staged_items.append(
                    item.model_copy(update={"temp_artifact_ref": written.relative_ref})
                )

        # 7. Merge preparation notices + prompt warnings + output validation warnings.
        all_warnings = (
            *request.prompt_package.warnings,
            *prep_meta.limitations_noted,
            *output_warnings,
        )
        overall_status: TechnicalValidationStatus = (
            "passed_with_warnings"
            if output_status == "passed_with_warnings" or bool(all_warnings)
            else "passed"
        )
        duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)

        provenance = GenerationProvenance(
            generation_schema_version=GENERATION_PIPELINE_SCHEMA_VERSION,
            request_id=request.request_id,
            idempotency_key=request.idempotency_key,
            user_id=request.user_id,
            project_id=request.project.id,
            room_id=request.room.id,
            source_image_path=preflight.object_path,
            source_image_sha256=preflight.expected_source_sha256,
            prepared_reference_sha256=prepared_image.sha256,
            room_analysis_schema_version=request.room_analysis.schema_version,
            prompt_package_schema_version=request.prompt_package.schema_version,
            prompt_template_version=request.prompt_package.prompt_template_version,
            style_definition_version=request.prompt_package.style_definition_version,
            prompt_reproducibility_sha256=request.prompt_package.provenance.reproducibility_sha256,
            provider=provider_response.provider,
            model_id=provider_response.model_id,
            provider_request_id=provider_response.provider_request_id,
            seed=request.seed,
            output_count_requested=prompt_opts.output_count,
            output_count_returned=len(staged_items),
            generated_at=datetime.now(tz=UTC),
            processing_duration_ms=duration_ms,
            is_simulated=provider_response.is_simulated,
            is_ephemeral_only=True,
        )

        _logger.info(
            "ai_generation_completed request_id=%s idempotency_key=%s project_id=%s room_id=%s "
            "provider=%s model=%s outputs=%d status=%s geometry_status=not_evaluated "
            "simulated=%s duration_ms=%d",
            request.request_id,
            request.idempotency_key or "-",
            request.project.id,
            request.room.id,
            provenance.provider,
            provenance.model_id,
            len(staged_items),
            overall_status,
            provenance.is_simulated,
            duration_ms,
        )

        return GenerationResult(
            schema_version=GENERATION_PIPELINE_SCHEMA_VERSION,
            status="succeeded",
            technical_validation_status=overall_status,
            geometry_validation_status="not_evaluated",
            outputs=tuple(staged_items),
            warnings=all_warnings,
            usage=provider_response.usage,
            provenance=provenance,
            disclaimer=GENERATION_DISCLAIMER,
        )
