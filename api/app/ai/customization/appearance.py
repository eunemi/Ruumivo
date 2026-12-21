"""AI Furniture Color, Material, Texture, and Finish Customization Engine (PART 14.5).

Strictly scoped to four appearance operations (one per edit request):
  - change_color
  - change_material
  - change_texture
  - change_finish

Reuses existing Room Customization infrastructure without duplicating job, billing,
storage, image-validation, or revision pipelines. Visual appearance presets reference
existing `public.furniture_attribute_definitions` keys (`color`, `material`, `texture`,
`finish`) rather than introducing a duplicate material database.

Zero external AI providers are activated. Zero SAM/OpenCV/ControlNet/PyTorch
dependencies are used — edit masks remain explicitly `rectangular_region_only`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field, field_validator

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
from app.ai.customization.edits import (
    ProviderExecutionIntentRecord,
    _headers,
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
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.media import APPROVAL_RIGHTS_STATUSES

APPEARANCE_SCHEMA_VERSION = "furn-app-v1.0.0"
APPEARANCE_POLICY_VERSION = "app-policy-v1.0.0"
APPEARANCE_PROMPT_VERSION = "app-prompt-v1.0.0"

AppearanceOperationType = Literal[
    "change_color",
    "change_material",
    "change_texture",
    "change_finish",
]
ColorCollection = Literal["neutral", "warm", "cool", "earthy", "pastel", "bold"]
AppearanceQualityOutcome = Literal["accepted", "review_required", "rejected", "not_evaluated"]

APPEARANCE_EDIT_STAGES: tuple[str, ...] = (
    "validating_request",
    "preparing_source_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_appearance",
    "persisting_revision",
    "completed",
)

AppearanceEditStage = Literal[
    "validating_request",
    "preparing_source_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_appearance",
    "persisting_revision",
    "completed",
]

APPEARANCE_QUALITY_CRITERIA: tuple[str, ...] = (
    "requested_appearance_change",
    "texture_and_finish_plausibility",
    "furniture_silhouette_preservation",
    "furniture_position_preservation",
    "preservation_of_unrelated_objects",
    "architectural_consistency",
    "lighting_and_shadow_coherence",
    "absence_of_obvious_visual_artifacts",
)

COLOR_REPRODUCTION_DISCLAIMER = (
    "Digital HEX swatches are illustrative targets only. AI-generated appearance varies "
    "with room lighting, shadows, and surface shading; exact HEX reproduction is not guaranteed."
)
APPEARANCE_LIMITATIONS_NOTE = (
    "Visual appearance customization modifies the rendered image only. It does not guarantee "
    "physical material compatibility, manufacturing feasibility, or actual surface composition."
)

# Reused existing `public.furniture_attribute_definitions.code` conventions (zero duplicate DB).
CATALOGUE_ATTRIBUTE_CODES: dict[AppearanceOperationType, str] = {
    "change_color": "color",
    "change_material": "material",
    "change_texture": "texture",
    "change_finish": "finish",
}

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


@dataclass(frozen=True, slots=True)
class ColorPalettePreset:
    preset_id: str
    label: str
    hex_code: str
    collection: ColorCollection
    is_illustrative_swatch: bool = True


@dataclass(frozen=True, slots=True)
class MaterialOption:
    material_id: str
    label: str
    swatch_hex: str
    attribute_code: str = "material"
    is_illustrative_swatch: bool = True


@dataclass(frozen=True, slots=True)
class TextureOption:
    texture_id: str
    label: str
    attribute_code: str = "texture"
    is_illustrative_swatch: bool = True


@dataclass(frozen=True, slots=True)
class FinishOption:
    finish_id: str
    label: str
    attribute_code: str = "finish"
    is_illustrative_swatch: bool = True


APPROVED_COLOR_PRESETS: tuple[ColorPalettePreset, ...] = (
    ColorPalettePreset("warm-ivory", "Warm Ivory", "#F8F6F0", "neutral"),
    ColorPalettePreset("soft-linen", "Soft Linen", "#E8DFD1", "neutral"),
    ColorPalettePreset("sand-taupe", "Sand Taupe", "#B8A894", "neutral"),
    ColorPalettePreset("charcoal", "Deep Charcoal", "#2C2F2B", "neutral"),
    ColorPalettePreset("terracotta", "Muted Terracotta", "#C58B70", "warm"),
    ColorPalettePreset("mustard-ochre", "Mustard Ochre", "#C1923B", "warm"),
    ColorPalettePreset("slate-blue", "Slate Blue", "#5C6F7E", "cool"),
    ColorPalettePreset("forest-teal", "Forest Teal", "#2E5A54", "cool"),
    ColorPalettePreset("deep-olive", "Deep Olive", "#465442", "earthy"),
    ColorPalettePreset("espresso", "Espresso Bark", "#4A3728", "earthy"),
    ColorPalettePreset("sage-mist", "Sage Mist", "#B7C4B6", "pastel"),
    ColorPalettePreset("dusty-rose", "Dusty Rose", "#C9A6A1", "pastel"),
    ColorPalettePreset("emerald-ink", "Emerald Ink", "#1F4E46", "bold"),
    ColorPalettePreset("burgundy", "Heritage Burgundy", "#6D2E3A", "bold"),
)

MATERIAL_OPTIONS: dict[str, MaterialOption] = {
    "wood": MaterialOption("wood", "Solid Wood", "#8B6240"),
    "engineered_wood": MaterialOption("engineered_wood", "Engineered Wood", "#A07A57"),
    "metal": MaterialOption("metal", "Metal", "#6C7278"),
    "glass": MaterialOption("glass", "Glass", "#C9D8DC"),
    "leather": MaterialOption("leather", "Leather", "#6E4632"),
    "fabric": MaterialOption("fabric", "Fabric", "#C7BEB2"),
    "velvet": MaterialOption("velvet", "Velvet", "#4F5D52"),
    "linen": MaterialOption("linen", "Linen", "#DDD3C2"),
    "cotton": MaterialOption("cotton", "Cotton", "#E5DFD5"),
    "rattan": MaterialOption("rattan", "Rattan", "#BC9463"),
    "cane": MaterialOption("cane", "Cane", "#CAA874"),
    "bamboo": MaterialOption("bamboo", "Bamboo", "#C2A15F"),
}

TEXTURE_OPTIONS: dict[str, TextureOption] = {
    "smooth": TextureOption("smooth", "Smooth"),
    "woven": TextureOption("woven", "Woven"),
    "ribbed": TextureOption("ribbed", "Ribbed"),
    "wood_grain": TextureOption("wood_grain", "Wood Grain"),
    "brushed": TextureOption("brushed", "Brushed"),
    "tufted": TextureOption("tufted", "Tufted"),
    "textured_fabric": TextureOption("textured_fabric", "Textured Fabric"),
}

FINISH_OPTIONS: dict[str, FinishOption] = {
    "matte": FinishOption("matte", "Matte"),
    "satin": FinishOption("satin", "Satin"),
    "glossy": FinishOption("glossy", "Glossy"),
    "natural_wood": FinishOption("natural_wood", "Natural Wood"),
    "walnut": FinishOption("walnut", "Walnut"),
    "oak": FinishOption("oak", "Oak"),
    "painted": FinishOption("painted", "Painted"),
    "brushed_metal": FinishOption("brushed_metal", "Brushed Metal"),
}

_WOOD_MATS = frozenset({"wood", "engineered_wood"})
_FABRIC_MATS = frozenset({"fabric", "velvet", "linen", "cotton"})
_NATURAL_WEAVE_MATS = frozenset({"rattan", "cane", "bamboo"})

# Explicit category-family compatibility map (defaults conservatively if category unknown).
CATEGORY_COMPATIBLE_MATERIALS: dict[str, frozenset[str]] = {
    "sofa": _FABRIC_MATS | {"leather", "wood", "engineered_wood", "metal", "rattan", "cane"},
    "armchair": _FABRIC_MATS | {"leather", "wood", "metal", "rattan", "cane", "bamboo"},
    "chair": _FABRIC_MATS | {"leather", "wood", "engineered_wood", "metal", "rattan", "cane", "bamboo"},
    "bed": _FABRIC_MATS | {"leather", "wood", "engineered_wood", "metal", "rattan", "cane"},
    "table": _WOOD_MATS | {"metal", "glass", "rattan", "cane", "bamboo"},
    "coffee_table": _WOOD_MATS | {"metal", "glass", "rattan", "cane", "bamboo"},
    "dining_table": _WOOD_MATS | {"metal", "glass"},
    "desk": _WOOD_MATS | {"metal", "glass"},
    "cabinet": _WOOD_MATS | {"metal", "glass", "rattan", "cane"},
    "wardrobe": _WOOD_MATS | {"metal", "glass", "rattan", "cane"},
    "shelving": _WOOD_MATS | {"metal", "glass", "bamboo"},
    "lamp": _NATURAL_WEAVE_MATS | {"metal", "glass", "wood", "fabric", "linen", "cotton"},
    "lighting": _NATURAL_WEAVE_MATS | {"metal", "glass", "wood", "fabric", "linen", "cotton"},
}

MATERIAL_COMPATIBLE_TEXTURES: dict[str, frozenset[str]] = {
    "wood": frozenset({"smooth", "wood_grain", "ribbed"}),
    "engineered_wood": frozenset({"smooth", "wood_grain", "ribbed"}),
    "metal": frozenset({"smooth", "brushed", "ribbed"}),
    "glass": frozenset({"smooth", "ribbed"}),
    "leather": frozenset({"smooth", "tufted", "textured_fabric"}),
    "fabric": frozenset({"smooth", "woven", "tufted", "textured_fabric", "ribbed"}),
    "velvet": frozenset({"smooth", "tufted", "ribbed", "textured_fabric"}),
    "linen": frozenset({"woven", "textured_fabric", "smooth", "tufted"}),
    "cotton": frozenset({"woven", "textured_fabric", "smooth", "tufted"}),
    "rattan": frozenset({"woven", "ribbed"}),
    "cane": frozenset({"woven", "ribbed"}),
    "bamboo": frozenset({"woven", "smooth", "ribbed"}),
}

MATERIAL_COMPATIBLE_FINISHES: dict[str, frozenset[str]] = {
    "wood": frozenset({"matte", "satin", "glossy", "natural_wood", "walnut", "oak", "painted"}),
    "engineered_wood": frozenset({"matte", "satin", "glossy", "natural_wood", "walnut", "oak", "painted"}),
    "metal": frozenset({"matte", "satin", "glossy", "painted", "brushed_metal"}),
    "glass": frozenset({"glossy", "matte"}),
    "leather": frozenset({"matte", "satin"}),
    "fabric": frozenset({"matte"}),
    "velvet": frozenset({"matte", "satin"}),
    "linen": frozenset({"matte"}),
    "cotton": frozenset({"matte"}),
    "rattan": frozenset({"matte", "satin", "natural_wood"}),
    "cane": frozenset({"matte", "satin", "natural_wood"}),
    "bamboo": frozenset({"matte", "satin", "natural_wood"}),
}


class AppearancePreservationPreferences(BaseModel):
    """Shape, geometry, and lighting locks preventing appearance edits from redesigning objects."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preserve_silhouette: bool = True
    preserve_dimensions: bool = True
    preserve_position_and_orientation: bool = True
    preserve_unrelated_objects: bool = True
    preserve_lighting_and_reflections: bool = True


