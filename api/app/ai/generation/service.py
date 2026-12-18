"""Internal ImageGenerationService orchestrating the full image-to-image generation pipeline."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
import time
from typing import Any

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.contracts import ImageGenerationRequest
from app.ai.errors import (
    AIError,
    AIOutcomeUnknownError,
    AIRequestTimeoutError,
)
from app.ai.generation.artifacts import ManagedTempArtifactStore
from app.ai.generation.idempotency import (
    GenerationIdempotencyStore,
    compute_generation_operation_fingerprint,
)
from app.ai.generation.image_preparation import prepare_reference_image
from app.ai.generation.output_validation import validate_generation_outputs
from app.ai.generation.preflight import validate_generation_preflight
from app.ai.generation.provenance import GenerationProvenance
from app.ai.generation.schemas import (
    GENERATION_DISCLAIMER,
    GENERATION_PIPELINE_SCHEMA_VERSION,
    AttachedGeometrySummary,
    GenerationPipelineRequest,
    GenerationResult,
    GeometryValidationStatus,
    ProviderSafetyStatus,
    StructuralReviewStatus,
    TechnicalValidationStatus,
    VisualReviewStatus,
)
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.service import RoomImageByteSource
from app.core.config import Settings
from app.core.logging import get_logger
from app.jobs.lifecycle import TaskCancelledError

_logger = get_logger("ruumivo.api.ai.generation")

# Documented idempotency safeguard for worker integration:
# Workers dispatching AI generation must bind idempotency_key to an immutable operation
# fingerprint BEFORE invoking billable provider calls and must NEVER automatically retry
# uncertain timeouts/outcomes or failed post-generation image validation.
IDEMPOTENCY_POLICY_NOTE = (
    "Worker integration requires an immutable operation fingerprint bound to idempotency_key "
    "before provider dispatch and forbids automatic retries on uncertain billing outcomes or post-response validation errors."
)


def _check_not_cancelled(is_cancelled: Callable[[], bool] | None) -> None:
    if is_cancelled is not None and is_cancelled():
        raise TaskCancelledError("Image generation aborted due to cooperative cancellation.")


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
        idempotency_store: GenerationIdempotencyStore | None = None,
        geometry_service: Any | None = None,
    ) -> None:
        self._settings = settings
        self._registry = provider_registry
        self._image_source = image_source
        self._capabilities = capability_registry or create_default_capability_registry()
        self._temp_store = temp_artifact_store or ManagedTempArtifactStore(
            max_artifact_bytes=settings.ai_generation_max_output_bytes
        )
        self._idempotency_store = idempotency_store
        self._geometry_service = geometry_service

    async def _release_or_lock_idempotency(
        self,
        *,
        request: GenerationPipelineRequest,
        op_fingerprint: str | None,
        uncertain: bool,
        provider_request_id: str | None = None,
    ) -> None:
        if (
            self._idempotency_store is None
            or request.idempotency_key is None
            or op_fingerprint is None
        ):
            return
        if uncertain:
            await self._idempotency_store.record_uncertain(
                user_id=request.user_id,
                idempotency_key=request.idempotency_key,
                operation_fingerprint=op_fingerprint,
                provider_request_id=provider_request_id,
            )
        else:
            await self._idempotency_store.release_on_confirmed_failure(
                user_id=request.user_id,
                idempotency_key=request.idempotency_key,
                operation_fingerprint=op_fingerprint,
            )

    async def generate_design(
        self,
        request: GenerationPipelineRequest,
        *,
        is_cancelled: Callable[[], bool] | None = None,
        generated_observations: Any | None = None,
        run_geometry_validation: bool = False,
        allow_multimodal_geometry_check: bool = False,
    ) -> GenerationResult:
        """Executes end-to-end preflight, idempotency, prep, execution, validation, and cleanup."""
        started_ns = time.monotonic_ns()

        # 1. Pre-flight authorization, feature-flag, consent, prompt, and budget checks BEFORE IO/billing.
        preflight = validate_generation_preflight(
            request,
            settings=self._settings,
            capability_registry=self._capabilities,
        )

        # 2. Enforce idempotency & duplicate-submission guard before storage IO or model calls.
        op_fingerprint: str | None = None
        if self._idempotency_store is not None and request.idempotency_key is not None:
            op_fingerprint = compute_generation_operation_fingerprint(
                request,
                provider=preflight.capability.provider,
                model_id=preflight.capability.model_id,
            )
            existing = await self._idempotency_store.begin_operation(
                user_id=request.user_id,
                idempotency_key=request.idempotency_key,
                operation_fingerprint=op_fingerprint,
                request_id=request.request_id,
            )
            if existing is not None and existing.result is not None:
                _logger.info(
                    "ai_generation_idempotent_replay request_id=%s original_request_id=%s idempotency_key=%s",
                    request.request_id,
                    existing.request_id,
                    request.idempotency_key,
                )
                return existing.result

        dispatched_to_provider = False
        provider_request_id: str | None = None
        try:
            _check_not_cancelled(is_cancelled)

            # 3. Resolve configured ImageGenerationProvider before fetching storage objects.
            provider = self._registry.get_image_generation_provider()

            # 4. Read canonical private room photograph and verify SHA-256 against analysis/prompt.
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

            # 5. Assemble provider-independent request bounded by verified capabilities.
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

            _check_not_cancelled(is_cancelled)

            # 6. Invoke adapter ONCE under explicit service deadline; never blindly retry uncertain outcomes.
            dispatched_to_provider = True
            provider_response = await asyncio.wait_for(
                provider.generate_design(provider_request),
                timeout=preflight.effective_timeout_seconds,
            )
            provider_request_id = provider_response.provider_request_id

            # 7. Validate decoded artifacts, pixel/byte limits, metadata hygiene, and quality metrics,
            # exercising private temporary artifact staging & deterministic cleanup.
            with self._temp_store.open_run(run_token=request.request_id) as run_handle:
                _check_not_cancelled(is_cancelled)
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
                    _check_not_cancelled(is_cancelled)
                    written = run_handle.write_artifact(
                        output_index=item.output_index,
                        content_type=item.content_type,
                        data=item.artifact_data,
                    )
                    staged_items.append(
                        item.model_copy(update={"temp_artifact_ref": written.relative_ref})
                    )

            # 8. Merge preparation notices + prompt warnings + output validation warnings.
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
            visual_review: VisualReviewStatus = (
                "requires_review" if overall_status == "passed_with_warnings" else "not_evaluated"
            )
            safety_status: ProviderSafetyStatus = (
                "not_evaluated" if provider_response.is_simulated else "passed"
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
                provider_request_id=provider_request_id,
                seed=request.seed,
                output_count_requested=prompt_opts.output_count,
                output_count_returned=len(staged_items),
                generated_at=datetime.now(tz=UTC),
                processing_duration_ms=duration_ms,
                is_simulated=provider_response.is_simulated,
                is_ephemeral_only=True,
            )

            geometry_status: GeometryValidationStatus = "not_evaluated"
            structural_status: StructuralReviewStatus = "not_evaluated"
            geometry_summary: AttachedGeometrySummary | None = None

            if self._geometry_service is not None and (
                run_geometry_validation
                or generated_observations is not None
                or allow_multimodal_geometry_check
            ):
                from app.ai.geometry_preservation.schemas import GeometryComparisonRequest

                comp_req = GeometryComparisonRequest(
                    request_id=f"{request.request_id}-geom",
                    idempotency_key=(
                        f"{request.idempotency_key}-geom"
                        if request.idempotency_key
                        else None
                    ),
                    user_id=request.user_id,
                    project=request.project,
                    room=request.room,
                    has_verified_ai_consent=request.has_verified_ai_consent,
                    source_image_identity=preflight.expected_source_sha256,
                    generated_output_identity=staged_items[0].sha256,
                    original_room_analysis=request.room_analysis,
                    generation_prompt_package=request.prompt_package,
                    generated_output_item=staged_items[0],
                    generated_width=staged_items[0].width,
                    generated_height=staged_items[0].height,
                    generated_image_observations=generated_observations,
                    allow_multimodal_comparison=allow_multimodal_geometry_check,
                    spending_authorization=request.spending_authorization,
                )
                geom_result = await self._geometry_service.validate_geometry(
                    comp_req,
                    original_raw_bytes=(
                        prepared_image.data if allow_multimodal_geometry_check else None
                    ),
                )
                geometry_status = geom_result.acceptance_status
                structural_status = geom_result.acceptance_status
                geometry_summary = AttachedGeometrySummary(
                    schema_version=geom_result.schema_version,
                    evaluation_policy_version=geom_result.evaluation_policy_version,
                    evaluation_method=geom_result.evaluation_method,
                    acceptance_status=geom_result.acceptance_status,
                    evidence_coverage=geom_result.evidence_coverage,
                    structural_deviation_count=len(geom_result.structural_deviations),
                    critical_or_major_count=sum(
                        1
                        for d in geom_result.structural_deviations
                        if d.severity in ("critical", "major")
                    ),
                    evaluated_categories=geom_result.evaluated_categories,
                    unevaluated_categories=geom_result.unevaluated_categories,
                    optional_weighted_score=(
                        geom_result.optional_consistency_score.weighted_score
                        if geom_result.optional_consistency_score is not None
                        else None
                    ),
                    refinement_recommended=(
                        geom_result.refinement_suggestion.should_refine
                        if geom_result.refinement_suggestion is not None
                        else False
                    ),
                    warnings=geom_result.warnings,
                    limitations=geom_result.limitations,
                )

            result = GenerationResult(
                schema_version=GENERATION_PIPELINE_SCHEMA_VERSION,
                status="succeeded",
                technical_validation_status=overall_status,
                geometry_validation_status=geometry_status,
                structural_review_status=structural_status,
                visual_review_status=visual_review,
                provider_safety_status=safety_status,
                geometry_validation=geometry_summary,
                outputs=tuple(staged_items),
                warnings=all_warnings,
                usage=provider_response.usage,
                provenance=provenance,
                disclaimer=GENERATION_DISCLAIMER,
            )

            if self._idempotency_store is not None and request.idempotency_key is not None and op_fingerprint is not None:
                await self._idempotency_store.record_success(
                    user_id=request.user_id,
                    idempotency_key=request.idempotency_key,
                    operation_fingerprint=op_fingerprint,
                    result=result,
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
            return result

        except TimeoutError as exc:
            timeout_err = AIRequestTimeoutError(
                message="AI image generation pipeline exceeded configured execution timeout.",
                outcome_uncertain=True,
                safe_to_auto_retry=False,
                provider=preflight.capability.provider,
                model_id=preflight.capability.model_id,
            )
            await self._release_or_lock_idempotency(
                request=request,
                op_fingerprint=op_fingerprint,
                uncertain=True,
            )
            _logger.warning(
                "ai_generation_aborted_uncertain request_id=%s idempotency_key=%s provider=%s "
                "model=%s error_code=%s outcome_uncertain=true",
                request.request_id,
                request.idempotency_key or "-",
                preflight.capability.provider,
                preflight.capability.model_id,
                timeout_err.error_code.value,
            )
            raise timeout_err from exc
        except TaskCancelledError:
            await self._release_or_lock_idempotency(
                request=request,
                op_fingerprint=op_fingerprint,
                uncertain=dispatched_to_provider,
                provider_request_id=provider_request_id,
            )
            _logger.info(
                "ai_generation_cancelled request_id=%s idempotency_key=%s dispatched=%s",
                request.request_id,
                request.idempotency_key or "-",
                str(dispatched_to_provider).lower(),
            )
            raise
        except AIError as exc:
            # Uncertain provider outcome OR post-response failure locks idempotency key so callers
            # do not blindly purchase a second generation.
            mark_uncertain = exc.outcome_uncertain or provider_request_id is not None
            await self._release_or_lock_idempotency(
                request=request,
                op_fingerprint=op_fingerprint,
                uncertain=mark_uncertain,
                provider_request_id=exc.provider_request_id or provider_request_id,
            )
            if mark_uncertain:
                _logger.warning(
                    "ai_generation_aborted_uncertain request_id=%s idempotency_key=%s provider=%s "
                    "model=%s error_code=%s outcome_uncertain=%s",
                    request.request_id,
                    request.idempotency_key or "-",
                    preflight.capability.provider,
                    preflight.capability.model_id,
                    exc.error_code.value,
                    str(exc.outcome_uncertain).lower(),
                )
            raise
        except asyncio.CancelledError:
            await self._release_or_lock_idempotency(
                request=request,
                op_fingerprint=op_fingerprint,
                uncertain=dispatched_to_provider,
                provider_request_id=provider_request_id,
            )
            raise
        except Exception as exc:
            if dispatched_to_provider:
                await self._release_or_lock_idempotency(
                    request=request,
                    op_fingerprint=op_fingerprint,
                    uncertain=True,
                    provider_request_id=provider_request_id,
                )
                unknown_err = AIOutcomeUnknownError(
                    message="Unexpected image generation failure after provider dispatch.",
                    provider=preflight.capability.provider,
                    model_id=preflight.capability.model_id,
                    provider_request_id=provider_request_id,
                )
                raise unknown_err from exc
            await self._release_or_lock_idempotency(
                request=request,
                op_fingerprint=op_fingerprint,
                uncertain=False,
            )
            raise
