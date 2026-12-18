"""Asynchronous AI generation submission, workflow orchestrator, status, cancel & design APIs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
import hashlib
import json
from typing import Any, Literal
from uuid import UUID, uuid4

from app.ai.errors import (
    AIConfigurationInvalidError,
    AIContentRejectedError,
    AIError,
    AIInvalidInputError,
    AIInvalidResponseError,
    AIOutcomeUnknownError,
    AIProviderUnavailableError,
    AIRateLimitedError,
    AIRequestTimeoutError,
)
from app.ai.generation.schemas import (
    GenerationPipelineRequest,
    GenerationSpendingAuthorization,
)
from app.ai.generation.service import ImageGenerationService
from app.ai.geometry_preservation.schemas import GEOMETRY_DISCLAIMER, GeometryComparisonRequest
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.ai.orchestration.policies import (
    compute_estimated_variation_group_cost,
    compute_group_progress_counts,
    compute_planned_billable_ops,
    derive_group_status,
    is_compatible_room_analysis,
    resolve_effective_preferences,
    resolve_publication_status_for_design,
    resolve_variation_count_and_style_ids,
    verify_generation_runtime_enabled,
    verify_project_eligible_for_generation,
    verify_user_consent,
)
from app.ai.prompt_engine.variations import get_same_style_directive
from app.ai.orchestration.stages import (
    STAGE_ESTIMATED_PROGRESS,
    get_user_safe_error_message,
)
from app.ai.orchestration.workflow import AIWorkflowRepository
from app.ai.prompt_engine.schemas import (
    CatalogStyleRecord,
    DesignPreferences,
)
from app.ai.prompt_engine.service import InteriorPromptService, PromptGenerationOptions
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.schemas import (
    MandatoryPreservationRule,
    RoomTypeComparison,
    VisionRoomAnalysisOutput,
)
from app.ai.room_understanding.provenance import RoomAnalysisProvenance
from app.ai.room_understanding.service import (
    RoomAnalysisContext,
    RoomAnalysisResult,
    RoomAnalysisService,
    RoomImageByteSource,
)
from app.ai.usage import build_usage_metadata
from app.core.config import Settings
from app.core.errors import (
    AIBudgetExceededError,
    AIDisabledError,
    DesignPreferenceConflictError,
    GeneratedDesignNotFoundError,
    GenerationIdempotencyConflictError,
    GenerationLimitReachedError,
    GenerationNotAllowedError,
    GenerationNotFoundError,
    ImageStateConflictError,
    InvalidInteriorStyleError,
    JobStateConflictError,
    ProjectNotFoundError,
    RoomImageNotFoundError,
    RoomImageRequiredError,
    RoomNotFoundError,
    SourceImageChangedError,
)
from app.core.logging import get_logger
from app.integrations.storage import RoomImageStorageGateway, is_valid_owned_room_image_path
from app.jobs.dispatcher import RedisJobDispatcher
from app.jobs.lifecycle import JobStatus, PermanentTaskError, TaskCancelledError
from app.repositories.ai_persistence import AIPersistenceRepository
from app.repositories.jobs import BackgroundJobRepository
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.design_persistence import (
    DesignGenerationRequestRecord,
    DesignGenerationVariationRecord,
    GeneratedDesignRecord,
    RoomAnalysisRecord,
    compute_generation_request_fingerprint,
)
from app.schemas.designs import (
    ComparisonGeometrySummary,
    ComparisonSourceImageSummary,
    DesignComparisonResponse,
    DesignSourceImageUrlResponse,
    GeneratedDesignDetailResponse,
    GeneratedDesignImageUrlResponse,
    GeneratedDesignListResponse,
    GeneratedDesignSummaryResponse,
    GeometryCategoryFinding,
    GeometryCategoryFindingStatus,
    GeometryCategoryKey,
)
from app.schemas.generations import (
    DesignAvailability,
    GenerationErrorSummary,
    GenerationListResponse,
    GenerationStatusResponse,
    GenerationSubmitRequest,
    GenerationSubmitResponse,
    GenerationSummaryItem,
    GroupExecutionStatus,
    VariationSummaryItem,
    WorkflowStage,
)
from app.schemas.projects import ProjectPagination, SortOrder
from app.services.design_persistence import (
    GENERATION_POLICY_VERSION,
    DesignPersistenceService,
    GeneratedDesignRetrievalService,
    output_item_to_persistence_input,
)

_logger = get_logger("ruumivo.api.ai.orchestration")


def _rehydrate_room_analysis_result(record: RoomAnalysisRecord) -> RoomAnalysisResult:
    """Rebuilds typed RoomAnalysisResult from persisted JSONB without fabricating usage counters."""
    data = record.analysis_data
    return RoomAnalysisResult(
        schema_version="1.0.0",
        analysis=VisionRoomAnalysisOutput.model_validate(data["analysis"]),
        room_type_comparison=RoomTypeComparison.model_validate(data["room_type_comparison"]),
        mandatory_preservation_rules=tuple(
            MandatoryPreservationRule.model_validate(r)
            for r in data["mandatory_preservation_rules"]
        ),
        deterministic_pixel_colors=tuple(data.get("deterministic_pixel_colors") or ()),
        disclaimer=str(data.get("disclaimer") or ""),
        provenance=RoomAnalysisProvenance.model_validate(data["provenance"]),
        usage=build_usage_metadata(
            provider=record.provider,
            model_id=record.model,
            operation_type="vision_analysis",
            request_duration_ms=record.processing_duration_ms,
            provider_request_id=record.provider_request_id,
            is_simulated=record.is_simulated,
        ),
    )


def _extract_style_label(req: DesignGenerationRequestRecord | None) -> str | None:
    if req is None:
        return None
    name = req.preference_snapshot.get("interior_style_name")
    slug = req.preference_snapshot.get("interior_style_slug")
    if isinstance(name, str) and name.strip():
        return name.strip()
    if isinstance(slug, str) and slug.strip():
        return slug.strip()
    return None


def _build_pagination(*, page: int, limit: int, total: int) -> ProjectPagination:
    total_pages = (total + limit - 1) // limit if total > 0 else 0
    return ProjectPagination(
        page=page,
        limit=limit,
        total=total,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_previous=page > 1 and total > 0,
    )


def _normalize_idempotency_key(*, header_key: str | None, body_key: str | None) -> str:
    cleaned_header = header_key.strip() if header_key else None
    cleaned_body = body_key.strip() if body_key else None
    if cleaned_header and cleaned_body and cleaned_header != cleaned_body:
        raise GenerationIdempotencyConflictError(
            message="Idempotency-Key header and body idempotency_key must match when both are provided."
        )
    key = cleaned_header or cleaned_body
    if not key or len(key) < 4 or len(key) > 128 or any(ch in key for ch in "\r\n\x00"):
        raise DesignPreferenceConflictError(
            message="A valid Idempotency-Key header (4-128 non-control characters) is required."
        )
    return key


class GenerationSubmissionService:
    """Validates preflight gates, persists atomic generation records, and dispatches to RQ."""

    def __init__(
        self,
        *,
        settings: Settings,
        project_repository: ProjectRepository,
        room_repository: RoomRepository,
        persistence_repository: AIPersistenceRepository,
        workflow_repository: AIWorkflowRepository,
        job_repository: BackgroundJobRepository,
        dispatcher: RedisJobDispatcher | None = None,
    ) -> None:
        self._settings = settings
        self._projects = project_repository
        self._rooms = room_repository
        self._persistence_repo = persistence_repository
        self._wf_repo = workflow_repository
        self._job_repo = job_repository
        self._dispatcher = dispatcher

    async def submit_generation(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        request_body: GenerationSubmitRequest,
        idempotency_key_header: str | None,
    ) -> tuple[GenerationSubmitResponse, bool]:
        """Executes full preflight and atomic submission; returns (response, is_created)."""
        # 1. Fail-closed runtime kill switches before touching user state or queues.
        verify_generation_runtime_enabled(self._settings)

        # 2. Idempotency key validation (required for billable generation requests).
        idempotency_key = _normalize_idempotency_key(
            header_key=idempotency_key_header,
            body_key=request_body.idempotency_key,
        )

        # 3. Ownership, eligibility & room membership checks.
        project = await self._projects.get_project_by_id(user_id=user_id, project_id=project_id)
        if project is None:
            raise ProjectNotFoundError()
        verify_project_eligible_for_generation(project)

        room = await self._rooms.get_room_by_id(project_id=project_id, room_id=room_id)
        if room is None:
            raise RoomNotFoundError()

        # 4. Source photograph and immutable revision verification.
        if not room.original_image_path:
            raise RoomImageRequiredError()
        current_version = await self._persistence_repo.get_current_room_image_version_for_user(
            user_id=user_id,
            room_id=room_id,
        )
        if (
            current_version is None
            or current_version.deleted_at is not None
            or current_version.storage_path != room.original_image_path
        ):
            raise SourceImageChangedError()

        # 5. Consent verification.
        consent_version = verify_user_consent(request=request_body, settings=self._settings)

        # 6. Resolve & validate variation mode, count against server cap, and ALL style selections.
        variation_mode, variation_count, style_ids = resolve_variation_count_and_style_ids(
            request=request_body,
            room_preferred_style_id=room.preferred_style_id,
            max_variations=self._settings.ai_generation_max_variations,
        )
        if len(style_ids) != variation_count:
            raise InvalidInteriorStyleError(
                message="Select an active interior style on the room or generation request."
            )

        style_cache: dict[UUID, CatalogStyleRecord] = {}
        resolved_styles: list[CatalogStyleRecord] = []
        for sid in style_ids:
            if sid not in style_cache:
                style_row = await self._rooms.get_interior_style_by_id(style_id=sid)
                if not style_row or not style_row.get("is_active"):
                    raise InvalidInteriorStyleError(
                        message="One or more selected interior styles were not found or are no longer active."
                    )
                style_cache[sid] = CatalogStyleRecord.model_validate(style_row)
            resolved_styles.append(style_cache[sid])

        primary_style = resolved_styles[0]
        primary_style_id = style_ids[0]

        # 7. Merge shared & per-variation preferences cleanly and compute deterministic fingerprints.
        variation_entries: list[dict[str, Any]] = []
        primary_snapshot: dict[str, Any] = {}
        for idx, style_record in enumerate(resolved_styles):
            try:
                _, var_snapshot = resolve_effective_preferences(
                    room=room,
                    request=request_body,
                    style_record=style_record,
                )
            except ValueError as exc:
                raise DesignPreferenceConflictError(message=str(exc)) from exc
            directive_key = (
                get_same_style_directive(idx).key if variation_mode == "same_style" else None
            )
            var_snapshot_enriched = {
                **var_snapshot,
                "variation_mode": variation_mode,
                "variation_index": idx,
                "variation_directive_key": directive_key,
            }
            if idx == 0:
                primary_snapshot = dict(var_snapshot_enriched)
            variation_entries.append(
                {
                    "variation_index": idx,
                    "variation_directive_key": directive_key,
                    "interior_style_id": str(style_record.id) if style_record.id else None,
                    "preference_snapshot": var_snapshot_enriched,
                    "design_plan_snapshot": {"stage": "pending_worker_analysis"},
                    "prompt_template_version": "interior-v1.0.0",
                }
            )

        provider = str(self._settings.ai_image_provider)
        model = str(self._settings.ai_image_model)
        prompt_fp = hashlib.sha256(
            json.dumps(
                {
                    "room_image_version_id": str(current_version.id),
                    "variation_mode": variation_mode,
                    "variation_count": variation_count,
                    "variations": [
                        {
                            "index": e["variation_index"],
                            "directive": e["variation_directive_key"],
                            "preference_snapshot": e["preference_snapshot"],
                        }
                        for e in variation_entries
                    ],
                    "provider": provider,
                    "model": model,
                    "policy": GENERATION_POLICY_VERSION,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        req_fp = compute_generation_request_fingerprint(
            room_id=room.id,
            room_image_version_id=current_version.id,
            room_analysis_id=None,
            interior_style_id=primary_style_id,
            provider=provider,
            model=model,
            prompt_fingerprint=prompt_fp,
            requested_output_count=variation_count,
            preference_snapshot={
                **primary_snapshot,
                "variation_mode": variation_mode,
                "variation_style_ids": [str(sid) for sid in style_ids],
                "requested_output_count": variation_count,
            },
        )

        # 8. Decide simulated vs real spending ceiling enforcement (fail-closed in live mode).
        is_simulated = bool(
            self._settings.ai_allow_simulated_workflows
            and self._settings.ai_test_adapters_enabled
            and not self._settings.is_production
            and provider == "deterministic_test"
        )
        enforce_ceiling = not is_simulated
        estimated_total = compute_estimated_variation_group_cost(
            self._settings,
            variation_count=variation_count,
            include_analysis=True,
        )
        planned_ops = compute_planned_billable_ops(
            variation_count=variation_count,
            include_analysis=True,
        )

        # 9. Atomic durable group creation (request + job + workflow + N variation rows).
        res = await self._wf_repo.create_variation_generation_submission_atomic(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            room_image_version_id=current_version.id,
            interior_style_id=primary_style_id,
            variation_mode=variation_mode,
            requested_output_count=variation_count,
            variations=variation_entries,
            provider=provider,
            model=model,
            preference_snapshot=primary_snapshot,
            design_plan_snapshot={
                "stage": "pending_worker_analysis",
                "variation_mode": variation_mode,
                "requested_output_count": variation_count,
                "primary_style_slug": primary_style.slug,
            },
            prompt_template_version="interior-v1.0.0",
            style_definition_version="2026-12-17.1",
            prompt_package_schema_version="1.0.0",
            generation_policy_version=GENERATION_POLICY_VERSION,
            prompt_fingerprint=prompt_fp,
            idempotency_key=idempotency_key,
            request_fingerprint=req_fp,
            consent_policy_version=consent_version,
            max_pending_per_user=self._settings.ai_generation_max_concurrent_per_user,
            enforce_spending_ceiling=enforce_ceiling,
            estimated_total_cost_usd=estimated_total,
            planned_billable_ops=planned_ops,
            is_simulated=is_simulated,
        )

        outcome = str(res.get("outcome") or "error")
        if outcome == "idempotency_conflict":
            raise GenerationIdempotencyConflictError()
        if outcome == "limit_exceeded":
            raise GenerationLimitReachedError()
        if outcome == "budget_exceeded":
            raise AIBudgetExceededError()
        if outcome == "project_archived":
            raise GenerationNotAllowedError(
                message="Archived projects cannot initiate design generation."
            )
        if outcome == "version_deleted":
            raise SourceImageChangedError()
        if outcome == "not_found":
            raise RoomNotFoundError()
        if outcome not in {"created", "idempotent_hit"}:
            raise AIDisabledError(message="Unable to persist generation request safely.")

        req_row = res["request"]
        job_row = res["job"]
        wf_row = res["workflow"]
        gen_id = UUID(str(req_row["id"]))
        job_id = UUID(str(job_row["id"]))
        created_at = datetime.fromisoformat(str(req_row["created_at"]))
        is_created = outcome == "created"
        enqueue_state: Literal["enqueued", "pending_enqueue", "dispatch_failed"] = (
            str(job_row.get("enqueue_state") or "pending_enqueue")  # type: ignore[assignment]
        )

        # 10. Best-effort RQ dispatch; durable DB row remains recoverable if Redis is unavailable!
        if is_created or enqueue_state in {"pending_enqueue", "dispatch_failed"}:
            if self._dispatcher is not None:
                try:
                    await asyncio.to_thread(
                        self._dispatcher.enqueue_job,
                        job_id=job_id,
                        max_retries=0,
                    )
                    await self._job_repo.mark_dispatched(job_id=job_id)
                    enqueue_state = "enqueued"
                except Exception as exc:
                    _logger.warning(
                        "Generation job queued durably but Redis dispatch delayed "
                        "(generation_id=%s, job_id=%s, err=%s)",
                        gen_id,
                        job_id,
                        type(exc).__name__,
                    )
                    try:
                        await self._job_repo.mark_dispatch_failed(job_id=job_id)
                        enqueue_state = "dispatch_failed"
                    except Exception:
                        enqueue_state = "pending_enqueue"
            else:
                enqueue_state = "pending_enqueue"

        status_url = (
            f"{self._settings.api_v1_prefix}/projects/{project_id}"
            f"/rooms/{room_id}/generations/{gen_id}"
        )
        return (
            GenerationSubmitResponse(
                generation_id=gen_id,
                job_id=job_id,
                variation_mode=str(req_row.get("variation_mode") or variation_mode),  # type: ignore[arg-type]
                requested_count=int(req_row.get("requested_output_count") or variation_count),
                status=str(job_row["status"]),  # type: ignore[arg-type]
                stage=str(wf_row["current_stage"]),  # type: ignore[arg-type]
                dispatch_state=enqueue_state,
                created_at=created_at,
                status_url=status_url,
            ),
            is_created,
        )


class GenerationQueryService:
    """Authorized status lookup, paginated generation history, and safe cancellation."""

    def __init__(
        self,
        *,
        project_repository: ProjectRepository,
        room_repository: RoomRepository,
        workflow_repository: AIWorkflowRepository,
        job_repository: BackgroundJobRepository,
        dispatcher: RedisJobDispatcher | None = None,
    ) -> None:
        self._projects = project_repository
        self._rooms = room_repository
        self._wf_repo = workflow_repository
        self._job_repo = job_repository
        self._dispatcher = dispatcher

    async def _require_room_scope(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> None:
        project = await self._projects.get_project_by_id(user_id=user_id, project_id=project_id)
        if project is None:
            raise ProjectNotFoundError()
        room = await self._rooms.get_room_by_id(project_id=project_id, room_id=room_id)
        if room is None:
            raise RoomNotFoundError()

    async def get_generation_status(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_id: UUID,
    ) -> GenerationStatusResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        gen_req = await self._wf_repo.get_generation_request_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_id=generation_id,
        )
        if gen_req is None or gen_req.background_job_id is None:
            raise GenerationNotFoundError()

        wf = await self._wf_repo.get_workflow_for_user(user_id=user_id, generation_id=gen_req.id)
        job = await self._wf_repo.get_job_for_user(user_id=user_id, job_id=gen_req.background_job_id)
        if wf is None or job is None:
            raise GenerationNotFoundError()

        variations = await self._wf_repo.list_variations_for_generation_user(
            user_id=user_id,
            generation_id=gen_req.id,
        )
        counts = (
            compute_group_progress_counts(
                requested_count=gen_req.requested_output_count,
                variations=variations,
            )
            if variations
            else None
        )
        any_uncertain = bool(wf.get("outcome_uncertain", False)) or any(
            v.outcome_uncertain for v in variations
        )
        any_review_required = any(v.design_availability == "review_required" for v in variations)
        if counts is not None:
            group_status = derive_group_status(
                counts=counts,
                any_uncertain=any_uncertain,
                job_status=job.status,
            )
            if (
                group_status == "failed"
                and counts.available_design_count == 0
                and any_review_required
            ):
                group_status = "partially_completed"
        else:
            raw_group = str(wf.get("group_status") or "")
            if raw_group in {
                "queued",
                "running",
                "completed",
                "partially_completed",
                "failed",
                "cancelled",
                "reconciliation_required",
            }:
                group_status = raw_group  # type: ignore[assignment]
            elif any_uncertain:
                group_status = "reconciliation_required"
            elif job.status == "cancelled":
                group_status = "cancelled"
            elif job.status == "succeeded":
                group_status = (
                    "completed"
                    if wf.get("design_availability") == "available"
                    else "failed"
                )
            elif job.status == "failed":
                group_status = "failed"
            else:
                group_status = "running" if job.status == "running" else "queued"

        variation_items: list[VariationSummaryItem] = []
        for var in variations:
            snap = var.preference_snapshot if isinstance(var.preference_snapshot, dict) else {}
            style_label = snap.get("interior_style_name") or snap.get("interior_style_slug")
            directive_label = (
                get_same_style_directive(var.variation_index).label
                if var.variation_directive_key is not None and 0 <= var.variation_index < 4
                else None
            )
            var_error = (
                GenerationErrorSummary(
                    code=var.error_code,
                    message=var.user_safe_error_message or get_user_safe_error_message(var.error_code),
                )
                if var.error_code
                else None
            )
            variation_items.append(
                VariationSummaryItem(
                    variation_id=var.id,
                    variation_index=var.variation_index,
                    variation_label=directive_label,
                    interior_style_id=var.interior_style_id,
                    interior_style=str(style_label).strip() if isinstance(style_label, str) and style_label.strip() else None,
                    execution_status=var.execution_status,
                    current_stage=str(var.current_stage),  # type: ignore[arg-type]
                    progress=var.progress,
                    design_availability=str(var.design_availability),  # type: ignore[arg-type]
                    design_id=var.design_id,
                    geometry_validation_status=var.geometry_validation_status,
                    outcome_uncertain=var.outcome_uncertain,
                    user_safe_error=var_error,
                )
            )

        avail_ids = [UUID(str(x)) for x in (wf.get("available_design_ids") or [])]
        if variations:
            var_avail_ids = [
                v.design_id
                for v in variations
                if v.design_availability == "available" and v.design_id is not None
            ]
            if var_avail_ids:
                avail_ids = var_avail_ids

        err_code = wf.get("normalized_error_code") or job.error_code
        err_msg = wf.get("user_safe_error_message")
        error_summary = (
            GenerationErrorSummary(
                code=str(err_code),
                message=str(err_msg or get_user_safe_error_message(str(err_code))),
            )
            if err_code
            else None
        )
        return GenerationStatusResponse(
            generation_id=gen_req.id,
            job_id=job.id,
            variation_mode=gen_req.variation_mode,
            requested_count=gen_req.requested_output_count,
            group_status=group_status,
            status=job.status,
            current_stage=str(wf["current_stage"]),  # type: ignore[arg-type]
            progress=job.progress,
            progress_type=str(wf.get("progress_type") or "application_stage_estimate"),  # type: ignore[arg-type]
            cancellation_requested=job.cancel_requested,
            created_at=gen_req.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
            design_availability=str(wf.get("design_availability") or "none"),  # type: ignore[arg-type]
            available_design_count=len(avail_ids),
            unresolved_count=counts.unresolved_count if counts is not None else (1 if any_uncertain else 0),
            available_design_ids=avail_ids,
            counts=counts,
            variations=variation_items,
            outcome_uncertain=any_uncertain,
            error=error_summary,
        )

    async def list_generations(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        page: int,
        limit: int,
        status_filter: JobStatus | None,
        sort_order: SortOrder,
    ) -> GenerationListResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        requests = await self._wf_repo.list_generation_requests_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        )
        items: list[GenerationSummaryItem] = []
        for req in requests:
            if req.background_job_id is None:
                continue
            wf = await self._wf_repo.get_workflow_for_user(user_id=user_id, generation_id=req.id)
            job = await self._wf_repo.get_job_for_user(user_id=user_id, job_id=req.background_job_id)
            if wf is None or job is None:
                continue
            if status_filter is not None and job.status != status_filter:
                continue
            avail_list = wf.get("available_design_ids") or []
            raw_group = str(wf.get("group_status") or ("queued" if job.status == "queued" else "running"))
            if raw_group not in {
                "queued",
                "running",
                "completed",
                "partially_completed",
                "failed",
                "cancelled",
                "reconciliation_required",
            }:
                raw_group = "queued"
            items.append(
                GenerationSummaryItem(
                    generation_id=req.id,
                    job_id=job.id,
                    source_image_version_id=req.room_image_version_id,
                    interior_style_id=req.interior_style_id,
                    variation_mode=req.variation_mode,
                    requested_count=req.requested_output_count,
                    group_status=raw_group,  # type: ignore[arg-type]
                    available_design_count=len(avail_list),
                    status=job.status,
                    current_stage=str(wf["current_stage"]),  # type: ignore[arg-type]
                    design_availability=str(wf.get("design_availability") or "none"),  # type: ignore[arg-type]
                    outcome_uncertain=bool(wf.get("outcome_uncertain", False)),
                    cancellation_requested=job.cancel_requested,
                    error_code=wf.get("normalized_error_code") or job.error_code,
                    created_at=req.created_at,
                    completed_at=job.completed_at,
                )
            )

        items.sort(key=lambda it: (it.created_at, str(it.generation_id)), reverse=(sort_order == "desc"))
        total = len(items)
        start = (page - 1) * limit
        page_items = items[start : start + limit]
        return GenerationListResponse(
            items=page_items,
            pagination=_build_pagination(page=page, limit=limit, total=total),
        )

    async def cancel_generation(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_id: UUID,
    ) -> GenerationStatusResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        gen_req = await self._wf_repo.get_generation_request_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_id=generation_id,
        )
        if gen_req is None or gen_req.background_job_id is None:
            raise GenerationNotFoundError()

        outcome, job = await self._job_repo.request_cancel(
            user_id=user_id,
            job_id=gen_req.background_job_id,
        )
        if outcome == "not_found" or job is None:
            raise GenerationNotFoundError()
        if outcome == "terminal_conflict":
            raise JobStateConflictError(
                message="Completed or permanently failed generations cannot be cancelled."
            )
        if outcome in {"cancelled", "already_cancelled"}:
            if self._dispatcher is not None:
                await asyncio.to_thread(self._dispatcher.cancel_queued_job, job_id=job.id)
            try:
                await self._wf_repo.sync_cancelled_generation_variations(
                    generation_id=gen_req.id,
                    user_id=user_id,
                )
            except Exception as exc:
                _logger.warning(
                    "Could not sync queued variations after cancellation (generation_id=%s, err=%s)",
                    gen_req.id,
                    type(exc).__name__,
                )
        return await self.get_generation_status(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_id=generation_id,
        )


_GEOMETRY_CATEGORY_LABELS: dict[GeometryCategoryKey, str] = {
    "openings": "Windows & Doors",
    "wall_boundaries": "Walls & Boundaries",
    "camera_perspective": "Camera Viewpoint",
    "ceiling_and_floor": "Ceiling & Floor Boundaries",
    "fixed_architecture": "Fixed Architectural Features",
}


def _build_geometry_summary(
    *,
    design: GeneratedDesignRecord,
    evaluation_data: dict[str, Any] | None,
    evaluation_method: str | None,
    evaluated_at: datetime | None,
) -> ComparisonGeometrySummary:
    """Projects persisted geometry evidence safely without percentages or raw provider data."""
    if not evaluation_data:
        return ComparisonGeometrySummary(
            acceptance_status=design.geometry_validation_status,
            evaluation_method=evaluation_method or "not_evaluated",
            evaluated_at=evaluated_at,
            disclaimer=GEOMETRY_DISCLAIMER,
        )

    evaluated_set = {str(x) for x in (evaluation_data.get("evaluated_categories") or [])}
    deviations = evaluation_data.get("structural_deviations") or []
    correspondences = evaluation_data.get("correspondences") or []

    tech = evaluation_data.get("technical_compatibility")
    tech_dict = tech if isinstance(tech, dict) else {}
    persp = evaluation_data.get("perspective_assessment")
    persp_dict = persp if isinstance(persp, dict) else {}

    categories: list[GeometryCategoryFinding] = []
    for cat_key, cat_label in _GEOMETRY_CATEGORY_LABELS.items():
        cat_devs = [
            d for d in deviations if isinstance(d, dict) and d.get("category") == cat_key
        ]
        cat_corrs = [
            c for c in correspondences if isinstance(c, dict) and c.get("category") == cat_key
        ]
        has_actionable_dev = any(
            d.get("severity") in {"critical", "major", "minor"} for d in cat_devs
        )
        has_uncertain = any(d.get("severity") == "uncertain" for d in cat_devs) or any(
            c.get("status") in {"uncertain", "occluded"} for c in cat_corrs
        )
        has_preserved = any(c.get("status") == "preserved" for c in cat_corrs)

        status_val: GeometryCategoryFindingStatus
        summary: str
        if has_actionable_dev:
            status_val = "deviation_detected"
            summary = "Potential visual deviation detected by configured checks."
        elif cat_key not in evaluated_set:
            status_val = "not_evaluated"
            summary = "Structural comparison was not completed for this category."
        elif has_uncertain:
            status_val = "insufficient_evidence"
            summary = "Evidence was insufficient or occluded to verify confidently."
        elif has_preserved or (
            cat_key == "camera_perspective"
            and persp_dict.get("status") in {"consistent", "minor_composition_shift"}
        ):
            status_val = "verified"
            summary = "Consistent under configured visual structural checks."
        else:
            status_val = "insufficient_evidence"
            summary = "Insufficient structured observations to confirm this category."

        categories.append(
            GeometryCategoryFinding(
                category=cat_key,
                label=cat_label,
                status=status_val,
                summary=summary,
            )
        )

    warnings = [
        str(w)[:240]
        for w in (evaluation_data.get("warnings") or [])
        if isinstance(w, str) and w.strip()
    ][:10]
    limitations = [
        str(lim)[:300]
        for lim in (evaluation_data.get("limitations") or [])
        if isinstance(lim, str) and lim.strip()
    ][:10]
    disclaimer_raw = evaluation_data.get("disclaimer")
    disclaimer = (
        str(disclaimer_raw)[:600]
        if isinstance(disclaimer_raw, str) and disclaimer_raw.strip()
        else GEOMETRY_DISCLAIMER
    )

    return ComparisonGeometrySummary(
        acceptance_status=design.geometry_validation_status,
        evaluation_method=evaluation_method or str(evaluation_data.get("evaluation_method") or "not_evaluated"),
        evaluated_at=evaluated_at,
        perspective_status=str(persp_dict["status"]) if isinstance(persp_dict.get("status"), str) else None,
        aspect_ratio_compatible=(
            bool(tech_dict["aspect_ratio_compatible"])
            if isinstance(tech_dict.get("aspect_ratio_compatible"), bool)
            else None
        ),
        orientation_consistent=(
            bool(tech_dict["orientation_consistent"])
            if isinstance(tech_dict.get("orientation_consistent"), bool)
            else None
        ),
        suspected_cropping=(
            bool(tech_dict["suspected_cropping"])
            if isinstance(tech_dict.get("suspected_cropping"), bool)
            else None
        ),
        suspected_stretching=(
            bool(tech_dict["suspected_stretching"])
            if isinstance(tech_dict.get("suspected_stretching"), bool)
            else None
        ),
        categories=categories,
        warnings=warnings,
        limitations=limitations,
        disclaimer=disclaimer,
    )


class DesignRetrievalApiService:
    """Authorized user-facing generated design list, detail, comparison, and signed image URL service."""

    def __init__(
        self,
        *,
        project_repository: ProjectRepository,
        room_repository: RoomRepository,
        workflow_repository: AIWorkflowRepository,
        retrieval_service: GeneratedDesignRetrievalService,
        room_image_storage: RoomImageStorageGateway | None = None,
        room_image_signed_url_ttl_seconds: int = 300,
    ) -> None:
        self._projects = project_repository
        self._rooms = room_repository
        self._wf_repo = workflow_repository
        self._retrieval = retrieval_service
        self._room_image_storage = room_image_storage
        self._source_url_ttl = max(30, min(3600, room_image_signed_url_ttl_seconds))

    async def _require_room_scope(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> None:
        project = await self._projects.get_project_by_id(user_id=user_id, project_id=project_id)
        if project is None:
            raise ProjectNotFoundError()
        room = await self._rooms.get_room_by_id(project_id=project_id, room_id=room_id)
        if room is None:
            raise RoomNotFoundError()

    async def list_designs(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        page: int,
        limit: int,
    ) -> GeneratedDesignListResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        records = await self._wf_repo.list_publishable_designs_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        )
        req_cache: dict[UUID, DesignGenerationRequestRecord | None] = {}
        summaries: list[GeneratedDesignSummaryResponse] = []
        for rec in records:
            if rec.generation_request_id not in req_cache:
                req_cache[rec.generation_request_id] = await self._wf_repo.get_generation_request_for_room_user(
                    user_id=user_id,
                    project_id=project_id,
                    room_id=room_id,
                    generation_id=rec.generation_request_id,
                )
            summaries.append(
                GeneratedDesignSummaryResponse(
                    design_id=rec.id,
                    generation_id=rec.generation_request_id,
                    source_image_version_id=rec.room_image_version_id,
                    interior_style=_extract_style_label(req_cache[rec.generation_request_id]),
                    width=rec.width,
                    height=rec.height,
                    content_type=rec.content_type,
                    geometry_validation_status=rec.geometry_validation_status,
                    availability_status=rec.publication_status,
                    is_saved=rec.is_saved,
                    created_at=rec.created_at,
                )
            )
        total = len(summaries)
        start = (page - 1) * limit
        return GeneratedDesignListResponse(
            items=summaries[start : start + limit],
            pagination=_build_pagination(page=page, limit=limit, total=total),
        )

    async def get_design_detail(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignDetailResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        rec = await self._wf_repo.get_design_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            design_id=design_id,
        )
        if rec is None:
            raise GeneratedDesignNotFoundError()
        gen_req = await self._wf_repo.get_generation_request_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_id=rec.generation_request_id,
        )
        return GeneratedDesignDetailResponse(
            design_id=rec.id,
            generation_id=rec.generation_request_id,
            source_image_version_id=rec.room_image_version_id,
            interior_style=_extract_style_label(gen_req),
            width=rec.width,
            height=rec.height,
            content_type=rec.content_type,
            geometry_validation_status=rec.geometry_validation_status,
            availability_status=rec.publication_status,
            is_saved=rec.is_saved,
            created_at=rec.created_at,
            output_index=rec.output_index,
            size_bytes=rec.size_bytes,
            technical_validation_status=rec.technical_validation_status,
            is_simulated=rec.is_simulated,
        )

    async def get_design_image_url(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignImageUrlResponse:
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        rec = await self._wf_repo.get_design_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            design_id=design_id,
        )
        if rec is None:
            raise GeneratedDesignNotFoundError()
        signed = await self._retrieval.get_signed_preview_url(
            user_id=user_id,
            design_id=rec.id,
            allow_private_review=False,
        )
        return GeneratedDesignImageUrlResponse(
            design_id=signed.design_id,
            signed_url=signed.signed_url,
            content_type=signed.content_type,
            expires_in_seconds=signed.expires_in_seconds,
            availability_status=signed.publication_status,
        )

    async def get_design_comparison(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        design_id: UUID,
    ) -> DesignComparisonResponse:
        """Returns authorized design detail, exact immutable source revision, and safe geometry findings."""
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        rec = await self._wf_repo.get_design_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            design_id=design_id,
        )
        if rec is None:
            raise GeneratedDesignNotFoundError()

        gen_req = await self._wf_repo.get_generation_request_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_id=rec.generation_request_id,
        )
        detail = GeneratedDesignDetailResponse(
            design_id=rec.id,
            generation_id=rec.generation_request_id,
            source_image_version_id=rec.room_image_version_id,
            interior_style=_extract_style_label(gen_req),
            width=rec.width,
            height=rec.height,
            content_type=rec.content_type,
            geometry_validation_status=rec.geometry_validation_status,
            availability_status=rec.publication_status,
            is_saved=rec.is_saved,
            created_at=rec.created_at,
            output_index=rec.output_index,
            size_bytes=rec.size_bytes,
            technical_validation_status=rec.technical_validation_status,
            is_simulated=rec.is_simulated,
        )

        intensity_raw = (
            gen_req.preference_snapshot.get("redesign_intensity")
            if gen_req is not None and isinstance(gen_req.preference_snapshot, dict)
            else None
        )
        redesign_intensity = str(intensity_raw) if isinstance(intensity_raw, str) and intensity_raw.strip() else None

        # Match EXACT immutable source revision (NEVER substitute rooms.original_image_path).
        source_ver = await self._wf_repo.get_room_image_version_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            version_id=rec.room_image_version_id,
        )
        if source_ver is None or source_ver.deleted_at is not None:
            source_summary = ComparisonSourceImageSummary(
                version_id=rec.room_image_version_id,
                version_number=source_ver.version_number if source_ver else None,
                availability="unavailable",
                unavailable_reason="source_deleted",
                width=source_ver.width if source_ver else None,
                height=source_ver.height if source_ver else None,
                content_type=source_ver.content_type if source_ver else None,
                created_at=source_ver.created_at if source_ver else None,
            )
        elif not is_valid_owned_room_image_path(
            source_ver.storage_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            source_summary = ComparisonSourceImageSummary(
                version_id=source_ver.id,
                version_number=source_ver.version_number,
                availability="unavailable",
                unavailable_reason="invalid_source_reference",
                width=source_ver.width,
                height=source_ver.height,
                content_type=source_ver.content_type,
                created_at=source_ver.created_at,
            )
        elif self._room_image_storage is None:
            source_summary = ComparisonSourceImageSummary(
                version_id=source_ver.id,
                version_number=source_ver.version_number,
                availability="unavailable",
                unavailable_reason="storage_unavailable",
                width=source_ver.width,
                height=source_ver.height,
                content_type=source_ver.content_type,
                created_at=source_ver.created_at,
            )
        else:
            try:
                source_url = await self._room_image_storage.create_signed_preview_url(
                    user_id=user_id,
                    project_id=project_id,
                    room_id=room_id,
                    object_path=source_ver.storage_path,
                    expires_in=self._source_url_ttl,
                )
                source_summary = ComparisonSourceImageSummary(
                    version_id=source_ver.id,
                    version_number=source_ver.version_number,
                    availability="available",
                    width=source_ver.width,
                    height=source_ver.height,
                    content_type=source_ver.content_type,
                    created_at=source_ver.created_at,
                    signed_url=source_url,
                    expires_in_seconds=self._source_url_ttl,
                )
            except RoomImageNotFoundError:
                source_summary = ComparisonSourceImageSummary(
                    version_id=source_ver.id,
                    version_number=source_ver.version_number,
                    availability="unavailable",
                    unavailable_reason="storage_object_missing",
                    width=source_ver.width,
                    height=source_ver.height,
                    content_type=source_ver.content_type,
                    created_at=source_ver.created_at,
                )

        eval_record = None
        if rec.authoritative_geometry_evaluation_id is not None:
            eval_record = await self._wf_repo.get_geometry_evaluation_for_design_user(
                user_id=user_id,
                generated_design_id=rec.id,
                evaluation_id=rec.authoritative_geometry_evaluation_id,
            )
        geometry_summary = _build_geometry_summary(
            design=rec,
            evaluation_data=eval_record.evaluation_data if eval_record else None,
            evaluation_method=eval_record.evaluation_method if eval_record else None,
            evaluated_at=eval_record.created_at if eval_record else None,
        )

        return DesignComparisonResponse(
            design=detail,
            redesign_intensity=redesign_intensity,
            source_image=source_summary,
            geometry=geometry_summary,
        )

    async def get_design_source_image_url(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        design_id: UUID,
    ) -> DesignSourceImageUrlResponse:
        """Issues a short-TTL signed URL strictly for the design's exact source_image_version_id."""
        await self._require_room_scope(user_id=user_id, project_id=project_id, room_id=room_id)
        rec = await self._wf_repo.get_design_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            design_id=design_id,
        )
        if rec is None:
            raise GeneratedDesignNotFoundError()

        source_ver = await self._wf_repo.get_room_image_version_for_room_user(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            version_id=rec.room_image_version_id,
        )
        if source_ver is None or source_ver.deleted_at is not None:
            raise RoomImageNotFoundError(
                message="The historical source photograph for this design is no longer available."
            )
        if not is_valid_owned_room_image_path(
            source_ver.storage_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            raise RoomImageNotFoundError()
        if self._room_image_storage is None:
            raise RoomImageNotFoundError()

        self._room_image_storage.ensure_configured()
        signed_url = await self._room_image_storage.create_signed_preview_url(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            object_path=source_ver.storage_path,
            expires_in=self._source_url_ttl,
        )
        return DesignSourceImageUrlResponse(
            design_id=rec.id,
            source_image_version_id=source_ver.id,
            signed_url=signed_url,
            content_type=source_ver.content_type,
            expires_in_seconds=self._source_url_ttl,
        )


class GenerationWorkflowOrchestrator:
    """Executes the 16-step background AI generation workflow under strict lease fencing."""

    def __init__(
        self,
        *,
        settings: Settings,
        workflow_repository: AIWorkflowRepository,
        persistence_repository: AIPersistenceRepository,
        persistence_service: DesignPersistenceService,
        image_source: RoomImageByteSource,
        provider_registry: AIProviderRegistry,
        room_analysis_service: RoomAnalysisService | None = None,
        prompt_service: InteriorPromptService | None = None,
        image_generation_service: ImageGenerationService | None = None,
        geometry_service: GeometryPreservationService | None = None,
    ) -> None:
        self._settings = settings
        self._wf_repo = workflow_repository
        self._persistence_repo = persistence_repository
        self._persistence = persistence_service
        self._image_source = image_source
        self._registry = provider_registry
        self._room_analysis = room_analysis_service or RoomAnalysisService(
            settings=settings,
            provider_registry=provider_registry,
            image_source=image_source,
        )
        self._prompt_service = prompt_service or InteriorPromptService(settings=settings)
        self._image_gen = image_generation_service or ImageGenerationService(
            settings=settings,
            provider_registry=provider_registry,
            image_source=image_source,
        )
        self._geometry = geometry_service or GeometryPreservationService(settings=settings)

    async def _advance(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        generation_id: UUID,
        stage: WorkflowStage,
        compatible_analysis_id: UUID | None = None,
    ) -> None:
        outcome, cancel_requested = await self._wf_repo.advance_workflow_stage(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage=stage,
            progress=STAGE_ESTIMATED_PROGRESS[stage],
            extend_lease_seconds=self._settings.job_lease_ttl_seconds,
            compatible_analysis_id=compatible_analysis_id,
        )
        if outcome == "stale_lease":
            raise PermanentTaskError(
                code="stale_worker_lease",
                message="Worker lease ownership expired or was reassigned.",
            )
        if cancel_requested:
            raise TaskCancelledError()

    async def _fail_workflow(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        generation_id: UUID,
        stage: WorkflowStage,
        error_code: str,
        outcome_uncertain: bool = False,
        design_availability: DesignAvailability = "unavailable",
        user_id: UUID | None = None,
    ) -> None:
        safe_msg = get_user_safe_error_message(error_code)
        if user_id is not None:
            try:
                vars_list = await self._wf_repo.list_variations_for_generation_admin(
                    user_id=user_id,
                    generation_id=generation_id,
                )
                for var in vars_list:
                    if var.execution_status in {"queued", "running"}:
                        await self._wf_repo.update_variation_state(
                            job_id=job_id,
                            lease_token=lease_token,
                            variation_id=var.id,
                            execution_status="failed",
                            current_stage=stage,
                            design_availability=design_availability,
                            outcome_uncertain=outcome_uncertain,
                            error_code=error_code,
                            user_safe_error_message=safe_msg,
                        )
            except Exception:
                pass
        await self._wf_repo.finalize_workflow(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            current_stage=stage,
            design_availability=design_availability,
            available_design_ids=[],
            outcome_uncertain=outcome_uncertain,
            normalized_error_code=error_code,
            user_safe_error_message=safe_msg,
        )

    async def execute_workflow(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        user_id: UUID,
        generation_id: UUID,
        attempt_count: int,
    ) -> dict[str, Any]:
        """Runs all orchestration stages cleanly; raises TaskCancelledError or PermanentTaskError on abort."""
        verify_generation_runtime_enabled(self._settings)

        # Stage 1: Load immutable generation request & validate source/project eligibility
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="validating_source",
        )
        gen_req = await self._wf_repo.get_generation_request_admin(
            user_id=user_id,
            generation_id=generation_id,
        )
        if gen_req is None:
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="validating_source",
                error_code="GENERATION_NOT_ALLOWED",
                user_id=user_id,
            )
            raise PermanentTaskError(code="GENERATION_NOT_ALLOWED")

        project = await self._wf_repo.get_project_admin(user_id=user_id, project_id=gen_req.project_id)
        room = await self._wf_repo.get_room_admin(project_id=gen_req.project_id, room_id=gen_req.room_id)
        source_version = await self._wf_repo.get_room_image_version_admin(
            user_id=user_id,
            version_id=gen_req.room_image_version_id,
        )
        if (
            project is None
            or project.status == "archived"
            or room is None
            or source_version is None
            or source_version.deleted_at is not None
        ):
            code = "SOURCE_IMAGE_CHANGED" if (source_version is None or source_version.deleted_at is not None) else "GENERATION_NOT_ALLOWED"
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="validating_source",
                error_code=code,
                user_id=user_id,
            )
            raise PermanentTaskError(code=code)

        # Read authorized source photograph bytes bound to immutable version path
        try:
            source_bytes = await self._image_source.read_room_image_bytes(
                user_id=user_id,
                project_id=project.id,
                room_id=room.id,
                object_path=source_version.storage_path,
            )
        except Exception as exc:
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="validating_source",
                error_code="SOURCE_IMAGE_CHANGED",
                user_id=user_id,
            )
            raise PermanentTaskError(code="SOURCE_IMAGE_CHANGED") from exc

        actual_source_sha = hashlib.sha256(source_bytes).hexdigest()
        if source_version.content_sha256 and actual_source_sha != source_version.content_sha256.lower():
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="validating_source",
                error_code="SOURCE_IMAGE_CHANGED",
                user_id=user_id,
            )
            raise PermanentTaskError(code="SOURCE_IMAGE_CHANGED")

        # Bind room copy to immutable source version path so replacement cannot substitute mid-run
        pinned_room = room.model_copy(update={"original_image_path": source_version.storage_path})
        is_simulated = bool(gen_req.is_simulated and not self._settings.is_production)
        enforce_ceiling = not is_simulated

        # Stage 2: Resolve compatible room analysis (reuse before paying for new vision call)
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="analyzing_room",
        )
        existing_analyses = await self._wf_repo.list_room_analyses_for_version_admin(
            user_id=user_id,
            room_image_version_id=source_version.id,
        )
        compatible_record = next(
            (
                rec
                for rec in existing_analyses
                if is_compatible_room_analysis(
                    rec,
                    room_image_version_id=source_version.id,
                    expected_source_sha256=actual_source_sha,
                    vision_provider=self._settings.ai_vision_provider,
                    vision_model=self._settings.ai_vision_model,
                )
            ),
            None,
        )

        analysis_record_id: UUID
        if compatible_record is not None:
            room_analysis_result = _rehydrate_room_analysis_result(compatible_record)
            analysis_record_id = compatible_record.id
        else:
            vision_op_id = uuid4()
            vision_provider = self._settings.ai_vision_provider or gen_req.provider
            vision_model = self._settings.ai_vision_model or gen_req.model
            vision_cost = Decimal(str(self._settings.ai_analysis_estimated_cost_usd))

            reserve_res = await self._wf_repo.reserve_provider_operation(
                user_id=user_id,
                generation_request_id=gen_req.id,
                operation_id=vision_op_id,
                attempt_number=attempt_count,
                operation_type="room_analysis",
                provider=vision_provider,
                model=vision_model,
                authorized_max_cost_usd=vision_cost,
                enforce_ceiling=enforce_ceiling,
                is_simulated=is_simulated,
            )
            if reserve_res.get("outcome") == "budget_exceeded":
                await self._fail_workflow(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="analyzing_room",
                    error_code="AI_BUDGET_EXCEEDED",
                    user_id=user_id,
                )
                raise PermanentTaskError(code="AI_BUDGET_EXCEEDED")
            if reserve_res.get("outcome") == "duplicate_blocked":
                await self._fail_workflow(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="analyzing_room",
                    error_code="AI_OUTCOME_UNKNOWN",
                    outcome_uncertain=True,
                    user_id=user_id,
                )
                raise PermanentTaskError(code="AI_OUTCOME_UNKNOWN")

            await self._wf_repo.mark_provider_operation_submitted(
                operation_id=vision_op_id,
                attempt_number=attempt_count,
            )
            try:
                room_analysis_result = await self._room_analysis.analyze_room(
                    RoomAnalysisContext(
                        request_id=str(vision_op_id),
                        user_id=user_id,
                        project=project,
                        room=pinned_room,
                        has_verified_ai_consent=True,
                        consent_policy_version=self._settings.ai_consent_policy_version,
                        expected_source_sha256=actual_source_sha,
                    )
                )
            except (AIOutcomeUnknownError, AIRequestTimeoutError) as exc:
                await self._wf_repo.finalize_provider_operation(
                    operation_id=vision_op_id,
                    attempt_number=attempt_count,
                    submission_state="outcome_uncertain",
                    error_code="AI_OUTCOME_UNKNOWN",
                    release_ceiling_on_cancel_or_fail=False,
                )
                await self._persistence.persist_failed_room_analysis_telemetry(
                    user_id=user_id,
                    room_id=room.id,
                    room_image_version_id=source_version.id,
                    provider=vision_provider,
                    model=vision_model,
                    schema_version="1.0.0",
                    instruction_version="1.0.0",
                    image_suitability="unknown",
                    analysis_status="failed",
                    failure_code="AI_OUTCOME_UNKNOWN",
                    processing_duration_ms=0,
                    operation_id=vision_op_id,
                    attempt_number=attempt_count,
                    operation_status="uncertain",
                    estimated_cost=vision_cost,
                    is_simulated=is_simulated,
                )
                await self._fail_workflow(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="analyzing_room",
                    error_code="AI_OUTCOME_UNKNOWN",
                    outcome_uncertain=True,
                    user_id=user_id,
                )
                raise PermanentTaskError(code="AI_OUTCOME_UNKNOWN") from exc
            except Exception as exc:
                await self._wf_repo.finalize_provider_operation(
                    operation_id=vision_op_id,
                    attempt_number=attempt_count,
                    submission_state="failed_definitive",
                    error_code="AI_PROVIDER_UNAVAILABLE",
                    release_ceiling_on_cancel_or_fail=True,
                )
                await self._fail_workflow(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="analyzing_room",
                    error_code="AI_PROVIDER_UNAVAILABLE",
                    user_id=user_id,
                )
                raise PermanentTaskError(code="AI_PROVIDER_UNAVAILABLE") from exc

            saved_analysis, _ = await self._persistence.persist_room_analysis_result(
                user_id=user_id,
                room_id=room.id,
                room_image_version_id=source_version.id,
                result=room_analysis_result,
                operation_id=vision_op_id,
                attempt_number=attempt_count,
            )
            analysis_record_id = saved_analysis.id
            await self._wf_repo.finalize_provider_operation(
                operation_id=vision_op_id,
                attempt_number=attempt_count,
                submission_state="succeeded",
                provider_request_id=room_analysis_result.usage.provider_request_id,
                estimated_cost_usd=room_analysis_result.usage.estimated_cost_usd or vision_cost,
            )

        if room_analysis_result.analysis.image_quality.suitability == "unsuitable":
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="analyzing_room",
                error_code="ROOM_ANALYSIS_UNSUITABLE",
                user_id=user_id,
            )
            raise PermanentTaskError(code="ROOM_ANALYSIS_UNSUITABLE")

        # Delegate multi-variation (or variation-tracked) requests to sequential variation loop.
        variation_records = await self._wf_repo.list_variations_for_generation_admin(
            user_id=user_id,
            generation_id=generation_id,
        )
        if variation_records:
            return await self._execute_variations_sequentially(
                job_id=job_id,
                lease_token=lease_token,
                user_id=user_id,
                project=project,
                pinned_room=pinned_room,
                source_version=source_version,
                source_bytes=source_bytes,
                actual_source_sha=actual_source_sha,
                gen_req=gen_req,
                room_analysis_result=room_analysis_result,
                analysis_record_id=analysis_record_id,
                variations=variation_records,
                attempt_count=attempt_count,
                is_simulated=is_simulated,
                enforce_ceiling=enforce_ceiling,
            )

        # Stage 3: Deterministic prompt construction (legacy single-row fallback; zero LLM calls!)
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="constructing_prompt",
            compatible_analysis_id=analysis_record_id,
        )
        prefs_snap = gen_req.preference_snapshot
        design_prefs = DesignPreferences(
            room_type=room.room_type,
            interior_style_id=gen_req.interior_style_id,
            interior_style_slug=prefs_snap.get("interior_style_slug"),
            color_palette=prefs_snap.get("color_palette"),
            budget_min=(Decimal(str(prefs_snap["budget_min"])) if prefs_snap.get("budget_min") is not None else None),
            budget_max=(Decimal(str(prefs_snap["budget_max"])) if prefs_snap.get("budget_max") is not None else None),
            currency=prefs_snap.get("currency") or room.currency,
            redesign_intensity=prefs_snap.get("redesign_intensity") or "balanced_makeover",
            items_to_preserve=list(prefs_snap.get("items_to_preserve") or ()),
            items_to_replace=list(prefs_snap.get("items_to_replace") or ()),
            design_notes=prefs_snap.get("design_notes"),
        )
        try:
            prompt_pkg = self._prompt_service.build_prompt_package(
                room_analysis=room_analysis_result,
                preferences=design_prefs,
                target_provider=gen_req.provider,
                target_model=gen_req.model,
                options=PromptGenerationOptions(output_count=1, output_format="image/jpeg"),
                expected_source_sha256=actual_source_sha,
                fail_on_blocking_conflict=True,
            )
        except Exception as exc:
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="constructing_prompt",
                error_code="DESIGN_PREFERENCE_CONFLICT",
            )
            raise PermanentTaskError(code="DESIGN_PREFERENCE_CONFLICT") from exc

        # Re-check project/source eligibility right before billable image generation!
        refreshed_proj = await self._wf_repo.get_project_admin(user_id=user_id, project_id=project.id)
        refreshed_ver = await self._wf_repo.get_room_image_version_admin(
            user_id=user_id,
            version_id=source_version.id,
        )
        if (
            refreshed_proj is None
            or refreshed_proj.status == "archived"
            or refreshed_ver is None
            or refreshed_ver.deleted_at is not None
        ):
            code = "SOURCE_IMAGE_CHANGED" if (refreshed_ver is None or refreshed_ver.deleted_at is not None) else "GENERATION_NOT_ALLOWED"
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="generating_image",
                error_code=code,
            )
            raise PermanentTaskError(code=code)

        # Stage 4: Durable billable image generation reservation + execution
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="generating_image",
        )
        gen_op_id = uuid4()
        gen_cost = Decimal(str(self._settings.ai_generation_estimated_cost_usd))
        gen_reserve = await self._wf_repo.reserve_provider_operation(
            user_id=user_id,
            generation_request_id=gen_req.id,
            operation_id=gen_op_id,
            attempt_number=attempt_count,
            operation_type="image_generation",
            provider=gen_req.provider,
            model=gen_req.model,
            authorized_max_cost_usd=gen_cost,
            enforce_ceiling=enforce_ceiling,
            is_simulated=is_simulated,
        )
        if gen_reserve.get("outcome") == "budget_exceeded":
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="generating_image",
                error_code="AI_BUDGET_EXCEEDED",
            )
            raise PermanentTaskError(code="AI_BUDGET_EXCEEDED")
        if gen_reserve.get("outcome") == "duplicate_blocked":
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="generating_image",
                error_code="AI_OUTCOME_UNKNOWN",
                outcome_uncertain=True,
            )
            raise PermanentTaskError(code="AI_OUTCOME_UNKNOWN")

        await self._wf_repo.mark_provider_operation_submitted(
            operation_id=gen_op_id,
            attempt_number=attempt_count,
        )
        pipeline_req = GenerationPipelineRequest(
            request_id=str(gen_op_id),
            idempotency_key=gen_req.idempotency_key,
            user_id=user_id,
            project=refreshed_proj,
            room=pinned_room,
            has_verified_ai_consent=True,
            consent_policy_version=self._settings.ai_consent_policy_version,
            expected_source_sha256=actual_source_sha,
            room_analysis=room_analysis_result,
            prompt_package=prompt_pkg,
            spending_authorization=GenerationSpendingAuthorization(
                authorized=True,
                authorized_by="durable_workflow_ceiling" if enforce_ceiling else "offline_simulated_test",
                authorization_reference=str(gen_op_id),
                max_outputs_authorized=1,
                max_estimated_cost_usd=max(gen_cost, Decimal("0.01")),
            ),
            expected_estimated_cost_usd=gen_cost,
        )
        try:
            gen_result = await self._image_gen.generate_design(pipeline_req)
        except TaskCancelledError:
            await self._wf_repo.finalize_provider_operation(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                submission_state="cancelled_before_submit",
                error_code="GENERATION_CANCELLED",
                release_ceiling_on_cancel_or_fail=True,
            )
            raise
        except (AIOutcomeUnknownError, AIRequestTimeoutError) as exc:
            await self._wf_repo.finalize_provider_operation(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                submission_state="outcome_uncertain",
                error_code="AI_OUTCOME_UNKNOWN",
                release_ceiling_on_cancel_or_fail=False,
            )
            await self._persistence.persist_uncertain_or_failed_generation_usage(
                generation_request=gen_req,
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                operation_status="uncertain",
                processing_duration_ms=0,
                estimated_cost=gen_cost,
                error_code="AI_OUTCOME_UNKNOWN",
            )
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="generating_image",
                error_code="AI_OUTCOME_UNKNOWN",
                outcome_uncertain=True,
            )
            raise PermanentTaskError(code="AI_OUTCOME_UNKNOWN") from exc
        except (AIInvalidResponseError, AIContentRejectedError, AIInvalidInputError) as exc:
            await self._wf_repo.finalize_provider_operation(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                submission_state="failed_definitive",
                error_code="IMAGE_VALIDATION_FAILED",
                release_ceiling_on_cancel_or_fail=False,
            )
            await self._persistence.persist_uncertain_or_failed_generation_usage(
                generation_request=gen_req,
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                operation_status="failed",
                processing_duration_ms=0,
                estimated_cost=gen_cost,
                error_code="IMAGE_VALIDATION_FAILED",
            )
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="validating_image",
                error_code="IMAGE_VALIDATION_FAILED",
            )
            raise PermanentTaskError(code="IMAGE_VALIDATION_FAILED") from exc
        except (AIProviderUnavailableError, AIRateLimitedError, AIConfigurationInvalidError, AIError) as exc:
            await self._wf_repo.finalize_provider_operation(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                submission_state="failed_definitive",
                error_code="AI_PROVIDER_UNAVAILABLE",
                release_ceiling_on_cancel_or_fail=True,
            )
            await self._persistence.persist_uncertain_or_failed_generation_usage(
                generation_request=gen_req,
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                operation_status="failed",
                processing_duration_ms=0,
                estimated_cost=gen_cost,
                error_code="AI_PROVIDER_UNAVAILABLE",
            )
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="generating_image",
                error_code="AI_PROVIDER_UNAVAILABLE",
            )
            raise PermanentTaskError(code="AI_PROVIDER_UNAVAILABLE") from exc

        await self._wf_repo.finalize_provider_operation(
            operation_id=gen_op_id,
            attempt_number=attempt_count,
            submission_state="succeeded",
            provider_request_id=gen_result.provenance.provider_request_id,
            estimated_cost_usd=gen_result.usage.estimated_cost_usd or gen_cost,
        )

        # Stage 5: Technical image validation milestone (already validated by ImageGenerationService)
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="validating_image",
        )
        primary_output = gen_result.outputs[0]

        # Stage 6: Geometry consistency evaluation (zero extra paid calls by default)
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="evaluating_geometry",
        )
        geom_result = await self._geometry.validate_geometry(
            GeometryComparisonRequest(
                request_id=str(uuid4()),
                user_id=user_id,
                project=refreshed_proj,
                room=pinned_room,
                has_verified_ai_consent=True,
                source_image_identity=actual_source_sha,
                generated_output_identity=primary_output.sha256,
                original_room_analysis=room_analysis_result,
                generation_prompt_package=prompt_pkg,
                generated_output_item=primary_output,
                generated_width=primary_output.width,
                generated_height=primary_output.height,
                allow_multimodal_comparison=False,
            ),
            original_raw_bytes=source_bytes,
        )

        pub_status = resolve_publication_status_for_design(
            technical_status=primary_output.quality.technical_status,
            geometry_status=geom_result.acceptance_status,
        )

        # Stage 7: Persist design atomically (reserve -> private upload -> finalize -> geometry sync)
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="persisting_design",
        )
        persist_input = output_item_to_persistence_input(
            primary_output,
            is_simulated=gen_result.provenance.is_simulated,
            target_publication_status=pub_status,
        )
        try:
            _, saved_designs, _ = await self._persistence.persist_generation_outputs_and_usage(
                generation_request=gen_req,
                outputs=[persist_input],
                usage=gen_result.usage,
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                provider_request_id=gen_result.provenance.provider_request_id,
            )
            persisted_design = saved_designs[0]
            _, synced_design, _ = await self._persistence.persist_geometry_evaluation_result(
                user_id=user_id,
                generated_design_id=persisted_design.id,
                evaluation_result=geom_result,
                operation_id=None,
            )
        except Exception as exc:
            await self._fail_workflow(
                job_id=job_id,
                lease_token=lease_token,
                generation_id=generation_id,
                stage="persisting_design",
                error_code="DESIGN_PERSISTENCE_FAILED",
            )
            raise PermanentTaskError(code="DESIGN_PERSISTENCE_FAILED") from exc

        # Stage 8: Finalize workflow availability accurately
        await self._advance(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            stage="finalizing",
        )
        if synced_design.publication_status == "rejected":
            availability: DesignAvailability = "rejected"
            final_err = "GEOMETRY_REJECTED"
            final_msg = get_user_safe_error_message(final_err)
        elif synced_design.publication_status == "private_review":
            availability = "review_required"
            final_err = None
            final_msg = None
        elif synced_design.publication_status == "available":
            availability = "available"
            final_err = None
            final_msg = None
        else:
            availability = "unavailable"
            final_err = "DESIGN_PERSISTENCE_FAILED"
            final_msg = get_user_safe_error_message(final_err)

        fin_outcome = await self._wf_repo.finalize_workflow(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            current_stage="completed",
            design_availability=availability,
            available_design_ids=[synced_design.id] if availability == "available" else [],
            outcome_uncertain=False,
            normalized_error_code=final_err,
            user_safe_error_message=final_msg,
        )
        if fin_outcome == "stale_lease":
            raise PermanentTaskError(code="stale_worker_lease")

        return {
            "generation_id": str(generation_id),
            "design_id": str(synced_design.id),
            "design_availability": availability,
            "geometry_validation_status": synced_design.geometry_validation_status,
        }

    async def _update_var(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        variation_id: UUID,
        execution_status: Literal["queued", "running", "succeeded", "failed", "cancelled"],
        current_stage: WorkflowStage,
        progress: int | None = None,
        geometry_validation_status: str | None = None,
        design_availability: DesignAvailability | None = None,
        design_id: UUID | None = None,
        provider_operation_id: UUID | None = None,
        prompt_fingerprint: str | None = None,
        design_plan_snapshot: dict[str, Any] | None = None,
        outcome_uncertain: bool | None = None,
        error_code: str | None = None,
        user_safe_error_message: str | None = None,
    ) -> bool:
        outcome, cancel_req = await self._wf_repo.update_variation_state(
            job_id=job_id,
            lease_token=lease_token,
            variation_id=variation_id,
            execution_status=execution_status,
            current_stage=current_stage,
            progress=progress,
            geometry_validation_status=geometry_validation_status,
            design_availability=design_availability,
            design_id=design_id,
            provider_operation_id=provider_operation_id,
            prompt_fingerprint=prompt_fingerprint,
            design_plan_snapshot=design_plan_snapshot,
            outcome_uncertain=outcome_uncertain,
            error_code=error_code,
            user_safe_error_message=user_safe_error_message,
        )
        if outcome == "stale_lease":
            raise PermanentTaskError(
                code="stale_worker_lease",
                message="Worker lease ownership expired or was reassigned.",
            )
        return cancel_req

    async def _execute_variations_sequentially(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        user_id: UUID,
        project: Any,
        pinned_room: Any,
        source_version: Any,
        source_bytes: bytes,
        actual_source_sha: str,
        gen_req: DesignGenerationRequestRecord,
        room_analysis_result: RoomAnalysisResult,
        analysis_record_id: UUID,
        variations: list[DesignGenerationVariationRecord],
        attempt_count: int,
        is_simulated: bool,
        enforce_ceiling: bool,
    ) -> dict[str, Any]:
        """Executes N variations sequentially with shared analysis, independent validation & partial success."""
        generation_id = gen_req.id
        total_vars = max(1, len(variations))
        apply_same_style = gen_req.variation_mode == "same_style"
        gen_cost = Decimal(str(self._settings.ai_generation_estimated_cost_usd))

        # Keep durable checkpoint state across already-finished sibling variations on recovery.
        available_ids: list[UUID] = []
        any_review_required = False
        any_rejected = False
        any_uncertain = False
        failed_count = 0
        cancelled_count = 0
        first_error_code: str | None = None
        stop_for_budget = False
        stop_for_cancel = False

        for var in variations:
            # Skip terminal or uncertain records so worker recovery never repeats billable ops.
            if var.execution_status in {"succeeded", "failed", "cancelled"} or var.outcome_uncertain:
                if var.design_availability == "available" and var.design_id is not None:
                    available_ids.append(var.design_id)
                elif var.design_availability == "review_required":
                    any_review_required = True
                elif var.design_availability == "rejected":
                    any_rejected = True
                if var.outcome_uncertain:
                    any_uncertain = True
                if var.execution_status == "failed":
                    failed_count += 1
                    first_error_code = first_error_code or var.error_code
                if var.execution_status == "cancelled":
                    cancelled_count += 1
                continue

            if stop_for_cancel:
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="cancelled",
                    current_stage="completed",
                    progress=100,
                    design_availability="none",
                    error_code="GENERATION_CANCELLED",
                    user_safe_error_message=get_user_safe_error_message("GENERATION_CANCELLED"),
                )
                cancelled_count += 1
                continue

            if stop_for_budget:
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    progress=0,
                    design_availability="unavailable",
                    error_code="AI_BUDGET_EXCEEDED",
                    user_safe_error_message=get_user_safe_error_message("AI_BUDGET_EXCEEDED"),
                )
                failed_count += 1
                first_error_code = first_error_code or "AI_BUDGET_EXCEEDED"
                continue

            # Progress band allocated evenly inside [25..95] across variations.
            band_start = 25 + int((var.variation_index / total_vars) * 70)
            band_span = max(1, int(70 / total_vars))
            def _stage_pct(frac: float) -> int:
                return min(95, band_start + int(band_span * frac))

            # Check cooperative cancellation before starting variation prompt & billable call.
            try:
                await self._advance(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="constructing_prompt",
                    compatible_analysis_id=analysis_record_id,
                )
            except TaskCancelledError:
                stop_for_cancel = True
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="cancelled",
                    current_stage="completed",
                    progress=100,
                    design_availability="none",
                    error_code="GENERATION_CANCELLED",
                    user_safe_error_message=get_user_safe_error_message("GENERATION_CANCELLED"),
                )
                cancelled_count += 1
                continue

            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="running",
                current_stage="constructing_prompt",
                progress=_stage_pct(0.1),
            )

            # Build per-variation prompt package deterministically (zero LLM calls).
            var_prefs_snap = var.preference_snapshot if isinstance(var.preference_snapshot, dict) else {}
            var_prefs = DesignPreferences(
                room_type=pinned_room.room_type,
                interior_style_id=var.interior_style_id,
                interior_style_slug=var_prefs_snap.get("interior_style_slug"),
                color_palette=var_prefs_snap.get("color_palette"),
                budget_min=(
                    Decimal(str(var_prefs_snap["budget_min"]))
                    if var_prefs_snap.get("budget_min") is not None
                    else None
                ),
                budget_max=(
                    Decimal(str(var_prefs_snap["budget_max"]))
                    if var_prefs_snap.get("budget_max") is not None
                    else None
                ),
                currency=var_prefs_snap.get("currency") or pinned_room.currency,
                redesign_intensity=var_prefs_snap.get("redesign_intensity") or "balanced_makeover",
                items_to_preserve=list(var_prefs_snap.get("items_to_preserve") or ()),
                items_to_replace=list(var_prefs_snap.get("items_to_replace") or ()),
                design_notes=var_prefs_snap.get("design_notes"),
            )
            try:
                prompt_pkg, _ = self._prompt_service.build_variation_prompt_package(
                    room_analysis=room_analysis_result,
                    preferences=var_prefs,
                    variation_index=var.variation_index,
                    apply_same_style_directive=apply_same_style,
                    target_provider=gen_req.provider,
                    target_model=gen_req.model,
                    expected_source_sha256=actual_source_sha,
                    fail_on_blocking_conflict=True,
                )
            except Exception:
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="constructing_prompt",
                    design_availability="unavailable",
                    error_code="DESIGN_PREFERENCE_CONFLICT",
                    user_safe_error_message=get_user_safe_error_message("DESIGN_PREFERENCE_CONFLICT"),
                )
                failed_count += 1
                first_error_code = first_error_code or "DESIGN_PREFERENCE_CONFLICT"
                continue

            # Re-verify project & source revision right before billable image generation.
            refreshed_proj = await self._wf_repo.get_project_admin(user_id=user_id, project_id=project.id)
            refreshed_ver = await self._wf_repo.get_room_image_version_admin(
                user_id=user_id,
                version_id=source_version.id,
            )
            if (
                refreshed_proj is None
                or refreshed_proj.status == "archived"
                or refreshed_ver is None
                or refreshed_ver.deleted_at is not None
            ):
                code = (
                    "SOURCE_IMAGE_CHANGED"
                    if (refreshed_ver is None or refreshed_ver.deleted_at is not None)
                    else "GENERATION_NOT_ALLOWED"
                )
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    design_availability="unavailable",
                    error_code=code,
                    user_safe_error_message=get_user_safe_error_message(code),
                )
                failed_count += 1
                first_error_code = first_error_code or code
                continue

            # Advance group stage & check cancellation right before reserving billable operation.
            try:
                await self._advance(
                    job_id=job_id,
                    lease_token=lease_token,
                    generation_id=generation_id,
                    stage="generating_image",
                )
            except TaskCancelledError:
                stop_for_cancel = True
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="cancelled",
                    current_stage="completed",
                    progress=100,
                    design_availability="none",
                    error_code="GENERATION_CANCELLED",
                    user_safe_error_message=get_user_safe_error_message("GENERATION_CANCELLED"),
                )
                cancelled_count += 1
                continue

            gen_op_id = uuid4()
            reserve_res = await self._wf_repo.reserve_variation_provider_operation(
                user_id=user_id,
                generation_request_id=gen_req.id,
                variation_id=var.id,
                variation_index=var.variation_index,
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                operation_type="image_generation",
                provider=gen_req.provider,
                model=gen_req.model,
                authorized_max_cost_usd=gen_cost,
                enforce_ceiling=enforce_ceiling,
                is_simulated=is_simulated,
            )
            reserve_outcome = str(reserve_res.get("outcome") or "")
            if reserve_outcome == "budget_exceeded":
                stop_for_budget = True
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    design_availability="unavailable",
                    error_code="AI_BUDGET_EXCEEDED",
                    user_safe_error_message=get_user_safe_error_message("AI_BUDGET_EXCEEDED"),
                )
                failed_count += 1
                first_error_code = first_error_code or "AI_BUDGET_EXCEEDED"
                continue
            if reserve_outcome == "duplicate_blocked":
                any_uncertain = True
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    design_availability="unavailable",
                    outcome_uncertain=True,
                    error_code="AI_OUTCOME_UNKNOWN",
                    user_safe_error_message=get_user_safe_error_message("AI_OUTCOME_UNKNOWN"),
                )
                failed_count += 1
                first_error_code = first_error_code or "AI_OUTCOME_UNKNOWN"
                continue

            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="running",
                current_stage="generating_image",
                progress=_stage_pct(0.35),
                provider_operation_id=gen_op_id,
                prompt_fingerprint=prompt_pkg.provenance.reproducibility_sha256,
            )
            await self._wf_repo.mark_provider_operation_submitted(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
            )

            pipeline_req = GenerationPipelineRequest(
                request_id=str(gen_op_id),
                idempotency_key=f"{gen_req.idempotency_key or gen_req.id}:v{var.variation_index}",
                user_id=user_id,
                project=refreshed_proj,
                room=pinned_room,
                has_verified_ai_consent=True,
                consent_policy_version=self._settings.ai_consent_policy_version,
                expected_source_sha256=actual_source_sha,
                room_analysis=room_analysis_result,
                prompt_package=prompt_pkg,
                spending_authorization=GenerationSpendingAuthorization(
                    authorized=True,
                    authorized_by="durable_workflow_ceiling" if enforce_ceiling else "offline_simulated_test",
                    authorization_reference=str(gen_op_id),
                    max_outputs_authorized=1,
                    max_estimated_cost_usd=max(gen_cost, Decimal("0.01")),
                ),
                expected_estimated_cost_usd=gen_cost,
            )
            try:
                gen_result = await self._image_gen.generate_design(pipeline_req)
            except TaskCancelledError:
                await self._wf_repo.finalize_provider_operation(
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    submission_state="cancelled_before_submit",
                    error_code="GENERATION_CANCELLED",
                    release_ceiling_on_cancel_or_fail=True,
                )
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="cancelled",
                    current_stage="completed",
                    progress=100,
                    design_availability="none",
                    error_code="GENERATION_CANCELLED",
                    user_safe_error_message=get_user_safe_error_message("GENERATION_CANCELLED"),
                )
                cancelled_count += 1
                stop_for_cancel = True
                continue
            except (AIOutcomeUnknownError, AIRequestTimeoutError):
                await self._wf_repo.finalize_provider_operation(
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    submission_state="outcome_uncertain",
                    error_code="AI_OUTCOME_UNKNOWN",
                    release_ceiling_on_cancel_or_fail=False,
                )
                await self._persistence.persist_uncertain_or_failed_generation_usage(
                    generation_request=gen_req,
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    operation_status="uncertain",
                    processing_duration_ms=0,
                    estimated_cost=gen_cost,
                    error_code="AI_OUTCOME_UNKNOWN",
                )
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    design_availability="unavailable",
                    outcome_uncertain=True,
                    error_code="AI_OUTCOME_UNKNOWN",
                    user_safe_error_message=get_user_safe_error_message("AI_OUTCOME_UNKNOWN"),
                )
                any_uncertain = True
                failed_count += 1
                first_error_code = first_error_code or "AI_OUTCOME_UNKNOWN"
                continue
            except (AIInvalidResponseError, AIContentRejectedError, AIInvalidInputError):
                await self._wf_repo.finalize_provider_operation(
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    submission_state="failed_definitive",
                    error_code="IMAGE_VALIDATION_FAILED",
                    release_ceiling_on_cancel_or_fail=False,
                )
                await self._persistence.persist_uncertain_or_failed_generation_usage(
                    generation_request=gen_req,
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    operation_status="failed",
                    processing_duration_ms=0,
                    estimated_cost=gen_cost,
                    error_code="IMAGE_VALIDATION_FAILED",
                )
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="validating_image",
                    design_availability="unavailable",
                    error_code="IMAGE_VALIDATION_FAILED",
                    user_safe_error_message=get_user_safe_error_message("IMAGE_VALIDATION_FAILED"),
                )
                failed_count += 1
                first_error_code = first_error_code or "IMAGE_VALIDATION_FAILED"
                continue
            except (AIProviderUnavailableError, AIRateLimitedError, AIConfigurationInvalidError, AIError):
                await self._wf_repo.finalize_provider_operation(
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    submission_state="failed_definitive",
                    error_code="AI_PROVIDER_UNAVAILABLE",
                    release_ceiling_on_cancel_or_fail=True,
                )
                await self._persistence.persist_uncertain_or_failed_generation_usage(
                    generation_request=gen_req,
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    operation_status="failed",
                    processing_duration_ms=0,
                    estimated_cost=gen_cost,
                    error_code="AI_PROVIDER_UNAVAILABLE",
                )
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="generating_image",
                    design_availability="unavailable",
                    error_code="AI_PROVIDER_UNAVAILABLE",
                    user_safe_error_message=get_user_safe_error_message("AI_PROVIDER_UNAVAILABLE"),
                )
                failed_count += 1
                first_error_code = first_error_code or "AI_PROVIDER_UNAVAILABLE"
                continue

            await self._wf_repo.finalize_provider_operation(
                operation_id=gen_op_id,
                attempt_number=attempt_count,
                submission_state="succeeded",
                provider_request_id=gen_result.provenance.provider_request_id,
                estimated_cost_usd=gen_result.usage.estimated_cost_usd or gen_cost,
            )

            # Independent image validation milestone
            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="running",
                current_stage="validating_image",
                progress=_stage_pct(0.55),
            )
            raw_output = gen_result.outputs[0]

            # Independent geometry consistency check against exact source revision (zero extra paid call)
            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="running",
                current_stage="evaluating_geometry",
                progress=_stage_pct(0.75),
            )
            geom_result = await self._geometry.validate_geometry(
                GeometryComparisonRequest(
                    request_id=str(uuid4()),
                    user_id=user_id,
                    project=refreshed_proj,
                    room=pinned_room,
                    has_verified_ai_consent=True,
                    source_image_identity=actual_source_sha,
                    generated_output_identity=raw_output.sha256,
                    original_room_analysis=room_analysis_result,
                    generation_prompt_package=prompt_pkg,
                    generated_output_item=raw_output,
                    generated_width=raw_output.width,
                    generated_height=raw_output.height,
                    allow_multimodal_comparison=False,
                ),
                original_raw_bytes=source_bytes,
            )
            pub_status = resolve_publication_status_for_design(
                technical_status=raw_output.quality.technical_status,
                geometry_status=geom_result.acceptance_status,
            )

            # Persist independently under unique output_index = variation_index
            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="running",
                current_stage="persisting_design",
                progress=_stage_pct(0.9),
            )
            persist_input = output_item_to_persistence_input(
                raw_output,
                is_simulated=gen_result.provenance.is_simulated,
                target_publication_status=pub_status,
            ).model_copy(update={"output_index": var.variation_index})
            try:
                _, saved_designs, _ = await self._persistence.persist_generation_outputs_and_usage(
                    generation_request=gen_req,
                    outputs=[persist_input],
                    usage=gen_result.usage,
                    operation_id=gen_op_id,
                    attempt_number=attempt_count,
                    provider_request_id=gen_result.provenance.provider_request_id,
                )
                persisted_design = saved_designs[0]
                _, synced_design, _ = await self._persistence.persist_geometry_evaluation_result(
                    user_id=user_id,
                    generated_design_id=persisted_design.id,
                    evaluation_result=geom_result,
                    operation_id=None,
                )
            except Exception:
                await self._update_var(
                    job_id=job_id,
                    lease_token=lease_token,
                    variation_id=var.id,
                    execution_status="failed",
                    current_stage="persisting_design",
                    design_availability="unavailable",
                    error_code="DESIGN_PERSISTENCE_FAILED",
                    user_safe_error_message=get_user_safe_error_message("DESIGN_PERSISTENCE_FAILED"),
                )
                failed_count += 1
                first_error_code = first_error_code or "DESIGN_PERSISTENCE_FAILED"
                continue

            if synced_design.publication_status == "rejected":
                var_avail: DesignAvailability = "rejected"
                var_err: str | None = "GEOMETRY_REJECTED"
                any_rejected = True
                first_error_code = first_error_code or "GEOMETRY_REJECTED"
            elif synced_design.publication_status == "private_review":
                var_avail = "review_required"
                var_err = None
                any_review_required = True
            elif synced_design.publication_status == "available":
                var_avail = "available"
                var_err = None
                available_ids.append(synced_design.id)
            else:
                var_avail = "unavailable"
                var_err = "DESIGN_PERSISTENCE_FAILED"
                first_error_code = first_error_code or "DESIGN_PERSISTENCE_FAILED"

            await self._update_var(
                job_id=job_id,
                lease_token=lease_token,
                variation_id=var.id,
                execution_status="succeeded",
                current_stage="completed",
                progress=100,
                geometry_validation_status=synced_design.geometry_validation_status,
                design_availability=var_avail,
                design_id=synced_design.id,
                error_code=var_err,
                user_safe_error_message=(get_user_safe_error_message(var_err) if var_err else None),
            )

        # Finalize group workflow cleanly from authoritative persisted outcomes
        if any_uncertain:
            final_group_status: GroupExecutionStatus = "reconciliation_required"
        elif len(available_ids) == total_vars:
            final_group_status = "completed"
        elif available_ids or (any_review_required and failed_count < total_vars):
            final_group_status = "partially_completed"
        elif cancelled_count == total_vars:
            final_group_status = "cancelled"
        else:
            final_group_status = "failed"

        if available_ids:
            group_avail: DesignAvailability = "available"
            final_err = first_error_code if (failed_count > 0 or any_rejected) else None
        elif any_review_required:
            group_avail = "review_required"
            final_err = first_error_code if failed_count > 0 else None
        elif any_rejected:
            group_avail = "rejected"
            final_err = first_error_code or "GEOMETRY_REJECTED"
        else:
            group_avail = "none" if cancelled_count == total_vars else "unavailable"
            final_err = first_error_code or (
                "GENERATION_CANCELLED" if cancelled_count == total_vars else "AI_PROVIDER_UNAVAILABLE"
            )

        final_msg = get_user_safe_error_message(final_err) if final_err else None
        fin_outcome = await self._wf_repo.finalize_variation_group_workflow(
            job_id=job_id,
            lease_token=lease_token,
            generation_id=generation_id,
            current_stage="completed",
            group_status=final_group_status,
            design_availability=group_avail,
            available_design_ids=available_ids,
            outcome_uncertain=any_uncertain,
            normalized_error_code=final_err,
            user_safe_error_message=final_msg,
        )
        if fin_outcome == "stale_lease":
            raise PermanentTaskError(code="stale_worker_lease")

        if final_group_status == "cancelled" and not available_ids and not any_review_required:
            raise TaskCancelledError()
        if final_group_status == "failed" and not available_ids and not any_review_required:
            raise PermanentTaskError(code=final_err or "AI_PROVIDER_UNAVAILABLE")
        if final_group_status == "reconciliation_required" and not available_ids and not any_review_required:
            raise PermanentTaskError(code="AI_OUTCOME_UNKNOWN")

        return {
            "generation_id": str(generation_id),
            "group_status": final_group_status,
            "design_availability": group_avail,
            "available_design_count": len(available_ids),
            "available_design_ids": [str(x) for x in available_ids],
        }