class _AppearanceRequestBase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    customization_session_id: UUID
    source_revision_id: UUID
    selection_context: FurnitureSelectionContext
    reference_image_id: UUID | None = None
    furniture_category_hint: str | None = Field(default=None, max_length=60)
    preservation_preferences: AppearancePreservationPreferences = Field(
        default_factory=AppearancePreservationPreferences
    )
    user_notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str = Field(min_length=8, max_length=128)
    consent_accepted: bool = False


class ColorAppearanceEditRequest(_AppearanceRequestBase):
    operation_type: Literal["change_color"] = "change_color"
    target_color_hex: str = Field(min_length=7, max_length=7)
    color_collection: ColorCollection | None = None
    palette_preset_id: str | None = Field(default=None, max_length=60)

    @field_validator("target_color_hex")
    @classmethod
    def _validate_hex(cls, value: str) -> str:
        cleaned = value.strip()
        if not _HEX_RE.match(cleaned):
            raise ValueError("target_color_hex must be a valid 6-digit hex color (#RRGGBB).")
        return cleaned.upper()


class MaterialAppearanceEditRequest(_AppearanceRequestBase):
    operation_type: Literal["change_material"] = "change_material"
    target_material_id: str = Field(min_length=2, max_length=40)


class TextureAppearanceEditRequest(_AppearanceRequestBase):
    operation_type: Literal["change_texture"] = "change_texture"
    target_texture_id: str = Field(min_length=2, max_length=40)
    source_material_id: str | None = Field(default=None, max_length=40)


