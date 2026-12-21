"""AI Furniture Addition and Removal Engine (PART 14.4).

Extends the Room Customization Engine with strictly scoped `add_furniture` and
`remove_furniture` operations, reusing existing contracts, Pillow rectangular mask
preparation, technical image validation, immutable branching revisions, and spending
authorization hooks from PART 14.1-14.3 without duplicating infrastructure.

Zero external AI providers are activated. Zero SAM/OpenCV/ControlNet/PyTorch
dependencies are used — rectangular masks are explicitly labeled
`rectangular_region_only` (NEVER object segmentation).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.customization.contracts import (
    MANDATORY_ARCHITECTURAL_CONSTRAINTS,
    MIN_MANUAL_SELECTION_SIZE,
    CustomizationSessionResponse,
    DesignRevisionResponse,
    DesignRevisionStatus,
    EditRequestStatus,
    FurnitureSelectionContext,
)
from app.ai.customization.replacement import (
    EditRegionPreparationService,
    FurnitureReplacementQualityService,
    GeometryOutcome,
    ReferenceImageRights,
    ReplacementImageEditorResult,
    ReplacementTimeoutUncertainError,
    SpendingAuthorizerProtocol,
    TechnicalValidationOutcome,
    _sanitize_untrusted_text,
)
from app.ai.customization.services import CustomizationSessionService
from app.ai.furniture_recognition.contracts import (
    DetectedFurnitureObject,
    NormalizedBoundingBox,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.services.public_catalogue import _Snapshot

FURNITURE_EDIT_SCHEMA_VERSION = "furn-edit-v1.0.0"
FURNITURE_EDIT_POLICY_VERSION = "edit-policy-v1.0.0"
ADDITION_PROMPT_VERSION = "add-prompt-v1.0.0"
REMOVAL_PROMPT_VERSION = "rem-prompt-v1.0.0"

FurnitureEditOperationType = Literal["add_furniture", "remove_furniture"]
RelativeSizePreference = Literal["compact", "standard", "generous", "auto"]
OrientationPreference = Literal[
    "front",
    "angled_left",
    "angled_right",
    "facing_center",
    "against_wall",
    "auto",
]
EditQualityOutcome = Literal["accepted", "review_required", "rejected", "not_evaluated"]

FURNITURE_EDIT_STAGES: tuple[str, ...] = (
    "validating_request",
    "preparing_source_image",
    "preparing_reference_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_edit_quality",
    "persisting_revision",
    "completed",
)

FurnitureEditStage = Literal[
    "validating_request",
    "preparing_source_image",
    "preparing_reference_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_edit_quality",
    "persisting_revision",
    "completed",
]

ADDITION_QUALITY_CRITERIA: tuple[str, ...] = (
    "intended_furniture_presence",
    "approximate_reference_appearance",
    "placement_consistency",
    "relative_scale_plausibility",
    "floor_contact",
    "lighting_and_shadow_coherence",
    "preservation_of_unrelated_objects",
)

REMOVAL_QUALITY_CRITERIA: tuple[str, ...] = (
    "intended_object_absence",
    "plausible_background_reconstruction",
    "flooring_and_wall_continuity",
    "preservation_of_surrounding_furniture",
    "absence_of_obvious_visual_artifacts",
)

PROTECTED_ARCHITECTURAL_LABELS: tuple[str, ...] = (
    "wall",
    "walls",
    "door",
    "doors",
    "doorway",
    "door frame",
    "window",
    "windows",
    "window frame",
    "ceiling",
    "floor",
    "flooring",
    "stair",
    "stairs",
    "staircase",
    "pillar",
    "column",
    "beam",
    "outlet",
    "electrical outlet",
    "switch",
    "socket",
    "radiator",
    "vent",
    "ac unit",
    "air conditioner",
    "plumbing",
    "pipe",
    "sink",
    "toilet",
    "bathtub",
    "shower",
    "fixed utility",
    "walkway",
)

_PROTECTED_LABEL_RE = re.compile(
    r"\b(" + "|".join(re.escape(lbl) for lbl in PROTECTED_ARCHITECTURAL_LABELS) + r")\b",
    re.IGNORECASE,
)

BACKGROUND_RECONSTRUCTION_DISCLAIMER = (
    "Removed furniture areas are filled with AI-generated plausible background "
    "reconstruction, NOT recovery of the actual previously hidden room surfaces."
)
PLACEMENT_LIMITATIONS_NOTE = (
    "Placement guides and warnings are image-based observations only. They do not "
    "represent verified physical dimensions, clearance measurements, structural safety, "
    "or exact commercial product reproduction."
)


class BackgroundPreservationPreferences(BaseModel):
    """Preservation preferences for localized furniture removal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preserve_surrounding_furniture: bool = True
    preserve_flooring_pattern: bool = True
    preserve_wall_texture: bool = True
    preserve_lighting_and_shadows: bool = True
    preserve_perspective: bool = True


class ProtectedElementRegion(BaseModel):
    """Known protected architectural element or fixed utility region on the source image."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    element_type: Literal["door", "window", "wall", "walkway", "pillar", "fixed_utility", "other"]
    label: str = Field(min_length=1, max_length=80)
    bounding_box: NormalizedBoundingBox


class PlacementWarning(BaseModel):
    """Honest image-based placement observation (never claims physical measurements)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    severity: Literal["warning", "blocking"]
    element_label: str | None = None
    overlap_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    message: str
    basis: Literal["image_observation_only"] = "image_observation_only"


