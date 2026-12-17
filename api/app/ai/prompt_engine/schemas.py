"""Versioned Pydantic schemas for design preferences, design plans, conflicts, and prompt packages."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.ai.contracts import AllowedImageMime
from app.ai.room_understanding.schemas import (
    ROOM_ANALYSIS_SCHEMA_VERSION,
    MandatoryPreservationRule,
    PreservationConstraintCategory,
)
from app.schemas.rooms import (
    MAX_BUDGET_AMOUNT,
    ROOM_DESIGN_NOTES_MAX_LENGTH,
    RoomResponse,
    RoomType,
    SupportedCurrency,
)

DESIGN_PREFERENCES_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
DESIGN_PLAN_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
PROMPT_PACKAGE_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"

RedesignIntensity = Literal["light_refresh", "balanced_makeover", "complete_restyle"]
StyleCategory = Literal["Indian", "International", "Aesthetic"]
ConflictSeverity = Literal["blocking", "resolved_by_priority", "warning"]
BudgetTierLabel = Literal[
    "user_specified_preference",
    "cosmetic_refresh",
    "balanced_investment",
    "extensive_restyle",
    "unspecified",
]

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _clean_text(value: str, *, max_len: int) -> str:
    if "\x00" in value:
        raise ValueError("Input text must not contain NUL bytes.")
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        raise ValueError("Text value must not be empty.")
    if len(cleaned) > max_len:
        raise ValueError(f"Text value exceeds {max_len} characters.")
    return cleaned


def _clean_short(value: str) -> str:
    return _clean_text(value, max_len=120)


def _clean_medium(value: str) -> str:
    return _clean_text(value, max_len=300)


def _clean_long(value: str) -> str:
    return _clean_text(value, max_len=600)


def _normalize_color_token(value: str) -> str:
    cleaned = _clean_short(value)
    if cleaned.startswith("#"):
        if not _HEX_COLOR_RE.fullmatch(cleaned):
            raise ValueError("Hex color strings must use exact #RRGGBB format.")
        return cleaned.upper()
    return cleaned


ShortText = Annotated[str, AfterValidator(_clean_short)]
MediumText = Annotated[str, AfterValidator(_clean_medium)]
LongText = Annotated[str, AfterValidator(_clean_long)]
ColorToken = Annotated[str, AfterValidator(_normalize_color_token)]


class ColorPalettePreference(BaseModel):
    """Explicit user color preferences validated cleanly before prompt integration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    primary_color: ColorToken | None = None
    secondary_colors: list[ColorToken] = Field(default_factory=list, max_length=3)
    accent_colors: list[ColorToken] = Field(default_factory=list, max_length=3)
    neutral_colors: list[ColorToken] = Field(default_factory=list, max_length=3)
    preferred_material_tones: list[ShortText] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _ensure_non_empty(self) -> ColorPalettePreference:
        has_any = any(
            (
                self.primary_color,
                self.secondary_colors,
                self.accent_colors,
                self.neutral_colors,
                self.preferred_material_tones,
            )
        )
        if not has_any:
            raise ValueError("ColorPalettePreference must specify at least one color or tone.")
        return self


