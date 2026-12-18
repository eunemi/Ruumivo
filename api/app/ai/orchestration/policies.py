"""Preflight eligibility, preference precedence, analysis reuse & publication policies."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from app.ai.prompt_engine.schemas import (
    CatalogStyleRecord,
    DesignPreferences,
)
from app.ai.room_understanding.instructions import ROOM_ANALYSIS_INSTRUCTION_VERSION
from app.ai.room_understanding.schemas import ROOM_ANALYSIS_SCHEMA_VERSION
from app.core.config import Settings
from app.core.errors import (
    AIDisabledError,
    ConsentRequiredError,
    DesignPreferenceConflictError,
    GenerationNotAllowedError,
)
from app.schemas.design_persistence import DesignGenerationVariationRecord, RoomAnalysisRecord
from app.schemas.generations import (
    GenerationSubmitRequest,
    GroupExecutionStatus,
    GroupProgressCounts,
    VariationMode,
)
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse


def verify_generation_runtime_enabled(settings: Settings) -> None:
    """Fail-closed kill switch verifying workflow, AI, and generation flags before execution."""
    if settings.ai_generation_emergency_disable:
        raise AIDisabledError(
            message="AI design generation is paused by emergency safety control."
        )
    if not settings.ai_enabled or not settings.ai_generation_enabled or not settings.ai_workflow_enabled:
        raise AIDisabledError()

    if settings.is_production:
        raise GenerationNotAllowedError(
            message="Production AI room design generation awaits final stakeholder approval."
        )

    if not settings.is_ai_image_configured:
        raise AIDisabledError(
            message="Approved image generation provider and model are not configured."
        )


def verify_user_consent(
    *,
    request: GenerationSubmitRequest,
    settings: Settings,
) -> str:
    """Requires explicit consent confirmation matching configured consent policy version."""
    if not request.consent_confirmed:
        raise ConsentRequiredError()
    provided_version = (request.consent_policy_version or "").strip()
    if provided_version != settings.ai_consent_policy_version:
        raise ConsentRequiredError(
            message=f"Consent acknowledgement for policy '{settings.ai_consent_policy_version}' is required."
        )
    return provided_version


def resolve_effective_preferences(
    *,
    room: RoomResponse,
    request: GenerationSubmitRequest,
    style_record: CatalogStyleRecord,
) -> tuple[DesignPreferences, dict[str, Any]]:
    """Merges saved room preferences with explicit request overrides (request wins cleanly).

    Precedence:
      1. Request override value (if explicitly provided / non-None)
      2. Saved `public.rooms` preference column
      3. Schema default
    """
    effective_budget_min = (
        request.budget_min
        if "budget_min" in request.model_fields_set
        else room.budget_min
    )
    effective_budget_max = (
        request.budget_max
        if "budget_max" in request.model_fields_set
        else room.budget_max
    )
    effective_currency = request.currency if request.currency is not None else room.currency
    effective_notes = (
        request.design_notes
        if "design_notes" in request.model_fields_set
        else room.design_notes
    )

    prefs = DesignPreferences(
        room_type=room.room_type,
        interior_style_id=style_record.id,
        interior_style_slug=style_record.slug,
        color_palette=request.color_palette,
        budget_min=effective_budget_min,
        budget_max=effective_budget_max,
        currency=effective_currency,
        redesign_intensity=request.redesign_intensity,
        items_to_preserve=list(request.items_to_preserve),
        items_to_replace=list(request.items_to_replace),
        design_notes=effective_notes,
    )

    snapshot: dict[str, Any] = {
        "schema_version": prefs.schema_version,
        "room_type": prefs.room_type,
        "interior_style_id": str(style_record.id) if style_record.id else None,
        "interior_style_slug": style_record.slug,
        "interior_style_name": style_record.name,
        "color_palette": prefs.color_palette.model_dump(mode="json") if prefs.color_palette else None,
        "budget_min": str(prefs.budget_min) if prefs.budget_min is not None else None,
        "budget_max": str(prefs.budget_max) if prefs.budget_max is not None else None,
        "currency": prefs.currency,
        "redesign_intensity": prefs.redesign_intensity,
        "items_to_preserve": list(prefs.items_to_preserve),
        "items_to_replace": list(prefs.items_to_replace),
        "design_notes": prefs.design_notes,
    }
    return prefs, snapshot


def is_compatible_room_analysis(
    record: RoomAnalysisRecord,
    *,
    room_image_version_id: UUID,
    expected_source_sha256: str | None,
    vision_provider: str | None,
    vision_model: str | None,
) -> bool:
    """Determines whether an existing persisted analysis may be safely reused without paid rerun."""
    if record.analysis_status != "succeeded":
        return False
    if record.room_image_version_id != room_image_version_id:
        return False
    if record.schema_version != ROOM_ANALYSIS_SCHEMA_VERSION:
        return False
    if record.instruction_version != ROOM_ANALYSIS_INSTRUCTION_VERSION:
        return False
    if record.image_suitability not in {"suitable", "limited"}:
        return False
    if vision_provider and record.provider != vision_provider:
        return False
    if vision_model and record.model != vision_model:
        return False
    if expected_source_sha256:
        prov = record.analysis_data.get("provenance") if isinstance(record.analysis_data, dict) else None
        recorded_sha = prov.get("source_image_sha256") if isinstance(prov, dict) else None
        if not isinstance(recorded_sha, str) or recorded_sha.lower() != expected_source_sha256.lower():
            return False
    return True


def resolve_publication_status_for_design(
    *,
    technical_status: str,
    geometry_status: str,
) -> Literal["available", "private_review", "rejected"]:
    """Maps validated technical + geometry outcomes to explicit publication visibility."""
    if technical_status == "failed" or geometry_status == "rejected":
        return "rejected"
    if technical_status in {"passed", "passed_with_warnings"} and geometry_status == "accepted":
        return "available"
    return "private_review"


def verify_project_eligible_for_generation(project: ProjectResponse) -> None:
    """Blocks generation against archived projects."""
    if project.status == "archived":
        raise GenerationNotAllowedError(
            message="Archived projects are read-only; restore the project before generating designs."
        )


def compute_estimated_workflow_cost(settings: Settings) -> Decimal:
    """Computes conservative upper bound estimated workflow spend (analysis + image + optional eval)."""
    return compute_estimated_variation_group_cost(settings, variation_count=1, include_analysis=True)


def compute_estimated_variation_group_cost(
    settings: Settings,
    *,
    variation_count: int,
    include_analysis: bool = True,
) -> Decimal:
    """Conservative upper bound cost for shared room analysis (once) plus per-variation calls."""
    count = max(1, variation_count)
    analysis_cost = Decimal(str(settings.ai_analysis_estimated_cost_usd)) if include_analysis else Decimal("0")
    per_variation = Decimal(str(settings.ai_generation_estimated_cost_usd)) + Decimal(
        str(settings.ai_geometry_eval_estimated_cost_usd)
    )
    total = analysis_cost + (per_variation * count)
    return total.quantize(Decimal("0.000001"))


def compute_planned_billable_ops(*, variation_count: int, include_analysis: bool = True) -> int:
    """Planned durable provider operation slots (1 optional shared analysis + N image generations)."""
    return (1 if include_analysis else 0) + max(1, variation_count)


def resolve_variation_count_and_style_ids(
    *,
    request: GenerationSubmitRequest,
    room_preferred_style_id: UUID | None,
    max_variations: int,
) -> tuple[VariationMode, int, list[UUID]]:
    """Validates variation_mode, count against server cap, and style UUID selections."""
    mode = request.variation_mode
    if mode == "single":
        count = 1
        style_id = (
            request.interior_style_ids[0]
            if request.interior_style_ids
            else (request.interior_style_id or room_preferred_style_id)
        )
        style_ids = [style_id] if style_id is not None else []
    elif mode == "same_style":
        count = request.variation_count or 1
        style_id = (
            request.interior_style_ids[0]
            if request.interior_style_ids
            else (request.interior_style_id or room_preferred_style_id)
        )
        style_ids = [style_id] * count if style_id is not None else []
    else:
        count = request.variation_count or len(request.interior_style_ids)
        style_ids = list(request.interior_style_ids)

    if count < 1 or count > max_variations:
        raise DesignPreferenceConflictError(
            message=f"Requested variation count ({count}) exceeds the configured maximum of {max_variations}."
        )
    return mode, count, style_ids


def compute_group_progress_counts(
    *,
    requested_count: int,
    variations: list[DesignGenerationVariationRecord],
) -> GroupProgressCounts:
    """Derives mutually consistent item counts from persisted variation records."""
    queued = sum(1 for v in variations if v.execution_status == "queued")
    running = sum(1 for v in variations if v.execution_status == "running")
    failed = sum(1 for v in variations if v.execution_status == "failed")
    cancelled = sum(1 for v in variations if v.execution_status == "cancelled")
    terminal = sum(1 for v in variations if v.execution_status in {"succeeded", "failed", "cancelled"})
    available = sum(
        1
        for v in variations
        if v.design_availability == "available" and v.design_id is not None
    )
    unresolved = sum(1 for v in variations if v.outcome_uncertain)
    return GroupProgressCounts(
        requested_count=max(requested_count, len(variations) or 1),
        queued_count=queued,
        running_count=running,
        terminal_count=terminal,
        available_design_count=available,
        failed_count=failed,
        cancelled_count=cancelled,
        unresolved_count=unresolved,
    )


def derive_group_status(
    *,
    counts: GroupProgressCounts,
    any_uncertain: bool,
    job_status: str,
) -> GroupExecutionStatus:
    """Computes non-contradictory group execution status respecting unresolved billable ops."""
    if any_uncertain or counts.unresolved_count > 0:
        return "reconciliation_required"
    if counts.running_count > 0:
        return "running"
    if counts.terminal_count < counts.requested_count:
        if job_status == "cancelled":
            return "cancelled"
        if job_status == "running":
            return "running"
        return "queued"
    if counts.available_design_count == counts.requested_count:
        return "completed"
    if counts.available_design_count > 0:
        return "partially_completed"
    if counts.cancelled_count == counts.requested_count:
        return "cancelled"
    return "failed"
