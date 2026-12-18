"""Typed Pydantic schemas for asynchronous AI room design generation APIs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.prompt_engine.schemas import (
    ColorPalettePreference,
    RedesignIntensity,
    ShortText,
)
from app.jobs.lifecycle import JobStatus
from app.schemas.projects import ProjectPagination
from app.schemas.rooms import (
    ROOM_DESIGN_NOTES_MAX_LENGTH,
    RoomBudgetField,
    RoomDesignNotesField,
    SupportedCurrency,
)

WorkflowStage = Literal[
    "awaiting_worker",
    "validating_source",
    "analyzing_room",
    "constructing_prompt",
    "generating_image",
    "validating_image",
    "evaluating_geometry",
    "persisting_design",
    "finalizing",
    "completed",
]

ProgressType = Literal["application_stage_estimate", "indeterminate"]

DesignAvailability = Literal[
    "none",
    "pending",
    "available",
    "review_required",
    "rejected",
    "unavailable",
]

VariationMode = Literal["single", "same_style", "different_styles"]

VariationExecutionStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "failed",
    "cancelled",
]

GroupExecutionStatus = Literal[
    "queued",
    "running",
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
    "reconciliation_required",
]


class GenerationSubmitRequest(BaseModel):
    """Strict generation submission request rejecting arbitrary provider/model/path/prompt fields."""

    model_config = ConfigDict(extra="forbid")

    interior_style_id: UUID | None = Field(
        default=None,
        description="Optional override for room's saved preferred_style_id (must be active).",
    )
    variation_mode: VariationMode = Field(
        default="single",
        description="Generation mode: single (default), same_style, or different_styles.",
    )
    variation_count: int | None = Field(
        default=None,
        ge=1,
        le=4,
        description="Requested number of design concepts (1-4; defaults to 1 for single mode).",
    )
    interior_style_ids: list[UUID] = Field(
        default_factory=list,
        max_length=4,
        description="Distinct active interior style UUIDs required for different_styles mode.",
    )
    color_palette: ColorPalettePreference | None = Field(
        default=None,
        description="Optional validated color palette preference overrides.",
    )
    budget_min: RoomBudgetField = Field(
        default=None,
        description="Optional minimum budget override (NUMERIC(12, 2)).",
    )
    budget_max: RoomBudgetField = Field(
        default=None,
        description="Optional maximum budget override (NUMERIC(12, 2)).",
    )
    currency: SupportedCurrency | None = Field(
        default=None,
        description="Optional ISO currency code override (defaults to room currency).",
    )
    redesign_intensity: RedesignIntensity = Field(
        default="balanced_makeover",
        description="Desired redesign transformation intensity.",
    )
    items_to_preserve: list[ShortText] = Field(
        default_factory=list,
        max_length=10,
        description="Optional existing furniture or decor items to preserve.",
    )
    items_to_replace: list[ShortText] = Field(
        default_factory=list,
        max_length=10,
        description="Optional existing movable furniture items to replace.",
    )
    design_notes: RoomDesignNotesField = Field(
        default=None,
        description="Optional room-specific notes override (<= 2000 characters).",
    )
    consent_confirmed: bool = Field(
        default=False,
        description="Explicit user confirmation authorizing AI photograph processing.",
    )
    consent_policy_version: str | None = Field(
        default=None,
        max_length=64,
        description="Consent policy version acknowledged by the user (e.g. dpdp-v1).",
    )
    idempotency_key: str | None = Field(
        default=None,
        min_length=4,
        max_length=128,
        description="Optional body idempotency key if not passed via Idempotency-Key HTTP header.",
    )

    @field_validator("idempotency_key")
    @classmethod
    def _clean_idempotency_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 4 or len(cleaned) > 128 or any(ch in cleaned for ch in "\r\n\x00"):
            raise ValueError("idempotency_key must be 4-128 non-control characters.")
        return cleaned

    @field_validator("consent_policy_version")
    @classmethod
    def _clean_consent_version(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or any(ch in cleaned for ch in "\r\n\x00"):
            raise ValueError("consent_policy_version must not be blank or contain control characters.")
        return cleaned

    @model_validator(mode="after")
    def _validate_request_bounds(self) -> GenerationSubmitRequest:
        if (
            self.budget_min is not None
            and self.budget_max is not None
            and self.budget_max < self.budget_min
        ):
            raise ValueError("budget_max must be greater than or equal to budget_min.")
        if self.design_notes is not None and len(self.design_notes) > ROOM_DESIGN_NOTES_MAX_LENGTH:
            raise ValueError(f"design_notes must not exceed {ROOM_DESIGN_NOTES_MAX_LENGTH} characters.")
        if self.variation_mode == "single":
            if self.variation_count is not None and self.variation_count != 1:
                raise ValueError("variation_count must be 1 when variation_mode is 'single'.")
            if len(self.interior_style_ids) > 1:
                raise ValueError("Single generation mode accepts at most one interior style.")
        elif self.variation_mode == "same_style":
            count = self.variation_count
            if count is None or count < 1 or count > 4:
                raise ValueError("variation_count between 1 and 4 is required for same_style mode.")
            if len(self.interior_style_ids) > 1:
                raise ValueError("same_style mode accepts only one interior style selection.")
        elif self.variation_mode == "different_styles":
            count = self.variation_count if self.variation_count is not None else len(self.interior_style_ids)
            if count < 2 or count > 4:
                raise ValueError("different_styles mode requires between 2 and 4 distinct styles.")
            if len(self.interior_style_ids) != count:
                raise ValueError("interior_style_ids length must match variation_count in different_styles mode.")
            if len(set(self.interior_style_ids)) != len(self.interior_style_ids):
                raise ValueError("interior_style_ids must contain distinct styles in different_styles mode.")
        return self


class GenerationErrorSummary(BaseModel):
    """Sanitized user-safe error summary omitting provider payloads, prompts, and stack traces."""

    model_config = ConfigDict(frozen=True)

    code: str = Field(description="Normalized domain error code.")
    message: str = Field(description="Safe actionable explanation.")


class GroupProgressCounts(BaseModel):
    """Mutually consistent durable item counts derived from variation records."""

    model_config = ConfigDict(frozen=True)

    requested_count: int = Field(ge=1, le=4)
    queued_count: int = Field(ge=0, le=4)
    running_count: int = Field(ge=0, le=4)
    terminal_count: int = Field(ge=0, le=4)
    available_design_count: int = Field(ge=0, le=4)
    failed_count: int = Field(ge=0, le=4)
    cancelled_count: int = Field(ge=0, le=4)
    unresolved_count: int = Field(ge=0, le=4)


class VariationSummaryItem(BaseModel):
    """User-safe per-variation summary omitting raw prompts, provider IDs, and Storage paths."""

    model_config = ConfigDict(frozen=True)

    variation_id: UUID
    variation_index: int = Field(ge=0, le=3)
    variation_label: str | None = None
    interior_style_id: UUID | None = None
    interior_style: str | None = None
    execution_status: VariationExecutionStatus
    current_stage: WorkflowStage
    progress: int | None = Field(default=None, ge=0, le=100)
    design_availability: DesignAvailability = "pending"
    design_id: UUID | None = None
    geometry_validation_status: str = "not_evaluated"
    outcome_uncertain: bool = False
    user_safe_error: GenerationErrorSummary | None = None


class GenerationSubmitResponse(BaseModel):
    """HTTP 202 Accepted response returned once generation request is durably persisted."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID = Field(description="Durable generation request UUID.")
    job_id: UUID = Field(description="Associated background_jobs UUID.")
    variation_mode: VariationMode = "single"
    requested_count: int = Field(default=1, ge=1, le=4)
    status: JobStatus = Field(description="Authoritative background job status.")
    stage: WorkflowStage = Field(description="Current AI workflow stage.")
    dispatch_state: Literal["enqueued", "pending_enqueue", "dispatch_failed"] = Field(
        default="enqueued",
        description="Honest queue dispatch status; pending_enqueue/dispatch_failed remain recoverable.",
    )
    created_at: datetime = Field(description="Creation timestamp (UTC).")
    status_url: str = Field(description="Relative authorized API path for polling status.")