class DesignPreferences(BaseModel):
    """Versioned design preferences combining public.rooms columns and internal prompt options."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = DESIGN_PREFERENCES_SCHEMA_VERSION
    room_type: RoomType
    interior_style_id: UUID | None = None
    interior_style_slug: str | None = Field(default=None, min_length=2, max_length=80)
    theme: ShortText | None = None
    color_palette: ColorPalettePreference | None = None
    budget_min: Decimal | None = Field(default=None, ge=Decimal("0"), le=MAX_BUDGET_AMOUNT)
    budget_max: Decimal | None = Field(default=None, ge=Decimal("0"), le=MAX_BUDGET_AMOUNT)
    currency: SupportedCurrency = "INR"
    furniture_preferences: list[ShortText] = Field(default_factory=list, max_length=8)
    material_preferences: list[ShortText] = Field(default_factory=list, max_length=8)
    lighting_preferences: list[ShortText] = Field(default_factory=list, max_length=5)
    redesign_intensity: RedesignIntensity = "balanced_makeover"
    items_to_preserve: list[ShortText] = Field(default_factory=list, max_length=10)
    items_to_replace: list[ShortText] = Field(default_factory=list, max_length=10)
    design_notes: str | None = Field(default=None, max_length=ROOM_DESIGN_NOTES_MAX_LENGTH)

    @field_validator("interior_style_slug")
    @classmethod
    def _clean_slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not _SLUG_RE.fullmatch(cleaned):
            raise ValueError("interior_style_slug must use lowercase kebab-case format.")
        return cleaned

    @field_validator("design_notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("design_notes must not contain NUL bytes.")
        cleaned = value.strip()
        return cleaned if cleaned else None

    @model_validator(mode="after")
    def _validate_preferences(self) -> DesignPreferences:
        if self.interior_style_id is None and self.interior_style_slug is None:
            raise ValueError(
                "Either interior_style_id or interior_style_slug must be specified."
            )
        if (
            self.budget_min is not None
            and self.budget_max is not None
            and self.budget_max < self.budget_min
        ):
            raise ValueError("budget_max must be greater than or equal to budget_min.")
        return self

    @classmethod
    def from_room_response(
        cls,
        room: RoomResponse,
        *,
        interior_style_slug: str | None = None,
        theme: str | None = None,
        color_palette: ColorPalettePreference | None = None,
        redesign_intensity: RedesignIntensity = "balanced_makeover",
        items_to_preserve: list[str] | None = None,
        items_to_replace: list[str] | None = None,
    ) -> DesignPreferences:
        """Builds DesignPreferences directly from an authoritative RoomResponse record."""
        return cls(
            room_type=room.room_type,
            interior_style_id=room.preferred_style_id,
            interior_style_slug=interior_style_slug,
            theme=theme,
            color_palette=color_palette,
            budget_min=room.budget_min,
            budget_max=room.budget_max,
            currency=room.currency,
            redesign_intensity=redesign_intensity,
            items_to_preserve=items_to_preserve or [],
            items_to_replace=items_to_replace or [],
            design_notes=room.design_notes,
        )


class CatalogStyleRecord(BaseModel):
    """Authoritative style record matching public.interior_styles columns."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID | None = None
    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=10, max_length=500)
    category: StyleCategory
    is_active: bool = True


class StyleProfileDefinition(BaseModel):
    """Reusable design profile enriching an active approved interior_styles catalog entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    style_definition_version: str = Field(min_length=3, max_length=32)
    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=80)
    category: StyleCategory
    catalog_description: str = Field(min_length=10, max_length=500)
    characteristic_palette: tuple[ColorToken, ...] = Field(min_length=2, max_length=6)
    furniture_characteristics: tuple[ShortText, ...] = Field(min_length=2, max_length=6)
    common_materials: tuple[ShortText, ...] = Field(min_length=2, max_length=6)
    lighting_characteristics: tuple[ShortText, ...] = Field(min_length=1, max_length=4)
    decorative_elements: tuple[ShortText, ...] = Field(min_length=2, max_length=6)
    spatial_principles: tuple[MediumText, ...] = Field(min_length=1, max_length=4)
    visual_avoidances: tuple[MediumText, ...] = Field(min_length=1, max_length=6)


class ColorStrategyPlan(BaseModel):
    """Deterministic color resolution output recording exact precedence sources."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_precedence: Literal[
        "explicit_user_palette",
        "approved_style_default",
        "compatible_room_analysis",
        "neutral_fallback",
    ]
    primary_color: ColorToken
    secondary_colors: tuple[ColorToken, ...] = ()
    accent_colors: tuple[ColorToken, ...] = ()
    neutral_colors: tuple[ColorToken, ...] = ()
    application_targets: dict[str, MediumText]
    limitations_note: MediumText


