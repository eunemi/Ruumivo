"""Versioned Pydantic schemas for structured room photograph understanding."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.rooms import ROOM_TYPES, RoomType

ROOM_ANALYSIS_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"

AnalyzedRoomType = RoomType | Literal["unknown"]
ANALYZED_ROOM_TYPES: tuple[str, ...] = (*ROOM_TYPES, "unknown")

VisibilityLevel = Literal[
    "clearly_visible",
    "partially_occluded",
    "heavily_occluded",
    "unknown",
]
ImageRelativeLocation = Literal[
    "left_of_frame",
    "right_of_frame",
    "center_frame",
    "foreground",
    "background",
    "upper_region",
    "lower_region",
    "adjacent_to_wall",
    "near_window",
    "spanning_frame",
    "unknown",
]
SpatialRelationType = Literal[
    "left_of_frame",
    "right_of_frame",
    "center_frame",
    "foreground",
    "background",
    "adjacent_to_wall",
    "near_window",
    "partially_occluded",
    "unknown",
]
SuitabilityOutcome = Literal["suitable", "limited", "unsuitable", "unknown"]
ImageLimitationFlag = Literal[
    "severe_blur",
    "insufficient_lighting",
    "heavy_occlusion",
    "non_room_photograph",
    "multiple_unrelated_scenes",
    "insufficient_architectural_context",
    "privacy_sensitive_content",
    "extreme_perspective_distortion",
]
ArchitecturalFeatureType = Literal[
    "wall",
    "ceiling",
    "floor_boundary",
    "column",
    "beam",
    "alcove",
    "built_in_shelf",
    "staircase",
    "fixed_cabinetry",
    "architectural_opening",
    "other",
    "unknown",
]
OpeningType = Literal[
    "window",
    "door",
    "sliding_glass_door",
    "archway",
    "balcony_opening",
    "pass_through",
    "other",
    "unknown",
]
CeilingType = Literal[
    "flat_ceiling",
    "false_ceiling",
    "visible_beams",
    "recessed_lighting",
    "decorative_ceiling",
    "ceiling_fan_present",
    "sloped_ceiling",
    "other",
    "unknown",
]
FloorMaterialType = Literal[
    "tile",
    "wood_like",
    "stone_like",
    "concrete_like",
    "carpet",
    "laminate_like",
    "other",
    "unknown",
]
FurnitureCategory = Literal[
    "sofa",
    "chair",
    "bed",
    "dining_table",
    "coffee_table",
    "desk",
    "wardrobe",
    "cabinet",
    "bookshelf",
    "television_unit",
    "curtains",
    "rug",
    "decorative_lighting",
    "indoor_plants",
    "artwork",
    "other",
    "unknown",
]
FixityType = Literal["fixed", "movable", "unknown"]
LightingSourceType = Literal[
    "natural_daylight",
    "artificial_lighting",
    "mixed_lighting",
    "low_light",
    "unknown",
]
BrightnessCategory = Literal["dim", "moderate", "bright", "uneven", "unknown"]
LightingTemperatureAppearance = Literal["warm", "neutral", "cool", "mixed", "unknown"]
ColorEstimateSource = Literal[
    "vision_model_estimate",
    "deterministic_pixel_sample",
    "unknown",
]
MaterialAppearanceCategory = Literal[
    "wood_like",
    "stone_like",
    "marble_like",
    "metal",
    "glass",
    "fabric",
    "leather_like",
    "ceramic_tile",
    "painted_surface",
    "concrete_like",
    "cane_or_rattan_like",
    "other",
    "unknown",
]
PreservationConstraintCategory = Literal[
    "window_locations",
    "door_locations",
    "camera_perspective",
    "wall_boundaries",
    "ceiling_structure",
    "floor_boundaries",
    "fixed_architectural_features",
    "no_unsupported_openings",
    "room_proportions",
    "other",
]
DesignOpportunityCategory = Literal[
    "furniture_arrangement",
    "color_palette",
    "visual_clutter_reduction",
    "decorative_lighting",
    "visual_balance",
    "complementary_textiles",
    "storage_organization",
    "style_cohesion",
    "other",
]

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _clean_text(value: str, *, max_len: int) -> str:
    if "\x00" in value:
        raise ValueError("Text fields must not contain NUL bytes.")
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        raise ValueError("Text fields must not be blank.")
    if len(cleaned) > max_len:
        raise ValueError(f"Text length exceeds {max_len} characters.")
    return cleaned


def _clean_short(value: str) -> str:
    return _clean_text(value, max_len=120)


def _clean_medium(value: str) -> str:
    return _clean_text(value, max_len=300)


def _clean_long(value: str) -> str:
    return _clean_text(value, max_len=600)


def _normalize_hex(value: str) -> str:
    cleaned = value.strip()
    if not _HEX_RE.fullmatch(cleaned):
        raise ValueError("Hex color must follow #RRGGBB format.")
    return cleaned.upper()


ShortText = Annotated[str, AfterValidator(_clean_short)]
BoundedText = Annotated[str, AfterValidator(_clean_medium)]
LongBoundedText = Annotated[str, AfterValidator(_clean_long)]
HexColorStr = Annotated[str, AfterValidator(_normalize_hex)]


class OptionalNormalizedRegion(BaseModel):
    """Optional image-relative normalized region [0.0..1.0]; never a real-world coordinate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    x_min: float = Field(ge=0.0, le=1.0)
    y_min: float = Field(ge=0.0, le=1.0)
    x_max: float = Field(ge=0.0, le=1.0)
    y_max: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> OptionalNormalizedRegion:
        if self.x_max <= self.x_min or self.y_max <= self.y_min:
            raise ValueError("Normalized region must have x_max > x_min and y_max > y_min.")
        return self