class FinishAppearanceEditRequest(_AppearanceRequestBase):
    operation_type: Literal["change_finish"] = "change_finish"
    target_finish_id: str = Field(min_length=2, max_length=40)
    source_material_id: str | None = Field(default=None, max_length=40)


FurnitureAppearanceEditRequest = Annotated[
    ColorAppearanceEditRequest
    | MaterialAppearanceEditRequest
    | TextureAppearanceEditRequest
    | FinishAppearanceEditRequest,
    Field(discriminator="operation_type"),
]


class AppearanceEditEstimateResponse(BaseModel):
    """Honest pre-flight estimate without fabricated prices, ETAs, or color guarantees."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: AppearanceOperationType
    operation_enabled: bool
    provider_ready: bool
    credit_cost: int | None = None
    pricing_note: str
    estimated_duration_note: str = (
        "Processing time depends on approved provider latency; no SLA is promised."
    )
    limitations_note: str = APPEARANCE_LIMITATIONS_NOTE
    color_disclaimer: str | None = None
    warnings: list[str] = Field(default_factory=list)


class AppearancePromptPackage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: AppearanceOperationType
    prompt_version: str = APPEARANCE_PROMPT_VERSION
    system_instructions: str
    untrusted_context_sanitized: bool = True
    architectural_locks: tuple[str, ...] = MANDATORY_ARCHITECTURAL_CONSTRAINTS
    limitations_note: str = APPEARANCE_LIMITATIONS_NOTE
    color_disclaimer: str | None = None


class AppearanceQualityEvaluation(BaseModel):
    """Separates technical decoding, geometry acceptance, and appearance quality."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: AppearanceOperationType
    technical_validation_status: TechnicalValidationOutcome
    geometry_validation_status: GeometryOutcome
    appearance_quality_status: AppearanceQualityOutcome
    evaluation_method: Literal["deterministic_only", "approved_vision_evaluator", "none"]
    evaluated_criteria: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)


class FurnitureAppearanceEditResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    edit_id: UUID
    customization_session_id: UUID
    source_revision_id: UUID
    resulting_revision_id: UUID | None = None
    resulting_generated_design_id: UUID | None = None
    revision_status: DesignRevisionStatus | None = None
    operation_type: AppearanceOperationType
    requested_value_label: str
    target_color_hex: str | None = None
    target_material_id: str | None = None
    target_texture_id: str | None = None
    target_finish_id: str | None = None
    catalogue_attribute_code: str
    status: EditRequestStatus
    stage: AppearanceEditStage
    stage_history: list[str] = Field(default_factory=list)
    technical_validation_status: TechnicalValidationOutcome = "not_evaluated"
    geometry_validation_status: GeometryOutcome = "not_evaluated"
    appearance_quality_status: AppearanceQualityOutcome = "not_evaluated"
    mask_semantics: Literal["rectangular_region_only"] = "rectangular_region_only"
    color_disclaimer: str | None = None
    limitations_note: str = APPEARANCE_LIMITATIONS_NOTE
    reconciliation_required: bool = False
    paid_ai_triggered: bool = False
    provider_intent_recorded: bool = False
    reused_idempotent_result: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class AppearanceImageEditorProtocol(Protocol):
    """Protocol for an explicitly approved localized appearance-editing provider."""

    def edit_appearance(
        self,
        *,
        operation_type: AppearanceOperationType,
        source_bytes: bytes,
        mask_png_bytes: bytes,
        reference_bytes: bytes | None,
        prompt: AppearancePromptPackage,
        timeout_seconds: int,
    ) -> ReplacementImageEditorResult: ...


def _normalize_category_key(raw: str | None) -> str | None:
    if not raw:
        return None
    norm = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    return norm or None


class MaterialCompatibilityService:
    """Enforces category/material/texture/finish compatibility without duplicating DB tables."""

    @staticmethod
    def validate_material(material_id: str, *, category_hint: str | None = None) -> MaterialOption:
        key = material_id.strip().lower()
        opt = MATERIAL_OPTIONS.get(key)
        if opt is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNKNOWN_MATERIAL_OPTION",
                message=f"Unsupported visual material option: '{material_id}'.",
                headers=_headers(),
            )
        cat_key = _normalize_category_key(category_hint)
        if cat_key and cat_key in CATEGORY_COMPATIBLE_MATERIALS:
            allowed = CATEGORY_COMPATIBLE_MATERIALS[cat_key]
            if key not in allowed:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INCOMPATIBLE_MATERIAL_CATEGORY",
                    message=(
                        f"Material '{opt.label}' is not listed as visually compatible with "
                        f"category '{category_hint}'."
                    ),
                    headers=_headers(),
                )
        return opt

    @staticmethod
    def validate_texture(texture_id: str, *, material_id: str | None = None) -> TextureOption:
        key = texture_id.strip().lower()
        opt = TEXTURE_OPTIONS.get(key)
        if opt is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNKNOWN_TEXTURE_OPTION",
                message=f"Unsupported visual texture option: '{texture_id}'.",
                headers=_headers(),
            )
        if material_id:
            mat_key = material_id.strip().lower()
            if mat_key not in MATERIAL_OPTIONS:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="UNKNOWN_MATERIAL_OPTION",
                    message=f"Unknown material context: '{material_id}'.",
                    headers=_headers(),
                )
            if key not in MATERIAL_COMPATIBLE_TEXTURES.get(mat_key, frozenset()):
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INCOMPATIBLE_MATERIAL_TEXTURE",
                    message=(
                        f"Texture '{opt.label}' is incompatible with material "
                        f"'{MATERIAL_OPTIONS[mat_key].label}'."
                    ),
                    headers=_headers(),
                )
        return opt

    @staticmethod
    def validate_finish(finish_id: str, *, material_id: str | None = None) -> FinishOption:
        key = finish_id.strip().lower()
        opt = FINISH_OPTIONS.get(key)
        if opt is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNKNOWN_FINISH_OPTION",
                message=f"Unsupported visual finish option: '{finish_id}'.",
                headers=_headers(),
            )
        if material_id:
            mat_key = material_id.strip().lower()
            if mat_key not in MATERIAL_OPTIONS:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="UNKNOWN_MATERIAL_OPTION",
                    message=f"Unknown material context: '{material_id}'.",
                    headers=_headers(),
                )
            if key not in MATERIAL_COMPATIBLE_FINISHES.get(mat_key, frozenset()):
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INCOMPATIBLE_MATERIAL_FINISH",
                    message=(
                        f"Finish '{opt.label}' is incompatible with material "
                        f"'{MATERIAL_OPTIONS[mat_key].label}'."
                    ),
                    headers=_headers(),
                )
        return opt