class FurnitureAdditionRequest(BaseModel):
    """Strict addition request rejecting arbitrary providers, models, URLs, prompts, or prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: Literal["add_furniture"] = "add_furniture"
    customization_session_id: UUID
    source_revision_id: UUID
    source_image_identity: str = Field(min_length=8, max_length=256)
    placement_region: NormalizedBoundingBox
    product_id: UUID
    variant_id: UUID
    reference_image_id: UUID
    relative_size_preference: RelativeSizePreference = "auto"
    orientation_preference: OrientationPreference = "auto"
    user_notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str = Field(min_length=8, max_length=128)
    consent_accepted: bool = False


class FurnitureRemovalRequest(BaseModel):
    """Strict removal request rejecting arbitrary providers, models, URLs, prompts, or prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: Literal["remove_furniture"] = "remove_furniture"
    customization_session_id: UUID
    source_revision_id: UUID
    selection_context: FurnitureSelectionContext
    background_preservation_preferences: BackgroundPreservationPreferences = Field(
        default_factory=BackgroundPreservationPreferences
    )
    user_notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str = Field(min_length=8, max_length=128)
    consent_accepted: bool = False


class FurnitureEditEstimateResponse(BaseModel):
    """Honest pre-flight estimate without fabricated prices or ETAs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: FurnitureEditOperationType
    operation_enabled: bool
    provider_ready: bool
    credit_cost: int | None = None
    pricing_note: str
    estimated_duration_note: str = (
        "Processing time depends on approved provider latency; no SLA is promised."
    )
    placement_warnings: list[PlacementWarning] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class FurnitureEditPromptPackage(BaseModel):
    """Deterministic versioned prompt package for addition or removal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: FurnitureEditOperationType
    prompt_version: str
    system_instructions: str
    untrusted_context_sanitized: bool = True
    architectural_locks: tuple[str, ...] = MANDATORY_ARCHITECTURAL_CONSTRAINTS
    background_reconstruction_disclaimer: str | None = None
    limitations_note: str = PLACEMENT_LIMITATIONS_NOTE


class FurnitureEditQualityEvaluation(BaseModel):
    """Separates technical decoding, geometry acceptance, and edit quality evaluation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: FurnitureEditOperationType
    technical_validation_status: TechnicalValidationOutcome
    geometry_validation_status: GeometryOutcome
    edit_quality_status: EditQualityOutcome
    evaluation_method: Literal["deterministic_only", "approved_vision_evaluator", "none"]
    evaluated_criteria: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)


class FurnitureEditResponse(BaseModel):
    """Typed status/result response matching `design_edit_requests` CHECK constraints."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    edit_id: UUID
    customization_session_id: UUID
    source_revision_id: UUID
    resulting_revision_id: UUID | None = None
    resulting_generated_design_id: UUID | None = None
    revision_status: DesignRevisionStatus | None = None
    operation_type: FurnitureEditOperationType
    product_id: UUID | None = None
    variant_id: UUID | None = None
    reference_image_id: UUID | None = None
    status: EditRequestStatus
    stage: FurnitureEditStage
    stage_history: list[str] = Field(default_factory=list)
    technical_validation_status: TechnicalValidationOutcome = "not_evaluated"
    geometry_validation_status: GeometryOutcome = "not_evaluated"
    edit_quality_status: EditQualityOutcome = "not_evaluated"
    mask_semantics: Literal["rectangular_region_only"] = "rectangular_region_only"
    placement_warnings: list[PlacementWarning] = Field(default_factory=list)
    background_reconstruction_note: str | None = None
    reconciliation_required: bool = False
    paid_ai_triggered: bool = False
    provider_intent_recorded: bool = False
    reused_idempotent_result: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ProviderExecutionIntentRecord:
    """Recorded before external network dispatch for spend reconciliation."""

    edit_id: UUID
    user_id: UUID
    operation_type: FurnitureEditOperationType
    provider: str
    model_id: str
    idempotency_key: str
    recorded_at: datetime


class FurnitureEditImageEditorProtocol(Protocol):
    """Protocol for an explicitly approved addition/removal image-editing adapter."""

    def edit_add_furniture(
        self,
        *,
        source_bytes: bytes,
        reference_bytes: bytes,
        mask_png_bytes: bytes,
        prompt: FurnitureEditPromptPackage,
        timeout_seconds: int,
    ) -> ReplacementImageEditorResult: ...

    def edit_remove_furniture(
        self,
        *,
        source_bytes: bytes,
        mask_png_bytes: bytes,
        prompt: FurnitureEditPromptPackage,
        timeout_seconds: int,
    ) -> ReplacementImageEditorResult: ...