class GenerationStatusResponse(BaseModel):
    """Detailed authorized generation status uniting durable job + workflow + variation summaries."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID
    job_id: UUID
    variation_mode: VariationMode = "single"
    requested_count: int = Field(default=1, ge=1, le=4)
    group_status: GroupExecutionStatus = "queued"
    status: JobStatus
    current_stage: WorkflowStage
    progress: int | None = Field(default=None, ge=0, le=100)
    progress_type: ProgressType = "application_stage_estimate"
    cancellation_requested: bool = False
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    design_availability: DesignAvailability = "none"
    available_design_count: int = Field(default=0, ge=0, le=4)
    unresolved_count: int = Field(default=0, ge=0, le=4)
    available_design_ids: list[UUID] = Field(default_factory=list)
    counts: GroupProgressCounts | None = None
    variations: list[VariationSummaryItem] = Field(default_factory=list)
    outcome_uncertain: bool = False
    error: GenerationErrorSummary | None = None


class GenerationSummaryItem(BaseModel):
    """Compact summary entry returned by generation history list endpoints."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID
    job_id: UUID
    source_image_version_id: UUID
    interior_style_id: UUID | None = None
    variation_mode: VariationMode = "single"
    requested_count: int = Field(default=1, ge=1, le=4)
    group_status: GroupExecutionStatus = "queued"
    available_design_count: int = Field(default=0, ge=0, le=4)
    status: JobStatus
    current_stage: WorkflowStage
    design_availability: DesignAvailability
    outcome_uncertain: bool = False
    cancellation_requested: bool = False
    error_code: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class GenerationListResponse(BaseModel):
    """Paginated owner-scoped generation history response."""

    model_config = ConfigDict(frozen=True)

    items: list[GenerationSummaryItem]
    pagination: ProjectPagination