class FurnitureAppearanceValidator:
    """Enforces ownership, staleness, compatibility, reference rights, capabilities, and consent."""

    @staticmethod
    def fingerprint(req: FurnitureAppearanceEditRequest) -> str:
        payload: dict[str, object] = {
            "op": req.operation_type,
            "session_id": str(req.customization_session_id),
            "source_revision_id": str(req.source_revision_id),
            "selection_type": req.selection_context.selection_type,
            "recognized_object_id": req.selection_context.recognized_object_id,
            "bbox": (
                req.selection_context.normalized_bounding_box.model_dump()
                if req.selection_context.normalized_bounding_box
                else None
            ),
            "reference_image_id": str(req.reference_image_id) if req.reference_image_id else None,
            "category_hint": req.furniture_category_hint or "",
            "preservation": req.preservation_preferences.model_dump(),
            "notes": req.user_notes or "",
            "schema_version": APPEARANCE_SCHEMA_VERSION,
            "policy_version": APPEARANCE_POLICY_VERSION,
        }
        if isinstance(req, ColorAppearanceEditRequest):
            payload["target_color_hex"] = req.target_color_hex
            payload["palette_preset_id"] = req.palette_preset_id or ""
        elif isinstance(req, MaterialAppearanceEditRequest):
            payload["target_material_id"] = req.target_material_id
        elif isinstance(req, TextureAppearanceEditRequest):
            payload["target_texture_id"] = req.target_texture_id
            payload["source_material_id"] = req.source_material_id or ""
        else:
            payload["target_finish_id"] = req.target_finish_id
            payload["source_material_id"] = req.source_material_id or ""
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def resolve_label(req: FurnitureAppearanceEditRequest) -> str:
        if isinstance(req, ColorAppearanceEditRequest):
            if req.palette_preset_id:
                preset = next((p for p in APPROVED_COLOR_PRESETS if p.preset_id == req.palette_preset_id), None)
                if preset is not None and preset.hex_code.upper() == req.target_color_hex:
                    return f"{preset.label} ({req.target_color_hex})"
            return req.target_color_hex
        if isinstance(req, MaterialAppearanceEditRequest):
            return MaterialCompatibilityService.validate_material(
                req.target_material_id, category_hint=req.furniture_category_hint
            ).label
        if isinstance(req, TextureAppearanceEditRequest):
            return MaterialCompatibilityService.validate_texture(
                req.target_texture_id, material_id=req.source_material_id
            ).label
        return MaterialCompatibilityService.validate_finish(
            req.target_finish_id, material_id=req.source_material_id
        ).label

    @staticmethod
    def is_enabled(op: AppearanceOperationType, settings: Settings) -> bool:
        if settings.ai_generation_emergency_disable or not settings.ai_room_customization_enabled:
            return False
        flag_map = {
            "change_color": settings.ai_furniture_color_enabled,
            "change_material": settings.ai_furniture_material_enabled,
            "change_texture": settings.ai_furniture_texture_enabled,
            "change_finish": settings.ai_furniture_finish_enabled,
        }
        return bool(flag_map[op])

    @staticmethod
    def validate_for_execution(
        *,
        user_id: UUID,
        session: CustomizationSessionResponse,
        revision: DesignRevisionResponse,
        expected_source_image_identity: str,
        req: FurnitureAppearanceEditRequest,
        settings: Settings,
        ref_rights: ReferenceImageRights | None,
        provider: str,
        model_id: str,
        capability_registry: CapabilityRegistry | None = None,
    ) -> str:
        if settings.ai_generation_emergency_disable:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_EMERGENCY_DISABLED",
                message="AI generation and appearance editing are temporarily disabled.",
                headers=_headers(),
            )
        if not FurnitureAppearanceValidator.is_enabled(req.operation_type, settings):
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_APPEARANCE_EDIT_DISABLED",
                message=(
                    f"AI {req.operation_type.replace('_', ' ')} is disabled pending "
                    "approved editing provider verification."
                ),
                headers=_headers(),
            )
        if not req.consent_accepted:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CONSENT_REQUIRED",
                message="Explicit user consent is required before submitting an appearance edit.",
                headers=_headers(),
            )
        if session.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SESSION_NOT_FOUND",
                message="Customization session not found.",
                headers=_headers(),
            )
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot accept edit requests.",
                headers=_headers(),
            )
        if revision.customization_session_id != session.id or req.source_revision_id != revision.id:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_SOURCE_REVISION",
                message="Source revision does not belong to this customization session.",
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
        if (
            req.selection_context.selection_type == "recognized_object"
            and revision.recognition_state in ("invalidated", "refresh_required")
        ):
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_RECOGNITION_COORDINATES",
                message="Recognized furniture coordinates are invalidated on this revision; refresh before editing.",
                headers=_headers(),
            )
        box = req.selection_context.normalized_bounding_box
        if box is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MISSING_EDIT_REGION",
                message="Appearance customization requires a validated bounding box or manual region.",
                headers=_headers(),
            )
        if box.width < MIN_MANUAL_SELECTION_SIZE or box.height < MIN_MANUAL_SELECTION_SIZE:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_EDIT_REGION",
                message=f"Edit region must be at least {MIN_MANUAL_SELECTION_SIZE:.2f} normalized width and height.",
                headers=_headers(),
            )

        # Compatibility validation (raises 400 on unknown or incompatible combinations).
        resolved_label = FurnitureAppearanceValidator.resolve_label(req)

        # Optional reference image requires explicit AI processing rights (display-only rejected).
        if req.reference_image_id is not None:
            if (
                ref_rights is None
                or ref_rights.image_id != req.reference_image_id
                or ref_rights.media_status != "ready"
                or not ref_rights.is_public_eligible
                or ref_rights.rights_status not in APPROVAL_RIGHTS_STATUSES
                or ref_rights.ai_processing_rights != "authorized"
            ):
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="REFERENCE_IMAGE_AI_RIGHTS_DENIED",
                    message=(
                        "Reference swatch/material image lacks explicit authorization for "
                        "transmission to an AI editing provider."
                    ),
                    headers=_headers(),
                )

        # Provider capability verification (zero fallback to unrelated text-to-image).
        reg = capability_registry or create_default_capability_registry()
        spec = reg.require(operation="image_generation", provider=provider, model_id=model_id)
        if settings.is_production and not spec.allow_in_production:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_NOT_APPROVED_FOR_PROD",
                message="Registered test-only provider cannot run appearance edits in production.",
                headers=_headers(),
            )
        missing: list[str] = []
        if not spec.supports_mask_editing:
            missing.append("mask_editing")
        if not spec.supports_localized_appearance_edit:
            missing.append("localized_appearance_edit")
        if not spec.supports_aspect_ratio_preservation:
            missing.append("aspect_ratio_preservation")
        if req.operation_type == "change_color" and not spec.supports_color_conditioning:
            missing.append("color_conditioning")
        if req.operation_type == "change_material" and not spec.supports_material_reference_conditioning:
            missing.append("material_reference_conditioning")
        if req.operation_type == "change_texture" and not spec.supports_texture_editing:
            missing.append("texture_editing")
        if req.operation_type == "change_finish" and not spec.supports_finish_editing:
            missing.append("finish_editing")
        if missing:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_CAPABILITY_MISSING",
                message=(
                    f"Configured provider lacks required {req.operation_type} capabilities: "
                    f"{', '.join(missing)}."
                ),
                headers=_headers(),
            )
        return resolved_label