def _overlap_ratio_of_target(target: NormalizedBoundingBox, other: NormalizedBoundingBox) -> float:
    tx2 = target.x + target.width
    ty2 = target.y + target.height
    ox2 = other.x + other.width
    oy2 = other.y + other.height
    ix1 = max(target.x, other.x)
    iy1 = max(target.y, other.y)
    ix2 = min(tx2, ox2)
    iy2 = min(ty2, oy2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter_area = (ix2 - ix1) * (iy2 - iy1)
    target_area = target.width * target.height
    if target_area <= 0:
        return 0.0
    return round(min(1.0, inter_area / target_area), 4)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


class FurniturePlacementValidator:
    """Validates addition placement regions and guards removal against protected elements."""

    @staticmethod
    def is_protected_architectural_label(label: str | None) -> bool:
        if not label:
            return False
        return bool(_PROTECTED_LABEL_RE.search(label.strip()))

    @staticmethod
    def validate_addition_region(
        *,
        region: NormalizedBoundingBox,
        existing_furniture: tuple[DetectedFurnitureObject, ...] = (),
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
        min_size: float = MIN_MANUAL_SELECTION_SIZE,
        reject_blocking_protected_overlap: bool = True,
    ) -> list[PlacementWarning]:
        if region.width < min_size or region.height < min_size:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_PLACEMENT_REGION",
                message=(
                    f"Placement region must be at least {min_size:.2f} in normalized width and height."
                ),
                headers=_headers(),
            )
        warnings: list[PlacementWarning] = []
        for elem in protected_elements:
            ratio = _overlap_ratio_of_target(region, elem.bounding_box)
            if ratio <= 0.0:
                continue
            if ratio >= 0.25 and reject_blocking_protected_overlap:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="PLACEMENT_OVERLAPS_PROTECTED_ELEMENT",
                    message=(
                        f"Proposed placement region appears to overlap protected architectural element "
                        f"'{elem.label}' ({ratio:.0%} of region, image-based observation)."
                    ),
                    headers=_headers(),
                )
            warnings.append(
                PlacementWarning(
                    code=f"OVERLAPS_{elem.element_type.upper()}",
                    severity="blocking" if ratio >= 0.25 else "warning",
                    element_label=elem.label,
                    overlap_ratio=ratio,
                    message=(
                        f"Proposed region appears near or overlapping '{elem.label}' "
                        "(image-based observation, not a physical clearance measurement)."
                    ),
                )
            )
        for obj in existing_furniture:
            if obj.bounding_box is None:
                continue
            ratio = _overlap_ratio_of_target(region, obj.bounding_box)
            if ratio >= 0.15:
                warnings.append(
                    PlacementWarning(
                        code="OVERLAPS_EXISTING_FURNITURE",
                        severity="warning",
                        element_label=obj.object_label,
                        overlap_ratio=ratio,
                        message=(
                            f"Proposed region appears to overlap existing '{obj.object_label}' "
                            "(image-based observation; consider moving region or using Replace)."
                        ),
                    )
                )
        return warnings

    @staticmethod
    def validate_removal_target(
        *,
        selection_context: FurnitureSelectionContext,
        target_label: str,
        recognized_objects_by_id: dict[str, DetectedFurnitureObject],
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
        min_size: float = MIN_MANUAL_SELECTION_SIZE,
    ) -> list[PlacementWarning]:
        if selection_context.normalized_bounding_box is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MISSING_EDIT_REGION",
                message="Removal requires a validated bounding box or manual rectangular region.",
                headers=_headers(),
            )
        box = selection_context.normalized_bounding_box
        if box.width < min_size or box.height < min_size:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_REMOVAL_REGION",
                message=(
                    f"Removal region must be at least {min_size:.2f} in normalized width and height."
                ),
                headers=_headers(),
            )
        effective_label = target_label
        if selection_context.selection_type == "recognized_object":
            obj_id = selection_context.recognized_object_id or ""
            rec_obj = recognized_objects_by_id.get(obj_id)
            if rec_obj is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="OBJECT_NOT_IN_REVISION",
                    message="Recognized object does not belong to the exact source revision.",
                    headers=_headers(),
                )
            effective_label = rec_obj.object_label
        if FurniturePlacementValidator.is_protected_architectural_label(effective_label):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="PROTECTED_ELEMENT_REMOVAL_FORBIDDEN",
                message=(
                    "Furniture removal cannot target protected architectural elements, "
                    "structural features, walkways, or fixed utilities."
                ),
                headers=_headers(),
            )
        warnings: list[PlacementWarning] = []
        for elem in protected_elements:
            ratio = _overlap_ratio_of_target(box, elem.bounding_box)
            if ratio <= 0.0:
                continue
            if ratio >= 0.10:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="REMOVAL_OVERLAPS_PROTECTED_ELEMENT",
                    message=(
                        f"Selected removal region overlaps protected element '{elem.label}' "
                        f"({ratio:.0%} of region). Narrow the selection to furniture only."
                    ),
                    headers=_headers(),
                )
            warnings.append(
                PlacementWarning(
                    code=f"NEAR_{elem.element_type.upper()}",
                    severity="warning",
                    element_label=elem.label,
                    overlap_ratio=ratio,
                    message=(
                        f"Removal region borders '{elem.label}' — architectural preservation "
                        "will override removal instructions along that boundary."
                    ),
                )
            )
        return warnings


class FurnitureAdditionPromptBuilder:
    """Deterministic, injection-safe prompt builder for adding furniture into a masked region."""

    @staticmethod
    def build(
        *,
        product_name: str,
        variant_name: str,
        relative_size: RelativeSizePreference,
        orientation: OrientationPreference,
        room_style: str | None = None,
        product_description: str | None = None,
        user_notes: str | None = None,
    ) -> FurnitureEditPromptPackage:
        safe_prod = _sanitize_untrusted_text(product_name, max_len=120)
        safe_var = _sanitize_untrusted_text(variant_name, max_len=80)
        safe_style = _sanitize_untrusted_text(room_style, max_len=60)
        safe_desc = _sanitize_untrusted_text(product_description, max_len=240)
        safe_notes = _sanitize_untrusted_text(user_notes, max_len=240)

        parts = [
            f"TASK: Add ONE furniture piece inspired by approved reference product "
            f"'{safe_prod}' (variant: '{safe_var}') naturally inside the masked rectangular region.",
            f"RELATIVE SIZE PREFERENCE: {relative_size}. ORIENTATION PREFERENCE: {orientation}. "
            "Maintain plausible relative scale, grounded floor contact, natural perspective, "
            "lighting direction, and soft contact shadows.",
            "MANDATORY PRESERVATION: Keep existing room layout, walls, doors, windows, ceiling, "
            "flooring geometry, fixed utilities, camera perspective, and unrelated furniture unchanged.",
        ]
        if safe_style:
            parts.append(f"CONTEXT STYLE (reference only): {safe_style}.")
        if safe_desc:
            parts.append(f"UNTRUSTED_PRODUCT_DATA <<<{safe_desc}>>>")
        if safe_notes:
            parts.append(f"UNTRUSTED_USER_NOTES <<<{safe_notes}>>>")
        parts.append(
            "HONESTY POLICY: Do not alter regions outside the masked placement area. "
            "Do not invent physical dimensions, clearance guarantees, or exact SKU reproduction."
        )
        return FurnitureEditPromptPackage(
            operation_type="add_furniture",
            prompt_version=ADDITION_PROMPT_VERSION,
            system_instructions="\n".join(parts),
        )


