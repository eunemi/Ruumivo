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


class GenerationSubmitRequest(BaseModel):
    """Strict generation submission request rejecting arbitrary provider/model/path/prompt fields."""

    model_config = ConfigDict(extra="forbid")

    interior_style_id: UUID | None = Field(
        default=None,
        description="Optional override for room's saved preferred_style_id (must be active).",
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
        return self


class GenerationErrorSummary(BaseModel):
    """Sanitized user-safe error summary omitting provider payloads, prompts, and stack traces."""

    model_config = ConfigDict(frozen=True)

    code: str = Field(description="Normalized domain error code.")
    message: str = Field(description="Safe actionable explanation.")


class GenerationSubmitResponse(BaseModel):
    """HTTP 202 Accepted response returned once generation request is durably persisted."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID = Field(description="Durable generation request UUID.")
    job_id: UUID = Field(description="Associated background_jobs UUID.")
    status: JobStatus = Field(description="Authoritative background job status.")
    stage: WorkflowStage = Field(description="Current AI workflow stage.")
    dispatch_state: Literal["enqueued", "pending_enqueue", "dispatch_failed"] = Field(
        default="enqueued",
        description="Honest queue dispatch status; pending_enqueue/dispatch_failed remain recoverable.",
    )
    created_at: datetime = Field(description="Creation timestamp (UTC).")
    status_url: str = Field(description="Relative authorized API path for polling status.")


class GenerationStatusResponse(BaseModel):
    """Detailed authorized generation status uniting durable job + workflow + availability."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID
    job_id: UUID
    status: JobStatus
    current_stage: WorkflowStage
    progress: int | None = Field(default=None, ge=0, le=100)
    progress_type: ProgressType = "application_stage_estimate"
    cancellation_requested: bool = False
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    design_availability: DesignAvailability = "none"
    available_design_ids: list[UUID] = Field(default_factory=list)
    outcome_uncertain: bool = False
    error: GenerationErrorSummary | None = None


class GenerationSummaryItem(BaseModel):
    """Compact summary entry returned by generation history list endpoints."""

    model_config = ConfigDict(frozen=True)

    generation_id: UUID
    job_id: UUID
    source_image_version_id: UUID
    interior_style_id: UUID | None = None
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