class FurnitureAppearancePromptBuilder:
    """Deterministic, injection-safe prompt builder preserving furniture silhouette & architecture."""

    @staticmethod
    def build(
        *,
        req: FurnitureAppearanceEditRequest,
        target_label: str,
        resolved_value_label: str,
    ) -> AppearancePromptPackage:
        safe_target = _sanitize_untrusted_text(target_label, max_len=80) or "selected furniture"
        safe_value = _sanitize_untrusted_text(resolved_value_label, max_len=100)
        safe_notes = _sanitize_untrusted_text(req.user_notes, max_len=240)
        prop_name = CATALOGUE_ATTRIBUTE_CODES[req.operation_type]

        parts = [
            f"TASK: Modify ONLY the visual {prop_name} of the furniture ({safe_target}) inside the "
            f"masked rectangular region to approximate '{safe_value}'.",
            "STRICT OBJECT PRESERVATION: Do NOT replace the furniture with a different design. "
            "Preserve exact furniture shape, silhouette, relative dimensions, position, and orientation.",
            "LIGHTING & MATERIAL REALISM: Render consistent material shading, natural texture scale, "
            "realistic lighting, soft contact shadows, and surface reflections matching the room.",
            "MANDATORY PRESERVATION: Keep walls, doors, windows, ceiling, flooring geometry, "
            "fixed utilities, camera perspective, and all unrelated furniture/decor unchanged.",
        ]
        if safe_notes:
            parts.append(f"UNTRUSTED_USER_NOTES <<<{safe_notes}>>>")
        parts.append(
            "HONESTY POLICY: Treat target color/material/texture/finish as an approximate visual "
            "request only; do not alter regions outside the masked area."
        )
        return AppearancePromptPackage(
            operation_type=req.operation_type,
            system_instructions="\n".join(parts),
            color_disclaimer=(
                COLOR_REPRODUCTION_DISCLAIMER if req.operation_type == "change_color" else None
            ),
        )


class FurnitureAppearanceQualityService:
    """Separates deterministic checks from visual appearance & silhouette evaluation."""

    @staticmethod
    def validate_output_and_evaluate(
        *,
        operation_type: AppearanceOperationType,
        output_bytes: bytes,
        source_width: int,
        source_height: int,
        geometry_status: GeometryOutcome = "not_evaluated",
        vision_quality_status: AppearanceQualityOutcome = "not_evaluated",
    ) -> AppearanceQualityEvaluation:
        base = FurnitureReplacementQualityService.validate_output_and_evaluate(
            output_bytes=output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
        )
        findings = list(base.findings)
        if vision_quality_status == "not_evaluated":
            findings.append(
                f"{operation_type} visual evaluation ({len(APPEARANCE_QUALITY_CRITERIA)} criteria) "
                "awaits separately authorized vision evaluation; zero accuracy scores were invented."
            )
        return AppearanceQualityEvaluation(
            operation_type=operation_type,
            technical_validation_status=base.technical_validation_status,
            geometry_validation_status=base.geometry_validation_status,
            appearance_quality_status=base.replacement_quality_status,
            evaluation_method=base.evaluation_method,
            evaluated_criteria=list(APPEARANCE_QUALITY_CRITERIA),
            findings=findings,
        )