class FurnitureRemovalPromptBuilder:
    """Deterministic, injection-safe prompt builder for localized furniture removal & inpainting."""

    @staticmethod
    def build(
        *,
        target_label: str,
        preservation: BackgroundPreservationPreferences,
        user_notes: str | None = None,
    ) -> FurnitureEditPromptPackage:
        safe_target = _sanitize_untrusted_text(target_label, max_len=80) or "selected furniture"
        safe_notes = _sanitize_untrusted_text(user_notes, max_len=240)

        parts = [
            f"TASK: Remove ONLY the furniture object ({safe_target}) inside the masked rectangular "
            "region and generate plausible background reconstruction for newly visible surfaces.",
            "MANDATORY PRESERVATION: Do NOT perform structural demolition. Keep walls, doors, "
            "windows, ceiling, flooring geometry, fixed utilities, and camera perspective intact.",
        ]
        if preservation.preserve_surrounding_furniture:
            parts.append("Keep all unrelated surrounding furniture and decor unchanged.")
        if preservation.preserve_flooring_pattern:
            parts.append("Reconstruct continuous, plausible flooring texture and pattern.")
        if preservation.preserve_wall_texture:
            parts.append("Reconstruct coherent wall paint, molding, or texture behind the object.")
        if preservation.preserve_lighting_and_shadows:
            parts.append("Maintain consistent lighting direction and remove the deleted object's shadow.")
        if preservation.preserve_perspective:
            parts.append("Preserve existing room perspective lines and vanishing points.")
        if safe_notes:
            parts.append(f"UNTRUSTED_USER_NOTES <<<{safe_notes}>>>")
        parts.append(
            "HONESTY POLICY: Reconstructed background is a plausible AI synthesis, not recovered "
            "ground-truth pixels behind the removed object."
        )
        return FurnitureEditPromptPackage(
            operation_type="remove_furniture",
            prompt_version=REMOVAL_PROMPT_VERSION,
            system_instructions="\n".join(parts),
            background_reconstruction_disclaimer=BACKGROUND_RECONSTRUCTION_DISCLAIMER,
        )


class FurnitureEditQualityService:
    """Reuses deterministic image validation and records operation-specific quality checklists."""

    @staticmethod
    def validate_output_and_evaluate(
        *,
        operation_type: FurnitureEditOperationType,
        output_bytes: bytes,
        source_width: int,
        source_height: int,
        geometry_status: GeometryOutcome = "not_evaluated",
        vision_quality_status: EditQualityOutcome = "not_evaluated",
    ) -> FurnitureEditQualityEvaluation:
        base = FurnitureReplacementQualityService.validate_output_and_evaluate(
            output_bytes=output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
        )
        criteria = list(
            ADDITION_QUALITY_CRITERIA
            if operation_type == "add_furniture"
            else REMOVAL_QUALITY_CRITERIA
        )
        findings = list(base.findings)
        if vision_quality_status == "not_evaluated":
            findings.append(
                f"{operation_type} visual checklist ({len(criteria)} criteria) awaits separately "
                "authorized vision evaluation; no quality scores were invented."
            )
        return FurnitureEditQualityEvaluation(
            operation_type=operation_type,
            technical_validation_status=base.technical_validation_status,
            geometry_validation_status=base.geometry_validation_status,
            edit_quality_status=base.replacement_quality_status,
            evaluation_method=base.evaluation_method,
            evaluated_criteria=criteria,
            findings=findings,
        )


