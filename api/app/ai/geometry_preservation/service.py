"""Stateless GeometryPreservationService orchestrating baseline, matching, deviations, and acceptance."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import time

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.errors import AIConfigurationInvalidError, AIInvalidInputError
from app.ai.geometry_preservation.acceptance_policy import (
    GeometryAcceptancePolicy,
    evaluate_geometry_acceptance,
)
from app.ai.geometry_preservation.baseline import build_structural_baseline
from app.ai.geometry_preservation.deviation_policy import classify_structural_deviations
from app.ai.geometry_preservation.feature_matching import match_structural_features
from app.ai.geometry_preservation.mask_and_multimodal import (
    PairedComparisonAdapter,
    PairedComparisonInput,
    execute_paired_comparison,
    sanitize_untrusted_observations,
    validate_paired_comparison_prereqs,
)
from app.ai.geometry_preservation.prompt_refinement import (
    build_geometry_refinement_suggestion,
)
from app.ai.geometry_preservation.schemas import (
    GEOMETRY_DISCLAIMER,
    GEOMETRY_VALIDATION_SCHEMA_VERSION,
    GeometryComparisonRequest,
    GeometryEvaluationMethod,
    GeometryValidationResult,
    ObservationSourceType,
)
from app.ai.geometry_preservation.technical_checks import (
    evaluate_technical_and_perspective_compatibility,
)
from app.ai.media import validate_trusted_input_image
from app.ai.usage import AIUsageMetadata
from app.core.config import Settings
from app.core.errors import (
    IdempotencyConflictError,
    ImageStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.integrations.storage import is_valid_owned_room_image_path

_logger = get_logger("ruumivo.api.ai.geometry_preservation")


class GeometryPreservationService:
    """Evaluates structural consistency without public endpoints or uncalibrated claims."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        policy: GeometryAcceptancePolicy | None = None,
        capability_registry: CapabilityRegistry | None = None,
        paired_adapter: PairedComparisonAdapter | None = None,
    ) -> None:
        self._settings = settings
        self._policy = policy or GeometryAcceptancePolicy()
        self._capabilities = capability_registry or create_default_capability_registry()
        self._paired_adapter = paired_adapter
        self._paired_lock = asyncio.Lock()
        self._completed_paired_keys: dict[tuple[str, str], GeometryValidationResult] = {}

    def _verify_request_authorization(self, request: GeometryComparisonRequest) -> None:
        if request.project.user_id != request.user_id:
            raise ProjectNotFoundError()
        if request.room.project_id != request.project.id:
            raise RoomNotFoundError()
        if request.project.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and cannot run geometry validation."
            )

        object_path = request.room.original_image_path
        if not object_path or not is_valid_owned_room_image_path(
            object_path,
            user_id=request.user_id,
            project_id=request.project.id,
            room_id=request.room.id,
        ):
            raise RoomImageNotFoundError(
                message="Room must retain an active verified photograph path for geometry comparison."
            )
        if request.original_room_analysis.provenance.source_image_path != object_path:
            raise ImageStateConflictError(
                message="Original room analysis path does not match active canonical room photograph."
            )
        if request.generated_output_item is not None and (
            request.generated_output_item.sha256.lower() != request.generated_output_identity.lower()
        ):
            raise ImageStateConflictError(
                message="Generated output artifact SHA-256 does not match generated_output_identity."
            )

    async def validate_geometry(
        self,
        request: GeometryComparisonRequest,
        *,
        original_raw_bytes: bytes | None = None,
    ) -> GeometryValidationResult:
        """Evaluates visual structural consistency deterministically or via authorized paired comparison."""
        started_ns = time.monotonic_ns()
        self._verify_request_authorization(request)

        # Duplicate paid comparison guard when optional multimodal comparison is enabled
        if request.allow_multimodal_comparison and request.idempotency_key is not None:
            cache_key = (str(request.user_id), request.idempotency_key)
            cached = self._completed_paired_keys.get(cache_key)
            if cached is not None:
                if (
                    cached.source_image_identity != request.source_image_identity
                    or cached.generated_output_identity != request.generated_output_identity
                ):
                    raise IdempotencyConflictError(
                        message="Geometry comparison idempotency key conflicts with another image pair."
                    )
                return cached

        baseline = build_structural_baseline(
            source_image_identity=request.source_image_identity,
            original_room_analysis=request.original_room_analysis,
            prompt_package=request.generation_prompt_package,
        )

        # Determine generated dimensions from validated output item, observation payload, or explicit dims.
        gen_w = (
            request.generated_output_item.width
            if request.generated_output_item is not None
            else (
                request.generated_width
                or (
                    request.generated_image_observations.image_width
                    if request.generated_image_observations is not None
                    else None
                )
            )
        )
        gen_h = (
            request.generated_output_item.height
            if request.generated_output_item is not None
            else (
                request.generated_height
                or (
                    request.generated_image_observations.image_height
                    if request.generated_image_observations is not None
                    else None
                )
            )
        )
        is_valid_img = bool(
            (request.generated_output_item is not None) or (gen_w is not None and gen_h is not None)
        )

        observations = request.generated_image_observations
        usage_meta: AIUsageMetadata | None = None
        is_simulated = bool(observations.is_simulated) if observations is not None else False
        evaluation_method: GeometryEvaluationMethod

        if observations is not None:
            if observations.generated_output_identity != request.generated_output_identity:
                raise ImageStateConflictError(
                    message="Generated observations identity does not match generated_output_identity."
                )
            observations = sanitize_untrusted_observations(observations)
            evaluation_method = (
                "synthetic_fixture"
                if observations.observation_method == "synthetic_fixture"
                else (
                    "manual_review"
                    if observations.observation_method == "manual_review"
                    else (
                        "multimodal_paired_comparison"
                        if observations.observation_method == "paired_multimodal_comparison"
                        else "deterministic_structured_comparison"
                    )
                )
            )
            evidence_source: ObservationSourceType = observations.observation_method
        elif request.allow_multimodal_comparison:
            if self._settings is None or self._paired_adapter is None:
                raise AIConfigurationInvalidError(
                    message="Paired multimodal adapter and settings must be configured before invoking external comparison."
                )
            capability = validate_paired_comparison_prereqs(
                settings=self._settings,
                capability_registry=self._capabilities,
                allow_multimodal_comparison=True,
                has_verified_ai_consent=request.has_verified_ai_consent,
                spending_authorization=request.spending_authorization,
            )
            if request.generated_output_item is None or original_raw_bytes is None:
                raise AIInvalidInputError(
                    message="Paired multimodal comparison requires both original and generated validated images."
                )
            orig_trusted = validate_trusted_input_image(
                original_raw_bytes,
                settings=self._settings,
                capability_max_bytes=capability.max_input_image_bytes,
                require_stripped_metadata=True,
            )
            if orig_trusted.sha256.lower() != request.source_image_identity.lower():
                raise ImageStateConflictError(
                    message="Original photograph bytes do not match source_image_identity."
                )
            gen_trusted = validate_trusted_input_image(
                request.generated_output_item.artifact_data,
                settings=self._settings,
                capability_max_bytes=capability.max_input_image_bytes,
                require_stripped_metadata=True,
            )
            timeout_sec = min(
                request.timeout_seconds or self._settings.ai_request_timeout_seconds,
                self._settings.ai_request_timeout_seconds,
            )
            paired_req = PairedComparisonInput(
                request_id=request.request_id,
                original_image=orig_trusted,
                generated_image=gen_trusted,
                instructions=(
                    "Compare fixed architectural openings, walls, perspective, ceiling, floor, and fixed "
                    "elements between original and generated room photos without inventing coordinates."
                ),
                model_id=capability.model_id,
                timeout_seconds=timeout_sec,
            )
            async with self._paired_lock:
                paired_resp = await execute_paired_comparison(
                    adapter=self._paired_adapter,
                    payload=paired_req,
                    timeout_seconds=timeout_sec,
                )
            observations = paired_resp.observations
            usage_meta = paired_resp.usage
            is_simulated = paired_resp.is_simulated
            evaluation_method = "multimodal_paired_comparison"
            evidence_source = "paired_multimodal_comparison"
        else:
            evaluation_method = "technical_only" if is_valid_img else "not_evaluated"
            evidence_source = "deterministic_technical_check"

        technical, perspective = evaluate_technical_and_perspective_compatibility(
            baseline=baseline,
            generated_width=gen_w,
            generated_height=gen_h,
            is_valid_image=is_valid_img,
            generated_observations=observations,
        )

        matching = match_structural_features(
            baseline=baseline,
            generated_observations=observations,
        )

        deviations = classify_structural_deviations(
            baseline=baseline,
            matching=matching,
            perspective=perspective,
            technical=technical,
            evidence_source=evidence_source,
        )

        has_semantic = observations is not None and observations.room_analysis is not None
        acceptance = evaluate_geometry_acceptance(
            policy=self._policy,
            matching=matching,
            deviations=deviations,
            perspective=perspective,
            technical=technical,
            has_semantic_observations=has_semantic,
        )

        refinement = build_geometry_refinement_suggestion(
            acceptance_status=acceptance.acceptance_status,
            deviations=deviations,
        )

        warnings_list: list[str] = list(technical.warnings)
        if not has_semantic:
            warnings_list.append(
                "Generated room architectural observations are unavailable; semantic geometry remains unevaluated."
            )
        if matching.uncertain_features:
            warnings_list.append(
                f"{len(matching.uncertain_features)} architectural feature(s) had limited visibility or occlusion."
            )

        limitations_list: list[str] = list(baseline.visibility_limitations)
        if observations is not None:
            limitations_list.extend(observations.limitations)
        limitations_list.extend(perspective.limitations)

        duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)

        result = GeometryValidationResult(
            schema_version=GEOMETRY_VALIDATION_SCHEMA_VERSION,
            evaluation_policy_version=self._policy.policy_version,
            request_id=request.request_id,
            project_id=request.project.id,
            room_id=request.room.id,
            source_image_identity=request.source_image_identity,
            generated_output_identity=request.generated_output_identity,
            evaluation_method=evaluation_method,
            evaluated_categories=acceptance.evaluated_categories,
            unevaluated_categories=acceptance.unevaluated_categories,
            evidence_coverage=acceptance.evidence_coverage,
            structural_deviations=deviations,
            correspondences=matching.correspondences,
            preserved_features=matching.preserved_features,
            uncertain_features=matching.uncertain_features,
            perspective_assessment=perspective,
            user_preference_consistency=matching.user_preservation_results,
            technical_compatibility=technical,
            optional_consistency_score=acceptance.optional_score,
            acceptance_status=acceptance.acceptance_status,
            refinement_suggestion=refinement,
            warnings=tuple(dict.fromkeys(warnings_list)),
            limitations=tuple(dict.fromkeys(limitations_list)),
            evaluated_at=datetime.now(tz=UTC),
            processing_duration_ms=duration_ms,
            usage_metadata=usage_meta,
            disclaimer=GEOMETRY_DISCLAIMER,
            is_simulated=is_simulated,
        )

        if request.allow_multimodal_comparison and request.idempotency_key is not None:
            self._completed_paired_keys[(str(request.user_id), request.idempotency_key)] = result

        _logger.info(
            "geometry_validation_completed request_id=%s project_id=%s room_id=%s method=%s "
            "acceptance=%s coverage=%.2f deviations=%d simulated=%s duration_ms=%d",
            request.request_id,
            request.project.id,
            request.room.id,
            evaluation_method,
            result.acceptance_status,
            result.evidence_coverage,
            len(result.structural_deviations),
            str(result.is_simulated).lower(),
            duration_ms,
        )
        return result
