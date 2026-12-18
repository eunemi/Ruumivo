"""Modular persistence, retrieval, and reconciliation services for AI room designs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import hashlib
import json
from typing import Any, Literal
from uuid import UUID, uuid4

from app.ai.generation.schemas import GeneratedOutputItem, GenerationResult
from app.ai.geometry_preservation.schemas import GeometryValidationResult
from app.ai.prompt_engine.schemas import GenerationPromptPackage
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.usage import AIUsageMetadata
from app.core.config import Settings
from app.core.errors import (
    GeneratedDesignNotFoundError,
    ImageStateConflictError,
    ImageUploadFailedError,
    PersistenceStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.integrations.generated_design_storage import (
    GeneratedDesignStorageGateway,
    is_valid_generated_design_storage_path,
)
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.design_persistence import (
    AIOperationCategory,
    AIOperationOutcome,
    AIUsageRecord,
    DesignGenerationRequestRecord,
    DesignPreviewSignedUrlResult,
    GeneratedDesignRecord,
    GeometryEvaluationRecord,
    PersistGeneratedDesignInput,
    PublicationStatus,
    ReconciliationCandidateSummary,
    ReconciliationReport,
    RoomAnalysisRecord,
    RoomImageVersionRecord,
    build_generated_design_storage_path,
    compute_generation_request_fingerprint,
)

_logger = get_logger("ruumivo.api.services.design_persistence")

GENERATION_POLICY_VERSION = "1.0.0"


def _map_ai_operation_type(metadata: AIUsageMetadata) -> AIOperationCategory:
    if metadata.operation_type == "vision_analysis":
        return "room_analysis"
    return "image_generation"


def _build_usage_payload_from_metadata(metadata: AIUsageMetadata) -> dict[str, Any]:
    """Extracts sanitized usage telemetry preserving unreported metrics as NULL (never 0)."""
    return {
        "usage_status": metadata.usage_status,
        "input_tokens": metadata.input_tokens,
        "output_tokens": metadata.output_tokens,
        "image_count": metadata.image_count,
        "provider_billing_unit": metadata.provider_billing_unit,
        "provider_billing_amount": (
            str(metadata.provider_billing_amount)
            if metadata.provider_billing_amount is not None
            else None
        ),
        "is_cost_estimate": metadata.is_cost_estimate,
    }


def _serialize_room_analysis_snapshot(result: RoomAnalysisResult) -> dict[str, Any]:
    """Serializes structured AI room analysis omitting provider secrets or binary blobs."""
    return {
        "schema_version": result.schema_version,
        "analysis": result.analysis.model_dump(mode="json"),
        "room_type_comparison": result.room_type_comparison.model_dump(mode="json"),
        "mandatory_preservation_rules": [
            item.model_dump(mode="json") for item in result.mandatory_preservation_rules
        ],
        "deterministic_pixel_colors": [
            item.model_dump(mode="json") for item in result.deterministic_pixel_colors
        ],
        "provenance": result.provenance.model_dump(mode="json"),
        "disclaimer": result.disclaimer,
    }


def _serialize_geometry_evaluation_snapshot(result: GeometryValidationResult) -> dict[str, Any]:
    """Serializes structured geometry evaluation without fabricating claims or storing URLs."""
    return {
        "schema_version": result.schema_version,
        "evaluation_policy_version": result.evaluation_policy_version,
        "request_id": result.request_id,
        "source_image_identity": result.source_image_identity,
        "generated_output_identity": result.generated_output_identity,
        "evaluation_method": result.evaluation_method,
        "evaluated_categories": list(result.evaluated_categories),
        "unevaluated_categories": list(result.unevaluated_categories),
        "evidence_coverage": result.evidence_coverage,
        "structural_deviations": [
            item.model_dump(mode="json") for item in result.structural_deviations
        ],
        "correspondences": [item.model_dump(mode="json") for item in result.correspondences],
        "preserved_features": list(result.preserved_features),
        "uncertain_features": list(result.uncertain_features),
        "perspective_assessment": result.perspective_assessment.model_dump(mode="json"),
        "user_preference_consistency": [
            item.model_dump(mode="json") for item in result.user_preference_consistency
        ],
        "technical_compatibility": result.technical_compatibility.model_dump(mode="json"),
        "optional_consistency_score": (
            result.optional_consistency_score.model_dump(mode="json")
            if result.optional_consistency_score is not None
            else None
        ),
        "acceptance_status": result.acceptance_status,
        "refinement_suggestion": (
            result.refinement_suggestion.model_dump(mode="json")
            if result.refinement_suggestion is not None
            else None
        ),
        "warnings": list(result.warnings),
        "limitations": list(result.limitations),
        "evaluated_at": result.evaluated_at.isoformat(),
        "disclaimer": result.disclaimer,
        "is_simulated": result.is_simulated,
    }


def output_item_to_persistence_input(
    item: GeneratedOutputItem,
    *,
    is_simulated: bool = False,
    target_publication_status: Literal["available", "private_review", "rejected"] | None = None,
) -> PersistGeneratedDesignInput:
    """Converts validated ImageGenerationService artifact item to persistence input."""
    resolved_target = target_publication_status
    if resolved_target is None:
        if item.quality.technical_status in ("failed",):
            resolved_target = "rejected"
        else:
            # Conservative publication gating prior to downstream visual/geometry checks
            resolved_target = "private_review"
    return PersistGeneratedDesignInput(
        output_index=item.output_index,
        content_type=item.content_type,
        width=item.width,
        height=item.height,
        size_bytes=item.size_bytes,
        content_sha256=item.sha256,
        artifact_bytes=item.artifact_data,
        provider_output_id=None,
        technical_validation_status=item.quality.technical_status,
        target_publication_status=resolved_target,
        is_simulated=is_simulated,
    )


class DesignPersistenceService:
    """Coordinates atomic AI persistence and recoverable Storage transactions."""

    def __init__(
        self,
        *,
        settings: Settings,
        repository: AIPersistenceRepository,
        storage: GeneratedDesignStorageGateway,
        project_repository: ProjectRepository | None = None,
        room_repository: RoomRepository | None = None,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._storage = storage
        self._projects = project_repository
        self._rooms = room_repository

    async def persist_room_image_version(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        new_path: str,
        expected_old_path: str | None,
        width: int,
        height: int,
        size_bytes: int,
        content_sha256: str,
        content_type: Literal["image/jpeg", "image/png", "image/webp"] = "image/jpeg",
    ) -> tuple[UUID, int, datetime]:
        """Atomically creates next room_image_versions record & sets room CAS pointers."""
        res = await self._repo.record_room_image_version_and_set_current(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            new_path=new_path,
            expected_old_path=expected_old_path,
            content_type=content_type,
            width=width,
            height=height,
            size_bytes=size_bytes,
            content_sha256=content_sha256.lower(),
            is_legacy_backfill=False,
        )
        outcome = res.get("outcome")
        if outcome == "conflict":
            raise ImageStateConflictError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and cannot update room image versions."
            )
        if outcome == "not_found":
            raise RoomNotFoundError()
        if outcome != "updated":
            raise PersistenceStateConflictError(
                message=f"Unable to record room image version ({outcome})."
            )
        return (
            UUID(str(res["version_id"])),
            int(res["version_number"]),
            datetime.fromisoformat(str(res["updated_at"])),
        )

    async def persist_room_analysis_result(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        result: RoomAnalysisResult,
        operation_id: UUID,
        attempt_number: int = 1,
    ) -> tuple[RoomAnalysisRecord, AIUsageRecord]:
        """Persists validated RoomAnalysisResult + deduplicated AIUsageRecord."""
        analysis_record = await self._repo.record_room_analysis(
            user_id=user_id,
            room_id=room_id,
            room_image_version_id=room_image_version_id,
            provider=result.provenance.provider,
            model=result.provenance.model_id,
            schema_version=result.schema_version,
            instruction_version=result.provenance.analysis_instruction_version,
            provider_request_id=result.usage.provider_request_id,
            analysis_data=_serialize_room_analysis_snapshot(result),
            image_suitability=result.analysis.image_quality.suitability,
            analysis_status="succeeded",
            failure_code=None,
            processing_duration_ms=result.usage.request_duration_ms,
            is_simulated=result.provenance.is_simulated,
        )
        usage_record, _ = await self._repo.record_ai_usage(
            user_id=user_id,
            operation_id=operation_id,
            attempt_number=attempt_number,
            operation_type="room_analysis",
            provider=result.usage.provider,
            model=result.usage.model_id,
            operation_status="succeeded",
            usage_data=_build_usage_payload_from_metadata(result.usage),
            room_analysis_id=analysis_record.id,
            provider_request_id=result.usage.provider_request_id,
            estimated_cost=result.usage.estimated_cost_usd,
            actual_cost=None,
            billing_currency=result.usage.billing_currency,
            pricing_reference_version=result.usage.pricing_reference_version,
            processing_duration_ms=result.usage.request_duration_ms,
            is_simulated=result.usage.is_simulated,
        )
        return analysis_record, usage_record

    async def persist_failed_room_analysis_telemetry(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        provider: str,
        model: str,
        schema_version: str,
        instruction_version: str,
        image_suitability: Literal["suitable", "limited", "unsuitable", "unknown"],
        analysis_status: Literal["failed", "invalid_response"],
        failure_code: str,
        processing_duration_ms: int,
        operation_id: UUID,
        attempt_number: int = 1,
        operation_status: AIOperationOutcome = "failed",
        provider_request_id: str | None = None,
        estimated_cost: Decimal | None = None,
        is_simulated: bool = False,
    ) -> tuple[RoomAnalysisRecord, AIUsageRecord]:
        """Persists failed/invalid analysis observation alongside honest AI usage record."""
        analysis_record = await self._repo.record_room_analysis(
            user_id=user_id,
            room_id=room_id,
            room_image_version_id=room_image_version_id,
            provider=provider,
            model=model,
            schema_version=schema_version,
            instruction_version=instruction_version,
            provider_request_id=provider_request_id,
            analysis_data={
                "schema_version": schema_version,
                "analysis_status": analysis_status,
                "failure_code": failure_code,
            },
            image_suitability=image_suitability,
            analysis_status=analysis_status,
            failure_code=failure_code,
            processing_duration_ms=processing_duration_ms,
            is_simulated=is_simulated,
        )
        usage_record, _ = await self._repo.record_ai_usage(
            user_id=user_id,
            operation_id=operation_id,
            attempt_number=attempt_number,
            operation_type="room_analysis",
            provider=provider,
            model=model,
            operation_status=operation_status,
            usage_data={"usage_status": "unknown", "input_tokens": None, "output_tokens": None},
            room_analysis_id=analysis_record.id,
            provider_request_id=provider_request_id,
            estimated_cost=estimated_cost,
            actual_cost=None,
            billing_currency="USD",
            processing_duration_ms=processing_duration_ms,
            is_simulated=is_simulated,
        )
        return analysis_record, usage_record

    async def create_generation_request_from_prompt(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        room_analysis_id: UUID | None,
        background_job_id: UUID | None,
        interior_style_id: UUID | None,
        prompt_package: GenerationPromptPackage,
        preference_snapshot: dict[str, Any],
        idempotency_key: str | None = None,
        generation_policy_version: str = GENERATION_POLICY_VERSION,
        is_simulated: bool = False,
    ) -> tuple[DesignGenerationRequestRecord, bool]:
        """Snapshots prompt/design plan/preferences and detects idempotency conflicts."""
        req_fp = compute_generation_request_fingerprint(
            room_id=room_id,
            room_image_version_id=room_image_version_id,
            room_analysis_id=room_analysis_id,
            interior_style_id=interior_style_id,
            provider=prompt_package.provider,
            model=prompt_package.model,
            prompt_fingerprint=prompt_package.provenance.reproducibility_sha256,
            requested_output_count=prompt_package.supported_generation_options.output_count,
            preference_snapshot=preference_snapshot,
        )
        return await self._repo.create_generation_request(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            room_image_version_id=room_image_version_id,
            room_analysis_id=room_analysis_id,
            background_job_id=background_job_id,
            interior_style_id=interior_style_id,
            provider=prompt_package.provider,
            model=prompt_package.model,
            preference_snapshot=preference_snapshot,
            design_plan_snapshot=prompt_package.design_plan.model_dump(mode="json"),
            prompt_template_version=prompt_package.prompt_template_version,
            style_definition_version=prompt_package.style_definition_version,
            prompt_package_schema_version=prompt_package.schema_version,
            generation_policy_version=generation_policy_version,
            prompt_fingerprint=prompt_package.provenance.reproducibility_sha256,
            requested_output_count=prompt_package.supported_generation_options.output_count,
            idempotency_key=idempotency_key,
            request_fingerprint=req_fp,
            is_simulated=is_simulated,
        )

    async def persist_generation_outputs_and_usage(
        self,
        *,
        generation_request: DesignGenerationRequestRecord,
        outputs: list[PersistGeneratedDesignInput],
        usage: AIUsageMetadata,
        operation_id: UUID,
        attempt_number: int = 1,
        provider_request_id: str | None = None,
        actual_cost: Decimal | None = None,
    ) -> tuple[DesignGenerationRequestRecord, list[GeneratedDesignRecord], AIUsageRecord]:
        """Executes reserve -> upload -> verify finalize DB-Storage flow cleanly."""
        if not outputs:
            raise PersistenceStateConflictError(
                message="At least one generated output is required for design persistence."
            )

        updated_request = await self._repo.transition_generation_request_status(
            user_id=generation_request.user_id,
            request_id=generation_request.id,
            new_status="generating",
            provider_request_id=provider_request_id,
        )

        persisted: list[GeneratedDesignRecord] = []
        for item in outputs:
            design_id = uuid4()
            object_path = build_generated_design_storage_path(
                user_id=generation_request.user_id,
                project_id=generation_request.project_id,
                room_id=generation_request.room_id,
                generation_request_id=generation_request.id,
                generated_design_id=design_id,
                content_type=item.content_type,
            )

            reserved = await self._repo.reserve_generated_design(
                design_id=design_id,
                user_id=generation_request.user_id,
                generation_request_id=generation_request.id,
                output_index=item.output_index,
                storage_path=object_path,
                content_type=item.content_type,
                width=item.width,
                height=item.height,
                size_bytes=item.size_bytes,
                content_sha256=item.content_sha256,
                provider_output_id=item.provider_output_id,
                technical_validation_status=item.technical_validation_status,
                is_simulated=item.is_simulated or generation_request.is_simulated,
            )

            try:
                await self._storage.upload_generated_design(
                    user_id=generation_request.user_id,
                    project_id=generation_request.project_id,
                    room_id=generation_request.room_id,
                    generation_request_id=generation_request.id,
                    generated_design_id=reserved.id,
                    object_path=object_path,
                    image_bytes=item.artifact_bytes,
                    content_type=item.content_type,
                )
            except Exception:
                await self._compensate_failed_upload(design=reserved)
                raise

            try:
                finalized = await self._repo.finalize_generated_design_storage(
                    user_id=generation_request.user_id,
                    design_id=reserved.id,
                    target_publication_status=item.target_publication_status,
                )
            except Exception:
                removed = await self._storage.remove_generated_design(
                    user_id=generation_request.user_id,
                    project_id=generation_request.project_id,
                    room_id=generation_request.room_id,
                    generation_request_id=generation_request.id,
                    generated_design_id=reserved.id,
                    object_path=object_path,
                )
                if not removed:
                    _logger.warning(
                        "Storage cleanup failed after DB finalize error (design_id=%s, path=%s)",
                        reserved.id,
                        object_path,
                    )
                raise

            persisted.append(finalized)

        final_req_status = (
            "completed" if len(persisted) >= generation_request.requested_output_count else "partial"
        )
        updated_request = await self._repo.transition_generation_request_status(
            user_id=generation_request.user_id,
            request_id=generation_request.id,
            new_status=final_req_status,
            provider_request_id=provider_request_id,
        )

        usage_record, _ = await self._repo.record_ai_usage(
            user_id=generation_request.user_id,
            operation_id=operation_id,
            attempt_number=attempt_number,
            operation_type="image_generation",
            provider=usage.provider,
            model=usage.model_id,
            operation_status="succeeded",
            usage_data=_build_usage_payload_from_metadata(usage),
            generation_request_id=generation_request.id,
            provider_request_id=provider_request_id or usage.provider_request_id,
            estimated_cost=usage.estimated_cost_usd,
            actual_cost=actual_cost,
            billing_currency=usage.billing_currency,
            pricing_reference_version=usage.pricing_reference_version,
            processing_duration_ms=usage.request_duration_ms,
            is_simulated=usage.is_simulated or generation_request.is_simulated,
        )
        return updated_request, persisted, usage_record

    async def persist_generation_result(
        self,
        *,
        generation_request: DesignGenerationRequestRecord,
        generation_result: GenerationResult,
        operation_id: UUID,
        attempt_number: int = 1,
        target_publication_status: Literal["available", "private_review", "rejected"] | None = None,
    ) -> tuple[DesignGenerationRequestRecord, list[GeneratedDesignRecord], AIUsageRecord]:
        """Bridge converting in-memory ImageGenerationService GenerationResult to persistent state."""
        inputs = [
            output_item_to_persistence_input(
                item,
                is_simulated=generation_result.provenance.is_simulated,
                target_publication_status=target_publication_status,
            )
            for item in generation_result.outputs
        ]
        return await self.persist_generation_outputs_and_usage(
            generation_request=generation_request,
            outputs=inputs,
            usage=generation_result.usage,
            operation_id=operation_id,
            attempt_number=attempt_number,
            provider_request_id=generation_result.provenance.provider_request_id,
        )

    async def persist_uncertain_or_failed_generation_usage(
        self,
        *,
        generation_request: DesignGenerationRequestRecord,
        operation_id: UUID,
        attempt_number: int,
        operation_status: Literal["failed", "uncertain", "cancelled"],
        processing_duration_ms: int,
        provider_request_id: str | None = None,
        estimated_cost: Decimal | None = None,
        error_code: str | None = None,
    ) -> tuple[DesignGenerationRequestRecord, AIUsageRecord]:
        """Records billable/uncertain usage telemetry even when provider generation fails or times out."""
        next_req_status = "cancelled" if operation_status == "cancelled" else "failed"
        updated_req = await self._repo.transition_generation_request_status(
            user_id=generation_request.user_id,
            request_id=generation_request.id,
            new_status=next_req_status,
            provider_request_id=provider_request_id,
        )
        usage_payload: dict[str, Any] = {
            "usage_status": "unknown",
            "input_tokens": None,
            "output_tokens": None,
            "image_count": None,
        }
        if error_code:
            usage_payload["error_code"] = error_code

        usage_record, _ = await self._repo.record_ai_usage(
            user_id=generation_request.user_id,
            operation_id=operation_id,
            attempt_number=attempt_number,
            operation_type="image_generation",
            provider=generation_request.provider,
            model=generation_request.model,
            operation_status=operation_status,
            usage_data=usage_payload,
            generation_request_id=generation_request.id,
            provider_request_id=provider_request_id,
            estimated_cost=estimated_cost,
            actual_cost=None,
            billing_currency="USD",
            processing_duration_ms=processing_duration_ms,
            is_simulated=generation_request.is_simulated,
        )
        return updated_req, usage_record

    async def persist_geometry_evaluation_result(
        self,
        *,
        user_id: UUID,
        generated_design_id: UUID,
        evaluation_result: GeometryValidationResult,
        operation_id: UUID | None = None,
        attempt_number: int = 1,
    ) -> tuple[GeometryEvaluationRecord, GeneratedDesignRecord, AIUsageRecord | None]:
        """Persists GeometryValidationResult, updates authoritative link, and optionally records usage."""
        usage_meta = evaluation_result.usage_metadata
        eval_record, updated_design = await self._repo.record_geometry_evaluation(
            user_id=user_id,
            generated_design_id=generated_design_id,
            schema_version=evaluation_result.schema_version,
            evaluation_policy_version=evaluation_result.evaluation_policy_version,
            evaluation_method=evaluation_result.evaluation_method,
            acceptance_status=evaluation_result.acceptance_status,
            evaluation_data=_serialize_geometry_evaluation_snapshot(evaluation_result),
            processing_duration_ms=evaluation_result.processing_duration_ms,
            provider=usage_meta.provider if usage_meta else None,
            model=usage_meta.model_id if usage_meta else None,
            provider_request_id=usage_meta.provider_request_id if usage_meta else None,
            is_simulated=evaluation_result.is_simulated,
        )

        usage_record: AIUsageRecord | None = None
        if usage_meta is not None and operation_id is not None:
            usage_record, _ = await self._repo.record_ai_usage(
                user_id=user_id,
                operation_id=operation_id,
                attempt_number=attempt_number,
                operation_type="geometry_evaluation",
                provider=usage_meta.provider,
                model=usage_meta.model_id,
                operation_status="succeeded",
                usage_data=_build_usage_payload_from_metadata(usage_meta),
                geometry_evaluation_id=eval_record.id,
                provider_request_id=usage_meta.provider_request_id,
                estimated_cost=usage_meta.estimated_cost_usd,
                actual_cost=None,
                billing_currency=usage_meta.billing_currency,
                pricing_reference_version=usage_meta.pricing_reference_version,
                processing_duration_ms=usage_meta.request_duration_ms,
                is_simulated=usage_meta.is_simulated or evaluation_result.is_simulated,
            )
        return eval_record, updated_design, usage_record

    async def delete_generated_design(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignRecord:
        """Executes idempotent two-phase deletion (`deletion_pending` -> remove object -> `deleted`)."""
        outcome, design = await self._repo.begin_generated_design_deletion(
            user_id=user_id,
            design_id=design_id,
        )
        if design is None:
            raise GeneratedDesignNotFoundError()
        if outcome == "already_deleted":
            return design

        removed = await self._storage.remove_generated_design(
            user_id=user_id,
            project_id=design.project_id,
            room_id=design.room_id,
            generation_request_id=design.generation_request_id,
            generated_design_id=design.id,
            object_path=design.storage_path,
        )
        if not removed:
            # Leave DB row in `deletion_pending` (already hidden from Storage RLS & clients)
            # so background reconciliation can cleanly retry object removal before `deleted`.
            _logger.warning(
                "Generated design left in deletion_pending due to Storage delete error (design_id=%s)",
                design.id,
            )
            return design

        return await self._repo.complete_generated_design_deletion(
            user_id=user_id,
            design_id=design.id,
        )

    async def set_design_saved(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        is_saved: bool,
    ) -> GeneratedDesignRecord:
        """Marks/unmarks a publishable non-archived generated design as saved."""
        return await self._repo.set_generated_design_saved(
            user_id=user_id,
            design_id=design_id,
            is_saved=is_saved,
        )

    async def _compensate_failed_upload(self, *, design: GeneratedDesignRecord) -> None:
        try:
            await self._repo.begin_generated_design_deletion(
                user_id=design.user_id,
                design_id=design.id,
            )
            await self._repo.complete_generated_design_deletion(
                user_id=design.user_id,
                design_id=design.id,
            )
        except Exception as cleanup_exc:
            _logger.warning(
                "Best-effort failed-upload compensation incomplete (design_id=%s, err=%s)",
                design.id,
                type(cleanup_exc).__name__,
            )


class GeneratedDesignRetrievalService:
    """Authorized private generated design retrieval issuing short-lived signed URLs only."""

    def __init__(
        self,
        *,
        settings: Settings,
        repository: AIPersistenceRepository,
        storage: GeneratedDesignStorageGateway,
        project_repository: ProjectRepository | None = None,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._storage = storage
        self._projects = project_repository

    async def get_signed_preview_url(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        allow_private_review: bool = False,
        expires_in_seconds: int | None = None,
    ) -> DesignPreviewSignedUrlResult:
        """Verifies user ownership, lifecycle state, and publication gate before signing URL."""
        design = await self._repo.get_generated_design_for_user(
            user_id=user_id,
            design_id=design_id,
        )
        if design is None or design.user_id != user_id:
            raise GeneratedDesignNotFoundError()

        if self._projects is not None:
            project = await self._projects.get_project_by_id(
                user_id=user_id,
                project_id=design.project_id,
            )
            if project is None:
                raise ProjectNotFoundError()

        if design.deleted_at is not None or design.storage_verified_at is None:
            raise GeneratedDesignNotFoundError()

        allowed_statuses: tuple[PublicationStatus, ...] = (
            ("available", "private_review") if allow_private_review else ("available",)
        )
        if design.publication_status not in allowed_statuses:
            raise GeneratedDesignNotFoundError()

        if not is_valid_generated_design_storage_path(
            design.storage_path,
            user_id=design.user_id,
            project_id=design.project_id,
            room_id=design.room_id,
            generation_request_id=design.generation_request_id,
            generated_design_id=design.id,
        ):
            raise GeneratedDesignNotFoundError()

        url, ttl = await self._storage.create_signed_download_url(
            user_id=design.user_id,
            project_id=design.project_id,
            room_id=design.room_id,
            generation_request_id=design.generation_request_id,
            generated_design_id=design.id,
            object_path=design.storage_path,
            expires_in_seconds=expires_in_seconds,
        )
        return DesignPreviewSignedUrlResult(
            design_id=design.id,
            publication_status=design.publication_status,
            content_type=design.content_type,
            expires_in_seconds=ttl,
            signed_url=url,
        )


class DesignPersistenceReconciliationService:
    """Bounded reconciliation service detecting/cleaning stale pending_storage & deletion_pending records."""

    def __init__(
        self,
        *,
        repository: AIPersistenceRepository,
        storage: GeneratedDesignStorageGateway,
    ) -> None:
        self._repo = repository
        self._storage = storage

    async def reconcile(
        self,
        *,
        dry_run: bool = True,
        older_than_seconds: int = 900,
        limit: int = 50,
    ) -> ReconciliationReport:
        """Inspects stale transitional records; mutates DB/Storage only when dry_run=False."""
        pending_designs, deleting_designs = await self._repo.find_designs_requiring_reconciliation(
            older_than_seconds=older_than_seconds,
            limit=limit,
        )

        candidates: list[ReconciliationCandidateSummary] = []
        repaired_ids: list[UUID] = []

        for design in pending_designs:
            exists = await self._storage.object_exists(
                user_id=design.user_id,
                project_id=design.project_id,
                room_id=design.room_id,
                generation_request_id=design.generation_request_id,
                generated_design_id=design.id,
                object_path=design.storage_path,
            )
            action = "inspect_or_mark_rejected" if exists else "complete_deletion_record"
            candidates.append(
                ReconciliationCandidateSummary(
                    design_id=design.id,
                    user_id=design.user_id,
                    room_id=design.room_id,
                    storage_path=design.storage_path,
                    publication_status=design.publication_status,
                    storage_object_present=exists,
                    recommended_action=action,
                )
            )
            if not dry_run and not exists:
                await self._repo.complete_generated_design_deletion(
                    user_id=design.user_id,
                    design_id=design.id,
                )
                repaired_ids.append(design.id)

        for design in deleting_designs:
            exists = await self._storage.object_exists(
                user_id=design.user_id,
                project_id=design.project_id,
                room_id=design.room_id,
                generation_request_id=design.generation_request_id,
                generated_design_id=design.id,
                object_path=design.storage_path,
            )
            action = "retry_storage_delete_then_complete" if exists else "complete_deletion_record"
            candidates.append(
                ReconciliationCandidateSummary(
                    design_id=design.id,
                    user_id=design.user_id,
                    room_id=design.room_id,
                    storage_path=design.storage_path,
                    publication_status=design.publication_status,
                    storage_object_present=exists,
                    recommended_action=action,
                )
            )
            if not dry_run:
                if exists:
                    removed = await self._storage.remove_generated_design(
                        user_id=design.user_id,
                        project_id=design.project_id,
                        room_id=design.room_id,
                        generation_request_id=design.generation_request_id,
                        generated_design_id=design.id,
                        object_path=design.storage_path,
                    )
                    if not removed:
                        continue
                await self._repo.complete_generated_design_deletion(
                    user_id=design.user_id,
                    design_id=design.id,
                )
                repaired_ids.append(design.id)

        return ReconciliationReport(
            dry_run=dry_run,
            older_than_seconds=older_than_seconds,
            pending_storage_inspected=len(pending_designs),
            deletion_pending_inspected=len(deleting_designs),
            candidates=tuple(candidates),
            repaired_design_ids=tuple(repaired_ids),
        )