class BudgetGuidancePlan(BaseModel):
    """Non-pricing visual guidance derived from room budget and redesign intensity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_specified: bool
    budget_tier: BudgetTierLabel
    currency: SupportedCurrency
    guidance_summary: LongText
    visual_priorities: tuple[MediumText, ...] = Field(min_length=1, max_length=5)
    disclaimer: MediumText


class DesignConflict(BaseModel):
    """Structured conflict detected across safety, preservation, preferences, or capabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    conflict_id: ShortText
    severity: ConflictSeverity
    priority_rule: ShortText
    summary: MediumText
    resolution: MediumText


class DesignPlan(BaseModel):
    """Deterministic provider-independent blueprint converting room analysis + preferences."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = DESIGN_PLAN_SCHEMA_VERSION
    source_image_identity: str = Field(min_length=64, max_length=64)
    room_type: RoomType
    selected_style: StyleProfileDefinition
    design_objective: LongText
    color_strategy: ColorStrategyPlan
    furniture_strategy: tuple[MediumText, ...] = Field(min_length=1, max_length=10)
    material_strategy: tuple[MediumText, ...] = Field(min_length=1, max_length=8)
    lighting_strategy: tuple[MediumText, ...] = Field(min_length=1, max_length=6)
    decorative_strategy: tuple[MediumText, ...] = Field(min_length=1, max_length=8)
    budget_guidance: BudgetGuidancePlan
    redesign_intensity: RedesignIntensity
    room_guidelines: tuple[MediumText, ...] = Field(min_length=1, max_length=6)
    mandatory_preservation_constraints: tuple[MandatoryPreservationRule, ...]
    image_specific_preservation_notes: tuple[MediumText, ...] = ()
    user_preservation_preferences: tuple[ShortText, ...] = ()
    resolved_preferences: dict[str, str]
    unresolved_conflicts: tuple[DesignConflict, ...] = ()
    assumptions: tuple[MediumText, ...] = ()
    limitations: tuple[MediumText, ...] = ()


class PromptSupportedOptions(BaseModel):
    """Verified provider-compatible generation parameters stripped of unsupported flags."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_count: int = Field(default=1, ge=1, le=3)
    output_format: AllowedImageMime = "image/jpeg"
    aspect_ratio: str | None = None
    target_resolution: str | None = None
    conditioning_strength: float | None = Field(default=None, gt=0.0, le=1.0)
    supports_negative_prompt: bool = False
    supports_seed: bool = False
    supports_mask_editing: bool = False


class PromptPackageProvenance(BaseModel):
    """Reproducibility and version provenance excluding secrets and raw images."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt_package_schema_version: str
    design_preferences_schema_version: str
    design_plan_schema_version: str
    room_analysis_schema_version: str
    prompt_template_version: str
    style_definition_version: str
    provider_formatter_version: str
    reproducibility_sha256: str = Field(min_length=64, max_length=64)
    built_at: datetime
    processing_duration_ms: int = Field(ge=0)
    compacted_optional_context: bool = False


class GenerationPromptPackage(BaseModel):
    """Final validated, provider-formatted prompt package ready for future generation workers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = PROMPT_PACKAGE_SCHEMA_VERSION
    prompt_template_version: str
    style_definition_version: str
    provider: str = Field(min_length=2, max_length=80)
    model: str = Field(min_length=2, max_length=80)
    source_image_identity: str = Field(min_length=64, max_length=64)
    room_analysis_version: Literal["1.0.0"] = ROOM_ANALYSIS_SCHEMA_VERSION
    design_plan: DesignPlan
    generation_instructions: str = Field(min_length=32, max_length=12000)
    negative_prompt: str | None = Field(default=None, max_length=2000)
    supported_generation_options: PromptSupportedOptions
    mandatory_constraints: tuple[PreservationConstraintCategory, ...]
    warnings: tuple[MediumText, ...] = ()
    provenance: PromptPackageProvenance
