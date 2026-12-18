"""Versioned Pydantic schemas for Room Geometry Preservation and Structural Consistency Validation."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.generation.schemas import (
    GeneratedOutputItem,
    GenerationSpendingAuthorization,
)
from app.ai.prompt_engine.schemas import GenerationPromptPackage
from app.ai.room_understanding.schemas import (
    ImageRelativeLocation,
    MandatoryPreservationRule,
    RoomType,
    SpatialObservation,
    SuitabilityOutcome,
    VisionRoomAnalysisOutput,
    VisibilityLevel,
)
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.usage import AIUsageMetadata
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse

GEOMETRY_VALIDATION_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
GEOMETRY_EVALUATION_POLICY_VERSION: Literal["1.0.0"] = "1.0.0"

EvaluationCategory = Literal[
    "openings",
    "wall_boundaries",
    "camera_perspective",
    "ceiling_and_floor",
    "fixed_architecture",
]

FeatureComparisonStatus = Literal[
    "preserved",
    "changed",
    "added",
    "apparently_removed",
    "occluded",
    "uncertain",
    "not_evaluated",
]

DeviationSeverity = Literal[
    "critical",
    "major",
    "minor",
    "informational",
    "uncertain",
]

GeometryAcceptanceOutcome = Literal[
    "accepted",
    "review_required",
    "rejected",
    "not_evaluated",
]

GeometryEvaluationMethod = Literal[
    "deterministic_structured_comparison",
    "multimodal_paired_comparison",
    "technical_only",
    "manual_review",
    "synthetic_fixture",
    "not_evaluated",
]

ObservationSourceType = Literal[
    "original_room_analysis",
    "generated_room_analysis",
    "paired_multimodal_comparison",
    "deterministic_technical_check",
    "manual_review",
    "synthetic_fixture",
]

PerspectiveConsistencyLevel = Literal[
    "consistent",
    "minor_composition_shift",
    "material_change",
    "uncertain",
    "not_evaluated",
]

UserPreservationStatus = Literal[
    "preserved",
    "replaced_or_missing",
    "occluded",
    "uncertain",
    "not_evaluated",
]

PreservationPriority = Literal["mandatory", "high", "standard"]

GEOMETRY_DISCLAIMER = (
    "Geometry validation assesses visual structural consistency and image-relative feature "
    "correspondence from two-dimensional images. It does not calibrate cameras, verify exact "
    "physical room dimensions, inspect concealed structural elements, or constitute architectural "
    "or structural engineering certification."
)

TECHNICAL_LIMITATIONS: tuple[str, ...] = (
    "Two-dimensional photographs cannot establish exact physical room dimensions, square footage, or ceiling heights.",
    "Single-view validation does not perform exact camera intrinsics/extrinsics calibration or true 3D reconstruction.",
    "Hidden structural conditions, load-bearing members, concealed plumbing/electrical lines, and physical furniture clearances cannot be observed.",
    "Permitted surface, color, furniture, and lighting redesigns intentionally reduce raw pixel similarity without indicating structural change.",
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _clean_short_str(value: str, *, field_name: str, max_len: int = 160) -> str:
    if "\x00" in value or "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} contains forbidden control characters.")
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank.")
    return cleaned[:max_len]


def _validate_sha256_hex(value: str, *, field_name: str) -> str:
    cleaned = value.strip().lower()
    if not _SHA256_RE.fullmatch(cleaned):
        raise ValueError(f"{field_name} must be a 64-character lowercase hexadecimal SHA-256 digest.")
    return cleaned


class NormalizedArchitecturalFeature(BaseModel):
    """Unified architectural or fixed element extracted from validated room observations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature_id: str = Field(min_length=2, max_length=64)
    category: EvaluationCategory
    subtype: str = Field(min_length=2, max_length=80)
    location: ImageRelativeLocation = "unknown"
    visibility: VisibilityLevel = "unknown"
    occluded: bool = False
    preservation_priority: PreservationPriority = "mandatory"
    characteristics: str = Field(min_length=2, max_length=320)
    uncertainty_note: str | None = Field(default=None, max_length=300)