class RoomTypeAssessment(BaseModel):
    """Detected room category plus visible evidence without overwriting user room selection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    detected_room_type: AnalyzedRoomType
    supporting_observations: list[ShortText] = Field(default_factory=list, max_length=6)
    is_multi_purpose: bool | None = None
    secondary_room_type: AnalyzedRoomType | None = None
    uncertainty_note: BoundedText | None = None


class ImageSuitabilityAssessment(BaseModel):
    """Semantic usability assessment of a technically valid image for AI redesign."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    suitability: SuitabilityOutcome
    issues: list[ImageLimitationFlag] = Field(default_factory=list, max_length=8)
    assessment_summary: BoundedText
    guidance_for_user: BoundedText | None = None


class ArchitecturalFeatureObservation(BaseModel):
    """Observed visible structural element without concealed/load-bearing inferences."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature_type: ArchitecturalFeatureType
    description: BoundedText
    location: ImageRelativeLocation = "unknown"
    visibility: VisibilityLevel = "unknown"
    preservation_recommendation: BoundedText | None = None
    uncertainty_note: BoundedText | None = None
    approximate_region: OptionalNormalizedRegion | None = None


class OpeningObservation(BaseModel):
    """Observed door, window, or archway with uncertainty support for partial occlusion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    opening_type: OpeningType
    location: ImageRelativeLocation = "unknown"
    frame_characteristics: BoundedText | None = None
    visibility: VisibilityLevel = "unknown"
    wall_relationship: BoundedText | None = None
    preservation_constraint: BoundedText | None = None
    count_is_uncertain: bool = False
    uncertainty_note: BoundedText | None = None
    approximate_region: OptionalNormalizedRegion | None = None


class CeilingAnalysis(BaseModel):
    """Apparent ceiling structure and fixtures without height or safety claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ceiling_type: CeilingType = "unknown"
    additional_features: list[CeilingType] = Field(default_factory=list, max_length=6)
    apparent_color: ShortText | None = None
    visible_condition_note: BoundedText | None = None
    uncertainty_note: BoundedText | None = None


class FlooringAnalysis(BaseModel):
    """Apparent flooring surface appearance cleanly separated from verified composition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    material_appearance: FloorMaterialType = "unknown"
    apparent_color: ShortText | None = None
    pattern_description: BoundedText | None = None
    visible_condition_note: BoundedText | None = None
    uncertainty_note: BoundedText | None = None


