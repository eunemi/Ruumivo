"""Strict Pydantic v2 contracts & capability registry for Room Customization (PART 14.1).

Defines typed operation contracts without enabling live AI edit execution or claiming
unverified mask editing, object replacement, placement, or material replacement support.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai.furniture_recognition.contracts import NormalizedBoundingBox

CUSTOMIZATION_SCHEMA_VERSION = "cust-op-v1.0.0"
CUSTOMIZATION_POLICY_VERSION = "cust-policy-v1.0.0"
SELECTION_CONTEXT_SCHEMA_VERSION = "furn-sel-v1.0.0"
MIN_MANUAL_SELECTION_SIZE = 0.04

SelectionType = Literal["recognized_object", "manual_region"]

CustomizationSessionStatus = Literal["active", "archived"]
DesignRevisionStatus = Literal[
    "pending",
    "available",
    "review_required",
    "rejected",
    "failed",
    "archived",
]
RecognitionRefreshState = Literal[
    "not_evaluated",
    "valid",
    "invalidated",
    "refresh_required",
]
EditRequestStatus = Literal[
    "draft",
    "pending_validation",
    "queued",
    "processing",
    "succeeded",
    "failed",
    "cancelled",
    "rejected",
    "reconciliation_required",
]
DesignRevisionEventType = Literal[
    "session_created",
    "edit_requested",
    "revision_created",
    "revision_selected",
    "revision_undone",
    "revision_redone",
    "revision_restored",
    "session_archived",
]
CustomizationOperationType = Literal[
    "replace_furniture",
    "add_furniture",
    "remove_furniture",
    "change_color",
    "change_material",
    "change_texture",
    "change_finish",
    "adjust_furniture_placement",
    "adjust_decor",
]

MANDATORY_ARCHITECTURAL_CONSTRAINTS: tuple[str, ...] = (
    "room_layout",
    "walls",
    "doors",
    "windows",
    "ceiling",
    "flooring_geometry",
    "fixed_utilities",
    "camera_perspective",
)


class CustomizationCapabilitySpec(BaseModel):
    """Explicit capability entry for one customization operation (fail-closed by default)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: CustomizationOperationType
    label: str
    supported_by_approved_provider: bool = False
    requires_mask_editing: bool = False
    config_flag_name: str
    availability_reason: str


CUSTOMIZATION_CAPABILITY_MATRIX: dict[CustomizationOperationType, CustomizationCapabilitySpec] = {
    "replace_furniture": CustomizationCapabilitySpec(
        operation_type="replace_furniture",
        label="Replace Furniture",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_replacement_enabled",
        availability_reason="Disabled pending approved image-editing provider and mask-editing verification.",
    ),
    "add_furniture": CustomizationCapabilitySpec(
        operation_type="add_furniture",
        label="Add Furniture",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_addition_enabled",
        availability_reason="Disabled pending approved image-editing provider and placement verification.",
    ),
    "remove_furniture": CustomizationCapabilitySpec(
        operation_type="remove_furniture",
        label="Remove Furniture",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_removal_enabled",
        availability_reason="Disabled pending approved inpainting/removal provider verification.",
    ),
    "change_color": CustomizationCapabilitySpec(
        operation_type="change_color",
        label="Change Color",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_color_enabled",
        availability_reason="Disabled pending color conditioning provider approval.",
    ),
    "change_material": CustomizationCapabilitySpec(
        operation_type="change_material",
        label="Change Material",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_material_enabled",
        availability_reason="Disabled pending material replacement capability verification.",
    ),
    "change_texture": CustomizationCapabilitySpec(
        operation_type="change_texture",
        label="Change Texture",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_texture_enabled",
        availability_reason="Disabled pending texture editing capability verification.",
    ),
    "change_finish": CustomizationCapabilitySpec(
        operation_type="change_finish",
        label="Change Finish",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_finish_enabled",
        availability_reason="Disabled pending finish editing capability verification.",
    ),
    "adjust_furniture_placement": CustomizationCapabilitySpec(
        operation_type="adjust_furniture_placement",
        label="Adjust Placement",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_replacement_enabled",
        availability_reason="Disabled pending spatial placement editing verification.",
    ),
    "adjust_decor": CustomizationCapabilitySpec(
        operation_type="adjust_decor",
        label="Adjust Decor",
        supported_by_approved_provider=False,
        requires_mask_editing=True,
        config_flag_name="ai_furniture_addition_enabled",
        availability_reason="Disabled pending approved image-editing provider.",
    ),
}


class PlacementPreferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alignment: Literal["center", "left", "right", "against_wall", "preserve_zone"] = "preserve_zone"
    spacing_note: str | None = Field(default=None, max_length=200)


class DesignEditOperationRequest(BaseModel):
    """Typed, strict edit operation contract rejecting arbitrary provider JSON keys."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    customization_session_id: UUID
    source_revision_id: UUID
    operation_type: CustomizationOperationType
    target_object_id: UUID | None = None
    selected_product_id: UUID | None = None
    selected_variant_id: UUID | None = None
    requested_color: str | None = Field(default=None, min_length=2, max_length=60)
    requested_material: str | None = Field(default=None, min_length=2, max_length=80)
    requested_texture: str | None = Field(default=None, min_length=2, max_length=80)
    requested_finish: str | None = Field(default=None, min_length=2, max_length=80)
    placement_preferences: PlacementPreferences | None = None
    user_notes: str | None = Field(default=None, max_length=400)
    idempotency_key: str = Field(min_length=8, max_length=128)
    consent_accepted: bool = False

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> DesignEditOperationRequest:
        if self.selected_variant_id is not None and self.selected_product_id is None:
            raise ValueError("selected_variant_id requires selected_product_id.")

        op = self.operation_type
        if op == "replace_furniture":
            if self.target_object_id is None or self.selected_product_id is None:
                raise ValueError("replace_furniture requires target_object_id and selected_product_id.")
        elif op == "add_furniture":
            if self.target_object_id is not None:
                raise ValueError("add_furniture must not specify target_object_id.")
            if self.selected_product_id is None and not self.user_notes:
                raise ValueError("add_furniture requires selected_product_id or user_notes.")
        elif op == "remove_furniture":
            if self.target_object_id is None:
                raise ValueError("remove_furniture requires target_object_id.")
            if self.selected_product_id is not None or self.selected_variant_id is not None:
                raise ValueError("remove_furniture must not include selected_product_id or selected_variant_id.")
        elif op == "change_color":
            if self.target_object_id is None or not self.requested_color:
                raise ValueError("change_color requires target_object_id and requested_color.")
        elif op == "change_material":
            if self.target_object_id is None or not self.requested_material:
                raise ValueError("change_material requires target_object_id and requested_material.")
        elif op == "change_texture":
            if self.target_object_id is None or not self.requested_texture:
                raise ValueError("change_texture requires target_object_id and requested_texture.")
        elif op == "change_finish":
            if self.target_object_id is None or not self.requested_finish:
                raise ValueError("change_finish requires target_object_id and requested_finish.")
        elif op == "adjust_furniture_placement":
            if self.target_object_id is None or self.placement_preferences is None:
                raise ValueError("adjust_furniture_placement requires target_object_id and placement_preferences.")
        elif op == "adjust_decor":
            if not self.user_notes and self.selected_product_id is None:
                raise ValueError("adjust_decor requires user_notes or selected_product_id.")
        return self

    def canonical_parameters_dict(self) -> dict[str, Any]:
        """Builds a strictly typed parameter payload free of arbitrary provider keys."""
        out: dict[str, Any] = {"architectural_constraints": list(MANDATORY_ARCHITECTURAL_CONSTRAINTS)}
        if self.requested_color:
            out["requested_color"] = self.requested_color.strip()
        if self.requested_material:
            out["requested_material"] = self.requested_material.strip()
        if self.requested_texture:
            out["requested_texture"] = self.requested_texture.strip()
        if self.requested_finish:
            out["requested_finish"] = self.requested_finish.strip()
        if self.placement_preferences:
            out["placement_preferences"] = self.placement_preferences.model_dump()
        if self.user_notes:
            out["user_notes"] = self.user_notes.strip()
        return out


class CustomizationOperationAvailability(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: CustomizationOperationType
    label: str
    enabled: bool
    reason: str


class DesignRevisionResponse(BaseModel):
    """Immutable revision metadata (never exposes internal Storage object paths)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    customization_session_id: UUID
    parent_revision_id: UUID | None = None
    generated_design_id: UUID
    edit_request_id: UUID | None = None
    revision_number: int = Field(ge=1)
    revision_status: DesignRevisionStatus
    is_initial_revision: bool
    recognition_state: RecognitionRefreshState
    created_by: UUID
    created_at: datetime


class DesignRevisionEventResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    customization_session_id: UUID
    revision_id: UUID | None = None
    edit_request_id: UUID | None = None
    actor_user_id: UUID
    event_type: DesignRevisionEventType
    created_at: datetime


class CustomizationSessionResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    base_design_id: UUID
    current_revision_id: UUID | None = None
    status: CustomizationSessionStatus
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
    reused_existing_session: bool = False
    operation_availability: list[CustomizationOperationAvailability] = Field(default_factory=list)


class SelectCurrentRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_id: UUID
    expected_version: int = Field(ge=1)


class ArchiveCustomizationSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class CustomizationSessionListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[CustomizationSessionResponse] = Field(default_factory=list)


class DesignRevisionListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: UUID
    current_revision_id: UUID | None = None
    items: list[DesignRevisionResponse] = Field(default_factory=list)


class FurnitureSelectionValidationRequest(BaseModel):
    """Strict request contract for validating temporary furniture selection context (PART 14.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_revision_id: UUID
    generated_design_id: UUID
    source_image_identity: str = Field(min_length=8, max_length=256)
    selection_type: SelectionType
    recognized_object_id: str | None = Field(default=None, min_length=1, max_length=64)
    normalized_bounding_box: NormalizedBoundingBox | None = None
    selected_product_id: UUID | None = None
    selected_variant_id: UUID | None = None
    selected_reference_image_id: UUID | None = None
    requested_operation: CustomizationOperationType | None = None

    @model_validator(mode="after")
    def _validate_selection(self) -> FurnitureSelectionValidationRequest:
        if self.selected_variant_id is not None and self.selected_product_id is None:
            raise ValueError("selected_variant_id requires selected_product_id.")
        if self.selected_reference_image_id is not None and self.selected_product_id is None:
            raise ValueError("selected_reference_image_id requires selected_product_id.")

        if self.selection_type == "recognized_object":
            if not self.recognized_object_id:
                raise ValueError("recognized_object selection requires recognized_object_id.")
        else:
            if self.recognized_object_id is not None:
                raise ValueError("manual_region selection must not specify recognized_object_id.")
            if self.normalized_bounding_box is None:
                raise ValueError("manual_region selection requires normalized_bounding_box.")
            if (
                self.normalized_bounding_box.width < MIN_MANUAL_SELECTION_SIZE
                or self.normalized_bounding_box.height < MIN_MANUAL_SELECTION_SIZE
            ):
                raise ValueError(
                    f"Manual selection rectangle must be at least "
                    f"{MIN_MANUAL_SELECTION_SIZE:.2f} in normalized width and height."
                )
        return self


class FurnitureSelectionContext(BaseModel):
    """Immutable validated selection context returned to the UI (never starts AI jobs)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = SELECTION_CONTEXT_SCHEMA_VERSION
    customization_session_id: UUID
    source_revision_id: UUID
    generated_design_id: UUID
    source_image_identity: str
    selection_type: SelectionType
    recognized_object_id: str | None = None
    normalized_bounding_box: NormalizedBoundingBox | None = None
    selected_product_id: UUID | None = None
    selected_variant_id: UUID | None = None
    selected_reference_image_id: UUID | None = None
    requested_operation: CustomizationOperationType | None = None
    created_at: datetime


class FurnitureSelectionValidationResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    valid: bool
    selection_context: FurnitureSelectionContext
    operation_availability: list[CustomizationOperationAvailability] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stale_reasons: list[str] = Field(default_factory=list)
    paid_ai_triggered: bool = False