class FurnitureAppearanceOrchestrator:
    """Unified fail-closed orchestrator for color, material, texture & finish edits."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_service: CustomizationSessionService,
        editor: AppearanceImageEditorProtocol | None = None,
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
        self._edits: dict[UUID, FurnitureAppearanceEditResponse] = {}
        self._idempotency_index: dict[tuple[UUID, str], tuple[str, UUID]] = {}
        self._cancelled_edits: set[UUID] = set()
        self.intent_log: list[ProviderExecutionIntentRecord] = []

    def estimate(self, *, req: FurnitureAppearanceEditRequest) -> AppearanceEditEstimateResponse:
        # Compatibility validation runs offline with zero paid AI calls.
        FurnitureAppearanceValidator.resolve_label(req)
        enabled = FurnitureAppearanceValidator.is_enabled(req.operation_type, self._settings)
        return AppearanceEditEstimateResponse(
            operation_type=req.operation_type,
            operation_enabled=enabled,
            provider_ready=self._editor is not None and not self._settings.is_production,
            credit_cost=None,
            pricing_note="Exact credit/cost estimate awaits approved editing provider pricing table.",
            color_disclaimer=(
                COLOR_REPRODUCTION_DISCLAIMER if req.operation_type == "change_color" else None
            ),
            warnings=(
                []
                if enabled
                else [f"AI {req.operation_type.replace('_', ' ')} is currently disabled by configuration."]
            ),
        )

    def submit_offline(
        self,
        *,
        user_id: UUID,
        req: FurnitureAppearanceEditRequest,
        source_bytes: bytes,
        source_width: int,
        source_height: int,
        expected_source_image_identity: str,
        target_label: str,
        resulting_design_id: UUID,
        reference_bytes: bytes | None = None,
        ref_rights: ReferenceImageRights | None = None,
        provider: str = "deterministic_test",
        model_id: str = "ruumivo-test-image-v1",
        geometry_status: GeometryOutcome = "accepted",
        vision_quality_status: AppearanceQualityOutcome = "accepted",
    ) -> FurnitureAppearanceEditResponse:
        fp = FurnitureAppearanceValidator.fingerprint(req)
        idem_key = (user_id, req.idempotency_key)
        if idem_key in self._idempotency_index:
            prev_fp, prev_id = self._idempotency_index[idem_key]
            if prev_fp != fp:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="IDEMPOTENCY_KEY_CONFLICT",
                    message="Idempotency key was already used with different appearance parameters.",
                    headers=_headers(),
                )
            return self._edits[prev_id].model_copy(update={"reused_idempotent_result": True})

        session = self._sessions.get_session(user_id=user_id, session_id=req.customization_session_id)
        revision = self._sessions.get_revision(
            user_id=user_id, session_id=session.id, revision_id=req.source_revision_id
        )
        resolved_label = FurnitureAppearanceValidator.validate_for_execution(
            user_id=user_id,
            session=session,
            revision=revision,
            expected_source_image_identity=expected_source_image_identity,
            req=req,
            settings=self._settings,
            ref_rights=ref_rights,
            provider=provider,
            model_id=model_id,
            capability_registry=self._registry,
        )
        if self._editor is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="EDITOR_UNCONFIGURED",
                message="No approved appearance-editing provider adapter is configured.",
                headers=_headers(),
            )

        edit_id = uuid4()
        now = datetime.now(timezone.utc)
        stages = ["validating_request", "preparing_source_image"]
        if self._spending is not None and not self._spending.reserve_for_replacement(
            user_id=user_id, edit_id=edit_id, idempotency_key=req.idempotency_key
        ):
            raise AppError(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                code="AI_QUOTA_OR_CREDIT_EXHAUSTED",
                message="Insufficient AI quota or credits to authorize this appearance edit.",
                headers=_headers(),
            )

        assert req.selection_context.normalized_bounding_box is not None
        stages.append("preparing_edit_region")
        _mask_meta, mask_png = EditRegionPreparationService.build_rectangular_mask(
            source_width=source_width,
            source_height=source_height,
            box=req.selection_context.normalized_bounding_box,
        )
        stages.append("constructing_prompt")
        prompt_pkg = FurnitureAppearancePromptBuilder.build(
            req=req, target_label=target_label, resolved_value_label=resolved_label
        )
        intent = ProviderExecutionIntentRecord(
            edit_id=edit_id,
            user_id=user_id,
            operation_type=req.operation_type,
            provider=provider,
            model_id=model_id,
            idempotency_key=req.idempotency_key,
            recorded_at=datetime.now(timezone.utc),
        )
        # Store exact appearance intent metadata safely without reusing add/remove literal.
        self.intent_log.append(intent)
        if self._intent_sink is not None:
            self._intent_sink(intent)

        stages.append("editing_image")
        try:
            edit_res = self._editor.edit_appearance(
                operation_type=req.operation_type,
                source_bytes=source_bytes,
                mask_png_bytes=mask_png,
                reference_bytes=reference_bytes,
                prompt=prompt_pkg,
                timeout_seconds=self._settings.ai_appearance_edit_timeout_seconds,
            )
        except ReplacementTimeoutUncertainError as exc:
            rec = FurnitureAppearanceEditResponse(
                edit_id=edit_id,
                customization_session_id=session.id,
                source_revision_id=revision.id,
                operation_type=req.operation_type,
                requested_value_label=resolved_label,
                target_color_hex=req.target_color_hex if isinstance(req, ColorAppearanceEditRequest) else None,
                target_material_id=req.target_material_id if isinstance(req, MaterialAppearanceEditRequest) else None,
                target_texture_id=req.target_texture_id if isinstance(req, TextureAppearanceEditRequest) else None,
                target_finish_id=req.target_finish_id if isinstance(req, FinishAppearanceEditRequest) else None,
                catalogue_attribute_code=CATALOGUE_ATTRIBUTE_CODES[req.operation_type],
                status="reconciliation_required",
                stage="editing_image",
                stage_history=stages,
                color_disclaimer=COLOR_REPRODUCTION_DISCLAIMER if req.operation_type == "change_color" else None,
                reconciliation_required=True,
                paid_ai_triggered=True,
                provider_intent_recorded=True,
                error_code="PROVIDER_OUTCOME_UNCERTAIN",
                error_message=str(exc),
                created_at=now,
                completed_at=datetime.now(timezone.utc),
            )
            self._edits[edit_id] = rec
            self._idempotency_index[idem_key] = (fp, edit_id)
            return rec

        stages.extend(["validating_output", "evaluating_geometry", "evaluating_appearance"])
        eval_res = FurnitureAppearanceQualityService.validate_output_and_evaluate(
            operation_type=req.operation_type,
            output_bytes=edit_res.output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
        )
        can_publish = (
            eval_res.technical_validation_status == "passed"
            and eval_res.geometry_validation_status == "accepted"
            and eval_res.appearance_quality_status == "accepted"
        )
        rev_status: DesignRevisionStatus = (
            "available"
            if can_publish
            else (
                "rejected"
                if eval_res.technical_validation_status == "failed"
                or eval_res.geometry_validation_status == "rejected"
                or eval_res.appearance_quality_status == "rejected"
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
        final = FurnitureAppearanceEditResponse(
            edit_id=edit_id,
            customization_session_id=session.id,
            source_revision_id=revision.id,
            resulting_revision_id=new_rev.id,
            resulting_generated_design_id=resulting_design_id,
            revision_status=new_rev.revision_status,
            operation_type=req.operation_type,
            requested_value_label=resolved_label,
            target_color_hex=req.target_color_hex if isinstance(req, ColorAppearanceEditRequest) else None,
            target_material_id=req.target_material_id if isinstance(req, MaterialAppearanceEditRequest) else None,
            target_texture_id=req.target_texture_id if isinstance(req, TextureAppearanceEditRequest) else None,
            target_finish_id=req.target_finish_id if isinstance(req, FinishAppearanceEditRequest) else None,
            catalogue_attribute_code=CATALOGUE_ATTRIBUTE_CODES[req.operation_type],
            status="rejected" if rev_status == "rejected" else "succeeded",
            stage="completed",
            stage_history=stages,
            technical_validation_status=eval_res.technical_validation_status,
            geometry_validation_status=eval_res.geometry_validation_status,
            appearance_quality_status=eval_res.appearance_quality_status,
            color_disclaimer=COLOR_REPRODUCTION_DISCLAIMER if req.operation_type == "change_color" else None,
            paid_ai_triggered=True,
            provider_intent_recorded=True,
            created_at=now,
            completed_at=datetime.now(timezone.utc),
        )
        self._edits[edit_id] = final
        self._idempotency_index[idem_key] = (fp, edit_id)
        return final

    def get_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureAppearanceEditResponse:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        rec = self._edits.get(edit_id)
        if rec is None or rec.customization_session_id != session_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EDIT_REQUEST_NOT_FOUND",
                message="Edit request not found in this customization session.",
                headers=_headers(),
            )
        return rec

    def list_edits(self, *, user_id: UUID, session_id: UUID) -> list[FurnitureAppearanceEditResponse]:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        return sorted(
            (e for e in self._edits.values() if e.customization_session_id == session_id),
            key=lambda e: e.created_at,
            reverse=True,
        )

    def cancel_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureAppearanceEditResponse:
        rec = self.get_edit(user_id=user_id, session_id=session_id, edit_id=edit_id)
        if rec.status in ("succeeded", "failed", "rejected", "cancelled"):
            return rec
        self._cancelled_edits.add(edit_id)
        updated = rec.model_copy(update={"status": "cancelled", "completed_at": datetime.now(timezone.utc)})
        self._edits[edit_id] = updated
        return updated


class FurnitureAppearanceService:
    """Domain facade over `FurnitureAppearanceOrchestrator` for endpoints & workers."""

    def __init__(self, orchestrator: FurnitureAppearanceOrchestrator) -> None:
        self.orchestrator = orchestrator