class RoomItemObservation(BaseModel):
    """Observed movable/fixed furniture or decorative item without invented dimensions/prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: FurnitureCategory
    description: BoundedText
    location: ImageRelativeLocation = "unknown"
    apparent_color: ShortText | None = None
    apparent_material: MaterialAppearanceCategory = "unknown"
    visibility: VisibilityLevel = "unknown"
    fixity: FixityType = "unknown"
    uncertainty_note: BoundedText | None = None
    approximate_region: OptionalNormalizedRegion | None = None


class LightingAnalysis(BaseModel):
    """Visible room illumination conditions without lux, geographic direction, or wiring claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lighting_condition: LightingSourceType = "unknown"
    overall_description: BoundedText
    visible_light_sources: list[ShortText] = Field(default_factory=list, max_length=8)
    brightness_category: BrightnessCategory = "unknown"
    color_temperature_appearance: LightingTemperatureAppearance = "unknown"
    apparent_shadow_direction: ShortText | None = None
    lighting_opportunities: list[BoundedText] = Field(default_factory=list, max_length=5)
    uncertainties: list[BoundedText] = Field(default_factory=list, max_length=6)


class DominantColorObservation(BaseModel):
    """Approximate color estimate tagged cleanly by vision-model vs deterministic-pixel source."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    color_name: ShortText
    approximate_hex: HexColorStr | None = None
    associated_surface_or_object: ShortText
    source: ColorEstimateSource = "vision_model_estimate"
    uncertainty_note: BoundedText | None = None


class VisibleMaterialObservation(BaseModel):
    """Apparent surface material appearance without authenticity or durability claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    material_category: MaterialAppearanceCategory
    associated_surface_or_object: ShortText
    description: BoundedText
    uncertainty_note: BoundedText | None = None


class SpatialObservation(BaseModel):
    """Image-relative spatial observation explicitly decoupled from real-world measurements."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: ShortText
    relation: SpatialRelationType = "unknown"
    reference_feature: ShortText | None = None
    description: BoundedText
    is_uncertain: bool = False


class PreservationConstraint(BaseModel):
    """Image-specific structural preservation hint attached alongside mandatory app rules."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: PreservationConstraintCategory
    instruction: BoundedText
    related_feature: ShortText | None = None
    is_uncertain: bool = False


class DesignOpportunity(BaseModel):
    """Non-structural interior improvement idea tailored to visible features."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: DesignOpportunityCategory
    suggestion: BoundedText
    rationale: BoundedText | None = None


class VisionRoomAnalysisOutput(BaseModel):
    """Versioned structured payload expected from VisionProvider implementations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = ROOM_ANALYSIS_SCHEMA_VERSION
    room_type: RoomTypeAssessment
    room_description: LongBoundedText
    image_quality: ImageSuitabilityAssessment
    architectural_features: list[ArchitecturalFeatureObservation] = Field(
        default_factory=list, max_length=16
    )
    openings: list[OpeningObservation] = Field(default_factory=list, max_length=12)
    ceiling: CeilingAnalysis
    flooring: FlooringAnalysis
    existing_furniture: list[RoomItemObservation] = Field(
        default_factory=list, max_length=25
    )
    decorative_elements: list[RoomItemObservation] = Field(
        default_factory=list, max_length=20
    )
    lighting: LightingAnalysis
    dominant_colors: list[DominantColorObservation] = Field(
        default_factory=list, max_length=8
    )
    visible_materials: list[VisibleMaterialObservation] = Field(
        default_factory=list, max_length=16
    )
    spatial_observations: list[SpatialObservation] = Field(
        default_factory=list, max_length=16
    )
    preservation_constraints: list[PreservationConstraint] = Field(
        default_factory=list, max_length=16
    )
    design_opportunities: list[DesignOpportunity] = Field(
        default_factory=list, max_length=8
    )
    uncertainties: list[BoundedText] = Field(default_factory=list, max_length=12)
    analysis_limitations: list[BoundedText] = Field(default_factory=list, max_length=12)


class RoomTypeComparison(BaseModel):
    """Comparison preserving caller's selected room_type alongside AI detection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_selected_room_type: RoomType
    detected_room_type: AnalyzedRoomType
    matches_user_selection: bool
    mismatch_note: BoundedText | None = None


class MandatoryPreservationRule(BaseModel):
    """Non-overridable application-level architectural invariant applied after model output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str = Field(min_length=3, max_length=64)
    category: PreservationConstraintCategory
    instruction: BoundedText

    @field_validator("rule_id")
    @classmethod
    def _clean_rule_id(cls, value: str) -> str:
        return _clean_short(value)
