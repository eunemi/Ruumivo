"""Strict Pydantic v2 schemas for the Unified Design-to-Shop Room Workspace (PART 14.13).

Read-only aggregated contract for `GET /api/v1/projects/{project_id}/rooms/{room_id}/workspace-summary`.
Distinguishes verified zero values from unavailable/error states (`None`), never leaks raw
storage paths, and never triggers paid AI operations.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.projects import ProjectStatus
from app.schemas.rooms import RoomType, SupportedCurrency

ModuleHealthState = Literal[
    "ready",
    "unavailable",
    "disabled",
    "not_implemented",
    "error",
]

JourneyStepStatus = Literal[
    "completed",
    "in_progress",
    "available",
    "unavailable",
    "not_implemented",
    "blocked",
]


class ModuleAvailabilityState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: ModuleHealthState
    message: str


class WorkspaceRoomSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: UUID
    project_title: str
    project_status: ProjectStatus
    room_id: UUID
    room_name: str
    room_type: RoomType
    preferred_style_id: UUID | None = None
    preferred_style_name: str | None = None
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    currency: SupportedCurrency
    has_design_notes: bool
    updated_at: datetime


class WorkspaceSourceImageSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    has_image: bool
    version_id: UUID | None = None
    uploaded_at: datetime | None = None
    availability_status: Literal["available", "missing", "unavailable"]


class WorkspaceDesignSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_generations: int = Field(ge=0)
    available_design_count: int = Field(ge=0)
    latest_design_id: UUID | None = None
    selected_design_id: UUID | None = None
    selected_design_status: str | None = None
    has_variations: bool


class WorkspaceCustomizationSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_count: int = Field(ge=0)
    active_session_id: UUID | None = None
    current_revision_id: UUID | None = None
    current_revision_number: int | None = Field(default=None, ge=1)
    revision_count: int = Field(ge=0)
    can_undo: bool = False
    can_redo: bool = False
    stale_selection_warning: bool = False
    stale_context_reasons: list[str] = Field(default_factory=list)


class WorkspaceFurnitureDiscoverySummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recognition_status: str | None = None
    source_revision_id: UUID | None = None
    recognized_object_count: int = Field(ge=0)
    matched_object_count: int = Field(ge=0)
    selected_revision_matches_current: bool | None = None
    outdated_association_count: int = Field(ge=0)


class WorkspaceBudgetSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    has_budget_plan: bool
    budget_plan_id: UUID | None = None
    currency: str | None = None
    total_budget: Decimal | None = None
    contingency_amount: Decimal | None = None
    projected_total_expenditure: Decimal | None = None
    confirmed_actual_expenditure: Decimal | None = None
    remaining_budget: Decimal | None = None
    item_count: int = Field(ge=0)
    over_budget: bool = False
    has_unknown_prices: bool = False


class WorkspaceWishlistSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    wishlist_count: int = Field(ge=0)
    total_saved_items: int = Field(ge=0)
    room_linked_items: int = Field(ge=0)


class WorkspaceShoppingSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    has_shopping_list: bool
    shopping_list_id: UUID | None = None
    currency: str | None = None
    total_items: int = Field(ge=0)
    planned_quantity: int = Field(ge=0)
    purchased_quantity: int = Field(ge=0)
    remaining_quantity: int = Field(ge=0)
    completion_percentage: Decimal | None = None
    projected_remaining_cost: Decimal | None = None
    confirmed_actual_spend: Decimal | None = None
    linked_to_budget_plan: bool = False
    outdated_offer_count: int = Field(ge=0)


class WorkspaceActiveJobSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: UUID
    job_type: str
    status: str
    created_at: datetime
    updated_at: datetime


class WorkspaceJourneyStep(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    step_number: int = Field(ge=1, le=18)
    label: str
    optional: bool
    status: JourneyStepStatus
    href: str | None = None
    reason: str | None = None


class WorkspaceAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    label: str
    description: str
    enabled: bool
    href: str | None = None
    reason: str | None = None
    requires_confirmation: bool = False
    paid_ai_operation: bool = False


class RoomWorkspaceSummaryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    room: WorkspaceRoomSummary
    source_image: WorkspaceSourceImageSummary | None = None
    design_summary: WorkspaceDesignSummary | None = None
    customization_summary: WorkspaceCustomizationSummary | None = None
    furniture_discovery_summary: WorkspaceFurnitureDiscoverySummary | None = None
    budget_summary: WorkspaceBudgetSummary | None = None
    wishlist_summary: WorkspaceWishlistSummary | None = None
    shopping_summary: WorkspaceShoppingSummary | None = None
    active_jobs: list[WorkspaceActiveJobSummary] = Field(default_factory=list)
    journey_steps: list[WorkspaceJourneyStep] = Field(default_factory=list)
    available_actions: list[WorkspaceAction] = Field(default_factory=list)
    module_availability: dict[str, ModuleAvailabilityState] = Field(default_factory=dict)
    generated_at: datetime
    paid_ai_triggered: bool = False