class StructuralBaseline(BaseModel):
    """Normalized structural baseline bound immutably to the original room photograph."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = GEOMETRY_VALIDATION_SCHEMA_VERSION
    source_image_identity: str = Field(min_length=64, max_length=64)
    source_image_path: str = Field(min_length=1, max_length=512)
    room_type: RoomType
    original_width: int = Field(ge=1)
    original_height: int = Field(ge=1)
    original_aspect_ratio: float = Field(gt=0.0)
    original_aspect_ratio_label: str = Field(min_length=3, max_length=16)
    features: tuple[NormalizedArchitecturalFeature, ...]
    mandatory_constraints: tuple[MandatoryPreservationRule, ...]
    spatial_relationships: tuple[SpatialObservation, ...] = ()
    user_preservation_preferences: tuple[str, ...] = ()
    visibility_limitations: tuple[str, ...] = ()
    uncertain_observations: tuple[str, ...] = ()
    room_suitability: SuitabilityOutcome


class GeneratedImageObservations(BaseModel):
    """Structured observations extracted from a generated room image (never faked as original)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = GEOMETRY_VALIDATION_SCHEMA_VERSION
    generated_output_identity: str = Field(min_length=64, max_length=64)
    observation_method: ObservationSourceType
    is_simulated: bool = False
    room_analysis: VisionRoomAnalysisOutput | None = None
    image_width: int | None = Field(default=None, ge=1)
    image_height: int | None = Field(default=None, ge=1)
    preserved_user_items_observed: tuple[str, ...] = ()
    perspective_notes: str | None = Field(default=None, max_length=300)
    limitations: tuple[str, ...] = ()

    @field_validator("generated_output_identity")
    @classmethod
    def _clean_output_sha(cls, value: str) -> str:
        return _validate_sha256_hex(value, field_name="generated_output_identity")


class FeatureCorrespondenceRecord(BaseModel):
    """One-to-one structural correspondence between baseline and generated features."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    correspondence_id: str = Field(min_length=2, max_length=64)
    category: EvaluationCategory
    subtype: str = Field(min_length=2, max_length=80)
    baseline_feature_id: str | None = None
    generated_feature_index: int | None = Field(default=None, ge=0)
    baseline_location: ImageRelativeLocation = "unknown"
    generated_location: ImageRelativeLocation = "unknown"
    status: FeatureComparisonStatus
    match_kind: Literal[
        "exact_category_and_location",
        "semantic_approximate",
        "unmatched_missing",
        "unsupported_addition",
        "not_evaluated",
    ]
    confidence_note: str | None = Field(default=None, max_length=240)
    explanation: str = Field(min_length=3, max_length=400)


class TechnicalGeometryCompatibility(BaseModel):
    """Dimension, aspect-ratio, orientation, and crop/stretch checks (never raw pixel MSE/SSIM)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_valid_image: bool
    original_width: int = Field(ge=1)
    original_height: int = Field(ge=1)
    generated_width: int | None = Field(default=None, ge=1)
    generated_height: int | None = Field(default=None, ge=1)
    aspect_ratio_delta: float | None = Field(default=None, ge=0.0)
    aspect_ratio_compatible: bool
    orientation_consistent: bool
    suspected_stretching: bool = False
    suspected_cropping: bool = False
    warnings: tuple[str, ...] = ()


class CameraPerspectiveAssessment(BaseModel):
    """Approximate viewpoint and perspective consistency evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: PerspectiveConsistencyLevel
    aspect_ratio_compatible: bool
    aspect_ratio_delta: float | None = Field(default=None, ge=0.0)
    orientation_consistent: bool
    suspected_crop_or_stretch: bool = False
    major_shift_detected: bool = False
    is_pixel_similarity_used: Literal[False] = False
    notes: str = Field(min_length=3, max_length=400)
    limitations: tuple[str, ...] = ()


class UserPreservationEvaluationItem(BaseModel):
    """Evaluation of one explicit user preservation requirement separate from geometry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    requested_item: str = Field(min_length=1, max_length=160)
    status: UserPreservationStatus
    matched_observation: str | None = Field(default=None, max_length=240)
    explanation: str = Field(min_length=3, max_length=320)