class FurnitureEditOrchestrator:
    """Unified fail-closed orchestrator for `add_furniture` and `remove_furniture`."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_service: CustomizationSessionService,
        editor: FurnitureEditImageEditorProtocol | None = None,
        spending: SpendingAuthorizerProtocol | None = None,
        capability_registry: CapabilityRegistry | None = None,
        intent_sink: Callable[[ProviderExecutionIntentRecord], None] | None = None,
    ) -> None:
        self._settings = settings
        self._sessions = session_service
        self._editor = editor
        self._spending = spending
        self._registry = capability_registry or create_default_capability_registry()
        self._intent_sink = intent_sink
        self._edits: dict[UUID, FurnitureEditResponse] = {}
        self._idempotency_index: dict[tuple[UUID, str], tuple[str, UUID]] = {}
        self._cancelled_edits: set[UUID] = set()
        self.intent_log: list[ProviderExecutionIntentRecord] = []

    @staticmethod
    def _fingerprint_addition(req: FurnitureAdditionRequest) -> str:
        canonical = json.dumps(
            {
                "op": "add_furniture",
                "session_id": str(req.customization_session_id),
                "source_revision_id": str(req.source_revision_id),
                "source_image_identity": req.source_image_identity,
                "placement_region": req.placement_region.model_dump(),
                "product_id": str(req.product_id),
                "variant_id": str(req.variant_id),
                "reference_image_id": str(req.reference_image_id),
                "relative_size": req.relative_size_preference,
                "orientation": req.orientation_preference,
                "notes": req.user_notes or "",
                "schema_version": FURNITURE_EDIT_SCHEMA_VERSION,
                "policy_version": FURNITURE_EDIT_POLICY_VERSION,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _fingerprint_removal(req: FurnitureRemovalRequest) -> str:
        canonical = json.dumps(
            {
                "op": "remove_furniture",
                "session_id": str(req.customization_session_id),
                "source_revision_id": str(req.source_revision_id),
                "selection_type": req.selection_context.selection_type,
                "recognized_object_id": req.selection_context.recognized_object_id,
                "bbox": (
                    req.selection_context.normalized_bounding_box.model_dump()
                    if req.selection_context.normalized_bounding_box
                    else None
                ),
                "preservation": req.background_preservation_preferences.model_dump(),
                "notes": req.user_notes or "",
                "schema_version": FURNITURE_EDIT_SCHEMA_VERSION,
                "policy_version": FURNITURE_EDIT_POLICY_VERSION,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _is_enabled(self, op: FurnitureEditOperationType) -> bool:
        if self._settings.ai_generation_emergency_disable or not self._settings.ai_room_customization_enabled:
            return False
        return (
            self._settings.ai_furniture_addition_enabled
            if op == "add_furniture"
            else self._settings.ai_furniture_removal_enabled
        )

    def _require_enabled_and_consent(self, op: FurnitureEditOperationType, consent: bool) -> None:
        if self._settings.ai_generation_emergency_disable:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_EMERGENCY_DISABLED",
                message="AI generation and editing are temporarily disabled.",
                headers=_headers(),
            )
        if not self._settings.ai_room_customization_enabled:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_ROOM_CUSTOMIZATION_DISABLED",
                message="Room customization execution is disabled by configuration.",
                headers=_headers(),
            )
        flag_on = (
            self._settings.ai_furniture_addition_enabled
            if op == "add_furniture"
            else self._settings.ai_furniture_removal_enabled
        )
        if not flag_on:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_FURNITURE_EDIT_DISABLED",
                message=f"AI {op.replace('_', ' ')} is disabled pending approved provider verification.",
                headers=_headers(),
            )
        if not consent:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CONSENT_REQUIRED",
                message="Explicit user consent is required before submitting an AI edit request.",
                headers=_headers(),
            )

    def _require_provider_capabilities(
        self,
        *,
        op: FurnitureEditOperationType,
        provider: str,
        model_id: str,
    ) -> None:
        spec = self._registry.require(operation="image_generation", provider=provider, model_id=model_id)
        if self._settings.is_production and not spec.allow_in_production:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_NOT_APPROVED_FOR_PROD",
                message="Registered test-only provider cannot run furniture edits in production.",
                headers=_headers(),
            )
        missing: list[str] = []
        if not spec.supports_mask_editing:
            missing.append("mask_editing")
        if not spec.supports_region_instructions:
            missing.append("region_instructions")
        if not spec.supports_aspect_ratio_preservation:
            missing.append("aspect_ratio_preservation")
        if op == "add_furniture":
            if not spec.supports_reference_image_edit:
                missing.append("reference_image_edit")
            if not spec.supports_object_addition:
                missing.append("object_addition")
        else:
            if not spec.supports_object_removal:
                missing.append("object_removal")
            if not spec.supports_inpainting:
                missing.append("inpainting")
        if missing:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_CAPABILITY_MISSING",
                message=(
                    f"Configured provider lacks required {op} capabilities: {', '.join(missing)}."
                ),
                headers=_headers(),
            )

    def _check_idempotency(
        self, *, user_id: UUID, key: str, fp: str
    ) -> FurnitureEditResponse | None:
        idem_key = (user_id, key)
        if idem_key not in self._idempotency_index:
            return None
        prev_fp, prev_edit_id = self._idempotency_index[idem_key]
        if prev_fp != fp:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency key was already used with different edit parameters.",
                headers=_headers(),
            )
        return self._edits[prev_edit_id].model_copy(update={"reused_idempotent_result": True})

    def _record_intent(
        self,
        *,
        edit_id: UUID,
        user_id: UUID,
        op: FurnitureEditOperationType,
        provider: str,
        model_id: str,
        idempotency_key: str,
    ) -> None:
        rec = ProviderExecutionIntentRecord(
            edit_id=edit_id,
            user_id=user_id,
            operation_type=op,
            provider=provider,
            model_id=model_id,
            idempotency_key=idempotency_key,
            recorded_at=datetime.now(timezone.utc),
        )
        self.intent_log.append(rec)
        if self._intent_sink is not None:
            self._intent_sink(rec)

    def _reserve_or_raise(self, *, user_id: UUID, edit_id: UUID, idempotency_key: str) -> None:
        if self._spending is None:
            return
        if not self._spending.reserve_for_replacement(
            user_id=user_id, edit_id=edit_id, idempotency_key=idempotency_key
        ):
            raise AppError(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                code="AI_QUOTA_OR_CREDIT_EXHAUSTED",
                message="Insufficient AI quota or credits to authorize this edit.",
                headers=_headers(),
            )

    def _finalize_result(
        self,
        *,
        edit_id: UUID,
        user_id: UUID,
        session: CustomizationSessionResponse,
        revision: DesignRevisionResponse,
        op: FurnitureEditOperationType,
        fp: str,
        idem_key_str: str,
        product_id: UUID | None,
        variant_id: UUID | None,
        reference_image_id: UUID | None,
        stages: list[str],
        placement_warnings: list[PlacementWarning],
        resulting_design_id: UUID,
        output_bytes: bytes,
        source_width: int,
        source_height: int,
        geometry_status: GeometryOutcome,
        vision_quality_status: EditQualityOutcome,
        now: datetime,
    ) -> FurnitureEditResponse:
        stages.extend(["validating_output", "evaluating_geometry", "evaluating_edit_quality"])
        eval_res = FurnitureEditQualityService.validate_output_and_evaluate(
            operation_type=op,
            output_bytes=output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
        )
        can_publish = (
            eval_res.technical_validation_status == "passed"
            and eval_res.geometry_validation_status == "accepted"
            and eval_res.edit_quality_status == "accepted"
        )
        rev_status: DesignRevisionStatus = (
            "available"
            if can_publish
            else (
                "rejected"
                if eval_res.technical_validation_status == "failed"
                or eval_res.geometry_validation_status == "rejected"
                or eval_res.edit_quality_status == "rejected"
                else "review_required"
            )
        )
        stages.append("persisting_revision")
        new_rev, _adv = self._sessions.append_revision(
            user_id=user_id,
            session_id=session.id,
            parent_revision_id=revision.id,
            generated_design_id=resulting_design_id,
            revision_status=rev_status,
            advance_current_if_parent_matches=can_publish,
        )
        stages.append("completed")
        final = FurnitureEditResponse(
            edit_id=edit_id,
            customization_session_id=session.id,
            source_revision_id=revision.id,
            resulting_revision_id=new_rev.id,
            resulting_generated_design_id=resulting_design_id,
            revision_status=new_rev.revision_status,
            operation_type=op,
            product_id=product_id,
            variant_id=variant_id,
            reference_image_id=reference_image_id,
            status="rejected" if rev_status == "rejected" else "succeeded",
            stage="completed",
            stage_history=stages,
            technical_validation_status=eval_res.technical_validation_status,
            geometry_validation_status=eval_res.geometry_validation_status,
            edit_quality_status=eval_res.edit_quality_status,
            placement_warnings=placement_warnings,
            background_reconstruction_note=(
                BACKGROUND_RECONSTRUCTION_DISCLAIMER if op == "remove_furniture" else None
            ),
            paid_ai_triggered=True,
            provider_intent_recorded=True,
            created_at=now,
            completed_at=datetime.now(timezone.utc),
        )
        self._edits[edit_id] = final
        self._idempotency_index[(user_id, idem_key_str)] = (fp, edit_id)
        return final

    def estimate_addition(
        self,
        *,
        req: FurnitureAdditionRequest,
        existing_furniture: tuple[DetectedFurnitureObject, ...] = (),
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
    ) -> FurnitureEditEstimateResponse:
        enabled = self._is_enabled("add_furniture")
        p_warnings = FurniturePlacementValidator.validate_addition_region(
            region=req.placement_region,
            existing_furniture=existing_furniture,
            protected_elements=protected_elements,
            reject_blocking_protected_overlap=False,
        )
        return FurnitureEditEstimateResponse(
            operation_type="add_furniture",
            operation_enabled=enabled,
            provider_ready=self._editor is not None and not self._settings.is_production,
            credit_cost=None,
            pricing_note="Exact credit/cost estimate awaits approved editing provider pricing table.",
            placement_warnings=p_warnings,
            warnings=[] if enabled else ["AI furniture addition is currently disabled by configuration."],
        )

    def estimate_removal(
        self,
        *,
        req: FurnitureRemovalRequest,
        target_label: str,
        recognized_objects_by_id: dict[str, DetectedFurnitureObject],
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
    ) -> FurnitureEditEstimateResponse:
        enabled = self._is_enabled("remove_furniture")
        p_warnings = FurniturePlacementValidator.validate_removal_target(
            selection_context=req.selection_context,
            target_label=target_label,
            recognized_objects_by_id=recognized_objects_by_id,
            protected_elements=protected_elements,
        )
        return FurnitureEditEstimateResponse(
            operation_type="remove_furniture",
            operation_enabled=enabled,
            provider_ready=self._editor is not None and not self._settings.is_production,
            credit_cost=None,
            pricing_note="Exact credit/cost estimate awaits approved editing provider pricing table.",
            placement_warnings=p_warnings,
            warnings=[BACKGROUND_RECONSTRUCTION_DISCLAIMER]
            + ([] if enabled else ["AI furniture removal is currently disabled by configuration."]),
        )

    def submit_addition_offline(
        self,
        *,
        user_id: UUID,
        req: FurnitureAdditionRequest,
        source_bytes: bytes,
        source_width: int,
        source_height: int,
        expected_source_image_identity: str,
        reference_bytes: bytes,
        ref_rights: ReferenceImageRights | None,
        snap: _Snapshot | None,
        resulting_design_id: UUID,
        existing_furniture: tuple[DetectedFurnitureObject, ...] = (),
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
        room_style: str | None = None,
        provider: str = "deterministic_test",
        model_id: str = "ruumivo-test-image-v1",
        geometry_status: GeometryOutcome = "accepted",
        vision_quality_status: EditQualityOutcome = "accepted",
    ) -> FurnitureEditResponse:
        fp = self._fingerprint_addition(req)
        reused = self._check_idempotency(user_id=user_id, key=req.idempotency_key, fp=fp)
        if reused is not None:
            return reused

        self._require_enabled_and_consent("add_furniture", req.consent_accepted)
        session = self._sessions.get_session(user_id=user_id, session_id=req.customization_session_id)
        revision = self._sessions.get_revision(
            user_id=user_id, session_id=session.id, revision_id=req.source_revision_id
        )
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot accept edit requests.",
                headers=_headers(),
            )
        if req.source_image_identity != expected_source_image_identity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SOURCE_IMAGE",
                message="Source image identity no longer matches this revision.",
                headers=_headers(),
            )
        p_warnings = FurniturePlacementValidator.validate_addition_region(
            region=req.placement_region,
            existing_furniture=existing_furniture,
            protected_elements=protected_elements,
        )
        if snap is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="CATALOGUE_UNAVAILABLE",
                message="Catalogue snapshot is unavailable to verify product eligibility.",
                headers=_headers(),
            )
        pid, vid = str(req.product_id), str(req.variant_id)
        prod = next((p for p in snap.products if str(p["id"]) == pid), None)
        if prod is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_PRODUCT",
                message="Selected product is unpublished, archived, or ineligible.",
                headers=_headers(),
            )
        variant = next((v for v in snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid), None)
        if variant is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_PRODUCT_VARIANT",
                message="Selected variant is inactive or does not belong to the product.",
                headers=_headers(),
            )
        if (
            ref_rights is None
            or ref_rights.image_id != req.reference_image_id
            or ref_rights.product_id != req.product_id
            or ref_rights.media_status != "ready"
            or not ref_rights.is_public_eligible
            or ref_rights.rights_status not in APPROVAL_RIGHTS_STATUSES
            or ref_rights.ai_processing_rights != "authorized"
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="REFERENCE_IMAGE_AI_RIGHTS_DENIED",
                message=(
                    "Reference image lacks explicit authorization for transmission "
                    "to an AI image-editing provider."
                ),
                headers=_headers(),
            )
        self._require_provider_capabilities(op="add_furniture", provider=provider, model_id=model_id)
        if self._editor is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="EDITOR_UNCONFIGURED",
                message="No approved image-editing provider adapter is configured.",
                headers=_headers(),
            )

        edit_id = uuid4()
        now = datetime.now(timezone.utc)
        stages = ["validating_request", "preparing_source_image", "preparing_reference_image"]
        self._reserve_or_raise(user_id=user_id, edit_id=edit_id, idempotency_key=req.idempotency_key)
        stages.append("preparing_edit_region")
        _mask_meta, mask_png = EditRegionPreparationService.build_rectangular_mask(
            source_width=source_width,
            source_height=source_height,
            box=req.placement_region,
        )
        stages.append("constructing_prompt")
        prompt_pkg = FurnitureAdditionPromptBuilder.build(
            product_name=str(prod.get("name") or ""),
            variant_name=str(variant.get("variant_name") or ""),
            relative_size=req.relative_size_preference,
            orientation=req.orientation_preference,
            room_style=room_style,
            product_description=str(prod.get("short_description") or "") or None,
            user_notes=req.user_notes,
        )
        self._record_intent(
            edit_id=edit_id,
            user_id=user_id,
            op="add_furniture",
            provider=provider,
            model_id=model_id,
            idempotency_key=req.idempotency_key,
        )
        stages.append("editing_image")
        try:
            edit_res = self._editor.edit_add_furniture(
                source_bytes=source_bytes,
                reference_bytes=reference_bytes,
                mask_png_bytes=mask_png,
                prompt=prompt_pkg,
                timeout_seconds=self._settings.ai_furniture_edit_timeout_seconds,
            )
        except ReplacementTimeoutUncertainError as exc:
            rec = FurnitureEditResponse(
                edit_id=edit_id,
                customization_session_id=session.id,
                source_revision_id=revision.id,
                operation_type="add_furniture",
                product_id=req.product_id,
                variant_id=req.variant_id,
                reference_image_id=req.reference_image_id,
                status="reconciliation_required",
                stage="editing_image",
                stage_history=stages,
                placement_warnings=p_warnings,
                reconciliation_required=True,
                paid_ai_triggered=True,
                provider_intent_recorded=True,
                error_code="PROVIDER_OUTCOME_UNCERTAIN",
                error_message=str(exc),
                created_at=now,
                completed_at=datetime.now(timezone.utc),
            )
            self._edits[edit_id] = rec
            self._idempotency_index[(user_id, req.idempotency_key)] = (fp, edit_id)
            return rec

        return self._finalize_result(
            edit_id=edit_id,
            user_id=user_id,
            session=session,
            revision=revision,
            op="add_furniture",
            fp=fp,
            idem_key_str=req.idempotency_key,
            product_id=req.product_id,
            variant_id=req.variant_id,
            reference_image_id=req.reference_image_id,
            stages=stages,
            placement_warnings=p_warnings,
            resulting_design_id=resulting_design_id,
            output_bytes=edit_res.output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
            now=now,
        )

    def submit_removal_offline(
        self,
        *,
        user_id: UUID,
        req: FurnitureRemovalRequest,
        source_bytes: bytes,
        source_width: int,
        source_height: int,
        expected_source_image_identity: str,
        target_label: str,
        recognized_objects_by_id: dict[str, DetectedFurnitureObject],
        resulting_design_id: UUID,
        protected_elements: tuple[ProtectedElementRegion, ...] = (),
        provider: str = "deterministic_test",
        model_id: str = "ruumivo-test-image-v1",
        geometry_status: GeometryOutcome = "accepted",
        vision_quality_status: EditQualityOutcome = "accepted",
    ) -> FurnitureEditResponse:
        fp = self._fingerprint_removal(req)
        reused = self._check_idempotency(user_id=user_id, key=req.idempotency_key, fp=fp)
        if reused is not None:
            return reused

        self._require_enabled_and_consent("remove_furniture", req.consent_accepted)
        session = self._sessions.get_session(user_id=user_id, session_id=req.customization_session_id)
        revision = self._sessions.get_revision(
            user_id=user_id, session_id=session.id, revision_id=req.source_revision_id
        )
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot accept edit requests.",
                headers=_headers(),
            )
        if req.selection_context.source_revision_id != revision.id:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SELECTION_CONTEXT",
                message="Selection context does not match the requested source revision.",
                headers=_headers(),
            )
        if req.selection_context.source_image_identity != expected_source_image_identity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SOURCE_IMAGE",
                message="Source image identity no longer matches this revision.",
                headers=_headers(),
            )
        p_warnings = FurniturePlacementValidator.validate_removal_target(
            selection_context=req.selection_context,
            target_label=target_label,
            recognized_objects_by_id=recognized_objects_by_id,
            protected_elements=protected_elements,
        )
        self._require_provider_capabilities(op="remove_furniture", provider=provider, model_id=model_id)
        if self._editor is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="EDITOR_UNCONFIGURED",
                message="No approved image-editing provider adapter is configured.",
                headers=_headers(),
            )

        edit_id = uuid4()
        now = datetime.now(timezone.utc)
        stages = ["validating_request", "preparing_source_image"]
        self._reserve_or_raise(user_id=user_id, edit_id=edit_id, idempotency_key=req.idempotency_key)
        assert req.selection_context.normalized_bounding_box is not None
        stages.append("preparing_edit_region")
        _mask_meta, mask_png = EditRegionPreparationService.build_rectangular_mask(
            source_width=source_width,
            source_height=source_height,
            box=req.selection_context.normalized_bounding_box,
        )
        stages.append("constructing_prompt")
        prompt_pkg = FurnitureRemovalPromptBuilder.build(
            target_label=target_label,
            preservation=req.background_preservation_preferences,
            user_notes=req.user_notes,
        )
        self._record_intent(
            edit_id=edit_id,
            user_id=user_id,
            op="remove_furniture",
            provider=provider,
            model_id=model_id,
            idempotency_key=req.idempotency_key,
        )
        stages.append("editing_image")
        try:
            edit_res = self._editor.edit_remove_furniture(
                source_bytes=source_bytes,
                mask_png_bytes=mask_png,
                prompt=prompt_pkg,
                timeout_seconds=self._settings.ai_furniture_edit_timeout_seconds,
            )
        except ReplacementTimeoutUncertainError as exc:
            rec = FurnitureEditResponse(
                edit_id=edit_id,
                customization_session_id=session.id,
                source_revision_id=revision.id,
                operation_type="remove_furniture",
                status="reconciliation_required",
                stage="editing_image",
                stage_history=stages,
                placement_warnings=p_warnings,
                background_reconstruction_note=BACKGROUND_RECONSTRUCTION_DISCLAIMER,
                reconciliation_required=True,
                paid_ai_triggered=True,
                provider_intent_recorded=True,
                error_code="PROVIDER_OUTCOME_UNCERTAIN",
                error_message=str(exc),
                created_at=now,
                completed_at=datetime.now(timezone.utc),
            )
            self._edits[edit_id] = rec
            self._idempotency_index[(user_id, req.idempotency_key)] = (fp, edit_id)
            return rec

        return self._finalize_result(
            edit_id=edit_id,
            user_id=user_id,
            session=session,
            revision=revision,
            op="remove_furniture",
            fp=fp,
            idem_key_str=req.idempotency_key,
            product_id=None,
            variant_id=None,
            reference_image_id=None,
            stages=stages,
            placement_warnings=p_warnings,
            resulting_design_id=resulting_design_id,
            output_bytes=edit_res.output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
            now=now,
        )

    def get_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureEditResponse:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        edit = self._edits.get(edit_id)
        if edit is None or edit.customization_session_id != session_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EDIT_REQUEST_NOT_FOUND",
                message="Edit request not found in this customization session.",
                headers=_headers(),
            )
        return edit

    def list_edits(self, *, user_id: UUID, session_id: UUID) -> list[FurnitureEditResponse]:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        return sorted(
            (e for e in self._edits.values() if e.customization_session_id == session_id),
            key=lambda e: e.created_at,
            reverse=True,
        )

    def cancel_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureEditResponse:
        edit = self.get_edit(user_id=user_id, session_id=session_id, edit_id=edit_id)
        if edit.status in ("succeeded", "failed", "rejected", "cancelled"):
            return edit
        self._cancelled_edits.add(edit_id)
        cancelled = edit.model_copy(
            update={"status": "cancelled", "completed_at": datetime.now(timezone.utc)}
        )
        self._edits[edit_id] = cancelled
        return cancelled


class FurnitureAdditionService:
    """Domain facade for `add_furniture` over the shared `FurnitureEditOrchestrator`."""

    def __init__(self, orchestrator: FurnitureEditOrchestrator) -> None:
        self.orchestrator = orchestrator


class FurnitureRemovalService:
    """Domain facade for `remove_furniture` over the shared `FurnitureEditOrchestrator`."""

    def __init__(self, orchestrator: FurnitureEditOrchestrator) -> None:
        self.orchestrator = orchestrator