class StructuralDeviation(BaseModel):
    """Classified structural or preference discrepancy supported by concrete evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    deviation_id: str = Field(min_length=3, max_length=80)
    category: EvaluationCategory | Literal["user_preservation"]
    affected_feature: str = Field(min_length=2, max_length=120)
    severity: DeviationSeverity
    original_observation: str = Field(min_length=2, max_length=320)
    generated_observation: str = Field(min_length=2, max_length=320)
    evidence_source: ObservationSourceType
    uncertainty: str | None = Field(default=None, max_length=240)
    explanation: str = Field(min_length=5, max_length=400)
    recommended_action: str = Field(min_length=5, max_length=300)


class GeometryEvaluationScore(BaseModel):
    """Transparent weighted consistency calculation excluding silent unknown-as-pass inflation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    weights_version: str = Field(min_length=3, max_length=32)
    requires_stakeholder_calibration: Literal[True] = True
    weighted_score: float | None = Field(default=None, ge=0.0, le=1.0)
    evaluated_weight_total: float = Field(ge=0.0, le=1.0)
    category_scores: dict[EvaluationCategory, float | None]
    evaluated_categories: tuple[EvaluationCategory, ...]
    unevaluated_categories: tuple[EvaluationCategory, ...]
    unknown_treated_as_pass: Literal[False] = False
    critical_override_applied: bool = False
    methodology_note: str = Field(min_length=5, max_length=400)


class PromptRefinementSuggestion(BaseModel):
    """Non-automatic deterministic prompt strengthening guidance for detected deviations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    should_refine: bool
    requires_separate_authorization: Literal[True] = True
    priority_focus: tuple[EvaluationCategory, ...] = ()
    suggested_strengthened_constraints: tuple[str, ...] = ()
    suggested_opening_constraints: tuple[str, ...] = ()
    suggested_camera_directives: tuple[str, ...] = ()
    suggested_scope_reductions: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


class GeometryComparisonRequest(BaseModel):
    """Authorized internal request binding original analysis, prompt package, and generated output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = GEOMETRY_VALIDATION_SCHEMA_VERSION
    evaluation_policy_version: Literal["1.0.0"] = GEOMETRY_EVALUATION_POLICY_VERSION
    request_id: str = Field(min_length=4, max_length=128)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)
    user_id: UUID
    project: ProjectResponse
    room: RoomResponse
    has_verified_ai_consent: bool = False
    source_image_identity: str = Field(min_length=64, max_length=64)
    generated_output_identity: str = Field(min_length=64, max_length=64)
    original_room_analysis: RoomAnalysisResult
    generation_prompt_package: GenerationPromptPackage
    generated_output_item: GeneratedOutputItem | None = None
    generated_width: int | None = Field(default=None, ge=1)
    generated_height: int | None = Field(default=None, ge=1)
    generated_image_observations: GeneratedImageObservations | None = None
    allow_multimodal_comparison: bool = False
    spending_authorization: GenerationSpendingAuthorization | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=600.0)

    @field_validator("request_id")
    @classmethod
    def _clean_req_id(cls, value: str) -> str:
        return _clean_short_str(value, field_name="request_id", max_len=128)

    @field_validator("idempotency_key")
    @classmethod
    def _clean_idem_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_short_str(value, field_name="idempotency_key", max_len=128)

    @field_validator("source_image_identity", "generated_output_identity")
    @classmethod
    def _clean_hashes(cls, value: str, info) -> str:
        return _validate_sha256_hex(value, field_name=info.field_name)


class GeometryValidationResult(BaseModel):
    """Typed, immutable evidence report and acceptance outcome for one generated output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = GEOMETRY_VALIDATION_SCHEMA_VERSION
    evaluation_policy_version: str = GEOMETRY_EVALUATION_POLICY_VERSION
    request_id: str
    project_id: UUID
    room_id: UUID
    source_image_identity: str = Field(min_length=64, max_length=64)
    generated_output_identity: str = Field(min_length=64, max_length=64)
    evaluation_method: GeometryEvaluationMethod
    evaluated_categories: tuple[EvaluationCategory, ...]
    unevaluated_categories: tuple[EvaluationCategory, ...]
    evidence_coverage: float = Field(ge=0.0, le=1.0)
    structural_deviations: tuple[StructuralDeviation, ...] = ()
    correspondences: tuple[FeatureCorrespondenceRecord, ...] = ()
    preserved_features: tuple[str, ...] = ()
    uncertain_features: tuple[str, ...] = ()
    perspective_assessment: CameraPerspectiveAssessment
    user_preference_consistency: tuple[UserPreservationEvaluationItem, ...] = ()
    technical_compatibility: TechnicalGeometryCompatibility
    optional_consistency_score: GeometryEvaluationScore | None = None
    acceptance_status: GeometryAcceptanceOutcome
    refinement_suggestion: PromptRefinementSuggestion | None = None
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    evaluated_at: datetime
    processing_duration_ms: int = Field(ge=0)
    usage_metadata: AIUsageMetadata | None = None
    disclaimer: str = GEOMETRY_DISCLAIMER
    is_simulated: bool = False
